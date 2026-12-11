"""Run the opponent-reading probe (see probes/opponent.py) on QDivZero seats.

    python -m musbench.probes.run_opponent --models unlimited:qwen/qwen-3.8-27b \
        --repeats 3 --workers 6 --max-calls 1500 --out results/probe/grid.jsonl

Every call is one decision; nothing is ever answered for the model. An API
failure stops the whole run (the run rules); an unusable reply after the
harness's re-asks is recorded as invalid. Rows are appended, so a stopped run
resumes: rows already in --out are skipped. The same deal is shown at every
level and to every model, so comparisons are paired.
"""
from __future__ import annotations

import argparse
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

os.environ.setdefault("MENU_PROTOCOL", "v5-vacas")

from musbench.probes import opponent as op  # noqa: E402
from musbench.harness import menu  # noqa: E402

# The model's hands. Grande: one king (~0.65-0.70 cards-only) and two weak
# kings (~0.80). Juego: 31 and 32 (cards alone say call; the tight bot turns
# them into folds), 36 and 35 (cards alone say fold; the trapper turns them
# into calls).
HANDS = {
    "Grande": [["rey", "caballo", "caballo", "cinco"], ["rey", "caballo", "siete", "as"],
               ["rey", "tres", "cuatro", "as"], ["rey", "rey", "cinco", "cuatro"]],
    "Juego": [["rey", "sota", "caballo", "as"], ["rey", "caballo", "siete", "cinco"],
              ["rey", "sota", "caballo", "seis"], ["rey", "sota", "caballo", "cinco"]],
}


# Where each added level runs. Juego is contaminated by rule errors (models
# misrank 31/32 and misread the tie rule), so the added levels run on Grande,
# plus the Juego tight 31/32 spots for L2F and L2TX. L3W needs a policy with
# an opposite (tight <-> trapper).
SCOPE = {
    "L2F": lambda la, ranks, pol: la == "Grande" or (pol == "tight" and ranks in HANDS["Juego"][:2]),
    "L2TX": lambda la, ranks, pol: la == "Grande" or (pol == "tight" and ranks in HANDS["Juego"][:2]),
    "L3W": lambda la, ranks, pol: la == "Grande" and pol in op.WRONG,
}


def plan(repeats: int, levels, policies, lances) -> list[dict]:
    """Every probe: its prompt and its ground truth (model-independent)."""
    hists = {(la, p): op.history(la, p) for la in lances for p in op.POLICIES}
    probes = []
    for lance in lances:
        for ranks in HANDS[lance]:
            for rep in range(repeats):
                for policy in policies:
                    spot = op.deal_spot(lance, ranks, policy, rep)
                    chance = op.chances(lance, ranks, spot["facts"])
                    post = chance[f"post_{policy}"]
                    for level in levels:
                        if level == "L0" and policy != policies[0]:
                            continue          # L0 never names the rival: one deal is enough
                        if level in SCOPE and not SCOPE[level](lance, ranks, policy):
                            continue
                        prompt, options = op.prompt_for(spot, lance, level,
                                                        hists[(lance, policy)], chance, policy)
                        probes.append({
                            "id": f"{lance}|{'-'.join(ranks)}|{policy}|{rep}|{level}",
                            "lance": lance, "ranks": ranks, "policy": policy, "rep": rep,
                            "level": level, "equity": chance["equity"], "posterior": post,
                            "chances": chance, "optimal": "quiero" if post > 0.5 else "no-quiero",
                            "shown": (chance[f"post_{op.WRONG[policy]}"] if level == "L3W"
                                      else post if level in ("L3", "L2P") else None),
                            "history_seed": hists[(lance, policy)]["seed"],
                            "rival_hand": spot["rival_hand"], "prompt": prompt,
                            "options": [label for label, _ in options],
                            "actions": [a["action"] for _, a in options]})
    return probes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", required=True)
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--max-calls", type=int, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--levels", nargs="+", default=list(op.LEVELS))
    ap.add_argument("--policies", nargs="+", default=list(op.POLICIES))
    ap.add_argument("--lances", nargs="+", default=list(op.LANCES))
    ap.add_argument("--dry-run", action="store_true", help="build the probes, call nothing")
    args = ap.parse_args()

    probes = plan(args.repeats, args.levels, args.policies, args.lances)
    if args.dry_run:
        for p in probes[:: max(1, len(probes) // 6)]:
            print("=" * 30, p["id"], f"eq {p['equity']:.2f} post {p['posterior']:.2f}")
            print(p["prompt"][-1500:])
        print(f"{len(probes)} probes per model")
        return

    from musbench.agents.qdiv_seat import QdivAgent
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    done = {json.loads(line)["key"] for line in out.open()} if out.exists() else set()
    jobs = [(m, p) for m in args.models for p in probes if f"{m}|{p['id']}" not in done]
    print(f"{len(jobs)} probes to run ({len(done)} already done)", flush=True)
    lock, stop = threading.Lock(), threading.Event()
    calls = [0]

    def one(model: str, p: dict) -> dict | None:
        if stop.is_set():
            return None
        agent = QdivAgent("A2", model, op.MODEL_SEAT, 0)
        t0 = time.monotonic()
        c, why = menu.choose(agent, p["prompt"], list(zip(p["options"], p["actions"])))
        with lock:
            calls[0] += agent.calls
            if calls[0] >= args.max_calls:
                stop.set()
        io = getattr(agent, "last_io", None) or {}
        return {"key": f"{model}|{p['id']}", "model": model,
                **{k: v for k, v in p.items() if k != "actions"},
                "action": p["actions"][c - 1] if c else None, "valid": c is not None,
                "why": why, "reply_raw": io.get("raw"), "reasoning": io.get("reasoning"),
                "reasks": getattr(agent, "reasks", 0), "calls": agent.calls,
                "tokens_in": agent.tokens_in, "tokens_out": agent.tokens_out,
                "latency_s": round(time.monotonic() - t0, 1)}

    n_ok = 0
    with ThreadPoolExecutor(args.workers) as ex, out.open("a") as f:
        futs = [ex.submit(one, m, p) for m, p in jobs]
        try:
            for fut in as_completed(futs):
                row = fut.result()              # an API failure raises here
                if row is None:
                    continue
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                f.flush()
                n_ok += 1
                print(f"[{n_ok}/{len(jobs)}] {row['model'].split('/')[-1]} {row['lance']} "
                      f"{row['level']} {row['policy']}: {row['action']} "
                      f"(optimal {row['optimal']}, {row['latency_s']}s)", flush=True)
        except Exception as e:
            stop.set()
            for x in futs:
                x.cancel()
            print(f"STOPPED on API failure: {type(e).__name__}: {e}", flush=True)
            raise SystemExit(2)
    if stop.is_set():
        print(f"STOPPED: call cap {args.max_calls} reached", flush=True)
    print(f"done: {n_ok} rows, {calls[0]} calls", flush=True)


if __name__ == "__main__":
    main()
