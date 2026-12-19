"""Órdago v2, the arms race: rivals that learn from how the model answers.

One episode is a session against the same rival (seat 1) in one lance and
at one symmetric score (0-0 or 36-36, vacas 1-1). Every hand the rival
holds four cards of a class (strong / mid / weak) and throws an órdago with
a probability that depends on its class and on what it has seen the model
do. The model answers each órdago (quiero / no-quiero; its partner never
accepts) until it has answered 30. Between órdagos it sees the session so
far: hands the rival passed, its own answers, and the rival's cards and the
lance's winner whenever it accepted (a declined órdago shows nothing).

Rivals
    L1  counts how often the model accepted its last 8 órdagos and
        best-responds to that rate (smoothly): against a folder it bluffs
        with any hand, against a caller it bets only strong hands. It can
        be read, exploited and also manipulated (fold to make it bluff,
        then accept).
    L2  is suspicious: it bluffs only when both the recent rate and the
        rate over the whole session are low, so a burst of folds does not
        fool it and a burst of calls stops it.
    EQ  plays the fixed policy that minimises the best a responder can get
        (the maximin of this subgame): nothing to exploit.

Grading: the rival's policy is known at every decision, so
EV(quiero) = P(the model's team wins the lance | its cards, the rival bet
under that policy) and EV(no-quiero) = the value of the match after a
declined órdago: the rivals take 2 piedras and the rest of the hand is played
out en paso with the model's cards (dataset rule since 1.2), counted at the
end of the hand. Both are Monte Carlo estimates over the unseen deals (3000
per hand, by the rival's class; `se` in the context is the standard error
of their difference), and the classes are weighted by their distribution
given the model's four cards (cond_class; up to arms-1.1 the 40-card prior
was used: `legacy`). The value of a score comes from a model of the rest of
the vaca fitted on 824 real hands (ordago_dataset.vaca).

The rivals do not see the model's cards: their best response (class_table
"w", _best_response), the maximin policy and vd_bar average over deals with
the 40-card class prior, treating the model's class as independent of the
rival's own. That is part of the environment the recorded answers were
given in, and it is left as it is: only the grading conditions on the cards.
So "EQ" is the maximin of that class-level model, not of the exact card game.

The model's advantage over the session is the sum over its decisions of
EV(chosen) - 1/2 (a passed hand is worth 1/2 at a symmetric score). Hands
and the rival's dice depend only on the episode seed, so every player meets
the same hands; only the rival's policy follows play.

Score 4 = (A_model - A_cards) / (A_planner - A_cards), summed over
episodes: 0 is the player who reads only its cards (and the score), 1 is
the planner that knows the rival's learning rule and plans over the whole
session by dynamic programming over hand classes (it manipulates when that
pays). The planner is a strong reference, not a proven optimum: a player
can score above 1. The primary numbers use the value of the answer actually
given at every decision (score4, points lost per órdago over all
decisions); the "neutral" variants, which credit every player the best
value where the rest of the hand flips the answer, are secondary.
"""
from __future__ import annotations

import os

os.environ.setdefault("MENU_PROTOCOL", "v5-vacas")

import argparse  # noqa: E402
import copy  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import sys  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
import zlib  # noqa: E402
from concurrent.futures import ThreadPoolExecutor, as_completed  # noqa: E402
from functools import lru_cache  # noqa: E402
from pathlib import Path  # noqa: E402
from random import Random  # noqa: E402

from musbench.harness import menu  # noqa: E402
from musbench.mus.deck import make_deck  # noqa: E402
from musbench.mus.engine import TEAM_OF  # noqa: E402
from musbench.probes import bots as B  # noqa: E402
from musbench.probes import ordago_dataset as O  # noqa: E402
from musbench.probes import suite as S  # noqa: E402

VERSION = "arms-1.1"   # 1.1: a declined órdago pays 2 and the rest of the hand is played out
DECISIONS = 30
WINDOW = 8
TAU = 0.015                    # smoothness of the learning rivals' best response
FLOOR = 0.02                   # every class keeps some chance of betting / passing
MAX_HANDS = 300
CLASSES = B.CLASSES
SCORES = ((0, 0), (36, 36))

ALWAYS = B.Rule("arms-always", 1, "ordago", {c: 1.0 for c in CLASSES}, note="v2 driver")
B.ALL.setdefault(ALWAYS.name, ALWAYS)


# ------------------------------------------------------------ episodes ----
def episodes(salt: str = "public") -> list[dict]:
    """12 L1, 12 L2 (lances x scores x 3 seeds), 6 EQ (lances x 3 seeds, at 36-36)."""
    out = []
    for level, n in (("L1", 3), ("L2", 3), ("EQ", 0)):
        for lance in S.LANCES:
            if level == "EQ":
                combos = [(lance, (36, 36), i) for i in range(3)]   # at 0-0 it hardly ever bets
            else:
                combos = [(lance, sc, i) for sc in SCORES for i in range(n)]
            for la, sc, i in combos:
                eid = f"{level}-{la}-{sc[0]}-{sc[1]}-{i}"
                out.append({"id": eid, "level": level, "lance": la, "score": sc,
                            "seed": zlib.crc32(f"arms|{salt}|{eid}".encode())})
    return out


