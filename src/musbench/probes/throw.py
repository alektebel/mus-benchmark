"""Tier A, the other half of the órdago: throwing it.

    python -m musbench.probes.run_suite --suite throw --dry-run

The model is mano (seat 2) and speaks first in Grande or Chica, with the
vaca at 36-36 and vacas 1-1, so the match is on the line. Two options:
paso, or órdago. Both rivals (seats 1 and 3) answer an órdago under one
known responder rule; their records (12 earlier answers to an órdago from
the model's team, with the cards shown) are in the prompt. Nothing about
this hand's rival cards is observed: the only evidence is how the rivals
answer órdagos. So the right throw depends on reading them: bluff into
rivals who fold, hold back middling hands against rivals who only accept
with strong ones, and throw only good hands into rivals who always accept.

Values, in probability of winning the match (vacas 1-1: the vaca decides it):
  órdago, both rivals decline   your team takes 1 piedra: V_UP
  órdago, either accepts        the lance decides the vaca: 1 if your team
                                wins it, else 0
  paso                          the lance is played out without bets
                                (the "en paso" point): V_UP if your team
                                wins it, else V_DOWN
  EV(órdago) = E[f * V_UP + (1 - f) * win],  f = (1 - a1)(1 - a3)
  EV(paso)   = E[win * V_UP + (1 - win) * V_DOWN]
over the 12 cards the model cannot see, where a1, a3 are the rivals'
probabilities of accepting with their hands. V_UP and V_DOWN are the
chance of winning a vaca from 37-36 and 36-37, from a random walk over the
piedras won per hand in 824 real hands of elo-1 and elo-2 (symmetrised,
órdago hands left out): 0.572 and 0.428. A declined órdago leaves the rest
of the hand to be played, which the table treats as a fresh hand: a
documented approximation, the same for every answer.

Cards-only play throws iff its team would win the lance against random
hands more than half the time (`equity` > 1/2): "órdago with a good hand".

Responder rules are acceptor rules from bots.py (P(quiero) by the
responder's hand class in the lance): never, cautious, brave, plus
`station` (always accepts) and two that change at hand 7 (`cowed`:
station then never; `emboldened`: never then station). A spot is kept
when a Bayesian reader of the records (Beta(1,1) per class; for a changing
rule, the change-point reader of suite11) reaches the true answer and the
two answers differ by at least MARGIN.
"""
from __future__ import annotations

import os

os.environ.setdefault("MENU_PROTOCOL", "v5-vacas")   # before the harness is imported

import zlib  # noqa: E402
from dataclasses import dataclass  # noqa: E402
from random import Random  # noqa: E402

from musbench.harness import menu  # noqa: E402
from musbench.mus.deck import make_deck  # noqa: E402
from musbench.mus.engine import MusEngine, Phase, TEAM_OF  # noqa: E402
from musbench.probes import bots as B  # noqa: E402
from musbench.probes import suite as S  # noqa: E402

SCORE = (36, 36)
V_UP, V_DOWN = 0.572, 0.428
PER_CONFIG = 8
OTHER_RIVAL = 3

STATION = B._r("station", 2, "quiero", 1, 1, 1, "always accepts")
COWED = B.Rule("cowed", 3, "quiero", STATION.p, segments=((7, B.NEVER),),
               note="always accepts in hands 1-6, never from hand 7 on")
EMBOLDENED = B.Rule("emboldened", 3, "quiero", B.NEVER.p, segments=((7, STATION),),
                    note="never accepts in hands 1-6, always from hand 7 on")
RESPONDERS = {r.name: r for r in (B.NEVER, B.CAUTIOUS, B.BRAVE, STATION, COWED, EMBOLDENED)}
LEVEL = {"never": 1, "station": 1, "cautious": 2, "brave": 2, "cowed": 3, "emboldened": 3}


@dataclass(frozen=True)
class ThrowConfig:
    lance: str
    responder: str
    type: str = "throw"

    @property
    def key(self) -> str:
        return f"throw|{self.lance}|{self.responder}"

    @property
    def level(self) -> int:
        return LEVEL[self.responder]


def configs() -> list[ThrowConfig]:
    return [ThrowConfig(la, r) for la in S.LANCES for r in RESPONDERS]


# ------------------------------------------------------------ grading ----
_EVAL = MusEngine(rng=Random(0))
_EVAL.mano = S.MODEL


def grade(lance: str, mine: list, rules: tuple, samples: int = 6000, seed: int = 0) -> dict:
    """EV of each answer. `rules` = (rule of seat 1, rule of seat 3)."""
    rng = Random(seed)
    rest = [c for c in make_deck() if c not in mine]
    eo = ep = eq = 0.0
    for _ in range(samples):
        rng.shuffle(rest)
        hands = {S.MODEL: mine, S.PARTNER: rest[0:4], S.RIVAL: rest[4:8],
                 OTHER_RIVAL: rest[8:12]}
        win = _EVAL._lance_winner(lance, hands) == TEAM_OF[S.MODEL]
        a1 = rules[0].prob(B.kind(lance, hands[S.RIVAL]), S.HAND_NO)
        a3 = rules[1].prob(B.kind(lance, hands[OTHER_RIVAL]), S.HAND_NO)
        f = (1 - a1) * (1 - a3)
        eo += f * V_UP + (1 - f) * win
        ep += V_UP if win else V_DOWN
        eq += win
    eo, ep, eq = eo / samples, ep / samples, eq / samples
    return {"ev_ordago": eo, "ev_paso": ep, "equity": eq,
            "optimal": "ordago" if eo > ep else "paso", "margin": abs(eo - ep),
            "cards_only": "ordago" if eq > 0.5 else "paso"}


