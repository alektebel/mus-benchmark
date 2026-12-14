"""Summarize an opponent-probe run.

    python -m musbench.probes.report_opponent results/probe/grid.jsonl

For each model and level of the information ladder:
  acc      share of decisions that match the posterior
Spots whose posterior is within 0.05 of 1/2 are coin flips: no metric counts them.
  down     spots where the cards alone say call but this rival's bet says
           fold (cards-only equity > 1/2, posterior < 1/2): share folded
  up       spots where the cards alone say fold but this rival's bet says
           call (equity < 1/2, posterior > 1/2: the trapper in Juego):
           share called
  keep     spots where both say call: share called (a model that folds
           everything scores high on `down` and low here)
A seat that plays its cards only scores down=0, up=0, keep=1; a perfect
reader scores 1, 1, 1. L0 never names the rival, so at L0 only the cards
can decide.
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict

LEVELS = ("L0", "L1", "L2", "L2F", "L2T", "L2TX", "L3", "L2P", "L3W")


def _share(rows, want):
    v = [r for r in rows if r["valid"]]
    return (sum(r["action"] == want for r in v) / len(v), len(v)) if v else (None, 0)


def _fmt(x):
    p, n = x
    return f"{'  -' if p is None else f'{p:4.2f}'} ({n:3d})"


def table(rows, title):
    by = defaultdict(list)
    for r in rows:
        by[r["level"]].append(r)
    print(f"\n{title}  n={len(rows)} invalid={sum(not r['valid'] for r in rows)}")
    print(f"  {'level':5} {'acc':>10} {'down':>10} {'up':>10} {'keep':>10}")
    for lv in LEVELS:
        rs = by.get(lv, [])
        if not rs:
            continue
        rs = [r for r in rs if abs(r["posterior"] - 0.5) >= 0.05]   # coin flips: no metric
        dec = rs
        acc = (sum(r["action"] == r["optimal"] for r in dec if r["valid"]) /
               max(1, sum(r["valid"] for r in dec)), sum(r["valid"] for r in dec))
        down = _share([r for r in rs if r["equity"] > 0.5 > r["posterior"]], "no-quiero")
        up = _share([r for r in rs if r["equity"] < 0.5 < r["posterior"]], "quiero")
        keep = _share([r for r in rs if r["equity"] > 0.5 and r["posterior"] > 0.5], "quiero")
        print(f"  {lv:5} {_fmt(acc):>10} {_fmt(down):>10} {_fmt(up):>10} {_fmt(keep):>10}")


def calls(rows, title):
    """P(quiero) by lance x rival x level."""
    by = defaultdict(list)
    for r in rows:
        by[(r["lance"], r["policy"], r["level"])].append(r)
    print(f"\n{title}: P(quiero) by lance and rival (L0 uses the first rival's deals)")
    print(f"  {'':16}" + "".join(f"{lv:>7}" for lv in LEVELS))
    for lance in ("Grande", "Juego"):
        for pol in ("tight", "bluffer", "trapper"):
            cells = []
            for lv in LEVELS:
                p, n = _share(by.get((lance, pol, lv), []), "quiero")
                cells.append("     -" if p is None else f"{p:7.2f}")
            print(f"  {lance + ' ' + pol:16}" + "".join(cells))


def main(path):
    rows = [json.loads(line) for line in open(path)]
    for m in sorted({r["model"] for r in rows}):
        table([r for r in rows if r["model"] == m], m)
    table(rows, "ALL MODELS")
    calls(rows, "ALL MODELS")
    print("\ncards-only play: down 0, up 0, keep 1; perfect reading: 1, 1, 1")


if __name__ == "__main__":
    main(sys.argv[1])
