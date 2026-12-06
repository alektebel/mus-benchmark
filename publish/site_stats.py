"""Per-model numbers for the Spanish benchmark site (publish/leaderboard_site).

Everything here is measured: from the engine (cards, lances, points), the
match logs (tokens, latency, cost, re-asks) and the frozen explorer rows
(equity, points gained per answer). Nothing comes from an LLM judge.

    stats = build(cfg, ledger, rated, full_replays, games, res, explorer_rows)
"""
from __future__ import annotations

import json
import math
import re
import statistics
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AGGR = {"envido", "y-yo", "reenvido", "ordago"}
LANCES = ["Grande", "Chica", "Pares", "Juego"]
OPEN_WEIGHTS = ("qwen", "jev", "typesafe")


def _ci(xs):
    """mean and 95% half-width (normal approximation)."""
    if not xs:
        return None, None
    m = sum(xs) / len(xs)
    if len(xs) < 2:
        return m, None
    return m, 1.96 * statistics.stdev(xs) / math.sqrt(len(xs))


def _pct(a, b):
    return round(a / b, 4) if b else None


def _usage(cfg, ledger):
    """cost, tokens, latency per roster model from results/<tournament>/**.json."""
    norm = lambda sp: re.sub(r"^(claude-cli|anthropic):", "claude:", sp or "")  # noqa: E731
    spec2id = {norm(v["spec"]): k for k, v in cfg["models"].items()}
    clean = {(norm(r.get("spec_a")), norm(r.get("spec_b")), r.get("seed")) for r in ledger
             if r.get("tournament") == cfg.get("tournament")
             and r.get("status") in ("done", "finished")}
    acc = defaultdict(lambda: defaultdict(float))
    for f in (ROOT / "results" / (cfg.get("tournament") or "")).rglob("*.json"):
        try:
            d = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict) or "agents" not in d or len(d.get("models") or []) != 4:
            continue
        specs = [norm(x) for x in d["models"]]
        if (specs[0], specs[1], d.get("seed")) not in clean:
            continue
        seen = set()
        for a in d["agents"]:
            mid = spec2id.get(specs[a["seat"]])
            if mid is None:
                continue
            c = acc[mid]
            if mid not in seen:
                c["matches"] += 1
                seen.add(mid)
            for k in ("decisions", "calls", "tokens_in", "tokens_out", "cost_usd", "reasks"):
                c[k] += float(a.get(k) or 0)
    return acc


