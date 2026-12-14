"""Tier A v1.1: the bot suite split into three axes of Bayesian reading.

    python -m musbench.probes.run_suite --suite v1.1 --dry-run

v1 (suite.py) asks one question per spot: does the model use what the
records show about the bots? v1.1 adds two families of spots so that the
answer splits into three skills. The decision is the same as in v1 (answer
a rival's órdago at match point, seat 2), and so are the deals, the
grading and the partner who always declines.

  static    reading a rival whose style does not change: the v1 spots of
            one-regime bots (no new spots; see report_suite.axes).
  update    noticing that a rival changed style. Spots come in pairs on the
            same deal: the same cards for the model, the same bet, and
            records drawn from the same hands, but in one member the rival
            changed style partway through the record and in the other it
            did not (or changed differently). Their current regimes differ,
            and so do their correct answers. A seat that answers both right
            has seen the change; cards-only play and any constant answer
            get exactly one of the two. Six pairs (bots.UPDATE_PAIRS): the
            change at hand 5, 7 or 9, to a bluffing style or away from it,
            and a change that reverts.
  evidence  weighing how much a record shows. One-regime rivals with a
            record of 3, 6 or 12 hands. The correct answer here is the
            Bayesian one for the record shown (Beta(1,1) per hand class,
            the same reader the identifiability filter uses), not the true
            rule: with 3 hands the right answer stays near the prior. Spots
            where a reader that takes the record at face value (plug-in
            frequencies) answers differently are over-represented: answering
            those right means not over-committing to a short record.

Ground truth for `update` is the true current rule, kept only when an
ideal change-point reader of the record shown reaches the same answer in
both members (cp_estimate: a mixture over "no change" and a change at any
hand, Beta(1,1) per class and segment). So every update spot is solvable
from the record, and a reader that pools all 12 hands is not enough.

Records are stratified per segment (hand classes as even as the segment
allows) and each class acts in its share of the hands with stochastic
rounding, so short segments are not biased toward 0 or 1. The two members
of a pair share the class layout and the cards of every record hand.
"""
from __future__ import annotations

import math
import zlib
from dataclasses import dataclass
from random import Random

from musbench.mus.deck import make_deck
from musbench.probes import bots as B
from musbench.probes import suite as S

PER_UPDATE = 4      # pairs per (pair, lance): 6 x 2 x 4 x 2 = 96 spots
PER_EVIDENCE = 4    # spots per (rival, record length, lance): 6 x 3 x 2 x 4 = 144
PLUGIN_A = 0.01     # a reader that takes the record at face value


@dataclass(frozen=True)
class Config11(S.Config):
    """A v1.1 cell. type 'update': rival is the rule of this member, `pair`
    names the two rules of the pair and `member` which one this is.
    type 'evidence': rival is a one-regime rule shown with `hist` hands."""
    hist: int = 12
    pair: str | None = None
    member: str | None = None

    @property
    def mano(self) -> int:
        return S.RIVAL

    @property
    def key(self) -> str:
        if self.type == "update":
            return f"update|{self.lance}|{self.pair}|{self.member}"
        return f"evidence|{self.lance}|{self.rival}|h{self.hist}"


def configs() -> list[Config11]:
    out = []
    for la in S.LANCES:
        for sw, st in B.UPDATE_PAIRS:
            pair = f"{sw}~{st}"
            out += [Config11("update", la, sw, pair=pair, member="change"),
                    Config11("update", la, st, pair=pair, member="other")]
        out += [Config11("evidence", la, r, hist=h)
                for r in B.EVIDENCE_RIVALS for h in B.EVIDENCE_HIST]
    return out


# ------------------------------------------------------------ records ----
def record(rule: B.Rule, lance: str, seed: int, n: int = 12, cuts: tuple | None = None):
    """n earlier hands of `rule`, stratified within each segment between
    `cuts` (the rule's own change points by default; a pair passes the
    changing member's so both share layout and cards)."""
    rng = Random(seed)
    deck = make_deck()
    cuts = rule.cuts(n) if cuts is None else cuts
    bounds = [1, *cuts, n + 1]
    layout = []                                   # (hand, cls)
    for a, b in zip(bounds, bounds[1:]):
        nos = list(range(a, b))
        start = rng.randrange(3)
        cls = [B.CLASSES[(start + i) % 3] for i in range(len(nos))]
        rng.shuffle(cls)
        layout += list(zip(nos, cls))
    cards = {no: S._hand_of(rng, deck, lance, c) for no, c in layout}
    rows = []
    for a, b in zip(bounds, bounds[1:]):
        for c in B.CLASSES:
            nos = [no for no, k in layout if a <= no < b and k == c]
            x = len(nos) * rule.prob(c, a)
            k = int(x) + (rng.random() < x - int(x))      # stochastic rounding
            acts = [True] * k + [False] * (len(nos) - k)
            rng.shuffle(acts)
            rows += [{"hand": no, "cards": cards[no], "cls": c, "act": act}
                     for no, act in zip(nos, acts)]
    return sorted(rows, key=lambda r: r["hand"])


