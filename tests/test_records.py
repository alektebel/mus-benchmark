"""Record formats: MHH hand histories and musbench.decision/1 records."""
import unittest

from musbench.mus.deck import make_deck
from musbench.records import decision as D, mhh


def _replay():
    seats = [{"seat": s, "team": "AB"[s % 2], "model": f"m{s}", "spec": f"qdiv:m{s}",
              "name": f"M{s}"} for s in range(4)]
    deck = [str(c) for c in make_deck()]
    dealt = {str(s): deck[4 * s:4 * s + 4] for s in range(4)}
    ev = [
        {"turn": 1, "seat": 1, "team": 1, "phase": "MUS_REQUEST", "action": "mus", "auto": False,
         "fallback": False, "stage": "mus", "options": ["mus", "no"], "thought": "weak"},
        {"turn": 2, "seat": 2, "team": 0, "phase": "MUS_REQUEST", "action": "no", "auto": False,
         "fallback": False, "stage": "mus", "options": ["mus", "no"]},
        {"turn": 3, "seat": 1, "team": 1, "phase": "ENVITE", "stage": "Grande", "lance": "Grande",
         "action": "envido", "stake": 0, "auto": False, "fallback": False, "options": ["paso"]},
        {"turn": 4, "seat": 2, "team": 0, "phase": "ENVITE", "stage": "Grande", "lance": "Grande",
         "action": "y-yo", "stake": 2, "auto": False, "fallback": False, "facing_bet": True,
         "would_win": True, "strength": 0.8},
        {"turn": 5, "seat": 3, "team": 1, "phase": "DECLARE", "stage": "Pares", "lance": "Pares",
         "action": "tengo", "auto": True, "fallback": False},
    ]
    return {"format": "mus-replay/1", "match_id": "t-m1", "tournament": "t", "protocol": "v4-menu",
            "commit": "abc", "seats": seats,
            "hands": [{"hand": 1, "mano": 1, "dealt": dealt, "events": ev, "showdown": dealt,
                       "lances": {"Grande": 0}, "truth": {"Grande": 1}, "gain": [3, 0],
                       "points_after": [3, 0], "vacas_after": [0, 0], "locked_envites": []},
                      {"hand": 2, "mano": 2, "events": []}]}


class RecordsTest(unittest.TestCase):
    def test_card_codes_round_trip(self):
        codes = [mhh.code(str(c)) for c in make_deck()]
        self.assertEqual(len(set(codes)), 40)
        for c in make_deck():
            self.assertEqual(mhh.uncode(mhh.code(str(c))), str(c))
        self.assertEqual(mhh.code("rey de oros"), "Ro")
        self.assertEqual(mhh.code("as de espadas"), "1e")

    def test_mhh_from_replay(self):
        hands = mhh.from_replay(_replay())
        self.assertEqual(len(hands), 1)                # the unfinished hand is left out
        h = hands[0]
        self.assertEqual(mhh.validate(h), [])
        self.assertEqual(h["actions"], ["s1 mus", "s2 no", "s1 Grande envido 2",
                                        "s2 Grande y-yo 4", "s3 Pares tengo"])
        self.assertEqual(h["lances"], {"Grande": "A"})
        self.assertEqual(h["truth"], {"Grande": "B"})
        self.assertEqual(h["variant"]["la_real"], True)
        self.assertEqual(h["score_before"], {"piedras": [0, 0], "vacas": [0, 0]})
        bad = dict(h, dealt={**h["dealt"], "0": h["dealt"]["1"]})
        self.assertIn("dealt: a card twice", mhh.validate(bad))

    def test_decisions_from_replay(self):
        recs = D.from_replay(_replay())
        self.assertEqual(len(recs), 4)                 # the automatic declaration is not a decision
        for r in recs:
            self.assertEqual(D.validate(r), [])
            self.assertEqual(r["attributes"]["gen_ai.provider.name"], "qdivzero")
        r = recs[3]
        self.assertEqual(r["grading"], {"would_win": True, "strength": 0.8})
        self.assertEqual(r["situation"]["lance"], "Grande")
        self.assertIsNone(r["input"]["prompt"])

    def test_probe_row_grading(self):
        row = {"key": "m|Grande|x|tight|0|L2", "model": "unlimited:qwen/q", "lance": "Grande",
               "ranks": ["rey"], "prompt": "p", "options": ["a", "b"], "action": "quiero",
               "valid": True, "posterior": 0.2, "equity": 0.7, "level": "L2",
               "policy": "tight", "rep": 0}
        r = D.from_probe_row(row, "grid")
        self.assertEqual(D.validate(r), [])
        g = r["grading"]
        self.assertEqual(g["optimal"], "no-quiero")
        self.assertAlmostEqual(g["regret"], 0.3)
        self.assertEqual(g["ev"], {"quiero": 0.2, "no-quiero": 0.5})
        row["action"], row["valid"] = None, False
        self.assertIsNone(D.from_probe_row(row, "grid")["grading"]["regret"])

    def test_validate_catches(self):
        r = D.record(id="x", kind="suite", run="r", protocol=None, model="m", seat=2,
                     situation={}, prompt=None, options=[], action=None, valid=True)
        self.assertIn("valid without action", D.validate(r))


if __name__ == "__main__":
    unittest.main()
