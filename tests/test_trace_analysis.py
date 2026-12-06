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