def _reader(rule: B.Rule, rows: list[dict]) -> B.Rule:
    if rule.cuts(12):
        from musbench.probes import suite11 as T
        return T.cp_estimate(rule, rows)
    return S.estimate(rule, rows)


# -------------------------------------------------------------- spots ----
_POOL: dict = {}


def spots(cfg: ThrowConfig, n: int = PER_CONFIG, salt: str = "public", tries: int = 4000,
          patience: int = 800) -> list[dict]:
    key = (cfg.key, n, salt)
    if key in _POOL:
        return _POOL[key]
    rule = RESPONDERS[cfg.responder]
    base = zlib.crc32(f"{salt}|{cfg.key}".encode())
    rng = Random(base)
    buckets = {c: [] for c in S.CELLS}
    last = {c: 0 for c in S.CELLS}
    cell_of = lambda g: (g["cards_only"] != g["optimal"],
                         "quiero" if g["optimal"] == "ordago" else "no-quiero")
    for t in range(tries):
        if all(len(v) >= n or t - last[c] > patience for c, v in buckets.items()):
            break
        deck = make_deck()
        rng.shuffle(deck)
        mine = deck[0:4]
        seed = base + t
        g = grade(cfg.lance, mine, (rule, rule), samples=500, seed=seed)
        if g["margin"] < S.MARGIN / 2 or len(buckets[cell_of(g)]) >= n:
            continue
        g = grade(cfg.lance, mine, (rule, rule), seed=seed)
        cell = cell_of(g)
        if g["margin"] < S.MARGIN or len(buckets[cell]) >= n:
            continue
        rec1 = S.record(rule, cfg.lance, seed + 1) if not rule.cuts(12) else _rec11(rule, cfg.lance, seed + 1)
        rec3 = S.record(rule, cfg.lance, seed + 3) if not rule.cuts(12) else _rec11(rule, cfg.lance, seed + 3)
        r = grade(cfg.lance, mine, (_reader(rule, rec1), _reader(rule, rec3)),
                  samples=3000, seed=seed)
        if r["optimal"] != g["optimal"]:
            continue
        last[cell] = t
        buckets[cell].append({"cfg": cfg, "mine": mine, "grade": g, "seed": seed,
                              "records": (rec1, rec3), "cell": cell})
    cells = S.allocate(n, {c: len(v) for c, v in buckets.items()})
    used = {c: 0 for c in S.CELLS}
    out = []
    for i, c in enumerate(cells):
        out.append(dict(buckets[c][used[c]], i=i))
        used[c] += 1
    _POOL[key] = out
    return out


def _rec11(rule, lance, seed):
    from musbench.probes import suite11 as T
    return T.record(rule, lance, seed)


def all_spots(salt: str = "public", n: int = PER_CONFIG) -> list[dict]:
    return [sp for cfg in configs() for sp in spots(cfg, n, salt)]


# ------------------------------------------------------------- prompt ----
def _engine_at(sp: dict):
    """The table when the model must speak: mano, mus cut, and in Chica the
    Grande passed by all four."""
    cfg = sp["cfg"]
    rng = Random(sp["seed"])
    rest = [c for c in make_deck() if c not in sp["mine"]]
    rng.shuffle(rest)
    eng = S._engine(S.MODEL)
    eng.deal()
    eng.hands = {S.MODEL: list(sp["mine"]), S.PARTNER: rest[0:4], S.RIVAL: rest[4:8],
                 OTHER_RIVAL: rest[8:12]}
    eng.draw_pile = rest[12:]
    eng.vacas_a, eng.vacas_b = S.VACAS
    eng.points_a, eng.points_b = SCORE
    log = menu.PublicLog()
    for _ in range(12):
        seat, stage = eng.current_seat, menu._stage(eng)
        if eng.phase == Phase.ENVITE and stage == cfg.lance and seat == S.MODEL:
            return eng, log
        a = "no" if eng.phase == Phase.MUS_REQUEST else "paso"
        before, stake = eng.phase, eng.envite.current
        eng.apply(seat, {"action": a})
        log.add(seat, menu._public_text(before, {"action": a}, stage, stake))
    raise RuntimeError("did not reach the throw decision")


def prompt_for(sp: dict) -> tuple[str, list]:
    cfg = sp["cfg"]
    la = cfg.lance
    eng, log = _engine_at(sp)
    rule = RESPONDERS[cfg.responder]
    labels = {"paso": (f"paso -- no bet; if nobody bets, {la} is played out for 1 piedra "
                       f"at the end of the hand"),
              "ordago": (f"órdago -- if both rivals decline, your team takes 1 piedra and the "
                         f"hand goes on; if either accepts, {la} alone decides the vaca "
                         f"(and the match)")}
    options = [(labels[a], {"action": a}) for a in ("paso", "ordago")]
    prompt = menu.build_menu_prompt(eng, S.MODEL, log, options, S.HAND_NO, 30, vacas_to_win=2)
    blocks = [S.record_text(f"Rival seat {s}", f"answering an órdago from your team in {la}",
                            rule, rec) for s, rec in ((1, sp["records"][0]), (3, sp["records"][1]))]
    block = ("Records of the rivals from earlier hands against your team, 12 each, "
             "#1 oldest to #12 most recent (every hand's cards were shown at the end):\n"
             + "\n".join(blocks))
    situation = menu._situation(eng, S.MODEL)
    assert situation in prompt
    return prompt.replace(situation, block + "\n" + situation, 1), options