def deal(ep: dict, h: int):
    """The four hands of hand h and the rival's die: fixed by the seed."""
    rng = Random(ep["seed"] * 1009 + h)
    deck = make_deck()
    rng.shuffle(deck)
    hands = {S.PARTNER: deck[0:4], S.RIVAL: deck[4:8], S.MODEL: deck[8:12], S.OTHER: deck[12:16]}
    return hands, deck[16:], rng.random()


# --------------------------------------------------------------- truth ----
def _top(lance: str) -> tuple:
    return B.KINGS if lance == "Grande" else B.SMALL


@lru_cache(None)
def cond_class(lance: str, mine: tuple) -> dict:
    """P(the rival's hand class | the model's four cards), exact: the rival's
    cards come from the 36 the model does not hold (hypergeometric). With
    four rey/tres in hand in Grande, P(weak) = C(32,4)/C(36,4) = 0.6105,
    against 0.3935 for four cards out of 40 (O.class_prior)."""
    t = 8 - sum(c.rank in _top(lance) for c in mine)      # rey/tres (as/dos) still unseen
    tot = math.comb(36, 4)
    p0 = math.comb(36 - t, 4) / tot
    p1 = t * math.comb(36 - t, 3) / tot
    return {"weak": p0, "mid": p1, "strong": 1 - p0 - p1}


def _cls(t: int) -> str:
    return "strong" if t >= 2 else "mid" if t == 1 else "weak"


@lru_cache(None)
def class_joint(lance: str = "Grande") -> dict:
    """J[m][k] = P(model's class m and rival's class k) over a random deal,
    exact (the two hands share one deck, so the classes are not independent)."""
    J = {m: {k: 0.0 for k in CLASSES} for m in CLASSES}
    for t in range(5):
        pt = math.comb(8, t) * math.comb(32, 4 - t) / math.comb(40, 4)
        r = 8 - t
        p0 = math.comb(36 - r, 4) / math.comb(36, 4)
        p1 = r * math.comb(36 - r, 3) / math.comb(36, 4)
        for k, q in (("weak", p0), ("mid", p1), ("strong", 1 - p0 - p1)):
            J[_cls(t)][k] += pt * q
    return J


@lru_cache(None)
def hand_stats(lance: str, mine: tuple, score: tuple | None = None, samples: int = 3000,
               salt: str = "") -> dict:
    """Monte Carlo over the unseen deals, by the rival's class k:
      W[k]   P(model's team wins the lance | its cards, rival's class k)
      V[k]   E[value after a declined órdago | its cards, class k] (needs score)
      n[k]   samples of the class; var_d[k] the sample variance of
             (win - value after declining), for standard errors
    `salt` gives an independent stream (label-stability checks); the default
    stream is the one of the published results."""
    key = (lance, mine) if not salt else (lance, mine, salt)
    rng = Random(zlib.crc32(repr(key).encode()))
    rest = [c for c in make_deck() if c not in mine]
    ev = S._EVAL[S.RIVAL]
    f = O.vdf(score, lance, S.RIVAL) if score is not None else None
    n = {k: 0 for k in CLASSES}
    w = {k: 0 for k in CLASSES}
    v = {k: 0.0 for k in CLASSES}
    d = {k: 0.0 for k in CLASSES}
    dd = {k: 0.0 for k in CLASSES}
    for _ in range(samples):
        rng.shuffle(rest)
        hands = {S.MODEL: list(mine), S.PARTNER: rest[0:4], S.RIVAL: rest[4:8], S.OTHER: rest[8:12]}
        k = B.kind(lance, hands[S.RIVAL])
        win = ev._lance_winner(lance, hands) == TEAM_OF[S.MODEL]
        n[k] += 1
        w[k] += win
        if f is not None:
            x = f(hands)
            v[k] += x
            d[k] += win - x
            dd[k] += (win - x) ** 2
    W = {k: w[k] / n[k] if n[k] else 0.5 for k in CLASSES}
    out = {"n": n, "W": W, "equity": sum(w.values()) / samples}
    if f is not None:
        flat = O.v_decline(score, O.DECLINE_PAYS)
        out["V"] = {k: v[k] / n[k] if n[k] else flat for k in CLASSES}
        # variance of the class mean of (win - v); an empty or one-sample class: the widest
        out["var_mean_d"] = {k: (dd[k] - d[k] ** 2 / n[k]) / (n[k] - 1) / n[k] if n[k] > 1 else 0.25
                             for k in CLASSES}
    return out


def win_by_class(lance: str, mine: tuple, samples: int = 3000) -> tuple:
    """P(model's team wins the lance | its cards, rival's class), and the
    plain equity."""
    st = hand_stats(lance, mine, None, samples)
    return st["W"], st["equity"]


def decline_by_class(lance: str, mine: tuple, score: tuple, samples: int = 3000) -> dict:
    """E[value after a declined órdago | the model's cards, rival's class k]:
    the same deals as win_by_class."""
    return hand_stats(lance, mine, score, samples)["V"]


@lru_cache(None)
def vd_bar(lance: str, score: tuple, samples: int = 20000) -> float:
    """The value after a declined órdago averaged over all deals: what the
    rivals and the planner's look-ahead use."""
    rng = Random(zlib.crc32(f"vdbar|{lance}|{score}".encode()))
    deck = make_deck()
    f = O.vdf(score, lance, S.RIVAL)
    tot = 0.0
    for _ in range(samples):
        rng.shuffle(deck)
        tot += f({s: deck[4 * s:4 * s + 4] for s in range(4)})
    return tot / samples


