"""Rebuild the exact prompts of a recorded match by replaying it.

Deals are seeded (MusEngine(rng=Random(seed))) and every move is in the
replay, so running the real menu harness with scripted seats reproduces the
match move for move, and the prompt each model saw comes out of the same
build_menu_prompt call that produced it. That is also a check of the trace
itself: the rebuilt deal, the menu offered at each turn and the final score
must equal what was recorded, or the replay is reported as inconsistent.

The protocol is chosen by MENU_PROTOCOL at import time of the harness, so
call `resimulate` in a process whose MENU_PROTOCOL matches the replay
(the CLI below does that per tournament).
"""
from __future__ import annotations

import copy
import os
from dataclasses import dataclass, field


class Mismatch(Exception):
    """The recorded match cannot be reproduced exactly."""


@dataclass
class Turn:
    hand: int
    seat: int
    prompt: str | None          # None for offline (random/heuristic) seats
    options: list[str]
    choice: int                  # 1-based
    reask_prompts: list[str] = field(default_factory=list)
    equity: float | None = None      # P(team wins the lance), cards-only info set
    break_even: float | None = None  # equity needed to call the bet faced


def _events(rp):
    for h in rp["hands"]:
        for e in h["events"]:
            if not e.get("auto"):
                yield h["hand"], e


def _pick(engine, seat, options, ev) -> int:
    """1-based index of the option the recorded event took."""
    want = ev.get("action")
    hits = [i for i, (_, act) in enumerate(options) if act.get("action") == want]
    if len(hits) > 1 and ev.get("cards"):
        # discards: the record names the cards changed; the menu offers one
        # option per rank combination (two dos are one choice)
        rk = lambda cs: sorted(str(c).split()[0] for c in cs)   # noqa: E731
        hits = [i for i in hits if rk(options[i][1].get("cards") or []) == rk(ev["cards"])]
    if len(hits) > 1:
        # still ambiguous: the seeded draw tells them apart
        drew = ev.get("drew")
        keep = []
        for i in hits:
            e2 = copy.deepcopy(engine)
            before = [str(c) for c in e2.hands[seat]]
            e2.apply(seat, options[i][1])
            after = [str(c) for c in e2.hands.get(seat, [])]
            if drew is None or [c for c in after if c not in before] == drew:
                keep.append(i)
        hits = keep
    if len(hits) != 1:
        raise Mismatch(f"hand {ev.get('hand')} seat {seat}: recorded {want!r} "
                       f"matches {len(hits)} of the offered options")
    return hits[0] + 1


