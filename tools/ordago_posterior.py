"""v1 graded twice: with the bots' hidden rules, and with what the record supports (2026-12-31, second hostile review).

The published regret uses the probabilities the bots really play with. A model sees twelve past hands. Here every item is
valued again with the posterior predictive rule of the Bayesian reader (uniform prior on each hand class, "no change" or
"one change of style"), on fresh deals: another seed than the grade's, 6,000 deals, and 30,000 more where the two options
are within 2 points. The two gradings are the two ends of what a reader could know: everything about the rival, or nothing
before the record. No model is called.

    PYTHONPATH=src python tools/ordago_posterior.py values [workers]   # -> results/ordago-posterior-values.json (about a minute)
    PYTHONPATH=src python tools/ordago_posterior.py report             # -> results/ordago-posterior.json
"""
import json, sys
from multiprocessing import get_context
from pathlib import Path
from random import Random

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ordago_13 as T
from ordago_controls import ci, sign_holm
from musbench.probes import ordago_dataset as O, ordago_score as S
from musbench.probes.ordago_checks import CARD, _trace

VALUES = "results/ordago-posterior-values.json"
NEAR = .02


def posterior(arg):
    """Value of each option for a reader that knows only the record."""
    it, n, shift = arg
    mine = [CARD[c] for c in it["model_cards"]]
    score, seed, lance = tuple(it["score"]), it["seed"], it["lance"]
    if it["decision"] == "throw":
        rule = O.THROW_RESPONDERS[it["styles"]["responder"]]
        recs = (O._throw_record(rule, lance, seed + 1), O._throw_record(rule, lance, seed + 3))
        ev = O.throw_grade(lance, mine, tuple(O.bayes(rule, r, lance) for r in recs), score, samples=n,
                           seed=seed + shift, rest=O.DECLINE_PAYS)["ev"]
        return it["id"], shift, ev
    cfg = O._cfg(it)
    if it["block"] == "update":
        change = O.B.ALL[it["styles"]["pair"].split("~")[0]]
        rule = O.B.ALL[it["styles"]["rival"]]
        rules = {rule.name: O.bayes(rule, O.T.record(rule, lance, seed + 1, 12, change.cuts(12)), lance)}
    else:
        rules = O._reader(O.bayes, O._respond_records(cfg, seed), seed)
    g = O.S.grade(cfg, mine, _trace(it), samples=n, seed=seed + shift, rules=rules, vd=O.vdf(score, cfg.lance, cfg.mano))
    return it["id"], shift, {"quiero": g["ev_quiero"], "no-quiero": g["ev_noquiero"]}


gap = lambda ev: max(ev.values()) - min(ev.values())
best = lambda ev: max(ev, key=ev.get)
regret = lambda ev, a: max(ev.values()) - ev.get(a, min(ev.values()))


def values(workers):
    items = list(S.load_items("results/ordago-1.2/eval800.jsonl").values())
    by = {i["id"]: i for i in items}
    with get_context("fork").Pool(workers) as pool:
        ev = {k: v for k, _, v in pool.imap_unordered(posterior, [(i, 6000, 77) for i in items], chunksize=4)}
        near = [k for k, v in ev.items() if gap(v) < NEAR]
        more = {}
        for k, _, v in pool.imap_unordered(posterior, [(by[k], 15000, s) for k in near for s in (501, 502)], chunksize=2):
            more.setdefault(k, []).append(v)
    for k, (a, b) in more.items():
        ev[k] = {o: (a[o] + b[o]) / 2 for o in a}
    json.dump({k: {o: round(x, 5) for o, x in ev[k].items()} for k in sorted(ev)}, open(VALUES, "w"), indent=0)
    print(len(ev), "items,", len(near), "near ties refined")


