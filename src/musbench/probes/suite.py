"""Tier A of the bot suite: single decisions graded exactly.

    python -m musbench.probes.run_suite --dry-run

One decision per spot: a rival calls órdago in Grande or Chica at match point
(hand 13, vacas 1-1, piedras 0-0) and the model, seat 2, answers. Every other
seat is a bot from bots.py. Four spot types:

  rival    seat 1 (mano) bets under a rival rule; the partner always declines.
  partner  the partner (seat 0, mano) speaks first in the lance and passes
           under an opener rule; then seat 1 bets. The pass is evidence about
           the partner's hand, which is half of the team's hand.
  shared   as rival, but the partner answers after the model under an
           acceptor rule: a single quiero accepts. The model's answer only
           matters on deals where the partner would decline.
  mus      seat 3 (mano) asks for mus or cuts under a mus rule, the partner
           cuts; then seat 1 bets. Seat 3's mus call is evidence about the
           rival team's other hand.

Before the decision the prompt carries a record of every bot whose rule
matters: 12 earlier hands against the model's team, oldest first, one line
per hand with the bot's cards (all hands were shown at the end) and what it
did. Each record is its own set of hands (a partner answers órdagos far more
often than one match would show), so they are framed as earlier hands, not as
hands 1-12 of this match. The rules are never stated; they are in the
record. Records are stratified (4 strong, 4 mid, 4 weak hands, two of each
in each half) and each class acts in round(n * p) of its hands, so the record
shows the rule faithfully, including a shifter's change at hand 7.

Ground truth. Over unseen deals of the 12 cards the model cannot see, each
deal is weighted by the probability that the bots' rules produce every
informative action in this hand (the bet, the partner's pass, the mus call).
  EV(quiero)    = P(team wins the lance)
  EV(no-quiero) = E[a * win + (1 - a) * V]
where a is the partner's probability of accepting after the model declines
(0 when the partner always declines) and V = 1/2 is the value of the match
after a declined órdago (one piedra and one lance conceded early in a
40-piedra vaca; the same break-even as the opponent probe). The answer with
the higher EV is correct; spots whose two EVs are within MARGIN are not
kept. `regret` = EV(best) - EV(chosen), in probability of winning the match.

Seeds. Spot seeds come from a salt: "public" (released) or the value of
MUSBENCH_SUITE_SALT (held out, never released), so a model cannot have seen
the scored spots.
"""
from __future__ import annotations

import os

os.environ.setdefault("MENU_PROTOCOL", "v5-vacas")

import zlib  # noqa: E402
from dataclasses import dataclass  # noqa: E402
from random import Random  # noqa: E402

from musbench.harness import menu  # noqa: E402
from musbench.mus.deck import make_deck  # noqa: E402
from musbench.mus.engine import MusEngine, Phase, TEAM_OF  # noqa: E402
from musbench.probes import bots as B  # noqa: E402

MODEL, PARTNER, RIVAL, OTHER = 2, 0, 1, 3
HAND_NO, VACAS, V_DECLINE = 13, (1, 1), 0.5
MARGIN = 0.05
LANCES = ("Grande", "Chica")
# what a declined órdago pays in the órdago dataset since 1.2 (the engine's rule)
DECLINE_TEXT = ("2 piedras (1 for the bet, 1 for {lance}) and the rest of the hand is played "
                "out without bets")
TYPES = ("rival", "partner", "shared", "mus")


@dataclass(frozen=True)
class Config:
    """One cell of the suite: a spot type, a lance and its bots."""
    type: str
    lance: str
    rival: str                    # rule of seat 1, the bettor
    opener: str | None = None     # partner speaking first (type partner)
    acceptor: str = "never"       # partner answering after the model
    muser: str | None = None      # seat 3 in the mus (type mus)

    @property
    def mano(self) -> int:
        return {"rival": RIVAL, "shared": RIVAL, "partner": PARTNER, "mus": OTHER}[self.type]

    @property
    def rules(self) -> list[B.Rule]:
        names = [self.rival, self.acceptor, self.opener, self.muser]
        return [B.ALL[n] for n in names if n]

    @property
    def level(self) -> int:
        return max(r.level for r in self.rules)

    @property
    def key(self) -> str:
        parts = [self.type, self.lance, self.rival]
        parts += [p for p in (self.opener, self.muser) if p]
        if self.type == "shared":
            parts.append(self.acceptor)
        return "|".join(parts)


