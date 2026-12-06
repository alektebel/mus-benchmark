"""Trace audit: can the recorded matches be trusted before spending more?

    PYTHONPATH=src python -m musbench.analysis.audit elo-2 [--json out.json]

Every check is deterministic (engine, replays, frozen prompts). Each one
reports a count and up to a few examples, so a reader can open the trace.

  integrity   statuses, fallbacks, re-asks, chosen action is one of the options
  scoring     hand gains add up to the match result; vaca resets
  truth       the recorded lance winners agree with the engine on the cards
  would_win   each decision's would_win matches the lance truth for its team
  mirror      both matches of a mirrored game dealt the same cards, hand by hand
  harness     one model id played through more than one tool (a confound)
  prompts     prompt rebuilt exactly; no rival or partner cards leak into it
  reasoning   claims about the seat's own pair or punto that are false
              (hallucinated cards), and reasons that argue the opposite move
"""
from __future__ import annotations

import gzip
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from musbench.mus.deck import Card
from musbench.mus.engine import MusEngine

ROOT = Path(__file__).resolve().parents[3]
LANCES = ("Grande", "Chica", "Pares", "Juego")
HARNESS = {"claude-cli": "Claude Code", "anthropic": "Claude API", "codex-cli": "Codex CLI",
           "qdiv": "QDivZero API", "typesafe": "TypeSafe API"}
# ranks as the seat names them; tres plays as rey and dos as as
PLURAL = {"reyes": "rey", "kings": "rey", "caballos": "caballo", "sotas": "sota",
          "sietes": "siete", "seises": "seis", "sixes": "seis", "cincos": "cinco",
          "cuatros": "cuatro", "treses": "rey", "tres": "rey", "doses": "as", "dos": "as",
          "ases": "as", "aces": "as"}
EFFECTIVE = {"tres": "rey", "dos": "as"}


def _card(s: str) -> Card:
    r, _, p = s.split(" ")
    return Card(r, p)


def _eff(rank: str) -> str:
    return EFFECTIVE.get(rank, rank)


class Report:
    def __init__(self):
        self.n = Counter()
        self.ex = defaultdict(list)

    def hit(self, key, example=None, k=4):
        self.n[key] += 1
        if example is not None and len(self.ex[key]) < k:
            self.ex[key].append(example)


