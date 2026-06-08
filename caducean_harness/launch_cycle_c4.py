#!/usr/bin/env python3
"""
C4 Adaptive Safety Net — mid-tier with adaptive safety net (C4).

Tests: Does the adaptive safety net (limit cycle detector) achieve ≥70% NATURAL on mid-tier?
Hypothesis: NATURAL rate jumps from 42% (C2) → 70%+ with adaptive safety net, while keeping safety net for genuine drift.

Pairing rule: Same (condition, scenario, seed) with counter control.
"""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

# Path setup
_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent
sys.path.insert(0, str(_ROOT))

from caducean_harness.gate4_c2_scenarios import MID_TIER_SCENARIOS
from caducean_harness.gate4_coupled_runner import COUPLED_CONDITION_PRESETS

# Output directory
OUTPUT_DIR = _ROOT / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Conditions to test (all 5, with adaptive safety net)
ENGINE_CONDITIONS = [
    "coupled_3_3_gemma4",
    "coupled_1_1_gemma4",
    "coupled_trio_3_3_gemma4",
    "coupled_1_1_3_3_gemma4",
    "coupled_2_1_3_3_gemma4",
]
COUNTER_CONDITIONS = [f"counter_{c}" for c in ENGINE_CONDITIONS]

SCENARIOS = [s.name for s in MID_TIER_SCENARIOS]

DEFAULT_SEEDS = 2


