import unittest

from musbench.probes import bots as B
from musbench.probes import ordago_dataset as O
from musbench.probes import ordago_score as SC


class VacaValue(unittest.TestCase):
    def test_bounds_and_symmetry(self):
        self.assertAlmostEqual(O.vaca(0, 0), 0.5, places=6)
        self.assertEqual(O.vaca(40, 3), 1.0)
        self.assertEqual(O.v_decline((20, 39)), 0.0)
        self.assertAlmostEqual(O.vaca(35, 25) + O.vaca(25, 35), 1.0, places=6)
        self.assertGreater(O.v_folded((36, 36)), O.vaca(36, 36))
        self.assertLess(O.v_decline((36, 36)), O.vaca(36, 36))


class Records(unittest.TestCase):
    def test_censoring_hides_only_hands_without_showdown(self):
        rival = O.NOISY_RIVALS["n-loose"]
        rows = [r for s in range(40) for r in O.record(rival, "Grande", s)]
        hidden = [r for r in rows if r["hidden"]]
        self.assertTrue(hidden)
        self.assertTrue(all(r["act"] and r["cards"] is None for r in hidden))
        bets = [r for r in rows if r["act"]]
        self.assertTrue(0.3 < len(hidden) / len(bets) < 0.7)
        acc = O.NOISY_RESPONDERS["n-brave"]
        rows = [r for s in range(40) for r in O.record(acc, "Grande", s)]
        self.assertTrue(all(not r["act"] for r in rows if r["hidden"]))
        rows = O.record(acc, "Grande", 1, censor=False)
        self.assertFalse(any(r["hidden"] for r in rows))

    def test_readers(self):
        rule = O.NOISY_RIVALS["n-tight"]
        rows = [{"hand": 1, "cls": "strong", "act": True, "hidden": False},
                {"hand": 2, "cls": "weak", "act": False, "hidden": False}]
        st = O.stationary(rule, rows, "Grande")
        self.assertAlmostEqual(st.p["strong"], 2 / 3)
        self.assertAlmostEqual(st.p["mid"], 1 / 2)
        # the reader also weighs a change of style between the two hands
        b = O.bayes(rule, rows, "Grande")
        self.assertTrue(1 / 2 < b.p["strong"] < 2 / 3)
        self.assertAlmostEqual(b.p["mid"], 1 / 2)
        lit = O.literal(rule, rows)
        self.assertEqual(lit.p, {"strong": 1.0, "mid": 0.0, "weak": 0.0})
        # a hidden bet raises every class a little
        hb = O.bayes(rule, rows + [{"hand": 3, "cls": None, "act": True, "hidden": True}], "Grande")
        for c in B.CLASSES:
            self.assertGreater(hb.p[c], b.p[c] - 0.02)
        self.assertGreater(hb.p["mid"], b.p["mid"])


class Score(unittest.TestCase):
    def items(self):
        out = {}
        for i in range(20):
            good = "quiero" if i % 2 else "no-quiero"
            bad = "no-quiero" if i % 2 else "quiero"
            out[f"x{i}"] = {"id": f"x{i}", "block": "respond", "type": "rival",
                            "decision": "respond", "score": [0, 0] if i < 10 else [35, 25],
                            "ev": {good: 0.6, bad: 0.4}, "optimal": good,
                            "actions": ["quiero", "no-quiero"],
                            "references": {"cards": bad, "naive": good if i % 3 else bad, "literal": bad,
                                           "static": bad if i >= 10 else good,
                                           "bayes": good, "oracle": good}}
        return out

    def test_references_land_where_defined(self):
        items = self.items()
        refs = SC.references(items)
        self.assertAlmostEqual(SC.verdict(items, refs["[ref] cards"])["skill"][0], 0.0)
        self.assertAlmostEqual(SC.verdict(items, refs["[ref] oracle"])["skill"][0], 1.0)
        self.assertAlmostEqual(SC.verdict(items, refs["[ref] naive"])["reading"][0], 0.0)
        self.assertAlmostEqual(SC.verdict(items, refs["[ref] static"])["adaptation"][0], 0.0)
        # a missing answer counts as the worse option
        v = SC.verdict(items, {})
        self.assertAlmostEqual(v["skill"][0], 0.0)
        self.assertEqual(v["answered"], 0)


if __name__ == "__main__":
    unittest.main()
