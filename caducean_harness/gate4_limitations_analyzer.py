"""
gate4_limitations_analyzer.py
=============================

Categorizes BUDGET-failure trials in v3 results to find engine limitations.

Why this exists
---------------
Per the researcher-experimenter skill: "A run that exits BUDGET in a caducean
policy means the physics didn't terminate when it should have. That's a bug,
not a result." This module finds those bugs by reading the per-step trajectory
and classifying each BUDGET trial into a failure mode. The output is a
markdown report with:
  - counts per category
  - example trial IDs
  - average progress at exit
  - hypothesis about engine fix
  - proposed code change

Failure categories
------------------
1. STUCK          - low x/y growth across the trajectory (engine signal not
                    strong enough to fire; model genuinely stuck)
2. NO_PARSE       - total x+y growth is zero (model output has no <expand>
                    blocks; format issue, not engine bug)
3. GENUINE_LONG   - real progress right up to the budget (task is harder
                    than budget; tune budget up, not engine)
4. OSCILLATION    - x/y deltas have high variance (model confused; engine
                    should add hysteresis)
5. TOPO_VIOLATION - Q(t) at exit is near +/-1 (lone kink, topologically
                    forbidden on a compact domain; engine should detect
                    drift toward an unbalanced state and bias the
                    action_classifier to restore balance)
6. MIXED          - doesn't fit cleanly into above (manual review)

Q(t) = (x - y) / (x + y + 1)
   Q -> +1 means pure expansion (approaching a lone kink — forbidden on
        a compact domain by topological charge neutrality, field theory §8)
   Q -> -1 means pure compression (approaching a lone antikink — also
        forbidden)
   Q ->  0 means the wall-pair is balanced (topologically neutral)

This metric is a v3.1.5 addition, motivated by field-theory results shared
on 2026-06-06: on a compact domain, net topological charge must vanish;
a single kink can't exist, only wall-pairs. Sessions that hit BUDGET
should show Q drifting toward +/-1 (failed wall-pair that couldn't
close). Sessions that hit NATURAL should show Q oscillating around 0.

What this is NOT
----------------
This is the *diagnostic* phase of the engine-improvement loop, not the fix
phase. The fixes are tracked separately (likely in the kernel CHANGELOG.md)
and tested by re-running the affected scenarios.

Usage
-----
    # Default (reads v3, writes limitations.md)
    python "C:/Users/midas/AGENT/caducean_harness/gate4_limitations_analyzer.py"

    # Custom paths
    python "C:/Users/midas/AGENT/caducean_harness/gate4_limitations_analyzer.py" \\
        --input  output/gate4_v3_results.jsonl \\
        --output output/gate4_v3_limitations.md
"""

from __future__ import annotations

import argparse
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


# --- Topological charge metric (v3.1.5) ------------------------------------


# Q thresholds: |Q| > 0.85 means x/(x+y+1) is near 1 (lone kink). 0.85 is
# the field-theory-agnostic cutoff; 0.5 is the "weakly unbalanced" band.
Q_TOPO_VIOLATION = 0.85
Q_WEAKLY_UNBALANCED = 0.50


def compute_q(x: float, y: float) -> float:
    """Topological charge proxy: Q = (x - y) / (x + y + 1).

    +1 = pure expansion (lone kink, topologically forbidden)
    -1 = pure compression (lone antikink, topologically forbidden)
     0 = balanced wall-pair (topologically neutral)
    """
    return (x - y) / (x + y + 1.0)


def compute_q_trajectory(trial: dict) -> list[float]:
    """Compute Q(t) at every step in the trial.

    Reads cumulative x and y from the per-step trajectory; returns a list
    of Q values, one per step. Empty list if the trajectory is empty.
    """
    traj = trial.get("trajectory", [])
    out: list[float] = []
    for step in traj:
        x = float(step.get("x_cum", 0) or 0)
        y = float(step.get("y_cum", 0) or 0)
        out.append(compute_q(x, y))
    return out


def q_at_exit(trial: dict) -> float | None:
    """Q at the final step of the trial, or None if no trajectory."""
    q_traj = compute_q_trajectory(trial)
    if not q_traj:
        return None
    return q_traj[-1]


# --- Categorization rules ---------------------------------------------------