def already_done(out_path: Path, condition: str, scenario: str, seed: int) -> bool:
    """Check if a (condition, scenario, seed) trial is already in the JSONL."""
    if not out_path.exists():
        return False
    try:
        with open(out_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if (
                    r.get("condition") == condition
                    and r.get("scenario") == scenario
                    and r.get("seed") == seed
                ):
                    return True
    except OSError:
        return False
    return False


def run_one_trial(
    condition: str,
    scenario: str,
    seed: int,
    out_path: Path,
    stdout_path: Path,
    skip_existing: bool = False,
    adaptive_safety_net: bool = False,
) -> int:
    """Run one coupled trial. Returns the subprocess exit code."""
    if skip_existing and already_done(out_path, condition, scenario, seed):
        return 0

    cmd = [
        sys.executable,
        "gate4_coupled_runner.py",
        "--condition",
        condition,
        "--scenario",
        scenario,
        "--seed",
        str(seed),
        "--out",
        str(out_path),
    ]

    if adaptive_safety_net:
        cmd.extend(["--adaptive-safety-net"])

    with open(stdout_path, "a", encoding="utf-8") as stdout_f:
        proc = subprocess.Popen(
            cmd,
            cwd=str(_HERE),
            stdout=stdout_f,
            stderr=subprocess.STDOUT,
        )
        return proc.wait()


def run_cycle(
    conditions: list[str],
    scenarios: list[str],
    seeds: int,
    out_path: Path,
    stdout_path: Path,
    label: str,
    skip_existing: bool = False,
    adaptive_safety_net: bool = False,
) -> None:
    """Run a full C4 cycle (engine or counter)."""
    n_trials = len(conditions) * len(scenarios) * seeds
    print(f"\n{'=' * 72}")
    print(f"  {label}")
    print(f"  Conditions: {len(conditions)}")
    print(f"  Scenarios:  {len(scenarios)}")
    print(f"  Seeds:      {seeds}")
    print(f"  Trials:     {n_trials}")
    print(f"  Output:     {out_path}")
    print(f"  Stdout:     {stdout_path}")
    print(f"  Adaptive safety net: {adaptive_safety_net}")
    print(f"  Skip-existing: {skip_existing}")
    print(f"{'=' * 72}\n")

    trial_num = 0
    start_time = time.time()
    n_skipped = 0

    for condition in conditions:
        print(f"\n>>> Condition: {condition}")
        for scenario in scenarios:
            for seed in range(seeds):
                trial_num += 1
                elapsed = time.time() - start_time
                if skip_existing and already_done(out_path, condition, scenario, seed):
                    n_skipped += 1
                    print(
                        f"  [{trial_num}/{n_trials}] {condition}/{scenario}/seed={seed} "
                        f"(elapsed: {elapsed / 60:.1f} min) [SKIP]"
                    )
                    continue
                print(
                    f"  [{trial_num}/{n_trials}] {condition}/{scenario}/seed={seed} "
                    f"(elapsed: {elapsed / 60:.1f} min)"
                )

                exit_code = run_one_trial(
                    condition=condition,
                    scenario=scenario,
                    seed=seed,
                    out_path=out_path,
                    stdout_path=stdout_path,
                    skip_existing=skip_existing,
                    adaptive_safety_net=adaptive_safety_net,
                )

                if exit_code != 0:
                    print(f"    !! exit code {exit_code} (continuing)")

                if trial_num < n_trials:
                    time.sleep(1)

        if condition != conditions[-1]:
            print(f"  Condition cool-down 5s...")
            time.sleep(2)

    print(
        f"\n{label} done. Trials: {trial_num}. Skipped: {n_skipped}. "
        f"Elapsed: {(time.time() - start_time) / 60:.1f} min"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="C4 adaptive safety net")
    parser.add_argument(
        "--no-engine",
        action="store_true",
        help="Skip engine trials (counter only).",
    )
    parser.add_argument(
        "--no-counter",
        action="store_true",
        help="Skip counter trials (engine only).",
    )
    parser.add_argument(
        "--seeds",
        type=int,
        default=DEFAULT_SEEDS,
        help=f"Number of seeds per (condition, scenario). Default: {DEFAULT_SEEDS}.",
    )
    parser.add_argument(
        "--skip-existing",
        action="store_true",
        help="Skip (condition, scenario, seed) trials already present in output JSONL.",
    )
    parser.add_argument(
        "--conditions",
        nargs="+",
        help="Specific conditions to run (default: all 5).",
    )
    args = parser.parse_args()

    # Determine conditions
    if args.conditions:
        engine_conditions = args.conditions
        counter_conditions = [f"counter_{c}" for c in args.conditions]
    else:
        engine_conditions = ENGINE_CONDITIONS
        counter_conditions = COUNTER_CONDITIONS

    # Output paths
    engine_out = OUTPUT_DIR / "gate4_c4_mid_engine_results.jsonl"
    counter_out = OUTPUT_DIR / "gate4_c4_mid_counter_results.jsonl"
    engine_stdout = OUTPUT_DIR / "cycle_c4_mid_engine_stdout.log"
    counter_stdout = OUTPUT_DIR / "cycle_c4_mid_counter_stdout.log"

    print(
        f"C4 Adaptive Safety Net: mid-tier, {len(engine_conditions)} cond x {len(SCENARIOS)} scen x {args.seeds} seeds"
    )
    print(f"Scenarios: {SCENARIOS}")
    print(f"Adaptive safety net: ENABLED (limit cycle detector)")

    # Run engine (with adaptive safety net)
    if not args.no_engine:
        run_cycle(
            conditions=engine_conditions,
            scenarios=SCENARIOS,
            seeds=args.seeds,
            out_path=engine_out,
            stdout_path=engine_stdout,
            label=f"C4 ENGINE (mid-tier, adaptive safety net ENABLED)",
            skip_existing=args.skip_existing,
            adaptive_safety_net=True,
        )

    # Run counter (no safety net anyway)
    if not args.no_counter:
        run_cycle(
            conditions=counter_conditions,
            scenarios=SCENARIOS,
            seeds=args.seeds,
            out_path=counter_out,
            stdout_path=counter_stdout,
            label=f"C4 COUNTER (mid-tier)",
            skip_existing=args.skip_existing,
            adaptive_safety_net=False,
        )

    print(f"\nAll C4 runs done. Postprocess with:")
    print(f"  python caducean_harness/gate4_postprocess_c2.py --tier mid --c4")
    return 0


if __name__ == "__main__":
    sys.exit(main())
