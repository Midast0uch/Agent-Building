r"""Launch the v2 cycle in a fully-detached background process.

Mirrors launch_matrix.py but for cycle_runner.py. The cycle takes ~80-90 min
(56 trials, ~80s avg, 9 inter-batch cooldowns of 30s each). We detach and
return immediately.

    python "C:/Users/midas/AGENT/caducean_harness/launch_cycle_v2.py"

After it returns, monitor with:

    # Trial count
    Get-Content "C:\Users\midas\AGENT\output\gate4_v2_results.jsonl" | Measure-Object -Line

    # Tail log
    Get-Content "C:\Users\midas\AGENT\output\cycle_v2.log" -Tail 20

When done:

    python "C:/Users/midas/AGENT/caducean_harness/aggregate_gate4.py" --input v2
"""

import subprocess
import sys
from pathlib import Path

MATRIX_DIR = Path("C:/Users/midas/AGENT/caducean_harness")
LOG_PATH = MATRIX_DIR.parent / "output" / "cycle_v2.log"
RESULTS_PATH = MATRIX_DIR.parent / "output" / "gate4_v2_results.jsonl"

LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)

# Windows process creation flags
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200

# IMPORTANT: redirect stdout to a separate file so the cycle's progress
# prints are visible. The cycle also writes its own log to cycle_v2.log,
# but its stdout is the actual trial-level output.
STDOUT_PATH = MATRIX_DIR.parent / "output" / "cycle_v2_stdout.log"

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
            "6",
            "--cooldown-s",
            "30",
        ],
        cwd=str(MATRIX_DIR),
        stdout=stdout_f,
        stderr=subprocess.STDOUT,
        creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
        close_fds=True,
    )

print(f"Launched cycle v2 PID {proc.pid}")
print(f"Per-trial log: {LOG_PATH}")
print(f"Per-trial JSONL: {RESULTS_PATH}")
print(f"Stdout (progress): {STDOUT_PATH}")
print()
print("Monitor:")
print(f"  trials done:  Get-Content '{RESULTS_PATH}' | Measure-Object -Line")
print(f"  tail log:     Get-Content '{LOG_PATH}' -Tail 20")
print(f"  tail stdout:  Get-Content '{STDOUT_PATH}' -Tail 20")
