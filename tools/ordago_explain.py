"""Why the right answer is right: a per-item breakdown of a respond item, for
explaining model errors (2026-12-20).

For a rival órdago: the rival's likely hand class given its rule and its bet,
the chance the team wins the lance if it accepts (against that and against
any hand), the partner's chance to accept, the value of the match after a
decline (en paso rest of the hand, and without it), and which reasoning steps
the references show to be decisive.
"""
import json, random, sys
from types import SimpleNamespace
from musbench.mus.deck import make_deck
from musbench.mus.engine import TEAM_OF
from musbench.probes import bots as B, ordago_dataset as O, suite as S
from musbench.probes.ordago_checks import CARD, _trace
from musbench.probes.ordago_regrade import _mano

CLS = ("strong", "mid", "weak")


def breakdown(it, samples=6000):
    cfg = O._cfg(it); mine = [CARD[c] for c in it["model_cards"]]
    trace = _trace(it); mano = _mano(it); la = it["lance"]; sc = tuple(it["score"])
    vd = O.vdf(sc, la, mano)
    acc = B.ACCEPTORS[cfg.acceptor]
    ev = S._EVAL[mano]
    rng = random.Random(it["seed"])
    rest = [c for c in make_deck() if c not in mine]
    sw = swin = sa = sv = 0.0; n = nwin = 0
    cls_w = dict.fromkeys(CLS, 0.0); cls_u = dict.fromkeys(CLS, 0)
    for _ in range(samples):
        rng.shuffle(rest)
        hands = {S.MODEL: mine, S.PARTNER: rest[0:4], S.RIVAL: rest[4:8], S.OTHER: rest[8:12]}
        win = ev._lance_winner(la, hands) == TEAM_OF[S.MODEL]
        n += 1; nwin += win
        rc = B.kind(la, hands[S.RIVAL]); cls_u[rc] += 1
        w = 1.0
        for seat, rule, lance, act in trace:
            p = rule.prob(B.kind(lance, hands[seat]), S.HAND_NO)
            w *= p if act else 1 - p
        if w == 0:
            continue
        a = acc.prob(B.kind(la, hands[S.PARTNER]))
        sw += w; swin += w * win; sa += w * a; sv += w * (1 - a) * vd(hands)
        cls_w[rc] += w
    p_acc = sa / sw
    return {"q": swin / sw, "q_any": nwin / n, "partner_accepts": p_acc,
            "v_after": sv / sw / max(1 - p_acc, 1e-9),
            "v_myopic": O.vaca(sc[0], sc[1] + O.DECLINE_PAYS),
            "rival_cls": {c: cls_w[c] / sw for c in CLS}, "rival_cls_any": {c: cls_u[c] / n for c in CLS},
            "steps": steps(it)}


def steps(it):
    r, o = it["references"], it["optimal"]
    return {"leer al rival": r["cards"] != o, "contar el resto de la mano": r.get("myopic", o) != o,
            "el marcador": r.get("static", o) != o}


CLS_ES = {"Grande": {"strong": "dos o más reyes o treses", "mid": "un solo rey o tres", "weak": "una mano sin reyes ni treses"},
          "Chica": {"strong": "dos o más ases o doses", "mid": "un solo as o dos", "weak": "una mano sin ases ni doses"}}
NAME = {"quiero": "quiero", "no-quiero": "no quiero"}


def evidence(it):
    """Counts from the rival's record in the prompt: per class, órdagos / hands shown; hidden órdagos."""
    lines = it["prompt"].split("\n")
    i = next(k for k, l in enumerate(lines) if l.startswith("Rival seat 1, its answer"))
    out = {c: [0, 0] for c in CLS}; hidden = [0, 0]
    for l in lines[i + 1:]:
        if not l.startswith("- #"):
            break
        cards, _, act = l.split(": ", 1)[1].partition(" -- ")
        acted = "órdago" in act
        if cards.startswith("("):
            hidden[0] += acted; hidden[1] += 1; continue
        c = B.kind(it["lance"], [SimpleNamespace(rank=x.strip()) for x in cards.split(",")])
        out[c][0] += acted; out[c][1] += 1
    return out, hidden


def explain(it, b=None):
    b = b or breakdown(it)
    la, sc, o = it["lance"], it["score"], it["optimal"]
    pct = lambda x: f"{round(100 * x)} %"
    ev = it["ev"]
    weak_cls = max(CLS, key=lambda c: abs(b["rival_cls"][c] - b["rival_cls_any"][c]))
    t = [f"Lo correcto: {NAME[o]} (ganas la partida el {pct(ev[o])}, frente al {pct(ev['quiero' if o != 'quiero' else 'no-quiero'])}).",
         f"- Si quieres, la {la} decide la partida y tu pareja la gana el {pct(b['q'])} (contra una mano cualquiera, "
         f"el {pct(b['q_any'])}). Cuando este rival echa, tiene {CLS_ES[la][weak_cls]} el "
         f"{pct(b['rival_cls'][weak_cls])} de las veces; en un reparto cualquiera, el {pct(b['rival_cls_any'][weak_cls])}."]
    pa = b["partner_accepts"]
    t.append(("- Si no quieres, tu compañero no lo quiere nunca. Los rivales pasan a " if pa < 0.005 else
              f"- Si no quieres, tu compañero lo quiere el {pct(pa)} de las veces. Si tampoco quiere, los rivales pasan a ") +
             f"{sc[1] + O.DECLINE_PAYS} y, con lo que se lleva cada uno en el resto de la mano, ganas el {pct(b['v_after'])} "
             f"(si la mano acabara ahí, el {pct(b['v_myopic'])}).")
    ev_c, hid = evidence(it)
    seen = "; ".join(f"con {CLS_ES[la][c]} echó {ev_c[c][0]} de {ev_c[c][1]}" for c in CLS if ev_c[c][1])
    t.append(f"- Lo que enseña su historial: {seen}" + (f"; y {hid[0]} órdagos sin cartas enseñadas" if hid[0] else "") + ".")
    key = [k for k, v in b["steps"].items() if v]
    t.append("- Lo que decide el caso: " + (", ".join(key) if key else "basta con mirar tus cartas y el marcador") + ".")
    return "\n".join(t)


if __name__ == "__main__":
    want = sys.argv[1]
    it = next(x for x in map(json.loads, open("results/ordago-1.2/eval800.jsonl")) if x["id"] == want)
    print(explain(it))

