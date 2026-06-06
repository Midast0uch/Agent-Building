r"""Launch the C1 coupled-runner trials in sequence.

Step C1 of the C->B->A->D->C1 sequence. Tests the field-theory
coupling hypothesis: do coupled CaduceanEngine sessions achieve
the predicted Twrap that solo sessions cannot?

For each coupled condition (5 engine + 5 counter = 10 conditions)
and each scenario (7) and each seed (2), runs one trial via
`gate4_coupled_runner.py --condition ... --scenario ... --seed ...`.

Engine presets:
  - coupled_3_3_gemma4         -- the (3, 3) primary. Headline C1 test.
  - coupled_1_1_gemma4         -- control: no breakdown expected.
  - coupled_trio_3_3_gemma4    -- scale: 3 sessions at (3, 3).
  - coupled_1_1_3_3_gemma4     -- resonance: rational 1:3 ratio.
  - coupled_2_1_3_3_gemma4     -- resonance: irrational ratio.

Counter presets (skill pairing rule, identical workload_id+seed):
  - counter_coupled_3_3_gemma4
  - counter_coupled_1_1_gemma4
  - counter_coupled_trio_3_3_gemma4
  - counter_coupled_1_1_3_3_gemma4
  - counter_coupled_2_1_3_3_gemma4

C1 matrix: 10 conditions x 7 scenarios x 2 seeds = 140 trials.
Est wall time: ~5 hours at 30-60s per trial.

Sequential (not parallel). Each trial is a subprocess call to
`gate4_coupled_runner.py` with cool-downs between trials (rate
limit handling) and longer cool-downs between conditions.

Output: one JSONL file for engine trials, one for counter trials:
  output/gate4_c1_engine_results.jsonl
  output/gate4_c1_counter_results.jsonl

Logs:
  output/cycle_c1_engine.log
  output/cycle_c1_engine_stdout.log
  output/cycle_c1_counter.log
  output/cycle_c1_counter_stdout.log

Usage:

    # Full C1 cycle (10 conditions x 7 scenarios x 2 seeds = 140 trials)
    python "C:/Users/midas/AGENT/caducean_harness/launch_cycle_c1.py"

    # Engine-only (5 conditions x 7 x 2 = 70 trials, ~2.5h)
    python "C:/Users/midas/AGENT/caducean_harness/launch_cycle_c1.py --no-counter"

    # Counter-only (5 conditions x 7 x 2 = 70 trials, ~2.5h)
    python "C:/Users/midas/AGENT/caducean_harness/launch_cycle_c1.py --no-engine"

    # Smoke (1 condition x 1 scenario x 1 seed, fast)
    python "C:/Users/midas/AGENT/caducean_harness/launch_cycle_c1.py --smoke"
"""

import argparse
import subprocess
import sys
import time
from pathlib import Path

# --- Path setup (mirror cycle_runner.py) -----------------------------------
_HERE = Path(__file__).resolve().parent  # AGENT/caducean_harness/
_ROOT = _HERE.parent  # AGENT/
_KERNEL_SRC = _ROOT / "caducean_kernel" / "src"
for p in (str(_ROOT), str(_KERNEL_SRC)):
    if p not in sys.path:
        sys.path.insert(0, p)

# --- Configuration ---------------------------------------------------------

MATRIX_DIR = _HERE
OUTPUT_DIR = _ROOT / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Skill headline: paired engine/counter, run together.
# Order: PRIMARY first (coupled_3_3), then control (coupled_1_1), then
# the secondary tests (trio, resonance). The counter runs are interleaved
# per condition for paired analysis.
ENGINE_CONDITIONS = [
    "coupled_3_3_gemma4",  # PRIMARY: does coupling recover (3,3) Twrap?
    "coupled_1_1_gemma4",  # CONTROL: no breakdown expected
    "coupled_trio_3_3_gemma4",  # SCALE: 3 sessions at (3, 3)
    "coupled_1_1_3_3_gemma4",  # RESONANCE: rational 1:3 ratio
    "coupled_2_1_3_3_gemma4",  # RESONANCE: irrational ratio
]
COUNTER_CONDITIONS = [f"counter_{c}" for c in ENGINE_CONDITIONS]

SCENARIOS = [
    "happy_path",
    "adversarial_trick",
    "error_injection",
    "invalid_action",
    "long_horizon",
    "ambiguous_spec",
    "api_refactor_constrained",
]

# Default seeds: 2 (matches the D-series)
DEFAULT_SEEDS = 2

