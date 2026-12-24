"""Score Tier A of the bot suite.

    python -m musbench.probes.report_suite results/suite/public.jsonl

Per model:
  skill     the headline: the share of the value of reading the rival that
            the model captures, in probability of winning the match:
            1 - regret(model) / regret(cards-only play) on the same spots.
            0 = plays as well as its cards alone, 1 = the oracle, below 0 =
            worse than ignoring the rival. Rises with better play by
            construction and weights each decision by what it is worth.
  score     balanced accuracy: the mean of the accuracy on spots whose
            correct answer is quiero and on those whose answer is no-quiero,
            so always folding or always calling scores 0.5
  read      balanced accuracy on the spots where the cards alone mislead
            (the decisions that need the bots read); cards-only play
            scores 0 here. Both scores need spots of both correct answers,
            and show "-" otherwise.
  regret    mean loss in probability of winning the match against the
            best answer (0 is perfect)
  sens      sensitivity to the rival: how much the answers depend on who
            the rival is once the own cards are accounted for, as a share
            of how much the oracle's answers do (0 = the cards alone explain
            them, 1 = as rival-dependent as the oracle). Direction-blind: a
            model that reads every rival backwards also scores 1, which is
            why it is read together with `read` (see `diagnose`).
broken down by level (1 easy, 2 medium, 3 hard) and by spot type.
Invalid answers (no usable reply after the re-asks) count as wrong and get
the regret of the worse answer; they are also counted separately.
"""
from __future__ import annotations

import json
import math
import random
import sys
from collections import defaultdict


# throwing an órdago is scored like answering one: the bold answer
# (órdago) plays the part of quiero, the quiet one (paso) of no-quiero
_BOLD = {"ordago": "quiero", "paso": "no-quiero"}


def flat(rec: dict) -> dict:
    """A decision record (or an older flat row) as the fields scored here."""
    if rec.get("schema") != "musbench.decision/1":
        return rec
    g, o, lab = rec["grading"], rec["output"], rec["labels"]
    if "ordago" in g.get("ev", {}):
        g = dict(g, ev={_BOLD[k]: v for k, v in g["ev"].items()},
                 optimal=_BOLD[g["optimal"]], cards_only=_BOLD[g["cards_only"]])
        o = dict(o, action=_BOLD.get(o["action"], o["action"]))
    return {"model": rec["attributes"]["gen_ai.request.model"], "valid": o["valid"],
            "action": o["action"], "optimal": g["optimal"], "margin": g["margin"],
            "regret": g["regret"], "mislead": g["mislead"], "level": lab["level"],
            "type": lab["type"], "lance": rec["situation"]["lance"],
            "co_regret": (g["ev"][g["optimal"]] - g["ev"][g["cards_only"]]
                          if g.get("ev") and g.get("cards_only") else None),
            "equity": g.get("equity"), "cards_only": g.get("cards_only"),
            "rival": (lab["type"], lab.get("rival"), lab.get("opener"),
                      lab.get("acceptor"), lab.get("muser")),
            "bot": lab.get("rival"), "axis": lab.get("axis"), "pair_id": lab.get("pair_id"),
            "member": lab.get("member"), "hist": lab.get("hist")}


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


# ------------------------------------------------------ sensitivity ----
# Conditional information between the answer and the rival given the own
# cards, I(A; R | C). The suite picks hands per bot, so cards and rival are
# correlated and binning the cards leaks: a card player with another
# threshold looks rival-dependent. Instead the card part is any monotone
# policy in the hand's equity (isotonic fit per lance), and the rival part is
# a monotone fit per (lance, rival) in either direction. The in-sample
# log-likelihood gain of the finer fit, minus its mean under rival labels
# shuffled within the lance (the overfitting floor), estimates the bits the
# answers carry about the rival. Divided by the same for the oracle's answers.
# Checks: any equity-threshold player 0.00, the oracle reversed 1.00, a
# card player with 15-30% random answers within about +-0.2 of 0.

def _pava(xs, ys):
    blocks = []
    for i in sorted(range(len(xs)), key=lambda i: xs[i]):
        blocks.append([ys[i], 1, [i]])
        while len(blocks) > 1 and blocks[-2][0] * blocks[-1][1] > blocks[-1][0] * blocks[-2][1]:
            s, c, ii = blocks.pop()
            blocks[-1][0] += s; blocks[-1][1] += c; blocks[-1][2] += ii
    fit = [0.0] * len(xs)
    for s, c, ii in blocks:
        for i in ii:
            fit[i] = s / c
    return fit


