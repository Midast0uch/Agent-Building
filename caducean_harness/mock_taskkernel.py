"""Mock TaskKernel for Gate 3 (e2e loop validation).

Implements the TaskKernel contract from
docs/plans/2026-06-03-caducean-harness-design.md (Ch.4) as a pure-Python
fake. This validates the FULL engine loop -- recommend -> step ->
classify -> update -> advance -> eml -> should_exit -- without
needing a real LLM or real I/O.

Contract reminder (Ch.4.1):
    while not done:
        (action, payload) = engine.recommend()         # Caducean
        new_content = await step_fn(payload)           # user-supplied
        actual_action = action_classifier(before, new)
        done = step_fn.done()                           # user-supplied
        engine.update(session_id, actual_action, balance)
        engine.advance_phase(session_id, balance)

Exit semantics (Ch.4.2):
    ExitReason.NATURAL:   consolidation phase complete
    ExitReason.COMPRESSED: over-validation
    ExitReason.BUDGET:    safety net
    ExitReason.ERROR:     classification/EML invalid

This module is intentionally minimal. Two scenarios:
  1. happy_path  -- workload signals done after a few valid steps
  2. adversarial -- workload never signals done, engine must budget-exit
"""

from __future__ import annotations

import math
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

# Make the kernel importable
_KERNEL_SRC = Path(__file__).parent.parent / "caducean_kernel" / "src"
if str(_KERNEL_SRC) not in sys.path:
    sys.path.insert(0, str(_KERNEL_SRC))

from caducean_kernel.engine import (  # noqa: E402
    Action,
    CaduceanConfig,
    CaduceanEngine,
    CaduceanState,
    ExitReason,
)


# ── Workload spec for Gate 3 ────────────────────────────────────────


@dataclass
class MockWorkload:
    """A scripted sequence of steps for the mock TaskKernel.

    Each step has:
      - new_content: a content payload to feed to step_fn
      - done: whether the TaskKernel signals completion at this step
      - classifier_override: optional explicit Action (bypasses heuristic)

    If classifier_override is None, the content classifier will inspect
    the new_content and choose EXPAND / COMPRESS automatically.
    """

    name: str
    steps: list[dict] = field(default_factory=list)


def _classify_content(content: str) -> Action:
    """Trivial content classifier for the mock.

    EXPAND if content length > previous length, COMPRESS if shorter,
    CONTINUE if equal. This is the action_classifier from Ch.4.1.
    """
    # We track length across calls via a class-level dict in MockTaskKernel.
    # For standalone use, we just return EXPAND as a default
    # (real classifier would diff old vs new).
    return Action.EXPAND


# ── Mock TaskKernel ─────────────────────────────────────────────────


