"""The three Órdago rankings, best model first, in plain units.

  1. Lookahead (v2): right answers where treating the hand as over gives the wrong one.
  2. Exploiting a rival that learns (v2): score4, 0 = cards-only rule, 1 = planner.
  3. Reading the rival (v1): on the 193 items of Órdago 1.3 where your own cards
     alone give the wrong answer, the mean of two accuracies: where the right answer
     is to decline or pass (156) and where it is to accept or throw (37). Plain
     accuracy rewarded declining: a player that never accepts got 81%; here it gets 50%.

v2 numbers come from results/arms11-loss.txt (the scorer's table); v1 from the
suite result files. Prints markdown (README, HF card) or HTML (site page).

    python tools/ordago_rankings.py md [icon-dir]|html

Model names carry their provider's logo (docs/ordago/icons, from Simple Icons, CC0).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAMES = {
    "anthropic:claude-fable-5-2": "Claude Fable 5.2", "claude-cli:claude-sonnet-5-5": "Claude Sonnet 5.5",
    "claude-cli:claude-sonnet-5-6": "Claude Sonnet 5.6", "codex-cli:gpt-6.3-astra@medium": "GPT-6.3 Astra",
    "claude-cli:claude-opus-5-5": "Claude Opus 5.5", "claude-cli:claude-haiku-5-5": "Claude Haiku 5.5",
    "vibe-cli:mistral-large-4-0": "Mistral Large 4", "codex-cli:gpt-6-sol": "GPT-6 Sol",
    "unlimited:qwen/qwen-3.8-27b": "Qwen 3.8 27B", "unlimited:qwen/qwen4-35b": "Qwen 4 35B",
    "unlimited:qwen/qwen3.6-35b": "Qwen 3.6 35B",
    "subscription:deepseek/deepseek-v4.1-flash": "DeepSeek V4.1 Flash (no reasoning)",
    "subscription:deepseek/deepseek-v4.1-flash-1214@high": "DeepSeek V4.1 Flash 1214 (reasoning)",
    "subscription:deepseek/deepseek-v4.1-flash@high": "DeepSeek V4.1 Flash (reasoning)",
}
COST = json.loads((ROOT / "results/ordago-cost.json").read_text())


def cost(n, dec="."):
    """US cents per v2 decision at list price (results/ordago-cost.json); a range where the price is."""
    c = COST.get(n)
    if not c:
        return ""
    f = lambda x: (f"{x:.2f}" if x < 1 else f"{x:.1f}").replace(".", dec)
    lo, hi = c["cents"]
    return f(lo) + "¢" if abs(hi - lo) < 1e-9 else f"{f(lo)}–{f(hi)}¢"


ICONS = json.loads((ROOT / "docs/ordago/icons/icons.json").read_text())
PROVIDER = [("Claude", "claude"), ("GPT", "openai"), ("Mistral", "mistralai"), ("Qwen", "qwen"),
            ("DeepSeek", "deepseek"), ("Kimi", "kimi")]


COST_NOTE_EN = (
    "Cost per decision = mean input and output tokens per v2 decision × the vendor's list price, without cache or "
    "batch discounts, so every model is priced the same way whatever route it ran on. Prices in USD per million "
    "tokens (input/output): Fable 8/40, Opus 4/20, Sonnet 5.6 and 5.5 2/10, Haiku 0.10/0.50 (Anthropic); GPT-6 Sol 2/10 and GPT-6.3 Astra 8/40 (OpenAI; Astra's as reported by third-party price lists); "
    "Mistral Large 4 0.70/2.10 (Mistral); DeepSeek V4.1 Flash and its 1214 update 0.30/1.20 at peak hours, half off-peak (DeepSeek); "
    "Qwen 3.8 27B 0.425/2.55 and Qwen 4 35B 0.06/0.36 (Alibaba Cloud on OpenRouter); Qwen 3.6 35B has no Alibaba "
    "price, so its range spans the OpenRouter providers. Mistral and the two GPT ran through agent CLIs whose own "
    "context adds 12,000–20,000 input tokens per decision, and the Codex route may not count their reasoning. "
    "Prices as of 2026-12-22 (DeepSeek 1214: 2026-12-24).")
COST_NOTE_ES = (
    "Coste por decisión = tokens medios de entrada y salida por decisión de la v2 × el precio de lista del proveedor, "
    "sin descuentos de caché ni de lote, para que todos se midan igual vayan por la vía que vayan. Precios en dólares "
    "por millón de tokens (entrada/salida): Fable 8/40, Opus 4/20, Sonnet 5.6 y 5.5 2/10, Haiku 0,10/0,50; GPT-6 Sol 2/10; GPT-6.3 Astra 8/40 (según listas de terceros); "
    "Mistral Large 4 0,70/2,10; DeepSeek V4.1 Flash y su actualización 1214 0,30/1,20 en hora pico, la mitad fuera de ella; Qwen 3.8 27B "
    "0,425/2,55 y Qwen 4 35B 0,06/0,36 (Alibaba Cloud en OpenRouter); Qwen 3.6 35B no tiene precio de Alibaba, así "
    "que el rango cubre los proveedores de OpenRouter. Mistral y los dos GPT corrieron por CLIs de agente que añaden "
    "12.000–20.000 tokens de entrada por decisión, y la vía de Codex puede no contar su razonamiento. "
    "Precios a 22-12-2026 (DeepSeek 1214: 24-12-2026).")


def provider(name):
    return next((slug for pre, slug in PROVIDER if name.startswith(pre)), None)


def icon_md(name, base="docs/ordago/icons"):
    slug = provider(name)
    return f'<img src="{base}/{slug}.svg" width="14" height="14" alt=""> {name}' if slug else name


def icon_html(name):
    slug = provider(name)
    if not slug:
        return name
    i = ICONS[slug]
    return (f'<svg class="pico" viewBox="0 0 24 24" aria-hidden="true"><path fill="{i["fill"]}" '
            f'd="{i["d"]}"/></svg>{name}')


PARTIAL_V2: set = set()                                          # runs still in progress
PASSIVE = ("no-quiero", "paso")
# v1 is scored on Órdago 1.3: the 645 items whose answer survives the Monte Carlo defense
V1_IDS = {json.loads(l)["id"] for l in (ROOT / "results/ordago-1.3/eval645.jsonl").open()}
V1_MIN = 300                                                       # partial v1 runs shown from here
V1_FILES = {"fable-5-2": "Claude Fable 5.2", "sonnet": "Claude Sonnet 5.5", "sonnet-5-6": "Claude Sonnet 5.6", "opus-5-5": "Claude Opus 5.5",
            "mistral-large": "Mistral Large 4", "haiku": "Claude Haiku 5.5",
            "qwen-3.8-27b": "Qwen 3.8 27B", "qwen4-35b": "Qwen 4 35B", "qwen3.6-35b": "Qwen 3.6 35B",
            "gpt-6.3-astra": "GPT-6.3 Astra", "codex": "GPT-6 Sol",
            "deepseek-v4.1-flash-1214-high": "DeepSeek V4.1 Flash 1214 (reasoning)",
            "deepseek-v4.1-flash-high": "DeepSeek V4.1 Flash (reasoning)", "kimi-k3.1-pro": "Kimi K3.1 Pro"}
# PRIMARY table of `arms_race score` (every decision scored with the value of the answer given)
ROW = re.compile(r"^(\S+)\s+(\d+)\s+(\d+)%\s+([+-]\d+\.\d\d) \[([+-]\d+\.\d\d),([+-]\d+\.\d\d)\]\s+\S+\s+\S+\s+\S+\s+"
                 r"(\d\.\d\d)\s+(\d+\.\d\d) \[(\d+\.\d\d),(\d+\.\d\d)\]\s+\S+\s+\S+\s+(\d\.\d\d) of (\d+)")


def v2_rows():
    out = {}
    for line in (ROOT / "results/arms11-loss.txt").read_text().splitlines():
        if line.startswith("SECONDARY"):
            break
        m = ROW.match(line)
        if m:
            p = m.groups()
            out[p[0]] = {"eps": int(p[1]), "s4": float(p[3]), "lo": float(p[4]), "hi": float(p[5]),
                         "lost": float(p[7]), "lost_lo": float(p[8]), "lost_hi": float(p[9]),
                         "look": float(p[10]), "look_n": int(p[11])}
    return out


def v1_reading():
    out = {}
    for f, name in V1_FILES.items():
        path = ROOT / f"results/suite/v1-12-{f}.jsonl"
        if not path.exists():                                  # runs made after 1.3: only the 645
            path = ROOT / f"results/suite/v1-13-{f}.jsonl"
        if not path.exists():
            continue
        rows = [json.loads(l) for l in path.open() if l.strip()]
        rows = [r for r in rows if r["id"].split("|ordago|", 1)[-1] in V1_IDS]
        if len(rows) < V1_MIN * len(V1_IDS) / 800:
            continue
        mis = [r for r in rows if r["grading"]["mislead"]]
        ok = lambda r: bool(r["output"].get("valid")) and r["output"]["action"] == r["grading"]["optimal"]
        acc = []
        for passive in (True, False):
            sub = [r for r in mis if (r["grading"]["optimal"] in PASSIVE) == passive]
            acc.append(sum(map(ok, sub)) / len(sub))
        if len(rows) < len(V1_IDS):
            name = f"{name} (partial: {len(rows)}/{len(V1_IDS)})"
        out[name] = (sum(acc) / 2, len(mis), acc[0], acc[1])
    return out


def rankings():
    v2 = v2_rows()
    models = {k: v for k, v in v2.items() if k in NAMES}
    def label(k):
        if k not in PARTIAL_V2:
            return NAMES[k]
        part = f"partial: {models[k]['eps']}/30 episodes"
        n = NAMES[k]
        return f"{n[:-1]}, {part})" if n.endswith(")") else f"{n} ({part})"
    look = sorted(((label(k), v["look"]) for k, v in models.items()), key=lambda t: -t[1])
    look_refs = [("cards-only rule", v2["cards"]["look"]), ("treating the hand as over", 0.0)]
    expl = sorted(((label(k), v) for k, v in models.items()), key=lambda t: -t[1]["s4"])
    expl_refs = [("planner that knows how the rival learns", v2["planner"]),
                 ("knows the rival, no planning", v2["myopic"]), ("cards-only rule", v2["cards"])]
    read = sorted(v1_reading().items(), key=lambda t: -t[1][0])
    return look, look_refs, expl, expl_refs, read


def bar(x, width=10):
    full = round(max(0.0, min(1.0, x)) * width * 2) / 2
    return "█" * int(full) + ("▌" if full % 1 else "")


def merge(models, refs, key):
    """Model rows ranked, with the reference rows slotted in where they fall."""
    rows = [(n, v, False) for n, v in models] + [(n, v, True) for n, v in refs]
    return sorted(rows, key=lambda t: (-key(t[1]), t[2]))


def md(base="docs/ordago/icons"):
    ic = lambda n: icon_md(n, base)
    look, look_refs, expl, expl_refs, read = rankings()
    o = []
    o.append("### 1 · Lookahead: does it think past the órdago?\n")
    o.append("v2, every model. Right answers on the ~200 decisions per model where treating the hand "
             "as over after a decline gives the wrong answer: near 40, the Chica, Pares and Juego still "
             "to play decide the match.\n")
    o.append("| # | Model | Right | |\n|---:|---|---:|---|")
    i = 0
    for n, v, ref in merge(look, look_refs, lambda v: v):
        if ref:
            o.append(f"| | *{n}* | *{v:.0%}* | {bar(v)} |")
        else:
            i += 1
            o.append(f"| {i} | {ic(n)} | **{v:.0%}** | {bar(v)} |")
    o.append("")
    o.append("### 2 · Exploiting a rival that learns\n")
    o.append("v2, every model. 30 órdagos in a row from a rival that adjusts its bluffs to your answers. "
             "Score: 0 = the cards-only rule, 1 = a planner that knows how the rival learns. "
             "Points lost: match-win probability given away per órdago, lower is better. Cost: US cents per "
             "decision at each vendor's list price for the tokens the model used (see the note below the table).\n")
    o.append("| # | Model | Score | 95% interval | Points lost per órdago | Cost per decision |\n|---:|---|---:|---|---:|---:|")
    i = 0
    for n, v, ref in merge(expl, expl_refs, lambda v: v["s4"]):
        ci = "" if ref else f"{v['lo']:+.2f} to {v['hi']:+.2f}"
        if ref:
            lost = f"*{v['lost']:.1f}*" if n == "cards-only rule" else ""
            o.append(f"| | *{n}* | *{v['s4']:+.2f}* | | {lost} | |")
        else:
            i += 1
            o.append(f"| {i} | {ic(n)} | **{v['s4']:+.2f}** | {ci} | {v['lost']:.1f} | {cost(n)} |")
    o.append("\n" + COST_NOTE_EN + "\n")
    o.append("### 3 · Reading the rival\n")
    o.append(f"v1 on Órdago 1.3, {len(read)} models so far. The 193 situations where your own cards alone give the wrong "
             "answer, so only the rivals' history gets them right. Score: the mean of the accuracy where the "
             "right answer is to decline or pass (156 situations) and where it is to accept or throw (37), so "
             "a player that never accepts gets 50%. (Plain accuracy, published until 2026-12-19, gave that "
             "player 81%.)\n")
    o.append("| # | Model | Score | Decline/pass right | Accept/throw right | |\n|---:|---|---:|---:|---:|---|")
    rows = [(n, v, False) for n, v in read] + [("never accepts", (0.5, 0, 1.0, 0.0), True)]
    i = 0
    for n, (v, _, a, b), ref in sorted(rows, key=lambda t: (-t[1][0], t[2])):
        if ref:
            o.append(f"| | *{n}* | *{v:.0%}* | *{a:.0%}* | *{b:.0%}* | {bar(v)} |")
        else:
            i += 1
            o.append(f"| {i} | {ic(n)} | **{v:.0%}** | {a:.0%} | {b:.0%} | {bar(v)} |")
    o.append("| | *cards-only rule* | *0%* | *0%* | *0%* | |")
    return "\n".join(o)


def html():
    look, look_refs, expl, expl_refs, read = rankings()
    es = {"cards-only rule": "solo sus cartas", "treating the hand as over": "dar la mano por acabada",
          "planner that knows how the rival learns": "planificador que sabe cómo aprende el rival",
          "knows the rival, no planning": "conoce al rival, sin planificar",
          "DeepSeek V4.1 Flash (no reasoning)": "DeepSeek V4.1 Flash (sin razonamiento)"}
    tr = lambda n: es.get(n, n).replace("(reasoning", "(con razonamiento").replace("partial:", "parcial:") \
        .replace(" episodes)", " episodios)")
    pct = lambda v: f"{v * 100:.0f} %"
    num = lambda v: f"{v:+.2f}".replace(".", ",").replace("-", "−")
    o = []

    def table(head, rows):
        o.append('<div class="tblw"><table class="ltbl rank"><thead><tr>' +
                 "".join(f"<th>{h}</th>" for h in head) + "</tr></thead><tbody>")
        o.extend(rows)
        o.append("</tbody></table></div>")

    o.append("<h3>1 · Anticipar: ¿piensa más allá del órdago?</h3>")
    o.append("<p>v2, todos los modelos. Aciertos en las ~200 decisiones por modelo donde dar la mano por "
             "acabada al no querer lleva a la respuesta equivocada.</p>")
    rows, i = [], 0
    for n, v, ref in merge(look, look_refs, lambda v: v):
        n = tr(n)
        if ref:
            rows.append(f'<tr class="ref"><td></td><td>{n}</td><td>{pct(v)}</td></tr>')
        else:
            i += 1
            rows.append(f"<tr><td>{i}</td><td>{icon_html(n)}</td><td><b>{pct(v)}</b></td></tr>")
    table(["#", "Modelo", "Aciertos"], rows)
    o.append("<h3>2 · Explotar a un rival que aprende</h3>")
    o.append("<p>v2, todos los modelos. 0 = la regla de las cartas, 1 = un planificador que sabe cómo "
             "aprende el rival. Puntos perdidos: probabilidad de ganar regalada por órdago (menos es mejor). "
             "Coste: céntimos de dólar por decisión, al precio de lista de cada proveedor por los tokens que gastó el modelo.</p>")
    rows, i = [], 0
    for n, v, ref in merge(expl, expl_refs, lambda v: v["s4"]):
        n_en, n = n, tr(n)
        lost = f"{v['lost']:.1f}".replace(".", ",")
        if ref:
            lost = lost if n == "solo sus cartas" else ""
            rows.append(f'<tr class="ref"><td></td><td>{n}</td><td>{num(v["s4"])}</td><td></td><td>{lost}</td><td></td></tr>')
        else:
            i += 1
            rows.append(f"<tr><td>{i}</td><td>{icon_html(n)}</td><td><b>{num(v['s4'])}</b></td>"
                        f"<td>{num(v['lo'])} a {num(v['hi'])}</td><td>{lost}</td><td>{cost(n_en, ',')}</td></tr>")
    table(["#", "Modelo", "Puntuación", "IC 95 %", "Pts. perdidos", "Coste por decisión"], rows)
    o.append(f'<p class="note">{COST_NOTE_ES}</p>')
    o.append("<h3>3 · Leer al rival</h3>")
    o.append(f"<p>v1 sobre Órdago 1.3, {len(read)} modelos por ahora. Las 193 situaciones donde tus cartas solas llevan a la "
             "respuesta equivocada. Puntuación: la media de los aciertos donde tocaba no querer o pasar (156) y "
             "donde tocaba querer o echar (37), así que quien no quiere nunca saca un 50 %. (Hasta el 19-12-2026 "
             "publicamos el acierto simple, que le daba un 81 %.)</p>")
    rows, i = [], 0
    allr = [(n, v, False) for n, v in read] + [("no quiere nunca", (0.5, 0, 1.0, 0.0), True)]
    for n, (v, _, a, b), ref in sorted(allr, key=lambda t: (-t[1][0], t[2])):
        if ref:
            rows.append(f'<tr class="ref"><td></td><td>{n}</td><td>{pct(v)}</td><td>{pct(a)}</td><td>{pct(b)}</td></tr>')
        else:
            i += 1
            rows.append(f"<tr><td>{i}</td><td>{icon_html(tr(n))}</td><td><b>{pct(v)}</b></td><td>{pct(a)}</td><td>{pct(b)}</td></tr>")
    rows.append('<tr class="ref"><td></td><td>solo sus cartas</td><td>0 %</td><td>0 %</td><td>0 %</td></tr>')
    table(["#", "Modelo", "Puntuación", "No querer/pasar", "Querer/echar"], rows)
    return "\n".join(o)


if __name__ == "__main__":
    print(html() if sys.argv[1:] == ["html"] else md(*sys.argv[2:3]))
