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


def _item(s: dict, set_name: str, prompt: str, options: list, extra: dict) -> dict:
    cfg, g = s["cfg"], s["grade"]
    return {
        "id": f"{set_name}|{cfg.key}|{s['i']}", "set": set_name, "type": cfg.type,
        "lance": cfg.lance, "rival": cfg.rival, "opener": cfg.opener,
        "acceptor": cfg.acceptor, "muser": cfg.muser, "level": cfg.level,
        "i": s["i"], "cell": list(s["cell"]), **g,
        "mislead": g["cards_only"] != g["optimal"],
        "model_hand": [str(c) for c in s["hands"][S.MODEL]],
        "hands": {str(k): [str(c) for c in v] for k, v in s["hands"].items()},
        "prompt": prompt, "options": [label for label, _ in options],
        "actions": [a["action"] for _, a in options], "extra": extra}


def plan11(salt: str, set_name: str, lances=None) -> list[dict]:
    """The v1.1 spots (suite11.py): update pairs and evidence spots."""
    from musbench.probes import suite11 as T
    out = []
    for s in T.all_spots(salt):
        if lances and s["cfg"].lance not in lances:
            continue
        prompt, options = T.prompt_for(s)
        out.append(_item(s, set_name, prompt, options, T.labels(s)))
    return out


def plan_throw(salt: str, set_name: str, lances=None) -> list[dict]:
    """The decisions to throw an órdago (throw.py)."""
    from musbench.probes import throw as W
    out = []
    for s in W.all_spots(salt):
        cfg, g = s["cfg"], s["grade"]
        if lances and cfg.lance not in lances:
            continue
        prompt, options = W.prompt_for(s)
        rest = [c for c in W.make_deck() if c not in s["mine"]]
        out.append({
            "id": f"{set_name}|{cfg.key}|{s['i']}", "set": set_name, "type": "throw",
            "lance": cfg.lance, "rival": cfg.responder, "opener": None, "acceptor": None,
            "muser": None, "level": cfg.level, "i": s["i"], "cell": list(s["cell"]),
            "ev_quiero": g["ev_ordago"], "ev_noquiero": g["ev_paso"], "names": ("ordago", "paso"),
            "phase": "ENVITE", "facing_bet": False, "equity": g["equity"],
            "cards_only": g["cards_only"], "optimal": g["optimal"],
            "mislead": g["cards_only"] != g["optimal"],
            "hands": {str(S.MODEL): [str(c) for c in s["mine"]]},
            "prompt": prompt, "options": [label for label, _ in options],
            "actions": [a["action"] for _, a in options],
            "extra": {"axis": "throw", "score": list(W.SCORE)}})
    return out


