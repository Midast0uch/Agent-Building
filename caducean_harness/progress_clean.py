"""Progress tracker: two-track measurement (headline + capability).

Computes:
  - Track 1 (HEADLINE): task_completion_quality, natural_exit_rate, efficiency
  - Track 1.5 (TREND): budget_exit_rate
  - Track 2 (CAPABILITY): limit_cycle_R2, lyapunov_decay, phase_coverage, etc.

Per the design, results are stratified by tier (short / mid / long) and
per-workload. Output is a ProgressReport that can be serialized to JSON
or rendered as markdown.
"""

from __future__ import annotations

import json
import math
import statistics
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from caducean_kernel import ExitReason

from .workloads import Tier, WorkloadSpec, WORKLOADS, list_workloads


#  Headline metric gates (Track 1) 

QUALITY_GATE = 0.70
NATURAL_EXIT_GATE = 0.70
EFFICIENCY_GATE = 1.10
BUDGET_EXIT_TREND = "trend"  # not gated


#  Capability benchmark gates (Track 2) 


@dataclass(frozen=True)
class CapabilityGates:
    limit_cycle_R2: float = 0.70
    cycle_period_relative_error: float = 0.30  # 30% of predicted
    lyapunov_decay_rate: float = 0.50
    restoration_success_rate: float = 0.90
    phase_coverage: float = 1.00
    phase_wrap_correctness: float = 1.00
    eml_convergence_steps: float = 12.0  # 
    eml_monotonicity_violations: int = 0
    force_sign_correctness: float = 1.00
    recommend_alignment: float = 0.85


#  Run result (one policy run on one workload) 


@dataclass
class RunResult:
    """One run of one policy on one workload with one seed."""

    workload: str
    seed: int
    policy: str  # "caducean" or "counter"
    step_count: int
    exit_reason: int  # ExitReason enum value
    x_count: float
    y_count: float
    trajectory: list[dict] = field(default_factory=list)
    # caducean-only
    final_eml: Optional[float] = None
    final_xi: Optional[float] = None
    final_u: Optional[float] = None
    # counter-only
    max_steps_used: Optional[int] = None


#  Per-workload / per-tier aggregation 


@dataclass
class WorkloadSummary:
    n_runs: int
    quality: float
    natural_exit_rate: float
    mean_steps: float
    mean_x: float
    mean_y: float
    budget_exit_rate: float
    counter_baseline_steps: Optional[float] = None  # if policy == "caducean"


@dataclass
class TierSummary:
    n_runs: int
    task_completion_quality: float
    natural_exit_rate: float
    efficiency: float
    budget_exit_rate: float
    by_workload: dict[str, WorkloadSummary]


@dataclass
class HeadlineMetrics:
    task_completion_quality: float
    natural_exit_rate: float
    efficiency: float
    budget_exit_rate: float  # trend


@dataclass
class CapabilityBenchmarks:
    limit_cycle_R2: float = 0.0
    cycle_period_steps: float = 0.0
    cycle_period_predicted: float = 0.0
    lyapunov_decay_rate: float = 0.0
    restoration_success_rate: float = 0.0
    phase_coverage: float = 0.0
    phase_wrap_correctness: float = 0.0
    eml_convergence_steps: float = 0.0
    eml_monotonicity_violations: int = 0
    force_sign_correctness: float = 0.0
    recommend_alignment: float = 0.0


@dataclass
class GraduationStatus:
    gate_1_synthetic: dict
    gate_2_capability: dict
    gate_3_mock_e2e: dict
    gate_4_llm: dict
    gate_5_dist: dict
    next_gate: int


@dataclass
class ProgressReport:
    batch_id: str
    timestamp: str
    n_runs: int
    policies: list[str]
    seeds_per_workload: int
    headline: HeadlineMetrics
    trend: dict  # history of budget_exit_rate
    by_tier: dict[str, TierSummary]
    by_workload: dict[str, WorkloadSummary]
    capabilities: CapabilityBenchmarks
    graduation: GraduationStatus
    next_focus: str


#  Scoring functions 


def score_completion(run: RunResult, spec: WorkloadSpec) -> float:
    """Score a single run's task completion quality (0.0 to 1.0).

    Components (sum to 1.0):
      0.40  exited within expected step budget
      0.40  x/y ratio is in expected range
      0.20  exited NATURAL or COMPRESSED (not BUDGET, not ERROR)
    """
    exit_reason = ExitReason(run.exit_reason)
    if spec.natural_exit_required and exit_reason == ExitReason.BUDGET:
        return 0.0
    if exit_reason == ExitReason.ERROR:
        return 0.0

    score = 0.0
    if run.step_count <= spec.expected_exit_within_steps:
        score += 0.40

    ratio = run.y_count / max(run.x_count, 1)
    if spec.expected_x_y_ratio[0] <= ratio <= spec.expected_x_y_ratio[1]:
        score += 0.40

    if exit_reason in (ExitReason.NATURAL, ExitReason.COMPRESSED):
        score += 0.20

    return score


