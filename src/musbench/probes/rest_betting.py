"""The rest of the hand WITH bets: an experiment on the grading (2026-12-19).

Since dataset 1.2 the value of declining an órdago (and of passing, and of the
rivals' fold) plays the remaining lances out en paso: nobody bets again. At a
real table the hand goes on with bets: after declining an órdago a Grande, a
team with a good Chica can throw its own órdago a Chica, and the rivals decide
whether to accept. This module replaces "en paso" by a betting model and
measures how much the answers and the scores move.

The betting model, lance by lance after the decision (Chica, Pares, Juego or
Punto; earlier lances en paso, as before):
  - Pares and Juego are bet only when both teams hold the jugada (engine rule:
    otherwise the team that has it takes it); only the holders bet or accept.
  - Players speak from the mano on. The first player whose strength reaches
    its threshold throws an órdago; the opposing team accepts if any of its
    players' strength reaches its own threshold.
  - Accepted: the lance decides the match. Declined: the bettor's team takes 1
    (deje) plus the jugada (engine rule), and play goes to the next lance.
  - No bet: the lance is counted en paso at the end, as before.
  Only órdagos, no envites of 2: near the end of a vaca every bet that matters
  is an órdago; far from 40 the vaca value barely moves with a few piedras.

A player's strength is P(its team wins the lance | its own four cards, its
seat relative to the mano, the lance contested), from a Monte Carlo table.
Thresholds are per lance and seat, and are solved for each situation (score,
remaining lances, mano, who already passed) by iterated best response between
the two teams on a common sample of deals: a threshold equilibrium in which
neither team gains by moving one threshold. Players only see their own cards;
they do not update on the bets made before the decision being graded.
"""
from __future__ import annotations

import json
import zlib
from functools import lru_cache
from pathlib import Path
from random import Random

from musbench.mus.deck import make_deck
from musbench.mus.engine import TEAM_OF
from musbench.probes import ordago_dataset as O
from musbench.probes import suite as S

LANCES = ("Grande", "Chica", "Pares", "Juego")
EQUIV = {"dos": "as", "tres": "rey"}
PP = {0: 0, 1: 1, 2: 2, 3: 3}
GRID = [round(0.30 + 0.05 * i, 2) for i in range(15)] + [1.01]    # 1.01 = never
NEVER = 1.01
OUT = Path("results/ordago-betting")


def hkey(hand) -> tuple:
    return tuple(sorted(EQUIV.get(c.rank, c.rank) for c in hand))


# ------------------------------------------------------------ features ----
def features(hands: dict, mano: int, with_strength: bool = True) -> dict:
    """Per lance: (winner team, contested, eligible seats, points per team if
    it takes the lance, kind) and the four seats' keys."""
    ev = S._EVAL[mano]
    F = {}
    for la in ("Grande", "Chica"):
        F[la] = (ev._lance_winner(la, hands), True, (0, 1, 2, 3), (1, 1), la)
    pv = [ev._pares_value(hands[s])[0] for s in range(4)]
    w = ev._lance_winner("Pares", hands)
    pts = tuple(sum(PP[pv[s]] for s in range(4) if TEAM_OF[s] == t) for t in (0, 1))
    hold = tuple(s for s in range(4) if pv[s] > 0)
    F["Pares"] = (w, w is not None and len({TEAM_OF[s] for s in hold}) == 2, hold, pts, "Pares")
    tot = [ev.hand_points(hands[s], ev.card_points) for s in range(4)]
    j = [t in ev.juego_totals for t in tot]
    w = ev._lance_winner("Juego", hands)
    if any(j):
        hold = tuple(s for s in range(4) if j[s])
        pts = tuple(sum((3 if tot[s] == 31 else 2) for s in range(4) if TEAM_OF[s] == t and j[s])
                    for t in (0, 1))
        F["Juego"] = (w, len({TEAM_OF[s] for s in hold}) == 2, hold, pts, "Juego")
    else:
        F["Juego"] = (w, True, (0, 1, 2, 3), (1, 1), "Punto")
    F["key"] = [hkey(hands[s]) for s in range(4)]
    F["mano"] = mano
    if not with_strength:
        return F
    tab = strength()
    F["s"] = [{kind: tab.get(f"{(s - mano) % 4}|{kind}|{','.join(F['key'][s])}", 0.5)
               for kind in ("Grande", "Chica", "Pares", F["Juego"][4])} for s in range(4)]
    return F


