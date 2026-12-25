"""Live mus table: play against LLM seats in your browser, senas included.

Same strict, turn-gated engine and kernel sena bus as the benchmark
(`mus_engine.py`, `virtual_kernel.py`), plus HUMAN seats driven over HTTP:

  * one game thread owns the engine; decisions stay sequential (one API call
    per LLM decision, baseline policies act offline, humans act from the UI);
  * humans gesture like at a real table: pick a reglamentaria sena at any
    time -- it is addressed to your partner and reaches them at their NEXT
    decision window unless the TTL expires first (batched kernel delivery);
  * senas are partner-directed and private: only sender and addressee see
    WHICH gesture was made; everyone else only learns THAT one was made;
  * opponents' hands and every seat's private thoughts are revealed only when
    a hand ends (post-hand review), never during play;
  * the engine stays the sole authority on legality: false declarations are
    rejected, envites follow the named-bet protocol, ordago compares the
    whole game, vaca = 40 piedras. Nothing about the outcome is forced.

CLI:
  python live_server.py --port 8123 \
      --seats human,glm5.3-flash,deepseek-v4-flash,heuristic --hands 12
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import queue
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from random import Random
from urllib.parse import parse_qs, urlparse

from musbench.mus.engine import MusEngine, Phase, IllegalAction, TEAM_OF, LANCE_NAMES
from musbench.agents.groupchat import Channels
from musbench.agents.prompt_builder import (build_prompt, build_preplan_prompt,
                                            build_mus_snap_prompt,
                                            redact_card_talk)
from musbench.agents.core import _make_agent, _default_legal, SeatBase
from musbench.agents.baselines import HeuristicPolicy
from musbench.mus.senas import SENAS, is_valid_sena, sena_truthful
import musbench.observe.trace_store as trace_store
from musbench.live import people
import musbench.observe.signal_bus as signal_bus
from musbench.observe.signal_bus import SignalBus
from musbench.observe.signal_manager import (SignalManager, partner_of, silent_policy,
                            DEFAULT_TTL)
from musbench.harness.kernel import Kernel
from musbench.live.apifail import (LLMCallFailure, FatalAPIError, MatchTimeout,
                     TurnLimitExceeded, MAX_TURNS_PER_HAND)
from musbench.analysis.results import aggregate_results
from musbench.live.ui import INDEX_HTML

# seconds between hands when a human is seated (the page shows the reveal);
# 0 in tests, set from MUS_HAND_PAUSE (default 4.5) by main()
HAND_PAUSE = 0.0
# least seconds a non-human move takes when a human is seated, so each move
# reaches the page on its own and can be followed; a slower model is not
# delayed further. 0 in tests, set from MUS_MOVE_PAUSE (default 1.6) and
# MUS_AUTO_PAUSE (forced declarations and mus calls, default 0.8) by main()
MOVE_PAUSE = 0.0
AUTO_PAUSE = 0.0

MAX_REJECT_RETRIES = int(os.environ.get("MAX_REJECT_RETRIES", "4"))
HUMAN_TURN_TIMEOUT = float(os.environ.get("HUMAN_TURN_TIMEOUT", "45"))
# How long an LLM turn will wait for an idle-time preplan before deciding cold.
PREPLAN_WAIT = float(os.environ.get("MUS_PREPLAN_WAIT", "8"))
PREPLAN_ENABLED = os.environ.get("MUS_PREPLAN", "1").strip().lower() \
    in ("1", "true", "yes")
# Discard stays local (fast). Mus/no is decided by the LLM with a snap prompt.
AUTO_MUS_DRAW = os.environ.get("MUS_AUTO_MUS_DRAW", "1").strip().lower() \
    in ("1", "true", "yes")
# Legacy alias: if set, forces both request+draw auto (benchmarks / offline).
AUTO_MUS = os.environ.get("MUS_AUTO_MUS", "0").strip().lower() \
    in ("1", "true", "yes")
LIVE_MUS_CUT = float(os.environ.get("MUS_LIVE_MUS_CUT", "0.58"))
LIVE_MUS_BLUFF = float(os.environ.get("MUS_LIVE_MUS_BLUFF", "0.20"))
# Hard ceiling for a mus/no API call so a hung model cannot stall the table.
MUS_SNAP_TIMEOUT = float(os.environ.get("MUS_SNAP_TIMEOUT", "25"))
RESULTS_DIR = os.environ.get("MUS_RESULTS_DIR", "results")
CARDS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "..", "..", "..", "assets", "cards")
CARD_FILE_RE = re.compile(r"^card_(?:back|[a-z]+_\d{2})\.svg$")
ALLOW_SEÑA_BLUFFS = os.environ.get("ALLOW_SEÑA_BLUFFS", "1").strip().lower() \
    in ("1", "true", "yes")


class HumanSeat(SeatBase):
    """A seat played from the browser; actions arrive on an inbox queue."""

    is_llm = False

    def __init__(self, name: str, seat: int, team: int):
        self.name, self.seat, self.team = name, seat, team
        self.model = "human"
        self.token = secrets.token_urlsafe(16)
        self.inbox: queue.Queue = queue.Queue()
        self.invalid_policies = 0
        self._init_state()

    def decide(self, prompt: str) -> dict:  # pragma: no cover - parity only
        raise NotImplementedError


def _make_agent_or_human(spec: str, seat: int, seed: int = 0):
    if str(spec).strip().lower() == "human":
        return HumanSeat(f"Humano{seat + 1}", seat, TEAM_OF[seat])
    return _make_agent(spec, seat, TEAM_OF[seat], seed)


class LiveGame:
    """One match on one engine, kernel sena layer, human seats allowed."""

    def __init__(self, specs: list[str], hands: int = 12, seed: int = 0,
                 vaca_limit: int = 0, lineup: list[str] | None = None):
        if len(specs) != 4 or any(not s for s in specs):
            raise ValueError("exactly four non-empty seat specs are required")
        self.specs = list(specs)
        # Advertised models for the chairs (may differ from specs when the
        # public table has to deal offline heuristics under load).
        self.lineup = list(lineup) if lineup is not None else list(specs)
        self.hands = hands
        self.seed = seed
        self.vaca_limit = vaca_limit
        self.sid: str | None = None
        self.player_nick: str | None = None
        self.io_log: list[dict] = []
        # Every accepted action (human / LLM / heuristic), for full-play traces.
        self.play_log: list[dict] = []
        self._trace_saved = False
        self.engine = MusEngine(rng=Random(seed))
        self.agents = [_make_agent_or_human(s, i, seed)
                       for i, s in enumerate(specs)]
        self.human_agents = [a for a in self.agents
                             if isinstance(a, HumanSeat)]
        self.tokens = {a.token: a.seat for a in self.human_agents}
        self.procs = [SignalManager(seat=a.seat, policy=silent_policy(),
                                    allow_bluffs=ALLOW_SEÑA_BLUFFS)
                      for a in self.agents]
        self.ch = Channels()
        self.bus = SignalBus(rng=Random(f"{seed}:signals"),
                             intercept_prob=signal_bus.INTERCEPT_PROB)
        self.kernel = Kernel(rng=Random(seed + 1))
        self._mus_rng = Random(f"{seed}:mus-bluff")
        self.version = 0
        self.events: list[dict] = []
        self._event_seq = 0
        self.history: list[dict] = []
        self.reveal: dict | None = None
        self.pending_human: dict | None = None
        self.match_status = "running"
        self.error: str | None = None
        self.stats = {"turns": 0, "llm_turns": 0, "fallbacks": 0,
                      "mus_bluff_cuts": 0}
        self.thinking_seat: int | None = None
        # wall-clock turn clock for the seat currently deciding (human or LLM)
        self.turn_seat: int | None = None
        self.turn_timeout: float | None = None
        self.turn_deadline: float | None = None  # time.time() seconds
        self.stopped = threading.Event()
        self.thread: threading.Thread | None = None
        self.hands_played = 0
        self.last_delivered: list = []
        self.human_error: dict[int, str] = {}
        # Idle-time strategy drafts: seat -> threading state
        self._preplan_lock = threading.Lock()
        self._preplan_inflight: set[int] = set()
        # Serialize API calls per seat (preplan thread vs live turn).
        self._decide_locks = [threading.Lock() for _ in range(4)]

    def _begin_turn_clock(self, seat: int, timeout: float) -> None:
        self.turn_seat = seat
        self.turn_timeout = float(timeout)
        self.turn_deadline = time.time() + float(timeout)
        self.touch()

    def _end_turn_clock(self) -> None:
        if self.turn_seat is None and self.turn_deadline is None:
            return
        self.turn_seat = None
        self.turn_timeout = None
        self.turn_deadline = None
        self.touch()

    # ------------- versioning & event feed -------------
    def touch(self):
        self.version += 1

    def _event(self, kind: str, text: str, seat: int | None = None,
               to_seat: int | None = None, gesture: str | None = None,
               **extra):
        self._event_seq += 1
        ev = {"i": self._event_seq, "hand": self.hands_played,
              "kind": kind, "text": text, "seat": seat,
              "to_seat": to_seat, "gesture": gesture,
              "t": round(self.kernel.now, 2)}
        ev.update(extra)
        self.events.append(ev)
        if len(self.events) > 600:
            self.events = self.events[-400:]

    # ------------- sena publishing -------------
    def _publish_sena(self, from_seat: int, gesture: str, hand) -> bool:
        """One-shot gesture at the current virtual time, partner-directed."""
        gesture = str(gesture).strip().lower()
        if not is_valid_sena(gesture):
            return False
        agent = self.agents[from_seat]
        truthful = sena_truthful(gesture, hand, self.engine)
        agent.senas_log.append((gesture, truthful))
        if not truthful and not ALLOW_SEÑA_BLUFFS:
            agent.invalid_signals += 1
            self._event("sena_rejected",
                        "seña falsa rechazada: no encaja con tu mano",
                        seat=from_seat)
            self.touch()
            return False
        if not truthful:
            agent.bluffs += 1
        meaning = SENAS.get(gesture, ("?",))[0]
        if self.bus.gesture_live(from_seat, gesture, self.kernel.now):
            self._event("sena_note",
                        "tu compañero ya tiene esa seña en curso",
                        seat=from_seat, gesture=gesture, meaning=meaning)
            return True
        self.procs[from_seat].published += 1
        self.bus.publish(from_seat, partner_of(from_seat), gesture,
                         self.kernel.now, DEFAULT_TTL, truthful)
        self._event("sena", "hizo una seña para su compañero", seat=from_seat,
                    to_seat=partner_of(from_seat), gesture=gesture,
                    meaning=meaning, truthful=truthful)
        self.touch()
        return True

    # ------------- accepted-action side effects -------------
    def _emit(self, agent, action: dict, hand) -> None:
        # Full-play audit trail (every accepted action, any seat).
        try:
            self.play_log.append({
                "t": round(self.kernel.now, 2),
                "hand": self.hands_played,
                "phase": self.engine.phase.name,
                "lance": (LANCE_NAMES[self.engine.lance_index]
                          if isinstance(self.engine.lance_index, int)
                          and 0 <= self.engine.lance_index < len(LANCE_NAMES)
                          else None),
                "seat": agent.seat,
                "name": agent.name,
                "model": getattr(agent, "model", None),
                "action": {k: v for k, v in (action or {}).items()
                           if k not in ("thought", "signal_policy")},
                "hand_cards": [str(c) for c in (hand or [])],
            })
            if len(self.play_log) > 1200:
                self.play_log = self.play_log[-800:]
        except Exception:  # noqa: BLE001 -- tracing must never break play
            pass
        msg = action.get("message")
        if isinstance(msg, str) and msg.strip():
            original = " ".join(msg.split()[:20])[:120]
            clean = redact_card_talk(original)
            if clean != original:
                agent.redactions += 1
                self._event("chat_redacted",
                            f"{agent.name}: (mensaje con cartas, censurado)",
                            seat=agent.seat)
            self.ch.say_public(agent.seat, agent.name, clean)
            self._event("chat", f"{agent.name}: \"{clean}\"", seat=agent.seat)
        thought = action.get("thought")
        if isinstance(thought, str) and thought.strip():
            thought = thought.strip()
            agent.thoughts.append(thought)
            agent.last_thought = thought
            self._event("thought", f"{agent.name}: {thought}", seat=agent.seat,
                        thought=thought)
        pol = action.get("signal_policy")
        if isinstance(pol, dict):
            if self.procs[agent.seat].install_policy(pol):
                self._event("policy", f"{agent.name} declaró política de "
                                      f"señas ({len(pol.get('rules', []))} reglas)",
                            seat=agent.seat)
            else:
                self._event("policy", f"{agent.name}: política de señas "
                                      f"inválida (rechazada)", seat=agent.seat)
        sig = action.get("signal")
        if isinstance(sig, dict):
            sig = sig.get("text") or sig.get("gesture")
        if isinstance(sig, str) and sig.strip():
            if not self._publish_sena(agent.seat, sig, hand):
                agent.invalid_signals += 1

    # ------------- game narration (feed) -------------
    ENVITE_ACTS = ("envido", "y-yo", "reenvido", "quiero", "no-quiero",
                   "paso", "ordago")

    def _narrate(self, agent, action: dict) -> None:
        """Emit human-readable game events after an accepted engine action."""
        eng = self.engine
        name = (action or {}).get("action")
        seat = agent.seat
        if name in ("tengo", "no-tengo"):
            lance = ""
            if eng.phase in (Phase.ENVITE, Phase.DECLARE):
                lance = f" en {LANCE_NAMES[eng.lance_index]}"
            self._event("declare",
                        f"{agent.name} declara "
                        f"{'tengo' if name == 'tengo' else 'no tengo'}{lance}",
                        seat=seat, action=name)
        elif name in self.ENVITE_ACTS:
            e = eng.envite
            if name == "envido":
                txt = f"{agent.name} envida 2"
            elif name == "y-yo":
                txt = f"{agent.name} sube: ¡y yo! (+2)"
            elif name == "reenvido":
                txt = f"{agent.name} reenvida (dobla)"
            elif name == "quiero":
                amt = (eng.locked_envites[-1][1] if eng.locked_envites
                       else e.current)
                txt = (f"{agent.name} quiere ({amt})" if amt
                       else f"{agent.name} quiere el órdago")
            elif name == "no-quiero":
                if eng.phase == Phase.ORDAGO_RESPONSE:
                    txt = (f"{agent.name} no quiere el órdago "
                           f"(falta el otro rival)")
                else:
                    txt = f"{agent.name} no quiere"
            elif name == "ordago":
                txt = f"{agent.name} ¡órdago!"
            else:
                txt = f"{agent.name} pasa"
            self._event("envite", txt, seat=seat, action=name)
        elif name in ("mus", "no"):
            self._event("mus",
                        f"{agent.name} {'pide mus' if name == 'mus' else 'corta: no hay mus'}",
                        seat=seat, action=name)
        elif name == "perete":
            left = (seat + 1) % 4
            cards = [str(c) for c in (eng.hands.get(seat) or [])]
            # Event carries the NEW hand; animation uses tossed ranks from text.
            self._event("perete",
                        f"{agent.name} ¡perete! · 4·5·6·7 a la izquierda "
                        f"({self.agents[left].name})",
                        seat=seat, action="perete", to_seat=left,
                        cards=["cuatro", "cinco", "seis", "siete"])
        elif name == "discard":
            cards = action.get("cards") or []
            n = len(cards)
            self._event("discard",
                        f"{agent.name} descarta {n} carta{'s' if n != 1 else ''} al mus",
                        seat=seat, action="discard", n=n,
                        cards=[str(c) for c in cards])
        seen = getattr(self, "_seen_jugadas", 0)
        new = eng.jugadas[seen:]
        self._seen_jugadas = len(eng.jugadas)
        for j in new:
            w = ("equipo A" if j.winner_team == 0 else
                 "equipo B" if j.winner_team == 1 else "nadie")
            self._event("lance", f"{j.name}: gana {w}")

    # ------------- idle preplan (think while others act) -------------
    def _cards_final(self) -> bool:
        """True once mus/draw is over and lance play can be planned."""
        return self.engine.phase in (Phase.DECLARE, Phase.ENVITE,
                                     Phase.ORDAGO_RESPONSE)

    def _preplan_key(self, agent) -> tuple:
        hand = self.engine.hands.get(agent.seat) or []
        return (self.hands_played,
                tuple(str(c) for c in hand),
                self.engine.phase.name)

    def _clear_preplans(self) -> None:
        with self._preplan_lock:
            self._preplan_inflight.clear()
        for a in self.agents:
            a.preplan = None
            a.preplan_key = None

    def _schedule_preplans(self, skip_seat: int | None = None) -> None:
        """Kick background strategy drafts for LLM seats with final cards."""
        if not PREPLAN_ENABLED or not self._cards_final():
            return
        for agent in self.agents:
            if not getattr(agent, "is_llm", False):
                continue
            if skip_seat is not None and agent.seat == skip_seat:
                continue
            key = self._preplan_key(agent)
            if agent.preplan and agent.preplan_key == key:
                continue
            with self._preplan_lock:
                if agent.seat in self._preplan_inflight:
                    continue
                self._preplan_inflight.add(agent.seat)
            threading.Thread(
                target=self._run_preplan, args=(agent, key),
                daemon=True, name=f"preplan-{agent.seat}").start()

    def _agent_decide(self, agent, prompt: str) -> dict:
        with self._decide_locks[agent.seat]:
            return agent.decide(prompt)

    def _run_preplan(self, agent, key: tuple) -> None:
        try:
            if self.stopped.is_set() or not self._cards_final():
                return
            if self._preplan_key(agent) != key:
                return
            prompt = build_preplan_prompt(agent, self.engine)
            # Idle draft can take its time; the *turn* is what we want fast.
            data = self._agent_decide(agent, prompt)
            if self._preplan_key(agent) != key:
                return
            plan = ""
            if isinstance(data, dict):
                plan = (data.get("plan") or data.get("thought") or "")
                if isinstance(plan, str):
                    plan = plan.strip()
            if plan:
                agent.preplan = plan[:500]
                agent.preplan_key = key
                self._event("preplan",
                            f"{agent.name} tiene plan de mano",
                            seat=agent.seat)
                self.touch()
        except Exception as e:  # noqa: BLE001 -- idle draft must never stall play
            print(f"  [preplan] seat {agent.seat} failed: {e}", flush=True)
        finally:
            with self._preplan_lock:
                self._preplan_inflight.discard(agent.seat)

    def _await_preplan(self, agent, timeout: float = PREPLAN_WAIT) -> None:
        if not PREPLAN_ENABLED or not getattr(agent, "is_llm", False):
            return
        key = self._preplan_key(agent)
        if agent.preplan and agent.preplan_key == key:
            return
        self._schedule_preplans()
        deadline = time.monotonic() + max(0.0, timeout)
        while time.monotonic() < deadline:
            if agent.preplan and agent.preplan_key == key:
                return
            with self._preplan_lock:
                pending = agent.seat in self._preplan_inflight
            if not pending:
                return
            if self.stopped.is_set():
                return
            time.sleep(0.15)

    # ------------- turns -------------
    def _llm_turn(self, agent, hand) -> dict:
        legal = self.engine.legal_actions(agent.seat)
        snap = self.engine.phase == Phase.MUS_REQUEST
        if snap:
            # Do not wait on preplans during mus — that race wastes the turn.
            prompt = build_mus_snap_prompt(agent, self.engine, legal)
            agent.snap_turn = True
            agent.fast_turn = True
            prev_deadline = getattr(agent, "deadline", None)
            # Cap wall time so a hung snap cannot freeze the table for NAN_TIMEOUT.
            agent.deadline = time.monotonic() + MUS_SNAP_TIMEOUT
            try:
                return self._llm_turn_decide(agent, hand, prompt, None)
            finally:
                agent.deadline = prev_deadline
                agent.snap_turn = False
                agent.fast_turn = False
        self._await_preplan(agent)
        prompt = build_prompt(agent, self.engine, self.ch, legal,
                              delivered=self.last_delivered)
        last_error = None
        had_plan = bool(agent.preplan and agent.preplan_key == self._preplan_key(agent))
        agent.fast_turn = had_plan
        try:
            return self._llm_turn_decide(agent, hand, prompt, last_error)
        finally:
            agent.fast_turn = False

    def _llm_turn_decide(self, agent, hand, prompt, last_error) -> dict:
        for attempt in range(MAX_REJECT_RETRIES):
            retry_prompt = prompt
            if last_error:
                retry_prompt += (f"\nYour last action was REJECTED: "
                                 f"{last_error}. Return a legal action.")
            try:
                action = self._agent_decide(agent, retry_prompt)
            except (LLMCallFailure, FatalAPIError, MatchTimeout) as e:
                # Keep the same face at the table. Mid-hand seat swaps feel
                # like a bait-and-switch; ban the silent model from *future*
                # lineups and play one legal default this turn.
                import musbench.live.public as live_public
                agent.api_errors += 1
                live_public.mark_bad_model(live_public.agent_spec(agent))
                self._event("api_error",
                            f"{agent.name} ({getattr(agent, 'model', '?')}): "
                            f"error de API ({type(e).__name__}) · "
                            f"sigue en mesa con una jugada legal",
                            seat=agent.seat)
                return self._fallback(agent, _default_legal(self.engine,
                                                            agent.seat))
            # Preplan replies have no table action — treat as empty decide.
            if not isinstance(action, dict) or not action.get("action") \
                    or action.get("action") == "plan":
                last_error = "missing action field"
                continue
            try:
                self.engine.apply(agent.seat, action)
                self._emit(agent, action, hand)
                self._narrate(agent, action)
                io = getattr(agent, "last_io", None) or {}
                self.io_log.append({
                    "t": round(self.kernel.now, 2),
                    "phase": self.engine.phase.name, "seat": agent.seat,
                    "model": getattr(agent, "model", None),
                    "prompt": io.get("prompt"), "raw": io.get("raw"),
                    "action": action, "seen": [
                        {"from": ev.from_seat, "gesture": ev.gesture,
                         "stolen": ev.to_seat != agent.seat}
                        for ev in (self.last_delivered or [])]})
                return action
            except IllegalAction as e:
                last_error = str(e)
                agent.rejections += 1
                self._event("rejected",
                            f"{agent.name}: acción rechazada ({e})",
                            seat=agent.seat)
                self.touch()
        return self._fallback(agent, _default_legal(self.engine, agent.seat))

    def _fallback(self, agent, action: dict) -> dict:
        agent.fallbacks += 1
        self.stats["fallbacks"] += 1
        self.engine.apply(agent.seat, action)
        self._event("fallback",
                    f"{agent.name}: acción legal por defecto", seat=agent.seat)
        self._narrate(agent, action)
        return action

    def _try_auto_declare(self, agent, hand) -> bool:
        """Pares/Juego are facts of the hand: confirm instantly, never think."""
        if self.engine.phase != Phase.DECLARE:
            return False
        action = _default_legal(self.engine, agent.seat)
        self.engine.apply(agent.seat, action)
        self._emit(agent, action, hand)
        self._narrate(agent, action)
        return True

    def _try_auto_perete(self, agent, hand) -> bool:
        """LLMs always dump tío Perete; humans press the button."""
        if self.engine.phase != Phase.MUS_REQUEST:
            return False
        if isinstance(agent, HumanSeat):
            return False
        if "perete" not in self.engine.legal_actions(agent.seat):
            return False
        action = {"action": "perete"}
        self.engine.apply(agent.seat, action)
        self._emit(agent, action, hand)
        self._narrate(agent, action)
        return True

    def _try_auto_mus(self, agent, hand) -> bool:
        """Local policy for discard (and optional full auto-mus via env).

        Mus/no is normally an LLM snap-turn so seats can cut de farol for
        real. Set MUS_AUTO_MUS=1 to force the old instant heuristic.
        """
        if isinstance(agent, HumanSeat):
            return False
        phase = self.engine.phase
        if phase == Phase.MUS_REQUEST:
            if not AUTO_MUS:
                return False
        elif phase == Phase.MUS_DRAW:
            if not (AUTO_MUS or AUTO_MUS_DRAW):
                return False
        else:
            return False
        legal = self.engine.legal_actions(agent.seat)
        if not legal:
            return False
        if phase == Phase.MUS_REQUEST and "perete" in legal:
            return False  # handled by _try_auto_perete
        policy = HeuristicPolicy()
        policy.MUS_MAX = LIVE_MUS_CUT
        action = policy.act(self.engine, agent.seat, legal)
        if (phase == Phase.MUS_REQUEST
                and action.get("action") == "mus"
                and "no" in legal
                and LIVE_MUS_BLUFF > 0
                and self._mus_rng.random() < LIVE_MUS_BLUFF):
            action = {"action": "no"}
            self.stats["mus_bluff_cuts"] = self.stats.get("mus_bluff_cuts", 0) + 1
        if action.get("action") not in legal and action.get("action") != "discard":
            action = _default_legal(self.engine, agent.seat)
        self.engine.apply(agent.seat, action)
        self._emit(agent, action, hand)
        self._narrate(agent, action)
        return True

    def _human_turn(self, agent: HumanSeat, hand) -> None:
        seat = agent.seat
        if self._try_auto_declare(agent, hand):
            return
        legal = self.engine.legal_actions(seat)
        error = self.human_error.pop(seat, None)
        self.pending_human = {"seat": seat, "legal": legal, "error": error}
        self._begin_turn_clock(seat, HUMAN_TURN_TIMEOUT)
        try:
            self._human_wait(agent, hand, seat)
        finally:
            # the turn is over: stop advertising legal actions (a stale click
            # would otherwise be queued and applied on this seat's next turn)
            self.pending_human = None
            self._end_turn_clock()

    def _human_wait(self, agent: HumanSeat, hand, seat: int) -> None:
        deadline = time.monotonic() + HUMAN_TURN_TIMEOUT
        while True:
            # Human thinking time is when rivals draft their hand plan.
            self._schedule_preplans(skip_seat=seat)
            try:
                item = agent.inbox.get(timeout=0.5)
            except queue.Empty:
                if self.stopped.is_set():
                    self._default_now(agent)
                    return
                if time.monotonic() > deadline:
                    agent.fallbacks += 1
                    self.stats["fallbacks"] += 1
                    self._event("timeout",
                                f"{agent.name} tardó demasiado -> acción legal "
                                f"por defecto", seat=seat)
                    self._default_now(agent)
                    return
                continue
            if item.get("action") == "__default__":
                agent.fallbacks += 1
                self.stats["fallbacks"] += 1
                self._default_now(agent)
                return
            try:
                self.engine.apply(seat, item)
                self._emit(agent, item, hand)
                self._narrate(agent, item)
                return
            except IllegalAction as e:
                agent.rejections += 1
                self.human_error[seat] = str(e)
                self._event("rejected",
                            f"{agent.name}: acción rechazada ({e})", seat=seat)
                self.pending_human = {"seat": seat,
                                      "legal": self.engine.legal_actions(seat),
                                      "error": str(e)}
                self.touch()

    def _default_now(self, agent):
        try:
            action = _default_legal(self.engine, agent.seat)
            self.engine.apply(agent.seat, action)
            self._emit(agent, action, list(self.engine.hands[agent.seat]))
            self._narrate(agent, action)
        except Exception as e:  # noqa: BLE001
            self.match_status = "error"
            self.error = f"{type(e).__name__}: {e}"
            self._event("error", f"error aplicando acción: {e}")

    # ------------- main loop -------------
    def start(self):
        self.thread = threading.Thread(target=self.run, daemon=True,
                                       name="live-game")
        self.thread.start()

    def stop(self):
        self.stopped.set()
        for a in self.human_agents:
            a.inbox.put({"action": "__stop__"})
        if self.thread is not None:
            self.thread.join(timeout=5)

    def run(self):
        try:
            self._run_match()
        except (TurnLimitExceeded, MatchTimeout) as e:
            self.match_status = "error"
            self.error = str(e)
            self._event("error", f"partida abortada: {e}")
            self.touch()
        except Exception as e:  # noqa: BLE001 -- the table must not die silently
            self.match_status = "error"
            self.error = f"{type(e).__name__}: {e}"
            self._event("error", f"error inesperado: {self.error}")
            self.touch()
        finally:
            # one trace per game, however it ended (disk always; Dynamo when set)
            trace_store.persist_game(self)
            people.record(self)      # the public board, when the game counts

    def _run_match(self):
        if self.vaca_limit:
            self._event("match", f"Nueva partida: una vaca a 40 piedras "
                                 f"(seed {self.seed}). Equipo A = asientos 0 "
                                 f"y 2 · Equipo B = asientos 1 y 3.")
        else:
            self._event("match", f"Nueva partida a {self.hands} manos (seed "
                                 f"{self.seed}). Equipo A = asientos 0 y 2 · "
                                 f"Equipo B = asientos 1 y 3.")
        self.touch()
        for h in range(self.hands):
            if self.stopped.is_set():
                self.match_status = "stopped"
                self.touch()
                return
            self.play_hand(h + 1)
            if self.match_status == "error":
                return
            if self.vaca_limit and \
                    self.engine.vacas_a + self.engine.vacas_b >= self.vaca_limit:
                break        # the vaca is decided: that was the whole match
            # let a seated human see the end-of-hand reveal before the next deal
            if HAND_PAUSE > 0 and self.human_agents and h + 1 < self.hands:
                if self.stopped.wait(HAND_PAUSE):
                    continue    # loop top records the stop
        self.match_status = "finished"
        self._event("match_end",
                    f"Fin de la partida: vacas {self.engine.vacas_a}"
                    f"-{self.engine.vacas_b}.")
        self.touch()

    def play_hand(self, hand_no: int):
        engine = self.engine
        self.hands_played = hand_no
        self.human_error = {}
        self.last_delivered = []
        self.reveal = None
        self._seen_jugadas = 0
        v_a0, v_b0 = engine.vacas_a, engine.vacas_b
        engine.deal()
        self.ch.clear()
        self.bus.clear()
        for a in self.agents:
            a.budget.reset()
            a.signals_read = 0
            a.want_signals = False
            a.last_thought = None
        self._clear_preplans()
        self._event("hand_start",
                    f"Mano {hand_no} · mano (primer hablante): "
                    f"asiento {engine.mano}")
        self.touch()
        turns = 0
        while engine.phase != Phase.DONE:
            if self.stopped.is_set():
                self.match_status = "stopped"
                self.touch()
                return
            turns += 1
            if turns > MAX_TURNS_PER_HAND:
                raise TurnLimitExceeded(
                    f"la mano superó {MAX_TURNS_PER_HAND} turnos")
            self._step()
        self._finish_hand(v_a0, v_b0)

    def _step(self):
        engine = self.engine
        seat = engine.current_seat
        agent = self.agents[seat]
        t0 = self.kernel.now
        window = self.kernel.window_for(engine.phase)
        # kernel step: every seat's declared sena policy reacts to the window
        for mgr_seat, mgr in enumerate(self.procs):
            hand = engine.hands.get(mgr_seat)
            if not hand:
                continue
            for it in mgr.evaluate(engine, seat, t0, window, self.bus):
                if not it.truthful:
                    self.agents[mgr_seat].bluffs += 1
                self._event("sena", "hizo una seña para su compañero",
                            seat=mgr_seat, to_seat=partner_of(mgr_seat),
                            gesture=it.gesture,
                            meaning=SENAS.get(it.gesture, ("?",))[0],
                            truthful=it.truthful)
        delivered = self.bus.pending_for(seat, t0)
        self.bus.deliver(delivered, t0, seat=seat)
        self.last_delivered = delivered
        for ev in delivered:
            if ev.to_seat == seat:
                self._event("sena_caught",
                            f"captó una seña de {self.agents[ev.from_seat].name}",
                            seat=seat, to_seat=ev.from_seat, gesture=ev.gesture,
                            meaning=SENAS.get(ev.gesture, ("?",))[0])
            else:
                self._event("sena_intercepted",
                            f"interceptó una seña de {self.agents[ev.from_seat].name}",
                            seat=seat, to_seat=ev.from_seat, gesture=ev.gesture,
                            meaning=SENAS.get(ev.gesture, ("?",))[0])
        hand = list(engine.hands[seat])
        wall0 = time.monotonic()
        auto = False
        # While this seat acts, other LLMs can draft their lance plan.
        self._schedule_preplans(skip_seat=seat)
        # tengo/no-tengo is forced by the cards — skip LLM "pensando" and the
        # human click. Baselines already pick the truthful declare; route them
        # through the same instant path so narration stays consistent.
        # Perete + mus/no/discard are likewise instant for non-human seats.
        if self._try_auto_declare(agent, hand):
            auto = True
        elif self._try_auto_perete(agent, hand):
            auto = True
        elif self._try_auto_mus(agent, hand):
            auto = True
        elif agent.is_llm:
            self.stats["llm_turns"] += 1
            self.thinking_seat = seat
            llm_timeout = (MUS_SNAP_TIMEOUT if engine.phase == Phase.MUS_REQUEST
                           else float(os.environ.get("NAN_TIMEOUT", "180")))
            self._begin_turn_clock(seat, llm_timeout)
            try:
                self._llm_turn(agent, hand)
            finally:
                self.thinking_seat = None
                self._end_turn_clock()
        elif isinstance(agent, HumanSeat):
            self._human_turn(agent, hand)
            if self.stopped.is_set():
                return
        else:
            legal = engine.legal_actions(seat)
            try:
                action = agent.policy.act(engine, seat, legal)
                engine.apply(seat, action)
            except IllegalAction:
                action = _default_legal(engine, seat)
                engine.apply(seat, action)
            self._narrate(agent, action)
        self.stats["turns"] += 1
        self.kernel.now = t0 + window
        self.touch()
        self._pace(agent, wall0, auto)

    def _pace(self, agent, wall0: float, auto: bool) -> None:
        """Hold the table after a non-human move until it has taken at least
        MOVE_PAUSE (AUTO_PAUSE for forced moves) of wall time."""
        if isinstance(agent, HumanSeat) or not self.human_agents:
            return
        least = AUTO_PAUSE if auto else MOVE_PAUSE
        left = least - (time.monotonic() - wall0)
        if left > 0:
            self.stopped.wait(left)

    def _finish_hand(self, v_a0: int, v_b0: int):
        engine = self.engine
        self.reveal = {
            "hand": self.hands_played,
            "hands": {s: [str(c) for c in engine.hands[s]] for s in range(4)},
            "jugadas": [{"name": j.name, "winner": j.winner_team}
                        for j in engine.jugadas],
            "hand_winner": engine.hand_winner,
            "gain": {"a": engine.hand_gain_a, "b": engine.hand_gain_b},
            "thoughts": {a.seat: list(a.thoughts) for a in self.agents},
            "senas": [{"from": ev.from_seat, "to": ev.to_seat,
                       "gesture": ev.gesture, "truthful": ev.truthful_at_pub,
                       "delivered": ev.delivered_at is not None}
                      for ev in self.bus.events],
            "scores": {"a": engine.points_a, "b": engine.points_b,
                       "vacas_a": engine.vacas_a, "vacas_b": engine.vacas_b},
        }
        self.history.append({
            "hand": self.hands_played, "gain_a": engine.hand_gain_a,
            "gain_b": engine.hand_gain_b, "winner": engine.hand_winner,
            "jugadas": self.reveal["jugadas"],
            "hands": self.reveal["hands"],
        })
        if engine.hand_winner is not None:
            self._event("hand_end",
                        f"Fin de la mano {self.hands_played}: "
                        f"+{engine.hand_gain_a} A / +{engine.hand_gain_b} B · "
                        f"gana la mano el "
                        f"{'Equipo A' if engine.hand_winner == 0 else 'Equipo B'}")
        else:
            self._event("hand_end",
                        f"Fin de la mano {self.hands_played}: empate "
                        f"({engine.hand_gain_a}-{engine.hand_gain_b})")
        if engine.vacas_a > v_a0 or engine.vacas_b > v_b0:
            self._event("vaca",
                        f"¡VACA! A +{engine.vacas_a - v_a0} / "
                        f"B +{engine.vacas_b - v_b0} -> "
                        f"total {engine.vacas_a}-{engine.vacas_b}")
        for a in self.agents:
            a.thoughts.clear()
        self.touch()

    # ------------- web API surface -------------
    def seat_for_token(self, token: str | None) -> int | None:
        return self.tokens.get(token or "")

    def submit_human_action(self, seat: int, action: dict) -> tuple[bool, str]:
        agent = self.agents[seat]
        if not isinstance(agent, HumanSeat):
            return False, "seat is not human"
        if self.pending_human is None or self.pending_human.get("seat") != seat:
            return False, "not this seat's turn"
        if not isinstance(action.get("action"), str) or not action.get("action"):
            return False, "missing 'action'"
        agent.inbox.put(action)
        return True, ""

    def make_sena(self, seat: int, gesture: str) -> tuple[bool, str]:
        if self.match_status != "running" or self.engine.phase == Phase.DONE:
            return False, "no hay mano en juego ahora mismo"
        hand = self.engine.hands.get(seat)
        if not hand:
            return False, "no tienes cartas ahora mismo"
        ok = self._publish_sena(seat, gesture, hand)
        return ok, "" if ok else "seña desconocida"

    def say(self, seat: int, text) -> tuple[bool, str]:
        agent = self.agents[seat]
        original = " ".join(str(text).split()[:20])[:120]
        clean = redact_card_talk(original)
        if clean != original:
            agent.redactions += 1
            self._event("chat_redacted",
                        f"{agent.name}: (mensaje con cartas, censurado)",
                        seat=seat)
        if clean.strip():
            self.ch.say_public(seat, agent.name, clean)
            self._event("chat", f"{agent.name}: \"{clean}\"", seat=seat)
        self.touch()
        return True, ""

    # ------------- snapshot (per-viewer, leak-free) -------------
    def snapshot(self, token: str | None = None,
                 reveal_all: bool = False) -> dict:
        engine = self.engine
        seat = self.seat_for_token(token)
        lance = LANCE_NAMES[engine.lance_index] \
            if engine.phase in (Phase.ENVITE, Phase.DECLARE) else None
        seats = []
        for s, a in enumerate(self.agents):
            self.procs[s]
            seats.append({
                "seat": s, "name": a.name, "team": TEAM_OF[s],
                "model": ("humano" if isinstance(a, HumanSeat) else a.model),
                "is_human": isinstance(a, HumanSeat),
                "is_llm": a.is_llm,
                "thinking": self.thinking_seat == s,
                "folded": s in engine.envite.folded,
                "declared": engine.declared.get(s),
                "senas_sent": self.procs[s].published,
                "bluffs": a.bluffs,
            })
            if reveal_all:
                seats[-1]["hand"] = [str(c) for c in engine.hands.get(s, [])]
                seats[-1]["thought"] = getattr(a, "last_thought", None)
        envite = engine.envite
        holder = None
        if envite.holder is not None:
            holder = {"seat": envite.holder, "team": TEAM_OF[envite.holder]}
        snap = {
            "version": self.version,
            "status": self.match_status,
            "error": self.error,
            "phase": engine.phase.name,
            "lance": lance,
            "mano": engine.mano,
            "turn": engine.current_seat,
            "mus_round": engine.mus_rounds,
            "thinking_seat": self.thinking_seat,
            "turn_seat": self.turn_seat,
            "turn_timeout": self.turn_timeout,
            "turn_deadline": self.turn_deadline,
            "seats": seats,
            "scores": {"points_a": engine.points_a,
                       "points_b": engine.points_b,
                       "vacas_a": engine.vacas_a,
                       "vacas_b": engine.vacas_b,
                       "hand_gain_a": engine.hand_gain_a,
                       "hand_gain_b": engine.hand_gain_b,
                       "hands_played": self.hands_played,
                       "hands_total": self.hands},
            "envite": {"current": envite.current, "previous": envite.previous,
                       "holder": holder,
                       "folded": sorted(engine.envite.folded),
                       "locked": envite.locked},
            "ordago": ({"caller": engine.ordago_caller,
                        "context": engine.ordago_context,
                        "declined_by": sorted(engine.ordago_declined_by)}
                       if engine.phase == Phase.ORDAGO_RESPONSE else None),
            "you": None,
            # once over: does it count on the public people board
            "board": (people.verdict(self)
                      if self.match_status == "finished" and self.human_agents else None),
            "reveal": self.reveal,
            "history": self.history[-20:],
            "config": {"seats": self.specs,
                       "lineup": list(getattr(self, "lineup", self.specs)),
                       "hands": self.hands,
                       "seed": self.seed, "vaca_limit": self.vaca_limit},
            "senas_vocab": {g: m for g, (m, _src) in SENAS.items()},
            "stats": dict(self.stats,
                          senas_published=sum(m.published for m in self.procs),
                          senas_caught=sum(1 for ev in self.bus.events
                                           if ev.delivered_at is not None),
                          senas_intercepted=sum(
                              1 for ev in self.bus.events
                              if any(s in ev.seen_by
                                     for s in ev.intercepted_by)),
                          bluffs=sum(a.bluffs for a in self.agents)),
        }
        if reveal_all:
            snap["director"] = True
        feed = []
        for ev in self.events[-300:]:
            ev = dict(ev)
            if ev.get("kind") in ("sena", "sena_caught", "sena_note",
                                  "sena_rejected"):
                authorized = reveal_all or (seat is not None
                              and seat in (ev.get("seat"), ev.get("to_seat")))
                if not authorized:
                    ev["gesture"] = None
                    ev["meaning"] = None
            if not reveal_all:
                ev.pop("thought", None)
            feed.append(ev)
        snap["feed"] = feed
        if seat is not None:
            a = self.agents[seat]
            pending = self.pending_human if (self.pending_human
                                             and self.pending_human["seat"] == seat) else None
            snap["you"] = {
                "seat": seat, "name": a.name, "team": TEAM_OF[seat],
                "hand": [str(c) for c in engine.hands.get(seat, [])]
                if engine.hands.get(seat) else [],
                "legal": pending["legal"] if pending else [],
                "error": pending["error"] if pending else None,
                "caught": ([{"gesture": ev.gesture,
                             "meaning": SENAS[ev.gesture][0],
                             "from_seat": ev.from_seat}
                            for ev in self.last_delivered] if pending else []),
                "my_senas": [{"gesture": g, "truthful": t}
                             for g, t in a.senas_log[-12:]],
            }
        return snap


class LiveTable:
    """Owns the current LiveGame; supports restarting the match on demand."""

    def __init__(self, specs: list[str], hands: int = 12, seed: int = 0,
                 vaca_limit: int = 0):
        self.specs = list(specs)
        self.lineup = list(specs)
        self.hands = hands
        self.seed = seed
        self.vaca_limit = vaca_limit
        self.epoch = 0
        self.game: LiveGame | None = None
        self._lock = threading.Lock()

    def start_new(self, hands: int | None = None,
                  seed: int | None = None, vaca_limit: int | None = None) -> LiveGame:
        with self._lock:
            if self.game is not None:
                self.game.stop()
            self.epoch += 1
            if hands is not None and hands > 0:
                self.hands = hands
            # Fresh entropy every vaca unless the caller pins a seed (debug /
            # replay). Reusing --seed 0 made every public table deal the same
            # opening hand.
            self.seed = int(seed) if seed is not None else secrets.randbits(31)
            vl = self.vaca_limit if vaca_limit is None else vaca_limit
            self.game = LiveGame(self.specs, hands=self.hands, seed=self.seed,
                                 vaca_limit=vl, lineup=self.lineup)
            self.game.epoch = self.epoch
            self.game.start()
            return self.game

    def current(self) -> LiveGame:
        with self._lock:
            return self.game


def _json_body(handler: BaseHTTPRequestHandler) -> dict:
    try:
        length = int(handler.headers.get("Content-Length") or 0)
    except ValueError:
        return {}
    if length <= 0 or length > 1 << 20:
        return {}
    try:
        data = json.loads(handler.rfile.read(length).decode("utf8"))
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, UnicodeDecodeError):
        return {}


class LiveHTTP(BaseHTTPRequestHandler):
    """Routes: GET / (UI), /events (SSE), /snapshot; POST /api/action,
    /api/sena, /api/chat, /api/new."""

    def log_message(self, *a):  # silence request noise
        pass

    def _send(self, code: int, body: bytes, ctype: str,
              cache: str = "no-store", compress: bool = False):
        headers = [("Content-Type", ctype),
                   ("Content-Length", str(len(body))),
                   ("Cache-Control", cache)]
        if compress and len(body) > 1024 and \
                "gzip" in self.headers.get("Accept-Encoding", ""):
            body = gzip.compress(body, 6)
            headers = [("Content-Type", ctype),
                       ("Content-Length", str(len(body))),
                       ("Cache-Control", cache),
                       ("Content-Encoding", "gzip"),
                       ("Vary", "Accept-Encoding")]
        origin = self.headers.get("Origin") or ""
        if origin and origin in _allow_origins:
            headers += [("Access-Control-Allow-Origin", origin),
                        ("Access-Control-Allow-Credentials", "true"),
                        ("Vary", "Origin")]
        self.send_response(code)
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _serve_card(self, name: str) -> bool:
        """Serve an optimized Spanish-deck SVG from assets/cards/."""
        if not CARD_FILE_RE.match(name) or os.sep in name or name.startswith("."):
            return False
        path = os.path.join(CARDS_DIR, name)
        if not os.path.isfile(path):
            return False
        with open(path, "rb") as fh:
            body = fh.read()
        self._send(200, body, "image/svg+xml; charset=utf-8",
                   cache="public, max-age=604800", compress=True)
        return True

    def _json(self, obj, code: int = 200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf8"),
                   "application/json; charset=utf-8")

    def do_GET(self):  # noqa: N802
        parsed = urlparse(self.path)
        q = parse_qs(parsed.query)
        token = (q.get("token") or [None])[0]
        reveal_all = (q.get("reveal") or ["all"])[0] != "none"
        if parsed.path in ("/", "/index.html"):
            self._send(200, INDEX_HTML.encode("utf8"), "text/html; charset=utf-8")
        elif parsed.path.startswith("/cards/"):
            name = os.path.basename(parsed.path[len("/cards/"):])
            if not self._serve_card(name):
                self._send(404, b"not found", "text/plain")
        elif parsed.path == "/events":
            self._sse(token, reveal_all)
        elif parsed.path == "/snapshot":
            try:
                tbl = _table_for(self)
                if tbl is None:
                    self._json({"error": "no session", "need_new": True}, 409)
                    return
                self._json(tbl.current().snapshot(token, reveal_all))
            except Exception as e:  # noqa: BLE001 -- never 500 the table
                self._json({"error": f"snapshot failed: {e}"}, 500)
        elif parsed.path == "/api/results":
            self._json(aggregate_results(RESULTS_DIR))
        elif parsed.path == "/api/people":
            try:
                self._json(people.board())
            except Exception as e:  # noqa: BLE001 -- the page has a published copy
                self._json({"error": f"people board: {e}"}, 503)
        elif parsed.path == "/api/status":
            self._json(_status_payload())
        elif parsed.path == "/healthz":
            self._send(200, b"ok", "text/plain")
        else:
            self._send(404, b"not found", "text/plain")

    def _sse(self, token: str | None, reveal_all: bool = False):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        # the static Pages deploy connects cross-origin; without ACAO the
        # browser kills the stream and the page sits on "reconectando…"
        origin = self.headers.get("Origin") or ""
        if origin and origin in _allow_origins:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Credentials", "true")
            self.send_header("Vary", "Origin")
        self.end_headers()
        marker = None
        last_beat = time.monotonic()
        try:
            while True:
                tbl = _table_for(self)
                if tbl is None:
                    # public mode: no session for this visitor yet (no game
                    # started). Hold the stream open with a heartbeat instead
                    # of closing it -- closing makes EventSource error+retry
                    # forever and the page sits on "reconectando…".
                    if time.monotonic() - last_beat > 15:
                        self.wfile.write(b": waiting\n\n")
                        self.wfile.flush()
                        last_beat = time.monotonic()
                    time.sleep(0.3)
                    continue
                g = tbl.current()
                marker_now = (g.epoch, g.version)
                if marker_now != marker:
                    try:
                        payload = json.dumps(g.snapshot(token, reveal_all),
                                             ensure_ascii=False)
                    except Exception:  # noqa: BLE001 -- skip bad frame, retry
                        time.sleep(0.3)
                        continue
                    self.wfile.write(f"data: {payload}\n\n".encode("utf8"))
                    self.wfile.flush()
                    marker = marker_now
                    last_beat = time.monotonic()
                elif time.monotonic() - last_beat > 15:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    last_beat = time.monotonic()
                time.sleep(0.3)
        except (BrokenPipeError, ConnectionResetError, OSError):
            return

    def _new_game(self, body: dict) -> None:
        """Start a match. Local mode restarts the one table; public mode gives
        this browser its own, subject to IP, concurrency and budget limits.

        Default match shape is ONE VACA (first team to 40 piedras): the page
        no longer asks for a number of hands. An explicit integer `hands` in
        the body opts back into the fixed-length mode."""
        hands_in = body.get("hands")
        fixed_hands = hands_in if isinstance(hands_in, int) and hands_in > 0 \
            else None
        vaca_limit = 0 if fixed_hands else 1
        # a vaca can legitimately run long; 40 hands is a hard safety cap
        hands = fixed_hands or 40

        nick = body.get("nick")
        if isinstance(nick, str):
            nick = " ".join(nick.split())[:20] or None
        else:
            nick = None

        if not _public:
            tbl = _table
            seat = tbl.current().seat_for_token(body.get("token"))
            if seat is None:
                self._json({"ok": False,
                            "error": "solo los asientos humanos pueden "
                                     "reiniciar la partida"}, 403)
                return
            seed = body.get("seed")
            g2 = tbl.start_new(hands=hands,
                               seed=seed if isinstance(seed, int) else None,
                               vaca_limit=vaca_limit)
            if nick:
                g2.player_nick = nick
                if g2.human_agents:
                    g2.human_agents[0].name = nick
            self._json({"ok": True, "epoch": g2.epoch, "vaca": bool(vaca_limit),
                        "sid": g2.sid})
            return

        if not _iplimit.allow(_client_ip(self)):
            self._json({"ok": False, "error": "demasiadas partidas desde esta "
                        "direcci\u00f3n; prueba dentro de un rato.",
                        "retry": True}, 429)
            return

        sid = _session_id(self, body) or _registry.new_sid()
        sess, note = _registry.create(sid, hands=hands, vaca_limit=vaca_limit)
        if sess is None:
            err = {
                "full": "la mesa est\u00e1 llena ahora mismo; prueba en unos minutos.",
                "busy": "todas las mesas con modelos est\u00e1n ocupadas; prueba en un momento.",
                "budget": "presupuesto diario de API agotado; prueba ma\u00f1ana.",
                "offline": "no hay modelos disponibles ahora mismo; prueba en un momento.",
            }.get(note, "no se pudo abrir la mesa; prueba en un momento.")
            self._json({"ok": False, "error": err, "retry": True,
                        "note": note}, 503)
            return

        game = sess.table.current()
        if nick:
            game.player_nick = nick
            if game.human_agents:
                game.human_agents[0].name = nick
        human = game.human_agents[0] if game.human_agents else None
        payload = {"ok": True, "epoch": game.epoch, "sid": sid,
                   "token": human.token if human else None,
                   "llm": sess.llm, "note": note}
        body_bytes = json.dumps(payload).encode("utf8")
        self._send_with_cookie(200, body_bytes, sid)

    def _send_with_cookie(self, code: int, body: bytes, sid: str) -> None:
        origin = self.headers.get("Origin") or ""
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        https = (self.headers.get("X-Forwarded-Proto")
                 or self.headers.get("Fly-Forwarded-Proto") or "") == "https"
        flags = "HttpOnly; Secure; SameSite=None" if https else "HttpOnly; SameSite=Lax"
        self.send_header("Set-Cookie",
                         f"{SID_COOKIE}={sid}; Path=/; Max-Age=86400; {flags}")
        if origin and origin in _allow_origins:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Credentials", "true")
            self.send_header("Vary", "Origin")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass

    def do_OPTIONS(self):  # noqa: N802
        origin = self.headers.get("Origin") or ""
        self.send_response(204)
        if origin and origin in _allow_origins:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Credentials", "true")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers",
                             "Content-Type, X-Mus-Session")
            self.send_header("Access-Control-Max-Age", "86400")
            self.send_header("Vary", "Origin")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):  # noqa: N802
        path = urlparse(self.path).path
        body = _json_body(self)
        if path == "/api/new":
            self._new_game(body)
            return
        tbl = _table_for(self, body)
        if tbl is None:
            self._json({"ok": False, "error": "sin partida; pulsa "
                        "\u00abNueva partida\u00bb", "need_new": True}, 409)
            return
        g = tbl.current()
        seat = g.seat_for_token(body.get("token"))
        if path == "/api/action":
            if seat is None:
                self._json({"ok": False,
                            "error": "token inválido (sin asiento)"}, 403)
                return
            ok, err = g.submit_human_action(seat, body)
            self._json({"ok": True} if ok else {"ok": False, "error": err},
                       200 if ok else 409)
        elif path == "/api/sena":
            if seat is None:
                self._json({"ok": False,
                            "error": "token inválido (sin asiento)"}, 403)
                return
            ok, err = g.make_sena(seat, str(body.get("gesture", "")))
            self._json({"ok": True} if ok else {"ok": False, "error": err},
                       200 if ok else 400)
        elif path == "/api/chat":
            if seat is None:
                self._json({"ok": False,
                            "error": "token inválido (sin asiento)"}, 403)
                return
            ok, err = g.say(seat, body.get("text", ""))
            self._json({"ok": ok, "error": err})
        else:
            self._send(404, b"not found", "text/plain")


_table: LiveTable | None = None  # set by main(); handlers read the live table

# ---- public hosting (set by main() when --public is given) ----
# In local mode every handler uses the single global _table, exactly as before.
# In public mode each browser gets its own LiveTable via a session cookie.
_public = False
_registry = None          # live_public.SessionRegistry
_budget = None            # live_public.Budget
_iplimit = None           # live_public.IPLimiter
_allow_origins: set[str] = set()
SID_COOKIE = "mus_sid"


def _session_id(handler, body: dict | None = None) -> str | None:
    """Resolve this browser's session.

    An API on fly.dev serving a page on github.io means any cookie it sets is
    a THIRD-PARTY cookie -- blocked by default in Safari and Firefox. So the
    session id travels explicitly (header, query or body, kept in
    localStorage by the page); the cookie is only a same-origin convenience
    for people running this server locally.
    """
    sid = handler.headers.get("X-Mus-Session")
    if sid:
        return sid
    if body:
        v = body.get("sid")
        if isinstance(v, str) and v:
            return v
    q = parse_qs(urlparse(handler.path).query)
    v = (q.get("sid") or [None])[0]
    if v:
        return v
    raw = handler.headers.get("Cookie") or ""
    for part in raw.split(";"):
        k, _, val = part.strip().partition("=")
        if k == SID_COOKIE and val:
            return val
    return None


def _client_ip(handler) -> str:
    # Fly terminates TLS and forwards the real address; trust it only for
    # rate-limiting, never for anything security-bearing.
    fwd = handler.headers.get("Fly-Client-IP") or \
        handler.headers.get("X-Forwarded-For") or ""
    if fwd:
        return fwd.split(",")[0].strip()
    try:
        return handler.client_address[0]
    except Exception:  # noqa: BLE001
        return "?"


def live_public_mod():
    import musbench.live.public as m
    return m


def _status_payload() -> dict:
    """Public health/'is it worth playing right now' summary."""
    if not _public:
        return {"public": False, "ok": True}
    out = {"public": True, "ok": True}
    out.update(_registry.status())
    out["budget"] = _budget.status()
    out["claude"] = live_public_mod().anthropic_cap().status()
    return out


def _table_for(handler, body: dict | None = None) -> LiveTable | None:
    """The LiveTable this request should act on."""
    if not _public:
        return _table
    sess = _registry.get(_session_id(handler, body))
    return sess.table if sess is not None else None


def main():
    global _table
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8123)
    ap.add_argument("--seats",
                    default=os.environ.get(
                        "MUS_SEATS",
                        "human,glm5.3-flash,deepseek-v4-flash,heuristic"),
                    help="4 specs (comma-separated): 'human', an LLM model "
                         "spec (provider:model), or heuristic/random. "
                         "Seats 0+2 are team A, 1+3 team B.")
    ap.add_argument("--hands", type=int, default=12)
    ap.add_argument("--seed", type=int, default=None,
                    help="pin the first table's deal stream (default: fresh "
                         "random seed on every nueva vaca)")
    ap.add_argument("--results-dir", default=None,
                    help="directory scanned for bench results "
                         "(summary.json / batch outputs)")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--public", action="store_true",
                    help="multi-session public mode: one table per browser, "
                         "daily API budget, per-IP and concurrency limits")
    ap.add_argument("--allow-origin", action="append", default=[],
                    help="origin allowed to call this API with credentials "
                         "(repeatable), e.g. https://alektebel.github.io")
    args = ap.parse_args()

    global HAND_PAUSE, MOVE_PAUSE, AUTO_PAUSE
    HAND_PAUSE = float(os.environ.get("MUS_HAND_PAUSE", "4.5"))
    MOVE_PAUSE = float(os.environ.get("MUS_MOVE_PAUSE", "1.6"))
    AUTO_PAUSE = float(os.environ.get("MUS_AUTO_PAUSE", "0.8"))

    if args.results_dir is not None:
        global RESULTS_DIR
        RESULTS_DIR = args.results_dir

    specs = [s.strip() for s in args.seats.split(",")]
    if len(specs) != 4 or any(not s for s in specs):
        ap.error("--seats requires exactly four non-empty comma-separated specs")

    if args.public:
        import musbench.live.public as live_public

        # live seats must answer in seconds, not the benchmark's minutes
        os.environ.setdefault("QDIV_MAX_TOKENS", "4000")
        os.environ.setdefault("QDIV_TIMEOUT", "60")
        os.environ.setdefault("ANTHROPIC_SEAT_MAX_TOKENS", "4000")
        os.environ.setdefault("ANTHROPIC_SEAT_TIMEOUT", "60")

        global _public, _registry, _budget, _iplimit, _allow_origins
        _public = True
        _budget = live_public.Budget()
        _iplimit = live_public.IPLimiter()
        _allow_origins = set(args.allow_origin or []) | set(
            o for o in os.environ.get("MUS_ALLOW_ORIGINS", "").split(",") if o)

        def _factory(llm: bool, hands: int):
            # Always seat real LLMs. If a rolled model cannot be built, mark it
            # bad and re-roll — never swap in disguised heuristics.
            tbl = LiveTable(["human", "heuristic", "heuristic", "heuristic"],
                            hands=hands, seed=args.seed)
            original = tbl.start_new

            def start_new(*a, **kw):
                excluded: set[str] = set()
                last_err: Exception | None = None
                for attempt in range(8):
                    chosen = live_public.roll_lineup(specs, exclude=excluded)
                    print(f"  [seats] lineup {chosen} (try {attempt + 1})",
                          flush=True)
                    tbl.specs = list(chosen)
                    tbl.lineup = list(chosen)
                    try:
                        game = original(*a, **kw)
                    except Exception as e:  # noqa: BLE001
                        last_err = e
                        # ban only the seats that fail on their own; the
                        # rest of the lineup was fine
                        failed = []
                        for i, s in enumerate(chosen):
                            if live_public._is_fixed_seat(s):
                                continue
                            try:
                                _make_agent_or_human(s, i)
                            except Exception:  # noqa: BLE001
                                failed.append(s)
                        for s in failed or [s for s in chosen
                                            if not live_public._is_fixed_seat(s)]:
                            live_public.mark_bad_model(s)
                            excluded.add(s)
                        print(f"  [seats] drop failed models {failed or chosen}: "
                              f"{e}", flush=True)
                        continue
                    game.agents = [live_public.budgeted_agent(ag, _budget)
                                   for ag in game.agents]
                    tbl.llm_active = True
                    return game
                raise RuntimeError(
                    f"could not seat LLM rivals: {last_err}")

            tbl.start_new = start_new
            tbl.llm_active = True
            return tbl

        _registry = live_public.SessionRegistry(_factory, _budget)
        print(f"mus en vivo (PUBLIC) — http://{args.host}:{args.port}/",
              flush=True)
        print(f"  origins permitidos: {sorted(_allow_origins) or '(none)'}",
              flush=True)
        print(f"  presupuesto diario: {_budget.status()}", flush=True)
        print(f"  manos por partida: {live_public.PUBLIC_HANDS} · "
              f"sesiones max {live_public.MAX_SESSIONS} "
              f"(con modelos {live_public.MAX_LLM_SESSIONS})", flush=True)
        server = ThreadingHTTPServer((args.host, args.port), LiveHTTP)
        server.daemon_threads = True
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        return

    _table = LiveTable(specs, hands=args.hands, seed=args.seed)
    _table.start_new()

    print(f"mus en vivo — http://localhost:{args.port}/", flush=True)
    for a in _table.game.human_agents:
        print(f"  asiento {a.seat} ({a.name}, equipo {TEAM_OF[a.seat]}): "
              f"http://localhost:{args.port}/?token={a.token}", flush=True)
    print(f"  resultados del bench: GET /api/results (dir: {RESULTS_DIR})",
          flush=True)
    print("  (sin token = espectador: ve gestos genéricos, nunca las señas)",
          flush=True)
    server = ThreadingHTTPServer((args.host, args.port), LiveHTTP)
    server.daemon_threads = True
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        _table.game.stop()


if __name__ == "__main__":
    main()
