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

# v2 (arms-1.1 answers, corrected scoring 2026-12-19): name, score4, CI low, CI high, lookahead accuracy
V2 = [("DeepSeek (reasoning)", -.02, -.49, .31, .79),
      ("Claude Sonnet 5.5", -.08, -.52, .26, .65),
      ("Claude Fable 5.2", -.28, -.73, .00, .92),
      ("Qwen 3.6 35B", -.39, -1.31, .05, .50),
      ("Claude Haiku 5.5", -.44, -1.20, .02, .32),
      ("GPT-6 Sol (legacy)", -.46, -1.00, -.08, .81),
      ("Mistral Large 4", -.56, -1.42, -.09, .44),
      ("Qwen 4 35B", -.61, -1.47, -.14, .49),
      ("Qwen 3.8 27B", -.63, -1.58, -.10, .49),
      ("Claude Opus 5.5", -.94, -1.87, -.40, .84),
      ("DeepSeek (no reasoning)", -4.80, -7.81, -3.31, .09)]
# v1 (ordago-1.2, eval800): name, [(score, CI low, CI high) for skill, reading, adaptation, lookahead]
V1 = [("Claude Fable 5.2", [(-.15, -.40, .05), (-.02, -.15, .09), (.44, .34, .52), (.55, .44, .65)]),
      ("Claude Sonnet 5.5", [(-.32, -.59, -.11), (-.17, -.29, -.06), (.34, .23, .42), (.55, .44, .64)]),
      ("Claude Opus 5.5", [(-.33, -.60, -.11), (-.17, -.32, -.05), (.33, .22, .42), (.36, .27, .46)]),
      ("Claude Haiku 5.5", [(-.60, -.83, -.40), (-.41, -.66, -.22), (.14, .05, .21), (.40, .30, .50)]),
      ("Mistral Large 4", [(-.54, -.84, -.31), (-.36, -.58, -.19), (.22, .12, .31), (.45, .34, .54)]),
      ("Qwen 3.8 27B", [(-.36, -.61, -.16), (-.20, -.40, -.02), (.27, .18, .35), (.54, .44, .65)]),
      ("GPT-6.3 Astra", [(-.10, -.35, .10), (.03, -.07, .12), (.46, .36, .55), (.61, .50, .70)]),
      ("DeepSeek (reasoning)", [(-.16, -.39, .04), (-.03, -.16, .09), (.42, .33, .50), (.49, .38, .59)]),
      ("Qwen 4 35B", [(-.52, -.77, -.31), (-.34, -.57, -.15), (.18, .10, .26), (.48, .37, .58)]),
      ("Qwen 3.6 35B", [(-.52, -.77, -.31), (-.34, -.58, -.15), (.19, .10, .27), (.49, .40, .59)])]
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
    X = lambda v: L0 + (max(lo, min(hi, v)) - lo) / (hi - lo) * (L1 - L0)
    bottom = top + row * n - 18
    b.append(t(L0, 72, "Exploiting a learning rival · score4 with 95% CI", 13, MUTED, weight=600))
    for v in (-1.5, -1, -.5, 0, .5, 1):
        b.append(f'<line x1="{X(v):.1f}" x2="{X(v):.1f}" y1="{top-12}" y2="{bottom}" stroke="{GRID}"/>')
        b.append(t(X(v), top + row * n, f"{v:+.1f}".replace("+0.0", "0"), 11, MUTED, "middle"))
    for v in (0, .50, 1):
        b.append(f'<line x1="{X(v):.1f}" x2="{X(v):.1f}" y1="{top-16}" y2="{bottom}" stroke="{GRAY}" '
                 f'stroke-dasharray="4 3"/>')
    b.append(t(X(0) - 4, top - 20, "cards only = 0", 11, MUTED, "end"))
    b.append(t(X(.50) + 4, top - 32, "knows the rival = 0.50", 11, MUTED, "middle"))
    b.append(t(X(1) + 4, top - 20, "planner = 1", 11, MUTED))
    R0, R1 = 640, 860
    b.append(t(R0, 72, "Lookahead accuracy", 13, MUTED, weight=600))
    for i, (m, s, a, c, la) in enumerate(V2):
        y = top + i * row
        b.append(t(L0 - 14, y + 4, m, 13, INK, "end"))
        dot_ci(b, X, y, s, a, c)
        if s < lo:      # off the scale to the left: an arrow at the edge and the value
            b.append(f'<path d="M{X(lo)-4:.1f},{y} l8,-6 v12 z" fill="{BLUE}"/>')
            b.append(t(X(lo) + 12, y + 4, f"{s:+.2f}, off scale (like always declining)", 12, INK))
        else:
            b.append(t(X(c) + 8, y + 4, f"{s:+.2f}", 12, INK))
        b.append(f'<rect x="{R0}" y="{y-6}" width="{R1-R0}" height="12" rx="4" fill="{GRID}"/>')
        b.append(f'<rect x="{R0}" y="{y-6}" width="{(R1-R0)*la:.1f}" height="12" rx="4" fill="{BLUE}"/>')
        inside = la > .4
        b.append(t(R0 + (R1 - R0) * la + (-6 if inside else 6), y + 4, f"{la:.2f}", 11,
                   BG if inside else INK, "end" if inside else "start", 600))
    b.append(t(R0, top + row * n - 4, "share right where the rest of", 11, MUTED))
    b.append(t(R0, top + row * n + 12, "the hand flips the answer", 11, MUTED))
    b.append(t(28, H - 22, "No model reaches the cards-only reader (0). DeepSeek without reasoning declines almost every "
               "órdago; with reasoning it does best.", 12, MUTED))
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
OVERVIEW = [("DeepSeek (reasoning)", -.03, .49, -.02),
            ("Claude Sonnet 5.5", -.17, .55, -.08),
            ("Claude Fable 5.2", -.02, .55, -.28),
            ("Qwen 3.6 35B", -.34, .49, -.39),
            ("Qwen 3.8 27B", -.20, .54, -.63),
            ("Claude Haiku 5.5", -.41, .40, -.44),
            ("Mistral Large 4", -.36, .45, -.56),
            ("Qwen 4 35B", -.34, .48, -.61),
            ("Claude Opus 5.5", -.17, .36, -.94)]
