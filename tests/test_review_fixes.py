"""Fixes after the external review of the órdago benchmark: the rival's
classes given the model's cards, a Bayesian reader that sees only the
record, and the unmodified reward as the primary v2 metric."""
import math
import unittest

from musbench.mus.deck import make_deck
from musbench.probes import arms_race as A
from musbench.probes import bots as B
from musbench.probes import ordago_dataset as O
from musbench.probes import suite11 as T


class ConditionalClasses(unittest.TestCase):
    def test_four_kings(self):
        deck = make_deck()
        mine = tuple([c for c in deck if c.rank in B.KINGS][:4])
        p = A.cond_class("Grande", mine)
        self.assertAlmostEqual(p["weak"], math.comb(32, 4) / math.comb(36, 4))
        self.assertAlmostEqual(p["weak"], 0.6105, places=4)
        self.assertAlmostEqual(O.class_prior("Grande")["weak"], 0.3935, places=4)
        self.assertAlmostEqual(sum(p.values()), 1.0)
        # the same cards say nothing special about Chica's small cards beyond leaving 36
        q = A.cond_class("Chica", mine)
        self.assertAlmostEqual(q["weak"], math.comb(28, 4) / math.comb(36, 4))

    def test_matches_enumeration(self):
        from itertools import combinations
        deck = make_deck()
        mine = tuple(deck[i] for i in (0, 9, 11, 25))
        rest = [c for c in deck if c not in mine]
        n = {k: 0 for k in B.CLASSES}
        for hand in combinations(rest, 4):
            n[B.kind("Grande", hand)] += 1
        tot = sum(n.values())
        p = A.cond_class("Grande", mine)
        for k in B.CLASSES:
            self.assertAlmostEqual(p[k], n[k] / tot)

    def test_joint_has_the_prior_as_marginals(self):
        J = A.class_joint("Grande")
        pri = O.class_prior("Grande")
        for m in B.CLASSES:
            self.assertAlmostEqual(sum(J[m].values()), pri[m])
            self.assertAlmostEqual(sum(J[k][m] for k in B.CLASSES), pri[m])
        # one deck: two strong hands at once are rarer than independent draws
        self.assertLess(J["strong"]["strong"], pri["strong"] ** 2)

    def test_ev_quiero_uses_the_conditional_classes(self):
        W = {"strong": 0.1, "mid": 0.5, "weak": 0.9}
        p = {"strong": 1.0, "mid": 1.0, "weak": 1.0}
        deck = make_deck()
        mine = tuple([c for c in deck if c.rank in B.KINGS][:4])
        pi = A.cond_class("Grande", mine)
        self.assertAlmostEqual(A.ev_quiero(W, p, "Grande", pi), sum(pi[k] * W[k] for k in W))
        self.assertGreater(A.ev_quiero(W, p, "Grande", pi), A.ev_quiero(W, p, "Grande"))


class ReaderSeesOnlyTheRecord(unittest.TestCase):
    def rows(self):
        rows = O.record(O.NOISY_RIVALS["n-bluffer"], "Grande", 5)
        self.assertTrue(any(r["hidden"] for r in rows))
        return rows

    def test_same_rows_same_estimate_whatever_the_hidden_rule(self):
        rows = self.rows()
        flat = B.TIGHT                         # never changes
        changer = B.TURNCOAT5                  # changes at hand 5
        self.assertFalse(flat.cuts(12))
        self.assertTrue(changer.cuts(12))
        a = O.bayes(flat, rows, "Grande", seed=1).p
        b = O.bayes(changer, rows, "Grande", seed=2).p
        self.assertEqual(a, b)
        shown = T.record(B.TURNCOAT, "Chica", 3)
        self.assertEqual(O.bayes(B.TIGHT, shown, "Chica").p, O.bayes(B.TURNCOAT, shown, "Chica").p)
        # the 1.2 reader did depend on it
        self.assertNotEqual(O.bayes_v12(B.TIGHT, shown, "Chica").p,
                            O.bayes_v12(B.TURNCOAT, shown, "Chica").p)

    def test_is_the_change_point_mixture_when_all_cards_show(self):
        rows = T.record(B.TURNCOAT5, "Grande", 7)
        a, b = O.bayes(B.TURNCOAT5, rows, "Grande").p, T.cp_estimate(B.TURNCOAT5, rows).p
        for c in B.CLASSES:
            self.assertAlmostEqual(a[c], b[c])

    def test_hidden_rows_exact(self):
        pri = O.class_prior("Grande")
        # nothing shown, one hidden bet: E[p_c * sum pi p] / E[sum pi p], uniform p
        rows = [{"hand": 1, "cards": None, "cls": None, "act": True, "hidden": True}]
        ll, p = O._segment(rows, pri)
        self.assertAlmostEqual(ll, math.log(0.5))
        for c in B.CLASSES:
            self.assertAlmostEqual(p[c], (pri[c] / 3 + (1 - pri[c]) / 4) / 0.5)
        # with no change allowed it is the stationary reader (sampled in 1.2)
        rows = self.rows()
        exact = O.bayes(B.TIGHT, rows, "Grande", p_change=0.0).p
        mc = O.stationary(B.TIGHT, rows, "Grande", draws=40000).p
        for c in B.CLASSES:
            self.assertAlmostEqual(exact[c], mc[c], delta=0.01)

    def test_pooled_ignores_changes(self):
        rows = T.record(B.TURNCOAT5, "Grande", 7)
        self.assertEqual(O.pooled(B.TURNCOAT5, rows, "Grande").p, O.pooled(B.TIGHT, rows, "Grande").p)


