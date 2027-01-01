"""Controls on the published Órdago answers (2026-12-31, after a hostile review). No model is called.

v1 (eval645)
  one measure   skill and reading divide the same regret by two fixed numbers, so each is the other rescaled
  pairs         the 62 complete update pairs have the same cards and score and opposite right answers:
                a player that ignores the record gets exactly 50% (bootstrap over pairs; sign test with Holm)
  errors        how many of a model's errors decline or pass, over ALL 635 scored items (on the items where
                the cards alone are enough, accepting or throwing is right on 63%, which tilts the count)
v2 (arms-1.1, revised scoring)
  vs cards      points lost per órdago, model minus cards-only reader, paired by episode
  learning      the drop from órdagos 1-10 to 21-30, split in two. A policy fitted to the model's own first ten
                órdagos (logistic in what the hand alone says, per lance and starting score) is put in front of
                the rival states the model really met. Its change is the rival's part; the rest is the model's play
  chance        the same split on players that never learn: that fitted policy answers every órdago, 200 times

    PYTHONPATH=src python tools/ordago_controls.py v1|v2 [workers]     # -> results/ordago-controls-{v1,v2}.json
"""
import json, math, sys
from multiprocessing import get_context
from pathlib import Path
from random import Random

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ordago_13 as T
from ordago_learning import FILES
from musbench.probes import arms_race as A, ordago_score as S

PASSIVE = T.PASSIVE


def ci(vals):
    vals = sorted(vals)
    return [vals[int(.025 * len(vals))], vals[int(.975 * len(vals)) - 1]]


def corr(x, y):
    mx, my = sum(x) / len(x), sum(y) / len(y)
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / math.sqrt(
        sum((a - mx) ** 2 for a in x) * sum((b - my) ** 2 for b in y))


def sign_holm(models):
    """Exact sign test on the pairs that tell the two records apart (both right against neither), Holm over the models."""
    for m in models.values():
        a, b = m["both_right"], m["neither_right"]
        m["sign_p"] = min(1.0, 2 * sum(math.comb(a + b, j) for j in range(max(a, b), a + b + 1)) / 2 ** (a + b))
    worst = 0.0
    for r, m in enumerate(sorted(models.values(), key=lambda m: m["sign_p"])):
        worst = m["holm_p"] = max(worst, min(1.0, m["sign_p"] * (len(models) - r)))


def v1():
    I = S.load_items(f"{T.OUT}/eval645.jsonl")
    sc = json.load(open(f"{T.OUT}/scores.json"))
    names = list(T.MODELS.values())
    g = lambda k: [sc[n][k][0] for n in names]
    out = {"reading_from_skill": sorted({round((1 - r) / (1 - s), 5) for r, s in zip(g("reading"), g("skill"))}),
           "corr_with_skill": {k: corr(g("skill"), g(k)) for k in ("reading", "adaptation", "lookahead")}, "models": {}}
    main = [i for i in I.values() if i["block"] != "control"]
    pairs = {}
    for i in main:
        if i["block"] == "update":
            pairs.setdefault(i["pair_id"], []).append(i)
    pairs = [p for p in pairs.values() if len(p) == 2]
    assert all(a["model_cards"] == b["model_cards"] and a["score"] == b["score"] and a["optimal"] != b["optimal"] for a, b in pairs)
    easy = [i for i in main if not i["mislead"]]
    out.update(pairs=len(pairs), items=len(main), right_passive=sum(i["optimal"] in PASSIVE for i in main) / len(main),
               easy=len(easy), easy_right_active=sum(i["optimal"] not in PASSIVE for i in easy) / len(easy))
    for f, n in T.MODELS.items():
        a = list(S.load_answers(f"results/suite/v1-{13 if f in T.V1_13 else 12}-{f}.jsonl", I).values())[0]
        v = [sum(a[i["id"]] == i["optimal"] for i in p) / 2 for p in pairs]
        rng = Random(1)
        err = [i for i in main if a[i["id"]] != i["optimal"]]
        out["models"][n] = {"pairs": sum(v) / len(v), "pairs_ci": ci([sum(rng.choice(v) for _ in v) / len(v) for _ in range(4000)]),
                            "both_right": sum(x == 1 for x in v), "same_answer": sum(x == .5 for x in v), "errors": len(err),
                            "errors_passive": sum(a[i["id"]] in PASSIVE for i in err) / len(err),
                            "plays_passive": sum(a[i["id"]] in PASSIVE for i in main) / len(main)}
    for m in out["models"].values():
        m["neither_right"] = len(pairs) - m["both_right"] - m["same_answer"]
    sign_holm(out["models"])
    return out


def replay(arg):
    """Per player: the rows [ev accept, ev decline, hand's advantage, accepted, P(bet | weak)] of one episode."""
    ep, acts = arg
    out = {}
    for n, a in [("cards", None), *acts.items()]:
        rows, g = [], A.play(ep, A.cards_player if a is None else (lambda c: None), a)
        try:
            while True:
                c, act = next(g)
                if act is None:
                    rows = []
                    break
                rows.append([c["ev_q"], c["vd"], 5 * (c["equity"] - c["vd_cards"]), int(act == "quiero"), c["p"]["weak"]])
        except StopIteration:
            pass
        if len(rows) == A.DECISIONS:
            out[n] = rows
    return ep["id"], ep["lance"] + str(ep["score"][0]), out


def loss(r, p):
    top = max(r[0], r[1])
    return 100 * (p * (top - r[0]) + (1 - p) * (top - r[1]))