def categorize_trial(trial: dict) -> str:
    """Classify a BUDGET trial into a failure category.

    Heuristics, in order:
      1. NO_TRAJECTORY    - no per-step data captured (shouldn't happen in v3+)
      2. NO_PARSE         - total x+y growth is zero (format issue)
      3. TOPO_VIOLATION   - |Q(final)| > 0.85 (lone kink, topologically forbidden)
      4. OSCILLATION      - x or y delta variance > 10 (model confused, signal noisy)
      5. STUCK            - average progress < 2 (no real progress)
      6. GENUINE_LONG     - last step still has progress AND average progress >= 5
                            (task harder than budget; tune budget up)
      7. MIXED            - everything else (manual review)

    Note on ordering:
    - TOPO_VIOLATION fires BEFORE OSCILLATION because a session with
      high-variance deltas that ALSO ends at |Q| > 0.85 is failing for
      a different reason (drift to lone-kink) than pure noise.
    - OSCILLATION fires BEFORE STUCK and GENUINE_LONG because an
      oscillating model can have high average progress (8, 0, 8, 0 ->
      avg 4) but no real forward movement. We want to flag the noise,
      not the magnitude.
    """
    traj = trial.get("trajectory", [])
    if not traj:
        return "NO_TRAJECTORY"

    x_deltas = [s.get("x_delta", 0) for s in traj]
    y_deltas = [s.get("y_delta", 0) for s in traj]
    total_x = sum(x_deltas)
    total_y = sum(y_deltas)
    steps = len(traj)

    # 1. NO_PARSE: total x + y growth is zero (model output had no <expand>)
    if total_x == 0 and total_y == 0:
        return "NO_PARSE"

    # 2. TOPO_VIOLATION: |Q(final)| > 0.85 (lone kink — topologically
    #    forbidden on a compact domain). Field theory §8.
    q_final = compute_q(total_x, total_y)
    if abs(q_final) > Q_TOPO_VIOLATION:
        return "TOPO_VIOLATION"

    # 3. OSCILLATION: high variance in deltas. Check BEFORE STUCK and
    #    GENUINE_LONG because an oscillating model can have high avg
    #    progress (8,0,8,0 -> avg 4) without making real forward motion.
    if steps >= 3:
        try:
            x_var = statistics.variance(x_deltas) if len(x_deltas) > 1 else 0
            y_var = statistics.variance(y_deltas) if len(y_deltas) > 1 else 0
            if x_var > 10 or y_var > 10:
                return "OSCILLATION"
        except statistics.StatisticsError:
            pass

    # 4. STUCK: low average progress
    avg_progress = (total_x + total_y) / max(1, steps)
    if avg_progress < 2:
        return "STUCK"

    # 5. GENUINE_LONG: real progress right up to the budget
    last_x = x_deltas[-1] if x_deltas else 0
    last_y = y_deltas[-1] if y_deltas else 0
    if (last_x > 0 or last_y > 0) and avg_progress >= 5:
        return "GENUINE_LONG"

    return "MIXED"


# --- Engine-fix proposals (one per category) --------------------------------

