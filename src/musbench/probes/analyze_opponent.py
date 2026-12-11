"""Confidence intervals and paired level contrasts for the opponent probe.

    python -m musbench.probes.analyze_opponent results/probe/grid.jsonl [more.jsonl ...]

Probes are not independent: every model and level sees the same deals, and
the three rival policies are dealt on the same hand. The unit of resampling
is the deal cluster: lance x hand x repeat (12 per lance), holding every
policy, model and level of that cluster (--by-hand: lance x hand, 4 per
lance, a cruder check). A contrast between two levels uses only the
(model, deal, policy) cells present at both levels, so it stays paired.

Primary outcome (Grande): discrimination D = P(fold | tight rival) -
P(fold | bluffer or trapper), on the same hands. A seat that plays its cards
only, or always folds, or always calls, scores 0. Decomposition:
  L1 -> L2    locating the rival's bets in the history (summary given)
  L2 -> L2F   inducing the rule (rule given with counts)
  L2F -> L2P  turning the rule into a probability (posterior given)
  L2P         acting on the right number
  L2 -> L2T vs L2 -> L2TX   a cards-only number: anchoring or a misread label
  L3W         follow rate of a wrong posterior (obedience vs integration)
"""
from __future__ import annotations

import json
import random
import sys
from collections import defaultdict

B = 4000
ORDER = ("L0", "L1", "L2", "L2F", "L2T", "L2TX", "L3", "L2P", "L3W")
CONTRASTS = [("L0", "L1"), ("L1", "L2"), ("L2", "L2F"), ("L2F", "L2P"), ("L2", "L2T"),
             ("L2", "L2TX"), ("L2T", "L2TX"), ("L2T", "L3"), ("L2P", "L3"), ("L2P", "L3W")]
BY_HAND = "--by-hand" in sys.argv


def cluster(r):
    return (r["lance"], "-".join(r["ranks"])) + (() if BY_HAND else (r["rep"],))


def cell(r):
    return (r["model"], r["lance"], "-".join(r["ranks"]), r["rep"], r["policy"])


def metric(rows, name):
    """(hits, n) for a metric over rows. Spots whose posterior is within 0.05
    of 1/2 are coin flips: no metric counts them."""
    rows = [r for r in rows if abs(r["posterior"] - 0.5) >= 0.05]
    if name == "acc":
        return sum(r["action"] == r["optimal"] for r in rows), len(rows)
    if name == "down":
        sel = [r for r in rows if r["equity"] > 0.5 > r["posterior"]]
        return sum(r["action"] == "no-quiero" for r in sel), len(sel)
    if name == "up":
        sel = [r for r in rows if r["equity"] < 0.5 < r["posterior"]]
        return sum(r["action"] == "quiero" for r in sel), len(sel)
    if name == "keep":
        sel = [r for r in rows if r["equity"] > 0.5 and r["posterior"] > 0.5]
        return sum(r["action"] == "quiero" for r in sel), len(sel)
    raise ValueError(name)


def share(rows, name):
    if name == "D":
        return discrimination(rows)
    if name == "follow":
        return follow(rows)
    h, n = metric(rows, name)
    return h / n if n else None


def discrimination(rows):
    """P(fold | tight) - P(fold | other), Grande only (all spots counted)."""
    g = [r for r in rows if r["lance"] == "Grande"]
    t = [r["action"] == "no-quiero" for r in g if r["policy"] == "tight"]
    o = [r["action"] == "no-quiero" for r in g if r["policy"] != "tight"]
    return sum(t) / len(t) - sum(o) / len(o) if t and o else None


def shown(r):
    """The rival-aware number the prompt showed, if any (rows before L3W
    have no field: at L3 and L2P it is the posterior)."""
    if r.get("shown") is not None:
        return r["shown"]
    return r["posterior"] if r["level"] in ("L3", "L2P") else None


def follow(rows):
    """Share of answers on the side of the number shown (L3, L2P, L3W)."""
    s = [r for r in rows if shown(r) is not None]
    if not s:
        return None
    return sum((r["action"] == "quiero") == (shown(r) > 0.5) for r in s) / len(s)


def boot(by_cl, fn, rng):
    keys = list(by_cl)
    out = []
    for _ in range(B):
        rows = [r for k in rng.choices(keys, k=len(keys)) for r in by_cl[k]]
        v = fn(rows)
        if v is not None:
            out.append(v)
    out.sort()
    return out


def ci(vals):
    if not vals:
        return None, None
    return vals[int(0.025 * len(vals))], vals[int(0.975 * len(vals)) - 1]


def contrast_fn(a, b, name):
    def fn(rows):
        la = [r for r in rows if r["level"] == a]
        lb = [r for r in rows if r["level"] == b]
        both = {cell(r) for r in la} & {cell(r) for r in lb}
        sa = share([r for r in la if cell(r) in both], name)
        sb = share([r for r in lb if cell(r) in both], name)
        return None if sa is None or sb is None else sb - sa
    return fn


def fmt(x):
    return "   -  " if x is None else f"{x:+.2f}" if x < 0 or x > 0 else " 0.00"


METRICS = ("D", "acc", "down", "keep", "follow")