def audit(tournament: str) -> dict:
    from musbench.leaderboard import replay
    R = Report()
    reps = {}
    for f in sorted((ROOT / "benchmark" / "replays" / tournament).glob("*.json.gz")):
        rp = replay.read(f)
        reps[rp["match_id"]] = rp
    eng = MusEngine()
    harness_of = defaultdict(Counter)
    for mid, rp in reps.items():
        st = rp.get("status") or "done"
        R.hit(f"status:{st}")
        clean = st in ("done", "finished")
        for s in rp["seats"]:
            if s["seat"] < 2:
                harness_of[s["model"]][HARNESS.get(s["spec"].split(":")[0], "sin LLM")] += clean
        # scoring: gains add up to the result (vacas reset the counters)
        if clean:
            tot = [0, 0]
            for h in rp["hands"]:
                g = h.get("gain") or [0, 0]
                tot = [tot[0] + g[0], tot[1] + g[1]]
            res = rp.get("result") or {}
            if (res.get("piedras_a"), res.get("piedras_b")) != tuple(tot):
                R.hit("scoring:mismatch", f"{mid}: hands {tot} vs result "
                      f"{res.get('piedras_a')}-{res.get('piedras_b')}")
            else:
                R.hit("scoring:ok")
        for h in rp["hands"]:
            sd = h.get("showdown") or h.get("dealt")
            truth = h.get("truth") or {}
            if sd and truth:
                eng.mano = h.get("mano", 0)
                hands = {int(k): [_card(c) for c in v] for k, v in sd.items()}
                for L in LANCES:
                    if L not in truth:
                        continue
                    w = eng._lance_winner(L, hands)
                    if w != truth[L]:
                        R.hit("truth:mismatch", f"{mid} hand {h['hand']} {L}: recorded {truth[L]}, engine {w}")
                    else:
                        R.hit("truth:ok")
            for e in h["events"]:
                if e.get("auto"):
                    continue
                R.hit("decisions")
                if e.get("fallback"):
                    R.hit("integrity:fallback", f"{mid} hand {h['hand']} seat {e['seat']}")
                nre = len(e.get("retries") or [])
                if nre:
                    R.hit("integrity:reasked")
                    for r in e["retries"]:
                        R.hit(f"reask:{r.get('problem', '?')[:60]}",
                              f"{mid} hand {h['hand']} seat {e['seat']}: {(r.get('reply') or '')[:160]!r}", k=2)
                if nre > 3:
                    R.hit("integrity:too_many_reasks", f"{mid} hand {h['hand']}")
                opts = [o.split(" -- ")[0].split(" ")[0].replace("órdago", "ordago")
                        for o in e.get("options") or []]
                a = e.get("action")
                if opts and a not in opts and not (a == "discard" and any(o.startswith(("discard", "change", "keep")) for o in opts)):
                    R.hit("integrity:action_not_in_menu", f"{mid} hand {h['hand']} seat {e['seat']}: {a} not in {opts}")
                L = e.get("lance")
                if (e.get("phase") == "ENVITE" and L in truth and truth[L] is not None
                        and e.get("would_win") is not None):
                    if bool(e["would_win"]) != (truth[L] == e["seat"] % 2):
                        R.hit("would_win:mismatch", f"{mid} hand {h['hand']} seat {e['seat']} {L}")
                    else:
                        R.hit("would_win:ok")
                who = next(x["model"] for x in rp["seats"] if x["seat"] == e["seat"])
                if not (e.get("thought") or "").strip():
                    R.hit(f"reasoning:empty:{who}")
                elif (e.get("thought") or "").lstrip().startswith("{"):
                    R.hit(f"reasoning:json_only:{who}")
    # mirror alignment
    by = defaultdict(list)
    for mid, rp in reps.items():
        if (rp.get("status") or "done") in ("done", "finished"):
            a, b = rp["seats"][0]["model"], rp["seats"][1]["model"]
            by[(tuple(sorted((a, b))), rp["seed"])].append(rp)
    for key, pair in by.items():
        if len(pair) != 2:
            R.hit("mirror:unpaired", f"{key[0][0]} vs {key[0][1]} seed {key[1]}")
            continue
        p, q = pair
        ok = all(hp.get("dealt") == hq.get("dealt") and hp.get("mano") == hq.get("mano")
                 for hp, hq in zip(p["hands"], q["hands"]))
        R.hit("mirror:aligned" if ok else "mirror:misaligned",
              None if ok else f"{p['match_id']} / {q['match_id']}")
    for m, c in harness_of.items():
        if sum(1 for v in c.values() if v) > 1:
            R.hit("harness:mixed", f"{m}: " + ", ".join(f"{k} {v} partidas" for k, v in c.items() if v))
    _prompts_and_reasoning(tournament, reps, R)
    return {"counts": dict(R.n), "examples": dict(R.ex)}


PAIR_RX = re.compile(r"\b(?:pair of|par de|pareja de)\s+(\w+)", re.I)
PUNTO_RX = re.compile(r"\b(?:punto(?: of)?\s+(\d{2})|(\d{2})\s+(?:de\s+)?punto)\b", re.I)
JUEGO_RX = re.compile(r"\b(?:juego of|hold|have|with|my)\s+(3[1-9]|40)\b", re.I)
NEG = r"(?<!too weak to )(?<!not )(?<!than )(?<!rather than )(?<!instead of )(?<!beat )(?<!to )(?<!cannot )(?<!can't )(?<!worth )"
FOLD_WORDS = re.compile(NEG + r"\b(fold|folding|decline|declining|give up|concede|conceding)\b", re.I)
CALL_WORDS = re.compile(NEG + r"\b(call|calling|accept|accepting)\b", re.I)


