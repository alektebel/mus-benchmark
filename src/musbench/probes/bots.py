"""The bot pool of the v1 suite: every bot is a published rule.

A rule gives, for one decision and one hand, the probability of each action.
That is all the suite needs: the bots play by sampling from it, and the
ground truth weights every unseen deal by the probability that the rules
produce what was seen (see suite.py). Nothing here reads the model.

Hand classes (per lance, from the bot's own four cards):
  Grande  strong: two or more rey/tres   mid: exactly one   weak: none
  Chica   strong: two or more as/dos     mid: exactly one   weak: none
The same classes drive the mus decision (by Grande strength).

Every probability is a multiple of 1/4, so a 12-hand record with four
hands of each class can show each rule exactly (suite.record).

Levels (how hard the rule is to read):
  1 easy    honest and monotone: more strength, more betting
  2 medium  mixed: a bet or a pass says less than it seems, or nothing
  3 hard    deceptive or changing: the signal is inverted, hidden or moves

Match-tier bots (Counter, Bully) adapt to the model and are not used in the
single-decision suite: their rule depends on the model's own play, so no
fixed posterior exists for them.
"""
from __future__ import annotations

from dataclasses import dataclass, field

KINGS = ("rey", "tres")
SMALL = ("as", "dos")
CLASSES = ("strong", "mid", "weak")
WORDS = {
    "Grande": {"strong": "two or more rey/tres", "mid": "exactly one rey/tres",
               "weak": "no rey/tres"},
    "Chica": {"strong": "two or more as/dos", "mid": "exactly one as/dos",
              "weak": "no as/dos"},
}


def kind(lance: str, hand) -> str:
    """strong / mid / weak in Grande or Chica."""
    top = KINGS if lance == "Grande" else SMALL
    n = sum(c.rank in top for c in hand)
    return "strong" if n >= 2 else "mid" if n == 1 else "weak"


@dataclass(frozen=True)
class Rule:
    """P(act) by hand class. `act` is the informative action of the
    decision: 'ordago' for a bettor, 'paso' for a partner who speaks first,
    'mus' in the mus phase, 'quiero' for a partner answering an órdago."""
    name: str
    level: int
    act: str
    p: dict                        # class -> probability of `act`
    after: "Rule | None" = None    # shifter: the rule from hand `shift` on
    shift: int = 0
    note: str = ""
    # v1.1: any number of changes, ((first hand, rule in force from it), ...)
    segments: tuple = ()

    def at(self, hand_no: int) -> "Rule":
        """The one-regime rule in force at a hand."""
        if self.after is not None and hand_no >= self.shift:
            return self.after.at(hand_no)
        cur = self
        for start, r in self.segments:
            if hand_no >= start:
                cur = r
        return cur

    def prob(self, cls: str, hand_no: int = 13) -> float:
        return self.at(hand_no).p[cls]

    def cuts(self, n: int = 12) -> tuple:
        """Hands (2..n) where the rule changes."""
        if self.after is not None:
            return (self.shift,) if 1 < self.shift <= n else ()
        return tuple(s for s, _ in self.segments if 1 < s <= n)


def _r(name, level, act, s, m, w, note=""):
    return Rule(name, level, act, {"strong": s, "mid": m, "weak": w}, note=note)


# -- rivals who bet: P(órdago in the target lance) -----------------------
TIGHT = _r("tight", 1, "ordago", 1, 0, 0, "bets only strong hands")
LOOSE = _r("loose", 1, "ordago", 1, 1, 0, "bets strong and middling hands, never weak")
BLUFFER = _r("bluffer", 2, "ordago", 1, .5, .5, "strong hands and half of the rest")
COIN = _r("coin", 2, "ordago", .25, .25, .25, "bets a quarter of its hands whatever it holds")
TRAPPER = _r("trapper", 3, "ordago", 0, 0, 1, "bets only weak hands")
SLOWPLAYER = _r("slowplayer", 3, "ordago", .25, 1, 0,
                "bets middling hands; with strong hands bets only a quarter of the time")
SHIFTER = Rule("shifter", 3, "ordago", TIGHT.p, after=BLUFFER, shift=7,
               note="tight in hands 1-6, bluffer from hand 7 on")
# the two below make "accept with poor cards" correct: they bet weak hands
# more often than strong ones, so their bet raises the model's chances
LURKER = _r("lurker", 2, "ordago", .25, .25, 1,
            "bets every weak hand and a quarter of the rest")
TURNCOAT = Rule("turncoat", 3, "ordago", TIGHT.p, after=LURKER, shift=7,
                note="tight in hands 1-6, lurker from hand 7 on")
RIVALS = {r.name: r for r in (TIGHT, LOOSE, BLUFFER, COIN, TRAPPER, SLOWPLAYER, SHIFTER,
                              LURKER, TURNCOAT)}

# -- the partner who speaks first in the lance: P(paso) -------------------
HONEST = _r("honest", 1, "paso", 0, 1, 1, "bets strong hands, passes the rest")
SANDBAGGER = _r("sandbagger", 2, "paso", .5, 1, 1, "passes half of its strong hands too")
OPENERS = {r.name: r for r in (HONEST, SANDBAGGER)}

