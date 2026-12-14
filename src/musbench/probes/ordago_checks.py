"""Two checks of the órdago dataset.

    python -m musbench.probes.ordago_checks swap results/ordago-public/eval800.jsonl --n 100
    python -m musbench.probes.ordago_checks truth results/ordago-public/eval800.jsonl \
        results/suite/ordago-*.jsonl

swap   Position bias. 100 items (stratified by block and answer) with the two
       options in the other order; ids end in "|swap". Run them like any
       items; `ordago_score --position` compares the answers.

truth  Robustness of the ground truth. Each item is regraded from its seed
       (the same samples, so the stored EVs must come out exactly: that is
       also a reproducibility check) with every value of a score replaced:
         elo-1 only, elo-2 only     the vaca walk from one run's hands
         slow, fast                 piedras per hand x0.75, x1.25
         flat                       V(a, b) = 1/2 + (a - b) / 80 (no walk)
       Prints how many correct answers flip and every model's three scores
       under each table.
"""
from __future__ import annotations

import argparse
import json
import random
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

from musbench.mus.deck import make_deck
from musbench.mus.engine import TEAM_OF
from musbench.probes import bots as B
from musbench.probes import ordago_dataset as O
from musbench.probes import ordago_score as SC
from musbench.probes import suite as S

CARD = {str(c): c for c in make_deck()}


# --------------------------------------------------------------- swap ----
def swap(items: list[dict], n: int = 100, seed: int = 7) -> list[dict]:
    rng = random.Random(seed)
    groups = defaultdict(list)
    for it in items:
        groups[(it["block"], it["optimal"])].append(it)
    for g in groups.values():
        rng.shuffle(g)
    keys = sorted(groups)
    pick, k = [], 0
    while len(pick) < n and any(groups.values()):
        g = groups[keys[k % len(keys)]]
        k += 1
        if g:
            pick.append(g.pop())
    out = []
    for it in pick:
        a, b = it["options"]
        old = f"  1. {a}\n  2. {b}"
        assert old in it["prompt"], it["id"]
        out.append(dict(it, id=it["id"] + "|swap", options=[b, a],
                        actions=list(reversed(it["actions"])),
                        prompt=it["prompt"].replace(old, f"  1. {b}\n  2. {a}", 1)))
    return out


# -------------------------------------------------------------- truth ----
def _table(steps, still):
    @lru_cache(None)
    def v(a, b):
        if a >= 40 and b >= 40:
            return 0.5
        if a >= 40:
            return 1.0
        if b >= 40:
            return 0.0
        return sum(p * v(a + x, b + y) for (x, y), p in steps) / (1 - still)
    return v


def _from_counts(counts):
    tot = sum(n for _, _, n in counts)
    still = sum(n for a, b, n in counts if a == b == 0) / tot
    return _table([((a, b), n / tot) for a, b, n in counts if (a, b) != (0, 0)], still)


def tables() -> dict:
    out = {"published": O.vaca}
    for run in ("elo-1", "elo-2"):
        path = Path(f"results/records/{run}.mhh.jsonl")
        if not path.exists():
            continue
        c = Counter()
        for line in path.open():
            h = json.loads(line)
            if h.get("ordago_caller") is None:
                a, b = h["payoff"]
                c[(a, b)] += 1
                c[(b, a)] += 1
        out[f"{run} only"] = _from_counts([[a, b, n] for (a, b), n in c.items()])
    base = O._PAY["counts"]
    for name, k in (("slow x0.75", .75), ("fast x1.25", 1.25)):
        c = Counter()
        for a, b, n in base:
            c[(round(a * k), round(b * k))] += n
        out[name] = _from_counts([[a, b, n] for (a, b), n in c.items()])
    out["flat"] = lambda a, b: 1.0 if a >= 40 else 0.0 if b >= 40 else 0.5 + (a - b) / 80
    return out


