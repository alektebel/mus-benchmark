"""MHH, the mus hand history format (spec: docs/formats/mhh.md).

One JSON object per hand, self-contained: the rules variant, the seats, the
mano, the score before, the cards dealt, every action in order as a short
string, the cards changed and drawn, the cards shown, the lance results and
the payoff. Modelled on the Poker Hand History format (PHH): a plain,
versioned record that any program can replay without this codebase.

Card codes: rank then suit. Ranks 1 (as), 2 (dos), 3 (tres), 4, 5, 6, 7,
S (sota), C (caballo), R (rey); suits o (oros), c (copas), e (espadas),
b (bastos). "Ro" is the rey de oros, "1e" the as de espadas.

Actions: "s<seat> <verb> [args]", where the verb is one of
  mus | no | perete                         (mus request; "no" = no hay mus)
  ordago                                    (before the draw, or in a lance)
  discard <cards> | draw <cards>            (mus draw)
  <Lance> tengo | <Lance> no-tengo          (Pares, Juego declarations)
  <Lance> paso | envido <n> | y-yo <n> | reenvido <n> | quiero | no-quiero | ordago
"""
from __future__ import annotations

FORMAT = "mhh/1"
RANK = {"as": "1", "dos": "2", "tres": "3", "cuatro": "4", "cinco": "5", "seis": "6",
        "siete": "7", "sota": "S", "caballo": "C", "rey": "R"}
SUIT = {"oros": "o", "copas": "c", "espadas": "e", "bastos": "b"}
_RANK_BACK = {v: k for k, v in RANK.items()}
_SUIT_BACK = {v: k for k, v in SUIT.items()}
LANCES = ("Grande", "Chica", "Pares", "Juego", "Punto")

# Rules variants by protocol (engine flags in force when it was played).
VARIANTS = {
    # la real is on from v4 (menu.py: engine.la_real = V4; commit 49a67c3)
    "v3-menu": {"tres_is_rey": True, "as_dos_pair": False, "la_real": False, "perete": True,
                "vaca": 40, "accepted_lance_ordago": "that lance decides the vaca",
                "note": "engine ranked rey/tres as middling Chica cards (fixed in v4)"},
    "v4-menu": {"tres_is_rey": True, "as_dos_pair": False, "la_real": True, "perete": True,
                "vaca": 40, "accepted_lance_ordago": "that lance decides the vaca"},
    "v4-en": {"tres_is_rey": True, "as_dos_pair": False, "la_real": True, "perete": True,
              "vaca": 40, "accepted_lance_ordago": "that lance decides the vaca"},
    "v5-vacas": {"tres_is_rey": True, "as_dos_pair": False, "la_real": True, "perete": True,
                 "vaca": 40, "accepted_lance_ordago": "that lance decides the vaca",
                 "match": "first to 2 vacas"},
}


def code(card: str) -> str:
    """'rey de oros' -> 'Ro'."""
    rank, _, palo = card.partition(" de ")
    return RANK[rank] + SUIT[palo]


def uncode(c: str) -> str:
    """'Ro' -> 'rey de oros'."""
    return f"{_RANK_BACK[c[:-1]]} de {_SUIT_BACK[c[-1]]}"


def _cards(cs) -> list[str]:
    return [code(c) for c in cs or []]


def _action(e: dict) -> list[str]:
    """MHH action strings for one replay event."""
    s, a, ph = f"s{e['seat']}", e["action"], e["phase"]
    stage = e.get("stage") or e.get("lance")
    if ph == "MUS_REQUEST":
        return [f"{s} {a}"]
    if ph == "MUS_DRAW":
        out = [f"{s} discard {' '.join(_cards(e.get('cards')))}".rstrip()]
        if e.get("drew"):
            out.append(f"{s} draw {' '.join(_cards(e['drew']))}")
        return out
    if ph == "ORDAGO_RESPONSE" and stage == "mus":
        return [f"{s} {a}"]
    if a in ("envido", "y-yo", "reenvido"):
        # `stake` is what the seat faced; the bet's new total follows the
        # engine's ladder: envido 2, y-yo +2, reenvido x2
        faced = e.get("stake") or 0
        total = 2 if a == "envido" else faced + 2 if a == "y-yo" else faced * 2
        return [f"{s} {stage} {a} {total}"]
    return [f"{s} {stage} {a}"]


def from_replay(replay: dict) -> list[dict]:
    """MHH hands from a `mus-replay/1` match."""
    if replay.get("format") != "mus-replay/1":
        raise ValueError(f"not a mus-replay/1: {replay.get('format')}")
    seats = [{"seat": s["seat"], "team": s["team"], "player": s.get("model"),
              "name": s.get("name")} for s in replay["seats"]]
    variant = VARIANTS.get(replay.get("protocol"))
    out, before, vacas = [], [0, 0], [0, 0]
    for h in replay["hands"]:
        if "dealt" not in h:                 # a hand the match stopped inside
            continue
        actions = [x for e in h["events"] for x in _action(e)]
        rec = {
            "format": FORMAT, "match_id": replay["match_id"], "hand": h["hand"],
            "protocol": replay.get("protocol"), "variant": variant, "seats": seats,
            "mano": h["mano"],
            "score_before": {"piedras": list(before), "vacas": list(vacas)},
            "dealt": {str(k): _cards(v) for k, v in h["dealt"].items()},
            "actions": actions,
            "shown": {str(k): _cards(v) for k, v in (h.get("showdown") or {}).items()},
            "lances": {k: (None if v is None else "AB"[v]) for k, v in (h.get("lances") or {}).items()},
            "truth": {k: (None if v is None else "AB"[v]) for k, v in (h.get("truth") or {}).items()},
            "locked_envites": h.get("locked_envites") or [],
            "ordago_caller": h.get("ordago_caller"),
            "payoff": h.get("gain"),
            "score_after": {"piedras": h.get("points_after"), "vacas": h.get("vacas_after")},
        }
        out.append(rec)
        before = list(h.get("points_after") or before)
        vacas = list(h.get("vacas_after") or vacas)
    return out


def validate(rec: dict) -> list[str]:
    """Problems with an MHH record (empty if none)."""
    errs = []
    if rec.get("format") != FORMAT:
        errs.append("format")
    dealt = rec.get("dealt") or {}
    if sorted(dealt) != ["0", "1", "2", "3"] or any(len(v) != 4 for v in dealt.values()):
        errs.append("dealt: four seats of four cards")
    seen = [c for v in dealt.values() for c in v]
    if len(set(seen)) != len(seen):
        errs.append("dealt: a card twice")
    for c in seen + [c for v in (rec.get("shown") or {}).values() for c in v]:
        try:
            uncode(c)
        except (KeyError, IndexError):
            errs.append(f"card code {c!r}")
    for a in rec.get("actions") or []:
        if not a.startswith("s") or not a[1:2].isdigit():
            errs.append(f"action {a!r}")
    if rec.get("mano") not in (0, 1, 2, 3):
        errs.append("mano")
    return errs
