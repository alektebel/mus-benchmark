"""Reference players for the bot suite: how far a seat gets on the same
spots with no reading, with the shortcuts seen in model traces, and with
Bayesian reading of exactly the records the model is shown.

    python -m musbench.probes.baselines [--per-config 8] [--salt public]

Players (each answers every spot of the suite):
  always-quiero, always-no-quiero   no decision at all
  cards-only                        accept iff the cards alone win > 1/2
  exemplar                          accept iff its hand class is at least the
                                    best class the rival bet with in the
                                    record (cards-only if it never bet);
                                    the "my hand beats both hands it bet
                                    with" shortcut in the E4 traces
  bayes-pooled                      estimates every bot's rule from its 12
                                    recorded hands (Beta(1,1) per hand class)
                                    and answers on the posterior that implies
  bayes-recent                      the same from the 6 most recent hands only
  oracle                            the true rules: the grading itself

Spots are kept only when a Bayesian reader (pooled, or recent for a bot
that changes rule) reaches the true answer, so that reader is the ceiling
by construction; the pooled reader still misses rule changes.

The estimates use only what the prompt shows. Records are stratified (4
hands per class) and faithful, so a pooled reader recovers each one-rule
bot up to smoothing; rules that change at hand 7 need recency.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict

from musbench.probes import bots as B, suite as S
from musbench.probes.report_suite import balanced

PLAYERS = ("always-quiero", "always-no-quiero", "cards-only", "exemplar",
           "bayes-pooled", "bayes-recent", "oracle")
_ORDER = {"weak": 0, "mid": 1, "strong": 2}


_record_rows = S.record_rows
estimate = S.estimate


def exemplar(cfg: S.Config, sp: dict, rows: dict) -> str:
    _, rec = rows[cfg.rival]
    bet = [r["cls"] for r in rec if r["act"]]
    if not bet:
        return sp["grade"]["cards_only"]
    mine = B.kind(cfg.lance, sp["hands"][S.MODEL])
    return "quiero" if _ORDER[mine] >= max(_ORDER[c] for c in bet) else "no-quiero"


def answers(sp: dict, samples: int = 3000) -> dict:
    cfg, g = sp["cfg"], sp["grade"]
    rows = _record_rows(cfg, sp["seed"])
    out = {"always-quiero": "quiero", "always-no-quiero": "no-quiero",
           "cards-only": g["cards_only"], "oracle": g["optimal"],
           "exemplar": exemplar(cfg, sp, rows)}
    for name, recent in (("bayes-pooled", False), ("bayes-recent", True)):
        est = {n: estimate(rule, rs, recent) for n, (rule, rs) in rows.items()}
        e = S.grade(cfg, sp["hands"][S.MODEL], sp["trace"], samples=samples,
                    seed=sp["seed"], rules=est)
        out[name] = e["optimal"]
    return out


PLAYERS11 = ("always-quiero", "always-no-quiero", "cards-only", "plug-in", "bayes-pooled",
             "bayes-recent", "bayes-changepoint", "oracle")


def answers11(sp: dict, samples: int = 3000) -> dict:
    """v1.1 reference players. Each reads only the record the prompt shows
    for the rival; the partner's rule is taken as known (it never varies)."""
    from musbench.probes import suite11 as T
    cfg, g, rec = sp["cfg"], sp["grade"], sp["record"]
    rule = B.ALL[cfg.rival]
    out = {"always-quiero": "quiero", "always-no-quiero": "no-quiero",
           "cards-only": g["cards_only"], "oracle": g["optimal"]}
    readers = {"plug-in": S.estimate(rule, rec, a=T.PLUGIN_A),
               "bayes-pooled": S.estimate(rule, rec),
               "bayes-recent": T.recent_estimate(rule, rec),
               "bayes-changepoint": T.cp_estimate(rule, rec)}
    for name, est in readers.items():
        e = S.grade(cfg, sp["hands"][S.MODEL], sp["trace"], samples=samples,
                    seed=sp["seed"], rules={rule.name: est})
        out[name] = e["optimal"]
    return out


def main11(salt: str = "public"):
    from musbench.probes import suite11 as T
    from musbench.probes.report_suite import calibration, pair_score, skill
    rows = []
    for sp in T.all_spots(salt):
        g = sp["grade"]
        ev = {"quiero": g["ev_quiero"], "no-quiero": g["ev_noquiero"]}
        best = max(ev.values())
        for player, a in answers11(sp).items():
            rows.append({"model": player, "valid": True, "action": a, "optimal": g["optimal"],
                         "regret": best - ev[a], "margin": g["margin"],
                         "co_regret": best - ev[g["cards_only"]], "axis": sp["cfg"].type,
                         "pair_id": sp.get("pair_id"), "hist": len(sp["record"]),
                         "cell": list(sp["cell"]), "mislead": g["cards_only"] != g["optimal"]})
    print(f"{'player':18} {'update pairs':>12} {'update skill':>12}   calibration (all; h3 / h6 / h12)")
    for p in PLAYERS11:
        rs = [r for r in rows if r["model"] == p]
        up = [r for r in rs if r["axis"] == "update"]
        ev = [r for r in rs if r["axis"] == "evidence"]
        f = lambda x: "   -" if x is None else f"{x:+.2f}"
        hs = " / ".join(f(calibration([r for r in ev if r["hist"] == h])) for h in (3, 6, 12))
        print(f"{p:18} {f(pair_score(up)):>12} {f(skill(up)):>12}   {f(calibration(ev))}; {hs}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--per-config", type=int, default=8)
    ap.add_argument("--salt", default="public")
    ap.add_argument("--out", default=None, help="write one row per spot and player")
    ap.add_argument("--suite", default="v1", choices=("v1", "v1.1"))
    args = ap.parse_args(argv)
    if args.suite == "v1.1":
        return main11(args.salt)
    rows = []
    for cfg in S.configs():
        for sp in S.spots(cfg, args.per_config, args.salt):
            g = sp["grade"]
            best = max(g["ev_quiero"], g["ev_noquiero"])
            for player, a in answers(sp).items():
                ev = g["ev_quiero"] if a == "quiero" else g["ev_noquiero"]
                rows.append({"model": player, "valid": True, "action": a,
                             "optimal": g["optimal"], "margin": g["margin"],
                             "regret": round(best - ev, 4), "mislead": sp["cell"][0],
                             "level": cfg.level, "type": cfg.type, "lance": cfg.lance,
                             "config": cfg.key, "i": sp["i"]})
    if args.out:
        with open(args.out, "w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
    by = defaultdict(list)
    for r in rows:
        by[r["model"]].append(r)
    print(f"{'player':18} {'score':>6} {'read':>6} {'regret':>7}   by level (score / read)")
    for p in PLAYERS:
        rs = by[p]
        mis = [r for r in rs if r["mislead"]]
        lv = []
        for L in (1, 2, 3):
            x = [r for r in rs if r["level"] == L]
            b, rd = balanced(x), balanced([r for r in x if r["mislead"]])
            lv.append(f"L{L} {'  - ' if b is None else f'{b:.2f}'}/{'  - ' if rd is None else f'{rd:.2f}'}")
        b, rd = balanced(rs), balanced(mis)
        reg = sum(r["regret"] for r in rs) / len(rs)
        print(f"{p:18} {'  - ' if b is None else f'{b:6.2f}'} {'  - ' if rd is None else f'{rd:6.2f}'} "
              f"{reg:7.3f}   " + "  ".join(lv))


if __name__ == "__main__":
    main()
