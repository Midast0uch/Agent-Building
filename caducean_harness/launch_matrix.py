"""Launch the Gate 4 matrix in a fully-detached background process.

The matrix takes ~1.5-2.5 hours (60 trials, ~25-200s each). We can't run
that in a foreground bash call (5 min timeout). This launcher:
  1. Opens output/matrix.log
  2. Spawns the matrix with DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP so it
     survives parent termination
  3. Returns immediately

The matrix writes per-trial JSONL to output/gate4_results.jsonl as it runs.
Tail the log to check progress:

    cat "C:/Users/midas/AGENT/output/matrix.log"     # live progress
    wc -l "C:/Users/midas/AGENT/output/gate4_results.jsonl"  # trial count

When the matrix is done, aggregate with:

    python "C:/Users/midas/AGENT/caducean_harness/aggregate_gate4.py"
"""

import subprocess
import sys
from pathlib import Path

MATRIX_DIR = Path("C:/Users/midas/AGENT/caducean_harness")
LOG_PATH = MATRIX_DIR.parent / "output" / "matrix.log"
RESULTS_PATH = MATRIX_DIR.parent / "output" / "gate4_results.jsonl"

LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)

# Windows process creation flags
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200

with open(LOG_PATH, "w", encoding="utf-8") as logf:
    proc = subprocess.Popen(
        [sys.executable, "_run.py", "gate4", "--seeds", "3"],
        cwd=str(MATRIX_DIR),
        stdout=logf,
        stderr=subprocess.STDOUT,
        creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
        close_fds=True,
    )
print(f"Launched matrix PID {proc.pid}")
print(f"Log:   {LOG_PATH}")
print(f"Out:   {RESULTS_PATH}")
print(f"Monitor: tail -f '{LOG_PATH}'")
print(f"Trial count: wc -l '{RESULTS_PATH}'")
