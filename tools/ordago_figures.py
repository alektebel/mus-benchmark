"""Results figures for the Órdago README, the Hugging Face card and the site.

Static SVG (GitHub and Hugging Face show SVG as an image, so there is no hover).
The numbers are typed in from the score tables (ordago_score / arms_race score):
update them here and rerun.

    python3 tools/ordago_figures.py
"""
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "docs" / "ordago"
BLUE, GRAY, INK, MUTED, GRID, BG = "#257de0", "#7d848c", "#191919", "#666666", "#e6e8eb", "#ffffff"
FONT = 'font-family="-apple-system,Segoe UI,Helvetica,Arial,sans-serif"'

# v2 (arms-1.1): name, score4, CI low, CI high, lookahead accuracy
V2 = [("Claude Sonnet 5.5", .23, -.10, .48, .65), ("Claude Haiku 5.5", .21, -.44, .59, .30),
      ("Mistral Large 4", -.04, -.68, .33, .45), ("Claude Fable 5.2", -.20, -.60, .07, .91),
      ("GPT-6 Sol (legacy)", -.25, -.73, .07, .80), ("Claude Opus 5.5", -.78, -1.63, -.28, .83)]
# v1 (ordago-1.2, eval800): name, [(score, CI low, CI high) for skill, reading, adaptation, lookahead]
V1 = [("Claude Fable 5.2", [(-.15, -.40, .05), (-.02, -.15, .09), (.44, .34, .52), (.55, .44, .65)]),
      ("Claude Sonnet 5.5", [(-.32, -.59, -.11), (-.17, -.29, -.06), (.34, .23, .42), (.55, .44, .64)]),
      ("Claude Opus 5.5", [(-.33, -.60, -.11), (-.17, -.32, -.05), (.33, .22, .42), (.36, .27, .46)]),
      ("Claude Haiku 5.5", [(-.60, -.83, -.40), (-.41, -.66, -.22), (.14, .05, .21), (.40, .30, .50)])]
V1_CARDS = [0, .12, .49, .80]          # the cards-only reader on each v1 score
V1_NAMES = ["Skill", "Reading", "Adaptation", "Lookahead"]


def svg(w, h, body, title):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'{FONT} role="img"><title>{title}</title>'
            f'<rect width="{w}" height="{h}" rx="14" fill="{BG}" stroke="{GRID}"/>{body}</svg>')


def t(x, y, s, size=13, fill=INK, anchor="start", weight=400):
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
            f'font-weight="{weight}">{s}</text>')


def dot_ci(b, X, y, v, lo, hi):
    b.append(f'<line x1="{X(lo):.1f}" x2="{X(hi):.1f}" y1="{y}" y2="{y}" stroke="{BLUE}" '
             f'stroke-width="2" stroke-linecap="round"/>')
    b.append(f'<circle cx="{X(v):.1f}" cy="{y}" r="5" fill="{BLUE}" stroke="{BG}" stroke-width="2"/>')


def v2_figure():
    n = len(V2)
    W, H = 900, 200 + 46 * n
    b = [t(28, 38, "Órdago v2 · the arms race (30 episodes × 30 órdagos per model)", 17, weight=700)]
    L0, L1, top, row = 200, 560, 124, 46
    lo, hi = -1.8, 1.1
    X = lambda v: L0 + (v - lo) / (hi - lo) * (L1 - L0)
    bottom = top + row * n - 18
    b.append(t(L0, 72, "Exploiting a learning rival · score4 with 95% CI", 13, MUTED, weight=600))
    for v in (-1.5, -1, -.5, 0, .5, 1):
        b.append(f'<line x1="{X(v):.1f}" x2="{X(v):.1f}" y1="{top-12}" y2="{bottom}" stroke="{GRID}"/>')
        b.append(t(X(v), top + row * n, f"{v:+.1f}".replace("+0.0", "0"), 11, MUTED, "middle"))
    for v in (0, .44, 1):
        b.append(f'<line x1="{X(v):.1f}" x2="{X(v):.1f}" y1="{top-16}" y2="{bottom}" stroke="{GRAY}" '
                 f'stroke-dasharray="4 3"/>')
    b.append(t(X(0) - 4, top - 20, "cards only = 0", 11, MUTED, "end"))
    b.append(t(X(.44) + 4, top - 32, "knows the rival = 0.44", 11, MUTED, "middle"))
    b.append(t(X(1) + 4, top - 20, "planner = 1", 11, MUTED))
    R0, R1 = 640, 860
    b.append(t(R0, 72, "Lookahead accuracy", 13, MUTED, weight=600))
    for i, (m, s, a, c, la) in enumerate(V2):
        y = top + i * row
        b.append(t(L0 - 14, y + 4, m, 13, INK, "end"))
        dot_ci(b, X, y, s, a, c)
        b.append(t(X(c) + 8, y + 4, f"{s:+.2f}", 12, INK))
        b.append(f'<rect x="{R0}" y="{y-6}" width="{R1-R0}" height="12" rx="4" fill="{GRID}"/>')
        b.append(f'<rect x="{R0}" y="{y-6}" width="{(R1-R0)*la:.1f}" height="12" rx="4" fill="{BLUE}"/>')
        inside = la > .4
        b.append(t(R0 + (R1 - R0) * la + (-6 if inside else 6), y + 4, f"{la:.2f}", 11,
                   BG if inside else INK, "end" if inside else "start", 600))
    b.append(t(R0, top + row * n - 4, "share right where the rest of", 11, MUTED))
    b.append(t(R0, top + row * n + 12, "the hand flips the answer", 11, MUTED))
    b.append(t(28, H - 22, "Against a rival that learns, the strongest calculators accept too often "
               "and score below 0.", 12, MUTED))
    (OUT / "v2-results.svg").write_text(svg(W, H, "".join(b), "Órdago v2 results"))


