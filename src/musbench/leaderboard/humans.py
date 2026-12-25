"""People who played the live table (diegoatencia.dev/mus/), as one row.

The live server saves every game to DynamoDB (`mus-traces`, see
observe/trace_store.py) with a 120-day expiry. Back the table up first, into
the git-ignored folder (it holds nicknames and chat):

    aws dynamodb scan --table-name mus-traces > benchmark/live_humans/raw_scan.json
    PYTHONPATH=src python -m musbench.leaderboard.humans

This writes benchmark/live_humans.json: counts only, no nicknames, chat,
prompts or session ids. The site shows it as "Personas", outside the Elo:
live games are short, not mirrored, the person's partner is a model, the
prompt is the live table's, and a model whose API fails plays a legal default
move there. So the numbers say how people fared, not where they rank.

A game counts when it finished with a winner, both rivals were LLMs, and the
person made at least MIN_MOVES moves themselves with timeouts on at most half
of their turns (a timed-out turn is played by the table, not by the person).
A game saved twice is counted once. Session ids listed in benchmark/live_humans/exclude.txt (one per line, e.g.
the owner's own test games) are left out.

Games that end after this file was built are added by the live server itself
(musbench.live.people), which serves the total at GET /api/people.
"""
from __future__ import annotations

import base64
import datetime as dt
import gzip
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RAW = ROOT / "benchmark" / "live_humans" / "raw_scan.json"
EXCLUDE = ROOT / "benchmark" / "live_humans" / "exclude.txt"
OUT = ROOT / "benchmark" / "live_humans.json"
MIN_MOVES = 5
OFFLINE = {"human", "heuristic", "random"}
ACTION_KINDS = {"mus", "envite", "discard", "declare", "lance"}


def model_id(spec: str) -> str:
    """'nan:glm5.3-flash' / 'qdiv:unlimited:qwen/qwen4-35b' -> 'glm5.3-flash' / 'qwen4-35b'."""
    s = str(spec).strip()
    s = s.split("@")[0]
    s = s.rsplit(":", 1)[-1] if ":" in s else s
    return s.rsplit("/", 1)[-1]


def provider(spec: str) -> str:
    s = str(spec)
    head = s.split(":", 1)[0] if ":" in s else ""
    return {"nan": "NaN API", "qdiv": "QDivZero", "anthropic": "Anthropic",
            "typesafe": "TypeSafe", "nvidia": "NVIDIA", "openrouter": "OpenRouter"}.get(head, head or "NaN API")


def decode(items: list[dict]) -> list[dict]:
    games = []
    for it in items:
        if "gz" not in it:           # the live board's own rows (musbench.live.people)
            continue
        raw = it["gz"].get("B") or it["gz"].get("S")
        g = json.loads(gzip.decompress(base64.b64decode(raw)))
        g["_sid"] = it["pk"]["S"]
        g["_ts"] = int(it["sk"].get("N") or it["sk"].get("S"))
        games.append(g)
    return games


def human_turns(g: dict) -> tuple[int, int]:
    """(moves made by the person, turns the table played for them)."""
    ev = [e for e in g.get("events") or [] if isinstance(e, dict)]
    seat0 = lambda e: str(e.get("seat")) == "0"                      # noqa: E731
    acts = sum(1 for e in ev if seat0(e) and e.get("kind") in ACTION_KINDS)
    timeouts = sum(1 for e in ev if seat0(e) and e.get("kind") == "timeout")
    return max(0, acts - timeouts), timeouts


def counts(g: dict) -> tuple[bool, str]:
    specs = list(g.get("specs") or [])
    if len(specs) != 4 or str(specs[0]).lower() != "human":
        return False, "no human in seat 0"
    if g.get("status") not in ("finished", "done"):
        return False, "not finished"
    if (g.get("vacas_a") or 0) == (g.get("vacas_b") or 0):
        return False, "no winner"
    if any(str(specs[i]).lower() in OFFLINE for i in (1, 3)):
        return False, "a rival without LLM"
    moves, timeouts = human_turns(g)
    if moves < MIN_MOVES or timeouts > moves:
        return False, "the person barely played"
    return True, ""


