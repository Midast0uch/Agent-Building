r"""Resume the v3.0 re-run after interruption, using --skip-existing.

The original launch_cycle_v3_rerun.py died after 17/56 trials
(bash-tool parent shell recycled; child python process lost its
session). This launcher:

  1. Counts trials already in the partial output
  2. Launches cycle_runner with --skip-existing, which filters
     the queue to drop any (cond, scen, seed) triple already
     present in the JSONL
  3. Preserves the existing JSONL and log (so resumed trials
     append to the partial data)

Expected: ~39 trials remaining (56 - 17), ~66 min wall time.

Usage:

    python "C:/Users/midas/AGENT/caducean_harness/launch_cycle_v3_rerun_resume.py"
"""

import subprocess
import sys
from pathlib import Path

MATRIX_DIR = Path("C:/Users/midas/AGENT/caducean_harness")
OUTPUT_DIR = MATRIX_DIR.parent / "output"
LOG_PATH = OUTPUT_DIR / "cycle_v3_rerun.log"
RESULTS_PATH = OUTPUT_DIR / "gate4_v3_rerun_results.jsonl"
STDOUT_PATH = OUTPUT_DIR / "cycle_v3_rerun_resume_stdout.log"

LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)

# Count trials already in the partial output
already_done = 0
if RESULTS_PATH.exists():
    with RESULTS_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                import json

                json.loads(line)
                already_done += 1
            except json.JSONDecodeError:
                continue

TOTAL = 56
remaining = TOTAL - already_done
print(
    f"Resume launcher: {already_done}/{TOTAL} trials already done, "
    f"{remaining} remaining."
)
print(f"Existing JSONL preserved: {RESULTS_PATH}")
print(f"Existing log preserved:    {LOG_PATH}")
print()

# Windows process creation flags — same as the original launcher.
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200

with open(STDOUT_PATH, "w", encoding="utf-8") as stdout_f:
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
            "--skip-existing",
        ],
        cwd=str(MATRIX_DIR),
        stdout=stdout_f,
        stderr=subprocess.STDOUT,
        close_fds=True,
        creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
    )

print(f"Launched v3.0 re-run RESUME PID {proc.pid}")
print(f"Per-trial log: {LOG_PATH}")
print(f"Per-trial JSONL: {RESULTS_PATH}")
print(f"Stdout (progress): {STDOUT_PATH}")
print()
print("Monitor:")
print(f"  trials done:  wc -l '{RESULTS_PATH}'")
print(f"  tail log:     tail -20 '{LOG_PATH}'")
print(f"  tail stdout:  tail -20 '{STDOUT_PATH}'")
print()
print(f"Expected: {remaining} trials, ~{remaining * 95 / 56:.0f} min wall time.")
print("Compare: v3.0 had 2 caducean + 12 counter = 14 BUDGET.")
print("         v3.1 mini cycle had 0 BUDGET on invalid_action (8 trials).")
print(f"         Re-run resume should have ~6 BUDGET total, all on hard scenarios.")