def v1_figure():
    n = len(V1)
    W, H = 900, 210 + 46 * n
    b = [t(28, 38, "Órdago v1 · 800 situations, four scores with 95% CI", 17, weight=700),
         t(28, 60, "0 = a reader of only its own cards · 1 = a Bayesian reader of the record", 12, MUTED)]
    top, row, pw, x0 = 124, 46, 140, 190
    for k, nm in enumerate(V1_NAMES):
        L = x0 + k * (pw + 34)
        X = lambda v, L=L: L + (v + 1) / 2 * pw
        b.append(t(L + pw / 2, 90, nm, 13, MUTED, "middle", 600))
        if k == 3:
            b.append(t(L + pw / 2, 106, "(0 = treats the hand as over)", 10, MUTED, "middle"))
        bottom = top + row * n - 18
        for v in (-1, 0, 1):
            b.append(f'<line x1="{X(v):.1f}" x2="{X(v):.1f}" y1="{top-14}" y2="{bottom}" stroke="{GRID}"/>')
            b.append(t(X(v), top + row * n + 4, f"{v}", 11, MUTED, "middle"))
        c = V1_CARDS[k]
        b.append(f'<line x1="{X(c):.1f}" x2="{X(c):.1f}" y1="{top-14}" y2="{bottom}" stroke="{GRAY}" '
                 f'stroke-dasharray="4 3"/>')
        for i, (m, vals) in enumerate(V1):
            y = top + i * row
            if k == 0:
                b.append(t(x0 - 14, y + 4, m, 13, INK, "end"))
            dot_ci(b, X, y, *vals[k])
    b.append(t(28, H - 44, "Dashed line: the cards-only reader. No model reaches it on skill: on easy spots "
               "they decline órdagos they should accept.", 12, MUTED))
    b.append(t(28, H - 24, "Every score has headroom up to 1.", 12, MUTED))
    (OUT / "v1-results.svg").write_text(svg(W, H, "".join(b), "Órdago v1 results"))


if __name__ == "__main__":
    v2_figure()
    v1_figure()
    print("wrote", OUT / "v1-results.svg", OUT / "v2-results.svg")


# ---------------------------------------------------------------- overview ----
# Órdago score = mean of three capabilities, each on its own 0-1 scale:
#   reading   v1 reading score    (0 = naive frequency count, 1 = Bayesian reader)
#   lookahead v1 lookahead score  (0 = treats the hand as over, 1 = Bayesian reader)
#   exploit   v2 score4           (0 = cards-only reader, 1 = planner)
OVERVIEW = [("Claude Sonnet 5.5", -.17, .55, .23), ("Claude Fable 5.2", -.02, .55, -.20),
            ("Claude Haiku 5.5", -.41, .40, .21), ("Claude Opus 5.5", -.17, .36, -.78)]
OVERVIEW_REFS = [("Cards-only reader", .12, .80, 0.0), ("Perfect player", 1, 1, 1)]
CAPS = [("Reading the rival", "#257de0"), ("Lookahead", "#f47230"), ("Exploiting a learning rival", "#00b894")]