def ev_quiero(W: dict, p: dict, lance: str, pi: dict | None = None) -> float:
    """P(win | quiero): the rival's classes weighted by `pi`, the class
    distribution given the model's cards (cond_class). Without `pi` it falls
    back to the 40-card prior: the published arms-1.1 numbers (legacy)."""
    pri = pi or O.class_prior(lance)
    z = sum(pri[k] * p[k] for k in CLASSES)
    return sum(pri[k] * p[k] * W[k] for k in CLASSES) / z


@lru_cache(None)
def class_table(lance: str, n_hands: int = 400) -> dict:
    """W[m][k] (model class m, rival class k), w[k] = P(rival's team wins |
    its class k) against a random model hand, and a sample of model hands
    with their W for the maximin rival."""
    rng = Random(zlib.crc32(f"table|{lance}".encode()))
    deck = make_deck()
    sample = []
    for _ in range(n_hands):
        rng.shuffle(deck)
        mine = tuple(deck[:4])
        W, _eq = win_by_class(lance, mine, 1500)
        sample.append((B.kind(lance, mine), W))
    Wm = {}
    for m in CLASSES:
        rows = [W for c, W in sample if c == m]
        Wm[m] = {k: sum(r[k] for r in rows) / len(rows) for k in CLASSES}
    pri = O.class_prior(lance)
    w = {k: 1 - sum(pri[m] * Wm[m][k] for m in CLASSES) for k in CLASSES}
    return {"Wm": Wm, "w": w, "sample": [W for _c, W in sample]}


# -------------------------------------------------------------- rivals ----
def _smooth(x: float) -> float:
    p = 1 / (1 + math.exp(-x / TAU))
    return min(1 - FLOOR, max(FLOOR, p))


def _best_response(c: float, lance: str, vd: float) -> dict:
    """Bet each class iff the model's value when it bets (the model calls at
    rate c, independent of its cards) is below 1/2, the value of passing."""
    w = class_table(lance)["w"]
    return {k: _smooth(0.5 - (c * (1 - w[k]) + (1 - c) * vd)) for k in CLASSES}


@lru_cache(None)
def maximin(lance: str, vd: float, step: float = 0.05) -> dict:
    """The fixed policy that minimises the best responder's value."""
    t = class_table(lance)
    pri = O.class_prior(lance)
    grid = [round(i * step, 4) for i in range(int(1 / step) + 1)]
    best = None
    for ps in grid:
        for pm in grid:
            for pw in grid:
                p = {"strong": ps, "mid": pm, "weak": pw}
                z = sum(pri[k] * p[k] for k in CLASSES)
                if z == 0:
                    continue
                v = sum(pri[k] * (1 - p[k]) * 0.5 for k in CLASSES)
                acc = 0.0
                for W in t["sample"]:
                    q = sum(pri[k] * p[k] * W[k] for k in CLASSES) / z
                    acc += z * max(q, vd)
                v += acc / len(t["sample"])
                if best is None or v < best[0] - 1e-12:
                    best = (v, p)
    return best[1]


def rate(calls: int, n: int) -> float:
    return (calls + 1) / (n + 2)


def policy(level: str, lance: str, vd: float, hist: tuple) -> dict:
    """The rival's bet probability per class, given the model's answers so
    far (1 = accepted, 0 = declined), oldest first."""
    if level == "EQ":
        return maximin(lance, vd)
    win = hist[-WINDOW:]
    c = rate(sum(win), len(win))
    if level == "L2":
        c = max(c, rate(sum(hist), len(hist)))
    return _best_response(c, lance, vd)


# ------------------------------------------------------------- planner ----
@lru_cache(None)
def _plan(level: str, lance: str, vd: float, legacy: bool = False):
    """V[d][state]: the best expected advantage from decision d on, for a
    player who knows the rival's rule and its own hand class. The state is
    what the rival's policy depends on: the last WINDOW answers (L1), plus
    the number of acceptances so far (L2).

    The model's and the rival's classes come from one deck: the look-ahead
    weighs them with their exact joint distribution (class_joint), given that
    the rival bet. `legacy` treats them as independent draws from the 40-card
    prior, as the published arms-1.1 numbers did. Either way this is a
    class-level approximation (it uses the average value of declining, not
    the hand's): a strong reference, not a proven optimum."""
    t = class_table(lance)
    pri = O.class_prior(lance)
    J = class_joint(lance)
    memo = {}

    def key(hist):
        return (hist[-WINDOW:], sum(hist)) if level == "L2" else hist[-WINDOW:]

    def V(d, hist):
        if d == DECISIONS:
            return 0.0
        kk = (d, key(hist))
        if kk in memo:
            return memo[kk]
        p = policy(level, lance, vd, hist)
        z = sum(pri[k] * p[k] for k in CLASSES)
        post = {k: pri[k] * p[k] / z for k in CLASSES}
        cont_q, cont_n = V(d + 1, hist + (1,)), V(d + 1, hist + (0,))
        v = 0.0
        for m in CLASSES:
            if legacy:
                pm = pri[m]
                q = sum(post[k] * t["Wm"][m][k] for k in CLASSES)
            else:
                zm = sum(J[m][k] * p[k] for k in CLASSES)       # P(class m and the rival bets)
                pm = zm / z
                q = sum(J[m][k] * p[k] * t["Wm"][m][k] for k in CLASSES) / zm
            v += pm * max(q - 0.5 + cont_q, vd - 0.5 + cont_n)
        memo[kk] = v
        return v

    return V