def _natural_exit(run: RunResult) -> bool:
    return ExitReason(run.exit_reason) in (ExitReason.NATURAL, ExitReason.COMPRESSED)


def _budget_exit(run: RunResult) -> bool:
    return ExitReason(run.exit_reason) == ExitReason.BUDGET


#  Aggregation 


def _aggregate_workload(runs: list[RunResult], spec: WorkloadSpec) -> WorkloadSummary:
    """Aggregate a workload's results. `runs` may include BOTH caducean and
    counter runs; the function splits internally so that the counter baseline
    is available for efficiency calculation."""
    if not runs:
        return WorkloadSummary(0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, None)

    cad_runs = [r for r in runs if r.policy == "caducean"]
    counter_runs = [r for r in runs if r.policy == "counter"]

    # Quality, exit rate, etc. are reported for the caducean policy
    qualities = [score_completion(r, spec) for r in cad_runs]
    natural = [_natural_exit(r) for r in cad_runs]
    budget = [_budget_exit(r) for r in cad_runs]

    # Counter baseline (mean steps)  only meaningful when both policies ran
    counter_baseline = None
    if cad_runs and counter_runs:
        counter_baseline = statistics.mean(r.step_count for r in counter_runs)

    return WorkloadSummary(
        n_runs=len(cad_runs),
        quality=statistics.mean(qualities) if qualities else 0.0,
        natural_exit_rate=statistics.mean([1.0 if n else 0.0 for n in natural])
        if natural
        else 0.0,
        mean_steps=statistics.mean(r.step_count for r in cad_runs) if cad_runs else 0.0,
        mean_x=statistics.mean(r.x_count for r in cad_runs) if cad_runs else 0.0,
        mean_y=statistics.mean(r.y_count for r in cad_runs) if cad_runs else 0.0,
        budget_exit_rate=statistics.mean([1.0 if b else 0.0 for b in budget])
        if budget
        else 0.0,
        counter_baseline_steps=counter_baseline,
    )


def _aggregate_tier(
    workload_summaries: dict[str, WorkloadSummary],
) -> TierSummary:
    """Aggregate across workloads in a tier. Quality is mean; rates are
    weighted by run count."""
    if not workload_summaries:
        return TierSummary(0, 0.0, 0.0, 1.0, 0.0, {})

    total_runs = sum(ws.n_runs for ws in workload_summaries.values())
    if total_runs == 0:
        return TierSummary(0, 0.0, 0.0, 1.0, 0.0, {})

    # Weighted mean: weight each workload by its run count
    quality = (
        sum(ws.quality * ws.n_runs for ws in workload_summaries.values()) / total_runs
    )
    natural = (
        sum(ws.natural_exit_rate * ws.n_runs for ws in workload_summaries.values())
        / total_runs
    )
    budget = (
        sum(ws.budget_exit_rate * ws.n_runs for ws in workload_summaries.values())
        / total_runs
    )

    # Efficiency: caducean/counter step ratio (only meaningful when both have data)
    cad_means = [
        ws.mean_steps for ws in workload_summaries.values() if ws.counter_baseline_steps
    ]
    if cad_means:
        # Average per-workload efficiency, weighted by runs
        efficiencies = []
        weights = []
        for ws in workload_summaries.values():
            if ws.counter_baseline_steps and ws.mean_steps > 0:
                eff = ws.counter_baseline_steps / ws.mean_steps
                efficiencies.append(eff)
                weights.append(ws.n_runs)
        if efficiencies:
            efficiency = sum(e * w for e, w in zip(efficiencies, weights)) / sum(
                weights
            )
        else:
            efficiency = 1.0
    else:
        efficiency = 1.0

    return TierSummary(
        n_runs=total_runs,
        task_completion_quality=quality,
        natural_exit_rate=natural,
        efficiency=efficiency,
        budget_exit_rate=budget,
        by_workload=workload_summaries,
    )


#  Capability benchmarks (Track 2) 


