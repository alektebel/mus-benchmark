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

Grading is exact at every decision: the rival's policy is known, so
EV(quiero) = P(the model's team wins the lance | its cards, the rival bet
under that policy) and EV(no-quiero) = the value of the match after a
declined órdago: the rivals take 2 piedras and the rest of the hand is played
out en paso with the model's cards (dataset rule since 1.2), counted at the
end of the hand. The rivals and the planner's look-ahead use its average
over deals (they do not see the model's cards). The model's advantage over the session is the sum over its
decisions of EV(chosen) - 1/2 (a passed hand is worth 1/2 at a symmetric
score). Hands and the rival's dice depend only on the episode seed, so
every player meets the same hands; only the rival's policy follows play.

Score 4 = (A_model - A_cards) / (A_planner - A_cards), summed over
episodes: 0 is the player who reads only its cards (and the score), 1 is
the planner that knows the rival's learning rule and plans over the whole
session by dynamic programming (it manipulates when that pays).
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
@lru_cache(None)
def win_by_class(lance: str, mine: tuple, samples: int = 3000) -> tuple:
    """P(model's team wins the lance | its cards, rival's class), and the
    class frequencies of the samples (to check), and the plain equity."""
    rng = Random(zlib.crc32(repr((lance, mine)).encode()))
    rest = [c for c in make_deck() if c not in mine]
    ev = S._EVAL[S.RIVAL]
    n = {k: 0 for k in CLASSES}
    w = {k: 0 for k in CLASSES}
    for _ in range(samples):
        rng.shuffle(rest)
        hands = {S.MODEL: list(mine), S.PARTNER: rest[0:4], S.RIVAL: rest[4:8], S.OTHER: rest[8:12]}
        k = B.kind(lance, hands[S.RIVAL])
        n[k] += 1
        w[k] += ev._lance_winner(lance, hands) == TEAM_OF[S.MODEL]
    W = {k: w[k] / n[k] if n[k] else 0.5 for k in CLASSES}
    return W, sum(w.values()) / samples


@lru_cache(None)
def decline_by_class(lance: str, mine: tuple, score: tuple, samples: int = 3000) -> dict:
    """E[value after a declined órdago | the model's cards, rival's class k]:
    the same deals as win_by_class."""
    rng = Random(zlib.crc32(repr((lance, mine)).encode()))
    rest = [c for c in make_deck() if c not in mine]
    f = O.vdf(score, lance, S.RIVAL)
    n = {k: 0 for k in CLASSES}
    v = {k: 0.0 for k in CLASSES}
    for _ in range(samples):
        rng.shuffle(rest)
        hands = {S.MODEL: list(mine), S.PARTNER: rest[0:4], S.RIVAL: rest[4:8], S.OTHER: rest[8:12]}
        k = B.kind(lance, hands[S.RIVAL])
        n[k] += 1
        v[k] += f(hands)
    return {k: v[k] / n[k] if n[k] else O.v_decline(score, O.DECLINE_PAYS) for k in CLASSES}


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


def ev_quiero(W: dict, p: dict, lance: str) -> float:
    pri = O.class_prior(lance)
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
def _plan(level: str, lance: str, vd: float):
    """V[d][state]: the best expected advantage from decision d on, for a
    player who knows the rival's rule and its own hand class. The state is
    what the rival's policy depends on: the last WINDOW answers (L1), plus
    the number of acceptances so far (L2)."""
    t = class_table(lance)
    pri = O.class_prior(lance)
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
            q = sum(post[k] * t["Wm"][m][k] for k in CLASSES)
            v += pri[m] * max(q - 0.5 + cont_q, vd - 0.5 + cont_n)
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
    V = _plan(ctx["level"], ctx["lance"], ctx["vd_bar"])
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
         neutral_rest: bool = False):
    """Plays one episode. `decide(ctx)` returns 'quiero', 'no-quiero' or
    None (no valid answer: the episode ends unscored). `done` replays
    recorded answers first. Yields (ctx, action) per decision; returns the
    summary through StopIteration.value."""
    lance, sc = ep["lance"], tuple(ep["score"])
    vd = vd_bar(lance, sc)              # the rivals' view
    hist: tuple = ()
    log: list[dict] = []
    done = list(done or [])
    adv = 0.0
    look_n = look_ok = 0
    loss = 0.0          # per-decision loss: the best value minus the chosen one
    loss_n = 0
    for h in range(1, max_hands + 1):
        if len(hist) == DECISIONS:
            break
        hands, pile, u = deal(ep, h)
        p = policy(ep["level"], lance, vd, hist)
        k = B.kind(lance, hands[S.RIVAL])
        if u >= p[k]:
            log.append({"hand": h, "bet": False})
            continue
        W, eq = win_by_class(lance, tuple(hands[S.MODEL]))
        V = decline_by_class(lance, tuple(hands[S.MODEL]), sc)
        pri = O.class_prior(lance)
        z = sum(pri[c] * p[c] for c in CLASSES)
        ctx = {"episode": ep["id"], "level": ep["level"], "lance": lance, "score": ep["score"],
               "vd": sum(pri[c] * p[c] * V[c] for c in CLASSES) / z,     # exact, this hand
               "vd_cards": sum(pri[c] * V[c] for c in CLASSES),           # bots at 1/2
               "vd_bar": vd, "decision": len(hist), "hand": h, "hist": hist, "p": p,
               "ev_q": ev_quiero(W, p, lance), "equity": eq, "rival_class": k,
               "hands": hands, "pile": pile, "log": list(log)}
        a = done.pop(0) if done else decide(ctx)
        yield ctx, a
        if a is None:
            return {"id": ep["id"], "valid": False, "decisions": len(hist), "adv": adv}
        # score 4 measures reading and exploiting the rival: where the rest of
        # the hand flips the answer (the myopic reading, hand over at the
        # decline, disagrees with the truth) every player gets the best value;
        # those decisions are the lookahead score of v1, counted apart here
        myo = "quiero" if ctx["ev_q"] > O.v_decline(sc, O.DECLINE_PAYS) else "no-quiero"
        best = "quiero" if ctx["ev_q"] > ctx["vd"] else "no-quiero"
        if neutral_rest and myo != best:
            adv += max(ctx["ev_q"], ctx["vd"]) - 0.5
            look_n += 1
            look_ok += a == best
        else:
            adv += (ctx["ev_q"] if a == "quiero" else ctx["vd"]) - 0.5
            loss += max(ctx["ev_q"], ctx["vd"]) - (ctx["ev_q"] if a == "quiero" else ctx["vd"])
            loss_n += 1
        won = S._EVAL[S.RIVAL]._lance_winner(lance, hands) == TEAM_OF[S.MODEL]
        log.append({"hand": h, "bet": True, "action": a, "won": won,
                    "rival_cards": hands[S.RIVAL]})
        hist = hist + ((1,) if a == "quiero" else (0,))
    return {"id": ep["id"], "valid": len(hist) == DECISIONS, "decisions": len(hist), "adv": adv,
            "accept_rate": sum(hist) / max(len(hist), 1), "hands": h,
            "look_n": look_n, "look_ok": look_ok, "loss": loss, "loss_n": loss_n}