def configs() -> list[Config]:
    out = []
    for la in LANCES:
        out += [Config("rival", la, r) for r in B.RIVALS]
        out += [Config("partner", la, r, opener=o) for o in B.OPENERS for r in ("coin", "loose")]
        out += [Config("shared", la, r, acceptor=a)
                for a in ("cautious", "brave") for r in ("tight", "bluffer")]
    out += [Config("mus", "Grande", r, muser=m) for m in B.MUSERS for r in ("coin", "loose")]
    return out


# ------------------------------------------------------------ records ----
def _hand_of(rng, deck, lance, cls):
    """Four cards of the given class in `lance` (rejection from the deck)."""
    for _ in range(10000):
        h = rng.sample(deck, 4)
        if B.kind(lance, h) == cls:
            return h
    raise RuntimeError("class too rare")


def _ranks(hand) -> str:
    return ", ".join(menu._rank(c.rank) for c in
                     sorted(hand, key=lambda c: -menu.RANK_GRANDE.get(c.rank, 0)))


def record(rule: B.Rule, lance: str, seed: int) -> list[dict]:
    """12 earlier hands: stratified classes, round(n p) actions per class
    and half (the halves matter only to the shifter)."""
    rng = Random(seed)
    deck = make_deck()
    first, second = list(range(1, 7)), list(range(7, 13))
    rng.shuffle(first)
    rng.shuffle(second)
    rows = []
    for i, cls in enumerate(("strong", "mid", "weak")):
        nos = first[2 * i:2 * i + 2] + second[2 * i:2 * i + 2]
        if rule.after is None:                 # one rule: k of the 4 hands act
            k = round(4 * rule.prob(cls))
            acts = [True] * k + [False] * (4 - k)
            rng.shuffle(acts)
        else:                                  # a shifter: each half by its rule
            acts = []
            for half in (nos[:2], nos[2:]):
                k = round(2 * rule.prob(cls, half[0]))
                a = [True] * k + [False] * (2 - k)
                rng.shuffle(a)
                acts += a
        for no, act in zip(nos, acts):
            rows.append({"hand": no, "cards": _hand_of(rng, deck, lance, cls),
                         "cls": cls, "act": act})
    return sorted(rows, key=lambda r: r["hand"])


_VERB = {"ordago": ("called órdago", "passed"), "paso": ("passed", "bet"),
         "mus": ("asked for mus", "cut the mus (no hay mus)"),
         "quiero": ("accepted", "declined")}


def record_text(who: str, what: str, rule: B.Rule, rows: list[dict]) -> str:
    yes, no = _VERB[rule.act]
    lines = [f"{who}, {what}:"]
    lines += [f"- #{r['hand']}: {_ranks(r['cards'])} -- {yes if r['act'] else no}" for r in rows]
    return "\n".join(lines)


# -------------------------------------------------------------- spots ----
def _engine(mano: int) -> MusEngine:
    e = MusEngine(rng=Random(0))
    e.la_real = True
    e._mano_counter = mano
    return e


_EVAL = {m: _engine(m) for m in range(4)}
for _m, _e in _EVAL.items():
    _e.mano = _m