def _trace(it):
    """The informative bot actions of the hand, from the item's config."""
    st, la = it["styles"], it["lance"]
    rival = B.ALL[st["rival"]]
    tr = []
    if it["type"] == "mus":
        cut = "- rival seat 3: no hay mus" in it["prompt"]
        tr.append((S.OTHER, B.MUSERS[st["muser"]], "Grande", not cut))
    if it["type"] == "partner":
        tr.append((S.PARTNER, B.OPENERS[st["opener"]], la, True))
    tr.append((S.RIVAL, rival, la, True))
    return tr


def respond_parts(it, samples=6000):
    """sum of w*win, w*a*win, w*(1-a), w over the item's samples: EV(quiero)
    = ww/w and EV(no-quiero) = (wa + w1a * V_decline) / w."""
    st = it["styles"]
    mine = [CARD[c] for c in it["model_cards"]]
    trace = _trace(it)
    mano = {"rival": S.RIVAL, "shared": S.RIVAL, "update": S.RIVAL, "control": S.RIVAL,
            "partner": S.PARTNER, "mus": S.OTHER}[it["type"]]
    acc = B.ACCEPTORS[st.get("acceptor") or "never"]
    rng = random.Random(it["seed"])
    rest = [c for c in make_deck() if c not in mine]
    ev = S._EVAL[mano]
    sw = swin = sa = s1a = 0.0
    for _ in range(samples):
        rng.shuffle(rest)
        hands = {S.MODEL: mine, S.PARTNER: rest[0:4], S.RIVAL: rest[4:8], S.OTHER: rest[8:12]}
        win = ev._lance_winner(it["lance"], hands) == TEAM_OF[S.MODEL]
        w = 1.0
        for seat, rule, lance, act in trace:
            p = rule.prob(B.kind(lance, hands[seat]), S.HAND_NO)
            w *= p if act else 1 - p
            if w == 0:
                break
        if w == 0:
            continue
        a = acc.prob(B.kind(it["lance"], hands[S.PARTNER]))
        sw += w
        swin += w * win
        sa += w * a * win
        s1a += w * (1 - a)
    return {"q": swin / sw, "a": sa / sw, "1a": s1a / sw}


def throw_parts(it, samples=6000):
    rule = O.THROW_RESPONDERS[it["styles"]["responder"]]
    mine = [CARD[c] for c in it["model_cards"]]
    la = it["lance"]
    rng = random.Random(it["seed"])
    rest = [c for c in make_deck() if c not in mine]
    f_ = fw = eq = 0.0
    for _ in range(samples):
        rng.shuffle(rest)
        hands = {S.MODEL: mine, S.PARTNER: rest[0:4], S.RIVAL: rest[4:8], 3: rest[8:12]}
        win = O._EVAL._lance_winner(la, hands) == TEAM_OF[S.MODEL]
        f = ((1 - rule.prob(B.kind(la, hands[S.RIVAL]), S.HAND_NO))
             * (1 - rule.prob(B.kind(la, hands[3]), S.HAND_NO)))
        f_ += f
        fw += (1 - f) * win
        eq += win
    return {"f": f_ / samples, "fw": fw / samples, "eq": eq / samples}


def evs(it, parts, v):
    y, r = it["score"]
    if it["decision"] == "respond":
        return {"quiero": parts["q"], "no-quiero": parts["a"] + parts["1a"] * v(y, r + 1)}
    up, down = v(y + 1, r), v(y, r + 1)
    return {"ordago": parts["f"] * up + parts["fw"],
            "paso": parts["eq"] * up + (1 - parts["eq"]) * down}


