"""History ablations for Órdago v1: does the model use the rivals' records?

Builds item files with the same grading and a changed prompt:

  none   the records block is removed and replaced by one line saying there
         are no records of these players
  swap   the records block comes from another item of the same block, lance and
         decision whose bot has a different style (same layout, wrong evidence)

Items: the 229 where the cards alone give the wrong answer (mislead) and a
control sample of the others (seeded). If a model reads the records, its
accuracy on the mislead items should fall without them and fall further with
the wrong ones; on the control items it should hold.

    python tools/ordago_ablation.py build [--control 120] [--seed 7]
    python tools/ordago_ablation.py score <answers.jsonl> ...
"""
from __future__ import annotations

import argparse
import json
import random
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / "results/ordago-1.2/eval800.jsonl"
OUT = ROOT / "results/ordago-ablation"
HEAD = re.compile(r"^Records of .*$", re.M)
DECISION = re.compile(r"^(Rival seat \d called |Lance: )", re.M)
NONE_LINE = "You have no records of these players from earlier hands."


def split(prompt: str) -> tuple[str, str, str]:
    """(before, records block, after). The block runs from the 'Records of' line
    up to the line that states the decision ('Rival seat N called ÓRDAGO ...'
    or 'Lance: ... No bet yet.')."""
    m = HEAD.search(prompt)
    if not m:
        raise ValueError("no records block")
    d = DECISION.search(prompt, m.end())
    if not d:
        raise ValueError("no decision line")
    return prompt[:m.start()], prompt[m.start():d.start()].rstrip("\n"), "\n" + prompt[d.start():]


def style(it):
    st = it["styles"]
    return st.get("rival") or st.get("responder")


def build(control: int, seed: int):
    items = [json.loads(l) for l in EVAL.open() if l.strip()]
    rng = random.Random(seed)
    mis = [i for i in items if i["mislead"]]
    rest = sorted((i for i in items if not i["mislead"] and i["block"] != "control"), key=lambda i: i["id"])
    pick = mis + rng.sample(rest, control)
    OUT.mkdir(parents=True, exist_ok=True)
    donors = {}
    for i in items:
        donors.setdefault((i["block"], i["lance"], i["decision"]), []).append(i)
    n = {"none": 0, "swap": 0}
    with (OUT / "none.jsonl").open("w") as fn, (OUT / "swap.jsonl").open("w") as fs:
        for it in pick:
            pre, block, post = split(it["prompt"])
            a = dict(it, prompt=pre + NONE_LINE + post, ablation="none")
            fn.write(json.dumps(a, ensure_ascii=False) + "\n"); n["none"] += 1
            cands = [d for d in donors[(it["block"], it["lance"], it["decision"])]
                     if style(d) != style(it) and split(d["prompt"])[1].count("\n") == block.count("\n")]
            if not cands:
                continue
            d = rng.choice(sorted(cands, key=lambda d: d["id"]))
            b = dict(it, prompt=pre + split(d["prompt"])[1] + post, ablation="swap", swap_from=d["id"])
            fs.write(json.dumps(b, ensure_ascii=False) + "\n"); n["swap"] += 1
    print(f"{len(mis)} mislead + {control} control; written {n} to {OUT}")


def score(paths):
    for p in paths:
        rows = [json.loads(l) for l in open(p) if l.strip()]
        ok = lambda r: bool(r["output"].get("valid")) and r["output"]["action"] == r["grading"]["optimal"]
        for lab, sub in (("mislead", [r for r in rows if r["grading"]["mislead"]]),
                         ("control", [r for r in rows if not r["grading"]["mislead"]])):
            if sub:
                print(f"{Path(p).name:55} {lab:8} {sum(map(ok, sub)) / len(sub):5.0%}  n={len(sub)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    b = sp.add_parser("build"); b.add_argument("--control", type=int, default=120); b.add_argument("--seed", type=int, default=7)
    s = sp.add_parser("score"); s.add_argument("paths", nargs="+")
    a = ap.parse_args()
    build(a.control, a.seed) if a.cmd == "build" else score(a.paths)
