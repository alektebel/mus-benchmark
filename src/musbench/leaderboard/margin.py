"""Margin ratings: more information per game than win/lose.

The Elo table (elo.py) turns each mirrored game into one bit: who scored more
piedras over the pair. This module keeps the size of the win, hand by hand,
and removes most of the card luck that is left, so the same games separate
the models with narrower intervals.

1. Duplicate hands. The two matches of a mirrored game deal the same cards to
   the same seats, hand by hand, with the teams swapped. For model X against
   Y, hand k gives one observation: X's margin in match 1 plus X's margin in
   match 2, both on the same cards.
2. Fair margins. A hand that ends a vaca by órdago scores the whole game
   (40 piedras) in one go, while reaching 40 by counting scores only what
   was missing. Both are capped at what the winner needed to reach
   VACA_TARGET, so the two ways of winning weigh the same.
3. Luck control variate (the idea behind AIVAT in poker). After the draw the
   engine knows which team holds the better cards in each lance (`truth`).
   That card advantage explains part of the margin that has nothing to do
   with how the hand was bet. We regress the margin on it and keep the rest.
   The draw itself is partly skill (which cards to keep), so this is a small
   over-correction; the duplicate step does most of the work.
4. Fit. y = 2 (s_X - s_Y) + beta * luck + noise, by least squares with a weak
   Gaussian prior on every s (ridge), on piedras per hand, mean zero.
   Intervals: bootstrap over games (hands of one game are not independent).

`pairs_to_play` then suggests the next mirrored games by expected
information: pairs whose order is most uncertain, between models that still
have few games, within a budget.
"""
from __future__ import annotations

import random
from pathlib import Path

import numpy as np

from musbench.mus.engine import VACA_TARGET

LANCES = ("Grande", "Chica", "Pares", "Juego")
PRIOR = 1.0            # ridge weight per model (prior sd ~ noise sd)


def hand_rows(rp: dict) -> list[tuple[float, float]]:
    """Per hand: (team-0 margin, capped; team-0 card luck after the draw)."""
    out, pts, vac = [], [0, 0], [0, 0]
    for h in rp["hands"]:
        g = list(h.get("gain") or [0, 0])
        va = h.get("vacas_after") or vac
        for w in (0, 1):
            if va[w] > vac[w]:                      # this hand ended a vaca
                g[w] = min(g[w], max(0, VACA_TARGET - pts[w]))
        truth = h.get("truth") or h.get("lances") or {}
        luck = sum((1 if truth.get(L) == 0 else -1) for L in LANCES
                   if truth.get(L) is not None)
        out.append((g[0] - g[1], float(luck)))
        pts = list(h.get("points_after") or pts)
        vac = list(va)
    return out


def observations(games: list[dict], load) -> list[dict]:
    """One row per duplicate hand. `load(match_id)` returns the replay."""
    obs = []
    for gi, g in enumerate(games):
        m1, m2 = g["match_ids"]                     # m1: x is team a; m2: y is team a
        r1, r2 = load(m1), load(m2)
        if r1 is None or r2 is None:
            continue
        a, b = hand_rows(r1), hand_rows(r2)
        for (d1, l1), (d2, l2) in zip(a, b):
            obs.append({"game": gi, "x": g["x"], "y": g["y"],
                        "y_val": d1 - d2, "luck": l1 - l2})
    return obs


def _fit(obs, models, luck=True):
    idx = {m: i for i, m in enumerate(models)}
    n, k = len(obs), len(models)
    X = np.zeros((n + k, k + 1))
    y = np.zeros(n + k)
    for r, o in enumerate(obs):
        X[r, idx[o["x"]]] += 2
        X[r, idx[o["y"]]] -= 2
        X[r, k] = o["luck"] if luck else 0.0
        y[r] = o["y_val"]
    X[n:, :k] = np.eye(k) * PRIOR                  # ridge rows
    if not luck:
        X[:, k] = 0.0
        X[n, k] = 1e-6
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    s = beta[:k] - beta[:k].mean()
    resid = y[:n] - X[:n] @ beta
    return dict(zip(models, s)), float(beta[k]), float(resid.std()) if n else 0.0


def rate(obs: list[dict], n_boot: int = 1000, seed: int = 0, luck: bool = True) -> dict:
    models = sorted({o["x"] for o in obs} | {o["y"] for o in obs})
    point, b, sd = _fit(obs, models, luck)
    by_game: dict[int, list] = {}
    for o in obs:
        by_game.setdefault(o["game"], []).append(o)
    gids = list(by_game)
    rng = random.Random(seed)
    draws = {m: [] for m in models}
    samples = []
    for _ in range(n_boot):
        pick = [by_game[rng.choice(gids)] for _ in gids]
        f, _, _ = _fit([o for grp in pick for o in grp], models, luck)
        samples.append(f)
        for m in models:
            draws[m].append(f[m])
    rows = []
    for m in models:
        d = sorted(draws[m])
        rows.append({"model": m, "s": point[m],
                     "lo": d[int(0.025 * (len(d) - 1))], "hi": d[int(0.975 * (len(d) - 1))]})
    rows.sort(key=lambda r: -r["s"])
    # rank intervals and pairwise order probabilities from the bootstrap
    ranks = {m: [] for m in models}
    for f in samples:
        order = sorted(models, key=lambda m: -f[m])
        for i, m in enumerate(order, 1):
            ranks[m].append(i)
    for r in rows:
        rk = sorted(ranks[r["model"]])
        r["rank_lo"], r["rank_hi"] = rk[int(0.025 * (len(rk) - 1))], rk[int(0.975 * (len(rk) - 1))]
    p_above = {(i, j): sum(f[i] > f[j] for f in samples) / len(samples)
               for i in models for j in models if i != j}
    return {"rows": rows, "beta_luck": b, "resid_sd": sd, "n_obs": len(obs),
            "n_games": len(gids), "p_above": p_above}