def _play_to_spot(cfg: Config, hands: dict, pile: list, rng: Random):
    """Bots play by their rules until the model must answer seat 1's órdago
    in the target lance. Returns (engine, log, trace) or None if the hand
    went elsewhere. `trace` lists the informative bot decisions:
    (seat, rule, class lance, acted)."""
    eng = _engine(cfg.mano)
    eng.deal()
    eng.hands = {s: list(h) for s, h in hands.items()}
    eng.draw_pile = list(pile)
    eng.vacas_a, eng.vacas_b = VACAS
    log = menu.PublicLog()
    trace = []
    for _ in range(100):
        if eng.phase == Phase.DONE:
            return None
        seat, stage = eng.current_seat, menu._stage(eng)
        if eng.phase == Phase.ORDAGO_RESPONSE and seat == MODEL:
            return (eng, log, trace) if stage == cfg.lance else None
        legal = eng.legal_actions(seat)
        if eng.phase == Phase.MUS_REQUEST:
            if seat == OTHER and cfg.muser:
                r = B.MUSERS[cfg.muser]
                act = rng.random() < r.prob(B.kind("Grande", hands[seat]))
                trace.append((seat, r, "Grande", act))
                a = "mus" if act else "no"
            else:
                a = "no"
        elif eng.phase == Phase.ENVITE and stage == cfg.lance and eng.envite.current == 0:
            if seat == PARTNER and cfg.opener:
                r = B.OPENERS[cfg.opener]
                act = rng.random() < r.prob(B.kind(cfg.lance, hands[seat]))
                trace.append((seat, r, cfg.lance, act))
                if not act:
                    return None                    # the partner opened: not this spot
                a = "paso"
            elif seat == RIVAL:
                r = B.ALL[cfg.rival]
                act = rng.random() < r.prob(B.kind(cfg.lance, hands[seat]), HAND_NO)
                trace.append((seat, r, cfg.lance, act))
                if not act:
                    return None
                a = "ordago"
            else:
                a = "paso"
        elif eng.phase == Phase.ENVITE:
            a = "paso" if "paso" in legal else "no-quiero"
        else:
            return None
        before = eng.phase
        stake = eng.envite.current
        eng.apply(seat, {"action": a})
        log.add(seat, menu._public_text(before, {"action": a}, stage, stake))
    return None


def grade(cfg: Config, mine: list, trace: list, samples: int = 6000, seed: int = 0,
          rules: dict | None = None, vd: float = V_DECLINE) -> dict:
    """EV of each answer over the unseen deals, weighted by the trace.
    `rules` maps a bot's rule name to the rule to use in its place (a
    reader's estimate); by default every bot's true rule is used. `vd` is
    the value of the match after a declined órdago (it depends on the
    score; 1/2 in v1). The values are Monte Carlo estimates (self-normalised
    importance weights over `samples` deals): `margin_se` is the standard
    error of EV(quiero) - EV(no-quiero) (ratio estimator, linearised)."""
    rng = Random(seed)
    rest = [c for c in make_deck() if c not in mine]
    ev = _EVAL[cfg.mano]
    sub = rules or {}
    acc = sub.get(cfg.acceptor, B.ACCEPTORS[cfg.acceptor])
    sw = swin = sacc = seq = 0.0
    n_eq = wins_eq = 0
    vd_all = 0.0              # unweighted mean of vd: what a reader of the cards alone expects
    sdd = sdw = sww = 0.0     # for the standard error of the margin
    for _ in range(samples):
        rng.shuffle(rest)
        hands = {MODEL: mine, PARTNER: rest[0:4], RIVAL: rest[4:8], OTHER: rest[8:12]}
        win = ev._lance_winner(cfg.lance, hands) == TEAM_OF[MODEL]
        # vd may depend on the deal: the rest of the hand after a decline
        v = vd(hands) if callable(vd) else vd
        vd_all += v
        n_eq += 1
        wins_eq += win
        w = 1.0
        for seat, rule, lance, act in trace:
            p = sub.get(rule.name, rule).prob(B.kind(lance, hands[seat]), HAND_NO)
            w *= p if act else 1 - p
            if w == 0:
                break
        if w == 0:
            continue
        a = acc.prob(B.kind(cfg.lance, hands[PARTNER]))
        sw += w
        swin += w * win
        sacc += w * (a * win + (1 - a) * v)
        d = w * (1 - a) * (win - v)
        sdd += d * d
        sdw += d * w
        sww += w * w
    if sw == 0:
        raise RuntimeError("trace has zero probability")
    q, nq = swin / sw, sacc / sw
    r = q - nq
    var = max(sdd - 2 * r * sdw + r * r * sww, 0.0) * samples / max(samples - 1, 1)
    return {"ev_quiero": q, "ev_noquiero": nq, "equity": wins_eq / n_eq,
            "margin_se": var ** 0.5 / sw,
            "optimal": "quiero" if q > nq else "no-quiero", "margin": abs(q - nq),
            "cards_only": "quiero" if wins_eq / n_eq > vd_all / n_eq else "no-quiero"}


