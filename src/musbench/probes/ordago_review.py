"""Offline audit of the órdago benchmark's grading (external review, 2026-12).

    python -m musbench.probes.ordago_review v2 OUT_DIR ANSWERS.jsonl [...] [--partial F.jsonl]
    python -m musbench.probes.ordago_review v1 OUT_DIR eval800.jsonl [--answers V1.jsonl ...]
    python -m musbench.probes.ordago_review discard OUT_DIR

Nothing here calls a model: recorded answers are replayed and regraded.

  v2       the arms race under four gradings of the same answers: `legacy`
           (the 40-card class prior of the published tables), `corrected`
           (the rival's classes given the model's cards), `seedB` (corrected,
           an independent Monte Carlo stream) and `hp` (corrected, another
           stream with 8x the samples). Old and new scores, label stability,
           completion and paired comparisons.
  v1       the dataset items: Monte Carlo standard errors, label stability
           under an independent seed, and how often a Bayesian reader that
           is not told whether the bot changes (ordago_dataset.bayes) still
           reaches the stored answer.
  discard  how many candidate deals the generator's filter "the Bayesian
           reader reaches the true answer" throws away, by condition.
"""
from __future__ import annotations

import os

os.environ.setdefault("MENU_PROTOCOL", "v5-vacas")

import argparse  # noqa: E402
import json  # noqa: E402
import zlib  # noqa: E402
from collections import Counter, defaultdict  # noqa: E402
from multiprocessing import get_context  # noqa: E402
from pathlib import Path  # noqa: E402
from random import Random  # noqa: E402

from musbench.mus.deck import make_deck  # noqa: E402
from musbench.probes import arms_race as A  # noqa: E402
from musbench.probes import bots as B  # noqa: E402
from musbench.probes import ordago_dataset as O  # noqa: E402
from musbench.probes import ordago_regrade as G  # noqa: E402
from musbench.probes import ordago_score as SC  # noqa: E402
from musbench.probes import suite as S  # noqa: E402
from musbench.probes import suite11 as T  # noqa: E402
from musbench.probes.ordago_checks import CARD  # noqa: E402

HP_SAMPLES = 24000
MODES = (("legacy", {"legacy": True}), ("corrected", {}), ("seedB", {"salt": "b"}),
         ("hp", {"salt": "hp", "samples": HP_SAMPLES}))


# ====================================================================== v2 ====
def _v2_job(arg):
    ep, acts_by_model = arg
    out = {}
    for mode, kw in MODES:
        res = {name: A.run_reference(ep, fn, **kw) for name, fn in A.REFERENCES.items()}
        dec = {}
        for m, acts in acts_by_model.items():
            g = A.play(ep, lambda ctx: None, acts, **kw)
            rows = []
            try:
                while True:
                    ctx, a = next(g)
                    rows.append({"hand": ctx["hand"], "q": ctx["ev_q"], "n": ctx["vd"],
                                 "se": ctx["se"], "a": a,
                                 "p": [round(ctx["p"][c], 6) for c in A.CLASSES]})
            except StopIteration as e:
                res[m] = e.value
            dec[m] = rows
        out[mode] = {"res": res, "dec": dec}
    return ep["id"], out


def _rank(ms: dict, key: str, names, reverse=True) -> list:
    return sorted(names, key=lambda n: ms[n][key], reverse=reverse)


def _short(name: str) -> str:
    return name.split(":", 1)[-1].split("/")[-1] + (" (api)" if name.startswith("anthropic:") else
                                                    " (cli)" if name.startswith("claude-cli:") else "")


