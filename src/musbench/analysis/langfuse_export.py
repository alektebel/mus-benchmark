"""Load the saved mus traces into a self-hosted Langfuse.

    MENU_PROTOCOL=v4-menu python -m musbench.analysis.langfuse_export elo-2 [--dry-run]

Mapping (one Langfuse trace per decision):
    session  = match_id            -> Sessions view: a whole match, move by move
    user     = model id            -> Users view: everything one model decided
    tags     = tournament, model, harness, stage, facing/open, strength band,
               position, score pressure, status, retried, bet type, right/wrong
    input    = the exact prompt (rebuilt by resim; elo-1 pilot matches played
               with uncommitted code fall back to cards + options)
    output   = the option chosen and the model's reason
    children = one generation per ask; a rejected ask is WARNING with the
               reason it was sent back
    scores   = correct (call/fold vs the engine), bet_type, lance_won,
               points (net piedras for the seat's team on this move), retries

Trace and score ids are derived from (match_id, hand, event), so running the
import again updates the same traces instead of duplicating them.

Keys: LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY (a project's API keys, created
in the Langfuse UI), LANGFUSE_BASE_URL (default http://localhost:3000).
Nothing is sent anywhere else; this is meant for the local instance only.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
LOCAL = ("localhost", "127.0.0.1", "[::1]")


def _tags(r: dict) -> list[str]:
    t = [r["tournament"], f"model:{r['model']}", f"harness:{r['harness']}",
         f"stage:{r['stage']}", "facing" if r["facing_bet"] else "open",
         f"hand:{r['strength_band']}", f"pos:{r['position']}", f"score:{r['pressure']}",
         f"status:{r['status']}", f"move:{r['kind']}"]
    if r["retries"]:
        t.append("retried")
    if r["bet_type"]:
        t.append(f"bet:{r['bet_type']}")
    if r["correct"] is not None:
        t.append("right" if r["correct"] else "wrong")
    if not r["is_llm"]:
        t.append("reference-player")
    return t


def traces(tournament: str, with_prompts: bool = True):
    """(row, resim.Turn or None) for every decision of the tournament."""
    from musbench.leaderboard import replay
    from musbench.analysis.casuistics import rows
    from musbench.analysis import resim
    for f in sorted((ROOT / "benchmark" / "replays" / tournament).glob("*.json.gz")):
        rp = replay.read(f)
        prompts = {}
        if with_prompts:
            try:
                for t in resim.resimulate(rp):
                    prompts.setdefault((t.hand, t.seat), []).append(t)
            except resim.Mismatch:
                prompts = {}
        seen: dict[tuple, int] = {}
        for r in rows(rp):
            k = (r["hand"], r["seat"])
            n = seen.get(k, 0)
            seen[k] = n + 1
            lst = prompts.get(k) or []
            t = lst[n] if n < len(lst) else None
            yield r, t


def export(tournament: str, dry_run: bool = False, limit: int | None = None) -> dict:
    from langfuse import Langfuse, propagate_attributes
    base = os.environ.get("LANGFUSE_BASE_URL", "http://localhost:3000")
    if not any(h in base for h in LOCAL):
        raise SystemExit(f"refusing to export to {base}: only the local Langfuse is allowed")
    lf = None
    if not dry_run:
        if not (os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY")):
            raise SystemExit("set LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY (project API keys)")
        lf = Langfuse(base_url=base)
        if not lf.auth_check():
            raise SystemExit("Langfuse rejected the keys")
    stats = {"traces": 0, "with_prompt": 0, "generations": 0, "scores": 0}
    for r, turn in traces(tournament):
        if limit and stats["traces"] >= limit:
            break
        key = f"{r['match_id']}/{r['hand']}/{r['event']}"
        prompt, reasks = (turn.prompt, turn.reask_prompts) if turn else (None, [])
        chosen = (turn.options[turn.choice - 1] if turn and turn.options else None)
        output = {"move": r["public"] or r["action"], "option": chosen, "why": r["reason"]}
        inp = prompt or {"cards": r["cards"], "options": r["options"],
                         "note": "exact prompt not recoverable (pilot run on uncommitted code)"}
        asks = [prompt] + list(reasks) if prompt else []
        stats["traces"] += 1
        stats["with_prompt"] += bool(prompt)
        stats["generations"] += len(asks)
        scores = [("points", float(r["points_delta_mine"]), "NUMERIC"),
                  ("retries", float(r["retries"]), "NUMERIC")]
        if r["correct"] is not None:
            scores.append(("correct", 1.0 if r["correct"] else 0.0, "BOOLEAN"))
        if r["bet_type"]:
            scores.append(("bet_type", r["bet_type"], "CATEGORICAL"))
        if r["lance_won"] is not None:
            scores.append(("lance_won", 1.0 if r["lance_won"] else 0.0, "BOOLEAN"))
        stats["scores"] += len(scores)
        if dry_run:
            if stats["traces"] == 1:
                print("sample trace:", key, "\n tags:", _tags(r), "\n output:", output,
                      "\n scores:", scores, "\n asks:", len(asks))
            continue
        tid = lf.create_trace_id(seed=key)
        meta = {k: str(r[k]) for k in ("segment", "stage", "position", "pressure",
                                         "strength_band", "harness", "opponent", "status",
                                         "protocol", "effort") if r.get(k) is not None}
        with propagate_attributes(session_id=r["match_id"], user_id=r["model"],
                                  tags=_tags(r), metadata=meta,
                                  trace_name=f"{r['stage'] or '?'}: {r['kind']}"):
            with lf.start_as_current_observation(
                    trace_context={"trace_id": tid}, name="decision", as_type="span",
                    input=inp, output=output,
                    metadata={k: r[k] for k in ("hand", "seat", "team", "cards", "stake",
                                                 "strength", "score_mine", "score_theirs",
                                                 "partner_last", "would_win", "retry_detail",
                                                 "spec")}) as root:
                for i, ask in enumerate(asks):
                    rejected = i < len(r["retry_detail"] or [])
                    det = (r["retry_detail"] or [])[i] if rejected else None
                    g = root.start_observation(
                        name=f"ask {i + 1}", as_type="generation", model=r["spec"],
                        input=ask, output=(det["reply"] if det else output),
                        level="WARNING" if rejected else "DEFAULT",
                        status_message=(f"sent back: {det['problem']}" if det else None))
                    g.end()
                for name, val, dtype in scores:
                    root.score_trace(name=name, value=val, data_type=dtype,
                                     score_id=f"{tid}-{name}")
    if lf:
        lf.flush()
    return stats


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("tournament")
    ap.add_argument("--dry-run", action="store_true", help="build everything, send nothing")
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()
    print(export(a.tournament, a.dry_run, a.limit))


if __name__ == "__main__":
    main()
