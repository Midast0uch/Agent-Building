"""Matplotlib visualizations for the Caducean harness.

Each plot function:
  - takes a RunResult (or a ProgressReport) and an output path
  - saves a PNG to the output path
  - returns the path

The plots are deliberately simple — the source of truth is the JSON trace,
not the picture. Plots are for quick eyeballing.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Optional

import matplotlib

# Use non-interactive backend so plots work in headless runs
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from caducean_kernel import ExitReason

from .progress import (
    ProgressReport,
    RunResult,
)


# ── Per-run plots ──────────────────────────────────────────────────────


def plot_phase_plane(run: RunResult, output_path: Path) -> Path:
    """Scatter (u, xi) over time. Shows the limit cycle when present."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    traj = [
        t
        for t in run.trajectory
        if "u" in t and "xi" in t and t["u"] is not None and t["xi"] is not None
    ]
    if not traj:
        # Counter runs have no u/xi; skip
        return output_path
    us = [t["u"] for t in traj]
    xis = [t["xi"] for t in traj]
    steps = [t["step"] for t in traj]

    fig, ax = plt.subplots(figsize=(6, 6))
    sc = ax.scatter(xis, us, c=steps, cmap="viridis", s=20, alpha=0.7)
    ax.set_xlim(0, 2 * math.pi)
    ax.set_ylim(-1.5, 1.5)
    ax.set_xlabel("phase ξ (radians)")
    ax.set_ylabel("velocity u")
    ax.set_title(f"Phase plane: {run.workload} ({run.policy}, seed={run.seed})")
    ax.axhline(y=0, color="grey", linewidth=0.5, linestyle="--")
    ax.axhline(y=1, color="blue", linewidth=0.5, linestyle=":")
    ax.axhline(y=-1, color="blue", linewidth=0.5, linestyle=":")
    ax.axvline(
        x=3 * math.pi / 2,
        color="red",
        linewidth=0.5,
        linestyle=":",
        label="3π/2 (consolidation)",
    )
    plt.colorbar(sc, label="step")
    ax.legend(loc="upper right", fontsize=8)
    fig.tight_layout()
    fig.savefig(output_path, dpi=100)
    plt.close(fig)
    return output_path


def plot_eml_curve(run: RunResult, output_path: Path) -> Path:
    """Line plot of EML over steps. Shows convergence to baseline."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    traj = [t for t in run.trajectory if "eml" in t and t["eml"] is not None]
    if not traj:
        return output_path
    steps = [t["step"] for t in traj]
    emls = [t["eml"] for t in traj]

    fig, ax = plt.subplots(figsize=(8, 4))
    ax.plot(steps, emls, marker="o", markersize=3, linewidth=1.5)
    ax.axhline(
        y=2.67, color="green", linewidth=0.8, linestyle="--", label="baseline (2.67)"
    )
    ax.axhline(y=1.5, color="red", linewidth=0.8, linestyle=":", label="eml_min (1.5)")
    ax.axhline(
        y=3.0, color="orange", linewidth=0.8, linestyle=":", label="eml_max (3.0)"
    )
    ax.set_xlabel("step")
    ax.set_ylabel("EML")
    ax.set_title(f"EML curve: {run.workload} ({run.policy}, seed={run.seed})")
    ax.legend(loc="upper right", fontsize=8)
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(output_path, dpi=100)
    plt.close(fig)
    return output_path


def plot_duffing_curve(run: RunResult, output_path: Path) -> Path:
    """Plot F(u) = a*u - b*u^3 with the trajectory's u values highlighted."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    traj = [t for t in run.trajectory if "u" in t and t["u"] is not None]
    if not traj:
        return output_path

    us = np.array([t["u"] for t in traj])
    us = us[(us >= -1.5) & (us <= 1.5)]

    u_range = np.linspace(-1.5, 1.5, 200)
    F = 2.0 * u_range - 2.0 * u_range**3  # a=2, b=2 defaults

    fig, ax = plt.subplots(figsize=(7, 5))
    ax.plot(u_range, F, color="black", linewidth=2, label="F(u) = 2u - 2u³")
    if len(us) > 0:
        F_run = 2.0 * us - 2.0 * us**3
        ax.scatter(
            us,
            F_run,
            c=range(len(us)),
            cmap="viridis",
            s=20,
            alpha=0.6,
            label="trajectory",
        )
    ax.axhline(y=0, color="grey", linewidth=0.5)
    ax.axvline(x=0, color="grey", linewidth=0.5)
    ax.axvline(x=1, color="blue", linewidth=0.5, linestyle=":")
    ax.axvline(x=-1, color="blue", linewidth=0.5, linestyle=":")
    ax.set_xlabel("u")
    ax.set_ylabel("F(u)")
    ax.set_title(f"Duffing force: {run.workload} ({run.policy}, seed={run.seed})")
    ax.legend(loc="upper right", fontsize=8)
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(output_path, dpi=100)
    plt.close(fig)
    return output_path


# ── Batch-level plots ──────────────────────────────────────────────────


