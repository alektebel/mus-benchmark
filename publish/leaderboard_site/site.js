// Benchmark de mus — shared helpers for the four pages.
"use strict";
let D = null;

const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const nf = (v, d = 0) => v == null || Number.isNaN(v) ? "—" :
  Number(v).toLocaleString("es-ES", {minimumFractionDigits: d, maximumFractionDigits: d});
const pct = (v, d = 0) => v == null ? "—" : nf(100 * v, d) + " %";
const sgn = (v, d = 2) => v == null ? "—" : (v > 0 ? "+" : v < 0 ? "−" : "") + nf(Math.abs(v), d);
const usd = v => v == null ? "—" : (v < 0.1 ? nf(v, 3) : nf(v, 2)) + " $";
const clamp = (v, a = 0, b = 100) => Math.max(a, Math.min(b, v));

async function loadData() {
  const r = await fetch("data.json");
  D = await r.json();
  return D;
}

const M = id => (D && D.models[id]) || {name: id, provider: "", color: "#8a8f9e"};
function mname(id) {
  return (M(id).name || id).replace(" (reference)", " (referencia)");
}
function color(id) { return M(id).color || "#8a8f9e"; }
function provLabel(id) {
  const m = M(id);
  if (m.provider === "offline baseline") return "Referencia sin LLM";
  return m.provider || "";
}
function effort(id) {
  const s = M(id).spec || "";
  return s.includes("@") ? s.split("@").pop() : null;
}
const isBaseline = id => id === "random" || id === "heuristic";
const isOpen = id => !!(D.stats.models[id] || {}).open;

// provider/model logos: the decision kept from the first site (white tile, brand logo)
function chip(id, size = "") {
  const m = M(id), ic = m.model_icon || m.provider_icon;
  if (ic) return `<span class="chip ${size}" aria-hidden="true"><img src="icons/${esc(ic)}.svg" alt=""></span>`;
  const l = isBaseline(id) ? (id === "random" ? "R" : "H") : (m.provider || m.name || "?")[0];
  return `<span class="chip txt ${size}" aria-hidden="true" style="background:${color(id)}">${esc(l)}</span>`;
}
function icoImg(id) {
  const m = M(id), ic = m.model_icon || m.provider_icon;
  return ic ? `<img src="icons/${esc(ic)}.svg" alt="">` :
    `<b style="font-family:var(--display);font-size:13px;color:${color(id)}">${isBaseline(id) ? (id === "random" ? "R" : "H") : "?"}</b>`;
}
// lighter tint of a brand colour for CI bands
function tint(hex, a = 0.3) {
  const n = parseInt(hex.slice(1), 16), r = n >> 16, g = (n >> 8) & 255, b = n & 255;
  const mix = c => Math.round(c * a + 255 * (1 - a));
  return `rgb(${mix(r)},${mix(g)},${mix(b)})`;
}

const PAGES = [["index.html", "Clasificación"], ["ordago.html", "Órdago"], ["enfrentamientos.html", "Enfrentamientos y estilo"],
               ["modelo.html", "Ficha de modelo"], ["trazas.html", "Trazas de manos"]];
function header(active, {eyebrow = "MUS CONTRA LLMs · BENCHMARK", title = "", intro = ""} = {}) {
  const tabs = PAGES.map(([f, n]) =>
    `<a href="${f}"${f === active ? ' aria-current="page"' : ""}>${n}</a>`).join("");
  return `<header class="top">
  <div class="topline"><div class="eyebrow">${eyebrow}</div>
    <div class="badge" title="La mayoría de modelos tiene pocas partidas: los intervalos son anchos">Resultados provisionales</div></div>
  ${title ? `<div style="display:flex;flex-direction:column;gap:8px"><h1>${title}</h1>${intro ? `<p class="intro">${intro}</p>` : ""}</div>` : ""}
  <nav class="tabs" aria-label="Secciones">${tabs}</nav></header>`;
}

// leaderboard helpers
const PROV_GAMES = 4;    // provisional until 4 mirrored games (8 matches)
function board() {
  const rows = D.leaderboard.map(r => ({...r, prov: r.games < PROV_GAMES}));
  const ranked = rows.filter(r => !r.prov);
  for (const r of rows) {
    if (r.prov) { r.rankTxt = "Prov."; continue; }
    const best = 1 + ranked.filter(o => o !== r && o.ci_low > r.ci_high).length;
    const worst = ranked.length - ranked.filter(o => o !== r && o.ci_high < r.ci_low).length;
    r.rankTxt = best === worst ? String(best) : `${best}–${worst}`;
  }
  return rows;
}
function niceRange(lo, hi, step = 100) {
  return [Math.floor(lo / step) * step, Math.ceil(hi / step) * step];
}

// cards: "rey de oros" -> R + suit colour
const RANK = {as: "1", dos: "2", tres: "3", cuatro: "4", cinco: "5", seis: "6", siete: "7",
              sota: "S", caballo: "C", rey: "R"};
const SUIT = {oros: "#C9A227", copas: "#C2452D", espadas: "#2F5DA8", bastos: "#2E7D4F"};
function cardsHtml(list, hidden = false) {
  return `<div class="cards${hidden ? " hidden-c" : ""}">` + (list || []).map(c => {
    const [r, , s] = c.split(" ");
    return `<span style="--su:${hidden ? "#E4E5E0" : SUIT[s] || "#999"}" title="${hidden ? "oculta" : esc(c)}">${hidden ? "·" : RANK[r] || "?"}</span>`;
  }).join("") + "</div>";
}

function matchShort(m) {
  if (!m) return "—";
  const d = m.finished_at ? new Date(m.finished_at).toLocaleDateString("es-ES", {day: "numeric", month: "short"}) : "";
  return `${d} · semilla ${m.seed}`;
}
const POS = ["Mano", "2.º", "3.º", "Postre"];
const ACT = {"paso": "Paso", "envido": "Envido", "quiero": "Quiero", "no-quiero": "No quiero",
             "ordago": "Órdago", "y-yo": "Envido más", "reenvido": "Reenvido", "mus": "Mus",
             "no": "No hay mus", "discard": "Descarte", "tengo": "sí", "no-tengo": "no"};
function actLabel(e) {
  if (e.action === "discard") return `Descarta ${(e.cards || []).length}`;
  if (e.action === "quiero" && /\((\d+)\)/.test(e.public || "")) return "Quiero";
  return ACT[e.action] || e.action || "—";
}
const STAGE = {mus: "Mus", Grande: "Grande", Chica: "Chica", Pares: "Pares", Juego: "Juego / punto"};

function fail(err) {
  document.getElementById("app").innerHTML =
    `<div class="page"><div class="card"><p>No se pudieron cargar los datos: ${esc(err)}</p></div></div>`;
}
