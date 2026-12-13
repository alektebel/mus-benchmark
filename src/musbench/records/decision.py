"""Decision records, `musbench.decision/1` (spec: docs/formats/decision-record.md).

One JSON object per model decision, whatever produced it: a tournament
match, the opponent-reading probe (E4) or the bot suite. Model-call fields
use the OpenTelemetry GenAI semantic-convention attribute names, so the
records load into tracing tools (Langfuse, any OTel backend) as they are.

    python -m musbench.records.decision results/probe/grid.jsonl ... --out decisions.jsonl
    python -m musbench.records.decision benchmark/replays/elo-2/*.json.gz --out elo2.jsonl
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path

SCHEMA = "musbench.decision/1"
V_DECLINE = 0.5            # value of a declined órdago at match point (probe, suite)

PROVIDERS = {"anthropic": "anthropic", "claude-cli": "anthropic", "codex": "openai",
             "cursor": "cursor", "qdiv": "qdivzero", "unlimited": "qdivzero",
             "typesafe": "typesafe", "random": "offline", "heuristic": "offline"}


def provider(model: str, spec: str | None = None) -> str:
    head = (spec or model or "").split(":")[0]
    return PROVIDERS.get(head, head or "unknown")


def record(*, id: str, kind: str, run: str, protocol: str | None, model: str,
           spec: str | None = None, seat: int, situation: dict, prompt: str | None,
           options: list, action: str | None, valid: bool, why: str | None = None,
           raw: str | None = None, reasoning: str | None = None, reasks: int | None = None,
           calls: int | None = None, latency_s: float | None = None,
           tokens_in: int | None = None, tokens_out: int | None = None,
           grading: dict | None = None, labels: dict | None = None,
           commit: str | None = None) -> dict:
    return {
        "schema": SCHEMA,
        "id": id,
        "source": {"kind": kind, "run": run, "protocol": protocol, "commit": commit},
        "attributes": {
            "gen_ai.operation.name": "chat",
            "gen_ai.provider.name": provider(model, spec),
            "gen_ai.request.model": model,
            "gen_ai.usage.input_tokens": tokens_in,
            "gen_ai.usage.output_tokens": tokens_out,
        },
        "player": {"model": model, "spec": spec, "seat": seat, "team": "A" if seat % 2 == 0 else "B"},
        "situation": situation,
        "input": {"prompt": prompt, "options": options},
        "output": {"action": action, "valid": valid, "why": why, "raw": raw,
                   "reasoning": reasoning, "reasks": reasks, "calls": calls,
                   "latency_s": latency_s},
        "grading": grading or {},
        "labels": labels or {},
    }


def ev_grading(ev_q: float, ev_nq: float, action: str | None, extra: dict | None = None,
               margin_floor: float = 0.0, names: tuple = ("quiero", "no-quiero")) -> dict:
    """EV-based grading for a two-way decision: by default the answer to an
    órdago; `names` = ("ordago", "paso") for the decision to throw one."""
    yes, no = names
    best = max(ev_q, ev_nq)
    chosen = ev_q if action == yes else ev_nq if action == no else None
    g = {"ev": {yes: ev_q, no: ev_nq},
         "optimal": yes if ev_q > ev_nq else no,
         "margin": abs(ev_q - ev_nq),
         "regret": None if chosen is None else round(best - chosen, 4)}
    g.update(extra or {})
    return g


# ---------------------------------------------------------- converters ----
def from_probe_row(r: dict, run: str) -> dict:
    """An opponent-probe (E4) row: the órdago is final (the partner always
    declines), so EV(quiero) = posterior and EV(no-quiero) = 1/2."""
    return record(
        id=r["key"], kind="probe", run=run, protocol="v5-vacas", model=r["model"], seat=2,
        situation={"hand": 13, "phase": "ORDAGO_RESPONSE", "lance": r["lance"],
                   "facing_bet": True, "match_point": True,
                   "cards": r["ranks"], "rival_hand": r.get("rival_hand")},
        prompt=r["prompt"], options=r["options"], action=r["action"], valid=r["valid"],
        why=r.get("why"), raw=r.get("reply_raw"), reasoning=r.get("reasoning"),
        reasks=r.get("reasks"), calls=r.get("calls"), latency_s=r.get("latency_s"),
        tokens_in=r.get("tokens_in"), tokens_out=r.get("tokens_out"),
        grading=ev_grading(r["posterior"], V_DECLINE, r["action"],
                           {"equity": r["equity"], "posterior": r["posterior"],
                            "shown": r.get("shown")}),
        labels={"experiment": "E4", "level": r["level"], "policy": r["policy"],
                "rep": r["rep"], "history_seed": r.get("history_seed")})


def from_suite_row(r: dict, run: str) -> dict:
    """A bot-suite row written by an older run_suite (new runs write records)."""
    return record(
        id=r["key"], kind="suite", run=run, protocol="v5-vacas", model=r["model"], seat=2,
        situation={"hand": 13, "phase": "ORDAGO_RESPONSE", "lance": r["lance"],
                   "facing_bet": True, "match_point": True, "hands": r.get("hands")},
        prompt=r["prompt"], options=r["options"], action=r["action"], valid=r["valid"],
        why=r.get("why"), raw=r.get("reply_raw"), reasoning=r.get("reasoning"),
        reasks=r.get("reasks"), calls=r.get("calls"), latency_s=r.get("latency_s"),
        tokens_in=r.get("tokens_in"), tokens_out=r.get("tokens_out"),
        grading=ev_grading(r["ev_quiero"], r["ev_noquiero"], r["action"],
                           {"equity": r["equity"], "cards_only": r["cards_only"],
                            "mislead": r["mislead"]}),
        labels={"experiment": "suite", "set": r["set"], "type": r["type"],
                "level": r["level"], "rival": r["rival"], "opener": r.get("opener"),
                "acceptor": r.get("acceptor"), "muser": r.get("muser"), "i": r["i"]})


def from_replay(rp: dict) -> list[dict]:
    """Model decisions of a `mus-replay/1` match. Replays keep the one-line
    reason but not the prompt or the raw reply, and token counts only per
    match: those fields are null here."""
    seats = {s["seat"]: s for s in rp["seats"]}
    out = []
    for h in rp["hands"]:
        for e in h["events"]:
            if e.get("auto") or e.get("fallback"):
                continue
            s = seats[e["seat"]]
            grading = {k: e[k] for k in ("would_win", "strength") if k in e}
            out.append(record(
                id=f"{rp['match_id']}|h{h['hand']}|t{e['turn']}", kind="tournament",
                run=rp["tournament"], protocol=rp.get("protocol"), commit=rp.get("commit"),
                model=s["model"], spec=s.get("spec"), seat=e["seat"],
                situation={"match_id": rp["match_id"], "hand": h["hand"], "mano": h.get("mano"),
                           "phase": e["phase"], "lance": e.get("lance"), "stake": e.get("stake"),
                           "facing_bet": e.get("facing_bet"), "holder": e.get("holder")},
                prompt=None, options=e.get("options") or [], action=e["action"], valid=True,
                why=e.get("thought"), reasks=e.get("retries"),
                grading=grading, labels={"experiment": rp["tournament"]}))
    return out


def validate(rec: dict) -> list[str]:
    errs = []
    for k in ("schema", "id", "source", "attributes", "player", "situation", "input",
              "output", "grading", "labels"):
        if k not in rec:
            errs.append(f"missing {k}")
    if rec.get("schema") != SCHEMA:
        errs.append("schema")
    out = rec.get("output") or {}
    if out.get("valid") and out.get("action") is None:
        errs.append("valid without action")
    if rec.get("source", {}).get("kind") not in ("tournament", "probe", "suite"):
        errs.append("source.kind")
    return errs


def convert(path: str) -> list[dict]:
    p = Path(path)
    if p.name.endswith(".json.gz"):
        return from_replay(json.load(gzip.open(p)))
    rows = [json.loads(line) for line in p.open() if line.strip()]
    run = p.stem
    out = []
    for r in rows:
        if r.get("schema") == SCHEMA:
            out.append(r)
        elif "ev_quiero" in r:
            out.append(from_suite_row(r, run))
        elif "posterior" in r:
            out.append(from_probe_row(r, run))
        else:
            raise ValueError(f"{path}: unknown row shape")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("inputs", nargs="+")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    n = bad = 0
    with open(args.out, "w") as f:
        for path in args.inputs:
            for rec in convert(path):
                errs = validate(rec)
                if errs:
                    bad += 1
                    print(f"{path}: {rec.get('id')}: {errs}", file=sys.stderr)
                    continue
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                n += 1
    print(f"wrote {n} records to {args.out} ({bad} rejected)")


if __name__ == "__main__":
    main()