OVERVIEW_REFS = [("Cards-only reader", .12, .80, 0.0), ("Perfect player", 1, 1, 1)]
CAPS = [("Reading the rival", "#257de0"), ("Lookahead", "#f47230"), ("Exploiting a learning rival", "#00b894")]


def overview_figure():
    bars = [(m, v, False) for m, *v in OVERVIEW] + [(m, v, True) for m, *v in OVERVIEW_REFS]
    W, H = 900, 540
    lo, hi = -.4, 1.0
    top, bot = 120, 380
    Y = lambda v: bot - (v - lo) / (hi - lo) * (bot - top)
    x0 = 110
    step = (W - 28 - x0 - 28) / len(bars)
    bw, gap = step * .62, step * .38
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
        wrapped = name.replace("Claude ", "Claude\n").replace(" (", "\n(").replace("Mistral ", "Mistral\n")
        if wrapped.startswith("Qwen "):
            wrapped = "\n".join(name.rsplit(" ", 1))
        words = wrapped.split("\n") if not ref else name.split(" ", 1)
        for j, w in enumerate(words):
            b.append(t(x + bw / 2, bot + 22 + 15 * j, w, 12, MUTED if ref else INK, "middle",
                       400 if ref else 600))
    sep = x0 + len(OVERVIEW) * (bw + gap) + 4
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
    b.append(t(28, H - 28, "for exploitation, reading only your own cards. 1 is a perfect player. Only models with "
               "all three parts complete are shown.", 11, MUTED))
    (OUT / "overview.svg").write_text(svg(W, H, "".join(b), "Órdago score, provisional results"))


if __name__ == "__main__":
    overview_figure()


# ------------------------------------------------------ the benchmarks, separately ----
# One panel per score; a model appears where its run is complete. The grey row is
# the cards-only reader (exact odds from its own cards, rivals treated as random).
THREE_MODELS = ["DeepSeek (reasoning)", "Claude Sonnet 5.5", "Claude Fable 5.2", "Claude Haiku 5.5", "Claude Opus 5.5",
                "Mistral Large 4", "GPT-6 Sol (legacy)", "Qwen 3.8 27B", "Qwen 4 35B", "Qwen 3.6 35B",
                "DeepSeek (no reasoning)", "GPT-6.3 Astra"]