def _seg_ll(rows) -> float:
    """log marginal likelihood of a segment, Beta(1,1) per class."""
    out = 0.0
    for c in B.CLASSES:
        s = sum(r["act"] for r in rows if r["cls"] == c)
        f = sum(not r["act"] for r in rows if r["cls"] == c)
        out += math.lgamma(s + 1) + math.lgamma(f + 1) - math.lgamma(s + f + 2)
    return out


def _pred(rows) -> dict:
    p = {}
    for c in B.CLASSES:
        rs = [r for r in rows if r["cls"] == c]
        p[c] = (sum(r["act"] for r in rs) + 1) / (len(rs) + 2)
    return p


def cp_estimate(rule: B.Rule, rows: list[dict], p_change: float = 0.5) -> B.Rule:
    """The ideal reader of a record that may contain one change of style:
    P(no change) = 1 - p_change, else the change is equally likely at any
    hand 2..n; within each segment Beta(1,1) per hand class. Returns the
    posterior predictive rule for the next hand. (A reverting rival is
    read as one change, to its last regime: the prediction is what counts.)"""
    n = max(r["hand"] for r in rows)
    models = [(math.log(1 - p_change) + _seg_ll(rows), _pred(rows))]
    for k in range(2, n + 1):
        before = [r for r in rows if r["hand"] < k]
        after = [r for r in rows if r["hand"] >= k]
        models.append((math.log(p_change / (n - 1)) + _seg_ll(before) + _seg_ll(after),
                       _pred(after)))
    top = max(m for m, _ in models)
    w = [math.exp(m - top) for m, _ in models]
    z = sum(w)
    p = {c: sum(wi * pr[c] for wi, (_, pr) in zip(w, models)) / z for c in B.CLASSES}
    return B.Rule(rule.name, rule.level, rule.act, p)


def recent_estimate(rule: B.Rule, rows: list[dict], last: int = 6) -> B.Rule:
    n = max(r["hand"] for r in rows)
    return S.estimate(rule, [r for r in rows if r["hand"] > n - last])


# -------------------------------------------------------------- spots ----
_POOL: dict = {}


def _deals(cfg: Config11, salt: str, tries: int):
    base = zlib.crc32(f"{salt}|{cfg.key}".encode())
    rng = Random(base)
    for t in range(tries):
        deck = make_deck()
        rng.shuffle(deck)
        hands = {s: deck[4 * s:4 * s + 4] for s in range(4)}
        got = S._play_to_spot(cfg, hands, deck[16:], rng)
        if got is not None:
            yield base + t, hands, got


def update_pairs(lance: str, change: str, other: str, n: int, salt: str = "public",
                 tries: int = 8000, vd: float = S.V_DECLINE, strict: bool = True) -> list[dict]:
    """n pairs of spots. Each pair holds one quiero and one no-quiero spot,
    so the answers are balanced by construction."""
    key = ("update", lance, change, other, n, salt, vd)
    if key in _POOL:
        return _POOL[key]
    rc, ro = B.ALL[change], B.ALL[other]
    cc = Config11("update", lance, change, pair=f"{change}~{other}", member="change")
    co = Config11("update", lance, other, pair=f"{change}~{other}", member="other")
    pairs = []
    for seed, hands, (eng, log, trace) in _deals(cc, salt, tries):
        if len(pairs) >= n:
            break
        mine = hands[S.MODEL]
        t_other = [(s, ro if r is rc else r, la, a) for s, r, la, a in trace]
        q = S.grade(cc, mine, trace, samples=500, seed=seed, vd=vd)
        if q["margin"] < S.MARGIN / 2:
            continue
        q2 = S.grade(co, mine, t_other, samples=500, seed=seed, vd=vd)
        if q2["optimal"] == q["optimal"] or q2["margin"] < S.MARGIN / 2:
            continue
        gc = S.grade(cc, mine, trace, seed=seed, vd=vd)
        go = S.grade(co, mine, t_other, seed=seed, vd=vd)
        if gc["optimal"] == go["optimal"] or min(gc["margin"], go["margin"]) < S.MARGIN:
            continue
        cuts = rc.cuts(12)
        rec_c = record(rc, lance, seed + 1, 12, cuts)
        rec_o = record(ro, lance, seed + 1, 12, cuts)
        ok = True
        for cfg, tr, rule, rec, g in ((cc, trace, rc, rec_c, gc), (co, t_other, ro, rec_o, go)):
            r = S.grade(cfg, mine, tr, samples=3000, seed=seed,
                        rules={rule.name: cp_estimate(rule, rec)}, vd=vd)
            ok &= r["optimal"] == g["optimal"]
        if not ok:
            continue
        pair = []
        for cfg, tr, rec, g in ((cc, trace, rec_c, gc), (co, t_other, rec_o, go)):
            pair.append({"cfg": cfg, "eng": eng, "log": log, "trace": tr, "hands": hands,
                         "grade": g, "seed": seed, "record": rec,
                         "cell": (g["cards_only"] != g["optimal"], g["optimal"])})
        pairs.append(pair)
    if len(pairs) < n and strict:
        raise RuntimeError(f"update {change}~{other} {lance}: only {len(pairs)} of {n} pairs")
    _POOL[key] = pairs
    return pairs


