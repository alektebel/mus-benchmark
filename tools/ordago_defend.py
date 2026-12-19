"""Defend (or not) the benchmark's answer on a list of items, by Monte Carlo
under changed assumptions (2026-12-20). No model is called.

For each item: the published values (en paso rest of the hand, vaca from the
824-hand random walk); an independent re-estimate by rejection sampling with
another seed (bots' actions drawn, deals kept only when they match the hand,
paired 95% interval of quiero minus no-quiero); the betting grading (both
bounds, from results/ordago-betting); and the vaca random walk with piedras
per hand scaled by 0.6 and 1.4 (human hands may pay less or more).
An answer is "defended" when it holds in every scenario.

    python tools/ordago_defend.py results/ordago-review/all8-wrong.json
"""
import json, random, sys
from functools import lru_cache
from multiprocessing import get_context
from musbench.mus.deck import make_deck
from musbench.mus.engine import TEAM_OF
from musbench.probes import bots as B, ordago_dataset as O, suite as S
from musbench.probes.ordago_checks import CARD, _trace
from musbench.probes.ordago_regrade import _mano

ITEMS = "results/ordago-1.2/eval800.jsonl"
SCALES = (0.6, 1.4)


def scaled_vaca(s):
    steps = {}
    still = 0.0
    tot = O._TOTAL
    for a, b, n in O._PAY["counts"]:
        k = (round(a * s), round(b * s))
        if k == (0, 0):
            still += n / tot
        else:
            steps[k] = steps.get(k, 0) + n / tot
    steps = list(steps.items())

    @lru_cache(None)
    def vaca(m, t):
        if m >= 40 and t >= 40:
            return 0.5
        if m >= 40:
            return 1.0
        if t >= 40:
            return 0.0
        return sum(p * vaca(m + x, t + y) for (x, y), p in steps) / (1 - still)
    return vaca


def grade(it, seed, samples=6000):
    sc, la = tuple(it["score"]), it["lance"]
    mine = [CARD[c] for c in it["model_cards"]]
    if it["decision"] == "throw":
        rule = O.THROW_RESPONDERS[it["styles"]["responder"]]
        g = O.throw_grade(la, mine, (rule, rule), sc, samples=samples, seed=seed, rest=O.DECLINE_PAYS)
        return g["ev"]
    g = S.grade(O._cfg(it), mine, _trace(it), samples=samples, seed=seed, vd=O.vdf(sc, la, _mano(it)))
    return {"quiero": g["ev_quiero"], "no-quiero": g["ev_noquiero"]}


def rejection(it, n_keep=20000, seed=91, max_tries=2_000_000):
    """Respond items: deals and the bots' actions drawn at random, kept when
    they match the hand; paired difference EV(quiero) - EV(no-quiero)."""
    sc, la, mano = tuple(it["score"]), it["lance"], _mano(it)
    mine = [CARD[c] for c in it["model_cards"]]
    trace, vd = _trace(it), O.vdf(sc, la, mano)
    acc = B.ACCEPTORS[O._cfg(it).acceptor]
    ev = S._EVAL[mano]
    rng = random.Random(seed)
    rest = [c for c in make_deck() if c not in mine]
    d = []; q = nq = 0.0; tries = 0
    while len(d) < n_keep and tries < max_tries:
        tries += 1
        rng.shuffle(rest)
        hands = {S.MODEL: mine, S.PARTNER: rest[0:4], S.RIVAL: rest[4:8], S.OTHER: rest[8:12]}
        if any((rng.random() < rule.prob(B.kind(l, hands[seat]), S.HAND_NO)) != bool(act)
               for seat, rule, l, act in trace):
            continue
        win = ev._lance_winner(la, hands) == TEAM_OF[S.MODEL]
        x_nq = win if rng.random() < acc.prob(B.kind(la, hands[S.PARTNER])) else vd(hands)
        q += win; nq += x_nq; d.append(win - x_nq)
    n = len(d); m = sum(d) / n
    se = (sum((x - m) ** 2 for x in d) / (n - 1) / n) ** 0.5
    return {"quiero": q / n, "no-quiero": nq / n, "diff": m, "lo": m - 1.96 * se, "hi": m + 1.96 * se, "n": n}


def job(it):
    out = {"id": it["id"], "optimal": it["optimal"], "published": it["ev"]}
    if it["decision"] != "throw":
        out["rejection"] = rejection(it)
    real = O.vaca
    for s in SCALES:
        O.vaca = scaled_vaca(s)
        try:
            out[f"piedras x{s}"] = grade(it, it["seed"] + 5)
        finally:
            O.vaca = real
    return out


def main(path):
    ids = set(json.load(open(path)))
    items = [it for it in map(json.loads, open(ITEMS)) if it["id"] in ids]
    G = {p: {r["id"]: r for r in map(json.loads, open(f"results/ordago-betting/v1-{p}.jsonl"))}
         for p in ("T", "T_lower")}
    with get_context("fork").Pool(14) as pool:
        res = pool.map(job, items)
    rows = []
    for r in res:
        r["apuestas (cota alta)"] = G["T"][r["id"]]["ev"]
        r["apuestas (cota baja)"] = G["T_lower"][r["id"]]["ev"]
        opt = r["optimal"]
        verdicts = {}
        for k, v in r.items():
            if isinstance(v, dict) and k not in ("published",):
                if k == "rejection":
                    verdicts[k] = (v["lo"] > 0) if opt in ("quiero",) else (v["hi"] < 0)
                else:
                    verdicts[k] = max(v, key=v.get) == opt
        r["holds"] = verdicts; r["defended"] = all(verdicts.values())
        rows.append(r)
    out = path.replace(".json", "-defense.jsonl")
    with open(out, "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    print(f"defended {sum(r['defended'] for r in rows)} of {len(rows)}; written {out}")
    from collections import Counter
    print("fails by scenario:", Counter(k for r in rows for k, v in r["holds"].items() if not v))


if __name__ == "__main__":
    main(sys.argv[1])