def separated_pairs(rows: list[dict], lo="lo", hi="hi") -> int:
    """Pairs of models whose 95% intervals do not overlap."""
    n = 0
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            n += a[lo] > b[hi] or b[lo] > a[hi]
    return n


def pairs_to_play(res: dict, games_per_model: dict, cost: dict, budget: float,
                  exclude: set = frozenset(), target: int = 8) -> list[tuple]:
    """Greedy schedule of mirrored games, most informative first.

    Value of a game between i and j: how unsure their order is
    (min(P, 1-P) from the bootstrap) times how few games the two have, so it
    favours close, under-sampled pairs. Cost of a game: two matches, each
    seat pair of both models paying its measured cost per match."""
    p = res["p_above"]
    n = dict(games_per_model)
    played: dict = {}
    plan, spent = [], 0.0
    models = [m for m in n if m not in exclude]
    while True:
        best = None
        for a in models:
            for b in models:
                if a >= b or (a, b) not in p:
                    continue
                if n[a] >= target and n[b] >= target:
                    continue
                c = 2 * (cost.get(a, 0) + cost.get(b, 0))
                if spent + c > budget:
                    continue
                unsure = min(p[(a, b)], p[(b, a)])
                need = (max(0, target - n[a]) + max(0, target - n[b])) / target
                v = (0.05 + unsure) * need / (1 + played.get((a, b), 0))
                if best is None or v > best[0]:
                    best = (v, a, b, c)
        if best is None:
            break
        _, a, b, c = best
        plan.append((a, b, round(c, 2)))
        spent += c
        n[a] += 1
        n[b] += 1
        played[(a, b)] = played.get((a, b), 0) + 1
    return plan


def main():
    import argparse
    import json

    from musbench.leaderboard import cli, elo, replay

    ap = argparse.ArgumentParser(description="Margin ratings + next games")
    ap.add_argument("--budget", type=float, default=0.0)
    ap.add_argument("--exclude", nargs="*", default=[])
    ap.add_argument("--boot", type=int, default=500)
    ap.add_argument("--json")
    a = ap.parse_args()
    cfg, ledger = cli.load_config(), cli.load_ledger()
    rated = cli.rated_matches(cfg, ledger)
    games = elo.pair_games(rated)
    paths = {r["match_id"]: r.get("replay") for r in rated}
    root = Path(__file__).resolve().parents[3]

    def load(mid):
        p = paths.get(mid)
        return replay.read(root / p) if p and (root / p).exists() else None

    obs = observations(games, load)
    full = rate(obs, a.boot)
    plain = rate(obs, a.boot, luck=False)
    bt = elo.rate(rated, cfg["anchor"], n_boot=a.boot, start=cfg["start_elo"])
    print(f"{full['n_games']} mirrored games, {full['n_obs']} duplicate hands; "
          f"luck coefficient {full['beta_luck']:.2f} piedras per lance edge, "
          f"residual sd {full['resid_sd']:.2f} (without luck term {plain['resid_sd']:.2f})")
    print(f"{'model':26s} {'s/hand':>7s} {'95% CI':>16s} {'rank':>7s}")
    for r in full["rows"]:
        print(f"{r['model']:26s} {r['s']:+7.2f} [{r['lo']:+6.2f},{r['hi']:+6.2f}] "
              f"{r['rank_lo']:>3d}-{r['rank_hi']:<3d}")
    tot = len(full["rows"]) * (len(full["rows"]) - 1) // 2
    print(f"\nseparated pairs (95% intervals apart), of {tot}:")
    print(f"  Elo, win/lose per game:        {separated_pairs(bt['rows'], 'ci_low', 'ci_high')}")
    print(f"  margin, duplicate hands:       {separated_pairs(plain['rows'])}")
    print(f"  margin + luck control variate: {separated_pairs(full['rows'])}")
    w = lambda rows: np.mean([r['rank_hi'] - r['rank_lo'] for r in rows])  # noqa: E731
    print(f"mean rank-interval width: margin {w(plain['rows']):.1f}, "
          f"margin+luck {w(full['rows']):.1f} (of {len(full['rows'])} places)")
    if a.budget:
        import sys
        sys.path.insert(0, str(root / "publish"))
        import site_stats
        u = site_stats._usage(cfg, ledger)
        cost = {m: (u[m]["cost_usd"] / u[m]["matches"]) if u.get(m, {}).get("matches") else 0.0
                for m in cfg["models"]}
        n = {r["model"]: 0 for r in full["rows"]}
        for g in games:
            n[g["x"]] += 1
            n[g["y"]] += 1
        plan = pairs_to_play(full, n, cost, a.budget, set(a.exclude))
        print(f"\nnext mirrored games within ${a.budget:.0f} (excluding {', '.join(a.exclude) or 'none'}):")
        tot = 0.0
        for x, y, c in plan:
            tot += c
            print(f"  {x:26s} vs {y:26s} ${c:5.2f}")
        after = dict(n)
        for x, y, _ in plan:
            after[x] += 1
            after[y] += 1
        print(f"  {len(plan)} games ({2 * len(plan)} matches), about ${tot:.2f}")
        print("  games per model after: " + ", ".join(f"{m} {after[m]}" for m in sorted(after, key=after.get)))
    if a.json:
        Path(a.json).write_text(json.dumps({k: v for k, v in full.items() if k != "p_above"}, indent=1))
    return full


if __name__ == "__main__":
    main()
