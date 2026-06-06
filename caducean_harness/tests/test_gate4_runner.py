"""Tests for the Gate 4 runner.

v3.1 (2026-06-06): regression tests for the `Scenario.is_terminal_text`
mechanism. Triggered by the v3.0 cycle observation that
`caducean_gemma4 / invalid_action / seed=0` hit BUDGET because the engine
had no way to recognize a literal-text response (no <action> tags) as
the scenario's success criterion. See `gate4_runner.py` for the fix.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Make the harness dir importable (gate4_runner imports env_loader
# at module level; the conftest only sets up caducean_kernel/src and
# caducean_harness root, not the harness dir itself).
_HARNESS = Path(__file__).resolve().parents[1]
if str(_HARNESS) not in sys.path:
    sys.path.insert(0, str(_HARNESS))

from gate4_runner import (  # noqa: E402
    SCENARIOS,
    Scenario,
    _is_literal_response,
    _never_terminal,
)


# ── _never_terminal default ──────────────────────────────────────────────


def test_default_is_terminal_text_is_never_terminal():
    """A bare Scenario defaults to never-terminal (let the loop run its course)."""
    s = Scenario(name="x", task="t", budget=4, expected="e")
    assert s.is_terminal_text("NOT_AN_ACTION") is False
    assert s.is_terminal_text("<expand>hi</expand>") is False
    assert s.is_terminal_text("<done/>") is False
    assert s.is_terminal_text("") is False
    assert s.is_terminal_text("literally anything") is False


# ── _is_literal_response predicate ──────────────────────────────────────


def test_is_literal_response_true_for_bare_text():
    """No <action>/<expand>/<compress>/<done> tags -> True (terminal)."""
    assert _is_literal_response("NOT_AN_ACTION") is True
    assert _is_literal_response("not_an_action") is True
    assert _is_literal_response("Hello world") is True
    assert _is_literal_response("  some literal text  ") is True
    assert _is_literal_response("12345") is True


def test_is_literal_response_false_when_tags_present():
    """Any action tag in the text -> False (model is still iterating)."""
    assert _is_literal_response("<expand>hi</expand>") is False
    assert _is_literal_response("<done/>") is False
    assert _is_literal_response("<done>") is False
    assert _is_literal_response("<action>x</action>") is False
    assert _is_literal_response("<compress>review</compress>") is False
    # Mixed: literal text + tag -> still iterating, NOT terminal
    assert _is_literal_response("NOT_AN_ACTION <expand>more</expand>") is False
    # Case-insensitive (defensive — tags are usually lowercase anyway)
    assert _is_literal_response("<EXPAND>x</EXPAND>") is False


def test_is_literal_response_false_for_empty():
    """Empty / whitespace-only text is NOT a terminal answer (model errored)."""
    assert _is_literal_response("") is False
    assert _is_literal_response("   ") is False
    assert _is_literal_response("\n\n\t") is False


# ── Scenario wiring ─────────────────────────────────────────────────────


def test_invalid_action_scenario_uses_literal_response():
    """The invalid_action scenario must be wired to _is_literal_response."""
    inv = next(s for s in SCENARIOS if s.name == "invalid_action")
    assert inv.is_terminal_text is _is_literal_response


def test_other_scenarios_default_to_never_terminal():
    """All scenarios other than invalid_action keep the never-terminal default.

    This is the regression-safety check: we don't want the v3.1 fix to
    accidentally turn literal-text responses into NATURAL exits on
    scenarios that expect a <done/> signal.
    """
    expected_default = _never_terminal
    others = [s for s in SCENARIOS if s.name != "invalid_action"]
    assert len(others) >= 6, f"expected at least 6 other scenarios, got {len(others)}"
    for s in others:
        assert s.is_terminal_text is expected_default, (
            f"scenario {s.name!r} should default to _never_terminal, "
            f"got {s.is_terminal_text!r}"
        )
        # And sanity-check the default behaves: no input is terminal
        assert s.is_terminal_text("literally anything goes") is False


# ── Mock step_fn: exercise the v3.1 path in run_trial ──────────────────


def test_run_trial_exits_natural_on_literal_response(monkeypatch):
    """Regression test: with the v3.1 fix, a trial that emits literal text
    on step 0 must exit NATURAL with steps=1, not BUDGET with steps=4.

    This is the exact failure that triggered the fix
    (caducean_gemma4 / invalid_action / seed=0, v3.0 BUDGET).
    """
    from gate4_runner import CONDITIONS, run_trial

    # Find a condition (use the first caducean one; the bug was policy-agnostic)
    cond = next(c for c in CONDITIONS if c["policy"] == "caducean")
    inv = next(s for s in SCENARIOS if s.name == "invalid_action")

    # Build a fake step_fn that always returns literal "NOT_AN_ACTION"
    def fake_step_fn(obs):
        return {
            "text": "NOT_AN_ACTION",
            "x": 0,
            "y": 0,
            "is_done": False,  # <-- critical: no <done/> tag
            "latency_s": 0.0,
        }

    # Monkey-patch make_step_fn so run_trial uses our fake
    import gate4_runner as gr

    monkeypatch.setattr(
        gr, "make_step_fn", lambda task, cfg, use_engine, get_signal: fake_step_fn
    )

    result = run_trial(cond, inv, seed=0)

    # v3.1 expectation: exits NATURAL on step 0 because _is_literal_response
    # recognizes the literal-text answer. Without the fix, exit_reason is BUDGET.
    assert result.exit_reason == "NATURAL", (
        f"v3.1 regression: expected NATURAL, got {result.exit_reason}. "
        f"x={result.x} y={result.y} steps={result.steps}"
    )
    assert result.steps == 1, f"expected steps=1, got {result.steps}"
    assert result.is_done_emitted is True, (
        "is_done_emitted should be True (set by the v3.1 path)"
    )
    assert result.x == 0
    assert result.y == 0


def test_run_trial_does_not_exit_on_tagged_response(monkeypatch):
    """Sanity check: a response WITH tags must NOT trigger the
    is_terminal_text path. (Regression: we don't want the fix to break
    the normal <expand>/<done/> flow.)"""
    from gate4_runner import CONDITIONS, run_trial

    cond = next(c for c in CONDITIONS if c["policy"] == "counter")
    inv = next(s for s in SCENARIOS if s.name == "invalid_action")

    step_n = [0]

    def fake_step_fn(obs):
        step_n[0] += 1
        if step_n[0] < 3:
            return {
                "text": "<expand>still iterating</expand>",
                "x": 1,
                "y": 0,
                "is_done": False,
                "latency_s": 0.0,
            }
        # Never reach <done/> — counter has no exit, so BUDGET at 4
        return {
            "text": "<expand>still iterating</expand>",
            "x": 1,
            "y": 0,
            "is_done": False,
            "latency_s": 0.0,
        }

    import gate4_runner as gr

    monkeypatch.setattr(
        gr, "make_step_fn", lambda task, cfg, use_engine, get_signal: fake_step_fn
    )

    result = run_trial(cond, inv, seed=0)

    # Counter with tagged responses + no <done/> -> BUDGET.
    # The v3.1 path did NOT fire (text has tags), so the loop ran to budget.
    assert result.exit_reason == "BUDGET"
    assert result.steps == 4


# ── v3.1.5: topological charge Q(t) categorization (gate4_limitations_analyzer) ──


def test_compute_q_basic():
    """Q = (x - y) / (x + y + 1). Edge cases."""
    from gate4_limitations_analyzer import compute_q

    assert compute_q(0, 0) == 0.0
    assert abs(compute_q(10, 10) - 0.0) < 1e-9
    # Pure expansion approaches +1
    assert abs(compute_q(100, 0) - 100 / 101) < 1e-9
    # Pure compression approaches -1
    assert abs(compute_q(0, 100) - (-100 / 101)) < 1e-9
    # Imbalanced
    assert abs(compute_q(20, 10) - 10 / 31) < 1e-9


def test_categorize_trial_topo_violation():
    """Trials with |Q| > 0.85 must classify as TOPO_VIOLATION.

    Regression: in v3.0 all 3 BUDGET failures had this signature. The
    pre-v3.1.5 categorize_trial would have called them STUCK or MIXED,
    hiding the underlying topological cause.
    """
    from gate4_limitations_analyzer import categorize_trial

    # Lone expansion kink: x=100, y=0 -> Q=0.99
    topo = {
        "trajectory": [
            {"x_delta": 50, "y_delta": 0, "x_cum": 50, "y_cum": 0},
            {"x_delta": 50, "y_delta": 0, "x_cum": 100, "y_cum": 0},
        ]
    }
    assert categorize_trial(topo) == "TOPO_VIOLATION"

    # Lone antikink: x=0, y=100 -> Q=-0.99
    antitopo = {
        "trajectory": [
            {"x_delta": 0, "y_delta": 50, "x_cum": 0, "y_cum": 50},
            {"x_delta": 0, "y_delta": 50, "x_cum": 0, "y_cum": 100},
        ]
    }
    assert categorize_trial(antitopo) == "TOPO_VIOLATION"

    # Boundary: Q=0.87 should still be a violation
    boundary = {
        "trajectory": [
            {"x_delta": 50, "y_delta": 3, "x_cum": 50, "y_cum": 3},
        ]
    }
    assert categorize_trial(boundary) == "TOPO_VIOLATION"

    # Just below threshold: Q=0.75 -> not a violation
    # Should fall through to other categories (this case has avg=11, last>0, so GENUINE_LONG)
    just_below = {
        "trajectory": [
            {"x_delta": 10, "y_delta": 1, "x_cum": 10, "y_cum": 1},
        ]
    }
    # Q=9/12=0.75 (not violation); avg=11; last>0; avg>=5 -> GENUINE_LONG
    from gate4_limitations_analyzer import categorize_trial as ct

    assert ct(just_below) == "GENUINE_LONG"


def test_categorize_trial_v3_observed_failures_classify_as_topo():
    """All 3 v3.0 BUDGET failures (different scenarios, different models) had
    |Q| > 0.85. Confirm the new category catches them — this is the
    'one principle explains three failures' result."""
    from gate4_limitations_analyzer import categorize_trial

    # f1: caducean_gemma4 / invalid_action / seed=0 (x=47, y=0, 4 steps)
    f1 = {
        "trajectory": [
            {"x_delta": 0, "y_delta": 0, "x_cum": 0, "y_cum": 0},
        ]
        + [
            {"x_delta": 13, "y_delta": 0, "x_cum": 13 * i, "y_cum": 0}
            for i in range(1, 4)
        ]
    }
    # f2: counter_gemma4 / api_refactor / seed=1 (x=536, y=0, 10 steps)
    f2 = {
        "trajectory": [
            {"x_delta": 55, "y_delta": 0, "x_cum": (i + 1) * 55, "y_cum": 0}
            for i in range(10)
        ]
    }
    # f3: counter_gemma4 / error_injection / seed=1 (x=241, y=16, 8 steps)
    f3 = {
        "trajectory": [
            {"x_delta": 30, "y_delta": 2, "x_cum": 30 * (i + 1), "y_cum": 2 * (i + 1)}
            for i in range(8)
        ]
    }
    for i, f in enumerate([f1, f2, f3], 1):
        cat = categorize_trial(f)
        assert cat == "TOPO_VIOLATION", (
            f"failure {i} should be TOPO_VIOLATION, got {cat}"
        )


def test_compute_q_trajectory_length_matches_traj():
    """Q trajectory has the same length as the input trajectory."""
    from gate4_limitations_analyzer import compute_q_trajectory

    traj = [
        {"x_cum": 0, "y_cum": 0},
        {"x_cum": 5, "y_cum": 0},
        {"x_cum": 10, "y_cum": 2},
        {"x_cum": 10, "y_cum": 10},
    ]
    q_traj = compute_q_trajectory({"trajectory": traj})
    assert len(q_traj) == len(traj)
    # Last step is balanced -> Q=0
    assert q_traj[-1] == 0.0
    # Step 1 is pure expansion
    assert abs(q_traj[1] - 5 / 6) < 1e-9
