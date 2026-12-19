"""NVIDIA seat: the OpenAI-compatible API at integrate.api.nvidia.com (build.nvidia.com).

Spec form: nvidia:<model id>, e.g. nvidia:moonshotai/kimi-k3.1-pro.
Key: env `NVIDIA_KEY` (the user's ~/.bashrc), read at call time, never logged.
Free tier with a per-minute rate limit; the user approved it for the órdago runs
(2026-12-14). Same prompt, output budget, wall-clock cap, retries and no-fallback
rule as the QDivZero seat: it only changes the address and the key.
"""
from __future__ import annotations

import os

from musbench.agents.qdiv_seat import QdivAgent
from musbench.live.apifail import FatalAPIError


class NvidiaAgent(QdivAgent):
    base = os.environ.get("NVIDIA_API_BASE", "https://integrate.api.nvidia.com/v1")
    key_env = "NVIDIA_KEY"

    def __init__(self, name: str, model: str, seat: int, team: int):
        model, _, self.effort = model.partition("@")
        self.name, self.model, self.seat, self.team = name, model, seat, team
        self.provider = "nvidia"
        self.deadline = None
        self.cost_usd = 0.0          # free tier
        if not os.environ.get(self.key_env, "").strip():
            raise FatalAPIError(f"env var {self.key_env} not set for provider nvidia")
        self._init_state()