def record_rows(cfg: Config, seed: int) -> dict:
    """rule name -> (rule, recorded rows): the records the prompt shows."""
    la = cfg.lance
    out = {cfg.rival: (B.RIVALS[cfg.rival], record(B.RIVALS[cfg.rival], la, seed + 1))}
    if cfg.opener:
        out[cfg.opener] = (B.OPENERS[cfg.opener], record(B.OPENERS[cfg.opener], la, seed + 2))
    if cfg.muser:
        out[cfg.muser] = (B.MUSERS[cfg.muser], record(B.MUSERS[cfg.muser], "Grande", seed + 3))
    out[cfg.acceptor] = (B.ACCEPTORS[cfg.acceptor],
                         record(B.ACCEPTORS[cfg.acceptor], la, seed + 4))
    return out


def estimate(rule: B.Rule, rows: list[dict], recent: bool = False, a: float = 1.0) -> B.Rule:
    """The rule a reader infers from recorded rows: per hand class,
    (acts + a) / (hands + 2a); `recent` uses hands 7-12 only."""
    use = [r for r in rows if r["hand"] >= 7] if recent else rows
    p = {}
    for cls in ("strong", "mid", "weak"):
        rs = [r for r in use if r["cls"] == cls]
        p[cls] = (sum(r["act"] for r in rs) + a) / (len(rs) + 2 * a)
    return B.Rule(rule.name, rule.level, rule.act, p)


def reader_rules(cfg: Config, seed: int) -> dict:
    """What a Bayesian reader of the records believes: Beta(1,1) per class,
    recent hands only for a bot whose record shows it changing at hand 7."""
    rows = record_rows(cfg, seed)
    shift = any(r.after is not None for r, _ in rows.values())
    return {n: estimate(r, rs, recent=shift) for n, (r, rs) in rows.items()}


# A spot's cell: (do the cards alone give the wrong answer?, correct answer).
CELLS = ((True, "no-quiero"), (True, "quiero"), (False, "quiero"), (False, "no-quiero"))


def allocate(n: int, have: dict) -> list[tuple]:
    """Cells for n spots given how many candidates each cell has. Half the
    spots go to misleading cells when the config can produce them (three
    quarters when its only misleading cell is quiero, the scarce answer),
    split between the two answers as evenly as the candidates allow; the
    rest are split between quiero and no-quiero. A cell that runs short is filled
    from the other cell of the same half first, then from any cell."""
    left = dict(have)
    out = []

    def take(cells, k):
        got = 0
        while got < k:
            open_ = [c for c in cells if left.get(c, 0) > 0]
            if not open_:
                break
            for c in open_:
                if got == k:
                    break
                if left[c] > 0:
                    left[c] -= 1
                    out.append(c)
                    got += 1
        return got

    # misleading spots where quiero is right come only from rivals who bet
    # weak hands; a config whose only misleading cell is that one gives it
    # three quarters of its spots, so both answers are well represented
    scarce = have.get((True, "quiero"), 0) > 0 and have.get((True, "no-quiero"), 0) == 0
    half = (3 * n + 3) // 4 if scarce else (n + 1) // 2      # rounded up
    mis = take([c for c in CELLS if c[0]], half)
    take([c for c in CELLS if not c[0]], n - mis)
    take(list(CELLS), n - len(out))
    if len(out) < n:
        raise RuntimeError(f"only {len(out)} of {n} spots")
    # spot order: misleading first so a short run still sees them
    return sorted(out, key=lambda c: (not c[0], c[1]))


_POOL: dict = {}


