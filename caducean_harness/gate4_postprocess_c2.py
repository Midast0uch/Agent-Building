#!/usr/bin/env python3
"""
C2 Postprocessor — analyzes C2 long-tier results by tier.

Computes headline metrics (skill discipline) stratified by tier:
1. task_completion_quality (PRIMARY)
2. natural_exit_rate (PRIMARY)
3. efficiency = counter_steps / engine_steps (SECONDARY)
4. budget_exit_rate (TREND)

Usage:
    python caducean_harness/gate4_postprocess_c2.py --tier mid
    python caducean_harness/gate4_postprocess_c2.py --tier all
"""

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = _ROOT / "output"


def load_trials(tier: str, policy: str) -> list[dict]:
    """Load trials for a given tier and policy."""
    if tier == "all":
        # Load from all tier files
        trials = []
        for t in ["short", "mid", "long"]:
            path = OUTPUT_DIR / f"gate4_c2_{t}_{policy}_results.jsonl"
            if path.exists():
                with open(path) as f:
                    for line in f:
                        line = line.strip()
                        if line:
                            trials.append(json.loads(line))
        return trials
    else:
        path = OUTPUT_DIR / f"gate4_c2_{tier}_{policy}_results.jsonl"
        if not path.exists():
            return []
        trials = []
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line:
                    trials.append(json.loads(line))
        return trials


def compute_metrics(trials: list[dict]) -> dict:
    """Compute headline metrics for a list of trials."""
    if not trials:
        return {
            "n": 0,
            "task_Q": 0.0,
            "natural_exit_rate": 0.0,
            "budget_exit_rate": 0.0,
            "topo_exit_rate": 0.0,
            "mean_steps": 0.0,
        }

    n = len(trials)
    task_Q = sum(t.get("task_completion_quality", 0) for t in trials) / n
    natural = sum(1 for t in trials if t.get("exit_reason") == "NATURAL") / n
    budget = sum(1 for t in trials if t.get("exit_reason") == "BUDGET") / n
    topo = sum(1 for t in trials if t.get("exit_reason") == "TOPO_VIOLATION") / n
    mean_steps = sum(t.get("steps", 0) for t in trials) / n

    return {
        "n": n,
        "task_Q": task_Q,
        "natural_exit_rate": natural,
        "budget_exit_rate": budget,
        "topo_exit_rate": topo,
        "mean_steps": mean_steps,
    }


