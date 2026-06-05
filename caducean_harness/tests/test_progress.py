"""Progress tracker tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from caducean_kernel import ExitReason
from caducean_harness.progress import (
    HeadlineMetrics,
    RunResult,
    build_report,
    report_to_json,
    report_to_markdown,
    score_completion,
    write_report,
    write_markdown,
)
from caducean_harness.workloads import Tier, WORKLOADS


# ── score_completion ───────────────────────────────────────────────────


def test_score_completion_budget_when_required_is_zero():
    """If natural_exit_required and run exits BUDGET, score = 0."""
    spec = WORKLOADS["balanced"]
    run = RunResult(
        workload="balanced",
        seed=42,
        policy="caducean",
        step_count=50,
        exit_reason=int(ExitReason.BUDGET),
        x_count=25,
        y_count=25,
    )
    assert score_completion(run, spec) == 0.0


def test_score_completion_error_is_zero():
    spec = WORKLOADS["balanced"]
    run = RunResult(
        workload="balanced",
        seed=42,
        policy="caducean",
        step_count=50,
        exit_reason=int(ExitReason.ERROR),
        x_count=25,
        y_count=25,
    )
    assert score_completion(run, spec) == 0.0


def test_score_completion_natural_exit_max_score():
    """All three components present -> score = 1.0."""
    spec = WORKLOADS["balanced"]
    run = RunResult(
        workload="balanced",
        seed=42,
        policy="caducean",
        step_count=50,
        exit_reason=int(ExitReason.NATURAL),
        x_count=25,
        y_count=25,
    )
    assert score_completion(run, spec) == pytest.approx(1.0)


def test_score_completion_compressed_also_passes():
    """COMPRESSED exit should also count as natural (0.20 weight)."""
    spec = WORKLOADS["balanced"]
    run = RunResult(
        workload="balanced",
        seed=42,
        policy="caducean",
        step_count=50,
        exit_reason=int(ExitReason.COMPRESSED),
        x_count=25,
        y_count=25,
    )
    assert score_completion(run, spec) == pytest.approx(1.0)


def test_score_completion_only_steps_in_budget():
    spec = WORKLOADS["balanced"]
    run = RunResult(
        workload="balanced",
        seed=42,
        policy="caducean",
        step_count=50,
        exit_reason=int(ExitReason.NATURAL),
        x_count=10,
        y_count=1,  # ratio 0.1 — out of range
    )
    # 0.40 (in budget) + 0.20 (natural) = 0.60
    assert score_completion(run, spec) == pytest.approx(0.60)


# ── build_report ───────────────────────────────────────────────────────


def test_build_report_empty_runs_returns_empty_report(tmp_path: Path):
    rep = build_report([], tmp_path, batch_id="empty-001")
    assert rep.n_runs == 0
    assert rep.headline.task_completion_quality == 0.0
    assert rep.next_focus != ""  # still computed


def test_build_report_includes_all_tiers(tmp_path: Path):
    runs = [
        RunResult(
            workload="short_burst",
            seed=42,
            policy="caducean",
            step_count=8,
            exit_reason=int(ExitReason.NATURAL),
            x_count=8,
            y_count=0,
        ),
        RunResult(
            workload="balanced",
            seed=42,
            policy="caducean",
            step_count=50,
            exit_reason=int(ExitReason.NATURAL),
            x_count=25,
            y_count=25,
        ),
        RunResult(
            workload="long_balanced",
            seed=42,
            policy="caducean",
            step_count=120,
            exit_reason=int(ExitReason.NATURAL),
            x_count=60,
            y_count=60,
        ),
        RunResult(
            workload="short_burst",
            seed=42,
            policy="counter",
            step_count=8,
            exit_reason=int(ExitReason.BUDGET),
            x_count=8,
            y_count=0,
        ),
        RunResult(
            workload="balanced",
            seed=42,
            policy="counter",
            step_count=50,
            exit_reason=int(ExitReason.BUDGET),
            x_count=25,
            y_count=25,
        ),
        RunResult(
            workload="long_balanced",
            seed=42,
            policy="counter",
            step_count=200,
            exit_reason=int(ExitReason.BUDGET),
            x_count=100,
            y_count=100,
        ),
    ]
    rep = build_report(runs, tmp_path, batch_id="tier-test")
    assert rep.by_tier["short"].n_runs == 1
    assert rep.by_tier["mid"].n_runs == 1
    assert rep.by_tier["long"].n_runs == 1


def test_build_report_computes_efficiency(tmp_path: Path):
    """efficiency = counter_mean_steps / caducean_mean_steps."""
    runs = [
        RunResult(
            workload="balanced",
            seed=42,
            policy="caducean",
            step_count=20,
            exit_reason=int(ExitReason.NATURAL),
            x_count=10,
            y_count=10,
        ),
        RunResult(
            workload="balanced",
            seed=42,
            policy="counter",
            step_count=50,
            exit_reason=int(ExitReason.BUDGET),
            x_count=25,
            y_count=25,
        ),
    ]
    rep = build_report(runs, tmp_path, batch_id="eff-test")
    # efficiency = 50/20 = 2.5
    assert rep.headline.efficiency == pytest.approx(2.5)


def test_build_report_writes_json_and_md(tmp_path: Path):
    runs = [
        RunResult(
            workload="short_burst",
            seed=42,
            policy="caducean",
            step_count=8,
            exit_reason=int(ExitReason.NATURAL),
            x_count=8,
            y_count=0,
        ),
        RunResult(
            workload="short_burst",
            seed=42,
            policy="counter",
            step_count=8,
            exit_reason=int(ExitReason.BUDGET),
            x_count=8,
            y_count=0,
        ),
    ]
    rep = build_report(runs, tmp_path, batch_id="write-test")
    json_path = write_report(rep, tmp_path)
    md_path = write_markdown(rep, tmp_path)
    assert json_path.exists()
    assert md_path.exists()
    # JSON is parseable
    parsed = json.loads(json_path.read_text(encoding="utf-8"))
    assert parsed["batch_id"] == "write-test"


def test_build_report_persists_budget_history_across_batches(tmp_path: Path):
    """The budget_exit_history.json file should accumulate entries.

    Note: x_count=0, y_count=0 is used so the COMPRESSED check (x>0) doesn't
    fire regardless of the test's exit_reason setting — we want the test to
    measure history accumulation, not exit-condition behavior.
    """
    expected = [1.0, 1.0, 0.0]  # BUDGET, BUDGET, NATURAL
    for i, exit_reas in enumerate(
        [ExitReason.BUDGET, ExitReason.BUDGET, ExitReason.NATURAL]
    ):
        runs = [
            RunResult(
                workload="balanced",
                seed=42,
                policy="caducean",
                step_count=50,
                exit_reason=int(exit_reas),
                x_count=0,
                y_count=0,  # x=0 suppresses COMPRESSED
            )
        ]
        build_report(runs, tmp_path, batch_id=f"hist-{i:03d}")
    history = json.loads(
        (tmp_path / "budget_exit_history.json").read_text(encoding="utf-8")
    )
    assert len(history) == 3
    assert history == pytest.approx(expected)


# ── markdown rendering ─────────────────────────────────────────────────


def test_markdown_includes_all_sections(tmp_path: Path):
    runs = [
        RunResult(
            workload="short_burst",
            seed=42,
            policy="caducean",
            step_count=8,
            exit_reason=int(ExitReason.NATURAL),
            x_count=8,
            y_count=0,
        ),
        RunResult(
            workload="short_burst",
            seed=42,
            policy="counter",
            step_count=8,
            exit_reason=int(ExitReason.BUDGET),
            x_count=8,
            y_count=0,
        ),
    ]
    rep = build_report(runs, tmp_path, batch_id="md-test")
    md = report_to_markdown(rep)
    for section in [
        "## Headline (Track 1)",
        "## By tier",
        "## By workload",
        "## Graduation gates",
        "## What to do next",
    ]:
        assert section in md, f"markdown missing section: {section}"


def test_markdown_trend_appears_after_two_batches(tmp_path: Path):
    for i in range(2):
        runs = [
            RunResult(
                workload="balanced",
                seed=42,
                policy="caducean",
                step_count=50,
                exit_reason=int(ExitReason.NATURAL),
                x_count=25,
                y_count=25,
            )
        ]
        rep = build_report(runs, tmp_path, batch_id=f"trend-{i:03d}")
    md = report_to_markdown(rep)
    assert "## Trend: budget_exit_rate across batches" in md
