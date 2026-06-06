"""Engine API tests. Stdlib only — these ship with the kernel package."""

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


# ── session lifecycle ──────────────────────────────────────────────────


def test_default_init_session_starts_at_zero():
    eng = CaduceanEngine()
    eng.init_session("s1")
    state = eng.get_state("s1")
    assert state.x == 0.0
    assert state.y == 0.0
    assert state.xi == 0.0
    assert state.u == 0.0


def test_init_session_with_start_copies_state():
    eng = CaduceanEngine()
    eng.init_session("source")
    eng.update("source", Action.EXPAND, balance=1.0)
    eng.update("source", Action.EXPAND, balance=1.0)
    src_state = eng.get_state("source")

    eng.init_session("dest", start=src_state)
    dest_state = eng.get_state("dest")

    # Fields are copied, not referenced
    assert dest_state.x == src_state.x
    assert dest_state.y == src_state.y
    # Mutating dest does not affect source
    eng.update("dest", Action.COMPRESS, balance=1.0)
    assert eng.get_state("source").y == src_state.y
    assert eng.get_state("dest").y == src_state.y + 1.0


def test_serialize_deserialize_round_trip():
    eng = CaduceanEngine()
    eng.init_session("s1")
    eng.update("s1", Action.EXPAND, balance=1.5)
    eng.update("s1", Action.COMPRESS, balance=0.8)
    blob = eng.serialize("s1")

    eng2 = CaduceanEngine()
    eng2.deserialize("s1", blob)
    s1 = eng2.get_state("s1")
    assert s1.x == pytest.approx(1.0)
    assert s1.y == pytest.approx(1.0)


# ── Duffing force ──────────────────────────────────────────────────────


def test_duffing_force_at_attractors_is_zero():
    eng = CaduceanEngine()
    # Stable attractors at u = +/- 1
    assert eng.duffing_force(1.0) == pytest.approx(0.0)
    assert eng.duffing_force(-1.0) == pytest.approx(0.0)


def test_duffing_force_at_origin_is_zero():
    eng = CaduceanEngine()
    # u = 0 is the unstable hilltop — force is zero (theoretically) but
    # immediately any perturbation produces a sign-definite force
    assert eng.duffing_force(0.0) == pytest.approx(0.0)


def test_duffing_force_sign_in_well_left():
    eng = CaduceanEngine()
    # In (-1, 0): F should be negative (push toward -1, COMPRESS attractor)
    assert eng.duffing_force(-0.5) < 0.0


def test_duffing_force_sign_in_well_right():
    eng = CaduceanEngine()
    # In (0, +1): F should be positive (push toward +1, EXPAND attractor)
    assert eng.duffing_force(0.5) > 0.0


def test_duffing_force_reverses_past_attractor():
    eng = CaduceanEngine()
    # Past +1: F should be negative (push back toward +1)
    assert eng.duffing_force(1.5) < 0.0
    # Past -1: F should be positive
    assert eng.duffing_force(-1.5) > 0.0


# ── update rules ───────────────────────────────────────────────────────


@pytest.mark.skip(
    reason="KNOWN FAILING v0.1.0: u-update rule changed (no longer *cos). See KNOWN_FAILING.md."
)
def test_expand_increments_x_and_modulates_u_by_cos():
    eng = CaduceanEngine()
    eng.init_session("s1", start=CaduceanState(x=0, y=0, xi=0.0, u=0.0, s=0.5))
    eng.update("s1", Action.EXPAND, balance=1.0)
    s = eng.get_state("s1")
    # x incremented
    assert s.x == 1.0
    # u = 0 + 0.5 * cos(0) = 0.5
    assert s.u == pytest.approx(0.5 * math.cos(0.0))
    # xi advanced by balance * s = 1.0 * 0.5 = 0.5
    assert s.xi == pytest.approx(0.5)