def render_report(
    tier: str, engine_trials: list[dict], counter_trials: list[dict]
) -> str:
    """Render the C2 report for a tier."""
    e_metrics = compute_metrics(engine_trials)
    c_metrics = compute_metrics(counter_trials)

    efficiency = (
        c_metrics["mean_steps"] / e_metrics["mean_steps"]
        if e_metrics["mean_steps"] > 0
        else 0
    )

    lines = []
    lines.append(f"# C2 Long-Tier Report — {tier.upper()} Tier")
    lines.append("")
    lines.append(f"Engine trials: {e_metrics['n']} | Counter trials: {c_metrics['n']}")
    lines.append("")

    # Headline table
    lines.append("## Headline Metrics (Skill Discipline)")
    lines.append("")
    lines.append("| metric | engine | counter | delta | gate | status |")
    lines.append("|--------|--------|---------|-------|------|--------|")

    # task_completion_quality (PRIMARY)
    q_delta = e_metrics["task_Q"] - c_metrics["task_Q"]
    q_status = "PASS" if e_metrics["task_Q"] >= 0.70 else "FAIL"
    lines.append(
        f"| task_completion_quality (PRIMARY) | {e_metrics['task_Q']:.3f} | {c_metrics['task_Q']:.3f} | {q_delta:+.3f} | >=0.70 | {q_status} |"
    )

    # natural_exit_rate (PRIMARY)
    n_delta = e_metrics["natural_exit_rate"] - c_metrics["natural_exit_rate"]
    n_status = "PASS" if e_metrics["natural_exit_rate"] >= 0.70 else "FAIL"
    lines.append(
        f"| natural_exit_rate (PRIMARY) | {e_metrics['natural_exit_rate']:.1%} | {c_metrics['natural_exit_rate']:.1%} | {n_delta:+.1%} | >=0.70 | {n_status} |"
    )

    # efficiency (SECONDARY)
    eff_status = "PASS" if efficiency >= 1.10 else "FAIL"
    lines.append(
        f"| efficiency (SECONDARY) | — | — | {efficiency:.2f}x | >=1.10 | {eff_status} |"
    )

    # budget_exit_rate (TREND)
    b_delta = e_metrics["budget_exit_rate"] - c_metrics["budget_exit_rate"]
    lines.append(
        f"| budget_exit_rate (TREND) | {e_metrics['budget_exit_rate']:.1%} | {c_metrics['budget_exit_rate']:.1%} | {b_delta:+.1%} | — | — |"
    )

    # topo_exit_rate
    t_delta = e_metrics["topo_exit_rate"] - c_metrics["topo_exit_rate"]
    lines.append(
        f"| TOPO_VIOLATION rate | {e_metrics['topo_exit_rate']:.1%} | {c_metrics['topo_exit_rate']:.1%} | {t_delta:+.1%} | — | — |"
    )

    lines.append("")

    # By-condition breakdown
    lines.append("## By-Condition Breakdown")
    lines.append("")

    # Group by condition
    by_cond_e = defaultdict(list)
    by_cond_c = defaultdict(list)
    for t in engine_trials:
        by_cond_e[t["condition"]].append(t)
    for t in counter_trials:
        by_cond_c[t["condition"]].append(t)

    lines.append(
        "| condition | e_n | e_nat% | e_Q | e_steps | c_n | c_nat% | c_Q | c_steps | efficiency |"
    )
    lines.append(
        "|-----------|-----|--------|-----|---------|-----|--------|-----|---------|------------|"
    )

    all_conditions = set(list(by_cond_e.keys()) + list(by_cond_c.keys()))
    for cond in sorted(all_conditions):
        e_ts = by_cond_e.get(cond, [])
        c_ts = (
            by_cond_c.get(cond.replace("counter_", ""), [])
            if cond.startswith("counter_")
            else by_cond_c.get("counter_" + cond, [])
        )

        if e_ts:
            e_n = len(e_ts)
            e_nat = sum(1 for t in e_ts if t.get("exit_reason") == "NATURAL") / e_n
            e_Q = sum(t.get("task_completion_quality", 0) for t in e_ts) / e_n
            e_steps = sum(t.get("steps", 0) for t in e_ts) / e_n
        else:
            e_n = e_nat = e_Q = e_steps = 0

        if c_ts:
            c_n = len(c_ts)
            c_nat = sum(1 for t in c_ts if t.get("exit_reason") == "NATURAL") / c_n
            c_Q = sum(t.get("task_completion_quality", 0) for t in c_ts) / c_n
            c_steps = sum(t.get("steps", 0) for t in c_ts) / c_n
        else:
            c_n = c_nat = c_Q = c_steps = 0

        eff = c_steps / e_steps if e_steps > 0 else 0

        lines.append(
            f"| {cond} | {e_n} | {e_nat:.0%} | {e_Q:.2f} | {e_steps:.1f} | "
            f"{c_n} | {c_nat:.0%} | {c_Q:.2f} | {c_steps:.1f} | {eff:.2f}x |"
        )

    lines.append("")

    # Exit reason distribution
    lines.append("## Exit Reason Distribution")
    lines.append("")
    for label, trials in [("Engine", engine_trials), ("Counter", counter_trials)]:
        if not trials:
            continue
        reasons = defaultdict(int)
        for t in trials:
            reasons[t.get("exit_reason", "UNKNOWN")] += 1
        lines.append(f"### {label}")
        lines.append("")
        lines.append("| exit_reason | count | % |")
        lines.append("|-------------|-------|---|")
        for reason, count in sorted(reasons.items()):
            lines.append(f"| {reason} | {count} | {count / len(trials):.1%} |")
        lines.append("")

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="C2 postprocessor")
    parser.add_argument(
        "--tier",
        choices=["short", "mid", "long", "all"],
        default="mid",
        help="Which tier to analyze. Default: mid.",
    )
    args = parser.parse_args()

    tiers = ["short", "mid", "long"] if args.tier == "all" else [args.tier]

    for tier in tiers:
        print(f"\n{'=' * 60}")
        print(f"  C2 {tier.upper()} TIER ANALYSIS")
        print(f"{'=' * 60}")

        engine_trials = load_trials(tier, "engine")
        counter_trials = load_trials(tier, "counter")

        if not engine_trials and not counter_trials:
            print(f"No data for tier: {tier}")
            continue

        report = render_report(tier, engine_trials, counter_trials)
        print(report)

        # Save report
        out_path = OUTPUT_DIR / f"gate4_c2_{tier}_report.md"
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(report)
        print(f"\nReport saved to: {out_path}")


if __name__ == "__main__":
    main()
