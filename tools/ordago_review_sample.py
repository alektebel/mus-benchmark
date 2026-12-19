"""100 v1 items for an expert review (2026-12-19): stratified by block, decision and
score, only items whose answer does not change with bets after the decision (both
bounds). Writes results/ordago-review/cases.json for the review page."""
import json, random, sys
from collections import defaultdict
sys.path.insert(0, "tools")
import ordago_betting as OB

I = {i["id"]: i for i in map(json.loads, open(OB.ITEMS))}
G = {p: {r["id"]: r for r in map(json.loads, open(f"results/ordago-betting/v1-{p}.jsonl"))} for p in ("T", "T_lower")}
ok = [i for i in I if all(G[p][i]["optimal"] == I[i]["optimal"] for p in G) and I[i]["block"] != "control"]
A = {}
for f, n in OB.V1_MODELS.items():
    for l in open(f"results/suite/v1-12-{f}.jsonl"):
        x = json.loads(l); iid = x["id"].split("|ordago|", 1)[1]
        A.setdefault(iid, {})[n] = x["output"].get("action") if x["output"].get("valid") else None
cells = defaultdict(list)
for i in ok:
    it = I[i]; cells[(it["block"], it["decision"], tuple(it["score"]))].append(i)
rng = random.Random(20261219)
N = 100; tot = len(ok)
pick = []
for k in sorted(cells):
    ids = sorted(cells[k]); rng.shuffle(ids)
    pick += ids[:max(1, round(N * len(ids) / tot))]
rng.shuffle(pick); pick = pick[:N]
out = []
for i in pick:
    it = I[i]; p = it["prompt"]
    out.append({"id": i, "block": it["block"], "decision": it["decision"], "lance": it["lance"],
                "score": it["score"], "text": p[p.find("You are seat"):p.find("Reply with JSON")].strip(),
                "actions": it["actions"], "options": [o[0] if isinstance(o, list) else o for o in it["options"]],
                "optimal": it["optimal"], "ev": it["ev"], "cards": it["references"]["cards"],
                "models": A.get(i, {})})
json.dump(out, open("results/ordago-review/cases.json", "w"), ensure_ascii=False)
from collections import Counter
print(len(out), Counter(c["block"] for c in out), Counter(f"{c['score'][0]}-{c['score'][1]}" for c in out), Counter(c["optimal"] for c in out))