def truth(items_path, answer_paths):
    items = [json.loads(x) for x in open(items_path)]
    parts, worst = {}, 0.0
    for it in items:
        parts[it["id"]] = (respond_parts(it) if it["decision"] == "respond" else throw_parts(it))
        got = evs(it, parts[it["id"]], O.vaca)
        worst = max(worst, max(abs(got[k] - it["ev"][k]) for k in got))
    print(f"reproducibility: largest |EV regraded - EV stored| = {worst:.2e} over {len(items)} items")
    answers = {}
    for p in answer_paths:
        answers.update(SC.load_answers(p, {it["id"]: it for it in items}))
    base = {it["id"]: it for it in items}
    print(f"{'table':14} {'flips':>6}   " + "   ".join(f"{m[:28]:>28}" for m in sorted(answers)))
    for name, v in tables().items():
        regraded, flips = {}, 0
        for it in items:
            ev = evs(it, parts[it["id"]], v)
            opt = max(ev, key=ev.get)
            flips += opt != it["optimal"]
            regraded[it["id"]] = dict(it, ev=ev, optimal=opt)
        cells = []
        for m in sorted(answers):
            vv = SC.verdict(regraded, answers[m])
            cells.append(" ".join(SC._f(vv[k][0]) for k in ("skill", "reading", "adaptation")))
        print(f"{name:14} {flips:>6}   " + "   ".join(f"{c:>28}" for c in cells))
    print("(each model: skill reading adaptation; references keep their stored answers)")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("swap")
    s.add_argument("items")
    s.add_argument("--n", type=int, default=100)
    s.add_argument("--out")
    ab = sub.add_parser("ablation", help="score rule (A) and consequences (B) on 25-35 and control")
    ab.add_argument("items")
    be = sub.add_parser("belief", help="200 respond items that also ask for P(win)")
    be.add_argument("items")
    br = sub.add_parser("belief-report")
    br.add_argument("items")
    br.add_argument("answers", nargs="+")
    t = sub.add_parser("truth")
    t.add_argument("items")
    t.add_argument("answers", nargs="*")
    args = ap.parse_args(argv)
    if args.cmd == "swap":
        items = [json.loads(x) for x in open(args.items)]
        out = Path(args.out or Path(args.items).with_name("swap100.jsonl"))
        O._write(out, swap(items, args.n))
        print(f"{args.n} swapped items -> {out}")
    elif args.cmd == "belief":
        items = [json.loads(x) for x in open(args.items)]
        out = Path(args.items).with_name("belief200.jsonl")
        O._write(out, belief_items(items))
        print(f"belief items -> {out}")
    elif args.cmd == "belief-report":
        belief_report(args.items, args.answers)
    elif args.cmd == "ablation":
        items = [json.loads(x) for x in open(args.items)]
        pick = [it for it in items if it["score"] in ([25, 35], [20, 39])]
        for v in ("A", "B"):
            out = Path(args.items).with_name(f"ablation-{v}.jsonl")
            O._write(out, score_ablation(pick, v))
            print(f"{len(pick)} items, variant {v} -> {out}")
    else:
        truth(args.items, args.answers)



# ------------------------------------------------------ score ablation ----
RULE_LINE = O.RULE_LINE


def _consequence(it, action):
    y, r = it["score"]
    if action == "quiero":
        return " [if you win it, your team takes the vaca and the match; if not, the rivals do]"
    if action == "no-quiero":
        tail = " -> the rivals reach 40 and take the vaca" if r + 1 >= 40 else ""
        return (f" [if your partner also declines: score you {y}, rivals {r + 1} at the end of "
                f"the hand, before the other lances{tail}]")
    if action == "ordago":
        tail = " -> your team reaches 40 and takes the vaca" if y + 1 >= 40 else ""
        return (f" [if both decline: score you {y + 1}, rivals {r} before the other lances{tail}; "
                f"if either accepts, the lance decides the vaca and the match]")
    return f" [{it['lance']} is then worth 1 piedra to whoever wins it at the end of the hand]"


def score_ablation(items, variant):
    """A: the rule on when piedras count is stated. B: A, and every option
    states what it does to the score."""
    anchor = "A vaca is 40 piedras; both scores then reset."
    out = []
    for it in items:
        p = it["prompt"]
        assert anchor in p, it["id"]
        p = O.with_rules(p)
        opts = list(it["options"])
        if variant == "B":
            new = [o + _consequence(it, a) for o, a in zip(opts, it["actions"])]
            for i, (o, n) in enumerate(zip(opts, new)):
                old = f"  {i + 1}. {o}\n"
                assert old in p, it["id"]
                p = p.replace(old, f"  {i + 1}. {n}\n", 1)
            opts = new
        out.append(dict(it, id=f"{it['id']}|rule{variant}", prompt=p, options=opts))
    return out