def row(g: dict) -> dict:
    """One counted game without anything personal in it."""
    specs = [str(s) for s in g["specs"]]
    return {"ts": int(g["_ts"]), "won": (g.get("vacas_a") or 0) > (g.get("vacas_b") or 0),
            "hands": g.get("hands_played") or 0, "moves": human_turns(g)[0],
            "partner_llm": specs[2].lower() not in OFFLINE,
            "rivals": sorted({specs[1], specs[3]})}


def merge(base: dict, rows: list[dict]) -> dict:
    """The published aggregate plus the games that ended after it was built."""
    out = json.loads(json.dumps(base))
    rival = {r["model"]: r for r in out["by_rival"]}
    day = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d")  # noqa: E731
    for r in sorted(rows, key=lambda r: r["ts"]):
        if r["ts"] <= (base.get("through") or 0):
            continue
        res = "wins" if r["won"] else "losses"
        out["games"] += 1
        out[res] += 1
        out["hands"] += r["hands"]
        out["moves"] += r["moves"]
        out["partner_llm"] += bool(r["partner_llm"])
        out["first"] = out["first"] or day(r["ts"])
        out["last"] = day(r["ts"])
        for spec in r["rivals"]:
            m = rival.setdefault(model_id(spec), {"model": model_id(spec), "games": 0, "wins": 0,
                                                  "losses": 0, "provider": provider(spec)})
            m["games"] += 1
            m[res] += 1
    out["by_rival"] = sorted(rival.values(), key=lambda r: (-r["games"], r["model"]))
    return out


def aggregate(games: list[dict], exclude: set[str] = frozenset()) -> dict:
    kept, skipped, seen = [], defaultdict(int), set()
    for g in games:
        key = (g["_sid"], g.get("seed"), tuple(map(str, g.get("specs") or [])), len(g.get("events") or []))
        if g.get("seed") is not None and key in seen:
            skipped["saved twice"] += 1
            continue
        seen.add(key)
        if g["_sid"] in exclude:
            skipped["excluded session"] += 1
            continue
        ok, why = counts(g)
        if ok:
            kept.append(g)
        else:
            skipped[why] += 1
    rival = defaultdict(lambda: {"games": 0, "wins": 0, "losses": 0, "provider": ""})
    wins = hands = moves = 0
    partner_llm = 0
    for g in kept:
        won = (g.get("vacas_a") or 0) > (g.get("vacas_b") or 0)
        wins += won
        hands += g.get("hands_played") or 0
        moves += human_turns(g)[0]
        specs = g["specs"]
        partner_llm += str(specs[2]).lower() not in OFFLINE
        for spec in {specs[1], specs[3]}:
            r = rival[model_id(spec)]
            r["provider"] = provider(spec)
            r["games"] += 1
            r["wins" if won else "losses"] += 1
    day = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d")  # noqa: E731
    return {
        "source": "mesa en vivo, diegoatencia.dev/mus/",
        "games": len(kept), "wins": wins, "losses": len(kept) - wins,
        "hands": hands, "moves": moves,
        "sessions": len({g["_sid"] for g in kept}),
        "partner_llm": partner_llm,
        "first": day(min(g["_ts"] for g in kept)) if kept else None,
        "last": day(max(g["_ts"] for g in kept)) if kept else None,
        "through": max((g["_ts"] for g in games), default=0),
        "skipped": dict(skipped),
        "min_moves": MIN_MOVES,
        "by_rival": sorted(({"model": m, **v} for m, v in rival.items()),
                           key=lambda r: (-r["games"], r["model"])),
    }


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--raw", default=str(RAW))
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()
    items = json.loads(Path(a.raw).read_text())["Items"]
    exclude = set()
    if EXCLUDE.exists():
        exclude = {ln.strip() for ln in EXCLUDE.read_text().splitlines() if ln.strip() and not ln.startswith("#")}
    out = aggregate(decode(items), exclude)
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    print(f"{out['games']} games counted ({out['wins']}-{out['losses']}) from "
          f"{out['sessions']} sessions; skipped {out['skipped']}")
    for r in out["by_rival"]:
        print(f"  vs {r['model']:28s} {r['games']:3d}  {r['wins']}-{r['losses']}")


if __name__ == "__main__":
    main()
