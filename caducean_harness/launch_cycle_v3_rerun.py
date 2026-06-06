r"""Launch the v3.0 matrix RE-RUN with the v3.1 fix in place.

This re-runs the full 56-trial v3.0 matrix (kimi-25 + gemma-4 x
caducean/counter x 7 scenarios x 2 seeds) using the same
launch_cycle_v3.py matrix but writing to a new file. The v3.1
fix (Scenario.is_terminal_text) is in gate4_runner.py and will
fire on invalid_action in BOTH arms (caducean and counter).

Expected: the 2 caducean_gemma4/invalid_action BUDGETs in v3.0
convert to NATURAL (validated in the v3.1 mini cycle of 8 trials).
We expect ~6 BUDGET total in the re-run (down from 14 in v3.0),
all from counter arms on the harder scenarios.

Output (separate from v3.0 so TRIALS_DATA.md references are
preserved):
  output/gate4_v3_rerun_results.jsonl
  output/cycle_v3_rerun.log
  output/cycle_v3_rerun_stdout.log

    python "C:/Users/midas/AGENT/caducean_harness/launch_cycle_v3_rerun.py"

After it returns, monitor with:

    # Trial count
    Get-Content "C:\Users\midas\AGENT\output\gate4_v3_rerun_results.jsonl" | Measure-Object -Line

    # Tail log
    Get-Content "C:\Users\midas\AGENT\output\cycle_v3_rerun.log" -Tail 20

When done (output stops growing for 5+ min):

    # Postprocess the re-run
    python caducean_harness/gate4_postprocess.py 2>&1
    # (uses default v3 paths; for the re-run, copy the deliverables
    # to gate4_v3_rerun_* files manually OR use --results override)

Expected wall time: ~95 min for 56 trials (same as v3.0 — the
LLM calls are the bottleneck, not the runner-level fix).
"""

import subprocess
import sys
from pathlib import Path

MATRIX_DIR = Path("C:/Users/midas/AGENT/caducean_harness")
LOG_PATH = MATRIX_DIR.parent / "output" / "cycle_v3_rerun.log"
RESULTS_PATH = MATRIX_DIR.parent / "output" / "gate4_v3_rerun_results.jsonl"

LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)

# Windows process creation flags
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200

STDOUT_PATH = MATRIX_DIR.parent / "output" / "cycle_v3_rerun_stdout.log"

with (
    open(STDOUT_PATH, "w", encoding="utf-8") as stdout_f,
    open(LOG_PATH, "w", encoding="utf-8") as log_f,
):
    proc = subprocess.Popen(
        [
            sys.executable,
            "cycle_runner.py",
            "--seeds",
            "2",
            "--batch-size",
            "2",
            "--cooldown-s",
            "30",
            "--out",
            str(RESULTS_PATH),
            "--log",
            str(LOG_PATH),
        ],
        cwd=str(MATRIX_DIR),
        stdout=stdout_f,
        stderr=subprocess.STDOUT,
        close_fds=True,
        creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
    )

print(f"Launched v3.0 re-run (with v3.1 fix) PID {proc.pid}")
print(f"Per-trial log: {LOG_PATH}")
print(f"Per-trial JSONL: {RESULTS_PATH}")
print(f"Stdout (progress): {STDOUT_PATH}")
print()
print("Monitor:")
print(f"  trials done:  Get-Content '{RESULTS_PATH}' | Measure-Object -Line")
print(f"  tail log:     Get-Content '{LOG_PATH}' -Tail 20")
print(f"  tail stdout:  Get-Content '{STDOUT_PATH}' -Tail 20")
print()
print("Expected: 56 trials, ~6-8 BUDGET (down from 14 in v3.0 —")
print("invalid_action converts to NATURAL on both arms via the v3.1 fix).")
print("Compare: v3.0 had 2 caducean + 12 counter = 14 BUDGET.")
print("         v3.1 mini cycle had 0 BUDGET on invalid_action (8 trials).")
print(
    "         Re-run should have 0 BUDGET on invalid_action + ~6 on others = ~6 total."
)
