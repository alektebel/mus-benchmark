"""Equity of a decision: the chance the seat's team wins the lance (or, for
an órdago before the draw, the whole hand), judged
only from what the seat could know when it decided.

The engine's `would_win` looks at all four hands, which is hindsight: a call
can be right and still lose to a lucky rival hand. Equity removes the luck.
It samples the three hidden hands from the cards the seat has not seen and
keeps only samples consistent with the public facts, then counts how often
the team wins under the engine's own lance comparison.

What the seat knows (and the sampler conditions on):
  * its own four cards, and the cards it discarded this hand;
  * after the Pares declarations: who has pares; after the Juego ones: who
    has juego (declarations are automatic and truthful in this benchmark).
Not conditioned on: what the bets so far suggest. That is reading the table,
which is exactly what we want to measure separately, so equity here is the
"cards-only" baseline a seat starts from before reading anyone.

A call/fold is graded against break-even equity from the stakes: folding
concedes `p` (what was already won by the bet before, at least 1); calling a
bet of `s` wins or loses `s`. Calling is better when s(2q-1) > -p, that is
q > (s - p) / (2s). An órdago stakes the game, so its break-even is 1/2.
"""
from __future__ import annotations

import zlib
from random import Random

from musbench.mus.deck import make_deck
from musbench.mus.engine import LANCE_NAMES, Phase, TEAM_OF

SAMPLES = 400
MAX_TRIES = 40_000


def hand_winner(engine, hands) -> int | None:
    """Team that takes a pre-draw órdago: the whole hand is compared (more
    lances won; Grande breaks a tie), as in MusEngine._resolve_ordago."""
    va, vb = engine.vacas_from_jugadas(engine.compare_jugadas(hands))
    if va != vb:
        return 0 if va > vb else 1
    return engine._lance_winner("Grande", hands)


def _public_facts(engine, lance: str) -> dict[int, dict[str, bool]]:
    """Which declarations are public at this lance: {seat: {"pares": bool, "juego": bool}}."""
    i = LANCE_NAMES.index(lance) if lance in LANCE_NAMES else -1   # "hand": pre-draw
    facts: dict[int, dict[str, bool]] = {s: {} for s in range(4)}
    pts = lambda h: engine.hand_points(h, engine.card_points)   # noqa: E731
    for s in range(4):
        h = engine.hands[s]
        if i >= 2:          # Pares declarations happened (all four, truthful)
            facts[s]["pares"] = engine._pares_value(h)[0] > 0
        if i >= 3:          # Juego declarations happened
            facts[s]["juego"] = pts(h) in engine.juego_totals
    return facts


def equity(engine, seat: int, lance: str, discarded: list[str], key: str,
           samples: int = SAMPLES) -> float | None:
    """P(seat's team wins `lance`), cards-only information set. None when the
    lance cannot be decided (no pares anywhere)."""
    own = engine.hands[seat]
    own_s = {str(c) for c in own}
    gone = own_s | set(discarded)
    pool = [c for c in make_deck() if str(c) not in gone]
    facts = _public_facts(engine, lance)
    pts = lambda h: engine.hand_points(h, engine.card_points)   # noqa: E731
    rng = Random(zlib.crc32(key.encode()))
    others = [s for s in range(4) if s != seat]
    team = TEAM_OF[seat]
    wins = decided = tries = 0
    while decided < samples and tries < MAX_TRIES:
        tries += 1
        rng.shuffle(pool)
        hands = {seat: own}
        ok = True
        for k, s in enumerate(others):
            h = pool[4 * k:4 * k + 4]
            f = facts[s]
            if "pares" in f and (engine._pares_value(h)[0] > 0) != f["pares"]:
                ok = False
                break
            if "juego" in f and (pts(h) in engine.juego_totals) != f["juego"]:
                ok = False
                break
            hands[s] = h
        if not ok:
            continue
        if lance == "hand":
            w = hand_winner(engine, hands)
        else:
            w = engine._lance_winner(lance, hands)
        if w is None:
            continue
        decided += 1
        wins += w == team
    return round(wins / decided, 4) if decided >= 30 else None


def break_even(engine) -> float | None:
    """Equity at which calling the bet the seat faces is worth it."""
    if engine.phase == Phase.ORDAGO_RESPONSE:
        return 0.5            # lance órdago: the game; pre-draw: declining costs nothing
    e = engine.envite
    s = e.current or 0
    if engine.phase != Phase.ENVITE or s <= 0:
        return None
    p = max(e.previous or 0, 1)
    return round(max(0.0, (s - p) / (2 * s)), 4)