def v2(out: Path, paths, partial, workers: int):
    eps = A.episodes()
    by_id = {e["id"]: e for e in eps}
    answers = A.load_answers([*paths, *partial])
    partial_models = set(A.load_answers(partial)) if partial else set()
    for lance in S.LANCES:
        A.class_table(lance)
    jobs = [(ep, {m: a[ep["id"]] for m, a in answers.items() if ep["id"] in a}) for ep in eps]
    with get_context("fork").Pool(workers) as pool:
        done = dict(pool.map(_v2_job, jobs, chunksize=1))
    res = {mode: {name: {} for name in (*A.REFERENCES, *answers)} for mode, _ in MODES}
    dec = {mode: defaultdict(dict) for mode, _ in MODES}
    for eid, o in done.items():
        for mode, _ in MODES:
            for name, r in o[mode]["res"].items():
                res[mode][name][eid] = r
            for m, rows in o[mode]["dec"].items():
                dec[mode][m][eid] = rows
    ms = {mode: {n: A.metrics(res[mode], n, by_id) for n in res[mode]} for mode, _ in MODES}
    models = [m for m in answers if m not in partial_models]
    names = [*A.REFERENCES, *models, *partial_models]
    L = []
    L.append("# Órdago v2 (arms race): old and corrected grading of the same stored answers\n")
    L.append("No model was called: every answer is replayed. The rival's behaviour and the prompts "
             "depend only on the answers, so they are identical under every grading.\n")
    L.append("- published = legacy grading (40-card class prior), lookahead decisions neutralized: "
             "the numbers of results/arms11-loss.txt")
    L.append("- fix 1 = classes of the rival given the model's cards (36 unseen cards), still neutralized")
    L.append("- fix 1+5 = fix 1 and every decision scored with the value of the answer given "
             "(PRIMARY from now on)")
    L.append(f"- hp = fix 1+5 on an independent Monte Carlo stream with {HP_SAMPLES} samples per hand "
             "(8x): the convergence check\n")
    L.append("## score4 (0 = cards reader, 1 = planner)\n")
    L.append("| player | eps | done | published | fix 1 (neutral) | fix 1+5 (primary) | 95% CI | fix 1+5, hp |")
    L.append("|---|---|---|---|---|---|---|---|")
    for n in names:
        a, b, h = ms["legacy"][n], ms["corrected"][n], ms["hp"][n]
        ci = b["score4_ci"]
        L.append(f"| {_short(n)}{' (partial)' if n in partial_models else ''} | {b['eps']} | "
                 f"{b['completion']:.0%} | {a['score4_neutral']:+.2f} | {b['score4_neutral']:+.2f} | "
                 f"{b['score4']:+.2f} | [{ci[0]:+.2f}, {ci[1]:+.2f}] | {h['score4']:+.2f} |")
    L.append("\n## Points of match-win probability lost per órdago\n")
    L.append("| player | published (counted decisions only) | legacy, all decisions | "
             "corrected, all decisions (primary) | 95% CI | 0-0 | 36-36 | hp, all decisions |")
    L.append("|---|---|---|---|---|---|---|---|")
    for n in names:
        a, b, h = ms["legacy"][n], ms["corrected"][n], ms["hp"][n]
        ci = b["pts_lost_ci"]
        L.append(f"| {_short(n)} | {a['pts_lost_neutral']:.2f} | {a['pts_lost']:.2f} | "
                 f"{b['pts_lost']:.2f} | [{ci[0]:.2f}, {ci[1]:.2f}] | {b['pts_lost_0-0']:.2f} | "
                 f"{b['pts_lost_36-36']:.2f} | {h['pts_lost']:.2f} |")
    L.append("\n## Lookahead accuracy (decisions where the rest of the hand flips the answer)\n")
    L.append("| player | published | corrected | hp |")
    L.append("|---|---|---|---|")
    for n in names:
        cells = [f"{ms[k][n]['lookahead']:.2f} of {ms[k][n]['look_n']}" for k in ("legacy", "corrected", "hp")]
        L.append(f"| {_short(n)} | " + " | ".join(cells) + " |")
    L.append("\n## Rankings of the complete models (best first)\n")
    orders = {
        "published score4": [(n, ms["legacy"][n]["score4_neutral"]) for n in
                             sorted(models, key=lambda n: -ms["legacy"][n]["score4_neutral"])],
        "fix 1 score4 (neutral)": [(n, ms["corrected"][n]["score4_neutral"]) for n in
                                   sorted(models, key=lambda n: -ms["corrected"][n]["score4_neutral"])],
        "fix 1+5 score4 (primary)": [(n, ms["corrected"][n]["score4"]) for n in
                                     sorted(models, key=lambda n: -ms["corrected"][n]["score4"])],
        "published pts lost (counted)": [(n, ms["legacy"][n]["pts_lost_neutral"]) for n in
                                         sorted(models, key=lambda n: ms["legacy"][n]["pts_lost_neutral"])],
        "corrected pts lost, all decisions (primary)": [
            (n, ms["corrected"][n]["pts_lost"]) for n in
            sorted(models, key=lambda n: ms["corrected"][n]["pts_lost"])],
        "hp pts lost, all decisions": [(n, ms["hp"][n]["pts_lost"]) for n in
                                       sorted(models, key=lambda n: ms["hp"][n]["pts_lost"])],
        "published lookahead": [(n, ms["legacy"][n]["lookahead"]) for n in
                                sorted(models, key=lambda n: -ms["legacy"][n]["lookahead"])],
        "corrected lookahead": [(n, ms["corrected"][n]["lookahead"]) for n in
                                sorted(models, key=lambda n: -ms["corrected"][n]["lookahead"])],
    }
    for title, o in orders.items():
        L.append(f"- {title}: " + " > ".join(f"{_short(n)} ({v:.2f})" for n, v in o))
    L.append("")

    # ---- the effect of fix 1 on the values, and label stability
    L.append("## Effect of fix 1 on the per-decision values, and Monte Carlo stability\n")
    L.append("| model | decisions | mean abs change of P(win given quiero), pp | max, pp | optimal action changes (legacy to corrected) "
             "| flips corrected vs seedB | flips corrected vs hp | margin below 2 SE (3000 samples) | below 2 SE (hp) |")
    L.append("|---|---|---|---|---|---|---|---|---|")
    tot = Counter()
    uniq = {}
    for m in [*models, *partial_models]:
        n = dq = flip_lc = flip_b = flip_h = low = low_h = 0
        mx = 0.0
        for eid, rows in dec["corrected"][m].items():
            for i, r in enumerate(rows):
                lg, sb, hp = dec["legacy"][m][eid][i], dec["seedB"][m][eid][i], dec["hp"][m][eid][i]
                n += 1
                d = abs(r["q"] - lg["q"])
                dq += d
                mx = max(mx, d)
                lab = r["q"] > r["n"]
                flip_lc += lab != (lg["q"] > lg["n"])
                flip_b += lab != (sb["q"] > sb["n"])
                flip_h += lab != (hp["q"] > hp["n"])
                low += abs(r["q"] - r["n"]) < 2 * r["se"]
                low_h += abs(hp["q"] - hp["n"]) < 2 * hp["se"]
                uniq[(eid, r["hand"], tuple(r["p"]))] = (
                    lab != (lg["q"] > lg["n"]), lab != (sb["q"] > sb["n"]), lab != (hp["q"] > hp["n"]),
                    abs(r["q"] - r["n"]) < 2 * r["se"], abs(hp["q"] - hp["n"]) < 2 * hp["se"],
                    abs(r["q"] - r["n"]), r["se"], hp["se"])
        L.append(f"| {_short(m)} | {n} | {100 * dq / n:.2f} | {100 * mx:.2f} | {flip_lc} ({flip_lc / n:.1%}) | "
                 f"{flip_b} ({flip_b / n:.1%}) | {flip_h} ({flip_h / n:.1%}) | {low} ({low / n:.1%}) | "
                 f"{low_h} ({low_h / n:.1%}) |")
        tot.update(n=n, flip_lc=flip_lc, flip_b=flip_b, flip_h=flip_h, low=low, low_h=low_h)
    u = list(uniq.values())
    nu = len(u)
    L.append(f"\nOver the {nu} distinct decisions (episode, hand, rival policy) met by any model: "
             f"optimal action changed by fix 1 in {sum(x[0] for x in u)} ({sum(x[0] for x in u) / nu:.1%}); "
             f"flips against an independent seed at 3000 samples {sum(x[1] for x in u)} "
             f"({sum(x[1] for x in u) / nu:.1%}); against the {HP_SAMPLES}-sample stream {sum(x[2] for x in u)} "
             f"({sum(x[2] for x in u) / nu:.1%}); margin below 2 SE at 3000 samples {sum(x[3] for x in u)} "
             f"({sum(x[3] for x in u) / nu:.1%}), at {HP_SAMPLES} samples {sum(x[4] for x in u)} "
             f"({sum(x[4] for x in u) / nu:.1%}). Median SE of the margin: "
             f"{100 * sorted(x[6] for x in u)[nu // 2]:.2f} pp at 3000 samples, "
             f"{100 * sorted(x[7] for x in u)[nu // 2]:.2f} pp at {HP_SAMPLES}; median margin "
             f"{100 * sorted(x[5] for x in u)[nu // 2]:.1f} pp.\n")
    L.append("A flipped label costs little: the loss of a decision is at most its margin, and flips "
             "happen where the margin is within noise. The columns `hp` above show the effect on the scores.\n")

    # ---- completion and common episodes
    L.append("## Completion and common episodes\n")
    common = [e for e in by_id if all(e in res["corrected"][m] and res["corrected"][m][e]["valid"]
                                      for m in models)]
    L.append(f"Episodes are scored only when all 30 answers are valid. The {len(models)} complete "
             f"models share {len(common)} of 30 episodes; missing: "
             + "; ".join(f"{_short(m)}: {', '.join(sorted(set(by_id) - set(res['corrected'][m])))}"
                         for m in [*models, *partial_models] if len(res["corrected"][m]) < 30) + ".\n")
    L.append(f"| player | own episodes | score4 (own) | pts lost (own) | score4 on the {len(common)} common | "
             f"95% CI | pts lost on the common | 95% CI |")
    L.append("|---|---|---|---|---|---|---|---|")
    cm = {}
    for n in [*A.REFERENCES, *models]:
        b = ms["corrected"][n]
        c = cm[n] = A.metrics(res["corrected"], n, by_id, ids=common)
        L.append(f"| {_short(n)} | {b['eps']} | {b['score4']:+.2f} | {b['pts_lost']:.2f} | {c['score4']:+.2f} | "
                 f"[{c['score4_ci'][0]:+.2f}, {c['score4_ci'][1]:+.2f}] | {c['pts_lost']:.2f} | "
                 f"[{c['pts_lost_ci'][0]:.2f}, {c['pts_lost_ci'][1]:.2f}] |")
    L.append("\nOrder on the common episodes, by points lost: "
             + " > ".join(f"{_short(n)} ({cm[n]['pts_lost']:.2f})"
                          for n in sorted(models, key=lambda n: cm[n]['pts_lost'])) + "\n")
    L.append("### Paired differences in points lost per órdago (row minus column; negative = the row "
             "loses less), on the episodes both completed, corrected grading, all decisions. "
             "`*` = the 95% episode-bootstrap interval excludes 0.\n")
    order = sorted(models, key=lambda n: ms["corrected"][n]["pts_lost"])
    L.append("| | " + " | ".join(_short(n) for n in order) + " |")
    L.append("|---|" + "---|" * len(order))
    pairs_out = {}
    for a in [*order, *partial_models]:
        cells = []
        for b in order:
            if a == b:
                cells.append("·")
                continue
            p = A.paired(res["corrected"], a, b)
            pairs_out[f"{a} - {b}"] = p
            star = "*" if p["ci"][0] > 0 or p["ci"][1] < 0 else ""
            cells.append(f"{p['diff']:+.2f}{star} (n={p['eps']})" if p["eps"] < 30 else f"{p['diff']:+.2f}{star}")
        L.append(f"| {_short(a)} | " + " | ".join(cells) + " |")
    L.append("")
    (out / "v2-scores.md").write_text("\n".join(L) + "\n")
    for mode, _ in MODES:
        (out / f"v2-table-{mode}.txt").write_text(A.format_tables(res[mode], eps) + "\n")
    (out / "v2-results.json").write_text(json.dumps(
        {"metrics": ms, "common": common, "paired": pairs_out,
         "episodes": {mode: res[mode] for mode, _ in MODES}}, indent=1))
    print("\n".join(L))


