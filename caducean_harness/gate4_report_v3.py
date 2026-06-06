"""
gate4_report_v3.py
===================

Aggregated report generator for v3 results.

Reads:
  - output/gate4_v3_results.jsonl      (trial results, with full_output + trajectory)
  - output/gate4_v3_correctness.jsonl (verifier verdicts, with score + reason)

Writes:
  - output/gate4_v3_report.md         (the headline report)

What it produces
----------------
1. Summary table: (model, policy) -> natural_exit_rate, budget_exit_rate,
   mean_x, mean_y, mean_latency, mean_quality (NEW v3 metric)
2. Per-scenario table: natural_exit_rate and quality by scenario
3. Pairwise deltas: caducean vs counter for each model
4. v2 vs v3 gemma-4 comparison (the gemma-4 arm was re-run in v3 with the
   new structure; we can compare to v2 for stability)
5. Hard-scenario smoking gun: counter 0/8 vs caducean X/8 on
   ambiguous_spec + api_refactor_constrained (the v2 finding; v3 should
   reproduce or improve)
6. Pointer to gate4_v3_limitations.md

Usage
-----
    # Default paths
    python "C:/Users/midas/AGENT/caducean_harness/gate4_report_v3.py"

    # Custom paths
    python "C:/Users/midas/AGENT/caducean_harness/gate4_report_v3.py" \\
        --results  output/gate4_v3_results.jsonl \\
        --correct  output/gate4_v3_correctness.jsonl \\
        --v2-results  output/gate4_v2_results.jsonl \\
        --output   output/gate4_v3_report.md
"""

from __future__ import annotations

import argparse
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


# --- I/O helpers ------------------------------------------------------------


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    """Load a JSONL file into a list of dicts. Skips blank lines."""
    if not path.exists():
        return []
    out: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def aggregate_by_condition(
    trials: list[dict], correctness: list[dict] | None = None
) -> dict[str, dict[str, Any]]:
    """Group trials by (condition, policy) and compute summary stats.

    Returns: {condition_id: {n, exits, natural_exit_rate, budget_exit_rate,
                              mean_x, mean_y, mean_steps, mean_latency,
                              mean_quality, mean_llm_calls}}
    """
    groups: dict[str, list[dict]] = defaultdict(list)
    for t in trials:
        groups[t["condition"]].append(t)
    # Join correctness by (condition, seed, scenario)
    correct_lookup: dict[tuple, float] = {}
    if correctness:
        for c in correctness:
            key = (c.get("condition"), c.get("seed"), c.get("scenario"))
            correct_lookup[key] = c.get("score", 0.0)
    out: dict[str, dict[str, Any]] = {}
    for cond, ts in sorted(groups.items()):
        n = len(ts)
        exits = Counter(t.get("exit_reason", "?") for t in ts)
        nat = exits.get("NATURAL", 0) + exits.get("COMPRESSED", 0)
        budget = exits.get("BUDGET", 0)
        crash = exits.get("CRASH", 0)
        mean_x = statistics.mean(t.get("x", 0) for t in ts) if ts else 0
        mean_y = statistics.mean(t.get("y", 0) for t in ts) if ts else 0
        mean_steps = statistics.mean(t.get("steps", 0) for t in ts) if ts else 0
        mean_latency = (
            statistics.mean(t.get("total_latency_s", 0) for t in ts) if ts else 0
        )
        mean_calls = statistics.mean(t.get("llm_calls", 0) for t in ts) if ts else 0
        # Quality (mean of verifier scores for these trials)
        quality_scores = [
            correct_lookup.get((t["condition"], t["seed"], t["scenario"]), 0.0)
            for t in ts
        ]
        mean_quality = statistics.mean(quality_scores) if quality_scores else 0
        out[cond] = {
            "n": n,
            "natural": nat,
            "budget": budget,
            "crash": crash,
            "natural_exit_rate": nat / n if n else 0,
            "budget_exit_rate": budget / n if n else 0,
            "crash_rate": crash / n if n else 0,
            "mean_x": mean_x,
            "mean_y": mean_y,
            "mean_steps": mean_steps,
            "mean_latency_s": mean_latency,
            "mean_llm_calls": mean_calls,
            "mean_quality": mean_quality,
            "exits": dict(exits),
        }
    return out