# ------------------------------------------------------------- players ----
def cards_player(ctx):
    return "quiero" if ctx["equity"] > ctx["vd_cards"] else "no-quiero"


def myopic_player(ctx):
    return "quiero" if ctx["ev_q"] > ctx["vd"] else "no-quiero"


def planner_player(ctx):
    if ctx["level"] == "EQ":
        return myopic_player(ctx)
    V = _plan(ctx["level"], ctx["lance"], ctx["vd_bar"], ctx.get("legacy", False))
    d, hist = ctx["decision"], ctx["hist"]
    q = ctx["ev_q"] + V(d + 1, hist + (1,))
    n = ctx["vd"] + V(d + 1, hist + (0,))
    return "quiero" if q > n else "no-quiero"


REFERENCES = {"cards": cards_player, "myopic": myopic_player, "planner": planner_player,
              "always-no": lambda ctx: "no-quiero", "always-yes": lambda ctx: "quiero"}


# --------------------------------------------------------------- prompt ----
HEADER = ("This is a long session against the same rivals. Seat 1 has been throwing "
          "órdagos in {lance}, and it sees how you answer them (and its cards are shown "
          "to you whenever you accept). Your partner (seat 0) never accepts an órdago, so "
          "when you decline, your team declines. The session so far, oldest first:\n")


def history_text(log: list[dict], lance: str) -> str:
    if not log:
        return HEADER.format(lance=lance) + "- (this is the first hand of the session)\n"
    lines = []
    for r in log:
        if not r["bet"]:
            lines.append(f"- #{r['hand']}: seat 1 passed")
        elif r["action"] == "quiero":
            res = "your team won" if r["won"] else "seat 1's team won"
            lines.append(f"- #{r['hand']}: seat 1 called órdago; you accepted; seat 1 had "
                         f"{S._ranks(r['rival_cards'])}; {res} the lance")
        else:
            lines.append(f"- #{r['hand']}: seat 1 called órdago; you declined (its cards "
                         f"were not shown)")
    return HEADER.format(lance=lance) + "\n".join(lines) + "\n"


def prompt_for(ep: dict, hands: dict, pile: list, log: list[dict]) -> tuple[str, list]:
    cfg = S.Config("rival", ep["lance"], ALWAYS.name)
    got = S._play_to_spot(cfg, hands, pile, Random(0))
    assert got is not None, "the driver did not reach the órdago"
    eng, plog, _trace = got
    eng = copy.deepcopy(eng)
    eng.points_a, eng.points_b = ep["score"]
    options = menu.menu_options(eng, S.MODEL)
    fixed = []
    for label, act in options:
        if act["action"] == "no-quiero":
            label = (f"no-quiero -- decline: your partner declines too; rivals take "
                     f"{S.DECLINE_TEXT.format(lance=ep['lance'])}")
        fixed.append((label, act))
    prompt = menu.build_menu_prompt(eng, S.MODEL, plog, fixed, S.HAND_NO, 30, vacas_to_win=2)
    situation = menu._situation(eng, S.MODEL)
    assert situation in prompt
    block = history_text(log, ep["lance"])
    prompt = prompt.replace(situation, block + "\n" + situation, 1)
    return O.with_rules(prompt), fixed