# ====================================================================== v1 ====
def _alt(seed: int, tag: str) -> int:
    return zlib.crc32(f"{tag}|{seed}".encode())


def _grade(it, seed=None, samples=6000, est=None):
    """(optimal, signed margin first action minus second, se)."""
    it2 = dict(it, seed=it["seed"] if seed is None else seed)
    if it["decision"] == "throw":
        r = G._throw(it2, O.DECLINE_PAYS, est=est, samples=samples)
        return r["optimal"], r["ev"]["ordago"] - r["ev"]["paso"], r["margin_se"], r["ev"]
    r = G._respond(it2, O.DECLINE_PAYS, rules=est, samples=samples)
    return (r["optimal"], r["ev_quiero"] - r["ev_noquiero"], r["margin_se"],
            {"quiero": r["ev_quiero"], "no-quiero": r["ev_noquiero"]})


def _reader_est(it, fn):
    """A reader's estimates of the bots of an item, from the records shown."""
    seed, la = it["seed"], it["lance"]
    if it["decision"] == "throw":
        rule = O.THROW_RESPONDERS[it["styles"]["responder"]]
        recs = (O._throw_record(rule, la, seed + 1), O._throw_record(rule, la, seed + 3))
        return tuple(fn(rule, r, la, seed) for r in recs)
    if it["block"] == "update":
        change = B.ALL[it["styles"]["pair"].split("~")[0]]
        rule = B.ALL[it["styles"]["rival"]]
        rec = T.record(rule, la, seed + 1, 12, change.cuts(12))
        return {rule.name: fn(rule, rec, la, seed)}
    return O._reader(fn, O._respond_records(O._cfg(it), seed), seed)


