"""Experiment: grade v1 and v2 with the rest of the hand played WITH bets
(musbench.probes.rest_betting) instead of en paso. No model is called.

    python tools/ordago_betting.py solve      # threshold equilibria for every situation
    python tools/ordago_betting.py v1         # regrade eval800, write results/ordago-betting/v1.jsonl
    python tools/ordago_betting.py v2         # rescore v2 answers with the new decline value
"""
import json, sys
from multiprocessing import Pool
from pathlib import Path
from musbench.probes import rest_betting as R, ordago_dataset as O, suite as S
from musbench.probes.ordago_regrade import _mano
from musbench.probes.ordago_checks import CARD, _trace

ITEMS = "results/ordago-1.2/eval800.jsonl"
V2_SCORES = ((0, 0), (36, 36))


def situations():
    out = set()
    for l in open(ITEMS):
        it = json.loads(l); sc = tuple(it["score"]); la = it["lance"]
        if it["decision"] == "throw":
            out.add(((sc[0] + 1, sc[1]), R.plan_after(la), S.MODEL))
            out.add((sc, R.plan_after(la, S.MODEL, include_lance=True), S.MODEL))
        else:
            out.add(((sc[0], sc[1] + 1), R.plan_after(la), _mano(it)))
    for sc in V2_SCORES:
        for la in ("Grande", "Chica"):
            out.add(((sc[0], sc[1] + O.DECLINE_PAYS), R.plan_after(la), S.RIVAL))
    return sorted(out, key=repr)


def _solve(sit):
    base, plan, mano = sit
    return R.sit_key(base, plan, mano), R.solve(base, plan, mano)


def solve():
    sits = situations()
    print(len(sits), "situations", flush=True)
    with Pool(14) as pool:
        res = dict(pool.imap_unordered(_solve, sits))
    R.OUT.mkdir(parents=True, exist_ok=True)
    (R.OUT / "thresholds.json").write_text(json.dumps(res, indent=0))
    for k, v in sorted(res.items()):
        print(k, f"{v['paso_value']:.3f} -> {v['value']:.3f}  gap {v['gap']:.3f}")


def _regrade_job(arg):
    it, profile = arg
    R.PROFILE = profile
    return _regrade(it)


def _regrade(it):
    sc = tuple(it["score"]); la = it["lance"]; mine = [CARD[c] for c in it["model_cards"]]
    if it["decision"] == "throw":
        rule = O.THROW_RESPONDERS[it["styles"]["responder"]]
        f_up = R.after_decline_bet(sc, la, S.MODEL, gain_team=0, k=1)
        f_paso = R.after_paso_bet(sc, la, S.MODEL, S.MODEL)
        real_ad, real_ap = O.after_decline, O.after_paso
        O.after_decline = lambda *a, **k: f_up
        O.after_paso = lambda *a, **k: f_paso
        try:
            g = O.throw_grade(la, mine, (rule, rule), sc, samples=6000, seed=it["seed"], rest=1)
            u = O.uniform(rule)          # the cards reader: every bot at 1/2
            cards = O.throw_grade(la, mine, (u, u), sc, samples=3000, seed=it["seed"], rest=1)["optimal"]
        finally:
            O.after_decline, O.after_paso = real_ad, real_ap
        ev = g["ev"]
    else:
        f = R.after_decline_bet(sc, la, _mano(it), gain_team=1, k=1)
        g = S.grade(O._cfg(it), mine, _trace(it), samples=6000, seed=it["seed"], vd=f)
        ev = {"quiero": g["ev_quiero"], "no-quiero": g["ev_noquiero"]}; cards = g["cards_only"]
    opt = max(ev, key=ev.get)
    return {"id": it["id"], "ev_old": it["ev"], "optimal_old": it["optimal"], "ev": ev,
            "optimal": opt, "margin": abs(list(ev.values())[0] - list(ev.values())[1]),
            "cards_only": cards, "score": it["score"], "lance": it["lance"],
            "type": it["type"], "decision": it["decision"], "mislead": it.get("mislead")}


def v1():
    R.PROFILE = sys.argv[2] if len(sys.argv) > 2 else "T"
    its = [json.loads(l) for l in open(ITEMS)]
    with Pool(14) as pool:
        out = pool.map(_regrade_job, [(it, R.PROFILE) for it in its], chunksize=4)
    with open(R.OUT / f"v1-{R.PROFILE}.jsonl", "w") as fh:
        for r in out:
            fh.write(json.dumps(r) + "\n")
    flips = sum(r["optimal"] != r["optimal_old"] for r in out)
    print(f"{flips}/{len(out)} optimal answers change")


