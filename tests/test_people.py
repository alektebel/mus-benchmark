"""The live people board: a finished game reaches GET /api/people."""
import json
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

import musbench.live.server as server
import musbench.observe.trace_store as trace_store
from musbench.leaderboard import humans
from musbench.live import people
from test_humans import game as saved


class FakeDynamo:
    def __init__(self):
        self.items = []

    def put_item(self, TableName, Item):
        self.items.append(Item)

    def query(self, TableName, ExpressionAttributeValues, ExclusiveStartKey=0, **_):
        rows = [i for i in self.items if i["pk"] == ExpressionAttributeValues[":p"]]
        page = {"Items": rows[ExclusiveStartKey:ExclusiveStartKey + 1]}   # one per page
        if ExclusiveStartKey + 1 < len(rows):
            page["LastEvaluatedKey"] = ExclusiveStartKey + 1
        return page


def finished(moves=6, won=True):
    g = server.LiveGame(["human", "heuristic", "heuristic", "heuristic"], hands=1, seed=3, vaca_limit=1)
    g.specs = ["human", "nan:glm5.3-flash", "heuristic", "qdiv:unlimited:qwen/qwen4-35b"]
    g.sid, g.player_nick, g.match_status, g.hands_played = "secret-sid", "secret-nick", "finished", 2
    g.engine.vacas_a, g.engine.vacas_b = (1, 0) if won else (0, 1)
    g.events = [{"seat": 0, "kind": "envite"}] * moves + [{"seat": 0, "kind": "chat", "text": "secret-chat"}]
    return g


class PeopleBoardTest(unittest.TestCase):
    def setUp(self):
        self.db = FakeDynamo()
        for p in (mock.patch.object(trace_store, "_client", self.db),
                  mock.patch.object(trace_store, "TABLE", "t"),
                  mock.patch.object(people, "_cache", None),
                  mock.patch.object(people, "_unsaved", [])):
            p.start()
            self.addCleanup(p.stop)
        self.base = json.loads(humans.OUT.read_text())

    def test_finished_games_show_over_http(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), server.LiveHTTP)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        get = lambda: json.load(urllib.request.urlopen(  # noqa: E731
            f"http://127.0.0.1:{srv.server_port}/api/people"))
        self.assertEqual(get()["games"], self.base["games"])
        a, b = finished(), finished(won=False)
        self.assertTrue(people.record(a))
        self.assertTrue(people.record(a))          # a second save is a no-op
        self.assertTrue(people.record(b))
        out = get()
        self.assertEqual(out["games"], self.base["games"] + 2)
        self.assertEqual(out["wins"], self.base["wins"] + 1)
        self.assertEqual(out["losses"], self.base["losses"] + 1)
        self.assertNotIn("secret", json.dumps(self.db.items) + json.dumps(out))
        self.assertTrue(a.snapshot(None)["board"]["counts"])

    def test_short_game_is_refused_with_a_reason(self):
        g = finished(moves=2)
        self.assertFalse(people.record(g))
        self.assertEqual(self.db.items, [])
        self.assertEqual(g.snapshot(None)["board"], {"counts": False, "why": "the person barely played"})

    def test_run_records_the_game(self):
        g = finished()
        with mock.patch.object(g, "_run_match"), mock.patch.object(trace_store, "persist_game"):
            g.run()
        self.assertEqual(len(self.db.items), 1)

    def test_failed_save_still_counts_and_failed_read_raises(self):
        with mock.patch.object(self.db, "put_item", side_effect=RuntimeError):
            self.assertTrue(people.record(finished()))
        self.assertEqual(people.board()["games"], self.base["games"] + 1)
        people._cache = None
        with mock.patch.object(self.db, "query", side_effect=RuntimeError):
            self.assertRaises(RuntimeError, people.board)

    def test_merge_skips_games_already_in_the_baseline(self):
        old, new = dict(saved("a", ts=100), seed=1), dict(saved("b", ts=200), seed=2)
        base = humans.aggregate([old, dict(old, _ts=101)])
        self.assertEqual((base["games"], base["skipped"], base["through"]), (1, {"saved twice": 1}, 101))
        out = humans.merge(base, [humans.row(old), humans.row(new)])
        full = humans.aggregate([old, new])
        for k in ("games", "wins", "hands", "moves", "by_rival", "last"):
            self.assertEqual(out[k], full[k], k)