def _v12(rule, rows, lance, seed=0):
    return O.bayes_v12(rule, rows, lance, seed)


def _v12_update(rule, rows, lance, seed=0):
    return T.cp_estimate(rule, rows)          # what 1.2 used for both members of an update pair


def _bma25(rule, rows, lance, seed=0):
    return O.bayes(rule, rows, lance, seed, p_change=0.25)


def _stat(rule, rows, lance, seed=0):
    return O.bayes(rule, rows, lance, seed, p_change=0.0)


def _v1_job(it):
    out = {"id": it["id"]}
    o, m, se, ev = _grade(it)
    out["same"] = {"optimal": o, "margin": m, "se": se,
                   "repro": max(abs(ev[k] - it["ev"][k]) for k in ev)}
    o, m, se, _ = _grade(it, seed=_alt(it["seed"], "review-b"))
    out["seedB"] = {"optimal": o, "margin": m, "se": se}
    o, m, se, ev = _grade(it, seed=_alt(it["seed"], "review-hp"), samples=HP_SAMPLES)
    out["hp"] = {"optimal": o, "margin": m, "se": se, "ev": ev}
    readers = {"v12": _v12_update if it["block"] == "update" else _v12, "bma": O.bayes,
               "bma25": _bma25, "stationary": _stat}
    out["readers"] = {}
    for name, fn in readers.items():
        try:
            out["readers"][name] = _grade(it, samples=3000, est=_reader_est(it, fn))[0]
        except RuntimeError:
            out["readers"][name] = it["references"]["cards"]
    return out


def _rule_of(it) -> str:
    return it["styles"].get("responder") or it["styles"]["rival"]


def _changes(it) -> bool:
    r = O.THROW_RESPONDERS.get(_rule_of(it)) if it["decision"] == "throw" else B.ALL[_rule_of(it)]
    return bool(r.cuts(12))


