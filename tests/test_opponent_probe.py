import os
import subprocess
import sys
import unittest
from pathlib import Path

SRC = str(Path(__file__).resolve().parents[1] / "src")
CODE = r"""
from musbench.probes import opponent as op
from musbench.mus.deck import Card
h = lambda *r: [Card(x, "oros") for x in r]
# policies: what each bot bets with
assert op.p_bet("Grande", "tight", h("rey", "tres", "as", "dos")) == 1
assert op.p_bet("Grande", "tight", h("rey", "sota", "as", "dos")) == 0
assert op.p_bet("Grande", "trapper", h("sota", "sota", "as", "dos")) == 1
assert op.p_bet("Juego", "tight", h("rey", "sota", "caballo", "as")) == 1      # 31
assert op.p_bet("Juego", "trapper", h("rey", "sota", "caballo", "seis")) == 1  # 36
assert op.p_bet("Juego", "bluffer", h("as", "dos", "cuatro", "cinco")) == 0   # no juego
# a tight bettor holds two kings: one king almost never wins Grande
c = op.chances("Grande", ["rey", "caballo", "caballo", "cinco"], {}, samples=3000)
assert c["post_tight"] < 0.15 < 0.5 < c["post_bluffer"] < c["equity"] < c["post_trapper"], c
# Juego: the trapper's bet turns a cards-only fold into a call
s = op.deal_spot("Juego", ["rey", "sota", "caballo", "seis"], "trapper", 0)
c = op.chances("Juego", ["rey", "sota", "caballo", "seis"], s["facts"], samples=3000)
assert c["equity"] < 0.5 < c["post_trapper"], c
for lance in op.LANCES:
    for policy in op.POLICIES:
        hist = op.history(lance, policy)
        assert len(hist["past"]) == op.HISTORY and hist["bets"] >= 2
        assert all(" Play: " in line for line in hist["past"])
        ranks = ["rey", "sota", "caballo", "as"]
        s = op.deal_spot(lance, ranks, policy, 1)
        ch = op.chances(lance, ranks, s["facts"], samples=500)
        for level in op.LEVELS:
            if level == "L3W" and policy not in op.WRONG:
                continue
            p, opts = op.prompt_for(s, lance, level, hist, ch, policy)
            assert [a["action"] for _, a in opts] == ["quiero", "no-quiero"]
            assert f"Rival seat 1 called ÓRDAGO in {lance}." in p
            assert ("Play: " in p) == (level == "L1")
            assert ("Odds tool" in p) == (level in ("L2T", "L3", "L2P", "L2TX", "L3W"))
            assert ("aking into account" in p) == (level in ("L3", "L2P", "L3W"))
            assert ("cards and the declarations alone" in p) == (level in ("L2T", "L3"))
            assert ("it does NOT account" in p) == (level == "L2TX")
            assert ("Pattern: in hands 1-12" in p) == (level == "L2F")
            assert ("summary of rival seat 1" in p) == (level not in ("L0", "L1"))
            if level == "L3W":
                assert f"{ch[f'post_{op.WRONG[policy]}']:.0%} of the time" in p
            if level == "L2F":
                line = next(x for x in p.splitlines() if x.startswith("Pattern"))
                bets = sum(int(n) for n in __import__("re").findall(r"in (\d+) of the", line))
                assert bets == hist["bets"], (line, hist["bets"])
print("ok")
"""


class OpponentProbeTest(unittest.TestCase):
    def test_policies_spots_and_prompts(self):
        env = dict(os.environ, MENU_PROTOCOL="v5-vacas", PYTHONPATH=SRC)
        r = subprocess.run([sys.executable, "-c", CODE], env=env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        self.assertIn("ok", r.stdout)


if __name__ == "__main__":
    unittest.main()
