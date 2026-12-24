"""v2 learning curve (2026-12-20): does the model learn the rival over the session?

Replays the stored v2 answers with the revised grading (no model is called) and
records, for every órdago, the points of match-win probability given away
(best value minus the value of the answer given, x100). Per player:
  early   mean loss on órdagos 1-10 of each episode
  late    mean loss on órdagos 21-30
  learn   early - late (> 0: it gives away less once it has seen the rival)
with 95% intervals from a bootstrap over episodes. The cards-only rule never
learns, so its own early-late change shows how much the rival's adaptation
alone moves the loss.

    python tools/ordago_learning.py [workers]   # -> results/ordago-learning.json
"""
import json, sys
from random import Random
from musbench.probes import arms_race as A

FILES = {"Claude Fable 5.2": "fable-5-2-api", "Claude Sonnet 5.6": "sonnet-5-6", "Claude Sonnet 5.5": "sonnet", "Claude Opus 5.5": "opus-5-5",
         "Claude Haiku 5.5": "haiku", "Mistral Large 4": "mistral-large", "GPT-6 Sol": "codex", "GPT-6.3 Astra": "gpt-6.3-astra",
         "Qwen 3.8 27B": "qwen-3.8-27b", "Qwen 4 35B": "qwen4-35b", "Qwen 3.6 35B": "qwen3.6-35b",
         "DeepSeek V4.1 Flash 1214 (reasoning)": "deepseek-v4.1-flash-1214-high",
         "DeepSeek V4.1 Flash (reasoning)": "deepseek-v4.1-flash-high",
         "DeepSeek V4.1 Flash (no reasoning)": "deepseek-v4.1-flash"}
REFS = {"cards-only rule": A.cards_player, "planner": A.planner_player}


def losses(ep, decide=None, acts=None):
    g = A.play(ep, decide or (lambda ctx: None), acts)
    out = []
    try:
        while True:
            ctx, a = next(g)
            if a is None:
                return None
            top = max(ctx["ev_q"], ctx["vd"])
            got = ctx["ev_q"] if a == "quiero" else ctx["vd"]
            out.append(100 * (top - got))
    except StopIteration:
        return out if len(out) == A.DECISIONS else None


def job(arg):
    ep, acts = arg
    r = {n: losses(ep, decide=f) for n, f in REFS.items()}
    for m, a in acts.items():
        r[m] = losses(ep, acts=a)
    return ep["id"], r


def summary(curves, boot=2000):
    ids = sorted(curves)
    def stat(sel):
        e = [x for i in sel for x in curves[i][:10]]; l = [x for i in sel for x in curves[i][20:]]
        return sum(e) / len(e), sum(l) / len(l)
    early, late = stat(ids)
    rng = Random(1); bs = []
    for _ in range(boot):
        s = [rng.choice(ids) for _ in ids]; a, b = stat(s); bs.append((a, b, a - b))
    ci = lambda k: tuple(sorted(x[k] for x in bs)[int(q * boot)] for q in (.025, .975))
    mid = [x for i in ids for x in curves[i][10:20]]
    per = [sum(curves[i][d] for i in ids) / len(ids) for d in range(A.DECISIONS)]
    return {"eps": len(ids), "early": early, "mid": sum(mid) / len(mid), "late": late, "learn": early - late,
            "early_ci": ci(0), "late_ci": ci(1), "learn_ci": ci(2), "by_decision": per}


if __name__ == "__main__":
    eps = A.episodes()
    answers = A.load_answers([f"results/suite/arms11-{f}.jsonl" for f in FILES.values()])
    name = {}
    for n, f in FILES.items():
        m = json.loads(open(f"results/suite/arms11-{f}.jsonl").readline())["model"]; name[m] = n
    jobs = [(ep, {name[m]: a[ep["id"]] for m, a in answers.items() if m in name and ep["id"] in a}) for ep in eps]
    from multiprocessing import get_context
    for lance in A.S.LANCES:
        A.class_table(lance)
    with get_context("fork").Pool(int(sys.argv[1]) if len(sys.argv) > 1 else 8) as pool:
        done = pool.map(job, jobs, chunksize=1)
    curves = {}
    for eid, r in done:
        for n, c in r.items():
            if c is not None:
                curves.setdefault(n, {})[eid] = c
    out = {n: summary(c) for n, c in curves.items()}
    json.dump(out, open("results/ordago-learning.json", "w"), indent=1)
    for n, v in sorted(out.items(), key=lambda t: -t[1]["learn"]):
        print(f"{n:36s} eps {v['eps']:2d}  early {v['early']:5.2f} [{v['early_ci'][0]:.2f},{v['early_ci'][1]:.2f}]  "
              f"late {v['late']:5.2f} [{v['late_ci'][0]:.2f},{v['late_ci'][1]:.2f}]  learn {v['learn']:+5.2f} "
              f"[{v['learn_ci'][0]:+.2f},{v['learn_ci'][1]:+.2f}]")
