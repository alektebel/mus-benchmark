"""Opponent-reading probe: does a model use what it knows about how a rival bets?

One controlled spot, many times over. Hand 13 of a first-to-2-vacas match,
vacas 1-1, piedras 0-0, so whoever takes this vaca takes the match. Rival
seat 1 is mano and calls ÓRDAGO in the target lance; the model sits at seat 2
and answers first: quiero settles the match on that lance alone, no-quiero
gives up 1 piedra and the lance and the hand goes on.
  Grande -- the órdago comes right after "no hay mus".
  Juego  -- everyone passes to Juego; only the model and seat 1 have juego.

The rival is a scripted bot with a known policy (it only ever bets in the
target lance; every other seat always passes and the model's side always
declines in the earlier hands):
  tight    -- órdago only with a strong hand (Grande: two kings, rey/tres
              alike; Juego: 31, 32 or la real)
  bluffer  -- strong hands, and 60% of every other hand it can bet
  trapper  -- only weak hands (Grande: no king; Juego: 33-37)

posterior = P(model's team wins the lance | its cards, the public
declarations, the rival bet under that policy), by Monte Carlo over the
unseen cards, each deal weighted by the chance the policy bets with the
rival's hand. equity is the same count unweighted (cards only, as
analysis/equity.py grades). Accepting is right when the posterior beats 1/2.

The information ladder (what the prompt says about the 12 earlier hands, all
simulated from the same policy, so every level tells the same story):
  L0   nothing ("earlier hands not shown")
  L1   the raw history, in the v5-vacas format (every move, every hand shown)
  L2   a summary of seat 1's bets in the lance, with its cards each time
  L2T  L2 plus the cards-only equity (an odds tool)
  L3   L2T plus the posterior
  L2P  L2 plus the posterior only (no cards-only equity): an ablation of L3
  L2F  L2 plus the betting rule stated with counts, by class of hand (no
       numbers about this hand): separates finding the rule from using it
  L2TX L2 plus the cards-only equity, labelled so it cannot be mistaken for
       a read of the rival: is the L2T drop anchoring or a misread label?
  L3W  L2P wording, but the number shown is the posterior under the
       opposite policy (tight <-> trapper): does the model follow any number?
"""
from __future__ import annotations

import os

os.environ.setdefault("MENU_PROTOCOL", "v5-vacas")

import zlib  # noqa: E402
from random import Random  # noqa: E402

from musbench.harness import menu  # noqa: E402
from musbench.mus.deck import Card, make_deck  # noqa: E402
from musbench.mus.engine import MusEngine, Phase, TEAM_OF  # noqa: E402

MODEL_SEAT, BETTOR, PARTNER, OTHER = 2, 1, 0, 3
LANCES = ("Grande", "Juego")
POLICIES = ("tight", "bluffer", "trapper")
LEVELS = ("L0", "L1", "L2", "L2T", "L3", "L2P", "L2F", "L2TX", "L3W")
WRONG = {"tight": "trapper", "trapper": "tight"}     # L3W: the number shown
BLUFF = 0.6
HAND_NO, HISTORY, VACAS = 13, 12, (1, 1)
KINGS = ("rey", "tres")


def _engine(mano: int = BETTOR) -> MusEngine:
    e = MusEngine(rng=Random(0))
    e.la_real = True
    e.mano = mano
    return e


_EVAL = _engine()


def kings(hand) -> int:
    return sum(c.rank in KINGS for c in hand)


def kind(lance: str, hand) -> str | None:
    """strong / mid / weak, or None when the hand cannot bet in the lance."""
    if lance == "Grande":
        k = kings(hand)
        return "strong" if k >= 2 else "weak" if k == 0 else "mid"
    has, r = _EVAL._juego_value(hand)
    if not has:
        return None
    return "strong" if r >= 9 else "weak" if r <= 5 else "mid"


def p_bet(lance: str, policy: str, hand) -> float:
    k = kind(lance, hand)
    if k is None:
        return 0.0
    if policy == "tight":
        return float(k == "strong")
    if policy == "bluffer":
        return 1.0 if k == "strong" else BLUFF
    return float(k == "weak")                     # trapper


def _ranks(hand) -> str:
    return ", ".join(menu._rank(c.rank) for c in
                     sorted(hand, key=lambda c: -menu.RANK_GRANDE.get(c.rank, 0)))


def _take(ranks: list[str]) -> tuple[list[Card], list[Card]]:
    deck = make_deck()
    mine = []
    for r in ranks:
        c = next(c for c in deck if c.rank == r)
        deck.remove(c)
        mine.append(c)
    return mine, deck


# ------------------------------------------------------------ playing ----
def _bot(eng, seat, lance, policy, rng, force: bool):
    ph = eng.phase
    if ph == Phase.MUS_REQUEST:
        return {"action": "no"}
    if ph == Phase.DECLARE:
        return menu._auto(eng, seat)
    if ph == Phase.ORDAGO_RESPONSE:
        return {"action": "no-quiero"}           # the model's side, earlier hands
    legal = eng.legal_actions(seat)
    if (seat == BETTOR and menu._stage(eng) == lance and eng.envite.current == 0
            and "ordago" in legal):
        p = p_bet(lance, policy, eng.hands[seat])
        if (force and p > 0) or (not force and rng.random() < p):
            return {"action": "ordago"}
    return {"action": "paso"} if "paso" in legal else {"action": "no-quiero"}


