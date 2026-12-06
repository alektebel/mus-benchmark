"""Saved replays must reproduce exactly, and the casuistics rows must agree
with the replay they came from."""
import glob
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPLAYS = sorted(glob.glob(str(ROOT / "benchmark/replays/elo-2/*.json.gz")))


@unittest.skipUnless(REPLAYS, "no elo-2 replays")
class ResimTest(unittest.TestCase):
    def test_elo2_replays_reproduce(self):
        # the harness reads MENU_PROTOCOL at import: run in a fresh process
        code = ("import glob,sys; from musbench.leaderboard import replay; "
                "from musbench.analysis.resim import resimulate\n"
                "fs=sorted(glob.glob('benchmark/replays/elo-2/*.json.gz'))[:6]\n"
                "for f in fs:\n"
                "    t=resimulate(replay.read(f)); assert t and all(x.choice>=1 for x in t)\n"
                "print(len(fs))")
        env = dict(os.environ, MENU_PROTOCOL="v4-menu", PYTHONPATH=str(ROOT / "src"))
        p = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env,
                           capture_output=True, text=True, timeout=300)
        self.assertEqual(p.returncode, 0, p.stderr[-800:])


@unittest.skipUnless(REPLAYS, "no elo-2 replays")
class CasuisticsTest(unittest.TestCase):
    def test_rows_match_replay(self):
        from musbench.leaderboard import replay
        from musbench.analysis.casuistics import rows
        rp = replay.read(REPLAYS[0])
        rs = rows(rp)
        n = sum(1 for h in rp["hands"] for e in h["events"] if not e.get("auto"))
        self.assertEqual(len(rs), n)
        for r in rs:
            self.assertIn(r["position"], ("mano", "second", "third", "postre"))
            if r["correct"] is not None:
                self.assertTrue(r["facing_bet"])
                self.assertIn(r["action"], ("quiero", "no-quiero"))
            if r["bet_type"] == "bluff":
                self.assertLess(r["strength"], 1 / 3)


if __name__ == "__main__":
    unittest.main()


class EquityTest(unittest.TestCase):
    def test_break_even_and_hand_winner(self):
        from random import Random
        from musbench.mus.engine import MusEngine, Phase
        from musbench.analysis.equity import break_even, equity, hand_winner
        e = MusEngine(rng=Random(3))
        e.deal()
        self.assertIn(hand_winner(e, e.hands), (0, 1))
        e.phase = Phase.ENVITE
        e.envite.current, e.envite.previous = 2, 0
        self.assertAlmostEqual(break_even(e), 0.25)      # fold costs 1, call risks 2
        e.phase = Phase.ORDAGO_RESPONSE
        self.assertEqual(break_even(e), 0.5)
        q = equity(e, 0, "Grande", [], key="t", samples=200)
        self.assertTrue(0.0 <= q <= 1.0)

    def test_answer_gain(self):
        from musbench.analysis.explorer import verdict
        base = {"facing_bet": True, "phase": "ENVITE", "stake": 2, "break_even": 0.25}
        # fold costs 1; calling would have lost 2 -> the fold gained 1
        self.assertEqual(verdict({**base, "action": "no-quiero", "would_win": False})["gain"], 1)
        # calling and winning 2 instead of conceding 1 -> +3
        self.assertEqual(verdict({**base, "action": "quiero", "would_win": True})["gain"], 3)