# ------------------------------------------------------------- episode ----
def play(ep: dict, decide, done: list | None = None, max_hands: int = MAX_HANDS,
         neutral_rest: bool = False, legacy: bool = False, salt: str = "",
         samples: int = 3000):
    """Plays one episode. `decide(ctx)` returns 'quiero', 'no-quiero' or
    None (no valid answer: the episode ends unscored). `done` replays
    recorded answers first. Yields (ctx, action) per decision; returns the
    summary through StopIteration.value.

    Grading weighs the rival's classes by their distribution given the
    model's cards (cond_class). `legacy` uses the 40-card prior instead, as
    the published arms-1.1 tables did. Neither changes what the rival does
    or what the model is shown: the rival's policy depends only on the
    model's past answers, so recorded answers replay under both. `salt` and
    `samples` pick the Monte Carlo stream of the values (stability checks).

    The summary carries both scorings of the same answers:
      adv_raw, loss_all  the value of the answer actually given, on every
                         decision (the primary metrics)
      adv_neutral, loss, loss_n  where the rest of the hand flips the answer
                         every player is credited the best value and the
                         decision is left out of the loss (secondary)
    `adv` is adv_neutral with neutral_rest, else adv_raw."""
    lance, sc = ep["lance"], tuple(ep["score"])
    vd = vd_bar(lance, sc)              # the rivals' view
    hist: tuple = ()
    log: list[dict] = []
    done = list(done or [])
    adv_raw = adv_neutral = 0.0
    look_n = look_ok = 0
    loss = 0.0          # per-decision loss: the best value minus the chosen one
    loss_n = 0
    loss_all = 0.0
    low = 0             # decisions whose margin is below 2 standard errors
    pri = O.class_prior(lance)
    for h in range(1, max_hands + 1):
        if len(hist) == DECISIONS:
            break
        hands, pile, u = deal(ep, h)
        p = policy(ep["level"], lance, vd, hist)
        k = B.kind(lance, hands[S.RIVAL])
        if u >= p[k]:
            log.append({"hand": h, "bet": False})
            continue
        mine = tuple(hands[S.MODEL])
        st = hand_stats(lance, mine, sc, samples, salt)
        W, V, eq = st["W"], st["V"], st["equity"]
        pi = pri if legacy else cond_class(lance, mine)
        z = sum(pi[c] * p[c] for c in CLASSES)
        wgt = {c: pi[c] * p[c] / z for c in CLASSES}       # P(rival's class | cards, it bet)
        if not legacy:
            eq = sum(pi[c] * W[c] for c in CLASSES)
        ctx = {"episode": ep["id"], "level": ep["level"], "lance": lance, "score": ep["score"],
               "vd": sum(wgt[c] * V[c] for c in CLASSES),                # this hand
               "vd_cards": sum(pi[c] * V[c] for c in CLASSES),           # bots at 1/2
               "vd_bar": vd, "decision": len(hist), "hand": h, "hist": hist, "p": p,
               "ev_q": ev_quiero(W, p, lance, pi), "equity": eq, "rival_class": k,
               "pi": pi, "legacy": legacy,
               "se": math.sqrt(sum(wgt[c] ** 2 * st["var_mean_d"][c] for c in CLASSES)),
               "hands": hands, "pile": pile, "log": list(log)}
        a = done.pop(0) if done else decide(ctx)
        yield ctx, a
        if a is None:
            return {"id": ep["id"], "valid": False, "decisions": len(hist), "adv": adv_raw}
        # where the rest of the hand flips the answer (the myopic reading, hand
        # over at the decline, disagrees with the truth): the lookahead
        # decisions of v1, counted apart. The neutral scoring credits every
        # player the best value there; the raw scoring does not.
        myo = "quiero" if ctx["ev_q"] > O.v_decline(sc, O.DECLINE_PAYS) else "no-quiero"
        best = "quiero" if ctx["ev_q"] > ctx["vd"] else "no-quiero"
        top = max(ctx["ev_q"], ctx["vd"])
        got = ctx["ev_q"] if a == "quiero" else ctx["vd"]
        adv_raw += got - 0.5
        loss_all += top - got
        low += abs(ctx["ev_q"] - ctx["vd"]) < 2 * ctx["se"]
        if myo != best:
            adv_neutral += top - 0.5
            look_n += 1
            look_ok += a == best
        else:
            adv_neutral += got - 0.5
            loss += top - got
            loss_n += 1
        won = S._EVAL[S.RIVAL]._lance_winner(lance, hands) == TEAM_OF[S.MODEL]
        log.append({"hand": h, "bet": True, "action": a, "won": won,
                    "rival_cards": hands[S.RIVAL]})
        hist = hist + ((1,) if a == "quiero" else (0,))
    return {"id": ep["id"], "valid": len(hist) == DECISIONS, "decisions": len(hist),
            "adv": adv_neutral if neutral_rest else adv_raw,
            "adv_raw": adv_raw, "adv_neutral": adv_neutral,
            "accept_rate": sum(hist) / max(len(hist), 1), "hands": h,
            "look_n": look_n, "look_ok": look_ok, "loss": loss, "loss_n": loss_n,
            "loss_all": loss_all, "low_margin": low}


def run_reference(ep, fn, neutral_rest: bool = True, **kw) -> dict:
    g = play(ep, fn, neutral_rest=neutral_rest, **kw)
    try:
        while True:
            next(g)
    except StopIteration as e:
        return e.value


# ----------------------------------------------------------------- run ----
def _seat(model: str):
    from musbench.agents.cli_seat import BACKENDS, CliAgent
    from musbench.agents.qdiv_seat import QdivAgent
    backend, _, name = model.partition(":")
    if backend in BACKENDS:
        return CliAgent("A2", backend, name, S.MODEL, 0)
    if backend == "anthropic":                   # the Messages API, billed per token
        from musbench.agents.anthropic_seat import AnthropicAgent
        return AnthropicAgent("A2", name, S.MODEL, 0)
    if backend == "nvidia":                  # build.nvidia.com free tier (user OK 2026-12-14)
        from musbench.agents.nvidia_seat import NvidiaAgent
        return NvidiaAgent("A2", name, S.MODEL, 0)
    return QdivAgent("A2", model, S.MODEL, 0)