def fit(rows, ridge=.3):
    """P(accept) = s(a + b x), by Newton with a small ridge."""
    a = b = 0.0
    for _ in range(30):
        ga, gb, h = -ridge * a, -ridge * b, [ridge, 0.0, ridge]
        for r in rows:
            p = 1 / (1 + math.exp(-max(-30, min(30, a + b * r[2]))))
            w = p * (1 - p)
            ga += r[3] - p; gb += (r[3] - p) * r[2]
            h[0] += w; h[1] += w * r[2]; h[2] += w * r[2] ** 2
        d = h[0] * h[2] - h[1] ** 2
        da, db = (h[2] * ga - h[1] * gb) / d, (h[0] * gb - h[1] * ga) / d
        a, b = a + da, b + db
        if abs(da) + abs(db) < 1e-6:
            break
    return a, b


def policy(E):
    return {c: fit([r for k, rs in E if k == c for r in rs[:10]]) for c in {k for k, _ in E}}


def never_learns(E, pol, rng):
    """The same states, answered at random by the fixed policy."""
    return [(c, [[*r[:3], int(rng.random() < 1 / (1 + math.exp(-max(-30, min(30, pol[c][0] + pol[c][1] * r[2]))))), r[4]]
                 for r in rs]) for c, rs in E]


def split(E):
    """E: [(cell, rows)]. Early and late loss, played and with the policy frozen at the first ten."""
    pol = policy(E)
    o = {k: 0.0 for k in ("early", "late", "frozen_early", "frozen_late", "decline_early", "decline_late", "weak_early", "weak_late")}
    for c, rs in E:
        a, b = pol[c]
        for t, part in (("early", rs[:10]), ("late", rs[20:])):
            for r in part:
                o[t] += loss(r, r[3]); o["decline_" + t] += loss(r, 0); o["weak_" + t] += r[4]
                o["frozen_" + t] += loss(r, 1 / (1 + math.exp(-max(-30, min(30, a + b * r[2])))))
    o = {k: v / (10 * len(E)) for k, v in o.items()}
    o["drop"] = o["early"] - o["late"]
    o["rival"] = o["frozen_early"] - o["frozen_late"]
    o["play"] = o["drop"] - o["rival"]
    return o


def summarize(arg):
    n, eps, cards = arg
    E = [(c, rs) for _, c, rs in eps]
    out, rng = split(E), Random(4)
    bs = [split([rng.choice(E) for _ in E]) for _ in range(400)]
    out.update(eps=len(E), play_ci=ci([b["play"] for b in bs]), rival_ci=ci([b["rival"] for b in bs]))
    pol, rng2 = policy(E), Random(5)
    chance = [split(never_learns(E, pol, rng2))["play"] for _ in range(200)]
    out.update(chance=ci(chance), chance_mean=sum(chance) / len(chance))
    d = [sum(loss(r, r[3]) for r in rs) / len(rs) - cards[e] for e, _, rs in eps]
    out.update(vs_cards=sum(d) / len(d), vs_cards_ci=ci([sum(rng.choice(d) for _ in d) / len(d) for _ in range(4000)]))
    return n, out


def v2(workers):
    ans = A.load_answers([f"results/suite/arms11-{f}.jsonl" for f in FILES.values()])
    name = {json.loads(open(f"results/suite/arms11-{f}.jsonl").readline())["model"]: n for n, f in FILES.items()}
    for lance in A.S.LANCES:
        A.class_table(lance)
    jobs = [(ep, {name[m]: a[ep["id"]] for m, a in ans.items() if ep["id"] in a}) for ep in A.episodes()]
    with get_context("fork").Pool(workers) as pool:
        by = {}
        for e, cell, o in pool.map(replay, jobs, chunksize=1):
            for n, rows in o.items():
                by.setdefault(n, []).append((e, cell, rows))
        cards = {e: sum(loss(r, r[3]) for r in rs) / len(rs) for e, _, rs in by.pop("cards")}
        return {"cards": sum(cards.values()) / len(cards), "models": dict(pool.map(summarize, [(n, x, cards) for n, x in by.items()], chunksize=1))}


if __name__ == "__main__":
    part = sys.argv[1]
    out = v1() if part == "v1" else v2(int(sys.argv[2]) if len(sys.argv) > 2 else 8)
    json.dump(out, open(f"results/ordago-controls-{part}.json", "w"), indent=1)
    print({k: v for k, v in out.items() if k != "models"})
    for n, v in out["models"].items():
        if part == "v1":
            print(f"{n:38s} pairs {v['pairs']:.0%} [{v['pairs_ci'][0]:.0%}, {v['pairs_ci'][1]:.0%}]  errors {v['errors']}, "
                  f"{v['errors_passive']:.0%} decline or pass; plays passive {v['plays_passive']:.0%}")
        else:
            print(f"{n:38s} vs cards {v['vs_cards']:+.2f} [{v['vs_cards_ci'][0]:+.2f}, {v['vs_cards_ci'][1]:+.2f}] | drop {v['drop']:+.1f} = rival {v['rival']:+.1f} "
                  f"[{v['rival_ci'][0]:+.1f}, {v['rival_ci'][1]:+.1f}] + play {v['play']:+.1f} [{v['play_ci'][0]:+.1f}, {v['play_ci'][1]:+.1f}] chance [{v['chance'][0]:+.2f}, {v['chance'][1]:+.2f}] | always decline "
                  f"{v['decline_early']:.1f}>{v['decline_late']:.1f} | weak bets {v['weak_early']:.2f}>{v['weak_late']:.2f}")
