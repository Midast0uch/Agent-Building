"""Hand-crafted tests probing specific physics claims from the analysis doc.

Each test corresponds to a section/chapter of `docs/caducean-engine-deep-analysis.md`.
These are the regression tests for the engine's mathematical guarantees.
"""

from __future__ import annotations

import math

import pytest

from caducean_kernel import (
    Action,
    CaduceanConfig,
    CaduceanEngine,
    CaduceanState,
    ExitReason,
)


# ── Ch. 2.2: Duffing potential and force ───────────────────────────────


def test_duffing_force_zero_at_fixed_points():
    """F(u*) = 0 at the three fixed points: u* = 0, ±sqrt(a/b) = ±1."""
    eng = CaduceanEngine()
    assert eng.duffing_force(0.0) == pytest.approx(0.0)
    assert eng.duffing_force(1.0) == pytest.approx(0.0)
    assert eng.duffing_force(-1.0) == pytest.approx(0.0)


def test_duffing_force_pushes_toward_nearest_attractor():
    """F(u) < 0 in (-1, 0): pushes toward -1. F(u) > 0 in (0, 1): pushes toward +1."""
    eng = CaduceanEngine()
    for u in [-0.9, -0.5, -0.1]:
        assert eng.duffing_force(u) < 0, (
            f"u={u}: expected F<0, got {eng.duffing_force(u)}"
        )
    for u in [0.1, 0.5, 0.9]:
        assert eng.duffing_force(u) > 0, (
            f"u={u}: expected F>0, got {eng.duffing_force(u)}"
        )


def test_duffing_force_reverses_beyond_attractor():
    """Past |u| > 1, F reverses sign — the system 'pushes back' toward the well."""
    eng = CaduceanEngine()
    assert eng.duffing_force(1.5) < 0  # past +1, F<0 (push back toward +1)
    assert eng.duffing_force(-1.5) > 0  # past -1, F>0 (push back toward -1)


# ── Ch. 2.3: Three recommendation zones ────────────────────────────────


def test_zone1_returns_balance_aware_action():
    """In Zone 1 (near equilibrium), recommendation depends on balance."""
    eng = CaduceanEngine()
    # balance > 1.0 -> over-exploring -> COMPRESS
    eng.init_session("s", start=CaduceanState(u=0.05, xi=0.1, balance=1.5))
    assert eng.recommend("s") == Action.COMPRESS
    # balance < 1.0 -> under-exploring -> EXPAND
    eng.init_session("s", start=CaduceanState(u=0.05, xi=0.1, balance=0.5))
    assert eng.recommend("s") == Action.EXPAND


def test_zone2_returns_force_aware_action():
    """In Zone 2, the recommendation follows the Duffing force direction."""
    eng = CaduceanEngine()
    # u in (0, 1): F>0 -> COMPRESS
    eng.init_session("s", start=CaduceanState(u=0.5, xi=2.0))
    assert eng.recommend("s") == Action.COMPRESS
    # u in (-1, 0): F<0 -> EXPAND
    eng.init_session("s", start=CaduceanState(u=-0.5, xi=2.0))
    assert eng.recommend("s") == Action.EXPAND


def test_zone3_returns_continue_at_attractor():
    """At the stable attractor (u=±1), F=0 which falls in the neutral band -> CONTINUE."""
    eng = CaduceanEngine()
    eng.init_session("s", start=CaduceanState(u=1.0, xi=2.0))
    assert eng.recommend("s") == Action.CONTINUE
    eng.init_session("s", start=CaduceanState(u=-1.0, xi=2.0))
    assert eng.recommend("s") == Action.CONTINUE


# ── Ch. 2.4: Update rules ──────────────────────────────────────────────


def test_phase_advances_even_under_continue():
    """CONTINUE does not change x/y/u, but xi still advances (the clock never stops)."""
    eng = CaduceanEngine()
    eng.init_session("s", start=CaduceanState(xi=1.0, u=0.5, s=0.35))
    before_x = eng.get_state("s").x
    before_y = eng.get_state("s").y
    before_u = eng.get_state("s").u
    eng.update("s", Action.CONTINUE, balance=1.0)
    s = eng.get_state("s")
    assert s.x == before_x
    assert s.y == before_y
    assert s.u == before_u
    assert s.xi == pytest.approx((1.0 + 0.35) % (2 * math.pi))


def test_phase_wraps_into_canonical_range():
    """After many updates, xi stays in [0, 2pi)."""
    eng = CaduceanEngine()
    eng.init_session("s", start=CaduceanState(xi=6.0, u=0.0, s=1.0))
    for _ in range(100):
        eng.update("s", Action.CONTINUE, balance=2.0)
    s = eng.get_state("s")
    assert 0.0 <= s.xi < 2 * math.pi


# ── Ch. 2.6: Lyapunov stability (restoring force) ─────────────────────


