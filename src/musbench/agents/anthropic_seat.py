"""Anthropic Messages API seat (Claude), through the official `anthropic` SDK.

Spec forms:
    anthropic:claude-opus-5-5         -> the model's default effort
    anthropic:claude-opus-5-5@low     -> output_config.effort = "low"

Key: read at call time from the environment, never logged or written:
`ANTHROPIC_API_KEY`, then the legacy `ANTHROPIC_key`. (`QDIV_key` belongs to a
different provider and must never be sent to Anthropic.)

The system prompt is the same one the Claude Code seats pass with
--system-prompt, so an API seat and a claude-cli seat of the same model and
effort see the same text; only the transport differs. Thinking is left at the
model's default (adaptive, always on for current Claude models); depth is set
by effort.
"""
from __future__ import annotations

import os
import time

from musbench.agents.core import SeatBase
from musbench.live.apifail import FatalAPIError, LLMCallFailure, MatchTimeout

KEY_ENVS = ("ANTHROPIC_API_KEY", "ANTHROPIC_key")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
MAX_TOKENS = int(os.environ.get("ANTHROPIC_SEAT_MAX_TOKENS", "16000"))
TIMEOUT = float(os.environ.get("ANTHROPIC_SEAT_TIMEOUT", "240"))
# USD per million tokens: input, output, cache read, cache write (5 min).
PRICES = {
    "claude-fable-5-2": (8.0, 40.0, 0.20, 10.0),
    "claude-opus-5-5": (4.0, 20.0, 0.20, 5.0),
    "claude-sonnet-5-5": (2.0, 10.0, 0.10, 2.5),
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
}
DEFAULT_POOL = ("claude-haiku-5-5", "claude-sonnet-5-5")


def anthropic_api_key() -> str:
    for name in KEY_ENVS:
        v = os.environ.get(name, "").strip()
        if v:
            return v
    return ""


def _client():
    import anthropic
    return anthropic.Anthropic(api_key=anthropic_api_key(), timeout=TIMEOUT, max_retries=3)


def cost_of(model: str, usage) -> float:
    p = PRICES.get(model)
    if not p or usage is None:
        return 0.0
    g = lambda k: int(getattr(usage, k, 0) or 0)       # noqa: E731
    return (g("input_tokens") * p[0] + g("output_tokens") * p[1]
            + g("cache_read_input_tokens") * p[2]
            + g("cache_creation_input_tokens") * p[3]) / 1e6


class AnthropicAgent(SeatBase):
    """Seat backed by the Anthropic Messages API (`anthropic:claude-…[@effort]`)."""

    is_llm = True

    def __init__(self, name: str, model: str, seat: int, team: int):
        model, _, effort = model.partition("@")
        if effort and effort not in EFFORTS:
            raise ValueError(f"anthropic does not take effort {effort!r} (use one of {EFFORTS})")
        self.name, self.model, self.effort = name, model, effort or None
        self.seat, self.team = seat, team
        self.provider = "anthropic"
        self.deadline = None
        self.cost_usd = 0.0
        if not anthropic_api_key():
            raise FatalAPIError("no Anthropic key: set ANTHROPIC_API_KEY (or ANTHROPIC_key)")
        self._client = _client()
        self._init_state()

    def decide(self, prompt: str, schema: dict | None = None) -> dict:
        """One decision. Transport failures raise LLMCallFailure (the SDK
        already retried 429/5xx/connection errors). A reply that is not one
        JSON object comes back as {"_error", "_raw"} for the harness to send
        back to the model, like a failed tool call."""
        import anthropic
        from musbench.agents.cli_seat import SYSTEM, read_reply
        timeout = TIMEOUT
        if self.deadline is not None:
            remaining = self.deadline - time.monotonic()
            if remaining <= 0:
                raise MatchTimeout("match deadline reached before Anthropic request")
            timeout = min(timeout, remaining)
        output_config = {}
        if self.effort:
            output_config["effort"] = self.effort
        if schema:
            # numeric bounds are left to the harness (an out-of-range choice
            # is sent back like any unusable reply)
            props = {k: {kk: vv for kk, vv in v.items() if kk not in ("minimum", "maximum")}
                     for k, v in schema.get("properties", {}).items()}
            output_config["format"] = {"type": "json_schema", "schema": dict(schema, properties=props)}
        kw = {"output_config": output_config} if output_config else {}
        try:
            r = self._client.with_options(timeout=timeout).messages.create(
                model=self.model, max_tokens=MAX_TOKENS,
                system=SYSTEM,
                cache_control={"type": "ephemeral"},     # the rules block repeats
                messages=[{"role": "user", "content": prompt}], **kw)
        except anthropic.AuthenticationError as e:
            self.api_errors += 1
            raise FatalAPIError(f"{self.name}/{self.model}: authentication failed") from e
        except (anthropic.APIStatusError, anthropic.APIConnectionError) as e:
            self.api_errors += 1
            raise LLMCallFailure(f"{self.name}/anthropic:{self.model}: "
                                 f"{type(e).__name__}: {str(e)[:200]}") from e
        self.calls += 1
        u = r.usage
        self.tokens_in += int(u.input_tokens or 0) + int(getattr(u, "cache_read_input_tokens", 0) or 0) \
            + int(getattr(u, "cache_creation_input_tokens", 0) or 0)
        self.tokens_out += int(u.output_tokens or 0)
        self.cost_usd += cost_of(self.model, u)
        content = "\n".join(b.text for b in r.content if getattr(b, "type", "") == "text")
        self.last_io = {"prompt": prompt, "raw": content}
        if r.stop_reason == "refusal":
            return {"_error": "the model declined to answer", "_raw": content[:300]}
        if r.stop_reason == "max_tokens" and not content.strip():
            return {"_error": "the reply was cut off before any answer", "_raw": ""}
        data, err = read_reply(content)
        return data if data is not None else {"_error": err, "_raw": content[:300]}


def list_anthropic_models() -> list[str]:
    """`anthropic:<id>` specs for the default pool, when a key is set."""
    return [f"anthropic:{m}" for m in DEFAULT_POOL] if anthropic_api_key() else []