def _prompts_and_reasoning(tournament, reps, R):
    eng = MusEngine()
    for f in sorted((ROOT / "benchmark" / "analysis" / tournament).glob("*.json.gz")):
        with gzip.open(f, "rt", encoding="utf-8") as fh:
            m = json.load(fh)
        R.hit("prompts:exact" if m.get("exact") is True else "prompts:not_rebuilt")
        rp = reps.get(m["match_id"])
        if not rp:
            continue
        hands = {h["hand"]: h for h in rp["hands"]}
        for i, d in enumerate(m["decisions"]):
            h = hands.get(d["hand"])
            seat = d["seat"]
            p = d.get("prompt") or ""
            own = list(d.get("cards") or [])
            if p and h:
                in_mus = (d.get("phase") or "").startswith("MUS")
                held = (h.get("dealt") if in_mus else h.get("showdown") or h.get("dealt")) or {}
                for s, cards in held.items():
                    if int(s) == seat:
                        continue
                    leaked = [c for c in cards if c in p and c.split()[0] + " de " not in " ".join(
                        x for x in (h.get("dealt") or {}).get(str(seat), []))]
                    # a rival card text in the prompt that is not the seat's own card
                    leaked = [c for c in leaked if c not in ((h.get("dealt") or {}).get(str(seat)) or [])
                              and c not in ((h.get("showdown") or {}).get(str(seat)) or [])]
                    if leaked:
                        R.hit("prompts:leak", f"{m['match_id']}#{i}: {leaked}")
                for word in ("would_win", "strength", "equity"):
                    if word in p:
                        R.hit("prompts:engine_word", f"{m['match_id']}#{i}: '{word}'")
            t = d.get("reason") or ""
            if not t or not h:
                continue
            ranks = Counter(_eff(c) for c in own)
            ex = f"{m['match_id']}#{i} [{d['model']}] cartas {own}: «{t[:200]}»"
            for mt in PAIR_RX.finditer(t):
                w = mt.group(1).lower()
                r = PLURAL.get(w)
                if r is None:
                    continue
                pre = t[max(0, mt.start() - 40):mt.start()].lower()
                if any(x in pre for x in ("rival", "seat", "they", "opponent", "partner", "beat", "than", "higher", "better", "any ")):
                    continue                       # talking about someone else's pair
                R.hit("reasoning:pair_claims")
                if ranks[r] < 2:
                    R.hit("reasoning:false_pair", ex)
            in_mus = (d.get("phase") or "").startswith("MUS")
            if not in_mus:
                cards = [_card(c) for c in ((h.get("showdown") or {}).get(str(seat)) or [])]
                if cards:
                    pts = eng.hand_points(cards, eng.card_points)
                    for mt in PUNTO_RX.finditer(t):
                        v = int(mt.group(1) or mt.group(2))
                        pre = t[max(0, mt.start() - 30):mt.start()].lower()
                        if any(x in pre for x in ("rival", "seat", "they", "opponent", "partner", "than", "beat")):
                            continue
                        R.hit("reasoning:punto_claims")
                        if v != pts and v <= 30:
                            R.hit("reasoning:false_punto", ex + f" (tiene {pts})")
            a = d.get("action")
            if d.get("facing_bet") and a in ("quiero", "no-quiero"):
                last = re.split(r"(?<=[.;])\s+", t.strip())[-1]
                if a == "quiero" and FOLD_WORDS.search(last) and not CALL_WORDS.search(last):
                    R.hit("reasoning:says_fold_calls", ex + f" → {a}")
                if a == "no-quiero" and CALL_WORDS.search(last) and not FOLD_WORDS.search(last):
                    R.hit("reasoning:says_call_folds", ex + f" → {a}")


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("tournament")
    ap.add_argument("--json")
    a = ap.parse_args()
    out = audit(a.tournament)
    for k in sorted(out["counts"]):
        print(f"{k:60s} {out['counts'][k]}")
    for k in sorted(out["examples"]):
        print(f"\n== {k}")
        for e in out["examples"][k]:
            print("  ", e)
    if a.json:
        Path(a.json).write_text(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