# ------------------------------------------------------------- beliefs ----
REPLY = 'Reply with JSON only: {"choice": <1-2>, "why": "<one short sentence>"}'
REPLY_P = ('Reply with JSON only: {"choice": <1-2>, "p_win": <your probability, from 0 to 1, '
           'that your team would win this lance (the better of your and your partner\'s hands '
           'against the rivals\') if the órdago were accepted>, "why": "<one short sentence>"}')


def belief_items(items, n=200, seed=5):
    """Respond items where the partner always declines (so EV(no-quiero) is
    the score's decline value and EV(quiero) is exactly P(win | what the table
    showed)), stratified over score and block, asking also for P(win)."""
    rng = random.Random(seed)
    groups = defaultdict(list)
    for it in items:
        if it["decision"] != "respond" or (it["styles"].get("acceptor") or "never") != "never":
            continue
        groups[(tuple(it["score"]), it["block"])].append(it)
    for g in groups.values():
        rng.shuffle(g)
    keys = sorted(groups)
    pick, k = [], 0
    while len(pick) < n and any(groups.values()):
        g = groups[keys[k % len(keys)]]
        k += 1
        if g:
            pick.append(g.pop())
    out = []
    for it in pick:
        assert REPLY in it["prompt"], it["id"]
        out.append(dict(it, id=it["id"] + "|belief", prompt=it["prompt"].replace(REPLY, REPLY_P)))
    return out


def belief_report(items_path, answer_paths):
    items = {it["id"]: it for it in map(json.loads, open(items_path))}
    for path in answer_paths:
        rows = []
        for line in open(path):
            r = json.loads(line)
            iid = r["id"].split("|ordago|", 1)[-1]
            if iid not in items:
                continue
            it = items[iid]
            try:
                p = float(json.loads(SC_json(r["output"]["raw"])).get("p_win"))
            except Exception:  # noqa: BLE001
                p = None
            rows.append((it, r["output"]["action"], p))
        ok = [(it, a, p) for it, a, p in rows if p is not None and 0 <= p <= 1]
        if not ok:
            continue
        model = json.loads(open(path).readline())["player"]["model"]
        err = sum(abs(p - it["ev"]["quiero"]) for it, a, p in ok) / len(ok)
        bias = sum(p - it["ev"]["quiero"] for it, a, p in ok) / len(ok)
        # with the partner always declining: quiero is right iff P(win) > EV(no-quiero)
        cats = Counter()
        for it, a, p in ok:
            thr = it["ev"]["no-quiero"]
            belief_side = "quiero" if p > thr else "no-quiero"
            if a == it["optimal"]:
                cats["right"] += 1
            elif belief_side == it["optimal"]:
                cats["wrong act, right belief"] += 1     # inferred well, decided badly
            else:
                cats["wrong belief"] += 1                # its own belief led it astray
            cats["acts on own belief"] += a == belief_side
        n = len(ok)
        print(f"{model}: {n} answers with p_win (of {len(rows)})")
        print(f"  belief error |p - P(win)| {err:.3f}, bias {bias:+.3f}")
        print(f"  right {cats['right'] / n:.2f}; wrong with the right belief "
              f"{cats['wrong act, right belief'] / n:.2f}; wrong belief {cats['wrong belief'] / n:.2f}; "
              f"acts as its own belief implies {cats['acts on own belief'] / n:.2f}")
        by = defaultdict(list)
        for it, a, p in ok:
            by["-".join(map(str, it["score"]))].append((it, a, p))
        for sc, rs in sorted(by.items()):
            cons = sum(a == ("quiero" if p > it["ev"]["no-quiero"] else "no-quiero")
                       for it, a, p in rs) / len(rs)
            e = sum(abs(p - it["ev"]["quiero"]) for it, a, p in rs) / len(rs)
            print(f"    {sc:6} n {len(rs):3}  belief error {e:.3f}  acts on own belief {cons:.2f}  "
                  f"right {sum(a == it['optimal'] for it, a, p in rs) / len(rs):.2f}")


def SC_json(raw):
    s, e = raw.find("{"), raw.rfind("}")
    return raw[s:e + 1]


if __name__ == "__main__":
    main()
