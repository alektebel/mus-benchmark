"""Data for the public trace explorer (publish/leaderboard_site/explorer.html).

    MENU_PROTOCOL=v4-menu python -m musbench.analysis.explorer elo-2

Step 1 (slow, once per match, cached): re-simulate each replay, rebuild its
exact prompts and compute equity, and freeze the result in
benchmark/analysis/<tournament>/<match_id>.json.gz. Prompts can only be
rebuilt while the harness code still matches the one that played the match,
so they are frozen as soon as possible (the elo-1 pilot shows why).

Step 2 (fast, every site build): `build(tournament, out)` writes
    out/explorer.json        one compact row per decision, columns + rows
    out/prompts/<id>.json    per match: shared prompt head + per-decision tails
Scoring: see `verdict` (answers: points gained vs the other answer;
open bets: bluff/value/middle by equity).
"""
from __future__ import annotations

import gzip
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CACHE = ROOT / "benchmark" / "analysis"
AGGR = {"envido", "y-yo", "reenvido", "ordago"}


def _cache_path(tournament: str, match_id: str) -> Path:
    return CACHE / tournament / f"{match_id}.json.gz"


def freeze(tournament: str, force: bool = False) -> dict:
    """Re-simulate every replay of the tournament not yet cached."""
    from musbench.leaderboard import replay
    from musbench.analysis import resim
    from musbench.analysis.casuistics import rows
    done = skipped = failed = 0
    for f in sorted((ROOT / "benchmark" / "replays" / tournament).glob("*.json.gz")):
        rp = replay.read(f)
        path = _cache_path(tournament, rp["match_id"])
        if path.exists() and not force:
            skipped += 1
            continue
        try:
            turns = resim.resimulate(rp, with_equity=True)
            exact = True
        except resim.Mismatch as e:
            turns, exact = [], str(e)
            failed += 1
        rs = rows(rp)
        recs = []
        for i, r in enumerate(rs):
            t = turns[i] if i < len(turns) else None
            recs.append({**r, "prompt": t.prompt if t else None,
                         "reask_prompts": t.reask_prompts if t else [],
                         "choice": t.choice if t else None,
                         "equity": t.equity if t else None,
                         "break_even": t.break_even if t else None})
        path.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(path, "wt", encoding="utf-8") as fh:
            json.dump({"match_id": rp["match_id"], "seed": rp["seed"], "exact": exact,
                       "protocol": rp.get("protocol"), "decisions": recs},
                      fh, ensure_ascii=False, separators=(",", ":"))
        done += 1
    return {"frozen": done, "cached": skipped, "not_reproducible": failed}


def bet_calibration(decs: list[dict], bins: int = 10, min_n: int = 30) -> dict:
    """Win rate of hands that FACED a bet, by lance and cards-only equity bin.

    Cards-only equity ignores that a rival who bets usually holds a better
    hand than a random one, so facing a bet it overstates the chance to win
    (0.8-1.0 equity won only ~63% in elo-2). This table re-reads equity in
    the light of the bet, from what actually happened to hands that faced
    bets in this tournament's population of players. Sparse bins borrow
    from the lance's pooled rate."""
    acc: dict = {}
    for d in decs:
        q, ww = d.get("equity"), d.get("would_win")
        if not d["facing_bet"] or q is None or ww is None or d["stage"] == "mus":
            continue
        for key in ((d["stage"], min(int(q * bins), bins - 1)), (d["stage"], None)):
            w, n = acc.get(key, (0, 0))
            acc[key] = (w + bool(ww), n + 1)
    table = {}
    for (stage, b), (w, n) in acc.items():
        if b is None:
            continue
        pw, pn = acc[(stage, None)]
        k = max(0, min_n - n)                 # shrink sparse bins toward the lance rate
        table[(stage, b)] = round((w + k * pw / pn) / (n + k), 4)
    return table


def bet_equity(d: dict, table: dict, bins: int = 10) -> float | None:
    q = d.get("equity")
    if q is None or not d["facing_bet"]:
        return q
    return table.get((d["stage"], min(int(q * bins), bins - 1)), q)