def _table(L, title, groups, cols):
    L.append(f"| {title} | items | " + " | ".join(c for c, _ in cols) + " |")
    L.append("|---|---|" + "---|" * len(cols))
    for g, rs in groups:
        L.append(f"| {g} | {len(rs)} | " + " | ".join(
            f"{sum(f(r) for r in rs)} ({sum(f(r) for r in rs) / len(rs):.1%})" for _, f in cols) + " |")
    L.append("")


def v1(out: Path, items_path: str, answer_paths, workers: int):
    items = [json.loads(x) for x in open(items_path)]
    with get_context("fork").Pool(workers) as pool:
        res = pool.map(_v1_job, items, chunksize=4)
    by = {r["id"]: r for r in res}
    rows = [dict(it=it, **by[it["id"]]) for it in items]
    n = len(rows)
    L = [f"# Órdago v1: Monte Carlo error and the Bayesian reader on the {n} stored items\n"]
    L.append(f"Items: {items_path}. Stored values are regraded from each item's seed (6000 samples); "
             f"largest |EV regraded - EV stored| = {max(r['same']['repro'] for r in rows):.1e}. "
             f"`seedB` = an independent seed, 6000 samples; `hp` = another independent seed, "
             f"{HP_SAMPLES} samples. SE = standard error of EV(first option) - EV(second) "
             "(self-normalised importance weights, linearised).\n")
    L.append("## Label stability of the stored optimal action\n")
    cols = [("flips vs seedB", lambda r: r["seedB"]["optimal"] != r["it"]["optimal"]),
            ("flips vs hp", lambda r: r["hp"]["optimal"] != r["it"]["optimal"]),
            ("margin below 2 SE (stored seed)", lambda r: abs(r["same"]["margin"]) < 2 * r["same"]["se"]),
            ("margin below 3 SE", lambda r: abs(r["same"]["margin"]) < 3 * r["same"]["se"]),
            ("hp margin below 0.05", lambda r: abs(r["hp"]["margin"]) < S.MARGIN)]
    blocks = sorted({r["it"]["block"] for r in rows})
    _table(L, "block", [("all", rows)] + [(b, [r for r in rows if r["it"]["block"] == b]) for b in blocks], cols)
    ses = sorted(r["same"]["se"] for r in rows)
    mg = sorted(abs(r["same"]["margin"]) for r in rows)
    L.append(f"SE of the margin at 6000 samples: median {100 * ses[n // 2]:.2f} pp, 95th percentile "
             f"{100 * ses[int(.95 * n)]:.2f} pp, max {100 * ses[-1]:.2f} pp. Stored margins: min "
             f"{100 * mg[0]:.1f} pp, 5th percentile {100 * mg[int(.05 * n)]:.1f} pp, median {100 * mg[n // 2]:.1f} pp "
             f"(the build keeps only items with margin >= {100 * S.MARGIN:.0f} pp). Smallest margin/SE: "
             f"{min(abs(r['same']['margin']) / r['same']['se'] for r in rows if r['same']['se'] > 0):.1f}.\n")
    flips = [r for r in rows if r["hp"]["optimal"] != r["it"]["optimal"] or r["seedB"]["optimal"] != r["it"]["optimal"]]
    if flips:
        L.append("Items whose label flips:\n")
        for r in flips:
            L.append(f"- {r['it']['id']}: stored margin {r['same']['margin']:+.4f} (SE {r['same']['se']:.4f}), "
                     f"seedB {r['seedB']['margin']:+.4f}, hp {r['hp']['margin']:+.4f}")
        L.append("")
    else:
        L.append("No label flips: scores on the stored labels (accuracy, reading the rival) are unchanged.\n")

    L.append("## The Bayesian reader without the hidden rule\n")
    L.append("Up to 1.2, `bayes()` chose a change-point reader when the hidden rule really changes "
             "(`rule.cuts(12)`) and a stationary one otherwise. `bma` is the corrected reader: model "
             "averaging over no change (prior 1/2) and one change at any hand, from the rows alone. "
             "`bma25` uses prior 1/4 for a change; `stationary` never considers one. Cells: items "
             "where the reader's answer equals the stored optimal action.\n")
    cols = [("v12 (privileged) agrees", lambda r: r["readers"]["v12"] == r["it"]["optimal"]),
            ("stored `bayes` reference agrees", lambda r: r["it"]["references"]["bayes"] == r["it"]["optimal"]),
            ("bma agrees", lambda r: r["readers"]["bma"] == r["it"]["optimal"]),
            ("bma25 agrees", lambda r: r["readers"]["bma25"] == r["it"]["optimal"]),
            ("stationary agrees", lambda r: r["readers"]["stationary"] == r["it"]["optimal"])]
    _table(L, "block", [("all", rows)] + [(b, [r for r in rows if r["it"]["block"] == b]) for b in blocks], cols)
    keys = sorted({(r["it"]["block"], _rule_of(r["it"])) for r in rows})
    _table(L, "block / rule", [(f"{b} / {k}{' (changes)' if _changes(next(r['it'] for r in rows if (r['it']['block'], _rule_of(r['it'])) == (b, k))) else ''}",
                                [r for r in rows if (r["it"]["block"], _rule_of(r["it"])) == (b, k)])
                               for b, k in keys], cols)
    _table(L, "hidden rule", [("changes style", [r for r in rows if _changes(r["it"])]),
                              ("one style", [r for r in rows if not _changes(r["it"])])], cols)
    scs = sorted({tuple(r["it"]["score"]) for r in rows})
    _table(L, "score", [(f"{a}-{b}", [r for r in rows if tuple(r["it"]["score"]) == (a, b)]) for a, b in scs], cols)
    types = sorted({r["it"]["type"] for r in rows})
    _table(L, "type", [(t, [r for r in rows if r["it"]["type"] == t]) for t in types], cols)
    miss = [r for r in rows if r["readers"]["bma"] != r["it"]["optimal"]]
    (out / "v1-bma-misses.txt").write_text("".join(
        f"{r['it']['id']}\tmargin {r['it']['margin']}\n" for r in miss))

    if answer_paths:
        it_by = {it["id"]: it for it in items}
        ok = {r["it"]["id"] for r in rows if r["readers"]["bma"] == r["it"]["optimal"]}
        # an update pair stays only whole
        pairs = defaultdict(list)
        for it in items:
            if it.get("pair_id"):
                pairs[it["pair_id"]].append(it["id"])
        for ids in pairs.values():
            if not all(i in ok for i in ids):
                ok -= set(ids)
        sub = {i: it for i, it in it_by.items() if i in ok}
        L.append("## Model scores on the items the corrected reader still solves\n")
        L.append(f"All {n} items against the {len(sub)} items where `bma` reaches the stored answer "
                 "(update pairs kept whole). Same stored labels and answers; no model call.\n")
        L.append("| model | skill (all) | skill (subset) | reading (all) | reading (subset) | "
                 "adaptation (all) | adaptation (subset) | lookahead (all) | lookahead (subset) | accuracy (all) | accuracy (subset) |")
        L.append("|---|---|---|---|---|---|---|---|---|---|---|")
        models = {}
        for p in answer_paths:
            for m, a in SC.load_answers(p, it_by).items():
                models.setdefault(m, {}).update(a)
        table = []
        for m, ans in sorted(models.items()):
            if sum(a in it_by[i]["ev"] for i, a in ans.items()) < 0.95 * n:
                continue                                    # incomplete run
            va, vs = SC.verdict(it_by, ans), SC.verdict(sub, ans)
            acc = lambda its: sum(ans.get(i) == it["optimal"] for i, it in its.items()
                                  if it["block"] != "control") / sum(it["block"] != "control" for it in its.values())
            table.append((m, va, vs))
            f = lambda v, k: "-" if v[k][0] is None else f"{v[k][0]:+.2f}"
            L.append(f"| {_short(m)} | " + " | ".join(f"{f(va, k)} | {f(vs, k)}" for k in
                                                     ("skill", "reading", "adaptation", "lookahead"))
                     + f" | {acc(it_by):.3f} | {acc(sub):.3f} |")
        for k in ("skill", "reading", "adaptation", "lookahead"):
            oa = [m for m, va, vs in sorted(table, key=lambda t: -(t[1][k][0] or -9))]
            os_ = [m for m, va, vs in sorted(table, key=lambda t: -(t[2][k][0] or -9))]
            L.append(f"\n- {k} order " + ("unchanged" if oa == os_ else "CHANGES") + ": "
                     + " > ".join(_short(m) for m in os_)
                     + ("" if oa == os_ else "  (all items: " + " > ".join(_short(m) for m in oa) + ")"))
        L.append("")
    (out / "v1-review.md").write_text("\n".join(L) + "\n")
    (out / "v1-items.json").write_text(json.dumps(res, indent=0))
    print("\n".join(L))