# ------------------------------------------------------------ strength ----
def _strength_job(arg):
    seed, n = arg
    rng = Random(seed)
    deck = make_deck()
    acc: dict = {}
    for _ in range(n):
        rng.shuffle(deck)
        hands = {s: deck[4 * s:4 * s + 4] for s in range(4)}
        F = features(hands, 0, with_strength=False)
        for la in LANCES:
            w, cont, elig, _, kind = F[la]
            if w is None or not cont:
                continue
            for s in elig:
                k = (s, kind, F["key"][s])
                a = acc.setdefault(k, [0, 0])
                a[0] += 1
                a[1] += TEAM_OF[s] == w
    return acc


def build_strength(n: int = 600_000, workers: int = 14) -> dict:
    """(seat relative to the mano, lance kind, hand key) -> P(win | contested)."""
    from multiprocessing import Pool
    jobs = [(1000 + i, n // workers) for i in range(workers)]
    tot: dict = {}
    with Pool(workers) as pool:
        for acc in pool.map(_strength_job, jobs):
            for k, (c, w) in acc.items():
                t = tot.setdefault(k, [0, 0])
                t[0] += c
                t[1] += w
    # shrink thin cells toward the seat-and-lance mean
    base: dict = {}
    for (s, kind, _), (c, w) in tot.items():
        b = base.setdefault((s, kind), [0, 0])
        b[0] += c
        b[1] += w
    out = {}
    for (s, kind, key), (c, w) in tot.items():
        m = base[(s, kind)][1] / base[(s, kind)][0]
        out[f"{s}|{kind}|{','.join(key)}"] = round((w + 20 * m) / (c + 20), 4)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "strength.json").write_text(json.dumps(out))
    return out


@lru_cache(None)
def strength() -> dict:
    return json.loads((OUT / "strength.json").read_text())


def _s(F, seat, kind) -> float:
    return F["s"][seat][kind]


# ----------------------------------------------------------------- sim ----
def sim(F: dict, T: dict, base: tuple, plan: tuple) -> float:
    """P(team 0 wins the match). plan: ((lance, mode, excluded seat), ...),
    mode 'paso' (counted en paso) or 'bet'. T: (kind, 'b'|'a', seat) -> threshold."""
    add = [base[0], base[1]]
    mano = F["mano"]
    for la, mode, excl in plan:
        w, cont, elig, pts, kind = F[la]
        if w is None:
            continue
        if mode == "paso" or not cont:
            add[w] += pts[w]
            continue
        bettor = None
        for k in range(4):
            s = (mano + k) % 4
            if s in elig and s != excl and _s(F, s, kind) >= T.get((kind, "b", s), NEVER):
                bettor = s
                break
        if bettor is None:
            add[w] += pts[w]
            continue
        bt = TEAM_OF[bettor]
        if any(_s(F, s, kind) >= T.get((kind, "a", s), NEVER) for s in elig if TEAM_OF[s] != bt):
            return 1.0 if w == 0 else 0.0
        add[bt] += 1 + pts[bt]
    return O.end_value(add[0], add[1])


# --------------------------------------------------------------- solve ----
def _deals(mano: int, n: int, seed: int) -> list:
    rng = Random(seed)
    deck = make_deck()
    out = []
    for _ in range(n):
        rng.shuffle(deck)
        out.append(features({s: deck[4 * s:4 * s + 4] for s in range(4)}, mano))
    return out


def _value(D, T, base, plan) -> float:
    return sum(sim(F, T, base, plan) for F in D) / len(D)


def best_response(D, T, base, plan, team: int, rounds: int = 4) -> tuple[dict, float]:
    """Coordinate ascent over one team's thresholds, the other team fixed."""
    T = dict(T)
    sign = 1 if team == 0 else -1
    cur = _value(D, T, base, plan)
    mine = [p for p in T if TEAM_OF[p[2]] == team]
    for _ in range(rounds):
        changed = False
        for p in mine:
            for g in GRID:
                if g == T[p]:
                    continue
                T2 = dict(T)
                T2[p] = g
                v = _value(D, T2, base, plan)
                if sign * v > sign * cur + 1e-4:
                    T, cur, changed = T2, v, True
        if not changed:
            break
    return T, cur


def solve(base: tuple, plan: tuple, mano: int, n: int = 3000, outer: int = 6) -> dict:
    """Threshold strategies for the betting after the decision: alternate full
    best responses of the two teams and keep the profile that is least
    exploitable (gap = what team 0 gets best-responding minus what it gets
    when team 1 best-responds; 0 at an equilibrium)."""
    seed = zlib.crc32(repr((base, plan, mano)).encode())
    D = _deals(mano, n, seed)
    kinds = []
    for la, mode, _ in plan:
        if mode == "bet":
            kinds += ["Juego", "Punto"] if la == "Juego" else [la]
    params = [(k, r, s) for k in kinds for s in range(4) for r in ("b", "a")]
    T = {p: NEVER for p in params}
    paso = _value(D, T, base, plan)
    best = None
    T, _ = best_response(D, T, base, plan, 0)
    for _ in range(outer):
        upper = _value(D, T, base, plan)             # team 0 is best-responding
        T1, lower = best_response(D, T, base, plan, 1)
        gap = upper - lower
        if best is None or gap < best[0]:
            best = (gap, dict(T), upper, lower, dict(T1))
        T, _ = best_response(D, T1, base, plan, 0)
    gap, T, upper, lower, T1 = best
    enc = lambda T: {f"{k}|{r}|{s}": v for (k, r, s), v in T.items()}
    return {"T": enc(T), "T_lower": enc(T1), "value": upper,
            "upper": upper, "lower": lower, "gap": gap, "paso_value": paso}


# ----------------------------------------------------- situations / api ----
def plan_after(lance: str, excl_in_lance: int | None = None, include_lance: bool = False) -> tuple:
    """The lances after `lance` bet; earlier ones en paso. include_lance: the
    lance itself is also bet (the model passed in it), without `excl_in_lance`."""
    i = LANCES.index(lance)
    p = [(la, "paso", None) for la in LANCES[:i]]
    if include_lance:
        p.append((lance, "bet", excl_in_lance))
    p += [(la, "bet", None) for la in LANCES[i + 1:]]
    return tuple(p)


def sit_key(base, plan, mano) -> str:
    return json.dumps([list(base), [list(x) for x in plan], mano])


@lru_cache(None)
def solutions() -> dict:
    p = OUT / "thresholds.json"
    return json.loads(p.read_text()) if p.exists() else {}


PROFILE = "T"      # "T": the profile where team 0 (the model's) best-responds; "T_lower": team 1 does


def _T(base, plan, mano) -> dict:
    sol = solutions().get(sit_key(base, plan, mano))
    if sol is None:
        raise KeyError(f"situation not solved: {sit_key(base, plan, mano)}")
    out = {}
    for k, v in sol[PROFILE].items():
        kind, r, s = k.split("|")
        out[(kind, r, int(s))] = v
    return out


def after_decline_bet(score, lance: str, mano: int, gain_team: int = 1, k: int = 1):
    base = (score[0] + (k if gain_team == 0 else 0), score[1] + (k if gain_team == 1 else 0))
    plan = plan_after(lance)
    T = _T(base, plan, mano)

    def f(hands):
        return sim(features(hands, mano), T, base, plan)
    return f


def after_paso_bet(score, lance: str, mano: int, excl: int):
    base = tuple(score)
    plan = plan_after(lance, excl, include_lance=True)
    T = _T(base, plan, mano)

    def f(hands):
        return sim(features(hands, mano), T, base, plan)
    return f
