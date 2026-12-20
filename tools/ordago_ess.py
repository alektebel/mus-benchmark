"""Effective sample size of every v1 grade (2026-12-20). No model is called.

Respond items are graded with 6000 deals weighted by the bots' actions in the hand
(self-normalised importance sampling): ESS = (sum w)^2 / sum w^2. Throw items use
6000 unweighted deals (ESS = 6000). For both we recompute the grade with the item's
seed, check it reproduces the published values, and report z = margin / SE.

    python tools/ordago_ess.py      # -> results/ordago-review/ess.jsonl
"""
import json, random, sys
from multiprocessing import get_context
from musbench.mus.deck import make_deck
from musbench.probes import bots as B, ordago_dataset as O, suite as S
from musbench.probes.ordago_checks import CARD, _trace
from musbench.probes.ordago_regrade import _mano

ITEMS, OUT, N = "results/ordago-1.2/eval800.jsonl", "results/ordago-review/ess.jsonl", 6000


def ess_respond(it):
    mine = [CARD[c] for c in it["model_cards"]]
    trace = _trace(it)
    rng = random.Random(it["seed"])
    rest = [c for c in make_deck() if c not in mine]
    sw = sww = 0.0; nz = 0
    for _ in range(N):
        rng.shuffle(rest)
        hands = {S.MODEL: mine, S.PARTNER: rest[0:4], S.RIVAL: rest[4:8], S.OTHER: rest[8:12]}
        w = 1.0
        for seat, rule, lance, act in trace:
            p = rule.prob(B.kind(lance, hands[seat]), S.HAND_NO)
            w *= p if act else 1 - p
        sw += w; sww += w * w; nz += w > 0
    return sw * sw / sww, nz


def one(it):
    try:
        sc = tuple(it["score"])
        if it["decision"] == "throw":
            mine = [CARD[c] for c in it["model_cards"]]
            r = O.THROW_RESPONDERS[it["styles"]["responder"]]
            g = O.throw_grade(it["lance"], mine, [r, r], sc, samples=N, seed=it["seed"], rest=O.DECLINE_PAYS)
            ev = g["ev"]; ess, nz = float(N), N
        else:
            cfg = O._cfg(it); mine = [CARD[c] for c in it["model_cards"]]
            g = S.grade(cfg, mine, _trace(it), samples=N, seed=it["seed"], vd=O.vdf(sc, it["lance"], _mano(it)))
            ev = {"quiero": g["ev_quiero"], "no-quiero": g["ev_noquiero"]}
            ess, nz = ess_respond(it)
        diff = max(abs(ev[k] - it["ev"][k]) for k in it["ev"])
        return {"id": it["id"], "block": it["block"], "decision": it["decision"], "ess": ess, "nonzero": nz,
                "margin": it["margin"], "se": g["margin_se"], "z": it["margin"] / g["margin_se"] if g["margin_se"] else None,
                "reproduced": diff < 1e-5, "max_diff": diff}
    except Exception as e:
        return {"id": it["id"], "error": repr(e)}


if __name__ == "__main__":
    items = [json.loads(l) for l in open(ITEMS)]
    with get_context("fork").Pool(int(sys.argv[1]) if len(sys.argv) > 1 else 10) as pool:
        rows = pool.map(one, items, chunksize=4)
    with open(OUT, "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    print(len(rows), "rows;", sum("error" in r for r in rows), "errors")