# Cool-down between trials (seconds). The coupled runner doesn't have
# built-in rate-limit handling, so the launcher adds it. 30s matches
# the D-series cycle_runner's --cooldown-s.
TRIAL_COOLDOWN_S = 30

# Cool-down between conditions (seconds)
CONDITION_COOLDOWN_S = 60

# Windows process creation flags (background, no console)
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200


# --- Single-trial execution ------------------------------------------------


def already_done(out_path: Path, condition: str, scenario: str, seed: int) -> bool:
    """Check if a (condition, scenario, seed) trial is already in the JSONL.

    Used to resume a killed cycle without redoing completed trials.
    """
    if not out_path.exists():
        return False
    import json as _json

    try:
        with open(out_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = _json.loads(line)
                except _json.JSONDecodeError:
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
    """Run one coupled trial. Returns the subprocess exit code.

    If skip_existing is True and the (condition, scenario, seed) is
    already in out_path, return 0 immediately without launching.
    """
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
            cwd=str(MATRIX_DIR),
            stdout=stdout_f,
            stderr=subprocess.STDOUT,
            close_fds=True,
            creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
        )
        return proc.wait()


# --- Cycle driver ----------------------------------------------------------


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
    """Run a full C1 cycle (engine or counter).

    If ``skip_existing`` is True, trials already present in ``out_path``
    are skipped (the trial is reported as [SKIP] and exit_code=0).
    """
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
                        f"(elapsed: {elapsed / 60:.1f} min) [SKIP — already in {out_path.name}]"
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

                # Cool-down between trials
                if trial_num < n_trials:
                    time.sleep(TRIAL_COOLDOWN_S)

        # Cool-down between conditions
        if condition != conditions[-1]:
            print(f"  Condition cool-down {CONDITION_COOLDOWN_S}s...")
            time.sleep(CONDITION_COOLDOWN_S)

    print(
        f"\n{label} done. Trials: {trial_num}. Skipped: {n_skipped}. "
        f"Elapsed: {(time.time() - start_time) / 60:.1f} min"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="C1 coupled-runner cycle launcher")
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
        "--smoke",
        action="store_true",
        help="Smoke run: 1 condition x 1 scenario x 1 seed, fast.",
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
    args = parser.parse_args()

    # Output paths
    engine_out = OUTPUT_DIR / "gate4_c1_engine_results.jsonl"
    counter_out = OUTPUT_DIR / "gate4_c1_counter_results.jsonl"
    engine_log = OUTPUT_DIR / "cycle_c1_engine.log"
    counter_log = OUTPUT_DIR / "cycle_c1_counter.log"
    engine_stdout = OUTPUT_DIR / "cycle_c1_engine_stdout.log"
    counter_stdout = OUTPUT_DIR / "cycle_c1_counter_stdout.log"

    # Smoke run: 1 condition x 1 scenario x 1 seed
    if args.smoke:
        conditions = [ENGINE_CONDITIONS[0]]  # coupled_3_3_gemma4
        scenarios = [SCENARIOS[0]]  # happy_path
        seeds = 1
        engine_out = OUTPUT_DIR / "gate4_c1_smoke_results.jsonl"
        engine_log = OUTPUT_DIR / "cycle_c1_smoke.log"
        engine_stdout = OUTPUT_DIR / "cycle_c1_smoke_stdout.log"
        run_cycle(
            conditions=conditions,
            scenarios=scenarios,
            seeds=seeds,
            out_path=engine_out,
            log_path=engine_log,
            stdout_path=engine_stdout,
            label="C1 SMOKE (1 trial)",
            skip_existing=args.skip_existing,
        )
        return 0

    # Full cycle
    if not args.no_engine:
        run_cycle(
            conditions=ENGINE_CONDITIONS,
            scenarios=SCENARIOS,
            seeds=args.seeds,
            out_path=engine_out,
            log_path=engine_log,
            stdout_path=engine_stdout,
            label="C1 ENGINE (5 conditions x 7 scenarios x N seeds)",
            skip_existing=args.skip_existing,
        )

    if not args.no_counter:
        run_cycle(
            conditions=COUNTER_CONDITIONS,
            scenarios=SCENARIOS,
            seeds=args.seeds,
            out_path=counter_out,
            log_path=counter_log,
            stdout_path=counter_stdout,
            label="C1 COUNTER (5 conditions x 7 scenarios x N seeds)",
            skip_existing=args.skip_existing,
        )

    print(f"\nAll C1 runs done. Postprocess with:")
    print(f"  python caducean_harness/gate4_postprocess_coupled.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
