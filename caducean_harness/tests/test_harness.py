"""Harness runner tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from caducean_kernel import (
    Action,
    CaduceanEngine,
    CaduceanPolicy,
    CounterPolicy,
    ExitReason,
)

from caducean_harness.harness import (
    make_policy_factory,
    run_batch,
    run_workload,
)
from caducean_harness.progress import RunResult
from caducean_harness.workloads import (
    DEFAULT_SEEDS,
    Tier,
    WORKLOADS,
    WorkloadSpec,
    list_workloads,
)


# ── policy factory ─────────────────────────────────────────────────────


def test_policy_factory_caducean_returns_fresh_engine():
    factory = make_policy_factory("caducean", session_id_prefix="t")
    p1 = factory(seed=42)
    p2 = factory(seed=42)
    # Each call returns a *fresh* policy (and engine) — no state leakage
    assert p1.name() == "caducean"
    assert p2.name() == "caducean"
    # Different engine instances
    cad1 = p1
    cad2 = p2
    assert cad1 is not cad2


def test_policy_factory_counter_works():
    factory = make_policy_factory("counter", session_id_prefix="t")
    p = factory(seed=42)
    assert p.name() == "counter"


def test_policy_factory_unknown_raises():
    factory = make_policy_factory("nonexistent", session_id_prefix="t")
    with pytest.raises(ValueError, match="unknown policy"):
        factory(seed=42)


# ── run_workload ───────────────────────────────────────────────────────


def test_run_workload_caducean_captures_trajectory():
    spec = WORKLOADS["short_burst"]
    factory = make_policy_factory("caducean", session_id_prefix="t")
    run = run_workload(spec, seed=42, policy_factory=factory)
    assert isinstance(run, RunResult)
    assert run.workload == "short_burst"
    assert run.policy == "caducean"
    assert run.seed == 42
    assert run.step_count > 0
    # Trajectory captured
    assert len(run.trajectory) == run.step_count
    # Each trajectory entry has the expected fields
    for entry in run.trajectory[:3]:
        assert "step" in entry
        assert "action" in entry
        assert "x" in entry
        assert "y" in entry
        assert "xi" in entry
        assert "u" in entry
        assert "eml" in entry
        assert "phase" in entry


def test_run_workload_counter_exits_budget():
    """Counter always exits BUDGET (the only path it knows)."""
    spec = WORKLOADS["balanced"]
    factory = make_policy_factory("counter", session_id_prefix="t")
    run = run_workload(spec, seed=42, policy_factory=factory, max_steps_override=50)
    assert run.exit_reason == int(ExitReason.BUDGET)
    assert run.step_count >= 1


def test_run_workload_respects_max_steps():
    """If the workload's last observation is earlier than max_steps, the run
    still terminates at the last observation (not at max_steps)."""
    spec = WorkloadSpec(
        name="custom_short",
        tier=Tier.SHORT,
        length=3,
        generator=lambda seed, length: iter([(Action.EXPAND, True)] * 3),
        expected_x_y_ratio=(0.0, 1.0),
        expected_exit_within_steps=10,
        natural_exit_required=True,
    )
    factory = make_policy_factory("counter", session_id_prefix="t")
    run = run_workload(spec, seed=42, policy_factory=factory, max_steps_override=50)
    assert run.step_count == 3  # not 50


# ── run_batch ──────────────────────────────────────────────────────────


def test_run_batch_writes_progress_files(output_dir: Path):
    json_path, md_path = run_batch(
        workload_names=["short_burst"],
        policy_names=["caducean", "counter"],
        seeds=[42],
        output_dir=output_dir,
        batch_id="batch-test",
        verbose=False,
    )
    assert json_path.exists()
    assert md_path.exists()
    parsed = json.loads(json_path.read_text(encoding="utf-8"))
    assert parsed["batch_id"] == "batch-test"
    assert parsed["n_runs"] == 2  # 1 workload x 1 seed x 2 policies


def test_run_batch_writes_per_run_traces(output_dir: Path):
    run_batch(
        workload_names=["short_burst", "balanced"],
        policy_names=["caducean", "counter"],
        seeds=[42, 137],
        output_dir=output_dir,
        batch_id="trace-test",
        verbose=False,
    )
    runs_dir = output_dir / "runs"
    assert runs_dir.exists()
    traces = list(runs_dir.glob("*.json"))
    # 2 workloads x 2 seeds x 2 policies = 8
    assert len(traces) == 8


def test_run_batch_correct_n_runs_count(output_dir: Path):
    json_path, _ = run_batch(
        workload_names=["short_burst", "oscillating_short", "balanced"],
        policy_names=["caducean", "counter"],
        seeds=[42, 137, 256],
        output_dir=output_dir,
        batch_id="count-test",
        verbose=False,
    )
    parsed = json.loads(json_path.read_text(encoding="utf-8"))
    # 3 workloads x 3 seeds x 2 policies = 18
    assert parsed["n_runs"] == 18


def test_run_batch_is_seed_deterministic(output_dir: Path):
    """Two batches with the same seeds produce the same step counts (caducean
    is fully deterministic; counter is too)."""
    run_batch(
        workload_names=["balanced"],
        policy_names=["caducean"],
        seeds=[42],
        output_dir=output_dir / "b1",
        batch_id="det-1",
        verbose=False,
    )
    run_batch(
        workload_names=["balanced"],
        policy_names=["caducean"],
        seeds=[42],
        output_dir=output_dir / "b2",
        batch_id="det-2",
        verbose=False,
    )
    j1 = json.loads((output_dir / "b1" / "progress.json").read_text(encoding="utf-8"))
    j2 = json.loads((output_dir / "b2" / "progress.json").read_text(encoding="utf-8"))
    # Same workload, same seed -> same step count for caducean
    steps1 = j1["by_workload"]["balanced"]["mean_steps"]
    steps2 = j2["by_workload"]["balanced"]["mean_steps"]
    assert steps1 == steps2
