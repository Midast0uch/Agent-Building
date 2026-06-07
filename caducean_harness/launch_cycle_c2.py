#!/usr/bin/env python3
"""
C2 Long-Tier Cycle Launcher — uses existing gate4_coupled_runner with C2 scenarios.

Tests the C2 hypothesis: efficiency gain (1.6-2.4x) holds at MID and LONG tiers.

Tier stratification (skill discipline):
- short: budget 5-15   (C1 covered this)
- mid:   budget 16-100 (typical coding session)
- long:  budget 100-200 (multi-file refactors)

Gate 1 criteria (all 3 tiers):
- task_completion_quality >= 0.70
- natural_exit_rate >= 0.70
- efficiency >= 1.10

Usage:
    python caducean_harness/launch_cycle_c2.py --tier mid --seeds 2
    python caducean_harness/launch_cycle_c2.py --tier long --seeds 2
    python caducean_harness/launch_cycle_c2.py --tier all --seeds 2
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

from caducean_harness.gate4_c2_scenarios import MID_TIER_SCENARIOS, LONG_TIER_SCENARIOS
from caducean_harness.gate4_coupled_runner import COUPLED_CONDITION_PRESETS

# Output directory
OUTPUT_DIR = _ROOT / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Conditions (same 5 as C1)
ENGINE_CONDITIONS = [
    "coupled_3_3_gemma4",
    "coupled_1_1_gemma4",
    "coupled_trio_3_3_gemma4",
    "coupled_1_1_3_3_gemma4",
    "coupled_2_1_3_3_gemma4",
]
COUNTER_CONDITIONS = [f"counter_{c}" for c in ENGINE_CONDITIONS]

# Scenario groups by tier
from caducean_harness.gate4_runner import SCENARIOS as SHORT_SCENARIOS

TIER_SCENARIOS = {
    "short": [s.name for s in SHORT_SCENARIOS],
    "mid": [s.name for s in MID_TIER_SCENARIOS],
    "long": [s.name for s in LONG_TIER_SCENARIOS],
}

DEFAULT_SEEDS = 2

# Detached process flags (Windows)
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200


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
    log_path: Path,
    stdout_path: Path,
    skip_existing: bool = False,
) -> int:
    """Run one coupled trial using gate4_coupled_runner. Returns the subprocess exit code."""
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
    log_path: Path,
    stdout_path: Path,
    label: str,
    skip_existing: bool = False,
) -> None:
    """Run a full C2 cycle (engine or counter) for given tier."""
    n_trials = len(conditions) * len(scenarios) * seeds
    print(f"\n{'=' * 72}")
    print(f"  {label}")
    print(f"  Conditions: {len(conditions)}")
    print(f"  Scenarios:  {len(scenarios)}")
    print(f"  Seeds:      {seeds}")
    print(f"  Trials:     {n_trials}")
    print(f"  Output:     {out_path}")
    print(f"  Stdout:     {stdout_path}")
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
                    log_path=log_path,
                    stdout_path=stdout_path,
                    skip_existing=skip_existing,
                )

                if exit_code != 0:
                    print(f"    !! exit code {exit_code} (continuing)")

                if trial_num < n_trials:
                    time.sleep(2)  # TRIAL_COOLDOWN_S

        if condition != conditions[-1]:
            print(f"  Condition cool-down 5s...")
            time.sleep(5)  # CONDITION_COOLDOWN_S

    print(
        f"\n{label} done. Trials: {trial_num}. Skipped: {n_skipped}. "
        f"Elapsed: {(time.time() - start_time) / 60:.1f} min"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="C2 long-tier cycle launcher")
    parser.add_argument(
        "--tier",
        choices=["short", "mid", "long", "all"],
        default="mid",
        help="Which tier to test. Default: mid.",
    )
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

    # Determine scenarios
    if args.tier == "all":
        scenarios = (
            TIER_SCENARIOS["short"] + TIER_SCENARIOS["mid"] + TIER_SCENARIOS["long"]
        )
    else:
        scenarios = TIER_SCENARIOS[args.tier]

    if not scenarios:
        print(f"No scenarios for tier: {args.tier}", file=sys.stderr)
        return 1

    # Determine conditions
    if args.conditions:
        engine_conditions = args.conditions
        counter_conditions = [f"counter_{c}" for c in args.conditions]
    else:
        engine_conditions = ENGINE_CONDITIONS
        counter_conditions = COUNTER_CONDITIONS

    # Output paths
    tier_suffix = args.tier if args.tier != "all" else "all"
    engine_out = OUTPUT_DIR / f"gate4_c2_{tier_suffix}_engine_results.jsonl"
    counter_out = OUTPUT_DIR / f"gate4_c2_{tier_suffix}_counter_results.jsonl"
    engine_log = OUTPUT_DIR / f"cycle_c2_{tier_suffix}_engine.log"
    counter_log = OUTPUT_DIR / f"cycle_c2_{tier_suffix}_counter.log"
    engine_stdout = OUTPUT_DIR / f"cycle_c2_{tier_suffix}_engine_stdout.log"
    counter_stdout = OUTPUT_DIR / f"cycle_c2_{tier_suffix}_counter_stdout.log"

    print(
        f"C2 Cycle: tier={args.tier}, scenarios={len(scenarios)}, conditions={len(engine_conditions)}, seeds={args.seeds}"
    )
    print(f"Scenarios: {scenarios}")

    # Run engine
    if not args.no_engine:
        run_cycle(
            conditions=engine_conditions,
            scenarios=scenarios,
            seeds=args.seeds,
            out_path=engine_out,
            log_path=engine_log,
            stdout_path=engine_stdout,
            label=f"C2 ENGINE ({args.tier.upper()} tier: {len(engine_conditions)} cond x {len(scenarios)} scen x {args.seeds} seeds)",
            skip_existing=args.skip_existing,
        )

    # Run counter
    if not args.no_counter:
        run_cycle(
            conditions=counter_conditions,
            scenarios=scenarios,
            seeds=args.seeds,
            out_path=counter_out,
            log_path=counter_log,
            stdout_path=counter_stdout,
            label=f"C2 COUNTER ({args.tier.upper()} tier: {len(counter_conditions)} cond x {len(scenarios)} scen x {args.seeds} seeds)",
            skip_existing=args.skip_existing,
        )

    print(f"\nAll C2 runs done. Postprocess with:")
    print(f"  python caducean_harness/gate4_postprocess_c2.py --tier {args.tier}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
