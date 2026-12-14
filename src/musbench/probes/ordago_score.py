"""Score answers on the órdago dataset. Standalone: needs only the standard library.

    python ordago_score.py eval.jsonl answers.jsonl [more answers.jsonl ...]

An answers file has one JSON object per line: {"id": <item id>, "action":
<one of the item's actions>} (a musbench decision record also works). A
missing or invalid answer is scored as the worse option.

Four numbers per model, each with a 95% bootstrap interval (clustered: the
two items of an update pair are resampled together):

  skill       1 - regret / regret of the `cards` reference: 0 plays like
              someone who knows the rules and the score but not the bots,
              1 plays perfectly. Every block but control.
  reading     1 - regret / regret of the `naive` reference: 0 reads the
              records at face value (raw frequencies, hidden hands ignored,
              no notice of style changes), 1 reads them like the Bayesian
              reader. Same items.
  adaptation  1 - regret / regret of the `static` reference (a Bayesian
              reader that ignores the score and style changes): items away
              from 0-0 and update items.
  lookahead   1 - regret / regret of the `myopic` reference (knows the bots,
              but treats the hand as over at a declined órdago): only the
              items where the rest of the hand changes the answer (1.2).

`regret` is in probability of winning the match: EV(best) - EV(chosen).
Below 0 means worse than the reference. Also printed: control accuracy
(20-39, where quiero is always right) and accuracy by block, score and type.
"""
from __future__ import annotations

import json
import random
import sys
from collections import defaultdict


def load_items(path):
    return {it["id"]: it for it in map(json.loads, open(path))}


def load_answers(path, items):
    """model -> {item id: action}."""
    out = defaultdict(dict)
    for line in open(path):
        r = json.loads(line)
        if r.get("schema") == "musbench.decision/1":
            model, iid = r["player"]["model"], r["id"].split("|ordago|", 1)[-1]
            act = r["output"]["action"] if r["output"].get("valid") else None
        else:
            model, iid, act = r.get("model", path), r["id"], r.get("action")
        if iid in items:
            out[model][iid] = act
    return out


def regret(it, action):
    best = max(it["ev"].values())
    if action not in it["ev"]:
        return best - min(it["ev"].values())       # missing / invalid: the worse option
    return best - it["ev"][action]


def _ratio(rows, ref):
    den = sum(r[ref] for r in rows)
    return None if den <= 0 else 1 - sum(r["model"] for r in rows) / den


def _clusters(rows):
    by = defaultdict(list)
    for r in rows:
        by[r["cluster"]].append(r)
    return list(by.values())


def _ci(rows, ref, boot=1000, seed=1):
    cl = _clusters(rows)
    if not cl:
        return None
    rng = random.Random(seed)
    vals = []
    for _ in range(boot):
        sample = [r for c in (rng.choice(cl) for _ in cl) for r in c]
        v = _ratio(sample, ref)
        if v is not None:
            vals.append(v)
    vals.sort()
    if not vals:
        return None
    return vals[int(.025 * len(vals))], vals[int(.975 * len(vals)) - 1]


def rows_for(items, answers):
    rows = []
    for iid, it in items.items():
        a = answers.get(iid)
        refs = it["references"]
        rows.append({"id": iid, "block": it["block"], "type": it["type"],
                     "score": "-".join(map(str, it["score"])), "decision": it["decision"],
                     "cluster": it.get("pair_id") or iid, "answered": a in it["ev"],
                     "right": a == it["optimal"], "model": regret(it, a),
                     # 1.2: the myopic reader treats the hand as over at a declined órdago
                     "rest_matters": refs.get("myopic", it["optimal"]) != it["optimal"],
                     **{k: regret(it, refs.get(k, it["optimal"]))
                        for k in ("cards", "naive", "static", "myopic")}})
    return rows


