"""Workload tests: determinism, length, action values."""

from __future__ import annotations

import pytest

from caducean_kernel import Action
from caducean_harness.workloads import (
    DEFAULT_SEEDS,
    Tier,
    WORKLOADS,
    list_workloads,
)


def test_all_workloads_have_unique_names():
    names = list(WORKLOADS.keys())
    assert len(names) == len(set(names))


def test_all_workloads_have_tier():
    for name, spec in WORKLOADS.items():
        assert spec.tier in Tier, f"{name} has invalid tier"


def test_default_seeds_is_non_empty_and_ints():
    assert len(DEFAULT_SEEDS) >= 3
    assert all(isinstance(s, int) for s in DEFAULT_SEEDS)


def test_list_workloads_all_returns_all():
    assert set(list_workloads()) == set(WORKLOADS.keys())


def test_list_workloads_filters_by_tier():
    short = set(list_workloads(Tier.SHORT))
    mid = set(list_workloads(Tier.MID))
    long_ = set(list_workloads(Tier.LONG))
    # No overlap between tiers
    assert short.isdisjoint(mid)
    assert short.isdisjoint(long_)
    assert mid.isdisjoint(long_)
    # All accounted for
    assert short | mid | long_ == set(WORKLOADS.keys())


@pytest.mark.parametrize("workload_name", list(WORKLOADS.keys()))
def test_workload_produces_only_known_actions(workload_name):
    spec = WORKLOADS[workload_name]
    for seed in DEFAULT_SEEDS:
        obs = list(spec.generator(seed, spec.length))
        for action, _ in obs:
            assert action in Action, f"{workload_name} produced invalid action {action}"


@pytest.mark.parametrize("workload_name", list(WORKLOADS.keys()))
def test_workload_is_deterministic(workload_name):
    """Same (workload_name, seed) always produces the same sequence."""
    spec = WORKLOADS[workload_name]
    for seed in DEFAULT_SEEDS:
        seq1 = list(spec.generator(seed, spec.length))
        seq2 = list(spec.generator(seed, spec.length))
        assert seq1 == seq2, f"{workload_name} seed={seed} not deterministic"


@pytest.mark.parametrize("workload_name", list(WORKLOADS.keys()))
def test_workload_is_seed_dependent(workload_name):
    """Different seeds produce different sequences (for workloads that use rng)."""
    spec = WORKLOADS[workload_name]
    seqs = [tuple(spec.generator(seed, spec.length)) for seed in DEFAULT_SEEDS]
    # At least two of the seeds should produce different sequences.
    # (This is a soft check — the hand-crafted workloads like natural_completion
    # might be identical across seeds, but most should vary.)
    if workload_name in (
        "natural_completion",
        "circular_deadlock",
        "recovery_short",
        "long_natural_complete",
        "oscillating_short",
    ):
        # These are hand-crafted (no rng); skip
        return
    assert len(set(seqs)) > 1, (
        f"{workload_name} produces identical sequence for all seeds"
    )


def test_tier_distribution_is_reasonable():
    """Each tier should have at least 2 workloads for meaningful aggregation."""
    for tier in Tier:
        n = sum(1 for s in WORKLOADS.values() if s.tier == tier)
        assert n >= 2, f"tier {tier.name} has only {n} workload(s)"


def test_expected_x_y_ratio_is_valid():
    for name, spec in WORKLOADS.items():
        lo, hi = spec.expected_x_y_ratio
        assert lo <= hi, f"{name}: expected_x_y_ratio invalid (lo={lo}, hi={hi})"
        assert 0.0 <= lo and hi <= 100.0, f"{name}: ratio out of reasonable range"


def test_expected_exit_within_steps_reasonable():
    for name, spec in WORKLOADS.items():
        assert spec.expected_exit_within_steps >= spec.length, (
            f"{name}: expected_exit_within_steps ({spec.expected_exit_within_steps}) "
            f"< length ({spec.length}) — workload would always fail"
        )