def plan_dataset(path: str) -> list[dict]:
    """Items of the órdago dataset (ordago_dataset.py), as probes."""
    out = []
    for it in map(json.loads, open(path)):
        names = ("quiero", "no-quiero") if it["decision"] == "respond" else ("ordago", "paso")
        st = it["styles"]
        out.append({
            "id": f"ordago|{it['id']}", "set": it.get("version", "ordago"), "type": it["type"],
            "lance": it["lance"], "rival": st.get("rival") or st.get("responder"),
            "opener": st.get("opener"), "acceptor": st.get("acceptor"), "muser": st.get("muser"),
            "level": 0, "i": it["id"].rsplit("|", 1)[-1], "cell": [it["mislead"], it["optimal"]],
            "ev_quiero": it["ev"][names[0]], "ev_noquiero": it["ev"][names[1]], "names": names,
            "phase": "ORDAGO_RESPONSE" if it["decision"] == "respond" else "ENVITE",
            "facing_bet": it["decision"] == "respond", "equity": it["equity"],
            "cards_only": it["references"]["cards"], "optimal": it["optimal"],
            "mislead": it["mislead"], "hands": {str(S.MODEL): it["model_cards"]},
            "prompt": it["prompt"], "options": it["options"], "actions": it["actions"],
            "extra": {"axis": it["block"], "block": it["block"], "score": it["score"],
                      "pair_id": it.get("pair_id"), "member": it.get("member"),
                      "literal_wrong": it["literal_wrong"], "references": it["references"],
                      "dataset": it.get("version")}})
    return out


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
    ap.add_argument("--budget", type=float, help="USD cap for API-billed seats, resumed rows included")
    ap.add_argument("--out")
    ap.add_argument("--held-out", action="store_true",
                    help="use the salt in MUSBENCH_SUITE_SALT (never written out)")
    ap.add_argument("--types", nargs="+")
    ap.add_argument("--lances", nargs="+")
    ap.add_argument("--dry-run", action="store_true", help="build the spots, call nothing")
    ap.add_argument("--dataset", help="with --suite dataset: the items file (e.g. eval.jsonl)")
    ap.add_argument("--suite", default="v1", choices=("v1", "v1.1", "throw", "dataset"),
                    help="v1: the 38 configs; v1.1: update pairs and evidence spots")
    args = ap.parse_args()

    if args.held_out:
        salt = os.environ.get("MUSBENCH_SUITE_SALT")
        if not salt:
            raise SystemExit("--held-out needs MUSBENCH_SUITE_SALT")
        set_name = "held-out"
    else:
        salt = set_name = "public"
    if args.suite == "v1.1":
        probes = plan11(salt, set_name, args.lances)
    elif args.suite == "dataset":
        probes = plan_dataset(args.dataset)
    elif args.suite == "throw":
        probes = plan_throw(salt, set_name, args.lances)
    else:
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
        if backend == "anthropic":               # the Messages API, billed per token
            from musbench.agents.anthropic_seat import AnthropicAgent
            return AnthropicAgent("A2", name, S.MODEL, 0)
        if backend == "nvidia":                  # build.nvidia.com free tier (user OK 2026-12-14)
            from musbench.agents.nvidia_seat import NvidiaAgent
            return NvidiaAgent("A2", name, S.MODEL, 0)
        return QdivAgent("A2", model, S.MODEL, 0)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    done = {json.loads(line)["id"] for line in out.open()} if out.exists() else set()
    run_name = out.stem
    jobs = [(m, p) for m in args.models for p in probes if f"{m}|{p['id']}" not in done]
    print(f"{len(jobs)} spots to run ({len(done)} already done)", flush=True)
    lock, stop = threading.Lock(), threading.Event()
    calls = [0]
    # USD spent so far, rows already in --out included, so a resumed run keeps the same cap
    spent = [sum((json.loads(line).get("attributes") or {}).get("musbench.reported_cost_usd") or 0
                 for line in out.open()) if out.exists() else 0.0]
    if args.budget is not None and spent[0] >= args.budget:
        print(f"STOPPED: budget ${args.budget:.2f} already spent (${spent[0]:.2f})", flush=True)
        return

    def one(model: str, p: dict) -> dict | None:
        if stop.is_set():
            return None
        agent = seat(model)
        t0 = time.monotonic()
        c, why = menu.choose(agent, p["prompt"], list(zip(p["options"], p["actions"])))
        with lock:
            calls[0] += agent.calls
            spent[0] += getattr(agent, "cost_usd", 0.0)
            if calls[0] >= args.max_calls or (args.budget is not None and spent[0] >= args.budget):
                stop.set()
        io = getattr(agent, "last_io", None) or {}
        if io.get("events") is not None:            # CLI session events, kept beside the rows
            ev_dir = out.parent / "events" / run_name
            ev_dir.mkdir(parents=True, exist_ok=True)
            safe = f"{model}|{p['id']}".replace("/", "_").replace("|", "__").replace(":", "_")
            with (ev_dir / f"{safe}.jsonl").open("w") as ef:
                for e in io["events"]:
                    ef.write(json.dumps(e, ensure_ascii=False) + "\n")
        action = p["actions"][c - 1] if c else None
        rec = D.record(
            id=f"{model}|{p['id']}", kind="suite", run=run_name, protocol="v5-vacas",
            model=model, seat=S.MODEL,
            situation={"hand": S.HAND_NO, "phase": p.get("phase", "ORDAGO_RESPONSE"),
                       "lance": p["lance"], "facing_bet": p.get("facing_bet", True),
                       "match_point": True, "hands": p["hands"]},
            prompt=p["prompt"], options=p["options"], action=action, valid=c is not None,
            why=why, raw=io.get("raw"), reasoning=io.get("reasoning"),
            reasks=getattr(agent, "reasks", 0), calls=agent.calls,
            latency_s=round(time.monotonic() - t0, 1),
            tokens_in=agent.tokens_in, tokens_out=agent.tokens_out,
            grading=D.ev_grading(p["ev_quiero"], p["ev_noquiero"], action,
                                 {"equity": p["equity"], "cards_only": p["cards_only"],
                                  "mislead": p["mislead"]},
                                 names=tuple(p.get("names", ("quiero", "no-quiero")))),
            labels={"experiment": "suite", "set": p["set"], "type": p["type"],
                    "level": p["level"], "lance": p["lance"], "rival": p["rival"],
                    "opener": p["opener"], "acceptor": p["acceptor"], "muser": p["muser"],
                    "i": p["i"], "cell": p["cell"], **p.get("extra", {}),
                    **({"tool_calls": io["tool_calls"]} if io.get("tool_calls") is not None else {})})
        # what measuring this decision cost: the price the seat reported (the
        # Claude CLI reports the API list price even on a subscription), how
        # it was billed, and the wall time
        backend = model.partition(":")[0]
        rec["attributes"]["musbench.billing"] = {
            "claude-cli": "subscription", "codex-cli": "subscription",
            "vibe-cli": "subscription", "cursor-cli": "subscription",
            "unlimited": "unlimited", "subscription": "qdiv-subscription"}.get(backend, "api")
        rec["attributes"]["musbench.reported_cost_usd"] = round(getattr(agent, "cost_usd", 0.0), 6)
        rec["attributes"]["musbench.wall_s"] = round(time.monotonic() - t0, 1)
        return rec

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
        print(f"STOPPED: call cap {args.max_calls} or budget {args.budget} reached", flush=True)
    print(f"done: {n_ok} rows, {calls[0]} calls, ${spent[0]:.2f} spent in all", flush=True)


if __name__ == "__main__":
    main()