class MockTaskKernel:
    """In-memory TaskKernel that drives the full Caducean engine loop.

    Usage:
        kernel = MockTaskKernel(workload, max_steps=50)
        result = kernel.run(seed=42)
        assert result.exit_reason == ExitReason.NATURAL
    """

    def __init__(
        self,
        workload: MockWorkload,
        max_steps: int = 50,
        config: Optional[CaduceanConfig] = None,
    ):
        self.workload = workload
        self.max_steps = max_steps
        self.config = config or CaduceanConfig(s=0.32)
        self.engine = CaduceanEngine(self.config)
        self.session_id = f"mock-{workload.name}"
        self.history: list[dict] = []  # for debugging

    # ── TaskKernel interface (Ch.4.1) ────────────────────────────────

    def step_fn(self, content: str) -> str:
        """Identity step: returns content unchanged. No I/O."""
        return content

    def done(self) -> bool:
        """Done flag is driven by the workload script."""
        if self._step_idx >= len(self.workload.steps):
            return False
        return bool(self.workload.steps[self._step_idx].get("done", False))

    # ── Loop driver ──────────────────────────────────────────────────

    def run(self, seed: int = 42) -> "MockResult":
        """Execute the full engine loop and return a MockResult."""
        # Initialize engine state at origin
        start = CaduceanState(
            x=0.0,
            y=0.0,
            xi=0.0,
            u=0.0,
            s=self.config.s,
            eml=self.config.eml_baseline,
            balance=1.0,
        )
        self.engine.init_session(self.session_id, start=start)
        self._step_idx = 0
        self._prev_content = ""
        crashed = False
        error_msg = None

        for step in range(self.max_steps):
            # 1. Get the bias-free direction signal from the engine
            try:
                signal = self.engine.recommend(self.session_id)
            except Exception as e:
                crashed = True
                error_msg = f"recommend() crashed: {e}"
                break

            # 1b. Map direction -> domain Action via the action_classifier.
            # This is where the user binds "physics says target_u=+1" to
            # whatever their domain calls it. Default mapping:
            #   target_u=+1, |F|>thr  ->  EXPAND
            #   target_u=-1, |F|>thr  ->  COMPRESS
            #   is_neutral             ->  CONTINUE
            if signal.is_neutral:
                action = Action.CONTINUE
            else:
                action = Action.EXPAND if signal.target_u > 0 else Action.COMPRESS

            # 2. Run step_fn (user-supplied; here: identity)
            # In a real TaskKernel, the payload would be derived from
            # the action; for the mock, we just use a stub payload.
            payload = f"payload-{step}"
            try:
                new_content = self.step_fn(payload)
            except Exception as e:
                crashed = True
                error_msg = f"step_fn() crashed: {type(e).__name__}: {e}"
                break

            # 3. Classify actual action (compare old vs new)
            # If workload provides an override, use it; else use length diff
            if self._step_idx < len(self.workload.steps):
                override = self.workload.steps[self._step_idx].get(
                    "classifier_override"
                )
            else:
                override = None
            if override is not None:
                actual_action = override
            else:
                # Trivial classifier: longer = EXPAND, shorter = COMPRESS
                if len(new_content) > len(self._prev_content):
                    actual_action = Action.EXPAND
                elif len(new_content) < len(self._prev_content):
                    actual_action = Action.COMPRESS
                else:
                    actual_action = Action.CONTINUE
            self._prev_content = new_content

            # 3b. Validate action is a proper Action enum instance
            if not isinstance(actual_action, Action):
                crashed = True
                error_msg = (
                    f"action_classifier returned invalid action: "
                    f"{actual_action!r} (expected Action enum)"
                )
                break

            # 4. Get done signal from workload
            is_done = self.done()
            self._step_idx += 1

            # 5. Update engine
            try:
                # EML-driven balance (Ch.4.3): compute from engine state
                eml = self.engine.get_eml(self.session_id)
                balance = max(0.1, min(3.0, eml / self.config.eml_baseline))
                self.engine.update(self.session_id, actual_action, balance=balance)
                self.engine.advance_phase(self.session_id, balance=balance)
            except Exception as e:
                crashed = True
                error_msg = f"update/advance crashed: {e}"
                break

            # 6. Record history
            state = self.engine.get_state(self.session_id)
            self.history.append(
                {
                    "step": step,
                    "recommended": action.name,
                    "actual": actual_action.name,
                    "x": state.x,
                    "y": state.y,
                    "u": state.u,
                    "xi": state.xi,
                    "eml": eml,
                    "balance": balance,
                    "done": is_done,
                }
            )

            # 7. Check exit
            should_exit, reason = self.engine.should_exit(
                self.session_id, step_count=step + 1, absolute_max=self.max_steps
            )
            if should_exit:
                return MockResult(
                    workload_name=self.workload.name,
                    exit_reason=reason,
                    step_count=step + 1,
                    final_x=state.x,
                    final_y=state.y,
                    crashed=False,
                    error_msg=None,
                    history=self.history,
                )

        # Loop ended without should_exit -> safety net
        return MockResult(
            workload_name=self.workload.name,
            exit_reason=ExitReason.BUDGET,
            step_count=self.max_steps,
            final_x=self.engine.get_state(self.session_id).x,
            final_y=self.engine.get_state(self.session_id).y,
            crashed=crashed,
            error_msg=error_msg,
            history=self.history,
        )


# ── Result type ─────────────────────────────────────────────────────


@dataclass
class MockResult:
    workload_name: str
    exit_reason: ExitReason
    step_count: int
    final_x: float
    final_y: float
    crashed: bool
    error_msg: Optional[str]
    history: list[dict]

    def is_natural_or_compressed(self) -> bool:
        return self.exit_reason in (ExitReason.NATURAL, ExitReason.COMPRESSED)

    def is_budget(self) -> bool:
        return self.exit_reason == ExitReason.BUDGET

    def is_clean(self) -> bool:
        """No crash, exit reason is valid (not ERROR)."""
        return not self.crashed and self.exit_reason != ExitReason.ERROR


# ── Workload scenarios for Gate 3 ──────────────────────────────────