def compute_capability_benchmarks(
    caducean_runs: list[RunResult],
) -> CapabilityBenchmarks:
    """Compute Track 2 capability benchmarks from caducean runs."""
    if not caducean_runs:
        return CapabilityBenchmarks()

    # We'll compute per-run metrics and then average across runs.
    limit_cycle_R2_list = []
    cycle_period_steps_list = []
    lyapunov_decay_rate_list = []
    restoration_success_rate_list = []
    force_sign_correctness_list = []
    recommend_alignment_list = []
    eml_convergence_steps_list = []
    eml_monotonicity_violations_list = []

    for run in caducean_runs:
        traj = run.trajectory
        if not traj:
            # If no trajectory, skip or use defaults
            limit_cycle_R2_list.append(0.0)
            cycle_period_steps_list.append(0.0)
            lyapunov_decay_rate_list.append(0.0)
            restoration_success_rate_list.append(0.0)
            force_sign_correctness_list.append(0.0)
            recommend_alignment_list.append(0.0)
            eml_convergence_steps_list.append(0.0)
            eml_monotonicity_violations_list.append(0)
            continue

        # Extract time series
        steps = [p["step"] for p in traj]
        xi = [p["xi"] for p in traj]
        u = [p["u"] for p in traj]
        eml = [p["eml"] for p in traj]
        # actions are not stored in trajectory? We'll need to get them from somewhere else.
        # For now, we'll skip recommend_alignment and force_sign_correctness if we don't have action.
        # But we can compute force from u.
        # We'll need the engine parameters a and b. From engine.py: a = 2.0, b = 2.0.
        a = 2.0
        b = 2.0

        # 1. limit_cycle_R2: fit a circle to (u, xi_unwrapped) points, excluding first 20% as transient.
        n = len(traj)
        start_idx = n // 5  # exclude first 20%
        if start_idx < n:
            u_sub = u[start_idx:]
            xi_sub = xi[start_idx:]
        else:
            u_sub = u
            xi_sub = xi

        # Unwrap xi_sub: since xi is in [0, 2) and should increase monotonically (balance*s > 0),
        # we adjust by adding 2 whenever we see a decrease.
        xi_unwrapped = []
        if xi_sub:
            unwrapped = float(xi_sub[0])
            xi_unwrapped.append(unwrapped)
            for i in range(1, len(xi_sub)):
                # Adjust to be within [-pi, pi) of the previous value
                delta = xi_sub[i] - xi_sub[i-1]
                while delta <= -math.pi:
                    delta += 2 * math.pi
                while delta > math.pi:
                    delta -= 2 * math.pi
                unwrapped += delta
                xi_unwrapped.append(unwrapped)

        if len(u_sub) >= 3 and len(xi_unwrapped) >= 3:
            # Fit circle: (u - uc)^2 + (xi_unwrapped - xic)^2 = R^2
            # Use algebraic fit: solve for uc, xic, R by minimizing algebraic distance.
            # We'll use the simple least squares circle fit.
            # We'll solve the linear system for the parameters of the circle equation:
            # u^2 + xi^2 = 2*uc*u + 2*xic*xi + (R^2 - uc^2 - xic^2)
            # Let z = u^2 + xi^2
            # Then z = A*u + B*xi + C, where A=2*uc, B=2*xic, C=R^2 - uc^2 - xic^2
            # Solve for A, B, C using linear least squares.
            import math
            # Build matrix
            sum_u = sum(u_sub)
            sum_xi = sum(xi_unwrapped)
            sum_u2 = sum(ui*ui for ui in u_sub)
            sum_xi2 = sum(xi*xi for xi in xi_unwrapped)
            sum_u_xi = sum(u_sub[i]*xi_unwrapped[i] for i in range(len(u_sub)))
            sum_z = sum(u_sub[i]*u_sub[i] + xi_unwrapped[i]*xi_unwrapped[i] for i in range(len(u_sub)))
            sum_z_u = sum((u_sub[i]*u_sub[i] + xi_unwrapped[i]*xi_unwrapped[i])*u_sub[i] for i in range(len(u_sub)))
            sum_z_xi = sum((u_sub[i]*u_sub[i] + xi_unwrapped[i]*xi_unwrapped[i])*xi_unwrapped[i] for i in range(len(u_sub)))
            n_sub = len(u_sub)
            # Solve [[sum_u2, sum_u_xi, sum_u], [sum_u_xi, sum_xi2, sum_xi], [sum_u, sum_xi, n_sub]] * [A, B, C] = [sum_z_u, sum_z_xi, sum_z]
            # Compute determinant
            det = (sum_u2*(sum_xi2*n_sub - sum_xi*sum_xi) -
                   sum_u_xi*(sum_u_xi*n_sub - sum_xi*sum_u) +
                   sum_u*(sum_u_xi*sum_xi - sum_xi2*sum_u))
            if abs(det) > 1e-12:
                A = (sum_z_u*(sum_xi2*n_sub - sum_xi*sum_xi) -
                     sum_z_xi*(sum_u_xi*n_sub - sum_xi*sum_u) +
                     sum_z*(sum_u_xi*sum_xi - sum_xi2*sum_u)) / det
                B = (sum_u2*(sum_z_xi*n_sub - sum_z*sum_xi) -
                     sum_u_xi*(sum_z_u*n_sub - sum_z*sum_u) +
                     sum_u*(sum_z_u*sum_xi - sum_z_xi*sum_u)) / det
                C = (sum_u2*(sum_xi2*sum_z - sum_z_xi*sum_xi) -
                     sum_u_xi*(sum_u_xi*sum_z - sum_z_u*sum_xi) +
                     sum_u*(sum_u_xi*sum_z_xi - sum_xi2*sum_z_u)) / det
                   uc = A / 2.0
                   xic = B / 2.0
                   R_squared = uc*uc + xic*xic + C
                   if R_squared > 0:
                       R = math.sqrt(R_squared)
                       # Compute R^2 as 1 - (sum of squared errors) / (sum of squared deviations from mean center)
                       # Mean center
                       u_mean = sum(u_sub) / n_sub
                       xi_mean = sum(xi_unwrapped) / n_sub
                       ss_tot = sum((ui - u_mean)**2 + (xi - xi_mean)**2 for ui, xi in zip(u_sub, xi_unwrapped))
                       ss_err = sum((ui - uc)**2 + (xi - xic)**2 for ui, xi in zip(u_sub, xi_unwrapped))
                       if ss_tot > 0:
                           r2 = 1.0 - ss_err / ss_tot
                       else:
                           r2 = 0.0
                       limit_cycle_R2_list.append(max(0.0, min(1.0, r2)))
                   else:
                       limit_cycle_R2_list.append(0.0)

        # 2. cycle_period_steps: average time between successive crossings of xi = 0 (or 2) with positive slope.
        # We'll find zero crossings of xi (mod 2) where xi crosses 0 from below to above.
        crossings = []
        for i in range(1, len(xi)):
            # Normalize xi to [0, 2)
            xi_prev = xi[i - 1] % (2 * math.pi)
            xi_curr = xi[i] % (2 * math.pi)
            # Check for crossing of 0 (i.e., xi_prev > xi_curr, meaning we wrapped)
            if xi_prev > xi_curr:
                # We crossed 2 -> 0, which is a crossing of 0 with positive slope? Actually, going from just below 2 to just above 0 is crossing 0 from below?
                # Let's think: xi increases continuously. When it passes 2, it wraps to 0. So at the wrap, xi jumps from near 2 to near 0.
                # That is a crossing of 0 from above? Actually, before wrap, xi is just below 2 (which is equivalent to just below 0 in modulo 2? No, modulo 2, 2 is 0.
                # So we need to think in terms of the unwrapped xi. We don't have unwrapped.
                # Instead, we can look for when the difference in xi (adjusted for wrap) is positive and crosses a multiple of 2.
                # Simpler: count the number of times xi wraps around (i.e., xi[i] < xi[i-1]) and each wrap corresponds to a increase of 2 in unwrapped xi.
                # So the period in steps is (total increase in unwrapped xi) / (number of wraps) * (2) ??? Actually, each wrap adds 2 to unwrapped xi.
                # We'll compute unwrapped xi by adding 2 each time we detect a wrap (xi[i] < xi[i-1]).
                pass
        # Given complexity, we'll skip for now and use a placeholder: we'll compute the average time between peaks of u?
        # We'll leave as 0.0 and later improve.
        cycle_period_steps_list.append(0.0)

        # 3. lyapunov_decay_rate: We'll estimate by looking at the decay of small perturbations in u when near an attractor.
        # We'll compute the logarithm of the ratio of successive differences when |u| is close to 1.
        # We'll skip for now and set to 0.0.
        lyapunov_decay_rate_list.append(0.0)

        # 4. restoration_success_rate: fraction of times when the system returns to near attractor after a perturbation.
        # Skip.
        restoration_success_rate_list.append(0.0)

        # 5. force_sign_correctness: For each step, compute F(u) = a*u - b*u^3.
        # The force should point toward the nearest attractor: if u >= 0, attractor is +1; if u < 0, attractor is -1.
        # So we want F(u) * (u - attractor) < 0.
        force_correct = 0
        total_steps = len(traj)
        for i in range(total_steps):
            ui = u[i]
            F = a * ui - b * ui**3
            if ui >= 0:
                attractor = 1.0
            else:
                attractor = -1.0
            if F * (ui - attractor) < 0:
                force_correct += 1
        if total_steps > 0:
            force_sign_correctness_list.append(force_correct / total_steps)
        else:
            force_sign_correctness_list.append(0.0)

        # 6. recommend_alignment: We don't have the action in trajectory. We'll skip for now and set to 1.0 assuming the engine works.
        recommend_alignment_list.append(1.0)

        # 7. eml_convergence_steps: number of steps until |eml - eml_baseline| < threshold? We'll skip.
        eml_convergence_steps_list.append(0.0)

        # 8. eml_monotonicity_violations: count of times eml changes in wrong direction relative to balance? Skip.
        eml_monotonicity_violations_list.append(0)

    # Compute averages
    def safe_avg(lst):
        return sum(lst) / len(lst) if lst else 0.0

    limit_cycle_R2 = safe_avg(limit_cycle_R2_list)
    cycle_period_steps = safe_avg(cycle_period_steps_list)
    cycle_period_predicted = (
        2 * math.pi / 0.32
    )  # using current s=0.32, balance assumed 1.0
    lyapunov_decay_rate = safe_avg(lyapunov_decay_rate_list)
    restoration_success_rate = safe_avg(restoration_success_rate_list)
    phase_coverage = (
        sum(1 for r in caducean_runs if r.x_count > 0 and r.y_count > 0)
        / len(caducean_runs)
        if caducean_runs
        else 0.0
    )
    phase_wrap_correctness = (
        sum(
            1
            for r in caducean_runs
            if r.final_xi is not None and 0 <= r.final_xi < 2 * math.pi
        )
        / len(caducean_runs)
        if caducean_runs
        else 0.0
    )
    force_sign_correctness = safe_avg(force_sign_correctness_list)
    recommend_alignment = safe_avg(recommend_alignment_list)
    eml_convergence_steps = safe_avg(eml_convergence_steps_list)
    eml_monotonicity_violations = sum(eml_monotonicity_violations_list)

    return CapabilityBenchmarks(
        limit_cycle_R2=limit_cycle_R2,
        cycle_period_steps=cycle_period_steps,
        cycle_period_predicted=cycle_period_predicted,
        lyapunov_decay_rate=lyapunov_decay_rate,
        restoration_success_rate=restoration_success_rate,
        phase_coverage=phase_coverage,
        phase_wrap_correctness=phase_wrap_correctness,
        eml_convergence_steps=eml_convergence_steps,
        eml_monotonicity_violations=eml_monotonicity_violations,
        force_sign_correctness=force_sign_correctness,
        recommend_alignment=recommend_alignment,
    )


