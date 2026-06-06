r"""Launch the v3 cycle in a fully-detached background process.

Mirrors launch_cycle_v2.py but for the v3 matrix (kimi + gemma-4, 56 trials).
Defaults match the v3 spec:
  - 2 seeds per (condition, scenario) cell
  - batch_size 4 (smaller than v2's 6 because we have no model interleave
    between the two new conditions; kimi alone is a 1T MoE and slow, so
    smaller batches keep latency visible)
  - cooldown 30s between batches (same as v2)

    python "C:/Users/midas/AGENT/caducean_harness/launch_cycle_v3.py"

After it returns, monitor with:

    # Trial count
    Get-Content "C:\Users\midas\AGENT\output\gate4_v3_results.jsonl" | Measure-Object -Line

    # Tail log
    Get-Content "C:\Users\midas\AGENT\output\cycle_v3.log" -Tail 20

When done (per-trial output stops growing for 5+ min):

    # Correctness check (v3.1)
    python "C:/Users/midas/AGENT/caducean_harness/gate4_verify_runner.py"

Expected wall time: ~80-100 min for 56 trials (kimi is 1T MoE; gemma-4 is 31B).
"""

import subprocess
import sys
from pathlib import Path

MATRIX_DIR = Path("C:/Users/midas/AGENT/caducean_harness")
LOG_PATH = MATRIX_DIR.parent / "output" / "cycle_v3.log"
RESULTS_PATH = MATRIX_DIR.parent / "output" / "gate4_v3_results.jsonl"

LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)

# Windows process creation flags
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200

# IMPORTANT: redirect stdout to a separate file so the cycle's progress
# prints are visible. The cycle also writes its own log to cycle_v3.log,
# but its stdout is the actual trial-level output.
STDOUT_PATH = MATRIX_DIR.parent / "output" / "cycle_v3_stdout.log"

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
            "4",
            "--cooldown-s",
            "30",
        ],
        cwd=str(MATRIX_DIR),
        stdout=stdout_f,
        stderr=subprocess.STDOUT,
        close_fds=True,
        creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
    )

print(f"Launched cycle v3 PID {proc.pid}")
print(f"Per-trial log: {LOG_PATH}")
print(f"Per-trial JSONL: {RESULTS_PATH}")
print(f"Stdout (progress): {STDOUT_PATH}")
print()
print("Monitor:")
print(f"  trials done:  Get-Content '{RESULTS_PATH}' | Measure-Object -Line")
print(f"  tail log:     Get-Content '{LOG_PATH}' -Tail 20")
print(f"  tail stdout:  Get-Content '{STDOUT_PATH}' -Tail 20")
print()
print("When done, run the correctness check:")
print("  python caducean_harness/gate4_verify_runner.py")
