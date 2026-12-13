"""Bot suite (Tier A): rules, records, exact grading, prompts, match bots."""
import os
import subprocess
import sys
import unittest

SRC = os.path.join(os.path.dirname(__file__), "..", "src")

CODE = r"""
from musbench.probes import bots as B, suite as S

# every rule is a multiple of 1/4, so a record can show it exactly
for r in B.ALL.values():
    for rr in (r, r.after) if r.after else (r,):
        assert all((4 * p) == int(4 * p) for p in rr.p.values()), r.name

# records show the rule: 4 hands per class, k = 4p act; the shifter by halves
# (v1.1 changers have their own records, suite11.record; tested below)
for name, rule in B.ALL.items():
    if name in B.CHANGERS:
        continue
    for lance in ("Grande", "Chica"):
        rows = S.record(rule, lance, 7)
        assert sorted(r["hand"] for r in rows) == list(range(1, 13))
        for cls in B.CLASSES:
            got = [r for r in rows if r["cls"] == cls]
            assert len(got) == 4 and all(B.kind(lance, r["cards"]) == cls for r in got)
            if rule.after is None:
                assert sum(r["act"] for r in got) == round(4 * rule.p[cls]), (name, cls)
            else:
                early = [r for r in got if r["hand"] < rule.shift]
                late = [r for r in got if r["hand"] >= rule.shift]
                assert sum(r["act"] for r in early) == round(2 * rule.p[cls])
                assert sum(r["act"] for r in late) == round(2 * rule.after.p[cls])

cfgs = {c.key: c for c in S.configs()}
assert len(cfgs) == len(S.configs()) == 38

# grading: coin says nothing, so the posterior is the cards-only equity;
# a partner who never accepts makes declining worth exactly V
s = S.spot(cfgs["rival|Grande|coin"], 1)
g = s["grade"]
assert abs(g["ev_quiero"] - g["equity"]) < 0.03, g
assert g["ev_noquiero"] == S.V_DECLINE
assert g["optimal"] == ("quiero" if g["ev_quiero"] > 0.5 else "no-quiero")

# the tight rival's bet means strength: the posterior is below the equity
s = S.spot(cfgs["rival|Grande|tight"], 0)
assert s["grade"]["ev_quiero"] < s["grade"]["equity"] - 0.2, s["grade"]

# same arguments, same spot; another salt, another spot
a, b = S.spot(cfgs["rival|Chica|loose"], 1), S.spot(cfgs["rival|Chica|loose"], 1)
assert a["hands"] == b["hands"] and a["grade"] == b["grade"]
c = S.spot(cfgs["rival|Chica|loose"], 1, salt="other")
assert c["hands"] != a["hands"]

# shared decision: declining hands the choice to the partner
s = S.spot(cfgs["shared|Grande|tight|cautious"], 1)
assert s["grade"]["ev_noquiero"] != S.V_DECLINE

# prompts: records present, rules never named, the true decline label
for key in ("rival|Grande|shifter", "partner|Chica|loose|honest",
            "shared|Grande|tight|cautious", "mus|Grande|coin|ciego"):
    s = S.spot(cfgs[key], 1)
    p, opts = S.prompt_for(s)
    assert "Records of these players" in p and "#12:" in p
    assert "Rival seat 1 called ÓRDAGO in" in p
    low = p.lower()
    for name in ("tight", "bluffer", "trapper", "slowplayer", "shifter", "sandbagger",
                 "cautious", "ciego", "coin", "lurker", "turncoat"):
        assert name not in low, (key, name)
    assert [a["action"] for _, a in opts] == ["quiero", "no-quiero"]
    assert "your partner (seat 0) answers next" in opts[1][0]
    if s["cfg"].opener:
        assert "Your partner (seat 0), when it spoke first" in p
    if s["cfg"].muser:
        assert "Rival seat 3, in the mus" in p and ("rival seat 3: mus" in p or "rival seat 3: no hay mus" in p)

# v1.1: segment records, pairs share cards, the change-point reader sees a change
from musbench.probes import suite11 as T
for name, rule in B.CHANGERS.items():
    rows = T.record(rule, "Grande", 3)
    assert sorted(r["hand"] for r in rows) == list(range(1, 13))
    assert all(B.kind("Grande", r["cards"]) == r["cls"] for r in rows)
a = T.record(B.ALL["turncoat"], "Chica", 5, 12, (7,))
b = T.record(B.ALL["tight"], "Chica", 5, 12, (7,))
assert [r["cards"] for r in a] == [r["cards"] for r in b]
assert [r["act"] for r in a if r["hand"] < 7] == [r["act"] for r in b if r["hand"] < 7]
flat = [{"hand": h, "cls": c, "act": c == "strong"} for h, c in
        zip(range(1, 13), ["strong", "mid", "weak"] * 4)]
moved = [dict(r, act=(r["cls"] == "weak") if r["hand"] >= 7 else r["act"]) for r in flat]
assert T.cp_estimate(B.TIGHT, flat).p["weak"] < .2
assert T.cp_estimate(B.TIGHT, moved).p["weak"] > .5 > S.estimate(B.TIGHT, moved).p["weak"] - .01

# match-tier bots
k = B.Counter()
assert k.p_bet("Grande", "mid") == 0 and k.p_call("Grande", "mid") == 0
for _ in range(3):
    k.observe_answer("Grande", folded=True)
    k.observe_bet("Grande", "weak")
assert k.folds("Grande") and k.bluffs("Grande")
assert k.p_bet("Grande", "mid") == 1 and k.p_call("Grande", "mid") == 1
assert k.p_bet("Chica", "mid") == 0                  # per lance
y = B.Bully()
assert y.p_bet("Grande", "weak") == 0
for f in (True, True, False):
    y.observe_answer(f)
assert y.pushing() and y.p_bet("Grande", "weak") == 0.6
print("ok")
"""


class BotSuiteTest(unittest.TestCase):
    def test_rules_records_grading_prompts(self):
        env = dict(os.environ, MENU_PROTOCOL="v5-vacas", PYTHONPATH=SRC)
        r = subprocess.run([sys.executable, "-c", CODE], env=env, capture_output=True,
                           text=True, timeout=900)
        self.assertEqual(r.returncode, 0, r.stderr[-3000:])
        self.assertIn("ok", r.stdout)


if __name__ == "__main__":
    unittest.main()