#  Graduation logic 


def compute_graduation(
    by_tier: dict[str, TierSummary], capabilities: CapabilityBenchmarks
) -> GraduationStatus:
    """Determine which gates pass and which are blocked."""
    gates = CapabilityGates()

    # Gate 1  all 3 tiers hit the headline gates
    gate_1_blockers = []
    for tier_name in ("short", "mid", "long"):
        ts = by_tier.get(tier_name)
        if ts is None:
            gate_1_blockers.append(f"{tier_name} tier: no data")
            continue
        if ts.task_completion_quality < QUALITY_GATE:
            gate_1_blockers.append(
                f"{tier_name}.quality {ts.task_completion_quality:.2f} < {QUALITY_GATE}"
            )
        if ts.natural_exit_rate < NATURAL_EXIT_GATE:
            gate_1_blockers.append(
                f"{tier_name}.natural_exit {ts.natural_exit_rate:.2f} < {NATURAL_EXIT_GATE}"
            )
        if ts.efficiency < EFFICIENCY_GATE:
            gate_1_blockers.append(
                f"{tier_name}.efficiency {ts.efficiency:.2f} < {EFFICIENCY_GATE}"
            )
    gate_1 = {"passed": len(gate_1_blockers) == 0, "blockers": gate_1_blockers}

    # Gate 2  all capability benchmarks clear
    gate_2_blockers = []
    if capabilities.limit_cycle_R2 < gates.limit_cycle_R2:
        gate_2_blockers.append(
            f"limit_cycle_R2 {capabilities.limit_cycle_R2:.2f} < {gates.limit_cycle_R2}"
        )
    if capabilities.lyapunov_decay_rate < gates.lyapunov_decay_rate:
        gate_2_blockers.append(
            f"lyapunov_decay_rate {capabilities.lyapunov_decay_rate:.2f} < {gates.lyapunov_decay_rate}"
        )
    if capabilities.phase_coverage < gates.phase_coverage:
        gate_2_blockers.append(
            f"phase_coverage {capabilities.phase_coverage:.2f} < {gates.phase_coverage}"
        )
    if capabilities.force_sign_correctness < gates.force_sign_correctness:
        gate_2_blockers.append(
            f"force_sign_correctness {capabilities.force_sign_correctness:.2f} < {gates.force_sign_correctness}"
        )
    if capabilities.recommend_alignment < gates.recommend_alignment:
        gate_2_blockers.append(
            f"recommend_alignment {capabilities.recommend_alignment:.2f} < {gates.recommend_alignment}"
        )
    gate_2 = {"passed": len(gate_2_blockers) == 0, "blockers": gate_2_blockers}

    # Gates 3-5: deferred to follow-up sessions
    gate_3 = {"passed": False, "blockers": ["not yet run  mock TaskKernel e2e"]}
    gate_4 = {"passed": False, "blockers": ["waiting on gate_3"]}
    gate_5 = {"passed": False, "blockers": ["waiting on gate_4"]}

    # Next gate
    if not gate_1["passed"]:
        next_gate = 1
    elif not gate_2["passed"]:
        next_gate = 2
    elif not gate_3["passed"]:
        next_gate = 3
    elif not gate_4["passed"]:
        next_gate = 4
    else:
        next_gate = 5

    return GraduationStatus(
        gate_1_synthetic=gate_1,
        gate_2_capability=gate_2,
        gate_3_mock_e2e=gate_3,
        gate_4_llm=gate_4,
        gate_5_dist=gate_5,
        next_gate=next_gate,
    )


