"""Regrade the órdago dataset with the rest of the hand (dataset 1.2).

    python -m musbench.probes.ordago_regrade IN.jsonl OUT.jsonl [--workers 14]

Up to 1.1 the value of declining an órdago treated the hand as over: the
rivals took 1 piedra and a fresh hand began. But the prompt says the hand
goes on, and near 40 piedras the rest of it decides the vaca: a model that
holds juego 31 and declines at 36-36 will most likely reach 40 itself. 1.2
plays the other lances out (en paso) with the same sampled hands that weigh
the bots' actions, and counts the piedras at the end of the hand (rule A).

The prompts do not change, so answers already collected are regraded, not
rerun. An item stays only if its answer is robust to how a declined órdago
is paid (1 piedra, or 1 plus the lance: 2) with the usual margin, and the
Bayesian reader still reaches it. A pair of the update block stays only
whole and with opposite answers.

Each kept item also gets the `myopic` reference (the 1.1 answer: the hand
ends at the decline) and `rest_matters` (myopic is wrong): the items where
reading the rest of the hand is what decides.
"""
from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from musbench.probes import bots as B
from musbench.probes import ordago_dataset as O
from musbench.probes import suite as S
from musbench.probes import suite11 as T
from musbench.probes.ordago_checks import CARD, _trace

VERSION = "ordago-1.2"   # 1.2: the rest of the hand after a declined órdago


def _mano(it) -> int:
    return {"rival": S.RIVAL, "shared": S.RIVAL, "update": S.RIVAL, "control": S.RIVAL,
            "partner": S.PARTNER, "mus": S.OTHER}[it["type"]]


def _respond(it, k: int, rules=None, score=None, samples=6000) -> dict:
    sc = tuple(score or it["score"])
    vd = O.after_decline(sc, it["lance"], _mano(it), gain_team=1, k=k)
    mine = [CARD[c] for c in it["model_cards"]]
    return S.grade(O._cfg(it), mine, _trace(it), samples=samples, seed=it["seed"],
                   rules=rules, vd=vd)


def _throw(it, k: int, est=None, score=None, samples=6000) -> dict:
    rule = O.THROW_RESPONDERS[it["styles"]["responder"]]
    mine = [CARD[c] for c in it["model_cards"]]
    return O.throw_grade(it["lance"], mine, est or (rule, rule), tuple(score or it["score"]),
                         samples=samples, seed=it["seed"], rest=k)


def _readers(it):
    """reference name -> (rules for grade / estimates for throw, score it assumes)."""
    sc, seed, la = tuple(it["score"]), it["seed"], it["lance"]
    if it["decision"] == "throw":
        rule = O.THROW_RESPONDERS[it["styles"]["responder"]]
        recs = (O._throw_record(rule, la, seed + 1), O._throw_record(rule, la, seed + 3))
        return {name: (tuple(fn(rule, r, la, seed) for r in recs), s)
                for name, fn, s in (("bayes", O.bayes, sc), ("literal", O.literal, sc),
                                    ("cards", O.uniform, sc), ("static", O.pooled, O.NEUTRAL),
                                    ("naive", O.naive, sc))}
    if it["block"] == "update":
        change = B.ALL[it["styles"]["pair"].split("~")[0]]
        rule = B.ALL[it["styles"]["rival"]]
        rec = T.record(rule, la, seed + 1, 12, change.cuts(12))
        return {name: ({rule.name: est}, s)
                for name, est, s in (("bayes", T.cp_estimate(rule, rec), sc),
                                     ("literal", O.literal(rule, rec), sc),
                                     ("cards", O.uniform(rule), sc),
                                     ("static", S.estimate(rule, rec), O.NEUTRAL),
                                     ("naive", O.naive(rule, rec), sc))}
    recs = O._respond_records(O._cfg(it), seed)
    return {name: (O._reader(fn, recs, seed), s)
            for name, fn, s in (("bayes", O.bayes, sc), ("literal", O.literal, sc),
                                ("cards", O.uniform, sc), ("static", O.pooled, O.NEUTRAL),
                                ("naive", O.naive, sc))}