def _ll(idx, X, Y):
    f = _pava([X[i] for i in idx], [Y[i] for i in idx])
    out = 0.0
    for i, p in zip(idx, f):
        p = min(1 - 1e-9, max(1e-9, p))
        out += math.log2(p if Y[i] else 1 - p)
    return out


def _gain(L, Rs, X, Y, idx):
    by_l, by = defaultdict(list), defaultdict(list)
    for i in idx:
        by_l[L[i]].append(i); by[(L[i], Rs[i])].append(i)
    Xn = [-x for x in X]
    fine = sum(max(_ll(ii, X, Y), _ll(ii, Xn, Y)) for ii in by.values())
    return (fine - sum(_ll(ii, X, Y) for ii in by_l.values())) / len(idx)


def _floor(L, Rs, X, Y, idx, perms, rng):
    out = 0.0
    for _ in range(perms):
        Rp = list(Rs)
        for la in set(L[i] for i in idx):
            ii = [i for i in idx if L[i] == la]
            v = [Rs[i] for i in ii]; rng.shuffle(v)
            for i, x in zip(ii, v):
                Rp[i] = x
        out += _gain(L, Rp, X, Y, idx)
    return out / perms


def sensitivity(rows, boot=200, perms=10, seed=0):
    """(estimate, lo, hi) of the rival sensitivity, or None if not computable.
    Invalid answers are left out (they carry no policy). The overfitting
    floor is re-estimated inside every bootstrap sample, since repeated rows
    inflate both the fit and the floor."""
    rows = [r for r in rows if r["valid"] and r.get("equity") is not None]
    if len(rows) < 40:
        return None
    L = [r["lance"] for r in rows]; Rs = [r["rival"] for r in rows]
    X = [r["equity"] for r in rows]
    Y = [r["action"] == "quiero" for r in rows]
    O = [r["optimal"] == "quiero" for r in rows]
    rng = random.Random(seed)
    idx = list(range(len(rows)))

    def est(ii, n):
        o = _gain(L, Rs, X, O, ii) - _floor(L, Rs, X, O, ii, n, rng)
        y = _gain(L, Rs, X, Y, ii) - _floor(L, Rs, X, Y, ii, n, rng)
        return y / o if o > 0 else None
    point = est(idx, 5 * perms)
    if point is None:
        return None
    bs = sorted(v for v in (est([rng.choice(idx) for _ in idx], perms) for _ in range(boot))
                if v is not None)
    return point, bs[int(.025 * len(bs))], bs[int(.975 * len(bs)) - 1]


def diagnose(sens, read):
    """Where a model fails: does it use the rival, and in the right direction."""
    if sens is None or read is None:
        return "-"
    s, lo, _ = sens
    if lo <= 0:
        return "ignores the rival" if read < .5 else "reads little"
    if read >= .65:
        return "reads the rival"
    if read < .5:
        return "uses the rival, wrong way"
    return "uses the rival, half right"


def skill(rows):
    """1 - regret / cards-only regret; None if cards-only play is already
    perfect on these rows (nothing to gain from reading)."""
    if not rows or any(r.get("co_regret") is None for r in rows):
        return None
    base = sum(r["co_regret"] for r in rows)
    return None if base <= 0 else 1 - sum(_regret(r) for r in rows) / base


# ---------------------------------------------- distance to the Bayesian ----
BETA = 20.0     # softness of the Bayesian policy: a 0.05 EV gap -> 73/27, 0.2 -> 98/2


def _xent(r, action):
    """-log2 of the soft Bayesian policy's probability of `action` (None =
    invalid, scored as the worse answer). The soft policy picks the better
    answer with probability 1 / (1 + exp(-BETA * gap))."""
    gap = r["margin"]
    p_best = 1 / (1 + math.exp(-BETA * gap))
    right = action == r["optimal"]
    return -math.log2(p_best if right else 1 - p_best)


def kl_bits(rows):
    """Mean cross-entropy (bits) of the answers under the soft Bayesian
    policy: KL(model || soft Bayes) plus the model's own entropy. Lower is
    closer; it weighs a confident Bayesian answer missed far more than a
    close call missed."""
    if not rows:
        return None
    return sum(_xent(r, r["action"] if r["valid"] else None) for r in rows) / len(rows)


def kl_score(rows):
    """Note: with one answer per spot and a logistic soft policy, the gap
    between missing and hitting a spot is BETA * margin / ln 2, linear in
    the regret, so this score equals `skill` exactly. Kept as a check; a
    distance that adds information needs the model's stated probabilities.

    The same on a skill-like scale: 0 = cards-only play, 1 = the
    Bayesian (oracle) answers; below 0 = further than cards-only."""
    if not rows or any(r.get("cards_only") is None for r in rows):
        return None
    m = kl_bits(rows)
    c = sum(_xent(r, r["cards_only"]) for r in rows) / len(rows)
    o = sum(_xent(r, r["optimal"]) for r in rows) / len(rows)
    return None if c - o <= 0 else (c - m) / (c - o)