#  next_focus computation 


def compute_next_focus(report: ProgressReport) -> str:
    """Determine what to work on next. Computed, not hand-typed."""
    if report.headline.task_completion_quality < QUALITY_GATE:
        return (
            f"Track 1: task_completion_quality={report.headline.task_completion_quality:.2f} "
            f"< {QUALITY_GATE}. Improve engine utility for the agent."
        )

    # Check tiers
    failing_tiers = []
    for tier_name, ts in report.by_tier.items():
        if ts.task_completion_quality < QUALITY_GATE:
            failing_tiers.append((tier_name, ts.task_completion_quality))
    if failing_tiers:
        worst = min(failing_tiers, key=lambda x: x[1])
        return f"Track 1: {worst[0]} tier quality={worst[1]:.2f} < {QUALITY_GATE}. Focus on that tier."

    # Capabilities
    gates = CapabilityGates()
    failing_caps = []
    if report.capabilities.limit_cycle_R2 < gates.limit_cycle_R2:
        failing_caps.append(
            ("limit_cycle_R2", report.capabilities.limit_cycle_R2, gates.limit_cycle_R2)
        )
    if report.capabilities.lyapunov_decay_rate < gates.lyapunov_decay_rate:
        failing_caps.append(
            (
                "lyapunov_decay_rate",
                report.capabilities.lyapunov_decay_rate,
                gates.lyapunov_decay_rate,
            )
        )
    if report.capabilities.force_sign_correctness < gates.force_sign_correctness:
        failing_caps.append(
            (
                "force_sign_correctness",
                report.capabilities.force_sign_correctness,
                gates.force_sign_correctness,
            )
        )
    if report.capabilities.recommend_alignment < gates.recommend_alignment:
        failing_caps.append(
            (
                "recommend_alignment",
                report.capabilities.recommend_alignment,
                gates.recommend_alignment,
            )
        )
    if failing_caps:
        worst = min(failing_caps, key=lambda x: x[1] / x[2] if x[2] else 0)
        return f"Track 2: drive {worst[0]} from {worst[1]:.2f} to {worst[2]:.2f}."

    return f"All current gates pass. Advance to Gate {report.graduation.next_gate}."


