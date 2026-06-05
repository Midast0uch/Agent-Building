"""Loop policies for A/B testing and drop-in integration.

A LoopPolicy is the abstraction the harness uses to swap loop governors
without changing the workload. The same (action, success) sequence drives
both CaduceanPolicy (treatment) and CounterPolicy (control).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Protocol, Tuple

from .eml import EMLCalculator
from .engine import (
    Action,
    CaduceanEngine,
    ExitReason,
)


@dataclass
class StepResult:
    """A single observation: what action was taken, whether it succeeded."""

    action: Action
    success: bool


class LoopPolicy(Protocol):
    """Anything that decides: continue? what action? what state?

    Implementations: CaduceanPolicy (treatment), CounterPolicy (control).
    The harness pairs them by (workload_id, seed).
    """

    def name(self) -> str: ...

    def reset(self) -> None: ...

    def observe(self, action: Action, success: bool) -> None:
        """Policy updates its internal state from an observed step."""
        ...

    def recommend(self) -> Action: ...

    def should_continue(
        self, step: int, max_steps: int
    ) -> Tuple[bool, Optional[ExitReason]]: ...

    def snapshot(self) -> dict:
        """Serializable state for the trace."""
        ...

    def policy_specific_metrics(self) -> dict:
        """Per-policy metrics for A/B comparison (e.g., eml, force, phase)."""
        ...


# ── Treatment: CaduceanPolicy ─────────────────────────────────────────


class CaduceanPolicy:
    """Wraps CaduceanEngine. Has EML, phase, force. Endogenous exit.

    Use this for the treatment arm of an A/B test, or as the loop
    governor in any agent that wants phase-aware behavior.
    """

    def __init__(
        self,
        engine: CaduceanEngine,
        session_id: Optional[str] = None,
        eml: Optional[EMLCalculator] = None,
    ) -> None:
        self.engine = engine
        self.session_id = session_id or "default"
        self._eml = eml or EMLCalculator(baseline=engine.config.eml_baseline)
        self._step_count = 0
        self._exit_reason: Optional[ExitReason] = None
        if not engine.has_session(self.session_id):
            engine.init_session(self.session_id)

    def name(self) -> str:
        return "caducean"

    def reset(self) -> None:
        self.engine.init_session(self.session_id)
        self._step_count = 0
        self._exit_reason = None

    def observe(self, action: Action, success: bool) -> None:
        """Update engine state from an observed step.

        Computes the current EML, normalizes it to a balance signal,
        then calls engine.update().
        """
        state = self.engine.get_state(self.session_id)
        eml, _, _ = self._eml.compute(state.x, state.y)
        balance = self._eml.normalize_to_balance(eml)
        self.engine.update(self.session_id, action, balance)
        self._step_count += 1

    def recommend(self) -> "DirectionSignal":
        """Return the engine's bias-free direction signal.

        In the new architecture, the policy does NOT map this to an
        Action — that's the action_classifier's job. The policy just
        returns whatever the physics says.
        """
        return self.engine.recommend(self.session_id)

    def recommend_action(self) -> Action:
        """Legacy shim: map the direction signal to an Action.

        This is the default mapping used by callers that haven't yet
        been updated to the bias-free architecture. Maps:
          - force_magnitude < threshold  -> CONTINUE
          - target_u = +1                 -> EXPAND
          - target_u = -1                 -> COMPRESS

        New code should call recommend() and provide its own
        action_classifier instead of relying on this shim.
        """
        sig = self.engine.recommend(self.session_id)
        if sig.is_neutral:
            return Action.CONTINUE
        return Action.EXPAND if sig.target_u > 0 else Action.COMPRESS

    def should_continue(
        self, step: int, max_steps: int
    ) -> Tuple[bool, Optional[ExitReason]]:
        should, reason = self.engine.should_exit(self.session_id, step, max_steps)
        if should:
            self._exit_reason = reason
        return should, reason

    def snapshot(self) -> dict:
        state = self.engine.get_state(self.session_id)
        return {
            "policy": self.name(),
            "session_id": self.session_id,
            "x": state.x,
            "y": state.y,
            "xi": state.xi,
            "u": state.u,
            "s": state.s,
            "eml": state.eml,
            "balance": state.balance,
            "step_count": self._step_count,
            "exit_reason": int(self._exit_reason)
            if self._exit_reason is not None
            else None,
        }

    def policy_specific_metrics(self) -> dict:
        state = self.engine.get_state(self.session_id)
        F = self.engine.duffing_force(state.u)
        # Phase label
        import math

        xi = state.xi
        if xi < math.pi / 2:
            phase_label = "PLANNING"
        elif xi < math.pi:
            phase_label = "EXECUTING"
        elif xi < 3 * math.pi / 2:
            phase_label = "REVIEWING"
        else:
            phase_label = "CONSOLIDATING"
        return {
            "phase": phase_label,
            "force": F,
            "momentum": abs(state.u),
            "touched_both_phases": self._touched_both_phases(),
        }

    def _touched_both_phases(self) -> float:
        """Heuristic: 1.0 if x and y are both > 0 (work touched both phases).

        v1 stub: a real phase-coverage metric would track which xi quadrants
        the run visited (PLANNING / EXECUTING / REVIEWING / CONSOLIDATING)
        and return visited/4. The v2 TrajectoryController will provide that.
        The current metric is honest about its limitation: it only detects
        whether the run ever both expanded AND compressed.
        """
        state = self.engine.get_state(self.session_id)
        if state.x > 0 and state.y > 0:
            return 1.0
        return 0.0


# ── Control: CounterPolicy ────────────────────────────────────────────


class CounterPolicy:
    """Control. while steps < max_steps. No EML, no phase. Exogenous exit only.

    The simplest possible loop governor. Used as the A/B control to prove
    that any improvement seen with CaduceanPolicy is from the physics, not
    from being a different kind of loop.
    """

    def __init__(self, max_steps: int = 50) -> None:
        self.max_steps = max_steps
        self._step_count = 0
        self._exit_reason: Optional[ExitReason] = None
        self._last_action: Optional[Action] = None

    def name(self) -> str:
        return "counter"

    def reset(self) -> None:
        self._step_count = 0
        self._exit_reason = None
        self._last_action = None

    def observe(self, action: Action, success: bool) -> None:
        self._last_action = action
        self._step_count += 1

    def recommend(self) -> Action:
        # Counter has no internal state to drive recommendations.
        # Default to CONTINUE — it doesn't bias the action choice.
        return Action.CONTINUE

    def should_continue(
        self, step: int, max_steps: int
    ) -> Tuple[bool, Optional[ExitReason]]:
        if step >= max_steps:
            self._exit_reason = ExitReason.BUDGET
            return True, ExitReason.BUDGET
        return False, None

    def snapshot(self) -> dict:
        return {
            "policy": self.name(),
            "step_count": self._step_count,
            "max_steps": self.max_steps,
            "exit_reason": int(self._exit_reason)
            if self._exit_reason is not None
            else None,
            "last_action": int(self._last_action)
            if self._last_action is not None
            else None,
        }

    def policy_specific_metrics(self) -> dict:
        return {
            "phase": "N/A",
            "force": 0.0,
            "momentum": 0.0,
            "touched_both_phases": 0.0,
        }