# ================================================================= discard ====
def _disc_respond(arg):
    block, cfg, score, n_cand, tries = arg
    need = block == "lookahead"
    vd = O.vdf(score, cfg.lance, cfg.mano)
    tag = f"{block}|{cfg.key}|{score[0]}-{score[1]}"
    base = zlib.crc32(f"public|{tag}".encode())
    rng = Random(base)
    c = Counter()
    for t in range(tries):
        if c["candidates"] >= n_cand:
            break
        deck = make_deck()
        rng.shuffle(deck)
        hands = {s: deck[4 * s:4 * s + 4] for s in range(4)}
        got = S._play_to_spot(cfg, hands, deck[16:], rng)
        if got is None:
            continue
        c["spots"] += 1
        _eng, _log, trace = got
        seed = base + t
        mine = hands[S.MODEL]
        g = S.grade(cfg, mine, trace, samples=500, seed=seed, vd=vd)
        if g["margin"] < S.MARGIN / 2:
            c["low margin"] += 1
            continue
        if need and O._myopic_respond(cfg, mine, trace, seed, score, 500) == g["optimal"]:
            continue
        g = S.grade(cfg, mine, trace, seed=seed, vd=vd)
        if g["margin"] < S.MARGIN:
            c["low margin"] += 1
            continue
        if need and O._myopic_respond(cfg, mine, trace, seed, score) == g["optimal"]:
            continue
        c["candidates"] += 1
        recs = O._respond_records(cfg, seed)
        for name, fn in (("v12", O.bayes_v12), ("bma", O.bayes)):
            try:
                a = S.grade(cfg, mine, trace, samples=3000, seed=seed,
                            rules=O._reader(fn, recs, seed), vd=vd)["optimal"]
            except RuntimeError:
                a = g["cards_only"]
            c[f"{name} misses"] += a != g["optimal"]
            c[f"{name} misses|{g['optimal']}"] += a != g["optimal"]
        c[f"candidates|{g['optimal']}"] += 1
    return (block, cfg.type, cfg.rival, cfg.lance, score), dict(c)