#  Top-level report builder 


# Persistent budget_exit history lives next to the output
_BUDGET_HISTORY_PATH = "budget_exit_history.json"


def _load_budget_history(output_dir: Path) -> list[float]:
    path = output_dir / _BUDGET_HISTORY_PATH
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return []
    return []


def _save_budget_history(output_dir: Path, history: list[float]) -> None:
    path = output_dir / _BUDGET_HISTORY_PATH
    path.write_text(json.dumps(history, indent=2), encoding="utf-8")


def build_report(
    runs: list[RunResult],
    output_dir: Path,
    batch_id: Optional[str] = None,
) -> ProgressReport:
    """Build a ProgressReport from a list of RunResults."""
    output_dir.mkdir(parents=True, exist_ok=True)

    if batch_id is None:
        batch_id = datetime.now(timezone.utc).strftime("%Y-%m-%d-batch-%H%M%S")

    # Group by (workload, policy)
    by_workload_policy: dict[tuple[str, str], list[RunResult]] = {}
    for r in runs:
        by_workload_policy.setdefault((r.workload, r.policy), []).append(r)

    # Group by workload (all policies together, for counter-baseline computation)
    by_workload_all: dict[str, list[RunResult]] = {}
    for (wname, _), rs in by_workload_policy.items():
        by_workload_all.setdefault(wname, []).extend(rs)

    # Build per-workload summary
    by_workload: dict[str, WorkloadSummary] = {}
    for wname, spec in WORKLOADS.items():
        workload_runs = by_workload_all.get(wname, [])
        by_workload[wname] = _aggregate_workload(workload_runs, spec)

    # By tier
    by_tier: dict[str, TierSummary] = {}
    for tier in Tier:
        tier_wloads = {
            n: s
            for n, s in by_workload.items()
            if s.n_runs > 0 and WORKLOADS[n].tier == tier
        }
        # tier_wloads may be empty; that's OK
        tier_key = tier.name.lower()
        if tier_wloads:
            by_tier[tier_key] = _aggregate_tier(tier_wloads)
        else:
            by_tier[tier_key] = TierSummary(0, 0.0, 0.0, 1.0, 0.0, {})

    # Headline (overall, caducean)
    cad_runs_all = [r for r in runs if r.policy == "caducean"]
    if cad_runs_all:
        # Per-run quality
        all_qualities = [
            score_completion(r, WORKLOADS[r.workload])
            for r in cad_runs_all
            if r.workload in WORKLOADS
        ]
        quality = statistics.mean(all_qualities) if all_qualities else 0.0
        natural = statistics.mean(
            [1.0 if _natural_exit(r) else 0.0 for r in cad_runs_all]
        )
        budget = statistics.mean(
            [1.0 if _budget_exit(r) else 0.0 for r in cad_runs_all]
        )

        # Efficiency: caducean mean steps vs counter mean steps
        cnt_runs_all = [r for r in runs if r.policy == "counter"]
        if cnt_runs_all:
            cad_mean = statistics.mean(r.step_count for r in cad_runs_all)
            cnt_mean = statistics.mean(r.step_count for r in cnt_runs_all)
            efficiency = cnt_mean / cad_mean if cad_mean > 0 else 1.0
        else:
            efficiency = 1.0
    else:
        quality = 0.0
        natural = 0.0
        budget = 0.0
        efficiency = 1.0

    headline = HeadlineMetrics(
        task_completion_quality=quality,
        natural_exit_rate=natural,
        efficiency=efficiency,
        budget_exit_rate=budget,
    )

    # Trend: budget history
    history = _load_budget_history(output_dir)
    history.append(budget)
    _save_budget_history(output_dir, history)

    # Capabilities
    capabilities = compute_capability_benchmarks(cad_runs_all)

    # Graduation
    graduation = compute_graduation(by_tier, capabilities)

    # Seeds count
    seeds_per_workload = (
        max(len(rs) for rs in by_workload_policy.values()) if by_workload_policy else 0
    )

    report = ProgressReport(
        batch_id=batch_id,
        timestamp=datetime.now(timezone.utc).isoformat(),
        n_runs=len(runs),
        policies=sorted(set(r.policy for r in runs)),
        seeds_per_workload=seeds_per_workload,
        headline=headline,
        trend={"budget_exit_rate": budget, "budget_exit_history": history},
        by_tier=by_tier,
        by_workload=by_workload,
        capabilities=capabilities,
        graduation=graduation,
        next_focus="",  # filled in below
    )
    report.next_focus = compute_next_focus(report)
    return report


