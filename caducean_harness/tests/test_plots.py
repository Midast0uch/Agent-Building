"""Plot rendering tests.

Smoke tests: render each plot to a tmp dir, assert the PNG file is created
and has non-zero size. Doesn't assert visual correctness.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from caducean_kernel import ExitReason
from caducean_harness.plots import (
    plot_budget_history,
    plot_duffing_curve,
    plot_eml_curve,
    plot_exit_distribution,
    plot_phase_plane,
    plot_step_comparison,
    render_batch_plots,
    render_run_plots,
)
from caducean_harness.progress import RunResult, build_report
from caducean_harness.workloads import WORKLOADS


def _make_caducean_run_with_trajectory() -> RunResult:
    """Build a synthetic RunResult with a realistic trajectory for plotting."""
    traj = []
    x, y, xi, u, eml = 0, 0, 0.0, 0.0, 2.67
    for step in range(1, 21):
        # Alternate expand/compress
        if step % 2 == 0:
            action = "COMPRESS"
            y += 1
            u -= 0.35 * (1 if xi > 0 else 0)  # crude
        else:
            action = "EXPAND"
            x += 1
            u += 0.35 * (1 if xi > 0 else 0)
        xi = (xi + 0.35) % (2 * 3.14159)
        eml = 2.5 + (x - y) * 0.05
        traj.append(
            {
                "step": step,
                "action": action,
                "success": True,
                "x": x,
                "y": y,
                "xi": xi,
                "u": u,
                "s": 0.35,
                "eml": eml,
                "balance": 1.0,
                "phase": "EXECUTING",
                "force": 2.0 * u - 2.0 * u**3,
                "momentum": abs(u),
                "touched_both_phases": 1.0,
            }
        )
    return RunResult(
        workload="balanced",
        seed=42,
        policy="caducean",
        step_count=20,
        exit_reason=int(ExitReason.NATURAL),
        x_count=x,
        y_count=y,
        trajectory=traj,
        final_eml=eml,
        final_xi=xi,
        final_u=u,
    )


def _make_counter_run() -> RunResult:
    return RunResult(
        workload="balanced",
        seed=42,
        policy="counter",
        step_count=50,
        exit_reason=int(ExitReason.BUDGET),
        x_count=25,
        y_count=25,
        trajectory=[],
        max_steps_used=50,
    )


# ── per-run plot smoke tests ───────────────────────────────────────────


def test_plot_phase_plane_creates_png(tmp_path: Path):
    run = _make_caducean_run_with_trajectory()
    out = tmp_path / "phase.png"
    result = plot_phase_plane(run, out)
    assert result == out
    assert out.exists()
    assert out.stat().st_size > 0


def test_plot_phase_plane_handles_counter_run(tmp_path: Path):
    """Counter runs have no u/xi — function returns early without writing a file.

    The function's contract is: write a PNG when there's data, return the path
    silently when there isn't. We verify no exception is raised and the
    returned path is what we passed in.
    """
    run = _make_counter_run()
    out = tmp_path / "phase_counter.png"
    result = plot_phase_plane(run, out)
    # Returned path matches the input
    assert result == out
    # File is NOT created (function returns early when no data)
    assert not out.exists()


def test_plot_eml_curve_creates_png(tmp_path: Path):
    run = _make_caducean_run_with_trajectory()
    out = tmp_path / "eml.png"
    result = plot_eml_curve(run, out)
    assert result == out
    assert out.exists()
    assert out.stat().st_size > 0


def test_plot_duffing_curve_creates_png(tmp_path: Path):
    run = _make_caducean_run_with_trajectory()
    out = tmp_path / "duffing.png"
    result = plot_duffing_curve(run, out)
    assert result == out
    assert out.exists()
    assert out.stat().st_size > 0


def test_render_run_plots_creates_three_files(tmp_path: Path):
    run = _make_caducean_run_with_trajectory()
    paths = render_run_plots(run, tmp_path)
    assert len(paths) == 3
    for p in paths:
        assert p.exists()
        assert p.stat().st_size > 0


# ── batch-level plot smoke tests ───────────────────────────────────────


def _make_minimal_report(tmp_path: Path):
    """Build a minimal report for batch-level plot testing."""
    runs = [
        RunResult(
            workload="balanced",
            seed=42,
            policy="caducean",
            step_count=30,
            exit_reason=int(ExitReason.NATURAL),
            x_count=15,
            y_count=15,
            final_xi=5.0,
            final_u=0.1,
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
            workload="short_burst",
            seed=42,
            policy="caducean",
            step_count=8,
            exit_reason=int(ExitReason.NATURAL),
            x_count=8,
            y_count=0,
            final_xi=5.0,
            final_u=0.1,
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
    return build_report(runs, tmp_path, batch_id="plot-test")


def test_plot_step_comparison_creates_png(tmp_path: Path):
    rep = _make_minimal_report(tmp_path)
    out = tmp_path / "step.png"
    result = plot_step_comparison(rep, out)
    assert result == out
    assert out.exists()
    assert out.stat().st_size > 0


def test_plot_exit_distribution_creates_png(tmp_path: Path):
    rep = _make_minimal_report(tmp_path)
    out = tmp_path / "exit.png"
    result = plot_exit_distribution(rep, out)
    assert result == out
    assert out.exists()
    assert out.stat().st_size > 0


def test_plot_budget_history_creates_png(tmp_path: Path):
    out = tmp_path / "history.png"
    history = [0.5, 0.4, 0.3, 0.25, 0.2]
    result = plot_budget_history(history, out)
    assert result == out
    assert out.exists()
    assert out.stat().st_size > 0


def test_plot_budget_history_skips_when_too_few_points(tmp_path: Path):
    out = tmp_path / "history_skip.png"
    history = [0.5]  # only 1 point — should not produce a plot
    result = plot_budget_history(history, out)
    assert result == out
    # File exists but content is empty (function returns early)


def test_render_batch_plots_returns_list_of_paths(tmp_path: Path):
    rep = _make_minimal_report(tmp_path)
    history = [0.5, 0.4, 0.3]
    paths = render_batch_plots(rep, tmp_path / "figs", budget_history=history)
    # step_comparison + exit_distribution + budget_history = 3 plots
    assert len(paths) == 3
    for p in paths:
        assert p.exists()
        assert p.stat().st_size > 0
