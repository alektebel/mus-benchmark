"""QDivZero seat: OpenAI-compatible chat/completions at api.qdiv0.com.

Spec form (the model id keeps QDivZero's own route prefix):
    qdiv:unlimited:qwen/qwen4-35b      -> subscription route, no per-token cost
    (public:/subscription: routes are metered and refused on purpose)

Key: env `QDIV_key` (the user's ~/.bashrc), read at call time, never logged.

Same conditions as the Claude/Codex seats in elo-2: the shared SYSTEM prompt
from cli_seat, a generous output budget (reasoning models think before the
JSON), and an unusable reply returned as {"_error", "_raw"} so the harness
sends it back to the model like a failed tool call. Transport failures go
through apifail's retries; nothing here ever picks a move for the model.
"""
from __future__ import annotations

import os
import re
import time

import requests

import musbench.live.apifail as apifail
from musbench.agents.core import SeatBase
from musbench.live.apifail import (FatalAPIError, LLMCallFailure,
                                   RetryableAPIError, MatchTimeout)

BASE = os.environ.get("QDIV_API_BASE", "https://api.qdiv0.com/v1")
KEY_ENV = "QDIV_key"
MAX_TOKENS = int(os.environ.get("QDIV_MAX_TOKENS", "16000"))
TIMEOUT = float(os.environ.get("QDIV_TIMEOUT", "240"))
# requests' timeout bounds the wait between bytes, not the whole call: a route that
# keeps the connection open without finishing hung a run for 20+ minutes
# (2026-12-14). WALL bounds the whole response; past it the call fails and is retried.
WALL = float(os.environ.get("QDIV_WALL", "600"))
_THINK = re.compile(r"<think>.*?</think>", re.S)


class QdivAgent(SeatBase):
    is_llm = True
    base, key_env = BASE, KEY_ENV     # a subclass points them at another OpenAI-compatible API

    def __init__(self, name: str, model: str, seat: int, team: int):
        # "route@high": reasoning_effort for that route (DeepSeek V4.1 Flash is served
        # without reasoning unless asked); the full name, effort included, is what the
        # results record, so runs with and without reasoning never mix
        route, _, self.effort = model.partition("@")
        self.name, self.model, self.seat, self.team = name, route, seat, team
        self.provider = "qdiv"
        self.deadline = None
        self.cost_usd = 0.0          # subscription route: billed flat
        allowed = {m.strip() for m in os.environ.get("MUSBENCH_QDIV_ALLOW", "").split(",")
                   if m.strip()}
        if not route.startswith("unlimited:") and route not in allowed:
            # the user's rule: only the subscription's unlimited routes, never
            # pay-as-you-go (public:) or metered (subscription:) ones, except a
            # route the user approved by name (MUSBENCH_QDIV_ALLOW, one run)
            raise FatalAPIError(f"qdiv model {model!r} refused: only unlimited:* routes are allowed")
        if not os.environ.get(self.key_env, "").strip():
            raise FatalAPIError(f"env var {self.key_env} not set for provider {self.provider}")
        self._init_state()

    def decide(self, prompt: str, schema: dict | None = None) -> dict:
        from musbench.agents.cli_seat import SYSTEM, read_reply
        body = {"model": self.model, "max_tokens": MAX_TOKENS,
                "messages": [{"role": "system", "content": SYSTEM},
                             {"role": "user", "content": prompt}]}
        if schema:
            body["response_format"] = {"type": "json_schema", "json_schema":
                                       {"name": "move", "schema": schema}}
        if self.effort:
            body["reasoning_effort"] = self.effort

        def _call():
            timeout = TIMEOUT
            if self.deadline is not None:
                remaining = self.deadline - time.monotonic()
                if remaining <= 0:
                    raise MatchTimeout("match deadline reached before qdiv request")
                timeout = min(timeout, remaining)
            t0 = time.monotonic()
            r = requests.post(
                f"{self.base}/chat/completions", json=body, timeout=(15, timeout), stream=True,
                headers={"Authorization": f"Bearer {os.environ.get(self.key_env, '').strip()}",
                         "Content-Type": "application/json"})
            buf = bytearray()
            for chunk in r.iter_content(65536):
                buf += chunk
                if time.monotonic() - t0 > WALL:
                    r.close()
                    raise TimeoutError(f"no complete response in {WALL:.0f}s")
            if time.monotonic() - t0 > WALL:
                r.close()
                raise TimeoutError(f"no complete response in {WALL:.0f}s")
            r._content, r._content_consumed = bytes(buf), True
            return r
        try:
            d = apifail.call_with_retries(_call, f"{self.provider}:{self.model}",
                                          what=f"{self.name}/{self.model}",
                                          deadline=self.deadline)
        except FatalAPIError:
            self.api_errors += 1
            raise
        except (LLMCallFailure, RetryableAPIError) as e:
            self.api_errors += 1
            raise LLMCallFailure(f"{self.name}/{self.provider}:{self.model}: {e}") from e
        self.calls += 1
        u = d.get("usage") or {}
        self.tokens_in += u.get("prompt_tokens") or 0
        self.tokens_out += u.get("completion_tokens") or 0
        self.reasoning += (u.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0
        choices = d.get("choices") or [{}]
        msg = (choices[0] or {}).get("message") or {}
        raw_content = msg.get("content") or ""
        content = _THINK.sub("", raw_content).strip()
        # the reasoning the route returns beside the answer (reasoning_content,
        # or an inline <think> block): kept for the local trace, never scored
        reasoning = msg.get("reasoning_content") or msg.get("reasoning") or ""
        if not reasoning:
            reasoning = "\n".join(m.group(0)[7:-8] for m in _THINK.finditer(raw_content))
        self.last_io = {"prompt": prompt, "raw": content, "reasoning": reasoning or None}
        if not content:
            fin = (choices[0] or {}).get("finish_reason")
            return {"_error": f"the reply had no answer text (finish={fin})", "_raw": ""}
        data, err = read_reply(content)
        return data if data is not None else {"_error": err, "_raw": content[:300]}