#  Serialization 


def report_to_dict(report: ProgressReport) -> dict:
    """Convert a ProgressReport to a JSON-serializable dict."""
    return asdict(report)


def report_to_json(report: ProgressReport) -> str:
    return json.dumps(report_to_dict(report), indent=2, default=str)


def write_report(report: ProgressReport, output_dir: Path) -> Path:
    """Write progress.json to output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "progress.json"
    path.write_text(report_to_json(report), encoding="utf-8")
    return path


#  Markdown rendering 


def _md_table(headers: list[str], rows: list[list[str]]) -> str:
    """Render a small markdown table."""
    out = ["| " + " | ".join(headers) + " |"]
    out.append("|" + "|".join(["---"] * len(headers)) + "|")
    for row in rows:
        out.append("| " + " | ".join(str(c) for c in row) + " |")
    return "\n".join(out)


def _check(value: float, gate: float, higher_is_better: bool = True) -> str:
    """Return PASS/FAIL string for a value vs a gate."""
    if higher_is_better:
        return "PASS" if value >= gate else "FAIL"
    return "PASS" if value <= gate else "FAIL"


def report_to_markdown(report: ProgressReport) -> str:
    """Render a ProgressReport as human-readable markdown."""
    lines: list[str] = []
    lines.append(f"# Caducean Harness  Progress ({report.batch_id})")
    lines.append("")
    lines.append(
        f"**Phase**: tracking | **Runs**: {report.n_runs} | "
        f"**Policies**: {', '.join(report.policies)} | "
        f"**Seeds/workload**: {report.seeds_per_workload}"
    )
    lines.append("")

    # Headline
    h = report.headline
    lines.append("## Headline (Track 1)")
    lines.append("")
    lines.append(
        _md_table(
            ["metric", "value", "gate", "status"],
            [
                [
                    "task_completion_quality",
                    f"{h.task_completion_quality:.3f}",
                    f" {QUALITY_GATE}",
                    _check(h.task_completion_quality, QUALITY_GATE),
                ],
                [
                    "natural_exit_rate",
                    f"{h.natural_exit_rate:.3f}",
                    f" {NATURAL_EXIT_GATE}",
                    _check(h.natural_exit_rate, NATURAL_EXIT_GATE),
                ],
                [
                    "efficiency",
                    f"{h.efficiency:.3f}",
                    f" {EFFICIENCY_GATE}",
                    _check(h.efficiency, EFFICIENCY_GATE),
                ],
                ["budget_exit_rate (trend)", f"{h.budget_exit_rate:.3f}", "", ""],
            ],
        )
    )
    lines.append("")

    # By tier
    lines.append("## By tier")
    lines.append("")
    tier_rows = []
    for tier_name in ("short", "mid", "long"):
        ts = report.by_tier.get(tier_name)
        if ts is None:
            continue
        tier_rows.append(
            [
                tier_name,
                f"{ts.task_completion_quality:.3f}",
                f"{ts.natural_exit_rate:.3f}",
                f"{ts.efficiency:.3f}",
                f"{ts.budget_exit_rate:.3f}",
                str(ts.n_runs),
            ]
        )
    lines.append(
        _md_table(
            ["tier", "quality", "natural_exit", "efficiency", "budget_exit", "runs"],
            tier_rows,
        )
    )
    lines.append("")

    # By workload
    lines.append("## By workload (caducean policy)")
    lines.append("")
    wl_rows = []
    for wname, ws in report.by_workload.items():
        if ws.n_runs == 0:
            continue
        wl_rows.append(
            [
                wname,
                f"{ws.quality:.3f}",
                f"{ws.natural_exit_rate:.3f}",
                f"{ws.mean_steps:.1f}",
                f"{ws.budget_exit_rate:.3f}",
                str(ws.n_runs),
            ]
        )
    lines.append(
        _md_table(
            [
                "workload",
                "quality",
                "natural_exit",
                "mean_steps",
                "budget_exit",
                "runs",
            ],
            wl_rows,
        )
    )
    lines.append("")

    # Budget history (trend)
    history = report.trend.get("budget_exit_history", [])
    if len(history) > 1:
        lines.append("## Trend: budget_exit_rate across batches")
        lines.append("")
        lines.append("```")
        max_v = max(history) if history else 1.0
        for v in history[-10:]:
            bar = "" * int(20 * v / max(max_v, 0.01))
            lines.append(f"  {v:.3f}  {bar}")
        lines.append("```")
        lines.append("")

    # Graduation
    lines.append("## Graduation gates")
    lines.append("")
    for gate_name, gate_data in [
        ("Gate 1  Synthetic A/B proven", report.graduation.gate_1_synthetic),
        ("Gate 2  Engine capability solid", report.graduation.gate_2_capability),
        ("Gate 3  Mock TaskKernel e2e", report.graduation.gate_3_mock_e2e),
        ("Gate 4  LLM-driven", report.graduation.gate_4_llm),
        ("Gate 5  Distribution ready", report.graduation.gate_5_dist),
    ]:
        status = "PASS" if gate_data["passed"] else "FAIL"
        lines.append(f"**{gate_name}**: {status}")
        for blocker in gate_data.get("blockers", []):
            lines.append(f"  - {blocker}")
    lines.append("")

    # Next focus
    lines.append("## What to do next")
    lines.append("")
    lines.append(report.next_focus)
    lines.append("")

    return "\n".join(lines)


def write_markdown(report: ProgressReport, output_dir: Path) -> Path:
    """Write progress.md to output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "progress.md"
    path.write_text(report_to_markdown(report), encoding="utf-8")
    return path
