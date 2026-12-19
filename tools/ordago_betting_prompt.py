"""Does telling the model that the rest of the hand is bet change its answer?

Five v1 items whose right answer flips under the betting grading (both bounds)
and that Opus and Fable both missed. Each model answers the published prompt
and a prompt whose rules say later lances can still be bet with órdagos,
REPS times each, by API. Traces: results/ordago-betting/prompt-test.jsonl.
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor

from musbench.agents.anthropic_seat import AnthropicAgent

ITEMS = "results/ordago-1.2/eval800.jsonl"
IDS = ["throw|Chica|n-cautious|35-25|6", "lookahead|rival|Chica|n-tight|36-36|2",
       "update|Grande|shifter~tight|36-36|0", "partner|partner|Grande|n-coin|sandbagger|36-36|5",
       "rival|rival|Grande|n-trapper|36-36|1"]
MODELS = ["claude-opus-5-5", "claude-fable-5-2"]
REPS = 3
BUDGET = 5.0
OUT = "results/ordago-betting/prompt-test.jsonl"

OLD_RULE = ("- In this match, after a declined órdago the hand is played out with no more bets: every other "
            "lance is scored en paso, as if everybody passed (Grande and Chica 1 piedra to the winner, pares "
            "and juego what they are worth, punto 1).")
NEW_RULE = ("- In this match, after a declined órdago (or a lance nobody bet) the hand plays on WITH bets: "
            "in each later lance (Chica; Pares and Juego only when both teams hold the jugada; Punto if "
            "nobody has juego) any player may call órdago, speaking from the mano on. If it is accepted, "
            "that lance alone decides the vaca; if both rivals decline, the caller's team takes 1 piedra "
            "plus the lance (pares and juego what they are worth). Lances nobody bets are scored en paso "
            "at the end (Grande and Chica 1 piedra to the winner, pares and juego what they are worth, punto 1).")


def betting_prompt(p: str) -> str:
    assert OLD_RULE in p
    p = p.replace(OLD_RULE, NEW_RULE)
    p = p.replace("so the whole hand is played out without bets",
                  "so this lance is scored en paso; the later lances can still be bet with órdagos")
    p = p.replace("the rest of the hand is played out without bets",
                  "the hand plays on and the later lances can still be bet with órdagos")
    assert "without bets" not in p, p[-600:]
    return p


def main():
    items = {it["id"]: it for it in map(json.loads, open(ITEMS)) if it["id"] in IDS}
    G = {p: {r["id"]: r for r in map(json.loads, open(f"results/ordago-betting/v1-{p}.jsonl"))}
         for p in ("T", "T_lower")}
    seats = {m: AnthropicAgent("model", m, 2, 0) for m in MODELS}
    jobs = [(m, i, v, k) for m in MODELS for i in IDS for v in ("published", "betting") for k in range(REPS)]

    def run(job):
        m, i, v, k = job
        if sum(s.cost_usd for s in seats.values()) > BUDGET:
            return None
        it = items[i]
        p = it["prompt"] if v == "published" else betting_prompt(it["prompt"])
        for _ in range(2):                       # re-ask once if unusable, then unscored
            d = seats[m].decide(p)
            c = d.get("choice")
            if isinstance(c, int) and 1 <= c <= len(it["options"]):
                break
        else:
            c = None
        a = it["actions"][c - 1] if c else None
        a = a["action"] if isinstance(a, dict) else a
        return {"model": m, "id": i, "variant": v, "rep": k, "action": a, "why": d.get("why"),
                "raw": seats[m].last_io["raw"], "prompt": p,
                "right_betting": G["T"][i]["optimal"], "right_published": it["optimal"]}

    with ThreadPoolExecutor(4) as ex, open(OUT, "w") as f:
        for r in ex.map(run, jobs):
            if r:
                f.write(json.dumps(r, ensure_ascii=False) + "\n"); f.flush()
                print(r["model"][7:], r["variant"][:4], r["id"][:40], r["action"], "| ok" if r["action"] == r["right_betting"] else "", flush=True)
    print("cost", {m: round(s.cost_usd, 3) for m, s in seats.items()})


if __name__ == "__main__":
    main()