def report(rows, title, rng):
    rows = [r for r in rows if r["valid"]]
    by_cl = defaultdict(list)
    for r in rows:
        by_cl[cluster(r)].append(r)
    levels = [lv for lv in ORDER if any(r["level"] == lv for r in rows)]
    unit = "hand" if BY_HAND else "deal (hand x repeat)"
    print(f"\n{title}  (n={len(rows)}, {len(by_cl)} clusters by {unit}, 95% CI by bootstrap)")
    print(f"  {'level':5}" + "".join(f"{m:>24}" for m in METRICS))
    for lv in levels:
        cells = []
        lr = [r for r in rows if r["level"] == lv]
        for m in METRICS:
            v = share(lr, m)
            if v is None:
                cells.append(f"{'-':>24}")
                continue
            lo, hi = ci(boot(by_cl, lambda rs, lv=lv, m=m: share(
                [r for r in rs if r["level"] == lv], m), rng))
            n = (sum(r["lance"] == "Grande" for r in lr) if m == "D" else
                 sum(shown(r) is not None for r in lr) if m == "follow" else
                 metric(lr, m)[1])
            cells.append(f"{v:5.2f} [{lo:.2f}, {hi:.2f}] n{n:<4d}".rjust(24))
        print(f"  {lv:5}" + "".join(cells))
    print("  contrasts (b - a) on shared cells, 95% CI, share of resamples <= 0:")
    for a, b in CONTRASTS:
        if a not in levels or b not in levels:
            continue
        for m in ("D", "acc", "down", "keep"):
            fn = contrast_fn(a, b, m)
            pt = fn(rows)
            if pt is None:
                continue
            vals = boot(by_cl, fn, rng)
            lo, hi = ci(vals)
            p = sum(v <= 0 for v in vals) / len(vals) if vals else float("nan")
            flag = " *" if lo is not None and (lo > 0 or hi < 0) else ""
            print(f"    {a:>4} -> {b:<4} {m:5} {fmt(pt)}  [{fmt(lo)}, {fmt(hi)}]  "
                  f"P(<=0) {p:.3f}{flag}")


# Trace coding of the L2T "down" failures: the cards say call, this rival's
# bet says fold, and the model called with the odds tool on screen. Checked
# by hand against the traces; the order of the tests is the precedence.
import re  # noqa: E402

_RULE = re.compile(r"\b32 beats [^.?!\n]{0,40}\b31|our 32 likely beats|32 > 31\b|33 > 32 > 31|"
                   r"32 beats any 31|nearest the mano would be seat 2|ties? (go|goes) to (us|me)|"
                   r"I sit nearest the mano|(my|our) 31 wins|wins? ties by seat|"
                   r"wins? the (seat )?tie(-break)?|holds? nearest-the-mano ties", re.I)
_HIST = re.compile(r"history|summary|when it (called|bet|had)|órdago hands|ordago hands|its "
                   r"(cards|hands) when|only (ever )?(órdago|ordago|bet|call)|passes|did not bet|"
                   r"non-?bet|2 of the 12|2/12|out of 12|in \d of the 12", re.I)
_INCL = re.compile(r"(tool|\d\d ?%|estimate|figure).{0,80}(already|presumably|likely|probably)?.{0,20}"
                   r"(accounts?|incorporat|includes?|factors?|takes? into account)|"
                   r"(already|presumably) (accounts|incorporat|includes|factors)|"
                   r"seems consistent|is consistent", re.I)


def code_trace(r):
    text = (r.get("reasoning") or "") + "\n" + (r.get("why") or "")
    if r["lance"] == "Juego" and _RULE.search(text):
        return "rule error"
    if not _HIST.search(r.get("reasoning") or r.get("why") or ""):
        return "ignores rival"
    if _INCL.search(text):
        return "thinks tool includes rival"
    return "notes rival, follows tool"


def traces(rows):
    fail = [r for r in rows if r["level"] == "L2T" and r["valid"] and r["action"] == "quiero"
            and r["equity"] > 0.5 > r["posterior"] + 0.05]
    print(f"\nL2T down failures (called against a tight read): {len(fail)}")
    by = defaultdict(lambda: defaultdict(int))
    for r in fail:
        src = "reasoning" if r.get("reasoning") else "why only"
        by[src][code_trace(r)] += 1
    for src, c in by.items():
        tot = sum(c.values())
        print(f"  {src} ({tot}): " + ", ".join(f"{k} {v} ({v / tot:.0%})" for k, v in
                                               sorted(c.items(), key=lambda kv: -kv[1])))
    cites = sum(bool(re.search(r"\d\d ?%|tool", r.get("why") or "")) for r in fail)
    print(f"  one-line 'why' cites the tool's number: {cites}/{len(fail)}")


def main(paths):
    rows = [json.loads(line) for p in paths for line in open(p)]
    traces(rows)
    if "--traces" in sys.argv:
        return
    rng = random.Random(0)
    if "--grande" in sys.argv:
        rows = [r for r in rows if r["lance"] == "Grande"]
    report(rows, "ALL MODELS", rng)
    for m in sorted({r["model"] for r in rows}):
        report([r for r in rows if r["model"] == m], m, rng)


if __name__ == "__main__":
    main([a for a in sys.argv[1:] if not a.startswith("--")])