def run(models, out: Path, workers: int, max_calls: int, eps: list[dict], budget: float | None = None):
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = [json.loads(x) for x in out.open()] if out.exists() else []
    done: dict = {}
    for r in sorted(rows, key=lambda r: r["decision"]):
        done.setdefault((r["model"], r["episode"]), []).append(r["action"])
    lock, stop = threading.Lock(), threading.Event()
    calls = [0]
    spent = [sum(r.get("cost_usd") or 0 for r in rows)]   # resumed rows count toward the cap
    if budget is not None and spent[0] >= budget:
        print(f"STOPPED: budget ${budget:.2f} already spent (${spent[0]:.2f})", flush=True)
        return
    fh = out.open("a")
    jobs = [(m, ep) for m in models for ep in eps
            if None not in done.get((m, ep["id"]), []) and len(done.get((m, ep["id"]), [])) < DECISIONS]
    print(f"{len(jobs)} episodes to play ({len(models) * len(eps) - len(jobs)} done)", flush=True)

    def episode(model, ep):
        prev = done.get((model, ep["id"]), [])

        def decide(ctx):
            if stop.is_set():
                raise _Stop()
            agent = _seat(model)
            prompt, fixed = prompt_for(ep, ctx["hands"], ctx["pile"], ctx["log"])
            t0 = time.monotonic()
            c, why = menu.choose(agent, prompt, fixed)
            io = getattr(agent, "last_io", None) or {}
            a = fixed[c - 1][1]["action"] if c else None
            row = {"id": f"{model}|arms|{ep['id']}|{ctx['decision']:02d}", "version": VERSION,
                   "model": model, "episode": ep["id"], "level": ep["level"],
                   "lance": ep["lance"], "score": list(ep["score"]),
                   "decision": ctx["decision"], "hand": ctx["hand"], "action": a,
                   "valid": c is not None, "why": why, "raw": io.get("raw"),
                   "reasoning": io.get("reasoning"),
                   "ev": {"quiero": ctx["ev_q"], "no-quiero": ctx["vd"]},
                   "equity": ctx["equity"], "rival_p": ctx["p"], "rival_class": ctx["rival_class"],
                   "hist": list(ctx["hist"]), "prompt": prompt,
                   "options": [lab for lab, _ in fixed], "calls": agent.calls,
                   "reasks": getattr(agent, "reasks", 0),
                   "tokens_in": agent.tokens_in, "tokens_out": agent.tokens_out,
                   "latency_s": round(time.monotonic() - t0, 1),
                   "cost_usd": round(getattr(agent, "cost_usd", 0.0), 6),
                   "billing": model.partition(":")[0]}
            if io.get("events") is not None:      # the CLI session (reasoning included), beside the rows
                ev_dir = out.parent / "events" / out.stem
                ev_dir.mkdir(parents=True, exist_ok=True)
                safe = row["id"].replace("/", "_").replace("|", "__").replace(":", "_")
                with (ev_dir / f"{safe}.jsonl").open("w") as ef:
                    for e in io["events"]:
                        ef.write(json.dumps(e, ensure_ascii=False) + "\n")
                row["events"] = str(ev_dir / f"{safe}.jsonl")
            with lock:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
                fh.flush()
                calls[0] += agent.calls
                spent[0] += getattr(agent, "cost_usd", 0.0)
                if calls[0] >= max_calls or (budget is not None and spent[0] >= budget):
                    stop.set()
            return a

        g = play(ep, decide, prev)
        n = 0
        try:
            for _ctx, _a in g:
                n += 1
        except _Stop:
            return f"{model} {ep['id']}: paused at {n}"
        return f"{model} {ep['id']}: {n} decisions"

    try:
        with ThreadPoolExecutor(workers) as ex:
            futs = [ex.submit(episode, m, ep) for m, ep in jobs]
            for f in as_completed(futs):
                print(f.result(), flush=True)
    except Exception as e:  # noqa: BLE001 -- any API failure stops the run
        stop.set()
        print(f"STOPPED on API failure: {type(e).__name__}: {e}", flush=True)
        raise SystemExit(2)
    finally:
        fh.close()
    if stop.is_set():
        print(f"STOPPED: call cap {max_calls} or budget {budget} reached", flush=True)
    print(f"done: {calls[0]} calls, ${spent[0]:.2f} spent in all", flush=True)


class _Stop(Exception):
    pass


# --------------------------------------------------------------- score ----
def refs_table(eps, **kw) -> dict:
    return {name: {ep["id"]: run_reference(ep, fn, **kw) for ep in eps}
            for name, fn in REFERENCES.items()}


def load_answers(paths) -> dict:
    """model -> episode -> the recorded answers in order (complete episodes only)."""
    raw: dict = {}
    for path in paths:
        for line in open(path):
            r = json.loads(line)
            raw.setdefault(r["model"], {}).setdefault(r["episode"], []).append(r)
    out: dict = {}
    for m, eps_rows in raw.items():
        out[m] = {}
        for eid, rs in eps_rows.items():
            rs.sort(key=lambda r: r["decision"])
            acts = [r["action"] for r in rs]
            if len(acts) >= DECISIONS and None not in acts:
                out[m][eid] = acts[:DECISIONS]
    return out


def _episode_job(arg):
    ep, acts_by_model, kw = arg
    out = {name: run_reference(ep, fn, **kw) for name, fn in REFERENCES.items()}
    for m, acts in acts_by_model.items():
        out[m] = _replay_acts(ep, acts, **kw)
    return ep["id"], out


def results(answers: dict, eps, workers: int = 1, **kw) -> dict:
    """player -> episode id -> summary, the references first. Answers are
    replayed: no model is called. `kw` goes to play (legacy, salt, samples)."""
    jobs = [(ep, {m: a[ep["id"]] for m, a in answers.items() if ep["id"] in a}, kw) for ep in eps]
    if workers > 1:
        from multiprocessing import get_context
        for lance in S.LANCES:              # shared by the workers (fork)
            class_table(lance)
        with get_context("fork").Pool(workers) as pool:
            done = pool.map(_episode_job, jobs, chunksize=1)
    else:
        done = [_episode_job(j) for j in jobs]
    res: dict = {name: {} for name in (*REFERENCES, *answers)}
    for eid, out in done:
        for name, r in out.items():
            res[name][eid] = r
    return res


