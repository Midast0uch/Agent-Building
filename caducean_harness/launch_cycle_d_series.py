r"""Launch the D-series focused (l, m) cells in sequence.

Step D of the C->B->A->D sequence. The v4.0 smoke (24 trials) gave
us a clean field-theory result on 3 cells, plus an interesting Twrap
falsification on the (3, 3) cell. The D-series extends this with
focused 14-16 trial runs on each cell to confirm/refute the findings:

  D2 (3, 3) -- the headline: Twrap_obs vs Twrap_pred mismatch (94.7%
              off in the smoke). The simple "Twrap ~ 1/c_eff" scaling
              breaks at high c_eff. Focused run confirms or refutes.
              User priority -- started first.

  D1 (2, 1) -- safety net: 3/8 smoke trials were TOPO_VIOLATION exits.
              Focused run shows whether the v3.3 bias is preventing
              these at scale, or whether the v3.2 engine is doing
              the work. Validates the safety architecture.

  D3 (1, 1) -- control / reproducibility: 8/8 NATURAL with Twrap
              match 0.0% in the smoke. Focused run checks whether
              this is robust or lucky.

  D4 (4, 1) -- curve extension: c_eff=2.915 (between (3,3)=3.00 and
              (2,2)=2.00). Tests whether the Twrap breakdown is
              monotonic with c_eff or has a specific threshold.
              This is a NEW cell added to CONDITIONS in commit
              just before this launcher.

Each focused run: 7 scenarios x 2 seeds = 14 trials, ~30 min wall
time per cell. Total: 4 cells x 14 = 56 trials, ~2 hours.

Sequential (not parallel) so the cycle_runner writes summaries
between cells. Each cell writes to its own output file:

  output/gate4_d2_focused_results.jsonl   (3, 3) -- FIRST
  output/gate4_d1_focused_results.jsonl   (2, 1) -- second
  output/gate4_d3_focused_results.jsonl   (1, 1) -- third
  output/gate4_d4_focused_results.jsonl   (4, 1) -- fourth (new cell)

Logs:
  output/cycle_d2_focused.log
  output/cycle_d2_focused_stdout.log
  (and similarly for d1/d3/d4)

Runs in parallel with:
  - PID 20228: v3.0 re-run resume (33 trials, ~57 min remaining)
  - Background: cycle_runner handles rate-limit cooldowns

Usage:

    python "C:/Users/midas/AGENT/caducean_harness/launch_cycle_d_series.py"
"""

import subprocess
import sys
from pathlib import Path

MATRIX_DIR = Path("C:/Users/midas/AGENT/caducean_harness")
OUTPUT_DIR = MATRIX_DIR.parent / "output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# Order: D2 first (user priority), then D1, D3, D4.
# Each entry: (label, condition_id, winding_label, output_stem)
D_SERIES = [
    ("D2", "caducean_l3_m3_gemma4", "(3, 3)", "gate4_d2_focused_results"),
    ("D1", "caducean_l2_m1_gemma4", "(2, 1)", "gate4_d1_focused_results"),
    ("D3", "caducean_gemma4", "(1, 1)", "gate4_d3_focused_results"),
    ("D4", "caducean_l4_m1_gemma4", "(4, 1)", "gate4_d4_focused_results"),
]

# Focused trial budget: 7 scenarios x 2 seeds = 14 trials per cell.
SEEDS = 2
SCENARIOS = [
    "happy_path",
    "adversarial_trick",
    "error_injection",
    "invalid_action",
    "long_horizon",
    "ambiguous_spec",
    "api_refactor_constrained",
]

# Windows process creation flags (background, no console)
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200


def run_one_cell(label: str, condition: str, winding: str, out_stem: str) -> None:
    """Run one focused (l, m) cell. Blocks until cycle_runner exits."""
    results_path = OUTPUT_DIR / f"{out_stem}.jsonl"
    log_path = (
        OUTPUT_DIR
        / f"cycle_{out_stem.replace('gate4_', '').replace('_results', '')}.log"
    )
    stdout_path = (
        OUTPUT_DIR
        / f"cycle_{out_stem.replace('gate4_', '').replace('_results', '')}_stdout.log"
    )

    cmd = [
        sys.executable,
        "cycle_runner.py",
        "--seeds",
        str(SEEDS),
        "--batch-size",
        "2",
        "--cooldown-s",
        "30",
        "--out",
        str(results_path),
        "--log",
        str(log_path),
        "--conditions",
        condition,
        "--scenarios",
    ] + SCENARIOS

    n_trials = SEEDS * len(SCENARIOS)
    print(f"\n{'=' * 72}")
    print(f"  {label}: {winding}  (condition={condition})")
    print(f"  Trials:  {n_trials}  ({SEEDS} seeds x {len(SCENARIOS)} scenarios)")
    print(f"  Output:  {results_path}")
    print(f"  Log:     {log_path}")
    print(f"  Stdout:  {stdout_path}")
    print(f"{'=' * 72}\n")

    with open(stdout_path, "w", encoding="utf-8") as stdout_f:
        proc = subprocess.Popen(
            cmd,
            cwd=str(MATRIX_DIR),
            stdout=stdout_f,
            stderr=subprocess.STDOUT,
            close_fds=True,
            creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
        )
        print(f"Launched {label} PID {proc.pid}")
        print(f"  Monitor: wc -l '{results_path}'")
        print(f"  Tail:    tail -20 '{stdout_path}'")
        print(f"  Waiting for cycle_runner to exit...")

        # Block until the cycle_runner exits.
        proc.wait()

    print(f"\n{label} done. Exit code: {proc.returncode}")
    print(
        f"  Trials written: {sum(1 for _ in results_path.open('r', encoding='utf-8') if _.strip())}"
    )


def main() -> int:
    print(f"Launching D-series focused runs (sequential, 4 cells)")
    print(f"  Order: {' -> '.join(d[0] for d in D_SERIES)}")
    print(f"  Total trials: {len(D_SERIES) * SEEDS * len(SCENARIOS)}")
    print(f"  Total est wall: ~2 hours")
    print(f"  Output dir: {OUTPUT_DIR}")

    for label, condition, winding, out_stem in D_SERIES:
        run_one_cell(label, condition, winding, out_stem)

    print(f"\nAll D-series runs done.")
    print(f"Postprocess all cells with:")
    print(
        f"  python caducean_harness/gate4_postprocess_v4.py --smoke "
        f"output/gate4_d2_focused_results.jsonl ..."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
