"""The user's run rules: stop on any unclean match, cap API usage, and use
only QDivZero's unlimited routes."""
import json
import os
import tempfile
import unittest
from pathlib import Path

from musbench.leaderboard import cli
from musbench.live.apifail import FatalAPIError


class GuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        cli.GUARD.update(strict=True, out=self.tmp, budget=None, max_calls=None, stopped=None)

    def tearDown(self):
        cli.GUARD.update(strict=False, out=None, budget=None, max_calls=None, stopped=None)

    def _result(self, cost=0.0, calls=0, fallbacks=0):
        r = {"usage": {"fallbacks": fallbacks},
             "agents": [{"cost_usd": cost, "calls": calls, "fallbacks": 0}]}
        Path(self.tmp, "m.json").write_text(json.dumps(r))
        return r

    def test_clean_match_passes(self):
        self.assertIsNone(cli._guard_check("done", self._result()))

    def test_provider_error_and_no_answer_stop(self):
        for st in ("provider_error", "no_answer", "failed (rc=1)", "partial"):
            self.assertIn(st, cli._guard_check(st, self._result()))

    def test_any_fallback_stops(self):
        self.assertIn("fallback", cli._guard_check("done", self._result(fallbacks=1)))

    def test_limits_stop(self):
        cli.GUARD["budget"] = 5.0
        self.assertIn("budget", cli._guard_check("done", self._result(cost=5.2)))
        cli.GUARD.update(budget=None, max_calls=100)
        self.assertIn("cap", cli._guard_check("done", self._result(calls=100)))

    def test_not_strict_never_stops(self):
        cli.GUARD["strict"] = False
        self.assertIsNone(cli._guard_check("provider_error", self._result()))


class QdivRoutesTest(unittest.TestCase):
    def test_only_unlimited_routes(self):
        from musbench.agents.qdiv_seat import QdivAgent
        os.environ.setdefault("QDIV_key", "test")
        QdivAgent("A0", "unlimited:qwen/qwen4-35b", 0, 0)
        for m in ("public:qwen-3.8-27b", "subscription:z.ai/glm-5.3", "qwen4"):
            with self.assertRaises(FatalAPIError):
                QdivAgent("A0", m, 0, 0)


if __name__ == "__main__":
    unittest.main()