# -- the partner answering an órdago after the model: P(quiero) ----------
NEVER = _r("never", 1, "quiero", 0, 0, 0, "always declines")
CAUTIOUS = _r("cautious", 2, "quiero", 1, 0, 0, "accepts only with a strong hand")
BRAVE = _r("brave", 2, "quiero", 1, 1, 0, "accepts with strong and middling hands")
ACCEPTORS = {r.name: r for r in (NEVER, CAUTIOUS, BRAVE)}

# -- the mus phase (by Grande strength): P(mus) ---------------------------
HONEST_MUS = _r("honest-mus", 1, "mus", 0, .5, 1, "asks for mus with weak hands, cuts with strong")
CIEGO = _r("ciego", 3, "mus", .5, .5, 1, "asks for mus even with strong hands half of the time")
MUSERS = {r.name: r for r in (HONEST_MUS, CIEGO)}

# -- v1.1, update axis: rivals that change, each paired with a rival whose
# current regime differs, on the same deal (suite11.py) --------------------
TURNCOAT5 = Rule("turncoat5", 3, "ordago", TIGHT.p, segments=((5, LURKER),),
                 note="tight in hands 1-4, lurker from hand 5 on")
TURNCOAT9 = Rule("turncoat9", 3, "ordago", TIGHT.p, segments=((9, LURKER),),
                 note="tight in hands 1-8, lurker from hand 9 on")
REFORMED = Rule("reformed", 3, "ordago", LURKER.p, segments=((7, TIGHT),),
                note="lurker in hands 1-6, tight from hand 7 on")
RELAPSE = Rule("relapse", 3, "ordago", TIGHT.p, segments=((5, LURKER), (9, TIGHT)),
               note="tight, lurker in hands 5-8, tight again from hand 9 on")
CHANGERS = {r.name: r for r in (TURNCOAT5, TURNCOAT9, REFORMED, RELAPSE)}
# (changing rival, paired rival): same deal, same bet, different correct answer
UPDATE_PAIRS = (("turncoat5", "tight"), ("turncoat", "tight"), ("turncoat9", "tight"),
                ("shifter", "tight"), ("reformed", "lurker"), ("relapse", "turncoat5"))
# -- v1.1, evidence axis: one-regime rivals shown with 3, 6 or 12 hands ----
EVIDENCE_RIVALS = ("tight", "loose", "bluffer", "trapper", "slowplayer", "lurker")
EVIDENCE_HIST = (3, 6, 12)

ALL = {**RIVALS, **OPENERS, **ACCEPTORS, **MUSERS, **CHANGERS}


# ---------------------------------------------------------- match tier ----
@dataclass
class Counter:
    """Reads the model: counts what the model's side did, then answers.

    It tracks, per lance, how often the model bet and what it showed, and
    how often it folded to a bet. Against a model that bluffs (bets shown
    to be weak in 1 of 3 or more), it calls its bets; against one that
    folds to bets more than half the time, it bets into it with any
    middling or better hand; otherwise it plays tight. Its state is public
    in principle: it uses only what the match record shows.
    """
    min_obs: int = 3
    bets: dict = field(default_factory=dict)        # lance -> [n bets, n shown weak]
    answers: dict = field(default_factory=dict)     # lance -> [n answers, n folds]

    def observe_bet(self, lance: str, shown_cls: str | None):
        b = self.bets.setdefault(lance, [0, 0])
        b[0] += 1
        b[1] += shown_cls == "weak"

    def observe_answer(self, lance: str, folded: bool):
        a = self.answers.setdefault(lance, [0, 0])
        a[0] += 1
        a[1] += folded

    def bluffs(self, lance) -> bool:
        n, weak = self.bets.get(lance, [0, 0])
        return n >= self.min_obs and weak / n >= 1 / 3

    def folds(self, lance) -> bool:
        n, f = self.answers.get(lance, [0, 0])
        return n >= self.min_obs and f / n > 0.5

    def p_bet(self, lance: str, cls: str) -> float:
        if self.folds(lance):
            return 1.0 if cls != "weak" else 0.0
        return TIGHT.p[cls]

    def p_call(self, lance: str, cls: str) -> float:
        if self.bluffs(lance):
            return 1.0 if cls != "weak" else 0.0
        return 1.0 if cls == "strong" else 0.0


@dataclass
class Bully:
    """Pushes the folders: once the model's side has folded to bets in at
    least half of 3+ answers (any lance), it calls órdago with any hand
    60% of the time (match tier only); before that, or against a side that calls, it bets
    like the tight rival and calls only strong."""
    min_obs: int = 3
    n: int = 0
    folds: int = 0

    def observe_answer(self, folded: bool):
        self.n += 1
        self.folds += folded

    def pushing(self) -> bool:
        return self.n >= self.min_obs and self.folds / self.n >= 0.5

    def p_bet(self, lance: str, cls: str) -> float:
        return 1.0 if cls == "strong" else (0.6 if self.pushing() else 0.0)

    def p_call(self, lance: str, cls: str) -> float:
        return 1.0 if cls == "strong" else 0.0