def _ep(adv_raw, adv_neutral, loss_all, loss, loss_n, look_n=0, look_ok=0):
    return {"valid": True, "decisions": A.DECISIONS, "adv_raw": adv_raw, "adv_neutral": adv_neutral,
            "adv": adv_raw, "accept_rate": 0.5, "look_n": look_n, "look_ok": look_ok,
            "loss": loss, "loss_n": loss_n, "loss_all": loss_all, "low_margin": 0}


class ScoreMetrics(unittest.TestCase):
    def setUp(self):
        self.by_id = {"L1-Grande-0-0-0": {"level": "L1"}, "L1-Grande-36-36-0": {"level": "L1"}}
        e1, e2 = self.by_id
        self.res = {
            "cards": {e1: _ep(0.0, 0.0, 0.3, 0.3, 30), e2: _ep(-1.0, -0.5, 1.5, 1.0, 20, 10, 5)},
            "planner": {e1: _ep(0.5, 0.5, 0.0, 0.0, 30), e2: _ep(0.5, 0.5, 0.3, 0.3, 20, 10, 10)},
            # the model threw away 0.9 on lookahead decisions of e2: raw sees it, neutral does not
            "m": {e1: _ep(0.25, 0.25, 0.15, 0.15, 30), e2: _ep(-1.0, -0.1, 1.5, 0.6, 20, 10, 2)},
            "half": {e1: _ep(0.25, 0.25, 0.15, 0.15, 30)},          # did not finish e2
        }

    def test_score4_raw_and_neutral(self):
        ids = list(self.by_id)
        self.assertAlmostEqual(A.score4(self.res, "m", ids), (-0.75 + 1.0) / (1.0 + 1.0))
        self.assertAlmostEqual(A.score4(self.res, "m", ids, "adv_neutral"), (0.15 + 0.5) / (1.0 + 0.5))
        self.assertAlmostEqual(A.score4(self.res, "cards", ids), 0.0)
        self.assertAlmostEqual(A.score4(self.res, "planner", ids), 1.0)

    def test_metrics(self):
        m = A.metrics(self.res, "m", self.by_id, boot=50)
        self.assertEqual(m["eps"], 2)
        self.assertEqual(m["completion"], 1.0)
        self.assertAlmostEqual(m["score4"], 0.125)
        self.assertAlmostEqual(m["pts_lost"], 100 * 1.65 / 60)            # every decision
        self.assertAlmostEqual(m["pts_lost_neutral"], 100 * 0.75 / 50)    # counted ones only
        self.assertAlmostEqual(m["pts_lost_36-36"], 100 * 1.5 / 30)
        self.assertAlmostEqual(m["lookahead"], 0.2)
        h = A.metrics(self.res, "half", self.by_id, boot=50)
        self.assertEqual((h["eps"], h["completion"]), (1, 0.5))

    def test_paired_on_common_episodes(self):
        p = A.paired(self.res, "m", "half", boot=50)
        self.assertEqual(p["eps"], 1)
        self.assertAlmostEqual(p["diff"], 0.0)
        q = A.paired(self.res, "m", "planner", boot=50)
        self.assertAlmostEqual(q["diff"], 100 * (1.65 - 0.3) / 60)


class Episode(unittest.TestCase):
    """A real (short-sampled) episode: the two scorings of the same answers."""

    def test_raw_and_neutral_and_the_rival(self):
        ep = next(e for e in A.episodes() if e["id"] == "L1-Chica-36-36-0")
        acts = ["quiero", "no-quiero"] * 15
        seen = {}
        for legacy in (False, True):
            g = A.play(ep, lambda ctx: None, acts, legacy=legacy, samples=300)
            rows = []
            try:
                while True:
                    ctx, a = next(g)
                    rows.append((ctx, a))
            except StopIteration as e:
                seen[legacy] = (rows, e.value)
        new, s = seen[False]
        old, so = seen[True]
        # the same answers meet the same hands and the same rival under both gradings
        self.assertEqual([(c["hand"], c["p"], c["rival_class"]) for c, _ in new],
                         [(c["hand"], c["p"], c["rival_class"]) for c, _ in old])
        self.assertTrue(any(abs(c["ev_q"] - d["ev_q"]) > 1e-6 for (c, _), (d, _) in zip(new, old)))
        # raw: the value of the answer given, on every decision
        got = [c["ev_q"] if a == "quiero" else c["vd"] for c, a in new]
        best = [max(c["ev_q"], c["vd"]) for c, _ in new]
        self.assertAlmostEqual(s["adv_raw"], sum(got) - 0.5 * len(got))
        self.assertAlmostEqual(s["loss_all"], sum(best) - sum(got))
        self.assertEqual(s["loss_n"] + s["look_n"], A.DECISIONS)
        # neutral credits the best value on the lookahead decisions and drops their loss
        self.assertAlmostEqual(s["adv_neutral"] - s["adv_raw"], s["loss_all"] - s["loss"])
        self.assertGreaterEqual(s["loss_all"], s["loss"])
        for c, _ in new:
            self.assertGreater(c["se"], 0)
            self.assertAlmostEqual(sum(c["pi"].values()), 1.0)
            self.assertEqual(c["pi"], A.cond_class("Chica", tuple(c["hands"][A.S.MODEL])))
        for c, _ in old:
            self.assertEqual(c["pi"], O.class_prior("Chica"))


if __name__ == "__main__":
    unittest.main()