def skill_ci(rows, boot=1000, seed=0):
    rng = random.Random(seed)
    bs = sorted(v for v in (skill([rng.choice(rows) for _ in rows]) for _ in range(boot))
                if v is not None)
    return (bs[int(.025 * len(bs))], bs[int(.975 * len(bs)) - 1]) if bs else None


def line(name, rows):
    if not rows:
        return f"  {name:22} -"
    mis = [r for r in rows if r["mislead"]]
    b, rd = balanced(rows), balanced(mis) if mis else None
    reg = sum(_regret(r) for r in rows) / len(rows)
    inv = sum(not r["valid"] for r in rows)
    fb = "  - " if b is None else f"{b:4.2f}"
    sk = skill(rows)
    return (f"  {name:22} skill {'  -  ' if sk is None else f'{sk:+5.2f}'}  score {fb}  read {'  - ' if rd is None else f'{rd:4.2f}'} "
            f"(n{len(mis):<3d})  regret {reg:5.3f}  n{len(rows):<4d} invalid {inv}")


# ------------------------------------------------------------ verdict ----
CHANGING = {"shifter", "turncoat"}      # v1 bots that change style


def _boot(groups, stat, boot=1000, seed=0):
    rng = random.Random(seed)
    vals = sorted(v for v in (stat([x for _ in groups for x in rng.choice(groups)])
                              for _ in range(boot)) if v is not None)
    return (vals[int(.025 * len(vals))], vals[int(.975 * len(vals)) - 1]) if vals else None


def pair_score(rows):
    """Share of update pairs with both answers right. The two members'
    correct answers differ, so cards-only play and any constant answer
    score 0, the oracle 1."""
    by = defaultdict(list)
    for r in rows:
        by[r["pair_id"]].append(r)
    full = [v for v in by.values() if len(v) == 2]
    return (sum(all(_right(r) for r in v) for v in full) / len(full)) if full else None


def calibration(ev):
    """Evidence axis: mean of two accuracies against the Bayesian reading of
    the record shown. `hold`: spots where a face-value reader answers
    otherwise (do not over-react to a short record). `react`: spots where
    the cards alone answer otherwise (do use the record). Cards-only and
    face-value reading each pass one half: about 0.5; the Bayesian reader 1."""
    hold = [r for r in ev if r["cell"] and r["cell"][0]]
    react = [r for r in ev if r["mislead"]]
    if not hold or not react:
        return None
    acc = lambda rs: sum(_right(r) for r in rs) / len(rs)
    return (acc(hold) + acc(react)) / 2


def verdict(rows):
    """The three numbers of a model, each (value, lo, hi):
      skill   v1 spots and v1.1 update pairs (truth: the bots' real rules)
      static  rival sensitivity on v1 spots whose bots keep one style
      update  pair score on v1.1 update pairs
    plus the evidence axis (calibration, by record length)."""
    v1 = [r for r in rows if r["axis"] is None]
    static = [r for r in v1 if r["bot"] not in CHANGING]
    upd = [r for r in rows if r["axis"] == "update"]
    main_rows = v1 + upd
    out = {}
    sk = skill(main_rows)
    out["skill"] = None if sk is None else (sk, *(skill_ci(main_rows) or (None, None)))
    out["static"] = sensitivity(static)
    out["kl"] = out["kl_bits"] = out["kl_refs"] = None
    if main_rows:
        ks = kl_score(main_rows)
        rng = random.Random(1)
        bs = sorted(v for v in (kl_score([rng.choice(main_rows) for _ in main_rows])
                                for _ in range(1000)) if v is not None)
        out["kl"] = None if ks is None else (ks, bs[25], bs[974])
        kb = sorted(kl_bits([rng.choice(main_rows) for _ in main_rows]) for _ in range(1000))
        out["kl_bits"] = (kl_bits(main_rows), kb[25], kb[974])
        out["kl_refs"] = {who: sum(_xent(r, r[k]) for r in main_rows) / len(main_rows)
                          for who, k in (("oracle", "optimal"), ("cards-only", "cards_only"))}
    out["update"] = None
    if pair_score(upd) is not None:
        by = defaultdict(list)
        for r in upd:
            by[r["pair_id"]].append(r)
        out["update"] = (pair_score(upd), *_boot(list(by.values()), pair_score))
    ev = [r for r in rows if r["axis"] == "evidence"]
    out["calibration"] = None
    if calibration(ev) is not None:
        out["calibration"] = (calibration(ev), *_boot([[r] for r in ev], calibration))
    out["by_hist"] = {h: calibration([r for r in ev if r["hist"] == h]) for h in (3, 6, 12)}
    # the other half: throwing the órdago (throw.py)
    th = [r for r in rows if r["axis"] == "throw"]
    out["throw"] = None
    if th:
        fixed = [r for r in th if r["bot"] not in ("cowed", "emboldened")]
        moved = [r for r in th if r["bot"] in ("cowed", "emboldened")]
        sk = skill(th)
        out["throw"] = {"skill": None if sk is None else (sk, *(skill_ci(th) or (None, None))),
                        "static": sensitivity(fixed),
                        "update": skill(moved), "n": len(th),
                        "bluff": _rate([r for r in th if r["optimal"] == "quiero"
                                        and r.get("cards_only") == "no-quiero"])}
    return out