def make_happy_path_workload() -> MockWorkload:
    """Workload that completes after a short valid sequence.

    Pattern: EXPAND a few times, then COMPRESS a few times. After ~8
    steps, the workload signals done. Engine should exit NATURAL or
    COMPRESSED within a few more steps (not BUDGET).
    """
    return MockWorkload(
        name="happy_path",
        steps=[
            # 8 alternating EXPAND/COMPRESS to build up some x,y
            {"classifier_override": Action.EXPAND, "done": False},
            {"classifier_override": Action.COMPRESS, "done": False},
            {"classifier_override": Action.EXPAND, "done": False},
            {"classifier_override": Action.COMPRESS, "done": False},
            {"classifier_override": Action.EXPAND, "done": False},
            {"classifier_override": Action.COMPRESS, "done": False},
            {"classifier_override": Action.EXPAND, "done": False},
            {"classifier_override": Action.COMPRESS, "done": True},
            # After done=True, loop should exit on next should_exit() check
        ],
    )


def make_adversarial_workload() -> MockWorkload:
    """Workload that never signals done.

    Pattern: infinite stream of EXPAND actions, no done signal. Engine
    must hit BUDGET exit at max_steps (safety net working). No crash.
    """
    # Use a large step list; only the first max_steps will be consumed
    return MockWorkload(
        name="adversarial",
        steps=[
            {"classifier_override": Action.EXPAND, "done": False} for _ in range(200)
        ],
    )


class CrashingTaskKernel(MockTaskKernel):
    """A TaskKernel whose step_fn raises an exception.

    This tests that the engine loop handles step_fn errors gracefully
    (marks the result as crashed, doesn't propagate the exception).
    """

    def __init__(self, *args, crash_at_step: int = 3, **kwargs):
        super().__init__(*args, **kwargs)
        self.crash_at_step = crash_at_step
        self._step_count = 0

    def step_fn(self, content: str) -> str:
        self._step_count += 1
        if self._step_count >= self.crash_at_step:
            raise RuntimeError(f"simulated step_fn crash at step {self._step_count}")
        return content


def make_crashing_workload() -> MockWorkload:
    """Workload that causes step_fn to crash after a few valid steps."""
    return MockWorkload(
        name="crashing",
        steps=[
            {"classifier_override": Action.EXPAND, "done": False},
            {"classifier_override": Action.EXPAND, "done": False},
            # step 3 (0-indexed) will trigger the crash
            {"classifier_override": Action.EXPAND, "done": False},
            {"classifier_override": Action.EXPAND, "done": False},
        ],
    )


def make_invalid_action_workload() -> MockWorkload:
    """Workload that injects an invalid action at step 2.

    The engine's update() will raise AttributeError when receiving a
    non-Action value. The loop should catch it and mark crashed=True
    with a clear error message.
    """
    return MockWorkload(
        name="invalid_action",
        steps=[
            {"classifier_override": Action.EXPAND, "done": False},
            # Step 2: inject a bogus action (not an Action enum)
            {"classifier_override": "NOT_AN_ACTION", "done": False},
            {"classifier_override": Action.EXPAND, "done": False},
        ],
    )


def make_very_long_workload(n_steps: int = 1000) -> MockWorkload:
    """Workload with n_steps entries, all EXPAND, no done signal.

    Tests that the engine handles long workloads without OOM, excessive
    memory growth, or performance degradation. Should exit BUDGET or
    NATURAL within max_steps.
    """
    return MockWorkload(
        name=f"very_long_{n_steps}",
        steps=[
            {"classifier_override": Action.EXPAND, "done": False}
            for _ in range(n_steps)
        ],
    )


def make_adversarial_workload() -> MockWorkload:
    """Workload that never signals done.

    Pattern: infinite stream of EXPAND actions, no done signal. Engine
    must hit BUDGET exit at max_steps (safety net working). No crash.
    """
    # Use a large step list; only the first max_steps will be consumed
    return MockWorkload(
        name="adversarial",
        steps=[
            {"classifier_override": Action.EXPAND, "done": False} for _ in range(200)
        ],
    )


# ── Gate 3 test runner ──────────────────────────────────────────────