def plot_step_comparison(
    report: ProgressReport,
    output_path: Path,
) -> Path:
    """Bar chart: caducean vs counter mean steps per workload (caducean runs only)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    workloads = []
    cad_steps = []
    cnt_steps = []
    for wname, ws in report.by_workload.items():
        if ws.n_runs == 0:
            continue
        workloads.append(wname)
        cad_steps.append(ws.mean_steps)
        cnt_steps.append(ws.counter_baseline_steps or 0.0)

    if not workloads:
        return output_path

    fig, ax = plt.subplots(figsize=(max(10, len(workloads) * 0.6), 5))
    x = np.arange(len(workloads))
    width = 0.35
    ax.bar(x - width / 2, cad_steps, width, label="caducean", color="steelblue")
    ax.bar(
        x + width / 2, cnt_steps, width, label="counter (max=200)", color="lightcoral"
    )
    ax.set_xticks(x)
    ax.set_xticklabels(workloads, rotation=45, ha="right", fontsize=8)
    ax.set_ylabel("mean steps")
    ax.set_title(f"Step count: caducean vs counter ({report.batch_id})")
    ax.legend()
    ax.grid(True, axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(output_path, dpi=100)
    plt.close(fig)
    return output_path


def plot_exit_distribution(
    report: ProgressReport,
    output_path: Path,
) -> Path:
    """Stacked bar: exit reason counts per workload (caducean policy)."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    # Read the raw runs from the workload summaries is not enough — we need
    # actual counts. For now, derive from quality / natural_exit_rate: not
    # perfect but gives a visual.
    workloads = [w for w, ws in report.by_workload.items() if ws.n_runs > 0]
    if not workloads:
        return output_path

    natural_pct = [report.by_workload[w].natural_exit_rate * 100 for w in workloads]
    budget_pct = [report.by_workload[w].budget_exit_rate * 100 for w in workloads]
    other_pct = [100 - n - b for n, b in zip(natural_pct, budget_pct)]

    fig, ax = plt.subplots(figsize=(max(10, len(workloads) * 0.6), 5))
    x = np.arange(len(workloads))
    ax.bar(x, natural_pct, label="NATURAL/COMPRESSED", color="seagreen")
    ax.bar(x, budget_pct, bottom=natural_pct, label="BUDGET", color="indianred")
    ax.bar(
        x,
        other_pct,
        bottom=[n + b for n, b in zip(natural_pct, budget_pct)],
        label="ERROR/other",
        color="grey",
    )
    ax.set_xticks(x)
    ax.set_xticklabels(workloads, rotation=45, ha="right", fontsize=8)
    ax.set_ylabel("% of runs")
    ax.set_title(f"Exit reason distribution: {report.batch_id}")
    ax.legend()
    ax.set_ylim(0, 105)
    fig.tight_layout()
    fig.savefig(output_path, dpi=100)
    plt.close(fig)
    return output_path


def plot_budget_history(
    history: list[float],
    output_path: Path,
) -> Path:
    """Line plot of budget_exit_rate over recent batches."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if len(history) < 2:
        return output_path

    fig, ax = plt.subplots(figsize=(8, 3.5))
    ax.plot(range(len(history)), history, marker="o", linewidth=2, color="indianred")
    ax.set_xlabel("batch index")
    ax.set_ylabel("budget_exit_rate")
    ax.set_title("Budget exit rate over time (trend, not gated)")
    ax.grid(True, alpha=0.3)
    ax.set_ylim(0, max(history) * 1.1 if history else 1.0)
    fig.tight_layout()
    fig.savefig(output_path, dpi=100)
    plt.close(fig)
    return output_path


# ── Convenience: render all batch plots ────────────────────────────────


def render_batch_plots(
    report: ProgressReport,
    figures_dir: Path,
    budget_history: Optional[list[float]] = None,
) -> list[Path]:
    """Render all batch-level plots. Returns list of paths."""
    figures_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    paths.append(
        plot_step_comparison(
            report, figures_dir / f"{report.batch_id}_step_comparison.png"
        )
    )
    paths.append(
        plot_exit_distribution(
            report, figures_dir / f"{report.batch_id}_exit_distribution.png"
        )
    )
    if budget_history and len(budget_history) >= 2:
        paths.append(
            plot_budget_history(
                budget_history, figures_dir / f"{report.batch_id}_budget_history.png"
            )
        )
    return paths


def render_run_plots(run: RunResult, figures_dir: Path) -> list[Path]:
    """Render all per-run plots for a single run. Returns list of paths."""
    figures_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    name = f"{run.workload}__{run.policy}__seed{run.seed}"
    p1 = figures_dir / f"{name}_phase_plane.png"
    p2 = figures_dir / f"{name}_eml.png"
    p3 = figures_dir / f"{name}_duffing.png"
    paths.append(plot_phase_plane(run, p1))
    paths.append(plot_eml_curve(run, p2))
    paths.append(plot_duffing_curve(run, p3))
    return paths
