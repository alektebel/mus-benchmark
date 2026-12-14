"""v5-vacas: a match is played until a team wins N vacas (first to 2 by
default), and every prompt shows the showdown of every earlier hand."""
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path
from random import Random
from unittest import mock

from musbench.agents.core import StrictAgent
from musbench.harness import menu

ROOT = Path(__file__).resolve().parents[1]


def _fake_decide(rng, prompts):
    def decide(self, prompt, schema=None):
        n = int(re.search(r"<1-(\d+)>", prompt).group(1))
        prompts.append((self.seat, prompt))
        self.calls += 1
        return {"choice": rng.randint(1, n)}
    return decide


class EndRuleTest(unittest.TestCase):
    def test_first_team_to_n_vacas_and_ahead(self):
        self.assertFalse(menu.match_decided(1, 1, 2))
        self.assertTrue(menu.match_decided(2, 0, 2))
        self.assertTrue(menu.match_decided(1, 2, 2))
        self.assertFalse(menu.match_decided(2, 2, 2))     # both in one hand: play on
        self.assertTrue(menu.match_decided(3, 2, 2))
        self.assertFalse(menu.match_decided(5, 0, 0))     # fixed-hands matches never "end"


@mock.patch.dict(os.environ, {"NAN_API_KEY": "test"})
class V5MatchTest(unittest.TestCase):
    def setUp(self):
        for name, value in (("V4", True), ("V5", True), ("HISTORY_HANDS", 0)):
            p = mock.patch.object(menu, name, value)
            p.start()
            self.addCleanup(p.stop)

    def _play(self, seed, cap=60, prompts=None):
        prompts = [] if prompts is None else prompts
        with mock.patch.object(StrictAgent, "decide", _fake_decide(Random(seed), prompts)):
            return menu.run_menu_match(["m", "heuristic", "m", "heuristic"],
                                       hands=cap, seed=seed, vacas_to_win=2)

    def test_match_ends_exactly_when_a_team_has_two_vacas(self):
        for seed in range(3):
            r = self._play(seed)
            self.assertEqual(r["status"], "done")
            self.assertTrue(r["decided"])
            self.assertEqual(max(r["vacas_a"], r["vacas_b"]), 2)
            self.assertNotEqual(r["vacas_a"], r["vacas_b"])
            self.assertLess(r["hands_completed"], 60)
            # one hand fewer and nobody had won yet: it did not stop late
            short = self._play(seed, cap=r["hands_completed"] - 1)
            self.assertFalse(short["decided"])
            self.assertEqual(r["settings"]["vacas_to_win"], 2)

    def test_hitting_the_cap_is_not_a_decided_match(self):
        r = self._play(0, cap=2)
        self.assertEqual(r["hands_completed"], 2)
        self.assertFalse(r["decided"])

    def test_prompt_states_the_goal_and_shows_every_earlier_hand(self):
        for seed in range(1, 30):        # a match long enough to have history
            prompts = []
            r = self._play(seed, prompts=prompts)
            if r["hands_completed"] > 4:
                break
        self.assertGreater(r["hands_completed"], 4)
        last = prompts[-1][1]
        self.assertTrue(last.startswith(menu.rules_v5(2)))
        self.assertIn("first team to win 2 vacas wins it", last)
        h = int(re.search(r"Hand (\d+) of the match \(first to 2 vacas\)", last).group(1))
        self.assertEqual(h, r["hands_completed"])
        shown = re.findall(r"^- h(\d+): ", last, re.M)
        self.assertEqual([int(x) for x in shown], list(range(1, h)))   # all, not the last 3
        self.assertIn("Earlier hands of this match", last)
        # every earlier hand lists its public moves (who bet what), then the cards
        lines = re.findall(r"^- h\d+: .*$", last, re.M)
        self.assertTrue(all(re.search(r"^- h\d+: mano s\d\. Play: s\d .*\. Cards: s0 ", ln)
                            for ln in lines), lines[:2])


class ProtocolGuardTest(unittest.TestCase):
    def test_vacas_only_with_v5_and_v5_only_with_vacas(self):
        with mock.patch.object(menu, "V5", False), self.assertRaises(ValueError):
            menu.run_menu_match(["random"] * 4, hands=1, vacas_to_win=2)
        with mock.patch.object(menu, "V5", True), self.assertRaises(ValueError):
            menu.run_menu_match(["random"] * 4, hands=1, vacas_to_win=0)


class V5ResimTest(unittest.TestCase):
    def test_a_v5_match_replays_with_the_exact_prompts(self):
        # MENU_PROTOCOL is read at import: run in a fresh process
        code = """
import re, tempfile, os
from random import Random
from unittest import mock
from musbench.agents.core import StrictAgent
from musbench.harness import menu
from musbench.observe.decision_log import DecisionLog
from musbench.leaderboard import replay
from musbench.analysis.resim import resimulate
prompts = []
def decide(self, prompt, schema=None):
    n = int(re.search(r"<1-(\\d+)>", prompt).group(1)); prompts.append(prompt); self.calls += 1
    return {"choice": rng.randint(1, n)}
rng = Random(3)
path = os.path.join(tempfile.mkdtemp(), "m.jsonl")
with mock.patch.object(StrictAgent, "decide", decide), DecisionLog(path) as log:
    r = menu.run_menu_match(["m", "random", "m", "random"], hands=60, seed=3, decision_log=log)
assert r["decided"] and r["vacas_to_win"] == 2, r
seats = [{"seat": i, "team": "AB"[i % 2], "model": ("m", "random")[i % 2], "spec": ("m", "random")[i % 2], "name": "x"} for i in range(4)]
from pathlib import Path
rp = replay.build(r, replay.load_decisions(Path(path)), match_id="t", tournament="t",
                  seats=seats, commit="t", finished_at="t")
turns = resimulate(rp)
got = [t.prompt for t in turns if t.prompt]
assert got == prompts, (len(got), len(prompts))
print(r["hands_completed"], len(got))
"""
        env = dict(os.environ, MENU_PROTOCOL="v5-vacas", NAN_API_KEY="test",
                   PYTHONPATH=str(ROOT / "src"))
        env.pop("MENU_HISTORY_HANDS", None)
        env.pop("MENU_VACAS_TO_WIN", None)
        p = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env,
                           capture_output=True, text=True, timeout=300)
        self.assertEqual(p.returncode, 0, p.stderr[-1500:])


if __name__ == "__main__":
    unittest.main()