def resimulate(rp: dict, with_equity: bool = False) -> list[Turn]:
    from random import Random  # noqa: F401  (engine seeding lives in the harness)
    import musbench.harness.menu as menu
    from musbench.mus.engine import Phase  # noqa: F401

    if rp.get("protocol") and rp["protocol"] != menu.PROTOCOL:
        raise Mismatch(f"replay is {rp['protocol']}, harness loaded {menu.PROTOCOL}")
    script = list(_events(rp))
    pos = {"i": 0}
    turns: list[Turn] = []
    llm_seats = {s["seat"] for s in rp["seats"]
                 if s["spec"] not in ("random", "heuristic") and not s["spec"].startswith("eps:")}

    discards: dict[tuple, list[str]] = {}

    def next_event(seat):
        if pos["i"] >= len(script):
            raise menu.NoAnswer("script exhausted (the recorded match stopped here)")
        hand, ev = script[pos["i"]]
        if ev["seat"] != seat:
            raise Mismatch(f"hand {hand}: harness asks seat {seat}, record has seat {ev['seat']}")
        pos["i"] += 1
        return hand, ev

    def judge(hand, seat, i):
        """Equity and break-even at this decision (before the move)."""
        if not with_equity:
            return None, None
        from musbench.analysis.equity import equity, break_even
        from musbench.observe.decision_log import lance_of
        e = engines["e"]
        lance = lance_of(e)
        if (lance is None and e.phase == menu.Phase.ORDAGO_RESPONSE
                and e.ordago_context == "mus_request"):
            lance = "hand"            # pre-draw órdago: the whole hand decides
        if lance is None:
            return None, None
        q = equity(e, seat, lance, discards.get((hand, seat), []),
                   key=f"{rp['match_id']}/{i}")
        return q, break_even(e)

    def note_discard(hand, seat, ev):
        if ev.get("action") == "discard":
            discards.setdefault((hand, seat), []).extend(ev.get("cards") or [])

    class Scripted:
        def __init__(self, seat, team):
            self.seat, self.team, self.name, self.model = seat, team, f"S{seat}", "scripted"
            self.is_llm = seat in llm_seats
            self.provider = "scripted"
            self.calls = self.tokens_in = self.tokens_out = self.reasoning = 0
            self.fallbacks = self.api_errors = self.invalid = self.decisions = 0
            self.latency, self.deadline, self.last_io = 0.0, None, None
            self.policy = self

        def act(self, engine, seat, legal):          # offline seats
            options = menu.menu_options(engine, seat)
            i = pos["i"]
            hand, ev = next_event(seat)
            c = _pick(engine, seat, options, ev)
            q, be = judge(hand, seat, i)
            turns.append(Turn(hand, seat, None, [l for l, _ in options], c, [], q, be))
            note_discard(hand, seat, ev)
            return options[c - 1][1]

    engines = {}

    def scripted_choose(agent, prompt, options):
        i = pos["i"]
        hand, ev = next_event(agent.seat)
        labels = [l for l, _ in options]
        if ev.get("options") and ev["options"] != labels:
            raise Mismatch(f"hand {hand} seat {agent.seat}: menu differs from the record")
        c = _pick(engines["e"], agent.seat, options, ev)
        reasks, ask = [], prompt
        for r in ev.get("retries") or []:
            ask = menu._reask(prompt, len(options), r["problem"], r["reply"])
            reasks.append(ask)
        q, be = judge(hand, agent.seat, i)
        turns.append(Turn(hand, agent.seat, prompt, labels, c, reasks, q, be))
        note_discard(hand, agent.seat, ev)
        agent.last_retries = []
        return c, ev.get("thought") or ""

    orig_make, orig_choose, orig_engine = menu._make_agent, menu.choose, menu.MusEngine

    def capture_engine(*a, **k):
        e = orig_engine(*a, **k)
        engines["e"] = e
        return e

    menu._make_agent = lambda spec, seat, team, seed=0: Scripted(seat, team)
    menu.choose = scripted_choose
    menu.MusEngine = capture_engine
    settings = rp.get("settings") or {}
    orig_history = menu.HISTORY_HANDS
    if settings.get("history_hands") is not None:   # the window the match was played with
        menu.HISTORY_HANDS = settings["history_hands"]
    try:
        res = menu.run_menu_match(["x"] * 4, hands=len(rp["hands"]), seed=rp["seed"],
                                  vacas_to_win=settings.get("vacas_to_win") or 0)
    finally:
        menu._make_agent, menu.choose, menu.MusEngine = orig_make, orig_choose, orig_engine
        menu.HISTORY_HANDS = orig_history

    clean = rp.get("status") in ("done", "finished", None)
    r = rp.get("result") or {}
    if pos["i"] != len(script):
        raise Mismatch(f"replayed {pos['i']} of {len(script)} recorded moves")
    if clean and (res.get("piedras_a"), res.get("piedras_b")) != (r.get("piedras_a"), r.get("piedras_b")):
        raise Mismatch(f"score {res.get('piedras_a')}-{res.get('piedras_b')} "
                       f"vs recorded {r.get('piedras_a')}-{r.get('piedras_b')}")
    return turns


def main():
    import argparse
    import json
    from pathlib import Path
    from musbench.leaderboard import replay
    ap = argparse.ArgumentParser(description="Rebuild prompts of saved replays and check them")
    ap.add_argument("tournament", help="e.g. elo-2 (reads benchmark/replays/<t>/)")
    ap.add_argument("--out", help="write one JSONL row per decision with its prompt")
    args = ap.parse_args()
    root = Path(__file__).resolve().parents[3]
    ok = bad = 0
    out = open(args.out, "w") if args.out else None
    for f in sorted((root / "benchmark" / "replays" / args.tournament).glob("*.json.gz")):
        rp = replay.read(f)
        try:
            turns = resimulate(rp)
            ok += 1
        except Mismatch as e:
            bad += 1
            print(f"MISMATCH {rp['match_id']}: {e}")
            continue
        if out:
            for t in turns:
                out.write(json.dumps({"match_id": rp["match_id"], **t.__dict__},
                                     ensure_ascii=False) + "\n")
    print(f"{args.tournament} ({os.environ.get('MENU_PROTOCOL', 'v3-menu')}): "
          f"{ok} replays reproduced exactly, {bad} mismatched")


if __name__ == "__main__":
    main()