ENGINE_FIX_PROPOSALS: dict[str, dict[str, str]] = {
    "STUCK": {
        "hypothesis": (
            "Engine's `should_exit` never returns True even though the model "
            "is genuinely stuck (low x/y growth). The phase clock advances but "
            "the consolidation criteria don't fire."
        ),
        "fix": (
            "Add a 'stuck threshold' to `engine.should_exit()`: if x+y growth "
            "is below `stuck_threshold` for `stuck_steps` consecutive steps, "
            "force exit with reason COMPRESSED. Default: threshold=2.0, steps=3."
        ),
    },
    "NO_PARSE": {
        "hypothesis": (
            "Model output contains narrative but no `<expand>` blocks. The "
            "engine's x counter stays at 0, so it sees 'no work done' and "
            "keeps the session going. The task is actually progressing in "
            "unstructured form, but the engine doesn't see it."
        ),
        "fix": (
            "Either (a) tighten the system prompt to make `<expand>` mandatory, "
            "or (b) count 'narrative lines' as a third metric (z) so the "
            "engine has visibility into unstructured work. (a) is cheaper; "
            "try first."
        ),
    },
    "GENUINE_LONG": {
        "hypothesis": (
            "Task is genuinely harder than the budget allows. The model is "
            "making real progress right up to the last step. This is a budget-"
            "tuning issue, not an engine bug."
        ),
        "fix": (
            "Increase the budget for affected scenarios. For v3 hard scenarios "
            "(`ambiguous_spec`, `api_refactor_constrained`), raise budget from "
            "10 to 12-14. Validate with a re-run."
        ),
    },
    "OSCILLATION": {
        "hypothesis": (
            "Model's outputs are inconsistent across steps (x and y deltas "
            "vary widely). The engine's `recommend` signal flips between "
            "EXPAND and COMPRESS, but the model can't lock onto a direction."
        ),
        "fix": (
            "Add hysteresis to `engine.recommend()`: the action recommendation "
            "should require the target_u to stay above the threshold for "
            "N consecutive steps before flipping. This prevents the engine "
            "from chasing the model's noise."
        ),
    },
    "MIXED": {
        "hypothesis": "Doesn't fit any clean category. Likely an interaction of "
        "multiple causes (e.g., partially parsed output AND budget too tight).",
        "fix": "Manual review: pick the trial, walk through the trajectory step "
        "by step, identify the specific failure. May surface a category we "
        "haven't classified yet.",
    },
    "TOPO_VIOLATION": {
        "hypothesis": (
            "Trial exited with |Q(final)| > 0.85 (lone kink, topologically "
            "forbidden on a compact domain per field theory §8). The session "
            "drifted toward an unbalanced expansion/compression state and "
            "could not close the wall-pair. Observed in all 3 v3.0 BUDGET "
            "failures at the time of writing: caducean_gemma4/invalid_action, "
            "counter_gemma4/api_refactor_constrained, counter_gemma4/error_injection. "
            "In each case, x grew monotonically (or near-monotonically) while y "
            "stayed at 0 or grew much slower."
        ),
        "fix": (
            "Add a `topology_violation` check to `engine.should_exit()`: if "
            "|Q(t)| > 0.85 for `topo_drift_steps` consecutive steps, force exit "
            "with a new reason TOPO_VIOLATION. The action_classifier should be "
            "biased (recommend COMPRESS when Q > 0.85, EXPAND when Q < -0.85) "
            "to push the session back toward balance. Default: threshold=0.85, "
            "drift_steps=2. This is a v3.2 candidate; validate with a v3-mini "
            "re-run on the 3 affected scenarios."
        ),
    },
    "NO_TRAJECTORY": {
        "hypothesis": "Trial exited BUDGET but the per-step trajectory is empty. "
        "This indicates a runner bug, not an engine bug.",
        "fix": "Investigate the runner: why did the trajectory not get populated? "
        "Possibly a silent exception in `step_fn`.",
    },
}


# --- Markdown report builder ------------------------------------------------


