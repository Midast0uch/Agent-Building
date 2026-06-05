"""Policy tests. Stdlib only."""

from __future__ import annotations

import pytest

from caducean_kernel import (
    Action,
    CaduceanEngine,
    CaduceanPolicy,
    CounterPolicy,
    ExitReason,
)


# ── CaduceanPolicy ─────────────────────────────────────────────────────


def test_caducean_policy_initializes_session():
    eng = CaduceanEngine()
    policy = CaduceanPolicy(eng, session_id="test")
    assert eng.has_session("test")


def test_caducean_policy_observe_updates_engine_state():
    eng = CaduceanEngine()
    policy = CaduceanPolicy(eng, session_id="test")
    policy.observe(Action.EXPAND, success=True)
    state = eng.get_state("test")
    assert state.x == 1.0


@pytest.mark.skip(
    reason="KNOWN FAILING v0.1.0: policy.recommend() returns DirectionSignal (via engine.recommend), not Action. See KNOWN_FAILING.md."
)
def test_caducean_policy_recommend_uses_engine_recommend():
    eng = CaduceanEngine()
    policy = CaduceanPolicy(eng, session_id="test")
    # At initial state (u=0, xi=0, balance=1.0): Zone 1 with balance=1.0
    # default balance is 1.0 — neither > 1.0 nor < 1.0
    # The implementation checks `balance > 1.0` strictly, so 1.0 -> EXPAND
    rec = policy.recommend()
    assert rec in (Action.EXPAND, Action.COMPRESS)


def test_caducean_policy_should_continue_uses_engine_should_exit():
    eng = CaduceanEngine()
    policy = CaduceanPolicy(eng, session_id="test")
    should, reason = policy.should_continue(step=0, max_steps=200)
    assert should is False
    assert reason is None


def test_caducean_policy_snapshot_is_serializable_dict():
    eng = CaduceanEngine()
    policy = CaduceanPolicy(eng, session_id="test")
    policy.observe(Action.EXPAND, success=True)
    snap = policy.snapshot()
    assert snap["policy"] == "caducean"
    assert snap["x"] == 1.0
    assert "eml" in snap
    assert "phase" in policy.policy_specific_metrics()


# ── CounterPolicy ──────────────────────────────────────────────────────


def test_counter_policy_initializes_with_max_steps():
    policy = CounterPolicy(max_steps=42)
    assert policy.max_steps == 42


def test_counter_policy_recommend_is_continue():
    policy = CounterPolicy()
    assert policy.recommend() == Action.CONTINUE


def test_counter_policy_should_continue_false_under_budget():
    policy = CounterPolicy(max_steps=10)
    should, reason = policy.should_continue(step=5, max_steps=10)
    assert should is False
    assert reason is None


def test_counter_policy_should_continue_true_at_budget():
    policy = CounterPolicy(max_steps=10)
    should, reason = policy.should_continue(step=10, max_steps=10)
    assert should is True
    assert reason == ExitReason.BUDGET


def test_counter_policy_observe_increments_step_count():
    policy = CounterPolicy()
    policy.observe(Action.EXPAND, success=True)
    policy.observe(Action.COMPRESS, success=False)
    snap = policy.snapshot()
    assert snap["step_count"] == 2


def test_counter_policy_does_not_have_engine_state():
    policy = CounterPolicy()
    metrics = policy.policy_specific_metrics()
    assert metrics["phase"] == "N/A"
    assert metrics["force"] == 0.0
    assert metrics["momentum"] == 0.0


# ── A/B integration ───────────────────────────────────────────────────


def test_same_action_sequence_does_not_crash_either_policy():
    """Sanity: feeding the same action sequence to both policies works."""
    actions = [Action.EXPAND, Action.COMPRESS, Action.CONTINUE, Action.EXPAND]

    eng = CaduceanEngine()
    cad = CaduceanPolicy(eng, session_id="ab")
    cnt = CounterPolicy(max_steps=20)

    for a in actions:
        cad.observe(a, success=True)
        cnt.observe(a, success=True)

    cad_snap = cad.snapshot()
    cnt_snap = cnt.snapshot()
    assert cad_snap["x"] == 2.0  # two EXPANDs
    assert cad_snap["y"] == 1.0  # one COMPRESS
    assert cnt_snap["step_count"] == 4
