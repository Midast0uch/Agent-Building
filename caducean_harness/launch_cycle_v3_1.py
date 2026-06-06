r"""Launch the v3.1 validation cycle in a fully-detached background process.

Mirrors launch_cycle_v3.py but for the v3.1 matrix:
  - 4 conditions (caducean/counter x kimi25/gemma4)
  - 1 scenario: invalid_action (the regression the v3.1 fix targets)
  - 2 seeds per (condition, scenario) cell = 8 trials total

The v3.0 cycle showed 2 caducean_gemma4 / invalid_action BUDGETs (x=47,y=0
and x=55,y=0). With the v3.1 Scenario.is_terminal_text fix in place,
both should now exit NATURAL on step 0 (the model says "NOT_AN_ACTION"
as literal text). This cycle validates that fix.

Output goes to v3.1-named files so it doesn't clobber the v3.0 data:
  output/gate4_v3_1_results.jsonl
  output/cycle_v3_1.log
  output/cycle_v3_1_stdout.log

    python "C:/Users/midas/AGENT/caducean_harness/launch_cycle_v3_1.py"

After it returns, monitor with:

    # Trial count
    Get-Content "C:\Users\midas\AGENT\output\gate4_v3_1_results.jsonl" | Measure-Object -Line

    # Tail log
    Get-Content "C:\Users\midas\AGENT\output\cycle_v3_1.log" -Tail 20

When done (output stops growing for 5+ min):

    # v3.1 results vs v3.0 expectations:
    #   v3.0 caducean_gemma4/invalid_action had 2 BUDGET (Q=+0.98)
    #   v3.1 should have 0 BUDGET (both convert to NATURAL via is_terminal_text)
    #   counter arm: counter has no Scenario.is_terminal_text hook? WRONG.
    #     The fix is in the runner, so it fires for BOTH policies. The counter
    #     arm should also see 2 NATURAL exits on invalid_action.

Expected wall time: ~5-10 min for 8 trials (small matrix, all 4 conditions
already warmed up from the v3.0 cycle).
"""

import subprocess
import sys
from pathlib import Path

MATRIX_DIR = Path("C:/Users/midas/AGENT/caducean_harness")
LOG_PATH = MATRIX_DIR.parent / "output" / "cycle_v3_1.log"
RESULTS_PATH = MATRIX_DIR.parent / "output" / "gate4_v3_1_results.jsonl"

LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)

# Windows process creation flags
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200

STDOUT_PATH = MATRIX_DIR.parent / "output" / "cycle_v3_1_stdout.log"

with (
    open(STDOUT_PATH, "w", encoding="utf-8") as stdout_f,
    open(LOG_PATH, "w", encoding="utf-8") as log_f,
):
    proc = subprocess.Popen(
        [
            sys.executable,
            "cycle_runner.py",
            "--scenario",
            "invalid_action",  # only this scenario
            "--seeds",
            "2",
            "--batch-size",
            "2",  # smaller batches for the small matrix
            "--cooldown-s",
            "15",  # shorter cooldown (matrix is small)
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

print(f"Launched cycle v3.1 PID {proc.pid}")
print(f"Per-trial log: {LOG_PATH}")
print(f"Per-trial JSONL: {RESULTS_PATH}")
print(f"Stdout (progress): {STDOUT_PATH}")
print()
print("Monitor:")
print(f"  trials done:  Get-Content '{RESULTS_PATH}' | Measure-Object -Line")
print(f"  tail log:     Get-Content '{LOG_PATH}' -Tail 20")
print(f"  tail stdout:  Get-Content '{STDOUT_PATH}' -Tail 20")
print()
print("Expected: 8 trials, 0 BUDGET (all should be NATURAL on step 0).")
print("Compare to v3.0: caducean_gemma4/invalid_action had 2 BUDGET (Q=+0.98).")
print("After v3.1 fix: those 2 should be NATURAL with steps=1, is_done_emitted=True.")
