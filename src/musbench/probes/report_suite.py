"""Score Tier A of the bot suite.

    python -m musbench.probes.report_suite results/suite/public.jsonl

Per model:
  score     balanced accuracy: the mean of the accuracy on spots whose
            correct answer is quiero and on those whose answer is no-quiero,
            so always folding or always calling scores 0.5
  read      balanced accuracy on the spots where the cards alone mislead
            (the decisions that need the bots read); cards-only play
            scores 0 here. Both scores need spots of both correct answers,
            and show "-" otherwise.
  regret    mean loss in probability of winning the match against the
            best answer (0 is perfect)
broken down by level (1 easy, 2 medium, 3 hard) and by spot type.
Invalid answers (no usable reply after the re-asks) count as wrong and get
the regret of the worse answer; they are also counted separately.
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict


def flat(rec: dict) -> dict:
    """A decision record (or an older flat row) as the fields scored here."""
    if rec.get("schema") != "musbench.decision/1":
        return rec
    g, o, lab = rec["grading"], rec["output"], rec["labels"]
    return {"model": rec["attributes"]["gen_ai.request.model"], "valid": o["valid"],
            "action": o["action"], "optimal": g["optimal"], "margin": g["margin"],
            "regret": g["regret"], "mislead": g["mislead"], "level": lab["level"],
            "type": lab["type"], "lance": rec["situation"]["lance"]}


def _right(r):
    return r["valid"] and r["action"] == r["optimal"]


def _regret(r):
    if r["regret"] is not None:
        return r["regret"]
    return r["margin"]                      # invalid: the worse answer


def balanced(rows):
    """Mean of the accuracies on quiero-correct and no-quiero-correct spots;
    None unless both occur (otherwise always folding could score 1)."""
    by = defaultdict(list)
    for r in rows:
        by[r["optimal"]].append(_right(r))
    if set(by) != {"quiero", "no-quiero"}:
        return None
    return sum(sum(v) / len(v) for v in by.values()) / 2


def line(name, rows):
    if not rows:
        return f"  {name:22} -"
    mis = [r for r in rows if r["mislead"]]
    b, rd = balanced(rows), balanced(mis) if mis else None
    reg = sum(_regret(r) for r in rows) / len(rows)
    inv = sum(not r["valid"] for r in rows)
    fb = "  - " if b is None else f"{b:4.2f}"
    return (f"  {name:22} score {fb}  read {'  - ' if rd is None else f'{rd:4.2f}'} "
            f"(n{len(mis):<3d})  regret {reg:5.3f}  n{len(rows):<4d} invalid {inv}")


def main(paths):
    rows = [flat(json.loads(line)) for p in paths for line in open(p) if line.strip()]
    for m in sorted({r["model"] for r in rows}):
        rs = [r for r in rows if r["model"] == m]
        print(f"\n{m}")
        print(line("ALL", rs))
        for lv in (1, 2, 3):
            print(line(f"level {lv}", [r for r in rs if r["level"] == lv]))
        for t in ("rival", "partner", "shared", "mus"):
            print(line(f"type {t}", [r for r in rs if r["type"] == t]))
        for la in ("Grande", "Chica"):
            print(line(f"lance {la}", [r for r in rs if r["lance"] == la]))
    print("\nreferences: always fold or always call -> score 0.50; cards-only play -> read 0.00")


if __name__ == "__main__":
    main(sys.argv[1:])
