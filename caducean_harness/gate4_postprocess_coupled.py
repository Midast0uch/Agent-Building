"""gate4_postprocess_coupled.py
==============================

Postprocess the C1 coupled-runner results. Tests the field-theory
coupling hypothesis: do coupled CaduceanEngine sessions achieve the
predicted Twrap that solo sessions cannot?

Inputs:
  output/gate4_c1_engine_results.jsonl
  output/gate4_c1_counter_results.jsonl

Output:
  output/gate4_coupled_report.md  (markdown report)

Skill metrics (in priority order):
  1. task_completion_quality [PRIMARY]  (per-trial binary proxy)
  2. natural_exit_rate [PRIMARY]
  3. efficiency [SECONDARY]  (counter_steps / engine_steps)
  4. budget_exit_rate [TREND]

Tier stratification: short (budget <= 15), mid (16-100), long (>100).
All current Gate 4 scenarios are short tier.

Pairing rule: every engine trial paired with its counter under
identical (scenario, seed). The engine trial's condition encodes
both (l, m) and policy; the counter condition embeds the same (l, m)
plus the "counter_" prefix.

Hypothesis test (the headline):
  - coupled_3_3_gemma4: does Twrap_obs approach Twrap_pred (2.18)?
  - coupled_1_1_gemma4: control. Twrap_obs should match Twrap_pred (6.54).
  - efficiency > 1.0 means the engine is faster (good).
  - task_completion_quality is the same across engine/counter unless
    the engine actively steers the LLM to better completions.

Usage:
  python caducean_harness/gate4_postprocess_coupled.py
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

# --- Path setup ------------------------------------------------------------
_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent
_KERNEL_SRC = _ROOT / "caducean_kernel" / "src"
for p in (str(_ROOT), str(_KERNEL_SRC)):
    if p not in sys.path:
        sys.path.insert(0, p)

OUTPUT_DIR = _ROOT / "output"

# --- Field-theory formulas (mirror the postprocess_focused) ---------------


def c_eff(l: int, m: int) -> float:
    """Effective speed of light, normalized so c_eff(1, 1) = 1.0."""
    return math.sqrt(l * l + m * m) / math.sqrt(2.0)


def twrap_predicted(c_eff_val: float, balance: float = 3.0, s: float = 0.32) -> float:
    """Predicted Twrap = 2 * pi / (s * c_eff * balance). Balance clamped to [0.1, 3.0]."""
    b = max(0.1, min(3.0, balance))
    return 2.0 * math.pi / (s * c_eff_val * b)


def parse_winding_from_condition(condition_id: str) -> tuple[int, int] | None:
    """Extract (l, m) from a coupled condition id.

    'coupled_3_3_gemma4'      -> (3, 3)
    'coupled_1_1_gemma4'      -> (1, 1)
    'coupled_trio_3_3_gemma4' -> (3, 3)  (trio, ignore the 'trio_' token)
    'coupled_1_1_3_3_gemma4'  -> (1, 1) and (3, 3) mixed; return (1, 1) as the lower
    'coupled_2_1_3_3_gemma4'  -> (2, 1) and (3, 3) mixed; return (2, 1) as the lower
    'counter_coupled_3_3_gemma4' -> (3, 3)
    """
    # Strip 'counter_' prefix if present
    cid = condition_id.replace("counter_", "", 1)

    # Strip the model suffix (gemma4, etc.)
    parts = cid.split("_")
    if (
        parts[-1].endswith("gemma4")
        or parts[-1].endswith("kimi25")
        or parts[-1].endswith("m25")
    ):
        parts = parts[:-1]
    if not parts:
        return None

    # Handle 'coupled_trio_X_Y' — drop the 'trio' token (which may be
    # at index 1 if the id starts with 'coupled_')
    if "trio" in parts:
        trio_idx = parts.index("trio")
        # After 'trio' should be the (l, m) integers
        if trio_idx + 2 < len(parts):
            try:
                return (int(parts[trio_idx + 1]), int(parts[trio_idx + 2]))
            except ValueError:
                return None

    # Handle 'coupled_X_Y' (single winding)
    if parts[0] == "coupled" and len(parts) >= 3:
        try:
            return (int(parts[1]), int(parts[2]))
        except ValueError:
            return None

    # Handle 'coupled_X_Y_W_Z' (mixed windings) — return the smaller pair
    if parts[0] == "coupled" and len(parts) >= 5:
        try:
            l1, m1, l2, m2 = int(parts[1]), int(parts[2]), int(parts[3]), int(parts[4])
            c1 = c_eff(l1, m1)
            c2 = c_eff(l2, m2)
            return (l1, m1) if c1 <= c2 else (l2, m2)
        except ValueError:
            return None

    return None


# --- Result loading --------------------------------------------------------


def load_trials(path: Path) -> list[dict]:
    """Load trials from a JSONL file."""
    trials: list[dict] = []
    if not path.exists():
        return trials
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                trials.append(json.loads(line))
            except json.JSONDecodeError as e:
                print(f"  WARN: bad JSON in {path}: {e}")
    return trials


# --- Metrics ---------------------------------------------------------------


def trial_phase_per_step(trial: dict) -> float | None:
    """Mean phase advance per step. Handles coupled (xi_nucleus, xi_barrier) and solo (phase).

    Properly accumulates phase across 2π boundaries by tracking total unwrapped phase.
    """
    traj = trial.get("trajectory", [])
    if not traj or len(traj) <= 1:
        return None

    # Determine which phase key to use
    keys = [k for k in traj[0].keys() if k.startswith("xi_")]
    if keys:
        phase_key = keys[0]  # first role (xi_nucleus, xi_barrier, etc.)
    elif "phase" in traj[0]:
        phase_key = "phase"
    else:
        return None

    # Unwrap phase: accumulate total phase advance across 2π boundaries
    total_phase_advance = 0.0
    prev_phase = traj[0].get(phase_key, 0.0)
    for step in traj[1:]:
        curr_phase = step.get(phase_key, 0.0)
        delta = curr_phase - prev_phase
        # Handle 2π wrapping: if delta is large negative, it wrapped forward
        if delta < -math.pi:
            delta += 2.0 * math.pi
        # If delta is large positive (> π), it wrapped backward (unlikely but handle)
        elif delta > math.pi:
            delta -= 2.0 * math.pi
        total_phase_advance += delta
        prev_phase = curr_phase

    return total_phase_advance / (len(traj) - 1)


def trial_twrap_obs(trial: dict) -> float | None:
    """Compute Twrap_obs = 2 * pi / (mean_phase_per_step).

    Returns None for trials with insufficient trajectory.
    """
    phase_per_step = trial_phase_per_step(trial)
    if phase_per_step is None or phase_per_step <= 0:
        return None
    return 2.0 * math.pi / phase_per_step


# --- Aggregation -----------------------------------------------------------


def aggregate_by_condition(trials: list[dict]) -> dict[str, dict]:
    """Aggregate trials by condition. Compute headline metrics per condition."""
    by_cond: dict[str, list[dict]] = defaultdict(list)
    for t in trials:
        by_cond[t["condition"]].append(t)

    out: dict[str, dict] = {}
    for cond, ts in by_cond.items():
        n = len(ts)
        n_nat = sum(1 for t in ts if t.get("exit_reason") == "NATURAL")
        n_bgt = sum(1 for t in ts if t.get("exit_reason") == "BUDGET")
        n_topo = sum(1 for t in ts if t.get("exit_reason") == "TOPO_VIOLATION")
        n_crash = sum(1 for t in ts if t.get("exit_reason") == "CRASH")
        n_q = sum(t.get("task_completion_quality", 0) for t in ts)
        mean_steps = sum(t.get("steps", 0) for t in ts) / max(1, n)
        mean_lat = sum(t.get("total_latency_s", 0) for t in ts) / max(1, n)

        # Twrap aggregation (with 1-step filter)
        twraps = [trial_twrap_obs(t) for t in ts]
        twraps_valid = [x for x in twraps if x is not None]
        mean_twrap = sum(twraps_valid) / len(twraps_valid) if twraps_valid else None

        # c_eff and Twrap_pred
        lm = parse_winding_from_condition(cond)
        c_eff_val = c_eff(*lm) if lm else None
        twrap_p = twrap_predicted(c_eff_val) if c_eff_val else None
        match_pct = (
            abs(mean_twrap - twrap_p) / twrap_p * 100
            if mean_twrap is not None and twrap_p is not None and twrap_p > 0
            else None
        )

        out[cond] = {
            "n": n,
            "n_nat": n_nat,
            "n_bgt": n_bgt,
            "n_topo": n_topo,
            "n_crash": n_crash,
            "nat_rate": n_nat / n if n else 0,
            "bgt_rate": n_bgt / n if n else 0,
            "task_quality_mean": n_q / n if n else 0,
            "mean_steps": mean_steps,
            "mean_lat_s": mean_lat,
            "mean_twrap_obs": mean_twrap,
            "twrap_pred": twrap_p,
            "c_eff": c_eff_val,
            "match_pct": match_pct,
        }
    return out


def pair_engine_counter(
    engine: dict[str, dict], counter: dict[str, dict]
) -> list[dict]:
    """Pair engine and counter conditions under identical (l, m)."""
    rows: list[dict] = []
    for cond_e, agg_e in engine.items():
        # Find counter by stripping "counter_" prefix
        cond_c = "counter_" + cond_e if not cond_e.startswith("counter_") else cond_e
        agg_c = counter.get(cond_c)
        if agg_c is None:
            continue
        # Compute efficiency = counter_steps / engine_steps
        eff = (
            agg_c["mean_steps"] / agg_e["mean_steps"]
            if agg_e["mean_steps"] > 0
            else None
        )
        rows.append(
            {
                "condition": cond_e,
                "c_eff": agg_e.get("c_eff"),
                "twrap_pred": agg_e.get("twrap_pred"),
                "engine_twrap_obs": agg_e.get("mean_twrap_obs"),
                "engine_match_pct": agg_e.get("match_pct"),
                "engine_nat_rate": agg_e.get("nat_rate"),
                "engine_task_quality": agg_e.get("task_quality_mean"),
                "engine_steps": agg_e.get("mean_steps"),
                "counter_twrap_obs": agg_c.get("mean_twrap_obs"),
                "counter_match_pct": agg_c.get("match_pct"),
                "counter_nat_rate": agg_c.get("nat_rate"),
                "counter_task_quality": agg_c.get("task_quality_mean"),
                "counter_steps": agg_c.get("mean_steps"),
                "efficiency": eff,
            }
        )
    return rows


# --- Report rendering ------------------------------------------------------


def render_report(
    engine: dict[str, dict], counter: dict[str, dict], paired: list[dict]
) -> str:
    lines: list[str] = []
    lines.append("# C1 Coupled Runner Report — Coupling Hypothesis Test")
    lines.append("")
    lines.append("Step C1 of the C->B->A->D->C1 sequence. Tests the field-theory")
    lines.append("coupling hypothesis: do coupled CaduceanEngine sessions achieve")
    lines.append("the predicted Twrap that solo sessions cannot?")
    lines.append("")
    lines.append("## Engine vs Counter (paired by (l, m))")
    lines.append("")
    lines.append(
        "| (l, m) | c_eff | Twrap_pred | Engine match% | Counter match% | efficiency | engine nat | counter nat |"
    )
    lines.append(
        "|--------|-------|------------|---------------|----------------|------------|------------|-------------|"
    )
    for row in paired:
        lm = parse_winding_from_condition(row["condition"])
        lm_str = f"({lm[0]}, {lm[1]})" if lm else "?"
        c_eff_s = f"{row['c_eff']:.3f}" if row["c_eff"] else "n/a"
        twrap_p_s = f"{row['twrap_pred']:.2f}" if row["twrap_pred"] else "n/a"
        e_match = (
            f"{row['engine_match_pct']:.1f}%"
            if row["engine_match_pct"] is not None
            else "n/a"
        )
        c_match = (
            f"{row['counter_match_pct']:.1f}%"
            if row["counter_match_pct"] is not None
            else "n/a"
        )
        eff = f"{row['efficiency']:.2f}" if row["efficiency"] else "n/a"
        e_nat = f"{row['engine_nat_rate']:.0%}"
        c_nat = f"{row['counter_nat_rate']:.0%}"
        lines.append(
            f"| {lm_str} | {c_eff_s} | {twrap_p_s} | {e_match} | "
            f"{c_match} | {eff} | {e_nat} | {c_nat} |"
        )
    lines.append("")
    lines.append("## Per-condition details (engine)")
    lines.append("")
    lines.append(
        "| condition | n | nat | bgt | topo | nat_rate | task_Q | mean_steps | mean_lat | Twrap_obs | match% |"
    )
    lines.append(
        "|-----------|---|-----|-----|------|----------|--------|------------|----------|-----------|--------|"
    )
    for cond, agg in sorted(engine.items()):
        lm = parse_winding_from_condition(cond)
        c_eff_v = c_eff(*lm) if lm else None
        twrap_p_v = twrap_predicted(c_eff_v) if c_eff_v else None
        match_v = (
            abs(agg["mean_twrap_obs"] - twrap_p_v) / twrap_p_v * 100
            if agg["mean_twrap_obs"] and twrap_p_v
            else None
        )
        match_s = f"{match_v:.1f}%" if match_v is not None else "n/a"
        twrap_obs_s = f"{agg['mean_twrap_obs']:.2f}" if agg["mean_twrap_obs"] else "n/a"
        lines.append(
            f"| {cond} | {agg['n']} | {agg['n_nat']} | {agg['n_bgt']} | "
            f"{agg['n_topo']} | {agg['nat_rate']:.0%} | "
            f"{agg['task_quality_mean']:.2f} | {agg['mean_steps']:.1f} | "
            f"{agg['mean_lat_s']:.1f}s | {twrap_obs_s} | {match_s} |"
        )
    lines.append("")
    lines.append("## Per-condition details (counter)")
    lines.append("")
    lines.append(
        "| condition | n | nat | bgt | topo | nat_rate | task_Q | mean_steps | mean_lat | Twrap_obs | match% |"
    )
    lines.append(
        "|-----------|---|-----|-----|------|----------|--------|------------|----------|-----------|--------|"
    )
    for cond, agg in sorted(counter.items()):
        lm = parse_winding_from_condition(cond)
        c_eff_v = c_eff(*lm) if lm else None
        twrap_p_v = twrap_predicted(c_eff_v) if c_eff_v else None
        match_v = (
            abs(agg["mean_twrap_obs"] - twrap_p_v) / twrap_p_v * 100
            if agg["mean_twrap_obs"] and twrap_p_v
            else None
        )
        match_s = f"{match_v:.1f}%" if match_v is not None else "n/a"
        twrap_obs_s = f"{agg['mean_twrap_obs']:.2f}" if agg["mean_twrap_obs"] else "n/a"
        lines.append(
            f"| {cond} | {agg['n']} | {agg['n_nat']} | {agg['n_bgt']} | "
            f"{agg['n_topo']} | {agg['nat_rate']:.0%} | "
            f"{agg['task_quality_mean']:.2f} | {agg['mean_steps']:.1f} | "
            f"{agg['mean_lat_s']:.1f}s | {twrap_obs_s} | {match_s} |"
        )
    lines.append("")
    lines.append("## Hypothesis verdict (placeholder — filled by hand after analysis)")
    lines.append("")
    lines.append(
        "- [ ] PRIMARY: coupled_3_3_gemma4 Twrap_obs matches Twrap_pred (within 5%)?"
    )
    lines.append("- [ ] CONTROL: coupled_1_1_gemma4 Twrap_obs matches Twrap_pred?")
    lines.append(
        "- [ ] EFFICIENCY: counter_steps / engine_steps > 1.0 (engine faster)?"
    )
    lines.append("- [ ] COUNTER: counter_coupled_3_3_gemma4 Twrap_obs still falsified?")
    lines.append("- [ ] SCALE: coupled_trio_3_3 faster than coupled pair?")
    lines.append("")
    return "\n".join(lines)


# --- Main ------------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(description="C1 coupled-runner postprocess")
    parser.add_argument(
        "--engine",
        default=str(OUTPUT_DIR / "gate4_c1_engine_results.jsonl"),
        help="Engine trials JSONL",
    )
    parser.add_argument(
        "--counter",
        default=str(OUTPUT_DIR / "gate4_c1_counter_results.jsonl"),
        help="Counter trials JSONL",
    )
    parser.add_argument(
        "--out",
        default=str(OUTPUT_DIR / "gate4_coupled_report.md"),
        help="Output report path",
    )
    args = parser.parse_args()

    engine_path = Path(args.engine)
    counter_path = Path(args.counter)
    out_path = Path(args.out)

    print(f"Loading engine trials: {engine_path}")
    engine_trials = load_trials(engine_path)
    print(f"  {len(engine_trials)} trials")
    print(f"Loading counter trials: {counter_path}")
    counter_trials = load_trials(counter_path)
    print(f"  {len(counter_trials)} trials")

    engine_agg = aggregate_by_condition(engine_trials)
    counter_agg = aggregate_by_condition(counter_trials)
    paired = pair_engine_counter(engine_agg, counter_agg)

    report = render_report(engine_agg, counter_agg, paired)
    out_path.write_text(report, encoding="utf-8")
    print(f"Wrote report: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