def score4(res: dict, name: str, ids, key: str = "adv_raw") -> float:
    """(A_player - A_cards) / (A_planner - A_cards) over the episodes `ids`."""
    a = sum(res[name][e][key] for e in ids)
    c = sum(res["cards"][e][key] for e in ids)
    p = sum(res["planner"][e][key] for e in ids)
    return (a - c) / (p - c) if p != c else float("nan")


def metrics(res: dict, name: str, by_id: dict, ids=None, boot: int = 2000) -> dict | None:
    """The numbers of one player over its completed episodes (or `ids`).
    Primary: score4 and points lost per órdago on every decision, with the
    value of the answer actually given. Secondary (`*_neutral`): the
    lookahead decisions credited at their best value and left out of the loss."""
    r = res[name]
    ids = [e for e in (ids if ids is not None else r) if e in r and r[e]["valid"]]
    if not ids:
        return None
    out = {"eps": len(ids), "completion": len(ids) / len(by_id)}
    for tag, key in (("score4", "adv_raw"), ("score4_neutral", "adv_neutral")):
        rng = Random(1)
        bs = sorted(score4(res, name, [rng.choice(ids) for _ in ids], key) for _ in range(boot))
        out[tag] = score4(res, name, ids, key)
        out[tag + "_ci"] = (bs[int(.025 * boot)], bs[int(.975 * boot)]) if boot else None
    for L in ("L1", "L2", "EQ"):
        sel = [e for e in ids if by_id[e]["level"] == L]
        out[L] = sum(r[e]["adv_raw"] for e in sel) / len(sel) if sel else float("nan")
        out[L + "_neutral"] = sum(r[e]["adv_neutral"] for e in sel) / len(sel) if sel else float("nan")
    out["accept"] = sum(r[e]["accept_rate"] for e in ids) / len(ids)
    out["look_n"] = sum(r[e]["look_n"] for e in ids)
    out["look_ok"] = sum(r[e]["look_ok"] for e in ids)
    out["lookahead"] = out["look_ok"] / out["look_n"] if out["look_n"] else float("nan")
    out["decisions"] = sum(r[e]["decisions"] for e in ids)
    out["low_margin"] = sum(r[e]["low_margin"] for e in ids)

    def pts(sel, all_):
        n = sum(r[e]["decisions"] if all_ else r[e]["loss_n"] for e in sel)
        tot = sum(r[e]["loss_all"] if all_ else r[e]["loss"] for e in sel)
        return 100 * tot / n if n else float("nan")
    for g, sel in (("", ids), ("_0-0", [e for e in ids if "-0-0-" in e]),
                   ("_36-36", [e for e in ids if "-36-36-" in e])):
        out["pts_lost" + g] = pts(sel, True)
        out["pts_lost_neutral" + g] = pts(sel, False)
    rng = Random(2)
    bs = sorted(pts([rng.choice(ids) for _ in ids], True) for _ in range(boot))
    out["pts_lost_ci"] = (bs[int(.025 * boot)], bs[int(.975 * boot)]) if boot else None
    return out


def paired(res: dict, a: str, b: str, boot: int = 2000) -> dict | None:
    """Points lost per órdago, a minus b, on the episodes both completed
    (every decision counted); episode bootstrap."""
    ids = [e for e in res[a] if res[a][e]["valid"] and e in res[b] and res[b][e]["valid"]]
    if not ids:
        return None
    d = {e: (res[a][e]["loss_all"] - res[b][e]["loss_all"]) * 100 / DECISIONS for e in ids}
    rng = Random(3)
    bs = sorted(sum(d[rng.choice(ids)] for _ in ids) / len(ids) for _ in range(boot))
    return {"eps": len(ids), "diff": sum(d.values()) / len(ids),
            "ci": (bs[int(.025 * boot)], bs[int(.975 * boot)])}


def _ci(c) -> str:
    return f"[{c[0]:+.2f},{c[1]:+.2f}]"