def _rate(rows):
    """Share of these spots answered right (e.g. the bluffs that pay)."""
    return (sum(_right(r) for r in rows) / len(rows), len(rows)) if rows else None


def print_verdict(paths):
    rows, seen = [], set()
    for p in paths:
        for line in open(p):
            if line.strip():
                rec = json.loads(line)
                if rec.get("id") in seen:          # the same decision in two files
                    continue
                seen.add(rec.get("id"))
                r = flat(rec)
                r["cell"] = rec.get("labels", {}).get("cell")
                rows.append(r)
    f = lambda t: "   -" if t is None else f"{t[0]:+.2f} [{t[1]:+.2f}, {t[2]:+.2f}]"
    print(f"{'model':34} {'skill':>22} {'bayes sensitivity':>22} {'update (pairs)':>22}   n")
    for m in sorted({r["model"] for r in rows}):
        rs = [r for r in rows if r["model"] == m]
        v = verdict(rs)
        print(f"{m:34} {f(v['skill']):>22} {f(v['static']):>22} {f(v['update']):>22}   {len(rs)}")
        k = v["kl_bits"]
        if k:
          print(f"{'':34} mean KL to the soft Bayesian policy: {k[0]:.3f} bits/decision "
              f"[{k[1]:.3f}, {k[2]:.3f}] (lower is better; oracle {v['kl_refs']['oracle']:.3f}, "
              f"cards-only {v['kl_refs']['cards-only']:.3f})")
        t = v.get("throw")
        if t:
            b = t["bluff"]
            upd = "-" if t["update"] is None else f"{t['update']:+.2f}"
            print(f"{'':34} THROW the órdago: skill {f(t['skill'])}  sensitivity {f(t['static'])}  "
                  f"vs changing rivals {upd}  "
                  f"bluffs found {'-' if b is None else f'{b[0]:.2f} of {b[1]}'}  n {t['n']}")
        if v["calibration"]:
            e = "  ".join(f"h{h} {'-' if x is None else f'{x:.2f}'}" for h, x in v["by_hist"].items())
            print(f"{'':34} evidence calibration {f(v['calibration'])}   by record length: {e}")


def main(paths):
    if paths and paths[0] == "--verdict":
        return print_verdict(paths[1:])
    rows = [flat(json.loads(line)) for p in paths for line in open(p) if line.strip()]
    for m in sorted({r["model"] for r in rows}):
        rs = [r for r in rows if r["model"] == m]
        print(f"\n{m}")
        print(line("ALL", rs))
        ci = skill_ci(rs)
        if ci:
            print(f"  skill 95% CI [{ci[0]:+.2f}, {ci[1]:+.2f}]")
        sens = sensitivity(rs)
        mis = [r for r in rs if r["mislead"]]
        rd = balanced(mis) if mis else None
        print("  sens   " + ("-" if sens is None else
                             f"{sens[0]:4.2f} [{sens[1]:.2f}, {sens[2]:.2f}]")
              + f"   -> {diagnose(sens, rd)}")
        for lv in (1, 2, 3):
            print(line(f"level {lv}", [r for r in rs if r["level"] == lv]))
        for t in ("rival", "partner", "shared", "mus"):
            print(line(f"type {t}", [r for r in rs if r["type"] == t]))
        for la in ("Grande", "Chica"):
            print(line(f"lance {la}", [r for r in rs if r["lance"] == la]))
    print("\nreferences: cards-only play -> skill 0, read 0.00; oracle -> skill 1; always fold or always call -> score 0.50")


if __name__ == "__main__":
    main(sys.argv[1:])
