"""One row per decision: who decided, in what situation, and how it turned out.

This is the deterministic half of the trace analysis: everything here comes
from the replay and the engine's view of all four hands, no model involved.
The definitions match the site's skill metrics (leaderboard/skills.py):
facing a bet = an envite with a stake on the table or an órdago to answer;
a call/fold is right when the lance outcome agrees with it; a bet from the
bottom third of hands is a bluff, from the top third a value bet.

Segments ("casuistics") are built from situation fields only, never from the
outcome, so a segment can be compared across models fairly:
    <stage> | <facing|open> | <weak|mid|strong> | <mano|second|third|postre> | <pressure>
"""
from __future__ import annotations

from musbench.leaderboard.skills import AGGRESSIVE

POSITION = {0: "mano", 1: "second", 2: "third", 3: "postre"}


def _strength_band(st):
    if st is None:
        return "n/a"
    return "weak" if st < 1 / 3 else "strong" if st >= 2 / 3 else "mid"


def _kind(e) -> str:
    a = e.get("action") or ""
    if a == "discard":
        return f"change {len(e.get('cards') or [])}"
    if a in ("mus", "no"):
        return {"mus": "mus", "no": "no hay mus"}[a]
    return a


def _harness(spec: str) -> str:
    head = spec.split(":", 1)[0] if ":" in spec else spec
    return {"claude-cli": "Claude Code", "codex-cli": "Codex CLI", "cursor-cli": "Cursor CLI",
            "anthropic": "Claude API", "qdiv": "QDivZero API", "typesafe": "TypeSafe API",
            "random": "offline", "heuristic": "offline"}.get(head, head)


def rows(rp: dict) -> list[dict]:
    seats = {s["seat"]: s for s in rp["seats"]}
    clean = rp.get("status") in ("done", "finished", None)
    out = []
    for h in rp["hands"]:
        lances = h.get("lances") or {}
        mano = h.get("mano", 0)
        # cards each seat holds right now: dealt, then updated at every
        # discard (a second round of mus happens after the first draw)
        held = {int(k): list(v) for k, v in (h.get("dealt") or {}).items()}
        last_by_seat_stage: dict[tuple, str] = {}
        for i, e in enumerate(h["events"]):
            seat = e.get("seat")
            cards_now = list(held.get(seat) or [])
            if e.get("action") == "discard" and seat in held:
                held[seat] = [c for c in held[seat] if c not in (e.get("cards") or [])] + list(e.get("drew") or [])
            stage = e.get("stage") or e.get("lance") or ""
            if e.get("auto"):
                last_by_seat_stage[(seat, stage)] = e.get("action") or ""
                continue
            s = seats[seat]
            team = seat % 2
            opp = seats[(seat + 1) % 4]
            facing = e.get("phase") == "ORDAGO_RESPONSE" or (
                e.get("phase") == "ENVITE" and (e.get("stake") or 0) > 0)
            ww, st, a = e.get("would_win"), e.get("strength"), e.get("action")
            if e.get("phase") == "ORDAGO_RESPONSE" and stage == "mus":
                ww = st = None     # pre-draw órdago, mis-graded as Grande in old replays
            after = e.get("points_after") or [None, None]
            delta = e.get("points_delta") or [0, 0]
            before = [after[0] - delta[0], after[1] - delta[1]] if None not in after else [None, None]
            mine, theirs = (before[team], before[1 - team]) if None not in before else (None, None)
            pressure = ("n/a" if mine is None else
                        "endgame" if max(mine, theirs) >= 30 else
                        "behind" if theirs - mine >= 10 else
                        "ahead" if mine - theirs >= 10 else "level")
            pos = POSITION[(seat - mano) % 4]
            band = _strength_band(st)
            cards = cards_now
            partner_last = last_by_seat_stage.get(((seat + 2) % 4, stage))
            correct = None
            if facing and ww is not None and a in ("quiero", "no-quiero"):
                correct = (a == "quiero") == bool(ww)
            bet_type = None
            if a in AGGRESSIVE and st is not None:
                bet_type = "bluff" if st < 1 / 3 else "value" if st >= 2 / 3 else "middle"
            row = {
                "tournament": rp.get("tournament"), "protocol": rp.get("protocol"),
                "match_id": rp["match_id"], "status": rp.get("status") or "done", "clean": clean,
                "hand": h["hand"], "event": i, "seat": seat, "team": "AB"[team],
                "model": s["model"], "spec": s["spec"], "harness": _harness(s["spec"]),
                "effort": s["spec"].rsplit("@", 1)[1] if "@" in s["spec"] else None,
                "opponent": opp["model"], "is_llm": s["spec"] not in ("random", "heuristic"),
                # situation (what the seat could know or what we condition on)
                "phase": e.get("phase"), "stage": stage, "facing_bet": facing,
                "stake": e.get("stake"), "strength": st, "strength_band": band,
                "position": pos, "pressure": pressure, "score_mine": mine, "score_theirs": theirs,
                "partner_last": partner_last, "menu_size": len(e.get("options") or []) or None,
                "cards": [c.split()[0] for c in cards],
                "segment": " | ".join([stage or "?", "facing" if facing else "open", band, pos, pressure]),
                # decision
                "action": a, "kind": _kind(e), "public": e.get("public"),
                "options": e.get("options"), "reason": e.get("thought"),
                "retries": len(e.get("retries") or []), "retry_detail": e.get("retries"),
                # outcome (engine truth)
                "would_win": ww, "correct": correct, "bet_type": bet_type,
                "lance_won": (lances.get(e.get("lance")) == team) if e.get("lance") in lances
                             and lances.get(e.get("lance")) is not None else None,
                "points_delta_mine": delta[team] - delta[1 - team],
            }
            out.append(row)
            last_by_seat_stage[(seat, stage)] = a or ""
    return out
