"""The public people board: every finished live game, counted as it ends.

``benchmark/live_humans.json`` (built by musbench.leaderboard.humans) is the
baseline, valid up to its ``through`` timestamp. Each later game that meets the
same counting rules adds one small row under one key of the traces table, and
GET /api/people returns baseline + rows. Rows hold counts and model ids only:
no nickname, chat or session id, and no expiry. The instance role allows
PutItem and Query on that table, which is all this needs.
"""
from __future__ import annotations

import json
import logging
import threading
import time

import musbench.observe.trace_store as trace_store
from musbench.leaderboard import humans

log = logging.getLogger("mus.people")

BOARD_PK = "board#people"
CACHE_SECONDS = 30.0

_lock = threading.Lock()
_unsaved: list[dict] = []        # rows DynamoDB did not take (or no DynamoDB)
_cache: tuple[float, dict] | None = None


def as_record(game) -> dict:
    """The fields the counting rules read, from a LiveGame."""
    engine = game.engine
    return {"_sid": getattr(game, "sid", None) or "", "_ts": int(time.time()),
            "seed": game.seed, "specs": list(game.specs or []),
            "status": game.match_status,
            "vacas_a": engine.vacas_a, "vacas_b": engine.vacas_b,
            "hands_played": game.hands_played, "events": list(game.events)}


def verdict(game) -> dict:
    """Does this finished game count on the board, and if not, why."""
    ok, why = humans.counts(as_record(game))
    return {"counts": ok, "why": why}


def record(game) -> bool:
    """Add a finished game to the board, once. Never raises."""
    global _cache
    try:
        with _lock:
            if getattr(game, "_board_saved", False):
                return True
            rec = as_record(game)
            if not humans.counts(rec)[0]:
                return False
            game._board_saved = True
        row = humans.row(rec)
        if not _put(row):
            with _lock:
                _unsaved.append(row)
        with _lock:
            _cache = None
        return True
    except Exception as e:  # noqa: BLE001 -- never break the table over this
        log.warning("people board: game not recorded: %s", e)
        return False


def _put(row: dict) -> bool:
    if not trace_store.dynamo_enabled():
        return False
    try:
        trace_store._client.put_item(TableName=trace_store.TABLE, Item={
            "pk": {"S": BOARD_PK},
            "sk": {"N": str(time.time_ns() // 1000)},   # two games may end together
            "row": {"S": json.dumps(row, ensure_ascii=False)},
        })
        return True
    except Exception as e:  # noqa: BLE001
        log.warning("people board: save failed: %s", e)
        return False


def _saved_rows() -> list[dict]:
    if not trace_store.dynamo_enabled():
        return []
    rows, start = [], {}
    while True:
        page = trace_store._client.query(
            TableName=trace_store.TABLE, KeyConditionExpression="pk = :p",
            ExpressionAttributeValues={":p": {"S": BOARD_PK}}, **start)
        rows += [json.loads(i["row"]["S"]) for i in page.get("Items", [])]
        if not page.get("LastEvaluatedKey"):
            return rows
        start = {"ExclusiveStartKey": page["LastEvaluatedKey"]}


def board() -> dict:
    """Baseline + every game since. Raises if the rows cannot be read, so the
    page falls back to its published copy instead of showing a short count."""
    global _cache
    with _lock:
        if _cache and time.monotonic() - _cache[0] < CACHE_SECONDS:
            return _cache[1]
        extra = list(_unsaved)
    base = json.loads(humans.OUT.read_text(encoding="utf8"))
    out = humans.merge(base, _saved_rows() + extra)
    with _lock:
        _cache = (time.monotonic(), out)
    return out