def report():
    ev = json.load(open(VALUES))
    I2, I = S.load_items("results/ordago-1.2/eval800.jsonl"), S.load_items(f"{T.OUT}/eval645.jsonl")
    main = [i for i in I.values() if i["block"] != "control"]
    wrong = [i for i in main if i["mislead"]]
    cards = {i["id"]: i["references"].get("cards", i["optimal"]) for i in main}
    P = {}
    for i in main:
        if i["block"] == "update":
            P.setdefault(i["pair_id"], []).append(i)
    P = [p for p in P.values() if len(p) == 2]
    opp = [p for p in P if best(ev[p[0]["id"]]) != best(ev[p[1]["id"]])]
    paired = {i["id"] for p in P for i in p}
    units = P + [[i] for i in main if i["id"] not in paired]      # the two items of a pair are resampled together
    med = lambda v: 100 * sorted(v)[len(v) // 2]
    mean = lambda f, X: 100 * sum(map(f, X)) / len(X)
    out = {"reader_800": sum(best(ev[k]) == i["optimal"] for k, i in I2.items()),
           "reader_645": sum(best(ev[k]) == i["optimal"] for k, i in I.items()),
           "cards_wrong": len(wrong), "cards_wrong_under2": sum(gap(ev[i["id"]]) < .02 for i in wrong),
           "cards_wrong_under5": sum(gap(ev[i["id"]]) < .05 for i in wrong), "cards_wrong_true_under5": sum(gap(i["ev"]) < .05 for i in wrong),
           "cards_wrong_gap": [mean(lambda i: gap(i["ev"]), wrong), mean(lambda i: gap(ev[i["id"]]), wrong)],
           "pairs": len(P), "pairs_opposite": len(opp),
           "pair_gap_median": [med([gap(i["ev"]) for p in P for i in p]), med([gap(ev[i["id"]]) for p in P for i in p])],
           "right_passive": sum(best(ev[i["id"]]) in T.PASSIVE for i in main) / len(main),
           "cards_loss": [mean(lambda i: regret(i["ev"], cards[i["id"]]), main), mean(lambda i: regret(ev[i["id"]], cards[i["id"]]), main)],
           "models": {}}
    zero, rest = [i for i in wrong if i["score"] == [0, 0]], [i for i in wrong if i["score"] != [0, 0]]
    L = {k: [i for i in main if sum(i["references"].get(r, i["optimal"]) != i["optimal"] for r in ("cards", "myopic", "static")) == k] for k in (0, 2)}
    L["cards_right"], L["cards_wrong"] = [i for i in main if not i["mislead"]], wrong      # easy and hard by the cards alone
    ans = {}

    def balanced(a, X):
        h = [[a[i["id"]] == i["optimal"] for i in X if (i["optimal"] in T.PASSIVE) == s] for s in (True, False)]
        return 50 * sum(sum(v) / len(v) for v in h)

    for f, n in T.MODELS.items():
        a = ans[n] = list(S.load_answers(f"results/suite/v1-{13 if f in T.V1_13 else 12}-{f}.jsonl", I).values())[0]
        rng = Random(3)
        res = {"loss": [mean(lambda i: regret(i["ev"], a[i["id"]]), main), mean(lambda i: regret(ev[i["id"]], a[i["id"]]), main)]}
        for k, e in (("true", lambda i: i["ev"]), ("record", lambda i: ev[i["id"]])):
            x = [[100 * (regret(e(i), a[i["id"]]) - regret(e(i), cards[i["id"]])) for i in u] for u in units]
            draws = [rng.choices(x, k=len(x)) for _ in range(2000)]
            res["vs_cards_" + k] = [sum(map(sum, x)) / len(main), *ci([sum(map(sum, d)) / sum(map(len, d)) for d in draws])]
        err = [i for i in main if a[i["id"]] != best(ev[i["id"]])]
        res["errors_passive"] = sum(a[i["id"]] in T.PASSIVE for i in err) / len(err)
        v = [sum(a[i["id"]] == best(ev[i["id"]]) for i in p) for p in opp]
        res.update(both_right=sum(x == 2 for x in v), neither_right=sum(x == 0 for x in v), pairs=sum(v) / 2 / len(v))
        res["away_minus_00"] = balanced(a, rest) - balanced(a, zero)
        out["models"][n] = res
    sign_holm(out["models"])
    # hard against easy items with the two actions weighted the same: do the larger models only win by declining more?
    big, small = ("GPT-6.3 Astra", "Claude Fable 5.2", "Claude Opus 5.5"), ("Claude Haiku 5.5", "Qwen 3.8 27B")
    d = lambda X: sum(balanced(ans[n], X) for n in big) / 3 - sum(balanced(ans[n], X) for n in small) / 2
    rng = Random(1)
    out["strong_minus_weak"] = {k: [d(X), *ci([d([rng.choice(X) for _ in X]) for _ in range(1000)])] for k, X in L.items()}
    out["items_00"], out["items_away"] = len(zero), len(rest)
    json.dump(out, open("results/ordago-posterior.json", "w"), indent=1)
    print({k: v for k, v in out.items() if k != "models"})
    for n, m in out["models"].items():
        print(f"{n:38s} loss {m['loss'][0]:.1f} | {m['loss'][1]:.1f}  minus cards {m['vs_cards_true'][0]:+.1f} [{m['vs_cards_true'][1]:+.1f}, {m['vs_cards_true'][2]:+.1f}] | "
              f"{m['vs_cards_record'][0]:+.1f} [{m['vs_cards_record'][1]:+.1f}, {m['vs_cards_record'][2]:+.1f}]  pairs {m['pairs']:.0%} holm {m['holm_p']:.4f}  "
              f"errors passive {m['errors_passive']:.0%}  away-00 {m['away_minus_00']:+.0f}")


if __name__ == "__main__":
    values(int(sys.argv[2]) if len(sys.argv) > 2 else 10) if sys.argv[1] == "values" else report()