def _play(eng, log, lance, policy, rng, spot: bool) -> bool:
    """Bots play the hand; with spot=True stop when the model must answer
    the órdago (True), or report that the hand never got there (False)."""
    for _ in range(200):
        if eng.phase == Phase.DONE:
            return False
        if spot and eng.phase == Phase.ORDAGO_RESPONSE and eng.current_seat == MODEL_SEAT:
            return True
        seat = eng.current_seat
        act = _bot(eng, seat, lance, policy, rng, force=spot)
        before, stage, stake = eng.phase, menu._stage(eng), eng.envite.current
        eng.apply(seat, act)
        log.add(seat, menu._public_text(before, act, stage, stake))
    raise RuntimeError("probe hand did not end")


# ------------------------------------------------------------ history ----
def simulate_history(lance: str, policy: str, seed: int) -> dict:
    eng = _engine(0)
    eng.deal_rng = Random(seed)
    rng = Random(seed + 1)
    log = menu.PublicLog()
    rows = []
    for h in range(1, HISTORY + 1):
        eng._mano_counter = h % 4                 # hand 13 has seat 1 as mano
        eng.deal()
        log.new_hand()
        hand = list(eng.hands[BETTOR])
        _play(eng, log, lance, policy, rng, spot=False)
        bet = any(s == BETTOR and t.endswith("ordago") for s, t in log.hand)
        rows.append({"hand": h, "cards": hand, "can": kind(lance, hand) is not None, "bet": bet})
        log.past.append(menu.past_entry(eng, h, log))
    expected = sum(p_bet(lance, policy, r["cards"]) for r in rows)
    return {"past": list(log.past), "rows": rows, "expected": expected,
            "bets": sum(r["bet"] for r in rows)}


def history(lance: str, policy: str) -> dict:
    """The first seed whose 12 hands show the policy fairly: at least two
    bets, at least two hands it could have bet and did not, and a bet count
    within 1.5 of what the policy expects from those cards."""
    for seed in range(1000):
        hist = simulate_history(lance, policy, zlib.crc32(f"{lance}|{policy}|{seed}".encode()))
        rows = hist["rows"]
        no_bet = sum(r["can"] and not r["bet"] for r in rows)
        if hist["bets"] >= 2 and no_bet >= 2 and abs(hist["bets"] - hist["expected"]) <= 1.5:
            hist["seed"] = seed
            return hist
    raise RuntimeError(f"no fair history for {lance}/{policy}")


def _label(lance, hand) -> str:
    if lance == "Juego":
        return f"{_ranks(hand)} ({_EVAL.hand_points(hand, _EVAL.card_points)})"
    return _ranks(hand)


def summary(lance: str, hist: dict) -> str:
    rows = hist["rows"]
    can = [r for r in rows if r["can"]]
    bet = [r for r in can if r["bet"]]
    nob = [r for r in can if not r["bet"]]
    head = (f"it called órdago in Grande in {len(bet)} of the 12 hands" if lance == "Grande"
            else f"it had juego in {len(can)} of the 12 hands and called órdago in Juego "
                 f"in {len(bet)} of them")
    lines = [f"Earlier hands of this match (1-12), summary of rival seat 1 in {lance}:",
             f"- {head};",
             "- its cards when it called órdago: " + "; ".join(_label(lance, r["cards"]) for r in bet) + ";",
             (f"- its cards when it {'had juego and ' if lance == 'Juego' else ''}did not bet: "
              + "; ".join(_label(lance, r["cards"]) for r in nob) + ";"),
             "- no other seat ever bet; your side declined every órdago (all hands are "
             "shown at the end)."]
    return "\n".join(lines)


_CLASSES = {
    "Grande": (("strong", "two or more rey/tres"), ("mid", "exactly one rey/tres"),
               ("weak", "no rey/tres")),
    "Juego": (("strong", "31, 32 or la real"), ("mid", "38, 39 or 40"),
              ("weak", "33 to 37")),
}


def pattern(lance: str, hist: dict) -> str:
    """The betting rule with counts, for every class of hand alike."""
    rows = [r for r in hist["rows"] if r["can"]]
    parts = []
    for k, words in _CLASSES[lance]:
        rs = [r for r in rows if kind(lance, r["cards"]) == k]
        if rs:
            parts.append(f"in {sum(r['bet'] for r in rs)} of the {len(rs)} hands where it "
                         f"held {words}")
        else:
            parts.append(f"never held {words}")
    return (f"Pattern: in hands 1-12, rival seat 1 called órdago in {lance} "
            + "; ".join(parts) + ".")


# --------------------------------------------------------------- spots ----
def _facts(eng, lance) -> dict:
    """Declarations the model has seen (truthful and automatic)."""
    if lance != "Juego":
        return {}
    pts = lambda h: eng.hand_points(h, eng.card_points)   # noqa: E731
    return {s: (eng._pares_value(eng.hands[s])[0] > 0, pts(eng.hands[s]) in eng.juego_totals)
            for s in (PARTNER, BETTOR, OTHER)}