def verdict(items, answers) -> dict:
    rows = rows_for(items, answers)
    main = [r for r in rows if r["block"] != "control"]
    adapt = [r for r in main if r["score"] != "0-0" or r["block"] == "update"]
    ctrl = [r for r in rows if r["block"] == "control"]
    out = {"n": len(rows), "answered": sum(r["answered"] for r in rows)}
    look = [r for r in main if r["rest_matters"]]
    out["n_lookahead"] = len(look)
    for name, rs, ref in (("skill", main, "cards"), ("reading", main, "naive"),
                          ("adaptation", adapt, "static"), ("lookahead", look, "myopic")):
        out[name] = (_ratio(rs, ref), *(_ci(rs, ref) or (None, None)))
    out["control"] = (sum(r["right"] for r in ctrl) / len(ctrl)) if ctrl else None
    out["by"] = {}
    for key in ("block", "score", "type", "decision"):
        groups = defaultdict(list)
        for r in main:
            groups[r[key]].append(r)
        # accuracy, not skill: in some groups (25-35) the cards reference is
        # almost never wrong and a ratio to its regret means nothing
        out["by"][key] = {g: sum(r["right"] for r in rs) / len(rs) for g, rs in sorted(groups.items())}
    return out


def _f(x):
    return "   -  " if x is None else f"{x:+.2f}"


def report(items, answers_by_model):
    print(f"{'model':40} {'skill':>22} {'reading':>22} {'adaptation':>22} {'lookahead':>22}  control  answered")
    for model, ans in sorted(answers_by_model.items()):
        v = verdict(items, ans)
        cells = [f"{_f(v[k][0])} [{_f(v[k][1])},{_f(v[k][2])}]" for k in
                 ("skill", "reading", "adaptation", "lookahead")]
        ctrl = "-" if v["control"] is None else f"{v['control']:.2f}"
        print(f"{model[:40]:40} {cells[0]:>22} {cells[1]:>22} {cells[2]:>22} {cells[3]:>22}  {ctrl:>7}  "
              f"{v['answered']}/{v['n']}")
        for key, groups in v["by"].items():
            print(f"{'':42}accuracy by {key}: " + "  ".join(f"{g} {x:.2f}" for g, x in groups.items()))


def references(items):
    """The references scored like models (sanity check of the dataset)."""
    out = {}
    for who in ("cards", "naive", "literal", "static", "bayes", "oracle", "myopic"):
        out[f"[ref] {who}"] = {iid: it["references"].get(who, it["optimal"])
                               for iid, it in items.items()}
    rng = random.Random(0)
    out["[ref] random"] = {iid: rng.choice(it["actions"]) for iid, it in items.items()}
    for a in ("quiero", "no-quiero"):
        out[f"[ref] always {a}"] = {iid: (a if a in it["ev"] else
                                          {"quiero": "ordago", "no-quiero": "paso"}[a])
                                    for iid, it in items.items()}
    return out


def position(items, swapped, answers_by_model):
    """Position bias: the same items with the options in the other order."""
    print(f"{'model':40} {'pairs':>5} {'changed answer':>15} {'P(option 1) orig':>17} {'swapped':>8}")
    for model, ans in sorted(answers_by_model.items()):
        n = changed = first_o = first_s = 0
        for sid, sit in swapped.items():
            oid = sid[:-len("|swap")]
            a, b = ans.get(oid), ans.get(sid)
            if a not in items[oid]["ev"] or b not in sit["ev"]:
                continue
            n += 1
            changed += a != b
            first_o += items[oid]["actions"].index(a) == 0
            first_s += sit["actions"].index(b) == 0
        if n:
            print(f"{model[:40]:40} {n:>5} {changed / n:>15.2f} {first_o / n:>17.2f} {first_s / n:>8.2f}")


def main(argv=None):
    argv = argv or sys.argv[1:]
    if not argv:
        raise SystemExit(__doc__)
    if argv[0] == "--position":         # --position items swapped answers...
        items, swapped = load_items(argv[1]), load_items(argv[2])
        both = dict(items, **swapped)
        models = {}
        for path in argv[3:]:
            for m, a in load_answers(path, both).items():
                models.setdefault(m, {}).update(a)
        position(items, swapped, models)
        return
    items = load_items(argv[0])
    models = {}
    for path in argv[1:]:
        if path == "--references":
            models.update(references(items))
        else:
            models.update(load_answers(path, items))
    report(items, models)


if __name__ == "__main__":
    main()