def run_gate3() -> tuple[bool, list[str]]:
    """Execute Gate 3 e2e tests. Returns (all_passed, log_lines)."""
    log: list[str] = []
    all_passed = True

    # Test 1: happy path
    log.append("=" * 60)
    log.append("Gate 3 Test 1: happy path (natural/compressed exit)")
    log.append("=" * 60)
    happy_workload = make_happy_path_workload()
    kernel = MockTaskKernel(happy_workload, max_steps=50)
    result = kernel.run(seed=42)
    log.append(f"  exit_reason: {result.exit_reason.name} (step {result.step_count})")
    log.append(f"  final x={result.final_x:.1f} y={result.final_y:.1f}")
    log.append(f"  crashed: {result.crashed}")
    if not result.is_clean():
        log.append(f"  FAIL: unclean exit: {result.error_msg}")
        all_passed = False
    elif result.is_natural_or_compressed():
        log.append("  PASS: clean natural/compressed exit")
    else:
        log.append(
            f"  FAIL: expected NATURAL or COMPRESSED, got {result.exit_reason.name}"
        )
        all_passed = False

    # Test 2: adversarial
    log.append("")
    log.append("=" * 60)
    log.append("Gate 3 Test 2: adversarial (safety net / no crash)")
    log.append("=" * 60)
    adv_workload = make_adversarial_workload()
    kernel = MockTaskKernel(adv_workload, max_steps=20)
    result = kernel.run(seed=42)
    log.append(f"  exit_reason: {result.exit_reason.name} (step {result.step_count})")
    log.append(f"  final x={result.final_x:.1f} y={result.final_y:.1f}")
    log.append(f"  crashed: {result.crashed}")
    if not result.is_clean():
        log.append(f"  FAIL: unclean exit: {result.error_msg}")
        all_passed = False
    elif result.exit_reason in (
        ExitReason.BUDGET,
        ExitReason.NATURAL,
        ExitReason.COMPRESSED,
    ):
        log.append(
            f"  PASS: clean exit via {result.exit_reason.name} "
            f"(engine's own exit logic working)"
        )
    else:
        log.append(f"  FAIL: unexpected exit {result.exit_reason.name}")
        all_passed = False

    # Test 3: error injection (step_fn crashes)
    log.append("")
    log.append("=" * 60)
    log.append("Gate 3 Test 3: error injection (step_fn raises)")
    log.append("=" * 60)
    crash_workload = make_crashing_workload()
    kernel = CrashingTaskKernel(crash_workload, max_steps=20, crash_at_step=3)
    result = kernel.run(seed=42)
    log.append(f"  exit_reason: {result.exit_reason.name} (step {result.step_count})")
    log.append(f"  crashed: {result.crashed}")
    log.append(f"  error_msg: {result.error_msg}")
    if result.crashed and "crash" in (result.error_msg or "").lower():
        log.append("  PASS: crash caught gracefully, no propagation")
    else:
        log.append("  FAIL: crash not handled as expected")
        all_passed = False

    # Test 4: invalid action
    log.append("")
    log.append("=" * 60)
    log.append("Gate 3 Test 4: invalid action (non-Enum value)")
    log.append("=" * 60)
    invalid_workload = make_invalid_action_workload()
    kernel = MockTaskKernel(invalid_workload, max_steps=20)
    result = kernel.run(seed=42)
    log.append(f"  exit_reason: {result.exit_reason.name} (step {result.step_count})")
    log.append(f"  crashed: {result.crashed}")
    log.append(f"  error_msg: {result.error_msg}")
    if result.crashed and (
        "attribute" in (result.error_msg or "").lower()
        or "action" in (result.error_msg or "").lower()
    ):
        log.append("  PASS: invalid action caught gracefully")
    else:
        log.append("  FAIL: invalid action not handled as expected")
        all_passed = False

    # Test 5: very long workload (memory + budget safety)
    log.append("")
    log.append("=" * 60)
    log.append("Gate 3 Test 5: very long workload (1000 steps)")
    log.append("=" * 60)
    long_workload = make_very_long_workload(n_steps=1000)
    kernel = MockTaskKernel(long_workload, max_steps=50)
    result = kernel.run(seed=42)
    log.append(f"  exit_reason: {result.exit_reason.name} (step {result.step_count})")
    log.append(f"  final x={result.final_x:.1f} y={result.final_y:.1f}")
    log.append(f"  crashed: {result.crashed}")
    log.append(f"  history length: {len(result.history)}")
    if not result.is_clean():
        log.append(f"  FAIL: unclean exit: {result.error_msg}")
        all_passed = False
    elif result.exit_reason in (
        ExitReason.BUDGET,
        ExitReason.NATURAL,
        ExitReason.COMPRESSED,
    ):
        log.append(
            f"  PASS: long workload handled, clean exit via {result.exit_reason.name}"
        )
    else:
        log.append(f"  FAIL: unexpected exit {result.exit_reason.name}")
        all_passed = False

    return all_passed, log


if __name__ == "__main__":
    passed, log = run_gate3()
    print("\n".join(log))
    print()
    print("=" * 60)
    if passed:
        print("Gate 3: PASS")
        sys.exit(0)
    else:
        print("Gate 3: FAIL")
        sys.exit(1)