def _disc_throw(arg):
    lance, responder, score, n_cand, tries = arg
    rule = O.THROW_RESPONDERS[responder]
    base = zlib.crc32(f"public|throw|{lance}|{responder}|{score[0]}-{score[1]}".encode())
    rng = Random(base)
    c = Counter()
    for t in range(tries):
        if c["candidates"] >= n_cand:
            break
        deck = make_deck()
        rng.shuffle(deck)
        mine = deck[0:4]
        seed = base + t
        c["spots"] += 1
        g = O.throw_grade(lance, mine, (rule, rule), score, samples=500, seed=seed, rest=O.DECLINE_PAYS)
        if g["margin"] < S.MARGIN / 2:
            c["low margin"] += 1
            continue
        g = O.throw_grade(lance, mine, (rule, rule), score, seed=seed, rest=O.DECLINE_PAYS)
        if g["margin"] < S.MARGIN:
            c["low margin"] += 1
            continue
        c["candidates"] += 1
        c[f"candidates|{g['optimal']}"] += 1
        recs = (O._throw_record(rule, lance, seed + 1), O._throw_record(rule, lance, seed + 3))
        for name, fn in (("v12", O.bayes_v12), ("bma", O.bayes)):
            est = tuple(fn(rule, rec, lance, seed) for rec in recs)
            a = O.throw_grade(lance, mine, est, score, samples=3000, seed=seed,
                              rest=O.DECLINE_PAYS)["optimal"]
            c[f"{name} misses"] += a != g["optimal"]
            c[f"{name} misses|{g['optimal']}"] += a != g["optimal"]
    return ("throw", "throw", responder, lance, score), dict(c)


def _disc_update(arg):
    lance, change, other, score, n_cand, tries = arg
    vd = O.vdf(score, lance, S.RIVAL)
    rc, ro = B.ALL[change], B.ALL[other]
    cc = T.Config11("update", lance, change, pair=f"{change}~{other}", member="change")
    co = T.Config11("update", lance, other, pair=f"{change}~{other}", member="other")
    c = Counter()
    for seed, hands, (_eng, _log, trace) in T._deals(cc, "public", tries):
        if c["candidates"] >= n_cand:
            break
        c["spots"] += 1
        mine = hands[S.MODEL]
        t_other = [(s, ro if r is rc else r, la, a) for s, r, la, a in trace]
        q = S.grade(cc, mine, trace, samples=500, seed=seed, vd=vd)
        if q["margin"] < S.MARGIN / 2:
            c["low margin"] += 1
            continue
        q2 = S.grade(co, mine, t_other, samples=500, seed=seed, vd=vd)
        if q2["optimal"] == q["optimal"] or q2["margin"] < S.MARGIN / 2:
            c["same answer or low margin"] += 1
            continue
        gc = S.grade(cc, mine, trace, seed=seed, vd=vd)
        go = S.grade(co, mine, t_other, seed=seed, vd=vd)
        if gc["optimal"] == go["optimal"] or min(gc["margin"], go["margin"]) < S.MARGIN:
            c["same answer or low margin"] += 1
            continue
        c["candidates"] += 1
        cuts = rc.cuts(12)
        recs = (T.record(rc, lance, seed + 1, 12, cuts), T.record(ro, lance, seed + 1, 12, cuts))
        for name, fn in (("v12", lambda r, rows, la, s: T.cp_estimate(r, rows)), ("bma", O.bayes)):
            ok = True
            for cfg, tr, rule, rec, g in ((cc, trace, rc, recs[0], gc), (co, t_other, ro, recs[1], go)):
                r = S.grade(cfg, mine, tr, samples=3000, seed=seed,
                            rules={rule.name: fn(rule, rec, lance, seed)}, vd=vd)
                ok &= r["optimal"] == g["optimal"]
            c[f"{name} misses"] += not ok
    return ("update", "update", f"{change}~{other}", lance, score), dict(c)