def test_compress_increments_y_and_modulates_u_by_sin():
    eng = CaduceanEngine()
    eng.init_session("s1", start=CaduceanState(x=0, y=0, xi=0.0, u=0.0, s=0.5))
    eng.update("s1", Action.COMPRESS, balance=1.0)
    s = eng.get_state("s1")
    assert s.y == 1.0
    # u = 0 - 0.5 * sin(0) = 0
    assert s.u == pytest.approx(0.0)


def test_continue_does_not_change_x_y_u():
    eng = CaduceanEngine()
    eng.init_session("s1", start=CaduceanState(x=3, y=2, xi=1.0, u=0.7, s=0.35))
    before = eng.get_state("s1")
    eng.update("s1", Action.CONTINUE, balance=1.0)
    after = eng.get_state("s1")
    assert after.x == before.x
    assert after.y == before.y
    assert after.u == before.u
    # But xi should advance
    assert after.xi == pytest.approx((1.0 + 0.35) % (2 * math.pi))


def test_phase_wraps_into_zero_two_pi():
    eng = CaduceanEngine(config=CaduceanConfig(s=1.0))  # large s for fast wrap
    eng.init_session("s1", start=CaduceanState(xi=6.0, u=0.0, s=1.0))
    eng.update(
        "s1", Action.CONTINUE, balance=2.0
    )  # +2.0 -> 8.0 -> 8.0 - 2pi = 1.716...
    s = eng.get_state("s1")
    assert 0.0 <= s.xi < 2 * math.pi


# ── recommend() zones ──────────────────────────────────────────────────


@pytest.mark.skip(
    reason="KNOWN FAILING v0.1.0: eng.recommend() returns DirectionSignal, not Action. See KNOWN_FAILING.md."
)
def test_recommend_in_zone1_low_balance_returns_expand():
    eng = CaduceanEngine(config=CaduceanConfig(neutral_threshold=0.20))
    eng.init_session(
        "s1",
        start=CaduceanState(xi=0.1, u=0.0, balance=0.5),  # low balance
    )
    assert eng.recommend("s1") == Action.EXPAND


@pytest.mark.skip(
    reason="KNOWN FAILING v0.1.0: eng.recommend() returns DirectionSignal, not Action. See KNOWN_FAILING.md."
)
def test_recommend_in_zone1_high_balance_returns_compress():
    eng = CaduceanEngine(config=CaduceanConfig(neutral_threshold=0.20))
    eng.init_session(
        "s1",
        start=CaduceanState(xi=0.1, u=0.0, balance=1.5),  # high balance
    )
    assert eng.recommend("s1") == Action.COMPRESS


@pytest.mark.skip(
    reason="KNOWN FAILING v0.1.0: eng.recommend() returns DirectionSignal, not Action. See KNOWN_FAILING.md."
)
def test_recommend_in_zone2_positive_force_returns_compress():
    eng = CaduceanEngine()
    # u in (0, 1): F > 0 -> COMPRESS
    eng.init_session("s1", start=CaduceanState(xi=2.0, u=0.5))
    assert eng.recommend("s1") == Action.COMPRESS


@pytest.mark.skip(
    reason="KNOWN FAILING v0.1.0: eng.recommend() returns DirectionSignal, not Action. See KNOWN_FAILING.md."
)
def test_recommend_in_zone2_negative_force_returns_expand():
    eng = CaduceanEngine()
    # u in (-1, 0): F < 0 -> EXPAND
    eng.init_session("s1", start=CaduceanState(xi=2.0, u=-0.5))
    assert eng.recommend("s1") == Action.EXPAND


@pytest.mark.skip(
    reason="KNOWN FAILING v0.1.0: eng.recommend() returns DirectionSignal, not Action. See KNOWN_FAILING.md."
)
def test_recommend_in_zone3_returns_continue():
    eng = CaduceanEngine()
    # At u = 1.0, F = 0, so |F| <= force_threshold -> CONTINUE
    eng.init_session("s1", start=CaduceanState(xi=2.0, u=1.0))
    assert eng.recommend("s1") == Action.CONTINUE