def overview_figure():
    bars = [(m, v, False) for m, *v in OVERVIEW] + [(m, v, True) for m, *v in OVERVIEW_REFS]
    W, H = 900, 540
    lo, hi = -.4, 1.0
    top, bot = 120, 380
    Y = lambda v: bot - (v - lo) / (hi - lo) * (bot - top)
    x0, bw, gap = 110, 74, 44
    b = [t(28, 38, "Órdago score · provisional results", 18, weight=700),
         t(28, 60, "Mean of three capabilities, a third each: reading the rival, looking ahead to the rest "
           "of the hand, and exploiting a rival that learns.", 12, MUTED),
         '<defs>' + "".join(
             f'<pattern id="h{k}" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
             f'<rect width="6" height="6" fill="{BG}"/><rect width="3" height="6" fill="{c}"/></pattern>'
             for k, (_, c) in enumerate(CAPS)) + '</defs>']
    for v in (-.25, 0, .25, .5, .75, 1):
        b.append(f'<line x1="{x0-16}" x2="{W-28}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" '
                 f'stroke="{INK if v == 0 else GRID}" stroke-width="{1.2 if v == 0 else 1}"/>')
        b.append(t(x0 - 22, Y(v) + 4, f"{v:g}", 11, MUTED, "end"))
    for i, (name, vals, ref) in enumerate(bars):
        x = x0 + i * (bw + gap) + (28 if ref else 0)
        up = down = 0.0
        for k, v in enumerate(vals):
            h = v / 3
            if h == 0:
                continue
            col = CAPS[k][1]
            if h > 0:
                y1, y2 = Y(up + h), Y(up)
                up += h
                fill = col
            else:
                y1, y2 = Y(down), Y(down + h)
                down += h
                fill = f"url(#h{k})"
            hh = y2 - y1 - 2               # 2px surface gap between segments
            if hh < 4:                     # a tiny score stays visible: a 4px sliver, labelled
                hh = 4
                if h > 0:
                    y1 = y2 - 6
            b.append(f'<rect x="{x}" y="{y1+1:.1f}" width="{bw}" height="{hh:.1f}" rx="2" fill="{fill}" '
                     f'{"opacity=\"0.55\"" if ref else ""}/>')
            if h > 0:
                up = max(up, (bot - (y1 + 1) ) / (bot - top) * (hi - lo) + lo) if hh == 4 else up
            else:
                down = min(down, ((bot - (y1 + 1 + hh)) / (bot - top) * (hi - lo) + lo)) if hh == 4 else down
        total = sum(vals) / 3
        b.append(f'<line x1="{x-6}" x2="{x+bw+6}" y1="{Y(total):.1f}" y2="{Y(total):.1f}" stroke="{INK}" '
                 f'stroke-width="2.5"/>')
        b.append(t(x + bw / 2, Y(max(up, total)) - 10, f"{total:+.2f}".replace("+1.00", "1"), 14, INK,
                   "middle", 700))
        words = name.replace("Claude ", "Claude\n").split("\n") if not ref else name.split(" ", 1)
        for j, w in enumerate(words):
            b.append(t(x + bw / 2, bot + 22 + 15 * j, w, 12, MUTED if ref else INK, "middle",
                       400 if ref else 600))
    sep = x0 + 4 * (bw + gap) + 4
    b.append(f'<line x1="{sep}" x2="{sep}" y1="{top-10}" y2="{bot+48}" stroke="{GRID}" stroke-dasharray="4 3"/>')
    b.append(t(sep + 10, top - 2, "references", 11, MUTED))
    lx = 28
    for k, (nm, c) in enumerate(CAPS):
        b.append(f'<rect x="{lx}" y="{H-96}" width="12" height="12" rx="3" fill="{c}"/>')
        b.append(t(lx + 18, H - 86, nm, 12, INK))
        lx += 18 + 8 * len(nm) + 28
    b.append(f'<rect x="{lx}" y="{H-96}" width="12" height="12" rx="3" fill="url(#h0)" stroke="{GRAY}" stroke-width=".5"/>')
    b.append(t(lx + 18, H - 86, "hatched: below 0, subtracts", 12, INK))
    b.append(t(28, H - 46, "Black line: the Órdago score. 0 is, for reading, counting the rival's frequencies; for "
               "lookahead, treating the hand as over;", 11, MUTED))
    b.append(t(28, H - 28, "for exploitation, reading only your own cards. 1 is a perfect player. Only the Claude "
               "models have all three so far.", 11, MUTED))
    (OUT / "overview.svg").write_text(svg(W, H, "".join(b), "Órdago score, provisional results"))