CARDS_ROW = "Cards-only reader"
THREE = [
    ("Reading the rival", "v1 · higher is better", (-1, 1),
     {"Claude Fable 5.2": (-.02, -.15, .09), "Claude Sonnet 5.5": (-.17, -.29, -.06),
      "Claude Opus 5.5": (-.17, -.32, -.05), "Claude Haiku 5.5": (-.41, -.66, -.22),
      "Mistral Large 4": (-.36, -.58, -.19), "Qwen 3.8 27B": (-.20, -.40, -.02),
      "GPT-6.3 Astra": (.03, -.07, .12), "DeepSeek (reasoning)": (-.03, -.16, .09), "Qwen 4 35B": (-.34, -.57, -.15), "Qwen 3.6 35B": (-.34, -.58, -.15), CARDS_ROW: (.12,)},
     [(0, "counts freq."), (1, "Bayesian")]),
    ("Lookahead", "v1 · higher is better", (-.2, 1),
     {"Claude Fable 5.2": (.55, .44, .65), "Claude Sonnet 5.5": (.55, .44, .64),
      "Claude Opus 5.5": (.36, .27, .46), "Claude Haiku 5.5": (.40, .30, .50),
      "Mistral Large 4": (.45, .34, .54), "Qwen 3.8 27B": (.54, .44, .65),
      "GPT-6.3 Astra": (.61, .50, .70), "DeepSeek (reasoning)": (.49, .38, .59), "Qwen 4 35B": (.48, .37, .58), "Qwen 3.6 35B": (.49, .40, .59), CARDS_ROW: (.80,)},
     [(0, "hand over"), (1, "Bayesian")]),
    ("Exploiting a learning rival", "v2 · higher is better", (-1.8, 1.1),
     {"DeepSeek (reasoning)": (-.02, -.49, .31), "Claude Sonnet 5.5": (-.08, -.52, .26), "Claude Fable 5.2": (-.28, -.73, .00), "Qwen 3.6 35B": (-.39, -1.31, .05), "Claude Haiku 5.5": (-.44, -1.20, .02), "GPT-6 Sol (legacy)": (-.46, -1.00, -.08), "Mistral Large 4": (-.56, -1.42, -.09), "Qwen 4 35B": (-.61, -1.47, -.14), "Qwen 3.8 27B": (-.63, -1.58, -.10), "Claude Opus 5.5": (-.94, -1.87, -.40), "DeepSeek (no reasoning)": (-4.80, -7.81, -3.31), CARDS_ROW: (0,)},
     [(.50, "knows rival"), (1, "planner")]),
]
# v2 points of match-win probability lost per órdago: (0-0, lo, hi), (36-36, lo, hi)
LOSS = {"DeepSeek (reasoning)": ((1.31, 0.76, 1.96), (1.21, 0.82, 1.66)),
        "Claude Sonnet 5.5": ((1.66, 1.15, 2.16), (2.21, 1.55, 2.95)),
        "Claude Fable 5.2": ((1.05, 0.57, 1.61), (1.75, 1.05, 2.54)),
        "Qwen 3.6 35B": ((2.79, 2.18, 3.43), (3.01, 2.11, 3.94)),
        "Claude Haiku 5.5": ((2.77, 2.12, 3.41), (4.21, 3.00, 5.41)),
        "GPT-6 Sol (legacy)": ((1.09, 0.63, 1.61), (2.96, 2.01, 4.03)),
        "Mistral Large 4": ((2.74, 1.95, 3.59), (4.13, 3.29, 4.92)),
        "Qwen 4 35B": ((2.87, 2.05, 3.82), (3.09, 2.39, 3.84)),
        "Qwen 3.8 27B": ((2.59, 2.00, 3.22), (3.17, 2.05, 4.70)),
        "Claude Opus 5.5": ((1.83, 1.44, 2.14), (3.61, 2.19, 5.17)),
        "DeepSeek (no reasoning)": ((9.34, 8.33, 10.42), (18.56, 16.12, 21.03)),
        CARDS_ROW: ((0.45,), (0.73,))}


