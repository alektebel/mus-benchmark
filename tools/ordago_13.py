"""Órdago 1.3: the 1.2 eval800 without the 155 items whose answer flips under the
Monte Carlo defense (bets after a decline, piedras x0.6 / x1.4, rejection sampling).
Writes results/ordago-1.3/eval645.jsonl and rescores every v1 run on it (no new calls).

    python tools/ordago_13.py build
    python tools/ordago_13.py score     # -> results/ordago-1.3/scores.json
"""
import json, sys
from musbench.probes import ordago_score as S

SRC, OUT = "results/ordago-1.2/eval800.jsonl", "results/ordago-1.3"
DEFENSE = "results/ordago-review/all800-defense.jsonl"
# runs made after 1.3 answered only the 645 items (v1-13-*); earlier ones the 800 of 1.2 (v1-12-*)
V1_13 = {"sonnet-5-6", "deepseek-v4.1-flash-1214-high"}
PASSIVE = ("no-quiero", "paso")
MODELS = {"gpt-6.3-astra": "GPT-6.3 Astra", "fable-5-2": "Claude Fable 5.2",
          "deepseek-v4.1-flash-high": "DeepSeek V4.1 Flash (reasoning)", "deepseek-v4.1-flash-1214-high": "DeepSeek V4.1 Flash 1214 (reasoning)",
          "sonnet-5-6": "Claude Sonnet 5.6", "sonnet": "Claude Sonnet 5.5", "codex": "GPT-6 Sol",
          "opus-5-5": "Claude Opus 5.5", "qwen-3.8-27b": "Qwen 3.8 27B", "qwen4-35b": "Qwen 4 35B",
          "qwen3.6-35b": "Qwen 3.6 35B", "mistral-large": "Mistral Large 4", "haiku": "Claude Haiku 5.5"}


def build():
    D = {r["id"]: r for r in map(json.loads, open(DEFENSE))}
    keep = []
    for it in map(json.loads, open(SRC)):
        if D[it["id"]]["defended"]:
            it["version"] = "ordago-1.3"
            keep.append(it)
    with open(f"{OUT}/eval645.jsonl", "w") as f:
        for it in keep:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    print(len(keep), "items;", sum(it["block"] == "control" for it in keep), "control;",
          sum(it["mislead"] for it in keep), "mislead")


def breakdown(I, A):
    ok = lambda i: A.get(i) == I[i]["optimal"]
    main = [i for i in I if I[i]["block"] != "control"]
    mis = [i for i in main if I[i]["mislead"]]; easy = [i for i in main if not I[i]["mislead"]]
    acc = [sum(map(ok, s)) / len(s) for s in ([i for i in mis if I[i]["optimal"] in PASSIVE],
                                              [i for i in mis if I[i]["optimal"] not in PASSIVE])]
    reg = lambda i: S.regret(I[i], A.get(i))
    err = [i for i in easy if not ok(i)]
    return {"reading_bal": sum(acc) / 2, "reading_passive": acc[0], "reading_active": acc[1], "n_mislead": len(mis),
            "n_mislead_passive": sum(I[i]["optimal"] in PASSIVE for i in mis),
            "cards_suffice": sum(map(ok, easy)) / len(easy),
            "lost_easy": sum(map(reg, easy)) / max(sum(map(reg, main)), 1e-9),
            "passive_err": sum(A.get(i) in PASSIVE for i in err) / max(len(err), 1)}


def score():
    I = {it["id"]: it for it in map(json.loads, open(f"{OUT}/eval645.jsonl"))}
    out = {}
    for f, name in MODELS.items():
        A = list(S.load_answers(f"results/suite/v1-{13 if f in V1_13 else 12}-{f}.jsonl", I).values())[0]
        v = S.verdict(I, A)
        out[name] = {k: v[k] for k in ("skill", "reading", "adaptation", "lookahead", "control", "answered", "n")}
        out[name]["accuracy"] = sum(A.get(i) == I[i]["optimal"] for i in I) / len(I)
        out[name].update(breakdown(I, A))
    for ref in ("cards", "naive", "myopic", "static"):
        A = {i: it["references"].get(ref, it["optimal"]) for i, it in I.items()}
        v = S.verdict(I, A)
        out["ref:" + ref] = {k: v[k][0] for k in ("skill", "reading", "adaptation", "lookahead")}
        out["ref:" + ref]["accuracy"] = sum(A[i] == I[i]["optimal"] for i in I) / len(I)
    json.dump(out, open(f"{OUT}/scores.json", "w"), indent=1)
    for n, v in out.items():
        if n.startswith("ref:"):
            print(f"{n:34s}", " ".join(f"{v[k]:+.2f}" for k in ("skill", "reading", "adaptation", "lookahead")), f"{v['accuracy']:.0%}")
        else:
            print(f"{n:34s}", " ".join(f"{v[k][0]:+.2f} [{v[k][1]:+.2f},{v[k][2]:+.2f}]" for k in ("skill", "reading", "adaptation", "lookahead")),
                  f"acc {v['accuracy']:.0%} read {v['reading_bal']:.0%} ({v['reading_passive']:.0%}/{v['reading_active']:.0%}) "
                  f"cards {v['cards_suffice']:.0%} easy {v['lost_easy']:.0%} pas {v['passive_err']:.0%} ctl {v['control']:.2f}")


if __name__ == "__main__":
    {"build": build, "score": score}[sys.argv[1]]()