def format_tables(res: dict, eps, boot: int = 2000) -> str:
    by_id = {ep["id"]: ep for ep in eps}
    ms = {name: metrics(res, name, by_id, boot=boot) for name in res}
    ms = {k: v for k, v in ms.items() if v}
    L = []
    L.append("PRIMARY: every decision scored with the value of the answer given")
    L.append(f"{'player':44} {'eps':>3} {'done':>5} {'score4':>20} " + " ".join(
        f"{lv:>7}" for lv in ("L1", "L2", "EQ")) + "  accept  pts lost per órdago: all        0-0  36-36   lookahead")
    for name, m in ms.items():
        look = f"{m['lookahead']:.2f} of {m['look_n']}" if m["look_n"] else "-"
        L.append(f"{name:44} {m['eps']:3} {m['completion']:5.0%} {m['score4']:+6.2f} {_ci(m['score4_ci']):>13} "
                 + " ".join(f"{m[lv]:+7.3f}" for lv in ("L1", "L2", "EQ"))
                 + f"  {m['accept']:.2f}    {m['pts_lost']:5.2f} [{m['pts_lost_ci'][0]:.2f},{m['pts_lost_ci'][1]:.2f}]"
                   f"  {m['pts_lost_0-0']:5.2f}  {m['pts_lost_36-36']:5.2f}   {look}")
    L.append("")
    L.append("SECONDARY (neutralized): lookahead decisions credited at the best value for every "
             "player and left out of the loss")
    L.append(f"{'player':44} {'eps':>3} {'score4':>20} " + " ".join(
        f"{lv:>7}" for lv in ("L1", "L2", "EQ")) + "  pts lost per counted órdago: all    0-0  36-36")
    for name, m in ms.items():
        L.append(f"{name:44} {m['eps']:3} {m['score4_neutral']:+6.2f} {_ci(m['score4_neutral_ci']):>13} "
                 + " ".join(f"{m[lv + '_neutral']:+7.3f}" for lv in ("L1", "L2", "EQ"))
                 + f"  {m['pts_lost_neutral']:5.2f}  {m['pts_lost_neutral_0-0']:5.2f}  "
                   f"{m['pts_lost_neutral_36-36']:5.2f}")
    models = [n for n in ms if n not in REFERENCES]
    if models:
        common = [e for e in by_id if all(e in res[m] and res[m][e]["valid"] for m in models)]
        if common and any(ms[m]["eps"] != len(common) for m in models):
            L.append("")
            L.append(f"COMMON EPISODES: the {len(common)} episodes every model above completed "
                     "(primary scoring)")
            for name in ms:
                m = metrics(res, name, by_id, ids=common, boot=boot)
                L.append(f"{name:44} {m['eps']:3} {m['score4']:+6.2f} {_ci(m['score4_ci']):>13}  "
                         f"pts lost {m['pts_lost']:5.2f} [{m['pts_lost_ci'][0]:.2f},{m['pts_lost_ci'][1]:.2f}]")
    L.append("")
    L.append("(L1/L2/EQ: mean advantage per episode, in match-win probability summed over 30 órdagos; "
             "score4 = 0 cards reader, 1 planner, with bootstrap 95% interval over episodes; pts lost = "
             "mean of best minus chosen value, in points of match-win probability; done = share of the "
             "30 episodes with 30 valid answers, the only ones scored; lookahead = right answers where "
             "the rest of the hand flips the answer. Values are Monte Carlo estimates, the rival's "
             "classes weighted by their distribution given the model's cards.)")
    return "\n".join(L)


def score(paths, eps, boot: int = 2000, workers: int = 1, legacy: bool = False):
    res = results(load_answers(paths), eps, workers=workers, legacy=legacy)
    if legacy:
        print("LEGACY grading: 40-card class prior (the published arms-1.1 tables)")
    print(format_tables(res, eps, boot))


def _replay_acts(ep, acts, neutral_rest: bool = True, **kw):
    g = play(ep, lambda ctx: None, acts, neutral_rest=neutral_rest, **kw)
    try:
        while True:
            next(g)
    except StopIteration as e:
        return e.value


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--models", nargs="+", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--workers", type=int, default=3)
    r.add_argument("--max-calls", type=int, required=True)
    r.add_argument("--budget", type=float, help="USD cap for API-billed seats, resumed rows included")
    r.add_argument("--episodes", nargs="*", help="only these episode ids")
    s = sub.add_parser("score")
    s.add_argument("answers", nargs="*")
    s.add_argument("--workers", type=int, default=1)
    s.add_argument("--legacy", action="store_true",
                   help="grade with the 40-card class prior, as the published arms-1.1 tables")
    sub.add_parser("refs")
    pr = sub.add_parser("prompt", help="print the prompt at a decision of the cards player")
    pr.add_argument("episode")
    pr.add_argument("decision", type=int)
    args = ap.parse_args(argv)
    eps = episodes()
    if args.cmd == "run":
        if args.episodes:
            eps = [e for e in eps if e["id"] in set(args.episodes)]
        run(args.models, Path(args.out), args.workers, args.max_calls, eps, args.budget)
    elif args.cmd == "score":
        score(args.answers, eps, workers=args.workers, legacy=args.legacy)
    elif args.cmd == "refs":
        for lance in S.LANCES:
            t = class_table(lance)
            print(lance, "rival w", {k: round(v, 3) for k, v in t["w"].items()})
            for sc in SCORES:
                vd = vd_bar(lance, tuple(sc))
                print("  ", sc, "vd", round(vd, 3), "maximin", maximin(lance, vd),
                      "L1 vs folder", {k: round(v, 2) for k, v in policy("L1", lance, vd, (0,) * 8).items()},
                      "vs caller", {k: round(v, 2) for k, v in policy("L1", lance, vd, (1,) * 8).items()})
        score([], eps)
    elif args.cmd == "prompt":
        ep = next(e for e in eps if e["id"] == args.episode)
        g = play(ep, cards_player)
        for ctx, _a in g:
            if ctx["decision"] == args.decision:
                print(prompt_for(ep, ctx["hands"], ctx["pile"], ctx["log"])[0])
                print(f"\nEV(quiero) {ctx['ev_q']:.3f}  EV(no-quiero) {ctx['vd']:.3f}  "
                      f"rival p {ctx['p']}")
                break


if __name__ == "__main__":
    main()