def three_figure():
    rows = THREE_MODELS + [CARDS_ROW]
    n = len(rows)
    x_names, pw, gap, top, row = 168, 196, 26, 146, 40
    W, H = x_names + 20 + 4 * pw + 3 * gap + 28, 214 + 40 * n
    b = [t(28, 38, "The Órdago scores, separately (revised scoring, 2026-12-19)", 17, weight=700),
         t(28, 60, "Dot = score, line = 95% CI. Each panel shows the models whose run is complete; "
           "the grey row is the reader that uses only its own cards.", 12, MUTED)]
    bottom = top + row * n - 20
    for i, m in enumerate(rows):
        ref = m == CARDS_ROW
        b.append(t(x_names, top + i * row + 4, m, 12, MUTED if ref else INK, "end", 400 if ref else 600))
    for k in range(4):
        L = x_names + 20 + k * (pw + gap)
        if k < 3:
            title, sub, (lo, hi), vals, refs = THREE[k]
        else:
            title, sub, (lo, hi), vals, refs = ("Points lost per órdago", "v2 · lower is better",
                                                (0, 7.2), LOSS, [(0, "perfect")])
        X = lambda v, L=L, lo=lo, hi=hi: L + (max(lo, min(hi, v)) - lo) / (hi - lo) * pw
        b.append(t(L, 88, title, 13, INK, weight=700))
        b.append(t(L, 104, sub, 11, MUTED))
        if k == 3:
            b.append(f'<circle cx="{L+5}" cy="{120}" r="4.5" fill="{BG}" stroke="{BLUE}" stroke-width="2"/>')
            b.append(t(L + 14, 124, "at 0-0", 11, MUTED))
            b.append(f'<circle cx="{L+70}" cy="{120}" r="4.5" fill="{BLUE}"/>')
            b.append(t(L + 79, 124, "at 36-36 (match point)", 11, MUTED))
        for j, (v, lab) in enumerate(refs):
            b.append(f'<line x1="{X(v):.1f}" x2="{X(v):.1f}" y1="{top-14}" y2="{bottom}" stroke="{GRAY}" '
                     f'stroke-dasharray="4 3"/>')
            b.append(t(X(v), bottom + 16 + 13 * (j % 2), f"{lab} {v:g}", 10, MUTED, "middle"))
        b.append(f'<line x1="{L}" x2="{L+pw}" y1="{bottom}" y2="{bottom}" stroke="{GRID}"/>')
        for i, m in enumerate(rows):
            y = top + i * row
            ref = m == CARDS_ROW
            b.append(f'<line x1="{L}" x2="{L+pw}" y1="{y}" y2="{y}" stroke="{GRID}" stroke-width=".6"/>')
            if m not in vals:
                b.append(t(L + pw / 2, y + 4, "running", 11, MUTED, "middle"))
                continue
            if k == 3:
                for (v, *ci), dy, hollow in ((vals[m][0], -5, True), (vals[m][1], 5, False)):
                    col = GRAY if ref else BLUE
                    if ci:
                        b.append(f'<line x1="{X(ci[0]):.1f}" x2="{X(ci[1]):.1f}" y1="{y+dy}" y2="{y+dy}" '
                                 f'stroke="{col}" stroke-width="1.6" stroke-linecap="round" opacity=".7"/>')
                    b.append(f'<circle cx="{X(v):.1f}" cy="{y+dy}" r="4.5" fill="{BG if hollow else col}" '
                             f'stroke="{col}" stroke-width="2"/>')
                hi36 = vals[m][1][-1]
                if vals[m][0][0] > hi or vals[m][1][0] > hi:
                    b.append(f'<path d="M{L+pw+4},{y} l-8,-6 v12 z" fill="{BLUE}"/>')
                fits = X(hi36) + 52 < L + pw
                b.append(t(X(hi36) + 6 if fits else L + pw - 2, y + 4 if fits else y - 11,
                           f"{vals[m][0][0]:.1f} · {vals[m][1][0]:.1f}", 10, INK, "start" if fits else "end"))
                continue
            v = vals[m][0]
            if ref:
                b.append(f'<circle cx="{X(v):.1f}" cy="{y}" r="5" fill="{GRAY}" stroke="{BG}" stroke-width="2"/>')
                b.append(t(X(v) + 8, y - 7, f"{v:+.2f}", 10, MUTED))
                continue
            _, a, c = vals[m]
            dot_ci(b, X, y, v, a, c)
            if v < lo:
                b.append(f'<path d="M{L-4},{y} l8,-6 v12 z" fill="{BLUE}"/>')
                b.append(t(L + 10, y - 7, f"{v:+.2f} (off scale)", 10, INK))
                continue
            b.append(t(min(X(c) + 6, L + pw - 2), y - 7, f"{v:+.2f}", 10, INK,
                       "start" if X(c) + 40 < L + pw else "end"))
    b.append(t(28, H - 40, "Each panel has its own scale. Reading and lookahead: 0 = the weakest reference, "
               "1 = a Bayesian reader. Exploitation: 0 = the cards-only reader, 1 = a planner that knows", 11, MUTED))
    b.append(t(28, H - 22, "the rival's learning rule. Points lost: match-win probability given up per órdago, "
               "in points; 36-36 decisions decide the match, so mistakes there cost more.", 11, MUTED))
    (OUT / "three-benchmarks.svg").write_text(svg(W, H, "".join(b), "The Órdago scores, separately"))


if __name__ == "__main__":
    three_figure()