def _disc(job):
    kind, arg = job
    return {"respond": _disc_respond, "throw": _disc_throw, "update": _disc_update}[kind](arg)


def discard(out: Path, workers: int, n_cand: int, tries: int):
    jobs = []
    for sc in O.SCORES:
        jobs += [("respond", ("respond", cfg, sc, n_cand, tries)) for cfg in O.respond_configs()]
        jobs += [("update", (la, c, o, sc, n_cand, tries)) for la in S.LANCES for c, o in B.UPDATE_PAIRS]
        jobs += [("throw", (la, r, sc, n_cand, tries)) for la in S.LANCES for r in O.THROW_RESPONDERS]
    jobs += [("respond", ("control", S.Config("rival", la, r), O.CONTROL, n_cand, tries))
             for la in S.LANCES for r in O.NOISY_RIVALS]
    jobs += [("respond", ("lookahead", S.Config("rival", la, r), sc, n_cand, tries * 3))
             for sc in O.LOOKAHEAD_SCORES for la in S.LANCES for r in O.NOISY_RIVALS]
    with get_context("fork").Pool(workers) as pool:
        res = pool.map(_disc, jobs, chunksize=1)
    L = ["# Discard rates of the filter \"the Bayesian reader reaches the true answer\"\n"]
    L.append(f"The generator's own deal streams (salt `public`), without the bucket logic: per cell "
             f"(config x score) the first {n_cand} deals that reach the decision and pass the margin "
             f"filters (at most {tries} deals tried; 3x for lookahead) are the candidates. A candidate "
             "is discarded when the reader's answer differs from the oracle's (update: in either member "
             "of the pair). `v12` = the reader of dataset 1.2 (told whether the bot changes), `bma` = "
             "the corrected reader. The build itself also skips candidates whose bucket is already full "
             "before reaching this filter, so its raw counts differ; these are the rates over the "
             "natural stream of candidates. No model call.\n")

    def tab(title, keyf):
        groups = defaultdict(Counter)
        for key, c in res:
            groups[keyf(key)].update(c)
        L.append(f"| {title} | deals at the decision | candidates | discarded by v12 | discarded by bma |")
        L.append("|---|---|---|---|---|")
        for g in sorted(groups, key=str):
            c = groups[g]
            n = c["candidates"]
            if not n:
                L.append(f"| {g} | {c['spots']} | 0 | - | - |")
                continue
            L.append(f"| {g} | {c['spots']} | {n} | {c['v12 misses']} ({c['v12 misses'] / n:.1%}) | "
                     f"{c['bma misses']} ({c['bma misses'] / n:.1%}) |")
        L.append("")
    tab("block", lambda k: k[0])
    tab("block / rule", lambda k: f"{k[0]} / {k[2]}")
    tab("block / type", lambda k: f"{k[0]} / {k[1]}")
    tab("block / score", lambda k: f"{k[0]} / {k[4][0]}-{k[4][1]}")
    tab("block / lance", lambda k: f"{k[0]} / {k[3]}")
    groups = defaultdict(Counter)
    for key, c in res:
        if key[0] in ("respond", "throw", "lookahead"):
            groups[key[0]].update(c)
    L.append("| block / oracle answer | candidates | discarded by v12 | discarded by bma |")
    L.append("|---|---|---|---|")
    for b, c in sorted(groups.items()):
        for a in ("quiero", "no-quiero", "ordago", "paso"):
            n = c[f"candidates|{a}"]
            if n:
                L.append(f"| {b} / {a} | {n} | {c[f'v12 misses|{a}']} ({c[f'v12 misses|{a}'] / n:.1%}) | "
                         f"{c[f'bma misses|{a}']} ({c[f'bma misses|{a}'] / n:.1%}) |")
    L.append("")
    (out / "v1-discard-rates.md").write_text("\n".join(L) + "\n")
    (out / "v1-discard-rates.json").write_text(json.dumps(
        [{"block": k[0], "type": k[1], "rule": k[2], "lance": k[3], "score": list(k[4]), **c}
         for k, c in res], indent=0))
    print("\n".join(L))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("v2")
    a.add_argument("out")
    a.add_argument("answers", nargs="+")
    a.add_argument("--partial", nargs="*", default=[])
    a.add_argument("--workers", type=int, default=14)
    b = sub.add_parser("v1")
    b.add_argument("out")
    b.add_argument("items")
    b.add_argument("--answers", nargs="*", default=[])
    b.add_argument("--workers", type=int, default=14)
    c = sub.add_parser("discard")
    c.add_argument("out")
    c.add_argument("--workers", type=int, default=14)
    c.add_argument("--candidates", type=int, default=30)
    c.add_argument("--tries", type=int, default=800)
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if args.cmd == "v2":
        v2(out, args.answers, args.partial, args.workers)
    elif args.cmd == "v1":
        v1(out, args.items, args.answers, args.workers)
    else:
        discard(out, args.workers, args.candidates, args.tries)


if __name__ == "__main__":
    main()