if __name__ == "__main__":
    overview_figure()


# ------------------------------------------------------ three benchmarks ----
# One panel per capability; a model appears where its run is complete.
THREE_MODELS = ["Claude Sonnet 5.5", "Claude Fable 5.2", "Claude Haiku 5.5", "Claude Opus 5.5",
                "Mistral Large 4", "GPT-6 Sol (legacy)"]
THREE = [
    ("Reading the rival", "v1 · 800 situations", (-1, 1),
     {"Claude Fable 5.2": (-.02, -.15, .09), "Claude Sonnet 5.5": (-.17, -.29, -.06),
      "Claude Opus 5.5": (-.17, -.32, -.05), "Claude Haiku 5.5": (-.41, -.66, -.22)},
     [(0, "counts frequencies"), (.12, "cards only"), (1, "Bayesian")]),
    ("Lookahead", "v1 · rest of the hand", (-.2, 1),
     {"Claude Fable 5.2": (.55, .44, .65), "Claude Sonnet 5.5": (.55, .44, .64),
      "Claude Opus 5.5": (.36, .27, .46), "Claude Haiku 5.5": (.40, .30, .50)},
     [(0, "hand over"), (.8, "cards only"), (1, "Bayesian")]),
    ("Exploiting a learning rival", "v2 · 900 decisions", (-1.8, 1.1),
     {"Claude Sonnet 5.5": (.23, -.10, .48), "Claude Haiku 5.5": (.21, -.44, .59),
      "Mistral Large 4": (-.04, -.68, .33), "Claude Fable 5.2": (-.20, -.60, .07),
      "GPT-6 Sol (legacy)": (-.25, -.73, .07), "Claude Opus 5.5": (-.78, -1.63, -.28)},
     [(0, "cards only"), (.44, "knows rival"), (1, "planner")]),
]


def three_figure():
    n = len(THREE_MODELS)
    W, H = 900, 200 + 40 * n
    x_names, pw, gap, top, row = 168, 212, 30, 140, 40
    b = [t(28, 38, "The three benchmarks, separately (provisional)", 17, weight=700),
         t(28, 60, "Score with 95% CI. Each panel shows the models whose run is complete; "
           "the others are still running.", 12, MUTED)]
    for i, m in enumerate(THREE_MODELS):
        b.append(t(x_names, top + i * row + 4, m, 12, INK, "end"))
    for k, (title, sub, (lo, hi), vals, refs) in enumerate(THREE):
        L = x_names + 20 + k * (pw + gap)
        X = lambda v, L=L, lo=lo, hi=hi: L + (v - lo) / (hi - lo) * pw
        b.append(t(L, 86, title, 13, INK, weight=700))
        b.append(t(L, 102, sub, 11, MUTED))
        bottom = top + row * n - 20
        for j, (v, lab) in enumerate(refs):
            b.append(f'<line x1="{X(v):.1f}" x2="{X(v):.1f}" y1="{top-14}" y2="{bottom}" stroke="{GRAY}" '
                     f'stroke-dasharray="4 3"/>')
            b.append(t(X(v), bottom + 16 + 13 * (j % 2), f"{lab} {v:g}", 10, MUTED, "middle"))
        b.append(f'<line x1="{L}" x2="{L+pw}" y1="{bottom}" y2="{bottom}" stroke="{GRID}"/>')
        for i, m in enumerate(THREE_MODELS):
            y = top + i * row
            b.append(f'<line x1="{L}" x2="{L+pw}" y1="{y}" y2="{y}" stroke="{GRID}" stroke-width=".6"/>')
            if m in vals:
                v, a, c = vals[m]
                dot_ci(b, X, y, v, a, c)
                b.append(t(min(X(c) + 6, L + pw - 2), y - 7, f"{v:+.2f}", 10, INK, "start" if X(c) + 40 < L + pw else "end"))
            else:
                b.append(t(L + pw / 2, y + 4, "running", 11, MUTED, "middle"))
    b.append(t(28, H - 22, "Dashed lines: reference players. Each benchmark has its own 0, named on its axis; "
               "1 is a perfect player.", 11, MUTED))
    (OUT / "three-benchmarks.svg").write_text(svg(W, H, "".join(b), "The three Órdago benchmarks"))


if __name__ == "__main__":
    three_figure()