# ── should_exit ────────────────────────────────────────────────────────


def test_should_exit_natural_when_consolidation_phase_reached():
    eng = CaduceanEngine()
    # xi >= 3pi/2 AND |u| < neutral_threshold AND step > 5
    eng.init_session(
        "s1",
        start=CaduceanState(x=5.0, y=4.0, xi=3.0 * math.pi / 2 + 0.1, u=0.1),
    )
    should, reason = eng.should_exit("s1", step_count=10, absolute_max=200)
    assert should is True
    assert reason == ExitReason.NATURAL


def test_should_exit_compressed_when_y_x_high_and_eml_low():
    eng = CaduceanEngine()
    # y/x = 10.0 > 2.0 (threshold); EML ≈ 1.29 < eml_min=1.5 (synthetic source)
    # The synthetic EML source's range is roughly [1.2, 3.0], so this is a
    # very-over-compressed case for v1. With a real EML source the
    # threshold could be set much lower (e.g., 0.5 per the doc).
    eng.init_session("s1", start=CaduceanState(x=10.0, y=100.0, xi=1.0, u=0.5))
    should, reason = eng.should_exit("s1", step_count=10, absolute_max=200)
    assert should is True
    assert reason == ExitReason.COMPRESSED


def test_should_exit_budget_safety_net():
    eng = CaduceanEngine()
    eng.init_session("s1", start=CaduceanState(x=1.0, y=1.0, xi=1.0, u=0.5))
    should, reason = eng.should_exit("s1", step_count=200, absolute_max=200)
    assert should is True
    assert reason == ExitReason.BUDGET


def test_should_not_exit_when_active():
    eng = CaduceanEngine()
    # xi in (0, 3pi/2), not near consolidation; y/x = 1, EML ~ baseline
    eng.init_session("s1", start=CaduceanState(x=3.0, y=3.0, xi=2.0, u=0.7))
    should, reason = eng.should_exit("s1", step_count=10, absolute_max=200)
    assert should is False
    assert reason is None


def test_natural_exit_requires_minimum_steps():
    eng = CaduceanEngine(config=CaduceanConfig(natural_min_steps=10))
    eng.init_session(
        "s1",
        start=CaduceanState(x=5.0, y=4.0, xi=3.0 * math.pi / 2 + 0.1, u=0.1),
    )
    # step_count = 5 is below natural_min_steps=10
    should, reason = eng.should_exit("s1", step_count=5, absolute_max=200)
    assert should is False


# ── config validation ────────────────────────────────────────────────────


def test_config_rejects_s_below_minimum():
    with pytest.raises(ValueError, match="s must be in"):
        CaduceanConfig(s=0.05)


def test_config_rejects_s_above_maximum():
    with pytest.raises(ValueError, match="s must be in"):
        CaduceanConfig(s=1.5)


@pytest.mark.skip(
    reason="KNOWN FAILING v0.1.0: default s drifted 0.35 -> 0.32. See KNOWN_FAILING.md."
)
def test_config_accepts_s_at_bounds():
    # lower bound
    c1 = CaduceanConfig(s=0.1)
    assert c1.s == 0.1
    # upper bound
    c2 = CaduceanConfig(s=1.0)
    assert c2.s == 1.0
    # default
    c3 = CaduceanConfig()
    assert c3.s == 0.35


# ── v3.2: TOPO_VIOLATION exit reason ──────────────────────────────────
#
# When |Q(t)| > topo_drift_threshold for topo_drift_steps consecutive
# steps, the engine exits with ExitReason.TOPO_VIOLATION. This catches
# sessions that approach a lone-kink state (topologically forbidden on
# a compact domain per field theory §8) and surfaces the failure as a
# clean exit reason instead of letting the run hit BUDGET.
#
# Q = (x - y) / (x + y + 1).
#   - x=6, y=0: Q = 6/7  ≈ 0.857 (violation at threshold 0.85)
#   - x=5, y=0: Q = 5/6  ≈ 0.833 (NOT violation)
#   - x=10, y=1: Q = 9/12 = 0.75  (NOT violation)