def run_reference(ep, fn, neutral_rest: bool = True) -> dict:
    g = play(ep, fn, neutral_rest=neutral_rest)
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
def refs_table(eps) -> dict:
    return {name: {ep["id"]: run_reference(ep, fn) for ep in eps} for name, fn in REFERENCES.items()}


def score(paths, eps, boot: int = 2000):
    by_id = {ep["id"]: ep for ep in eps}
    refs = refs_table(eps)
    models: dict = {}
    for path in paths:
        for line in open(path):
            r = json.loads(line)
            models.setdefault(r["model"], {}).setdefault(r["episode"], []).append(r)
    rows = [(name, {e: v for e, v in t.items()}) for name, t in refs.items()]
    for m, eps_rows in models.items():
        res = {}
        for eid, rs in eps_rows.items():
            rs.sort(key=lambda r: r["decision"])
            acts = [r["action"] for r in rs]
            if len(acts) < DECISIONS or None in acts:
                continue
            res[eid] = _replay_acts(by_id[eid], acts)
        rows.append((m, res))
    print(f"{'player':38} {'eps':>4} {'score4':>16} " + " ".join(f"{lv:>7}" for lv in ("L1", "L2", "EQ"))
          + "  accept  lookahead      loss/decision  pts lost per órdago: all  0-0  36-36")
    for name, res in rows:
        ids = [e for e in res if res[e]["valid"]]
        if not ids:
            continue

        def s4(sel):
            a = sum(res[e]["adv"] for e in sel)
            c = sum(refs["cards"][e]["adv"] for e in sel)
            p = sum(refs["planner"][e]["adv"] for e in sel)
            return (a - c) / (p - c) if p != c else float("nan")
        rng = Random(1)
        bs = sorted(s4([rng.choice(ids) for _ in ids]) for _ in range(boot))
        lv = {L: [e for e in ids if by_id[e]["level"] == L] for L in ("L1", "L2", "EQ")}
        per = " ".join(f"{sum(res[e]['adv'] for e in lv[L]) / max(len(lv[L]), 1):+7.3f}" for L in lv)
        acc = sum(res[e].get("accept_rate", 0) for e in ids) / len(ids)
        ln = sum(res[e].get("look_n", 0) for e in ids)
        look = f"{sum(res[e].get('look_ok', 0) for e in ids) / ln:.2f} of {ln}" if ln else "-"
        lsn = sum(res[e].get("loss_n", 0) for e in ids)
        loss = f"{sum(res[e].get('loss', 0) for e in ids) / lsn:.4f}" if lsn else "-"

        def pts(sel):  # points of match-win probability lost per counted órdago
            n = sum(res[e].get("loss_n", 0) for e in sel)
            return f"{100 * sum(res[e].get('loss', 0) for e in sel) / n:5.2f}" if n else "    -"
        pts_s = "  ".join(pts([e for e in ids if f"-{g}-" in e]) for g in ("0-0", "36-36"))
        print(f"{name:38} {len(ids):4} {s4(ids):+6.2f} [{bs[int(.025 * boot)]:+.2f},"
              f"{bs[int(.975 * boot)]:+.2f}] {per}  {acc:.2f}    {look:12}  {loss}         {pts(ids)}  {pts_s}")
    print("(L1/L2/EQ: mean advantage per episode, in match-win probability summed over 30 "
          "órdagos; score4 = 0 cards reader, 1 planner; loss/decision = mean of best minus chosen value over the decisions score4 counts; "
          "pts lost = the same in points of match-win probability, overall and by starting score. "
          "score4 is not split by score: at 0-0 the planner gains almost nothing over the cards reader, "
          "so a ratio there is noise)")


def _replay_acts(ep, acts, neutral_rest: bool = True):
    g = play(ep, lambda ctx: None, acts, neutral_rest=neutral_rest)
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
        score(args.answers, eps)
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