def regrade(it: dict) -> dict:
    """The item graded under 1.2, with `keep` and the reason when dropped."""
    throw = it["decision"] == "throw"
    g = {}
    for k in (1, 2):
        r = _throw(it, k) if throw else _respond(it, k)
        if throw:
            g[k] = {"ev": r["ev"], "optimal": r["optimal"], "margin": r["margin"],
                    "equity": r["equity"]}
        else:
            g[k] = {"ev": {"quiero": r["ev_quiero"], "no-quiero": r["ev_noquiero"]},
                    "optimal": r["optimal"], "margin": r["margin"], "equity": r["equity"]}
    out = dict(it)
    out["regrade"] = {"ev_k2": {a: round(v, 5) for a, v in g[2]["ev"].items()},
                      "optimal_k2": g[2]["optimal"], "ev_v11": it["ev"],
                      "optimal_v11": it["optimal"]}
    why = None
    if g[1]["optimal"] != g[2]["optimal"]:
        why = "answer depends on 1 or 2 piedras for the decline"
    elif min(g[1]["margin"], g[2]["margin"]) < S.MARGIN:
        why = "margin below 0.05"
    opt = g[1]["optimal"]
    refs = {}
    if why is None:
        for name, (est, sc) in _readers(it).items():
            try:
                r = (_throw(it, 1, est=est, score=sc, samples=3000) if throw
                     else _respond(it, 1, rules=est, score=sc, samples=3000))
                refs[name] = r["optimal"]
            except RuntimeError:          # the reader thinks this hand impossible
                refs[name] = None
            if name == "bayes" and refs["bayes"] != opt:
                why = "the Bayesian reader misses the answer"
                break
    if why is None:
        for name in refs:
            if refs[name] is None:      # as in 1.1: no reading, the cards-only answer
                refs[name] = refs["cards"] or opt
        refs["oracle"] = opt
        refs["myopic"] = it["optimal"]
        out.update(ev={a: round(v, 5) for a, v in g[1]["ev"].items()}, optimal=opt,
                   margin=round(g[1]["margin"], 5), equity=round(g[1]["equity"], 4),
                   references=refs, mislead=refs["cards"] != opt,
                   literal_wrong=refs["literal"] != opt, naive_wrong=refs["naive"] != opt,
                   rest_matters=it["optimal"] != opt, version=VERSION)
    out["keep"] = why is None
    out["drop_reason"] = why
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("inp")
    ap.add_argument("out")
    ap.add_argument("--workers", type=int, default=14)
    ap.add_argument("--limit", type=int)
    a = ap.parse_args()
    items = [json.loads(x) for x in open(a.inp)][:a.limit]
    with ProcessPoolExecutor(a.workers) as ex:
        res = list(ex.map(regrade, items, chunksize=4))
    # update pairs stay whole and with opposite answers
    by_pair: dict = {}
    for r in res:
        if r.get("pair_id"):
            by_pair.setdefault(r["pair_id"], []).append(r)
    for pid, rs in by_pair.items():
        ok = all(r["keep"] for r in rs) and len({r["optimal"] for r in rs}) == len(rs) == 2
        if not ok:
            for r in rs:
                if r["keep"]:
                    r["keep"], r["drop_reason"] = False, "its pair was dropped"
    kept = [r for r in res if r["keep"]]
    Path(a.out).write_text("".join(json.dumps({k: v for k, v in r.items()
                                               if k not in ("keep", "drop_reason")},
                                              ensure_ascii=False) + "\n" for r in kept))
    Path(a.out).with_suffix(".dropped.jsonl").write_text(
        "".join(json.dumps({"id": r["id"], "score": r["score"], "block": r["block"],
                            "why": r["drop_reason"]}, ensure_ascii=False) + "\n"
                for r in res if not r["keep"]))
    from collections import Counter
    print(f"{len(kept)} of {len(res)} kept")
    print("dropped:", dict(Counter(r["drop_reason"] for r in res if not r["keep"])))
    print("rest matters (kept):", dict(Counter(f"{r['block']} {r['score'][0]}-{r['score'][1]}"
                                               for r in kept if r.get("rest_matters"))))
    print("answer changed vs 1.1 (kept):", sum(r["optimal"] != r["regrade"]["optimal_v11"]
                                                for r in kept))


if __name__ == "__main__":
    main()
