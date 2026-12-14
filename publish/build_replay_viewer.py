#!/usr/bin/env python3
"""Bundle a tournament's replays + Elo into the static replay viewer.

    python publish/build_replay_viewer.py --out /tmp/viewer
    (cd /tmp/viewer && python -m http.server 8899)

Writes <out>/index.html (publish/replay_viewer/index.html), <out>/data.json
and <out>/icons/*.svg. data.json holds the roster, the current Elo table,
the per-game Elo history and every replay of the tournament, trimmed to the
fields the viewer animates.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "publish"))

from musbench.leaderboard import cli, elo, render, replay, skills  # noqa: E402

from musbench.leaderboard.board import harness  # noqa: E402
from musbench.leaderboard.icons import BRAND  # noqa: E402

KEEP = ("seat", "phase", "stage", "lance", "action", "cards", "drew", "public",
        "thought", "stake", "auto", "points_after", "would_win", "options",
        "facing_bet", "strength", "retries")


def trim(rp: dict) -> dict:
    hands = []
    for h in rp["hands"]:
        hands.append({k: h.get(k) for k in ("hand", "mano", "dealt", "showdown",
                                            "lances", "gain", "points_after",
                                            "vacas_after", "locked_envites")}
                     | {"events": [{k: e[k] for k in KEEP if e.get(k) is not None}
                                   for e in h["events"]]})
    return {k: rp.get(k) for k in ("match_id", "seed", "status", "finished_at",
                                   "seats", "result")} | {"hands": hands}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--standalone", action="store_true",
                    help="wrap index.html in a full HTML document (for static hosting; "
                         "artifact publishing adds its own wrapper)")
    args = ap.parse_args()
    out = Path(args.out)
    (out / "icons").mkdir(parents=True, exist_ok=True)

    cfg = cli.load_config()
    ledger = cli.load_ledger()
    rated = cli.rated_matches(cfg, ledger)
    games = elo.pair_games(rated)
    res = elo.rate(rated, cfg["anchor"], n_boot=500, start=cfg["start_elo"])
    live = elo.incremental(games, start=cfg["start_elo"])
    hist = elo.history(games, list(cfg["models"]), start=cfg["start_elo"],
                       anchor=cfg["anchor"])

    models = {}
    for mid in cfg["models"]:
        m = render._meta(cfg["models"], mid)
        for slug in {m["provider_icon"], m["model_icon"]} - {""}:
            src = ROOT / "benchmark" / "icons" / f"{slug}.svg"
            if src.exists():
                shutil.copy(src, out / "icons" / f"{slug}.svg")
        spec = cfg["models"][mid]["spec"]
        models[mid] = {"name": m["name"], "provider": m["provider"],
                       "provider_icon": m["provider_icon"], "model_icon": m["model_icon"],
                       "spec": spec, "harness": harness(spec),
                       "color": BRAND.get(m["provider"], "#8a8f9e")}

    rated_ids = {r.get("match_id") for r in rated}
    full = []
    matches = []
    stopped = []
    for row in ledger:
        if row.get("tournament") != cfg.get("tournament") or not row.get("replay"):
            continue
        path = ROOT / row["replay"]
        if not path.exists():
            continue
        rp = replay.read(path)
        if row.get("match_id") in rated_ids:
            full.append(rp)
            matches.append(trim(rp))
        else:
            # stopped matches (no answer, provider error, partial): not rated,
            # but their trace is published so anyone can see what happened
            t = trim(rp)
            t["status"] = row.get("status") or t.get("status")
            stopped.append(t)
    matches.sort(key=lambda m: m.get("finished_at") or "")

    # a public page lists only models that have played
    seen = {r["model"] for r in res["rows"]}
    rows = res["rows"]
    models = {k: v for k, v in models.items() if k in seen}
    for h in hist:
        h["elo_live"] = {k: v for k, v in h["elo_live"].items() if k in seen}
        h["elo_fit"] = {k: v for k, v in h["elo_fit"].items() if k in seen}
    # trace explorer rows: frozen prompts + equity (python -m musbench.analysis.explorer <t>)
    from musbench.analysis import explorer
    import site_stats
    xrows = []
    if (explorer.CACHE / (cfg.get("tournament") or "")).exists():
        print("explorer:", explorer.build(cfg["tournament"], out))
        xj = json.loads((out / "explorer.json").read_text())
        xrows = [dict(zip(xj["cols"], r)) for r in xj["rows"]]
    stats = site_stats.build(cfg, ledger, rated, full, games, res, xrows)
    data = {"tournament": cfg.get("tournament"), "protocol": cfg["protocol"],
            "start_elo": cfg["start_elo"], "models": models,
            "leaderboard": [dict(r, live=round(live.get(r["model"], cfg["start_elo"]), 1))
                            for r in rows],
            "history": hist, "matches": matches, "stopped": stopped,
            "skills": skills.compute(full),
            "skill_defs": {k: {"name": n, "unit": u, "def": d}
                           for k, (n, u, d) in skills.SKILLS.items()},
            "stats": stats,
            # people at the live table, counts only (python -m musbench.leaderboard.humans)
            "humans": (json.loads((ROOT / "benchmark" / "live_humans.json").read_text())
                       if (ROOT / "benchmark" / "live_humans.json").exists() else None),
            "updated": max((r.get("finished_at") or "" for r in rated), default="")}
    (out / "data.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    site = ROOT / "publish" / "leaderboard_site"
    # four pages (Spanish design, 2026-12-06) sharing site.css + site.js
    for f in ("index.html", "enfrentamientos.html", "modelo.html", "trazas.html",
              "blog.html", "ordago.html", "site.css", "site.js"):
        shutil.copy(site / f, out / f)
    # old addresses keep working
    for old, new_page in (("model.html", "modelo.html"), ("explorer.html", "trazas.html"),
                          ("replays.html", "trazas.html")):
        (out / old).write_text(
            "<!doctype html><meta charset=utf-8><title>Benchmark de mus</title>"
            f"<script>location.replace('{new_page}'+location.hash)</script>"
            f"<a href=\"{new_page}\">{new_page}</a>\n")
    print(f"{len(matches)} matches, {len(hist)} games -> {out}")


if __name__ == "__main__":
    main()
