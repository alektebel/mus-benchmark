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
_THINK = re.compile(r"<think>.*?</think>", re.S)


class QdivAgent(SeatBase):
    is_llm = True

    def __init__(self, name: str, model: str, seat: int, team: int):
        self.name, self.model, self.seat, self.team = name, model, seat, team
        self.provider = "qdiv"
        self.deadline = None
        self.cost_usd = 0.0          # subscription route: billed flat
        allowed = {m.strip() for m in os.environ.get("MUSBENCH_QDIV_ALLOW", "").split(",")
                   if m.strip()}
        if not model.startswith("unlimited:") and model not in allowed:
            # the user's rule: only the subscription's unlimited routes, never
            # pay-as-you-go (public:) or metered (subscription:) ones, except a
            # route the user approved by name (MUSBENCH_QDIV_ALLOW, one run)
            raise FatalAPIError(f"qdiv model {model!r} refused: only unlimited:* routes are allowed")
        if not os.environ.get(KEY_ENV, "").strip():
            raise FatalAPIError(f"env var {KEY_ENV} not set for provider qdiv")
        self._init_state()

    def decide(self, prompt: str, schema: dict | None = None) -> dict:
        from musbench.agents.cli_seat import SYSTEM, read_reply
        body = {"model": self.model, "max_tokens": MAX_TOKENS,
                "messages": [{"role": "system", "content": SYSTEM},
                             {"role": "user", "content": prompt}]}
        if schema:
            body["response_format"] = {"type": "json_schema", "json_schema":
                                       {"name": "move", "schema": schema}}

        def _call():
            timeout = TIMEOUT
            if self.deadline is not None:
                remaining = self.deadline - time.monotonic()
                if remaining <= 0:
                    raise MatchTimeout("match deadline reached before qdiv request")
                timeout = min(timeout, remaining)
            return requests.post(
                f"{BASE}/chat/completions", json=body, timeout=timeout,
                headers={"Authorization": f"Bearer {os.environ.get(KEY_ENV, '').strip()}",
                         "Content-Type": "application/json"})
        try:
            d = apifail.call_with_retries(_call, f"qdiv:{self.model}",
                                          what=f"{self.name}/{self.model}",
                                          deadline=self.deadline)
        except FatalAPIError:
            self.api_errors += 1
            raise
        except (LLMCallFailure, RetryableAPIError) as e:
            self.api_errors += 1
            raise LLMCallFailure(f"{self.name}/qdiv:{self.model}: {e}") from e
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