def build(cfg, ledger, rated, full, games, res, xrows) -> dict:
    models = [r["model"] for r in res["rows"]]
    usage = _usage(cfg, ledger)
    out = {m: {} for m in models}

    # ---- head-to-head from mirrored games
    h2h = defaultdict(lambda: [0, 0, 0])          # (row, col) -> wins, losses, draws
    for g in games:
        x, y, s = g["x"], g["y"], g["score"]
        h2h[(x, y)][0 if s == 1 else 1 if s == 0 else 2] += 1
        h2h[(y, x)][1 if s == 1 else 0 if s == 0 else 2] += 1

    # ---- per replay: hands, positions, latency, órdagos, caught bluffs
    hands_n = defaultdict(int)
    pos_gain = defaultdict(lambda: {"mano": [], "postre": []})
    lat = defaultdict(list)
    ordagos = defaultdict(int)
    caught = defaultdict(lambda: [0, 0])               # calls vs rival weak bets
    lance_w = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for rp in full:
        seats = {s["seat"]: s["model"] for s in rp["seats"]}
        for h in rp["hands"]:
            gain = h.get("gain") or [0, 0]
            mano_team = (h.get("mano") or 0) % 2
            lances = h.get("lances") or {}
            for team in (0, 1):
                m = seats[team]
                hands_n[m] += 1
                d = gain[team] - gain[1 - team]
                pos_gain[m]["mano" if team == mano_team else "postre"].append(d)
                for L in LANCES:
                    if lances.get(L) is not None:
                        lance_w[m][L][1] += 1
                        lance_w[m][L][0] += lances[L] == team
            prev_t = None
            last_bet: dict[str, dict] = {}
            for e in h["events"]:
                t = e.get("t")
                m = seats.get(e.get("seat"))
                if not e.get("auto") and m is not None and t is not None and prev_t is not None:
                    lat[m].append(max(0.0, t - prev_t))
                if t is not None:
                    prev_t = t
                if e.get("auto"):
                    continue
                a = e.get("action")
                L = e.get("lance") or e.get("stage")
                if a == "ordago":
                    ordagos[m] += 1
                if e.get("facing_bet") and a in ("quiero", "no-quiero"):
                    b = last_bet.get(L)
                    if b and b["team"] != e.get("team") and (b.get("strength") is not None
                                                             and b["strength"] < 1 / 3):
                        caught[m][1] += 1
                        caught[m][0] += a == "quiero"
                if a in AGGR:
                    last_bet[L] = {"team": e.get("team"), "strength": e.get("strength")}

    # ---- explorer rows: style and answers
    by = defaultdict(list)
    for r in xrows:
        if r["status"] in ("done", "finished", None):
            by[r["model"]].append(r)
    for m in models:
        rs = by.get(m, [])
        mus = [r for r in rs if r["kind"] in ("mus", "no hay mus")]
        open_env = [r for r in rs if r["stage"] in LANCES and not r["facing"]
                    and r["action"] in AGGR | {"paso"}]
        bets = [r for r in open_env if r["action"] in AGGR]
        bluffs = [r for r in bets if r["bet_eq"] == "bluff"]
        ans = [r for r in rs if r["facing"] and r["action"] in ("quiero", "no-quiero")
               and r["stage"] in LANCES]
        gains = [r["gain"] for r in rs if r["gain"] is not None]
        g_mean, g_pm = _ci(gains)
        by_lance = {}
        for L in LANCES:
            gl = [r["gain"] for r in rs if r["gain"] is not None and r["stage"] == L]
            mu, pm = _ci(gl)
            by_lance[L] = {"gain": mu, "pm": pm, "n": len(gl),
                           "won": _pct(*lance_w[m][L])}
        # decision curve: P(bet | equity decile) on open decisions
        curve = []
        for b in range(10):
            pool = [r for r in open_env if r["equity"] is not None
                    and min(int(r["equity"] * 10), 9) == b]
            curve.append({"n": len(pool),
                          "p": _pct(sum(r["action"] in AGGR for r in pool), len(pool))})
        llm_dec = len(rs)
        retries = sum(r["retries"] or 0 for r in rs)
        u = usage.get(m, {})
        ls = sorted(lat.get(m, []))
        out[m] = {
            "hands": hands_n[m], "decisions": llm_dec,
            "style": {
                "corta_mus": _pct(sum(r["kind"] == "no hay mus" for r in mus), len(mus)),
                "envites": _pct(len(bets), len(open_env)),
                "ordagos100": round(100 * ordagos[m] / hands_n[m], 2) if hands_n[m] else None,
                "acepta": _pct(sum(r["action"] == "quiero" for r in ans), len(ans)),
                "faroles": _pct(len(bluffs), len(bets)),
                "farol_gana": _pct(sum(bool(r.get("lance_won")) for r in bluffs
                                       if r.get("lance_won") is not None),
                                   sum(r.get("lance_won") is not None for r in bluffs)),
                "pilla": _pct(*caught[m]),
                "gain": g_mean, "gain_pm": g_pm, "gain_n": len(gains),
                "acierto": _pct(sum((r["action"] == "quiero") == bool(r["would_win"])
                                    for r in ans if r["would_win"] is not None),
                                sum(r["would_win"] is not None for r in ans)),
            },
            "n": {"mus": len(mus), "open": len(open_env), "bets": len(bets),
                  "bluffs": len(bluffs), "answers": len(ans), "pilla": caught[m][1]},
            "by_lance": by_lance,
            "pos": {k: {"mean": _ci(v)[0], "pm": _ci(v)[1], "n": len(v)}
                    for k, v in pos_gain[m].items()},
            "curve": curve,
            "exec": {
                "retries": retries, "retry_rate": _pct(retries, llm_dec),
                "fallbacks": 0,
                "lat_p50": ls[len(ls) // 2] if ls else None,
                "lat_p95": ls[min(len(ls) - 1, int(len(ls) * 0.95))] if ls else None,
                "tok_out": (u["tokens_out"] / u["decisions"]) if u.get("tokens_out") else None,
                "tok_in": (u["tokens_in"] / u["decisions"]) if u.get("tokens_in") else None,
                "cost_match": (u["cost_usd"] / u["matches"]) if u.get("cost_usd") else None,
            },
            "open": any(k in m.lower() for k in OPEN_WEIGHTS),
            "baseline": m in ("random", "heuristic"),
        }
    return {"models": out,
            "h2h": {f"{a}|{b}": v for (a, b), v in h2h.items()},
            "games": len(games),
            "decisions": sum(len(v) for v in by.values())}
