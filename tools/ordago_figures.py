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