def test_lyapunov_decay_single_perturbation():
    """A single perturbation back toward u=0 is followed by force pushing toward ±1.

    We can't measure the full Lyapunov decay rate without trajectory data, but
    we can verify the *direction* of the force is correct.
    """
    eng = CaduceanEngine()
    # Perturb to u=1.4 (past attractor): F should be negative (push back)
    F = eng.duffing_force(1.4)
    assert F < 0
    # The next update at u=1.4 with COMPRESS action would: y += 1; u -= s*sin(xi)
    # We don't fix the dynamics here — just verify the force direction is right.
    eng.init_session("s", start=CaduceanState(u=1.4, xi=0.0))
    assert eng.duffing_force(eng.get_state("s").u) < 0


def test_balanced_loop_eventually_reaches_consolidation_phase():
    """A balanced workload (alternating expand/compress) advances xi far enough
    that the engine eventually enters the consolidation phase (xi >= 3pi/2)."""
    eng = CaduceanEngine(config=CaduceanConfig(s=0.5))  # large s for fast advance
    eng.init_session("s")
    for i in range(50):
        action = Action.EXPAND if i % 2 == 0 else Action.COMPRESS
        eng.update("s", action, balance=1.0)
    state = eng.get_state("s")
    # After 50 balanced steps with s=0.5, xi should have advanced by 50*0.5 = 25 rad
    # (modulo 2pi = ~6.28, so 25 / 6.28 ≈ 4 full cycles)
    # We should definitely be past 3pi/2 in some cycle
    assert state.xi >= 3 * math.pi / 2  # at least one moment in consolidation


# ── Ch. 2.7: Limit cycle emergence ────────────────────────────────────


def test_balanced_workload_yields_bounded_u():
    """After many balanced steps, |u| should remain bounded (no exponential blow-up)."""
    eng = CaduceanEngine(config=CaduceanConfig(s=0.35))
    eng.init_session("s")
    for i in range(100):
        action = Action.EXPAND if i % 2 == 0 else Action.COMPRESS
        eng.update("s", action, balance=1.0)
    # Duffing guarantees |u| doesn't blow up — keep it under, say, 2.0
    state = eng.get_state("s")
    assert abs(state.u) < 2.0, f"|u|={state.u} — should be bounded"


def test_consistent_failure_does_not_diverge():
    """Even with 50 consecutive failed EXPAND actions, |u| should stay bounded."""
    eng = CaduceanEngine()
    eng.init_session("s")
    for _ in range(50):
        eng.update(
            "s", Action.EXPAND, balance=1.0
        )  # failure doesn't change update rules
    state = eng.get_state("s")
    assert abs(state.u) < 5.0  # Duffing is bounded; allow generous margin


# ── Ch. 4.2: Exit conditions ──────────────────────────────────────────


def test_natural_exit_xi_and_u_and_steps():
    """NATURAL exit requires all three: xi >= 3pi/2, |u| < threshold, steps > 5."""
    eng = CaduceanEngine()
    # Missing one: large u
    eng.init_session("s1", start=CaduceanState(xi=5.0, u=0.5))
    should, reason = eng.should_exit("s1", step_count=20, absolute_max=200)
    assert should is False  # |u| too high
    # Missing one: low steps
    eng.init_session("s2", start=CaduceanState(xi=5.0, u=0.1))
    should, reason = eng.should_exit("s2", step_count=3, absolute_max=200)
    assert should is False  # steps too low
    # All three present
    eng.init_session("s3", start=CaduceanState(xi=5.0, u=0.1))
    should, reason = eng.should_exit("s3", step_count=20, absolute_max=200)
    assert should is True
    assert reason == ExitReason.NATURAL


def test_budget_always_fires_at_absolute_max():
    """BUDGET exit is the safety net — but NATURAL and COMPRESSED are checked first."""
    eng = CaduceanEngine()
    # States that DON'T trigger NATURAL or COMPRESSED before step = absolute_max:
    # - xi < 3pi/2 OR |u| >= 0.20 (NATURAL fails)
    # - x = 0 OR y/x <= compress_ratio_threshold OR EML >= eml_min (COMPRESSED fails)
    # - step_count >= absolute_max (BUDGET fires)
    for xi, u, x, y in [
        (0.0, 0.0, 0, 0),  # zero state, no compress candidate
        (3.0, 0.5, 5, 5),  # mid-phase, balanced x/y
        (5.5, 1.4, 5, 5),  # past consolidation but |u| too high
    ]:
        eng.init_session("s", start=CaduceanState(x=x, y=y, xi=xi, u=u))
        should, reason = eng.should_exit("s", step_count=200, absolute_max=200)
        assert reason == ExitReason.BUDGET, (
            f"xi={xi}, u={u}: expected BUDGET, got {reason}"
        )
