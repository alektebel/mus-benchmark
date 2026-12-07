import unittest

from musbench.leaderboard import humans


def game(sid="s", specs=("human", "nan:glm5.3-flash", "heuristic", "qdiv:unlimited:qwen/qwen4-35b"),
         status="finished", va=1, vb=0, own=6, timeouts=0, ts=1794000000):
    ev = [{"seat": "0", "kind": "envite"} for _ in range(own + timeouts)]
    ev += [{"seat": "0", "kind": "timeout"} for _ in range(timeouts)]
    return {"_sid": sid, "_ts": ts, "specs": list(specs), "status": status,
            "vacas_a": va, "vacas_b": vb, "hands_played": 4, "events": ev}


class HumansTest(unittest.TestCase):
    def test_counting_rules(self):
        gs = [game("a"), game("b", va=0, vb=1),
              game("c", status="stopped"), game("d", va=1, vb=1),
              game("e", specs=("human", "heuristic", "nan:x", "nan:y")),
              game("f", own=3), game("g", own=5, timeouts=6), game("h")]
        out = humans.aggregate(gs, exclude={"h"})
        self.assertEqual((out["games"], out["wins"], out["losses"]), (2, 1, 1))
        self.assertEqual(out["skipped"], {"not finished": 1, "no winner": 1, "a rival without LLM": 1,
                                          "the person barely played": 2, "excluded session": 1})
        self.assertEqual({r["model"] for r in out["by_rival"]}, {"glm5.3-flash", "qwen4-35b"})
        self.assertEqual(out["partner_llm"], 0)

    def test_model_id(self):
        self.assertEqual(humans.model_id("qdiv:unlimited:qwen/qwen4-35b"), "qwen4-35b")
        self.assertEqual(humans.model_id("anthropic:claude-haiku-5-5@low"), "claude-haiku-5-5")
        self.assertEqual(humans.model_id("glm5.3-flash"), "glm5.3-flash")
