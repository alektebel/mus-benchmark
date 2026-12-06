import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "publish"))
import site_stats  # noqa: E402


class ClusteredCITest(unittest.TestCase):
    def test_few_games_give_no_interval(self):
        m, pm = site_stats._ci([1, 2, 3, 4], ["a", "a", "b", "b"])
        self.assertEqual(m, 2.5)
        self.assertIsNone(pm)

    def test_correlated_games_widen_the_interval(self):
        xs, gs = [], []
        for g, v in enumerate([3, -3, 2, -2, 1, -1]):
            xs += [v] * 10           # every decision of a game moves together
            gs += [g] * 10
        _, pm = site_stats._ci(xs, gs)
        _, iid = site_stats._ci(xs, list(range(len(xs))))
        self.assertGreater(pm, 2 * iid)


if __name__ == "__main__":
    unittest.main()
