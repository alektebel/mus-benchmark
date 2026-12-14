import random
import unittest

from musbench.probes import report_suite as RS


def _rows(policy, n=240, seed=0):
    """Synthetic spots: the correct answer is a threshold on equity that
    depends on the rival; the cards-only answer uses a fixed one."""
    rng = random.Random(seed)
    cut = {f"bot{k}": .2 + .12 * k for k in range(6)}
    out = []
    for i in range(n):
        rival = f"bot{i % 6}"
        e = rng.random()
        opt = "quiero" if e > cut[rival] else "no-quiero"
        co = "quiero" if e > .5 else "no-quiero"
        r = {"valid": True, "lance": ("Grande", "Chica")[i % 2], "equity": e,
             "rival": ("rival", rival, None, None, None), "optimal": opt,
             "cards_only": co, "mislead": opt != co}
        r["action"] = policy(r)
        out.append(r)
    return out


class Sensitivity(unittest.TestCase):
    def test_card_players_score_zero(self):
        for t in (.3, .5, .7):
            s = RS.sensitivity(_rows(lambda r: "quiero" if r["equity"] > t else "no-quiero"),
                               boot=40)
            self.assertAlmostEqual(s[0], 0, places=6)

    def test_oracle_and_reversed_oracle_are_both_sensitive(self):
        flip = {"quiero": "no-quiero", "no-quiero": "quiero"}
        good = _rows(lambda r: r["optimal"])
        bad = _rows(lambda r: flip[r["optimal"]])
        for rows in (good, bad):
            s = RS.sensitivity(rows, boot=40)
            self.assertGreater(s[1], .5)
        read = lambda rows: RS.balanced([r for r in rows if r["mislead"]])
        self.assertEqual(RS.diagnose(RS.sensitivity(good, boot=40), read(good)), "reads the rival")
        self.assertEqual(RS.diagnose(RS.sensitivity(bad, boot=40), read(bad)),
                         "uses the rival, wrong way")


if __name__ == "__main__":
    unittest.main()