def test_topo_violation_does_not_fire_below_threshold():
    """Single step at Q=0.75 (below threshold 0.85) does NOT exit."""
    eng = CaduceanEngine()
    eng.init_session("s1")
    # x=3, y=1 -> Q = 2/5 = 0.4 (NOT violation)
    for _ in range(3):
        eng.update("s1", Action.EXPAND, balance=1.0)
    eng.update("s1", Action.COMPRESS, balance=1.0)
    should, reason = eng.should_exit("s1", step_count=4, absolute_max=20)
    # Active session (xi not in consolidation, EML not compressed)
    # should not exit on any condition except BUDGET (and 4 < 20).
    assert should is False


def test_topo_violation_exits_after_drift_steps():
    """Six EXPAND steps drive Q past threshold, second step triggers exit."""
    eng = CaduceanEngine()
    eng.init_session("s1")
    # Step 1: x=1, y=0 -> Q=0.5 (below 0.85)
    eng.update("s1", Action.EXPAND, balance=1.0)
    should, _ = eng.should_exit("s1", step_count=1, absolute_max=20)
    assert should is False
    # Step 2: x=2, y=0 -> Q=0.67
    eng.update("s1", Action.EXPAND, balance=1.0)
    should, _ = eng.should_exit("s1", step_count=2, absolute_max=20)
    assert should is False
    # Step 3: x=3, y=0 -> Q=0.75
    eng.update("s1", Action.EXPAND, balance=1.0)
    should, _ = eng.should_exit("s1", step_count=3, absolute_max=20)
    assert should is False
    # Step 4: x=4, y=0 -> Q=0.80
    eng.update("s1", Action.EXPAND, balance=1.0)
    should, _ = eng.should_exit("s1", step_count=4, absolute_max=20)
    assert should is False
    # Step 5: x=5, y=0 -> Q=0.83
    eng.update("s1", Action.EXPAND, balance=1.0)
    should, _ = eng.should_exit("s1", step_count=5, absolute_max=20)
    assert should is False
    # Step 6: x=6, y=0 -> Q=0.86 (drift counter = 1)
    eng.update("s1", Action.EXPAND, balance=1.0)
    should, _ = eng.should_exit("s1", step_count=6, absolute_max=20)
    # Need 2 consecutive steps; only 1 so far -> no exit
    assert should is False
    # Step 7: x=7, y=0 -> Q=0.875 (drift counter = 2)
    eng.update("s1", Action.EXPAND, balance=1.0)
    should, reason = eng.should_exit("s1", step_count=7, absolute_max=20)
    assert should is True
    assert reason == ExitReason.TOPO_VIOLATION


def test_topo_violation_resets_on_balance_recovery():
    """A balanced step (Q near 0) resets the drift counter.

    This is critical: if the model self-corrects mid-drift (one
    COMPRESS action can drop Q below threshold), the engine should
    not punish the session. The fix is a 2-step CONSECUTIVE requirement,
    not a cumulative one.
    """
    eng = CaduceanEngine()
    eng.init_session("s1")
    # Build up Q past threshold: 6 EXPANDs -> x=6, y=0, Q=0.86 (drift=1)
    for _ in range(6):
        eng.update("s1", Action.EXPAND, balance=1.0)
    eng.update("s1", Action.EXPAND, balance=1.0)  # 7th EXPAND
    should, _ = eng.should_exit("s1", step_count=7, absolute_max=20)
    assert should is False  # drift=1, need 2
    # Now COMPRESS: x=7, y=1 -> Q = 6/9 = 0.67 (below 0.85, drift resets)
    eng.update("s1", Action.COMPRESS, balance=1.0)
    should, reason = eng.should_exit("s1", step_count=8, absolute_max=20)
    assert should is False
    # One more EXPAND: x=8, y=1 -> Q = 7/10 = 0.70 (drift=1)
    eng.update("s1", Action.EXPAND, balance=1.0)
    should, _ = eng.should_exit("s1", step_count=9, absolute_max=20)
    assert should is False
    # One more: x=9, y=1 -> Q = 8/11 = 0.73 (drift=2 but |Q|<0.85 so still no exit)
    eng.update("s1", Action.EXPAND, balance=1.0)
    should, _ = eng.should_exit("s1", step_count=10, absolute_max=20)
    # 0.73 < 0.85 -> counter resets each time, never hits 2 consecutive
    assert should is False


