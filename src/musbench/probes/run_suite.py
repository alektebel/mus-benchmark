"""Run Tier A of the bot suite (see probes/suite.py) on QDivZero seats.

    python -m musbench.probes.run_suite --dry-run
    python -m musbench.probes.run_suite --models unlimited:qwen/qwen4-35b \\
        --per-config 4 --workers 6 --max-calls 400 --out results/suite/public.jsonl

Seed set: "public" by default; --held-out reads the salt from the
environment variable MUSBENCH_SUITE_SALT and records only the set's name.
Rows are decision records (`musbench.decision/1`, docs/formats/
decision-record.md). Every call is one decision; nothing is ever answered
for the model. An API
failure stops the run; an unusable reply after the harness's re-asks is
recorded as invalid. Rows are appended, so a stopped run resumes.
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

from musbench.harness import menu  # noqa: E402
from musbench.probes import suite as S  # noqa: E402
from musbench.records import decision as D  # noqa: E402


def plan(per_config: int, salt: str, set_name: str, types=None, lances=None) -> list[dict]:
    out = []
    for cfg in S.configs():
        if (types and cfg.type not in types) or (lances and cfg.lance not in lances):
            continue
        for i in range(per_config):
            s = S.spot(cfg, i, salt=salt, n=per_config)
            prompt, options = S.prompt_for(s)
            g = s["grade"]
            out.append({
                "id": f"{set_name}|{cfg.key}|{i}", "set": set_name, "type": cfg.type,
                "lance": cfg.lance, "rival": cfg.rival, "opener": cfg.opener,
                "acceptor": cfg.acceptor, "muser": cfg.muser, "level": cfg.level,
                "i": i, "cell": list(s["cell"]), **g,
                "mislead": g["cards_only"] != g["optimal"],
                "model_hand": [str(c) for c in s["hands"][S.MODEL]],
                "hands": {str(k): [str(c) for c in v] for k, v in s["hands"].items()},
                "prompt": prompt, "options": [label for label, _ in options],
                "actions": [a["action"] for _, a in options]})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+")
    ap.add_argument("--per-config", type=int, default=4)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--max-calls", type=int)
    ap.add_argument("--out")
    ap.add_argument("--held-out", action="store_true",
                    help="use the salt in MUSBENCH_SUITE_SALT (never written out)")
    ap.add_argument("--types", nargs="+")
    ap.add_argument("--lances", nargs="+")
    ap.add_argument("--dry-run", action="store_true", help="build the spots, call nothing")
    args = ap.parse_args()

    if args.held_out:
        salt = os.environ.get("MUSBENCH_SUITE_SALT")
        if not salt:
            raise SystemExit("--held-out needs MUSBENCH_SUITE_SALT")
        set_name = "held-out"
    else:
        salt = set_name = "public"
    probes = plan(args.per_config, salt, set_name, args.types, args.lances)
    if args.dry_run:
        for p in probes[:: max(1, len(probes) // 5)]:
            print("=" * 30, p["id"], f"L{p['level']} q {p['ev_quiero']:.2f} "
                  f"nq {p['ev_noquiero']:.2f} -> {p['optimal']}")
            print(p["prompt"][p["prompt"].find("Records of"):][:1800])
        print(f"{len(probes)} spots per model; correct answer quiero in "
              f"{sum(p['optimal'] == 'quiero' for p in probes)}; cards alone mislead in "
              f"{sum(p['mislead'] for p in probes)}")
        return
    if not (args.models and args.max_calls and args.out):
        raise SystemExit("--models, --max-calls and --out are required for a run")

    from musbench.agents.qdiv_seat import QdivAgent
    from musbench.agents.cli_seat import BACKENDS, CliAgent

    def seat(model: str):
        """unlimited:/qdiv routes go to QDivZero; '<backend>:<model>' with a
        CLI backend (claude-cli, codex-cli, cursor-cli, vibe-cli) runs that
        CLI under its own subscription."""
        backend, _, name = model.partition(":")
        if backend in BACKENDS:
            return CliAgent("A2", backend, name, S.MODEL, 0)
        return QdivAgent("A2", model, S.MODEL, 0)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    done = {json.loads(line)["id"] for line in out.open()} if out.exists() else set()
    run_name = out.stem
    jobs = [(m, p) for m in args.models for p in probes if f"{m}|{p['id']}" not in done]
    print(f"{len(jobs)} spots to run ({len(done)} already done)", flush=True)
    lock, stop = threading.Lock(), threading.Event()
    calls = [0]

    def one(model: str, p: dict) -> dict | None:
        if stop.is_set():
            return None
        agent = seat(model)
        t0 = time.monotonic()
        c, why = menu.choose(agent, p["prompt"], list(zip(p["options"], p["actions"])))
        with lock:
            calls[0] += agent.calls
            if calls[0] >= args.max_calls:
                stop.set()
        io = getattr(agent, "last_io", None) or {}
        action = p["actions"][c - 1] if c else None
        return D.record(
            id=f"{model}|{p['id']}", kind="suite", run=run_name, protocol="v5-vacas",
            model=model, seat=S.MODEL,
            situation={"hand": S.HAND_NO, "phase": "ORDAGO_RESPONSE", "lance": p["lance"],
                       "facing_bet": True, "match_point": True, "hands": p["hands"]},
            prompt=p["prompt"], options=p["options"], action=action, valid=c is not None,
            why=why, raw=io.get("raw"), reasoning=io.get("reasoning"),
            reasks=getattr(agent, "reasks", 0), calls=agent.calls,
            latency_s=round(time.monotonic() - t0, 1),
            tokens_in=agent.tokens_in, tokens_out=agent.tokens_out,
            grading=D.ev_grading(p["ev_quiero"], p["ev_noquiero"], action,
                                 {"equity": p["equity"], "cards_only": p["cards_only"],
                                  "mislead": p["mislead"]}),
            labels={"experiment": "suite", "set": p["set"], "type": p["type"],
                    "level": p["level"], "lance": p["lance"], "rival": p["rival"],
                    "opener": p["opener"], "acceptor": p["acceptor"], "muser": p["muser"],
                    "i": p["i"], "cell": p["cell"]})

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
                print(f"[{n_ok}/{len(jobs)}] {row['id']}: {row['output']['action']} "
                      f"(optimal {row['grading']['optimal']}, {row['output']['latency_s']}s)",
                      flush=True)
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