def build_report(
    trials: list[dict],
    counter_budget_count: int,
    total_trials: int,
) -> str:
    """Build the limitations markdown report."""
    out: list[str] = []

    # Header
    out.append("# Gate 4 v3 — Limitations & Engine Improvement Proposals\n")
    out.append("\nGenerated from the v3 trial results JSONL.\n")
    out.append(
        "\nPer the researcher-experimenter skill: *A run that exits BUDGET in a "
        "caducean policy means the physics didn't terminate when it should have. "
        "That's a bug, not a result.*\n"
    )

    # Summary
    caducean_budget = [
        t
        for t in trials
        if t.get("exit_reason") == "BUDGET" and t.get("policy") == "caducean"
    ]
    out.append(f"\n## Summary\n")
    out.append(f"\n- Total trials: **{total_trials}**")
    out.append(f"\n- BUDGET exits (caducean arm): **{len(caducean_budget)}**")
    out.append(
        f"\n- BUDGET exits (counter arm, for reference): **{counter_budget_count}** "
        f"(expected: high; counter is a no-engine baseline that should run until budget)"
    )

    # Categorize
    cat_counts: Counter = Counter()
    cat_examples: dict[str, list] = defaultdict(list)
    cat_progress: dict[str, list] = defaultdict(list)
    cat_q_final: dict[str, list] = defaultdict(list)  # v3.1.5: Q at exit per category
    cat_scenarios: dict[str, Counter] = defaultdict(Counter)
    for t in caducean_budget:
        cat = categorize_trial(t)
        cat_counts[cat] += 1
        if len(cat_examples[cat]) < 3:  # cap examples
            cat_examples[cat].append(t)
        traj = t.get("trajectory", [])
        final_x = traj[-1].get("x_cum", 0) if traj else 0
        final_y = traj[-1].get("y_cum", 0) if traj else 0
        cat_progress[cat].append((final_x, final_y, len(traj)))
        # v3.1.5: record Q at exit (topological charge proxy)
        q_final = q_at_exit(t)
        if q_final is not None:
            cat_q_final[cat].append(q_final)
        cat_scenarios[cat][t.get("scenario", "?")] += 1

    # Distribution table (v3.1.5: added "Mean |Q| at exit" column)
    out.append(f"\n## Failure mode distribution\n")
    out.append(
        f"\n| Category | n | Avg x at exit | Avg y at exit | Mean |Q| at exit | Avg steps | Top scenarios |"
    )
    out.append(f"\n|---|---|---|---|---|---|---|")
    for cat in sorted(cat_counts.keys()):
        n = cat_counts[cat]
        progs = cat_progress[cat]
        if progs:
            avg_x = sum(p[0] for p in progs) / len(progs)
            avg_y = sum(p[1] for p in progs) / len(progs)
            avg_steps = sum(p[2] for p in progs) / len(progs)
        else:
            avg_x = avg_y = avg_steps = 0
        # v3.1.5: mean |Q| at exit. 0.0 for categories where this metric
        # isn't meaningful (NO_TRAJECTORY, NO_PARSE). Em-dash for empty.
        q_vals = cat_q_final.get(cat, [])
        if q_vals:
            mean_abs_q = sum(abs(q) for q in q_vals) / len(q_vals)
            mean_q_str = f"{mean_abs_q:.2f}"
        else:
            mean_q_str = "—"
        top_scen = ", ".join(f"{s}({c})" for s, c in cat_scenarios[cat].most_common(3))
        out.append(
            f"\n| **{cat}** | {n} | {avg_x:.1f} | {avg_y:.1f} | {mean_q_str} | {avg_steps:.1f} | {top_scen} |"
        )

    # Per-category detail
    out.append(f"\n## Per-category detail\n")
    for cat in sorted(cat_counts.keys()):
        n = cat_counts[cat]
        out.append(f"\n### {cat} (n={n})\n")
        proposal = ENGINE_FIX_PROPOSALS.get(cat, {})
        if proposal:
            out.append(f"\n**Hypothesis.** {proposal.get('hypothesis', '?')}")
            out.append(f"\n\n**Proposed engine fix.** {proposal.get('fix', '?')}\n")
        # Examples
        if cat_examples[cat]:
            out.append(f"\n**Example trials:**\n")
            for t in cat_examples[cat]:
                traj = t.get("trajectory", [])
                final_x = traj[-1].get("x_cum", 0) if traj else 0
                final_y = traj[-1].get("y_cum", 0) if traj else 0
                # v3.1.5: include Q at exit in the per-trial line
                q_final = q_at_exit(t)
                q_str = f" Q={q_final:+.2f}" if q_final is not None else ""
                out.append(
                    f"\n- `{t.get('condition', '?')} / {t.get('scenario', '?')} / "
                    f"seed={t.get('seed', '?')}`: steps={t.get('steps', '?')}, "
                    f"x={final_x:.0f}, y={final_y:.0f}, "
                    f"latency={t.get('total_latency_s', 0):.0f}s{q_str}"
                )

    # Cross-references
    out.append(f"\n## What to do next\n")
    out.append(
        f"\n1. **Pick the largest category** (excluding MIXED and NO_TRAJECTORY). "
        f"That's where the engine-improvement effort has the highest leverage."
    )
    out.append(
        f"\n2. **Implement the proposed fix** in `caducean_kernel/src/caducean_kernel/engine.py` "
        f"or the relevant config file."
    )
    out.append(
        f"\n3. **Re-run a v3-mini** with just the affected scenarios (e.g., "
        f"`--scenario ambiguous_spec,api_refactor_constrained --seeds 2`) and "
        f"compare the new BUDGET count against this one."
    )
    out.append(f"\n4. **Update `CHANGELOG.md`** with the fix and the new numbers.")
    out.append("")

    return "".join(out)


# --- Main -------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Analyze BUDGET-failure trials in v3 results."
    )
    p.add_argument(
        "--input",
        type=Path,
        default=Path("C:/Users/midas/AGENT/output/gate4_v3_results.jsonl"),
        help="Path to v3 trial results JSONL.",
    )
    p.add_argument(
        "--output",
        type=Path,
        default=Path("C:/Users/midas/AGENT/output/gate4_v3_limitations.md"),
        help="Path to write the markdown report.",
    )
    args = p.parse_args(argv)

    if not args.input.exists():
        print(f"ERROR: input file not found: {args.input}")
        return 2

    trials: list[dict[str, Any]] = []
    with args.input.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                trials.append(json.loads(line))

    counter_budget = sum(
        1
        for t in trials
        if t.get("exit_reason") == "BUDGET" and t.get("policy") == "counter"
    )

    report = build_report(trials, counter_budget, len(trials))
    args.output.write_text(report, encoding="utf-8")
    print(f"Wrote limitations report to {args.output}")
    print(f"  trials: {len(trials)}")
    print(
        f"  caducean BUDGET: {sum(1 for t in trials if t.get('exit_reason') == 'BUDGET' and t.get('policy') == 'caducean')}"
    )
    print(f"  counter BUDGET (reference): {counter_budget}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