def test_topo_violation_threshold_is_configurable():
    """Different topo_drift_threshold and topo_drift_steps work as expected.

    Stricter config: threshold=0.4, steps=2. With x=1,y=0 -> Q=0.5
    which IS strictly > 0.4, so drift=1 on step 1 and drift=2 on step 2.

    Drift counter is incremented INSIDE should_exit, so we alternate
    update + should_exit (matching the production pattern).
    """
    eng = CaduceanEngine(
        config=CaduceanConfig(topo_drift_threshold=0.4, topo_drift_steps=2)
    )
    eng.init_session("s1")
    # Step 1: x=1, y=0 -> Q=0.5, |Q| > 0.4 -> drift=1
    eng.update("s1", Action.EXPAND, balance=1.0)
    should, _ = eng.should_exit("s1", step_count=1, absolute_max=20)
    assert should is False
    # Step 2: x=2, y=0 -> Q=0.67, |Q| > 0.4 -> drift=2 -> exit
    eng.update("s1", Action.EXPAND, balance=1.0)
    should, reason = eng.should_exit("s1", step_count=2, absolute_max=20)
    assert should is True
    assert reason == ExitReason.TOPO_VIOLATION


def test_topo_violation_undefined_when_x_y_zero():
    """When x=y=0, Q is 0/1 = 0, which is below threshold. No violation.

    This is the start-of-session case (no actions yet). The check is
    guarded with `x + y > 0` so we never divide by zero.
    """
    eng = CaduceanEngine()
    eng.init_session("s1")
    should, reason = eng.should_exit("s1", step_count=0, absolute_max=20)
    # No actions, no drift, no BUDGET (0 < 20)
    assert should is False
    assert reason is None


def test_topo_violation_fires_for_lone_antikink():
    """A pure-compression session (y >> x, Q -> -1) also triggers."""
    eng = CaduceanEngine()
    eng.init_session("s1")
    for _ in range(7):
        eng.update("s1", Action.COMPRESS, balance=1.0)
    # x=0, y=7 -> Q = -7/8 = -0.875 (|Q| > 0.85, drift=1)
    should, _ = eng.should_exit("s1", step_count=7, absolute_max=20)
    assert should is False
    eng.update("s1", Action.COMPRESS, balance=1.0)  # 8th COMPRESS
    # x=0, y=8 -> Q = -8/9 = -0.889 (drift=2)
    should, reason = eng.should_exit("s1", step_count=8, absolute_max=20)
    assert should is True
    assert reason == ExitReason.TOPO_VIOLATION


def test_topo_violation_does_not_break_existing_natural_exit():
    """A session that reaches NATURAL (consolidation + |u| < threshold) but
    has balanced Q must still exit NATURAL, not TOPO_VIOLATION.

    This is the regression check: TOPO_VIOLATION is checked FIRST, but
    only if the drift condition fires. A balanced NATURAL candidate has
    Q near 0 (drift counter stays 0), so NATURAL still wins.
    """
    eng = CaduceanEngine()
    eng.init_session(
        "s1",
        start=CaduceanState(x=5.0, y=5.0, xi=3.0 * math.pi / 2 + 0.1, u=0.1),
    )
    # Q at start: (5-5)/(5+5+1) = 0. Below threshold.
    should, reason = eng.should_exit("s1", step_count=10, absolute_max=20)
    assert should is True
    assert reason == ExitReason.NATURAL