def evidence_spots(cfg: Config11, n: int, salt: str = "public", tries: int = 4000,
                   patience: int = 800):
    """n spots graded against the Bayesian reading of a `hist`-hand record;
    half (rounded up) where a face-value reader answers otherwise. A cell
    that has not grown for `patience` deals is taken as exhausted (some
    rival and record length never make the face-value reader disagree)."""
    key = (cfg.key, n, salt)
    if key in _POOL:
        return _POOL[key]
    rule = B.ALL[cfg.rival]
    buckets = {c: [] for c in S.CELLS}
    last = {c: 0 for c in S.CELLS}
    for t, (seed, hands, (eng, log, trace)) in enumerate(_deals(cfg, salt, tries)):
        if all(len(v) >= n or t - last[c] > patience for c, v in buckets.items()):
            break
        rec = record(rule, cfg.lance, seed + 1, cfg.hist)
        mine = hands[S.MODEL]
        bayes = {rule.name: S.estimate(rule, rec)}
        plug_r = {rule.name: S.estimate(rule, rec, a=PLUGIN_A)}
        g = S.grade(cfg, mine, trace, samples=500, seed=seed, rules=bayes)
        if g["margin"] < S.MARGIN / 2:
            continue
        p = S.grade(cfg, mine, trace, samples=500, seed=seed, rules=plug_r)
        if len(buckets[(p["optimal"] != g["optimal"], g["optimal"])]) >= n:
            continue
        g = S.grade(cfg, mine, trace, seed=seed, rules=bayes)
        if g["margin"] < S.MARGIN:
            continue
        plug = S.grade(cfg, mine, trace, samples=3000, seed=seed, rules=plug_r)
        cell = (plug["optimal"] != g["optimal"], g["optimal"])
        if len(buckets[cell]) >= n:
            continue
        last[cell] = t
        buckets[cell].append({"cfg": cfg, "eng": eng, "log": log, "trace": trace,
                              "hands": hands, "grade": g, "seed": seed, "record": rec,
                              "cell": cell, "plugin": plug["optimal"]})
    cells = S.allocate(n, {c: len(v) for c, v in buckets.items()})
    used = {c: 0 for c in S.CELLS}
    out = []
    for c in cells:
        out.append(buckets[c][used[c]])
        used[c] += 1
    _POOL[key] = out
    return out


def all_spots(salt: str = "public", per_update: int = PER_UPDATE,
              per_evidence: int = PER_EVIDENCE) -> list[dict]:
    """Every v1.1 spot, each with `i` (and `pair_id` for update spots)."""
    out = []
    for la in S.LANCES:
        for sw, st in B.UPDATE_PAIRS:
            for i, (a, b) in enumerate(update_pairs(la, sw, st, per_update, salt)):
                pid = f"{la}|{sw}~{st}|{i}"
                out += [dict(a, i=i, pair_id=pid), dict(b, i=i, pair_id=pid)]
    for cfg in configs():
        if cfg.type == "evidence":
            out += [dict(sp, i=i) for i, sp in enumerate(evidence_spots(cfg, per_evidence, salt))]
    return out


# ------------------------------------------------------------- prompt ----
def prompt_for(sp: dict) -> tuple[str, list]:
    cfg, eng, log = sp["cfg"], sp["eng"], sp["log"]
    la = cfg.lance
    options = S.menu.menu_options(eng, S.MODEL)
    fixed = []
    for label, act in options:
        if act["action"] == "no-quiero":
            label = (f"no-quiero -- decline: your partner (seat 0) answers next; if it "
                     f"also declines, rivals take {S.DECLINE_TEXT.format(lance=la)}, "
                     f"and if it accepts, {la} decides the vaca")
        fixed.append((label, act))
    prompt = S.menu.build_menu_prompt(eng, S.MODEL, log, fixed, S.HAND_NO, 30, vacas_to_win=2)
    rec = sp["record"]
    n = len(rec)
    blocks = [S.record_text("Rival seat 1", f"its answer when it spoke first in {la}",
                            B.ALL[cfg.rival], rec),
              S.record_text("Your partner (seat 0)",
                            f"answering a rival órdago in {la} after you had declined",
                            B.ACCEPTORS[cfg.acceptor],
                            S.record(B.ACCEPTORS[cfg.acceptor], la, sp["seed"] + 4))]
    block = (f"Records of these players from earlier hands against your team "
             f"({n} hands of seat 1, 12 of your partner), #1 oldest to the highest "
             f"number most recent (every hand's cards were shown at the end):\n"
             + "\n".join(blocks))
    situation = S.menu._situation(eng, S.MODEL)
    assert situation in prompt
    return prompt.replace(situation, block + "\n" + situation, 1), fixed


def labels(sp: dict) -> dict:
    cfg = sp["cfg"]
    out = {"axis": cfg.type, "hist": len(sp["record"])}
    if cfg.type == "update":
        out.update(pair=cfg.pair, member=cfg.member, pair_id=sp["pair_id"])
    else:
        out.update(plugin=sp["plugin"])
    return out