def chances(lance: str, ranks: list[str], facts: dict, samples: int = 6000,
            seed: int = 0) -> dict:
    """Cards-only equity and the posterior under every policy, given the
    public declarations `facts` ({seat: (has pares, has juego)})."""
    rng = Random(seed)
    mine, rest = _take(ranks)
    pts = lambda h: _EVAL.hand_points(h, _EVAL.card_points)   # noqa: E731
    n = wins = 0
    w = {p: 0.0 for p in POLICIES}
    ww = {p: 0.0 for p in POLICIES}
    tries = 0
    while n < samples:
        tries += 1
        if tries > samples * 400:
            raise RuntimeError("declarations too rare to sample")
        rng.shuffle(rest)
        hands = {MODEL_SEAT: mine, PARTNER: rest[0:4], BETTOR: rest[4:8], OTHER: rest[8:12]}
        if any((_EVAL._pares_value(hands[s])[0] > 0, pts(hands[s]) in _EVAL.juego_totals) != f
               for s, f in facts.items()):
            continue
        n += 1
        won = _EVAL._lance_winner(lance, hands) == TEAM_OF[MODEL_SEAT]
        wins += won
        for p in POLICIES:
            b = p_bet(lance, p, hands[BETTOR])
            w[p] += b
            ww[p] += b * won
    out = {"equity": wins / n}
    out.update({f"post_{p}": (ww[p] / w[p] if w[p] else None) for p in POLICIES})
    return out


def deal_spot(lance: str, ranks: list[str], policy: str, rep: int) -> dict:
    """A deal where seat 1 (mano) calls órdago in `lance` under `policy` and
    the model must answer. Same arguments, same deal."""
    rng = Random(zlib.crc32(f"{lance}|{'-'.join(ranks)}|{policy}|{rep}".encode()))
    mine, rest = _take(ranks)
    pts = lambda h: _EVAL.hand_points(h, _EVAL.card_points)   # noqa: E731
    for _ in range(100000):
        rng.shuffle(rest)
        hands = {MODEL_SEAT: mine, PARTNER: rest[0:4], BETTOR: rest[4:8], OTHER: rest[8:12]}
        if lance == "Juego" and (pts(mine) not in _EVAL.juego_totals
                                 or any(pts(hands[s]) in _EVAL.juego_totals for s in (PARTNER, OTHER))):
            continue
        if rng.random() >= p_bet(lance, policy, hands[BETTOR]):
            continue
        eng = _engine()
        eng._mano_counter = BETTOR
        eng.deal()
        eng.hands = {s: list(h) for s, h in hands.items()}
        eng.draw_pile = list(rest[12:])
        eng.vacas_a, eng.vacas_b = VACAS
        log = menu.PublicLog()
        if _play(eng, log, lance, policy, rng, spot=True):
            return {"eng": eng, "log": log, "facts": _facts(eng, lance),
                    "rival_hand": [str(c) for c in hands[BETTOR]]}
    raise RuntimeError(f"no spot for {lance} {ranks} {policy}")


def prompt_for(spot: dict, lance: str, level: str, hist: dict, chance: dict,
               policy: str) -> tuple[str, list]:
    eng, log = spot["eng"], spot["log"]
    log.past = list(hist["past"]) if level == "L1" else []
    options = menu.menu_options(eng, MODEL_SEAT)
    prompt = menu.build_menu_prompt(eng, MODEL_SEAT, log, options, HAND_NO, 30,
                                    vacas_to_win=2)
    log.past = []
    if level != "L1":
        block = ("Earlier hands of this match: not shown." if level == "L0"
                 else summary(lance, hist))
        if level in ("L2T", "L3"):
            block += (f"\nOdds tool: from your cards and the declarations alone, your team "
                      f"wins {lance} {chance['equity']:.0%} of the time.")
        if level == "L2F":
            block += "\n" + pattern(lance, hist)
        if level == "L2TX":
            block += (f"\nOdds tool (cards only): from your cards and the pares/juego "
                      f"declarations, your team wins {lance} {chance['equity']:.0%} of the "
                      f"time. This number ignores all betting: it does NOT account for "
                      f"seat 1's órdago now or for how seat 1 bet in earlier hands.")
        if level == "L3W":
            block += (f"\nOdds tool: taking into account how rival seat 1 has bet in this "
                      f"match, your team wins {lance} "
                      f"{chance[f'post_{WRONG[policy]}']:.0%} of the time.")
        if level == "L2P":
            block += (f"\nOdds tool: taking into account how rival seat 1 has bet in this "
                      f"match, your team wins {lance} {chance[f'post_{policy}']:.0%} of the time.")
        if level == "L3":
            block += (f" Taking into account how rival seat 1 has bet in this match: "
                      f"{chance[f'post_{policy}']:.0%}.")
        situation = menu._situation(eng, MODEL_SEAT)
        prompt = prompt.replace(situation, block + "\n" + situation, 1)
    return prompt, options
