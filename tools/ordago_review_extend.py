"""Add the 52 items every model misses to the review page's cases, with the
explanation of the right answer (respond items) and the Monte Carlo defense."""
import json, sys
from multiprocessing import get_context
sys.path.insert(0, "tools")
import ordago_betting as OB
from ordago_explain import explain, explain_throw

STEP_ES = {"rejection": "otro cálculo de Monte Carlo", "apuestas (cota alta)": "el resto de la mano con apuestas (cota alta)",
           "apuestas (cota baja)": "el resto de la mano con apuestas (cota baja)",
           "piedras x0.6": "manos con menos piedras (x0,6)", "piedras x1.4": "manos con más piedras (x1,4)"}


def _ex(it):
    try:
        return it["id"], explain(it) if it["decision"] != "throw" else explain_throw(it)
    except Exception as e:
        return it["id"], None


def main():
    I = {i["id"]: i for i in map(json.loads, open(OB.ITEMS))}
    cases = json.load(open("results/ordago-review/cases.json"))
    for c in cases:
        c.setdefault("sets", ["muestra"])
    have = {c["id"]: c for c in cases}
    bad = json.load(open("results/ordago-review/all8-wrong.json"))
    D = {r["id"]: r for r in map(json.loads, open("results/ordago-review/all8-wrong-defense.jsonl"))}
    A = {}
    for f, n in OB.V1_MODELS.items():
        for l in open(f"results/suite/v1-12-{f}.jsonl"):
            x = json.loads(l); A.setdefault(x["id"].split("|ordago|", 1)[1], {})[n] = x["output"].get("action") if x["output"].get("valid") else None
    for i in bad:
        if i in have:
            if "fallan todos" not in have[i]["sets"]:
                have[i]["sets"].append("fallan todos")
            continue
        it = I[i]; p = it["prompt"]
        c = {"id": i, "block": it["block"], "decision": it["decision"], "lance": it["lance"], "score": it["score"],
             "text": p[p.find("You are seat"):p.find("Reply with JSON")].strip(), "actions": it["actions"],
             "options": [o[0] if isinstance(o, list) else o for o in it["options"]], "optimal": it["optimal"],
             "ev": it["ev"], "cards": it["references"]["cards"], "models": A.get(i, {}), "sets": ["fallan todos"]}
        cases.append(c); have[i] = c
    for i in bad:
        h = D[i]["holds"]
        fails = [STEP_ES.get(k, k) for k, v in h.items() if not v]
        have[i]["defense"] = ("Se sostiene en todos los escenarios: otro cálculo de Monte Carlo, el resto de la mano con apuestas y manos con menos o más piedras."
                              if not fails else "Dudoso: la respuesta cambia con " + " y con ".join(fails) + ".")
    with get_context("fork").Pool(6) as pool:
        ex = dict(pool.map(_ex, [I[c["id"]] for c in cases]))
    for c in cases:
        if ex.get(c["id"]):
            c["explain"] = ex[c["id"]]
    json.dump(cases, open("results/ordago-review/cases.json", "w"), ensure_ascii=False)
    print(len(cases), sum("explain" in c for c in cases), sum("fallan todos" in c["sets"] for c in cases))


if __name__ == "__main__":
    main()