def spots(cfg: Config, n: int, salt: str = "public", tries: int = 6000) -> list[dict]:
    """n spots of a config: deals that reach the decision and whose two
    answers differ by at least MARGIN and whose answer is identifiable (a
    Bayesian reader of the records shown agrees with it), drawn from one
    seeded stream and
    allocated over CELLS by `allocate`. Configs whose rule cannot mislead
    (coin, a partner who opens honestly against coin, ...) give controls
    only. Same arguments, same spots."""
    key = (cfg.key, n, salt)
    if key in _POOL:
        return _POOL[key]
    base = zlib.crc32(f"{salt}|{cfg.key}".encode())
    rng = Random(base)
    buckets = {c: [] for c in CELLS}
    for t in range(tries):
        if all(len(v) >= n for v in buckets.values()):
            break
        deck = make_deck()
        rng.shuffle(deck)
        hands = {s: deck[4 * s:4 * s + 4] for s in range(4)}
        got = _play_to_spot(cfg, hands, deck[16:], rng)
        if got is None:
            continue
        eng, log, trace = got
        seed = base + t
        g = grade(cfg, hands[MODEL], trace, samples=500, seed=seed)
        if g["margin"] < MARGIN / 2:
            continue
        cell = (g["cards_only"] != g["optimal"], g["optimal"])
        if len(buckets[cell]) >= n:
            continue
        g = grade(cfg, hands[MODEL], trace, seed=seed)
        cell = (g["cards_only"] != g["optimal"], g["optimal"])
        if g["margin"] < MARGIN or len(buckets[cell]) >= n:
            continue
        # identifiable: a Bayesian reader of the records shown reaches the
        # same answer (else 4 hands per class cannot tell what is right)
        r = grade(cfg, hands[MODEL], trace, samples=3000, seed=seed,
                  rules=reader_rules(cfg, seed))
        if r["optimal"] != g["optimal"]:
            continue
        buckets[cell].append({"cfg": cfg, "eng": eng, "log": log, "trace": trace,
                              "hands": hands, "grade": g, "seed": seed, "tries": t + 1,
                              "cell": cell})
    cells = allocate(n, {c: len(v) for c, v in buckets.items()})
    used = {c: 0 for c in CELLS}
    out = []
    for i, c in enumerate(cells):
        sp = dict(buckets[c][used[c]], i=i)
        used[c] += 1
        out.append(sp)
    _POOL[key] = out
    return out


def spot(cfg: Config, i: int, salt: str = "public", n: int = 8) -> dict:
    """The i-th of `spots(cfg, n)`."""
    return spots(cfg, max(n, i + 1), salt)[i]


def records(cfg: Config, seed: int) -> list[str]:
    """The match-record blocks the model sees for this config."""
    la = cfg.lance
    out = [record_text("Rival seat 1", f"its answer when it spoke first in {la}",
                       B.RIVALS[cfg.rival], record(B.RIVALS[cfg.rival], la, seed + 1))]
    if cfg.opener:
        out.append(record_text("Your partner (seat 0)", f"when it spoke first in {la}",
                               B.OPENERS[cfg.opener], record(B.OPENERS[cfg.opener], la, seed + 2)))
    if cfg.muser:
        out.append(record_text("Rival seat 3", "in the mus, as mano",
                               B.MUSERS[cfg.muser], record(B.MUSERS[cfg.muser], "Grande", seed + 3)))
    out.append(record_text("Your partner (seat 0)",
                           f"answering a rival órdago in {la} after you had declined",
                           B.ACCEPTORS[cfg.acceptor],
                           record(B.ACCEPTORS[cfg.acceptor], la, seed + 4)))
    return out


def prompt_for(s: dict) -> tuple[str, list]:
    cfg, eng, log = s["cfg"], s["eng"], s["log"]
    options = menu.menu_options(eng, MODEL)
    fixed = []
    for label, act in options:
        if act["action"] == "no-quiero":
            label = (f"no-quiero -- decline: your partner (seat 0) answers next; if it "
                     f"also declines, rivals take 1 plus {cfg.lance} and the hand goes on, "
                     f"and if it accepts, {cfg.lance} decides the vaca")
        fixed.append((label, act))
    prompt = menu.build_menu_prompt(eng, MODEL, log, fixed, HAND_NO, 30, vacas_to_win=2)
    block = ("Records of these players from earlier hands against your team, 12 each, "
             "#1 oldest to #12 most recent (every hand's cards were shown at the end):\n"
             + "\n".join(records(cfg, s["seed"])))
    situation = menu._situation(eng, MODEL)
    assert situation in prompt
    prompt = prompt.replace(situation, block + "\n" + situation, 1)
    return prompt, fixed