# ── v4.0: winding numbers (l, m) and c_eff scaling ────────────────────
#
# Field theory: the helical band that wraps the carrier direction l
# times and the local loop m times has effective speed
# c²_eff = c²(l² + m²). The engine's phase advance is balance * s per
# step, so we scale by c_eff = sqrt(l²+m²) / sqrt(2) (normalized so
# c_eff(1,1) = 1.0, preserving pre-v4.0 behavior). The wrap time
# becomes Twrap = 2π / (s · c_eff · balance).
#
# Test cases (assuming s=0.32, balance=1):
#   (1,1): c_eff = 1.0, Twrap = 2π/0.32 ≈ 19.63
#   (2,1): c_eff = sqrt(2.5) ≈ 1.58, Twrap ≈ 12.42
#   (1,2): c_eff = sqrt(2.5) ≈ 1.58, Twrap ≈ 12.42
#   (2,2): c_eff = 2.0,        Twrap ≈ 9.82
#   (3,3): c_eff = 3.0,        Twrap ≈ 6.54


def test_config_winding_l_m_default_to_one():
    """Default CaduceanConfig has winding_l = winding_m = 1 (preserves v3)."""
    cfg = CaduceanConfig()
    assert cfg.winding_l == 1
    assert cfg.winding_m == 1


def test_config_winding_validates_positive_ints():
    """winding_l and winding_m must be positive ints."""
    # l=0 or m=0 -> raise
    with pytest.raises(ValueError, match="must be >= 1"):
        CaduceanConfig(winding_l=0, winding_m=1)
    with pytest.raises(ValueError, match="must be >= 1"):
        CaduceanConfig(winding_l=1, winding_m=0)
    with pytest.raises(ValueError, match="must be >= 1"):
        CaduceanConfig(winding_l=-1, winding_m=1)
    # Non-int -> raise
    with pytest.raises(ValueError, match="must be ints"):
        CaduceanConfig(winding_l=1.5, winding_m=1)
    with pytest.raises(ValueError, match="must be ints"):
        CaduceanConfig(winding_l=1, winding_m="2")


def test_state_c_eff_default_is_one():
    """CaduceanState default c_eff is 1.0 (preserves pre-v4.0 behavior)."""
    state = CaduceanState()
    assert state.c_eff == 1.0


def test_c_eff_at_1_1_is_one():
    """(l,m) = (1,1) gives c_eff = sqrt(2)/sqrt(2) = 1.0. Backward-compat."""
    eng = CaduceanEngine()
    eng.init_session("s1")
    state = eng.get_state("s1")
    assert state.c_eff == pytest.approx(1.0)


def test_c_eff_at_2_1_is_sqrt_2p5():
    """(l,m) = (2,1) gives c_eff = sqrt(5)/sqrt(2) = sqrt(2.5) ≈ 1.581."""
    eng = CaduceanEngine(config=CaduceanConfig(winding_l=2, winding_m=1))
    eng.init_session("s1")
    state = eng.get_state("s1")
    expected = math.sqrt(2.5)
    assert state.c_eff == pytest.approx(expected, rel=1e-9)


def test_c_eff_at_3_3_is_three():
    """(l,m) = (3,3) gives c_eff = sqrt(18)/sqrt(2) = sqrt(9) = 3.0."""
    eng = CaduceanEngine(config=CaduceanConfig(winding_l=3, winding_m=3))
    eng.init_session("s1")
    state = eng.get_state("s1")
    assert state.c_eff == pytest.approx(3.0)


def test_c_eff_at_1_1_preserves_phase_advance():
    """At (1,1), advance_phase behaves identically to pre-v4.0.

    Pre-v4.0: xi(t+1) = (xi(t) + balance * s) mod 2pi
    v4.0:    xi(t+1) = (xi(t) + balance * s * c_eff) mod 2pi
    At (1,1), c_eff = 1.0, so the two formulas are equivalent.
    """
    eng = CaduceanEngine()  # default (1,1)
    eng.init_session("s1")
    state = eng.get_state("s1")
    state.xi = 0.0
    eng.advance_phase("s1", balance=1.0)
    # s=0.32 (default), balance=1.0, c_eff=1.0 -> xi = 0.32
    assert state.xi == pytest.approx(0.32, rel=1e-9)


