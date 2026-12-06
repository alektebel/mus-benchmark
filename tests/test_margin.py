import unittest

from musbench.leaderboard import margin


def hand(gain, pts, vacas, truth):
    return {"gain": gain, "points_after": pts, "vacas_after": vacas, "truth": truth}


class MarginTest(unittest.TestCase):
    def test_ordago_hand_capped_at_what_was_needed(self):
        rp = {"hands": [hand([2, 6], [36, 33], [0, 0], {"Grande": 0}),
                        hand([44, 2], [0, 0], [1, 0], {"Juego": 0, "Pares": 1})]}
        rows = margin.hand_rows(rp)
        self.assertEqual(rows[0], (-4, 1.0))
        self.assertEqual(rows[1], (4 - 2, 0.0))      # 40 - 36 = 4, not 44

    def test_fit_recovers_order(self):
        obs = [{"game": g, "x": "a", "y": "b", "y_val": 4.0 + (g % 3 - 1), "luck": 0.0}
               for g in range(12)]
        res = margin.rate(obs, n_boot=50)
        self.assertEqual(res["rows"][0]["model"], "a")
        self.assertGreater(res["rows"][0]["s"], 0)


if __name__ == "__main__":
    unittest.main()