def verdict(r: dict) -> dict:
    """How the decision turned out, scored without luck where possible.

    Answers to an envite (call or fold): the points the chosen answer earned
    minus what the other answer would have earned with the real cards. Any one
    answer is noisy (luck), but the AVERAGE over many answers is a fair
    measure of answering skill. We tested grading each answer by an equity
    threshold instead and rejected it: equity cannot see what the strong
    players read from the table, and it marked their (profitable) folds as
    mistakes. Equity is kept as context, not as a verdict.

    Open bets are classified by equity, which is well calibrated when no bet
    is faced: bluff (< 1/3), value (>= 2/3), middle; an open pass with
    equity >= 2/3 is a slow-play.
    """
    q, be, a = r.get("equity"), r.get("break_even"), r.get("action")
    v = {"verdict": None, "gain": None, "bet_eq": None}
    s, ww = r.get("stake") or 0, r.get("would_win")
    if (r["facing_bet"] and r.get("phase") == "ENVITE" and a in ("quiero", "no-quiero")
            and s > 0 and be is not None and ww is not None):
        p = max(1, round(s * (1 - 2 * be)))       # what folding concedes
        call, fold = (s if ww else -s), -p
        g = (call - fold) if a == "quiero" else (fold - call)
        v["gain"] = g
        v["verdict"] = "gained" if g > 0 else "cost" if g < 0 else "even"
    elif not r["facing_bet"] and q is not None:
        if a in AGGR:
            v["bet_eq"] = "bluff" if q < 1 / 3 else "value" if q >= 2 / 3 else "middle"
        elif a == "paso" and q >= 2 / 3:
            v["bet_eq"] = "slowplay"
    return v


def _common_head(prompts: list[str]) -> str:
    if not prompts:
        return ""
    head = os.path.commonprefix(prompts)
    cut = head.rfind("\n")              # keep whole lines in the shared head
    return head[:cut + 1] if cut > 0 else ""


COLS = ["id", "match", "hand", "seat", "model", "opponent", "harness", "effort", "stage",
        "facing", "band", "position", "pressure", "kind", "action", "public", "reason",
        "retries", "equity", "equity_bet", "break_even", "would_win", "verdict", "gain", "bet_eq",
        "points", "cards", "status", "is_llm", "partner_last", "seed", "has_prompt", "stake", "lance_won"]


def build(tournament: str, out: Path) -> dict:
    """Write explorer.json and prompts/<match>.json from the frozen cache."""
    out = Path(out)
    (out / "prompts").mkdir(parents=True, exist_ok=True)
    rows_out, n_prompts = [], 0
    matches = []
    for path in sorted((CACHE / tournament).glob("*.json.gz")):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            matches.append(json.load(fh))
    table = bet_calibration([d for m in matches for d in m["decisions"]
                             if m.get("exact") is True])
    for m in matches:
        decs = m["decisions"]
        for d in decs:
            d["equity_bet"] = bet_equity(d, table)
        head = _common_head([d["prompt"] for d in decs if d.get("prompt")])
        tails = {}
        for i, d in enumerate(decs):
            did = f"{m['match_id']}#{i}"
            v = verdict(d)
            qb = d.get("equity_bet")
            band = (None if qb is None else
                    "weak" if qb < 1 / 3 else "strong" if qb >= 2 / 3 else "mid")
            rows_out.append([did, m["match_id"], d["hand"], d["seat"], d["model"], d["opponent"],
                             d["harness"], d["effort"], d["stage"], d["facing_bet"], band,
                             d["position"], d["pressure"], d["kind"], d["action"], d["public"],
                             d["reason"], d["retries"], d.get("equity"), d.get("equity_bet"), d.get("break_even"),
                             d.get("would_win"), v["verdict"], v["gain"], v["bet_eq"],
                             d["points_delta_mine"], d["cards"], d["status"], d["is_llm"],
                             d["partner_last"], m["seed"], bool(d.get("prompt")), d.get("stake"), d.get("lance_won")])
            if d.get("prompt"):
                n_prompts += 1
                tails[i] = {"prompt": d["prompt"][len(head):], "options": d["options"],
                            "choice": d.get("choice"),
                            "reasks": [p[len(head):] for p in d.get("reask_prompts") or []],
                            "retries": d.get("retry_detail") or []}
        (out / "prompts" / f"{m['match_id']}.json").write_text(
            json.dumps({"head": head, "decisions": tails}, ensure_ascii=False, separators=(",", ":")))
    (out / "explorer.json").write_text(json.dumps(
        {"tournament": tournament, "cols": COLS, "rows": rows_out,
         "calibration": {f"{k[0]}|{k[1]}": v for k, v in sorted(table.items())}},
        ensure_ascii=False, separators=(",", ":")))
    return {"decisions": len(rows_out), "with_prompt": n_prompts}


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Freeze prompts + equity for the trace explorer")
    ap.add_argument("tournament")
    ap.add_argument("--force", action="store_true", help="recompute cached matches")
    a = ap.parse_args()
    print(freeze(a.tournament, a.force))


if __name__ == "__main__":
    main()