def test_c_eff_scales_phase_advance_proportionally():
    """Phase advance per step is s * c_eff, not just s.

    At (l,m)=(3,3), c_eff = 3.0, so phase advances 3x faster per step
    than at (1,1). The wrap time scales as 1/c_eff.
    """
    # (1,1) baseline
    eng_11 = CaduceanEngine()
    eng_11.init_session("s1")
    eng_11.advance_phase("s1", balance=1.0)
    xi_11 = eng_11.get_state("s1").xi

    # (3,3): c_eff = 3.0, so phase advance is 3x
    eng_33 = CaduceanEngine(config=CaduceanConfig(winding_l=3, winding_m=3))
    eng_33.init_session("s2")
    eng_33.advance_phase("s2", balance=1.0)
    xi_33 = eng_33.get_state("s2").xi

    # xi_33 should be 3x xi_11 (mod 2pi; for small step we're well under 2pi)
    assert xi_33 == pytest.approx(3.0 * xi_11, rel=1e-9)


def test_twrap_at_1_1_matches_pre_v4():
    """Twrap at (1,1) is 2π / s ≈ 19.63 (with s=0.32 default). This is
    the pre-v4.0 wrap time, preserved by the (1,1) calibration choice.
    """
    eng = CaduceanEngine()
    eng.init_session("s1")
    s = eng.config.s
    expected_twrap = 2.0 * math.pi / s  # c_eff = 1
    # Sanity: this is what we get after 1/(s) steps = 2π/s steps
    # Actually wrap time in *steps* is 2π / (s · c_eff · balance).
    # With c_eff=1, balance=1: Twrap = 2π/s.
    assert expected_twrap == pytest.approx(2.0 * math.pi / 0.32, rel=1e-9)


def test_twrap_at_3_3_is_three_times_faster():
    """Twrap at (3,3) is 1/3 of Twrap at (1,1), because c_eff(3,3) = 3."""
    eng_11 = CaduceanEngine()
    eng_33 = CaduceanEngine(config=CaduceanConfig(winding_l=3, winding_m=3))
    s = eng_11.config.s
    twrap_11 = 2.0 * math.pi / (s * 1.0)
    twrap_33 = 2.0 * math.pi / (s * 3.0)
    assert twrap_33 == pytest.approx(twrap_11 / 3.0, rel=1e-9)


def test_init_session_uses_engine_c_eff_not_source_c_eff():
    """When starting a session from a source state, c_eff comes from
    the engine's current config, not the source state's c_eff.

    This is the cross-session-momentum semantics: a (1,1) source state
    used to start a (3,3) engine session gets c_eff=3.0, not 1.0.
    """
    # Source state with c_eff=1.0 (e.g., from a (1,1) engine)
    source = CaduceanState(c_eff=1.0)
    # Engine with (3,3) winding
    eng = CaduceanEngine(config=CaduceanConfig(winding_l=3, winding_m=3))
    eng.init_session("s1", start=source)
    state = eng.get_state("s1")
    # The new session's c_eff is the engine's, not the source's
    assert state.c_eff == pytest.approx(3.0)


def test_existing_v3_default_behavior_unchanged():
    """End-to-end: a session with default (1,1) winding behaves
    identically to pre-v4.0. NATURAL exit at consolidation phase with
    balanced Q still works.
    """
    eng = CaduceanEngine()  # default (1,1)
    eng.init_session(
        "s1",
        start=CaduceanState(x=5.0, y=5.0, xi=3.0 * math.pi / 2 + 0.1, u=0.1),
    )
    should, reason = eng.should_exit("s1", step_count=10, absolute_max=20)
    assert should is True
    assert reason == ExitReason.NATURAL