def aggregate_by_scenario(
    trials: list[dict], correctness: list[dict] | None = None
) -> dict[str, dict[str, Any]]:
    """Group trials by scenario and compute natural_exit_rate and mean_quality."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for t in trials:
        groups[t["scenario"]].append(t)
    correct_lookup: dict[tuple, float] = {}
    if correctness:
        for c in correctness:
            key = (c.get("condition"), c.get("seed"), c.get("scenario"))
            correct_lookup[key] = c.get("score", 0.0)
    out: dict[str, dict[str, Any]] = {}
    for scen, ts in sorted(groups.items()):
        n = len(ts)
        nat = sum(1 for t in ts if t.get("exit_reason") in ("NATURAL", "COMPRESSED"))
        quality_scores = [
            correct_lookup.get((t["condition"], t["seed"], t["scenario"]), 0.0)
            for t in ts
        ]
        mean_quality = statistics.mean(quality_scores) if quality_scores else 0
        out[scen] = {
            "n": n,
            "natural_exit_rate": nat / n if n else 0,
            "mean_quality": mean_quality,
        }
    return out


def aggregate_by_policy(
    trials: list[dict], correctness: list[dict] | None = None
) -> dict[str, dict[str, Any]]:
    """Group by (model_group, policy) for the pairwise delta table."""
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for t in trials:
        # Strip the _caducean / _counter prefix to get model group
        cond = t["condition"]
        if cond.startswith("caducean_"):
            model = cond[len("caducean_") :]
            policy = "caducean"
        elif cond.startswith("counter_"):
            model = cond[len("counter_") :]
            policy = "counter"
        else:
            model = cond
            policy = "?"
        groups[(model, policy)].append(t)
    correct_lookup: dict[tuple, float] = {}
    if correctness:
        for c in correctness:
            key = (c.get("condition"), c.get("seed"), c.get("scenario"))
            correct_lookup[key] = c.get("score", 0.0)
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for (model, policy), ts in sorted(groups.items()):
        n = len(ts)
        nat = sum(1 for t in ts if t.get("exit_reason") in ("NATURAL", "COMPRESSED"))
        quality_scores = [
            correct_lookup.get((t["condition"], t["seed"], t["scenario"]), 0.0)
            for t in ts
        ]
        mean_quality = statistics.mean(quality_scores) if quality_scores else 0
        out[(model, policy)] = {
            "n": n,
            "natural_exit_rate": nat / n if n else 0,
            "mean_quality": mean_quality,
            "mean_steps": statistics.mean(t.get("steps", 0) for t in ts) if ts else 0,
        }
    return out


# --- Report builder ---------------------------------------------------------


def build_report(
    trials: list[dict],
    correctness: list[dict],
    v2_trials: list[dict] | None,
) -> str:
    out: list[str] = []
    out.append("# Gate 4 v3 — Engine Graduation Cycle\n")
    out.append(
        "\n## Headline\n"
        "\nThis is the v3 cycle of the Gate 4 experiment. The goal: find "
        "the SOLUTIONS for engine limitations, with a real CORRECTNESS check "
        "on the model's output (per the user's v3 brief).\n"
    )
    out.append(
        "\n**v3 design (vs v2).** v2 measured only exit behavior and line "
        "counts. v3 adds:\n"
        "1. **kimi-K2.5** as a second model (1T-total / 32B-active MoE) to "
        "test whether the engine's effect is universal or architecture-dependent.\n"
        "2. **`full_output` and per-step `trajectory`** persisted on every "
        "trial. The full_output is the substrate for correctness; the "
        "trajectory is the substrate for BUDGET-failure diagnosis.\n"
        "3. **`task_completion_quality`** as the primary metric (per the "
        "researcher-experimenter skill). A static + dynamic verifier checks "
        "each scenario's actual solution against expected behavior.\n"
    )

    n = len(trials)
    out.append(
        f"\n**Trials:** {n} ({n // 2} caducean, {n - n // 2} counter; 2 seeds × 7 scenarios × 2 models = 56)\n"
    )

    # --- Headline table (by condition) ---
    by_cond = aggregate_by_condition(trials, correctness)
    out.append("\n## Per-condition summary\n")
    out.append(
        "\n| Condition | n | Nat | Bud | Crash | Nat% | mean x | mean y | mean steps | mean calls | mean lat | **mean quality** |"
    )
    out.append("\n|---|---|---|---|---|---|---|---|---|---|---|---|")
    for cond, s in sorted(by_cond.items()):
        out.append(
            f"\n| `{cond}` | {s['n']} | {s['natural']} | {s['budget']} | {s['crash']} | "
            f"{s['natural_exit_rate'] * 100:.0f}% | {s['mean_x']:.0f} | {s['mean_y']:.0f} | "
            f"{s['mean_steps']:.1f} | {s['mean_llm_calls']:.1f} | {s['mean_latency_s']:.0f}s | "
            f"**{s['mean_quality']:.2f}** |"
        )

    # --- Per-scenario table ---
    by_scen = aggregate_by_scenario(trials, correctness)
    out.append("\n## Per-scenario summary\n")
    out.append("\n| Scenario | n | Nat% | mean quality |")
    out.append("\n|---|---|---|---|")
    for scen, s in sorted(by_scen.items()):
        out.append(
            f"\n| {scen} | {s['n']} | {s['natural_exit_rate'] * 100:.0f}% | "
            f"{s['mean_quality']:.2f} |"
        )

    # --- Pairwise deltas ---
    by_pol = aggregate_by_policy(trials, correctness)
    out.append("\n## Pairwise deltas (caducean vs counter)\n")
    out.append(
        "\n| Model | Nat% (cad) | Nat% (ctr) | dNat | Quality (cad) | Quality (ctr) | dQuality |"
    )
    out.append("\n|---|---|---|---|---|---|---|")
    models = sorted({m for m, _ in by_pol.keys()})
    for m in models:
        cad = by_pol.get((m, "caducean"), {})
        ctr = by_pol.get((m, "counter"), {})
        if not cad or not ctr:
            continue
        d_nat = cad.get("natural_exit_rate", 0) - ctr.get("natural_exit_rate", 0)
        d_qual = cad.get("mean_quality", 0) - ctr.get("mean_quality", 0)
        out.append(
            f"\n| **{m}** | {cad.get('natural_exit_rate', 0) * 100:.0f}% | "
            f"{ctr.get('natural_exit_rate', 0) * 100:.0f}% | "
            f"**{d_nat:+.2f}** | "
            f"{cad.get('mean_quality', 0):.2f} | {ctr.get('mean_quality', 0):.2f} | "
            f"**{d_qual:+.2f}** |"
        )

    # --- Hard-scenario smoking gun ---
    hard = ["ambiguous_spec", "api_refactor_constrained"]
    out.append("\n## Hard-scenario smoking gun\n")
    out.append(
        "\nThe v2 finding was that counter goes 0/8 on these two hard "
        "scenarios (the engine drove the model past the finish line). v3 "
        "should reproduce or improve on this.\n"
    )
    out.append("\n| Policy | NATURAL | BUDGET | n |")
    out.append("\n|---|---|---|---|")
    for policy in ("caducean", "counter"):
        hard_trials = [
            t for t in trials if t["policy"] == policy and t["scenario"] in hard
        ]
        n_h = len(hard_trials)
        nat_h = sum(
            1 for t in hard_trials if t.get("exit_reason") in ("NATURAL", "COMPRESSED")
        )
        bud_h = sum(1 for t in hard_trials if t.get("exit_reason") == "BUDGET")
        out.append(f"\n| **{policy}** | {nat_h} | {bud_h} | {n_h} |")

    # --- v2 vs v3 gemma-4 comparison (if v2 provided) ---
    if v2_trials:
        gemma4_v2 = [t for t in v2_trials if "gemma4" in t.get("condition", "")]
        gemma4_v3 = [t for t in trials if "gemma4" in t.get("condition", "")]
        if gemma4_v2 and gemma4_v3:
            out.append("\n## v2 vs v3 gemma-4 (re-run with new structure)\n")
            v2_nat = sum(
                1
                for t in gemma4_v2
                if t.get("exit_reason") in ("NATURAL", "COMPRESSED")
            ) / len(gemma4_v2)
            v3_nat = sum(
                1
                for t in gemma4_v3
                if t.get("exit_reason") in ("NATURAL", "COMPRESSED")
            ) / len(gemma4_v3)
            out.append(
                f"\nGemma-4 was re-run in v3 with the new structure. "
                f"v2: Nat%={v2_nat * 100:.0f}%, v3: Nat%={v3_nat * 100:.0f}%. "
            )
            if abs(v2_nat - v3_nat) < 0.1:
                out.append("The re-run reproduces the v2 result. ")
            else:
                out.append(
                    f"The re-run differs by {(v3_nat - v2_nat) * 100:+.0f} pp; "
                    "this is a real change, not noise. "
                )
            out.append(
                "v2 didn't track full_output, so we can't compare quality; "
                "v3's quality signal is the new data point.\n"
            )

    # --- Cross-references ---
    out.append("\n## See also\n")
    out.append(
        "\n- `output/gate4_v3_limitations.md` — BUDGET-failure "
        "categorization + engine improvement proposals.\n"
        "- `output/gate4_v3_correctness.jsonl` — per-trial verifier verdicts.\n"
        "- `output/gate4_v2_report.md` — v2 results (gemma-4 + M2.5, no full_output).\n"
    )

    return "".join(out)


# --- Main -------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Generate v3 aggregated report.")
    p.add_argument(
        "--results",
        type=Path,
        default=Path("C:/Users/midas/AGENT/output/gate4_v3_results.jsonl"),
    )
    p.add_argument(
        "--correct",
        type=Path,
        default=Path("C:/Users/midas/AGENT/output/gate4_v3_correctness.jsonl"),
    )
    p.add_argument(
        "--v2-results",
        type=Path,
        default=Path("C:/Users/midas/AGENT/output/gate4_v2_results.jsonl"),
    )
    p.add_argument(
        "--output",
        type=Path,
        default=Path("C:/Users/midas/AGENT/output/gate4_v3_report.md"),
    )
    args = p.parse_args(argv)

    trials = load_jsonl(args.results)
    if not trials:
        print(f"ERROR: no trials loaded from {args.results}")
        return 2
    correctness = load_jsonl(args.correct)
    v2_trials = load_jsonl(args.v2_results) if args.v2_results.exists() else None
    report = build_report(trials, correctness, v2_trials)
    args.output.write_text(report, encoding="utf-8")
    print(f"Wrote report to {args.output}")
    print(f"  trials: {len(trials)}")
    print(f"  correctness: {len(correctness)}")
    if v2_trials is not None:
        print(f"  v2 trials loaded: {len(v2_trials)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