V2_FILES = ["sonnet", "haiku", "opus-5-5", "fable-5-2-api", "mistral-large", "codex", "qwen-3.8-27b",
            "qwen4-35b", "qwen3.6-35b", "deepseek-v4.1-flash", "deepseek-v4.1-flash-high"]


def v2():
    """The rivals keep the policy the answers were given against (their view of a decline
    stays en paso: vd_bar is cached first); only the grading uses the betting rest."""
    from musbench.probes import arms_race as A
    R.PROFILE = sys.argv[2] if len(sys.argv) > 2 else "T"
    eps = A.episodes()
    for ep in eps:
        A.vd_bar(ep["lance"], tuple(ep["score"]))
    O.vdf = lambda score, lance, mano: R.after_decline_bet(score, lance, mano, gain_team=1, k=O.DECLINE_PAYS)
    A.score([f"results/suite/arms11-{f}.jsonl" for f in V2_FILES], eps, workers=14)




V1_MODELS = {"fable-5-2": "Fable", "sonnet": "Sonnet", "opus-5-5": "Opus", "haiku": "Haiku",
             "mistral-large": "Mistral", "qwen-3.8-27b": "Qwen 3.8", "gpt-6.3-astra": "Astra",
             "deepseek-v4.1-flash-high": "DeepSeek"}


def report():
    """Old (en paso) vs new (with bets) grades, both bounds of the betting model."""
    G = {p: {r["id"]: r for r in map(json.loads, open(R.OUT / f"v1-{p}.jsonl"))} for p in ("T", "T_lower")}
    ids = list(G["T"])
    flip = {p: {i for i in ids if G[p][i]["optimal"] != G[p][i]["optimal_old"]} for p in G}
    robust = flip["T"] & flip["T_lower"]
    print(f"items whose right answer changes: upper bound {len(flip['T'])}, lower bound {len(flip['T_lower'])}, both {len(robust)} of {len(ids)}")
    by = {}
    for i in robust:
        r = G["T"][i]; k = (r["decision"], f"{r['score'][0]}-{r['score'][1]}", r["optimal_old"] + "->" + r["optimal"])
        by[k] = by.get(k, 0) + 1
    for k, v in sorted(by.items(), key=lambda x: -x[1]):
        print("  ", k, v)

    def reg(ev, a, margin):
        return max(ev.values()) - ev[a] if a in ev else margin

    print(f"\n{'model':10} {'acc old':>8} {'new(T)':>7} {'new(lo)':>7}   {'lost/item old':>13} {'new(T)':>7} {'new(lo)':>7}   {'skill old':>9} {'new(T)':>7} {'new(lo)':>7}")
    rows = [(None, "cards")] + list(V1_MODELS.items())
    for f, name in rows:
        if f is None:
            ans = None
        else:
            ans = {}
            for l in open(f"results/suite/v1-12-{f}.jsonl"):
                x = json.loads(l); iid = x["id"].split("|ordago|", 1)[1]
                ans[iid] = x["output"]["action"] if x["output"].get("valid") else None
        out = []
        for which in ("old", "T", "T_lower"):
            acc = lost = lost_cards = 0.0
            for i in ids:
                r = G["T" if which == "old" else which][i]
                ev = r["ev_old"] if which == "old" else r["ev"]
                opt = max(ev, key=ev.get); m = abs(list(ev.values())[0] - list(ev.values())[1])
                c = (r["cards_only"] if which != "old" else None)
                a = (ans.get(i) if ans is not None else c)
                if which == "old" and ans is None:
                    a = OLD_CARDS[i]
                acc += a == opt; lost += reg(ev, a, m)
                cc = OLD_CARDS[i] if which == "old" else r["cards_only"]
                lost_cards += reg(ev, cc, m)
            out.append((acc / len(ids), 100 * lost / len(ids), 1 - lost / lost_cards))
        print(f"{name if f else 'cards':10} " + " ".join(f"{o[0]:8.0%}"[:8] if k == 0 else f"{o[0]:7.0%}" for k, o in enumerate(out))
              + "   " + " ".join(f"{o[1]:13.2f}" if k == 0 else f"{o[1]:7.2f}" for k, o in enumerate(out))
              + "   " + " ".join(f"{o[2]:+9.2f}" if k == 0 else f"{o[2]:+7.2f}" for k, o in enumerate(out)))


OLD_CARDS = {}
for _l in open(ITEMS):
    _it = json.loads(_l); OLD_CARDS[_it["id"]] = _it["references"]["cards"]
if __name__ == "__main__":
    {"solve": solve, "v1": v1, "v2": v2, "report": report}[sys.argv[1]]()
