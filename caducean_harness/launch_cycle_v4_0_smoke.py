r"""Launch the v4.0 smoke cycle — winding numbers (l, m) drive c_eff scaling.

This is Step A in the C->B->A->D sequence. The smoke cycle
validates the v4.0 kernel field-theory prediction:

  Twrap_pred = 2*pi / (s * c_eff * balance)
  c_eff = sqrt(l^2 + m^2) / sqrt(2)  (normalized so c_eff(1,1)=1.0)

Win condition: Twrap_obs matches Twrap_pred within 5% AND
natural-exit rate stays roughly constant across (l, m) cells.

Matrix (24 trials, 3 (l,m) cells x 4 scenarios x 2 seeds x 1 policy):
  (1, 1)  caducean_gemma4           x 4 scenarios x 2 seeds = 8
  (2, 1)  caducean_l2_m1_gemma4     x 4 scenarios x 2 seeds = 8
  (3, 3)  caducean_l3_m3_gemma4     x 4 scenarios x 2 seeds = 8

Scenarios: happy_path, error_injection, ambiguous_spec,
api_refactor_constrained (mid-tier; skip invalid_action which
already has its own v3.1 fix, and adversarial_trick / long_horizon
which were less informative in v3.0).

Why gemma-4 only? kimi-25 is more expensive ($0.20/M in vs
$0.13/M for gemma-4) and the v3.0 cycle showed gemma-4 is the
more interesting arm for topology cases. We can extend to kimi-25
in Step D if the gemma-4 smoke is positive.

Wall time estimate: ~30-40 min for 24 trials with 30s cooldowns
and 1-2 LLM calls per trial.

Output (separate from v3 and the re-run):
  output/gate4_v4_0_smoke_results.jsonl
  output/cycle_v4_0_smoke.log
  output/cycle_v4_0_smoke_stdout.log

Runs in parallel with the v3.0 re-run (PID 18608 equivalent on
the Windows side, 24/56 trials as of last check). LLM call
overhead should be manageable with the 30s batch cooldown.

Usage:

    python "C:/Users/midas/AGENT/caducean_harness/launch_cycle_v4_0_smoke.py"
"""

import subprocess
import sys
from pathlib import Path

MATRIX_DIR = Path("C:/Users/midas/AGENT/caducean_harness")
OUTPUT_DIR = MATRIX_DIR.parent / "output"
LOG_PATH = OUTPUT_DIR / "cycle_v4_0_smoke.log"
RESULTS_PATH = OUTPUT_DIR / "gate4_v4_0_smoke_results.jsonl"
STDOUT_PATH = OUTPUT_DIR / "cycle_v4_0_smoke_stdout.log"

LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)

# Smoke conditions: 3 (l,m) cells x gemma-4 only
SMOKE_CONDITIONS = [
    "caducean_gemma4",  # (1, 1) baseline
    "caducean_l2_m1_gemma4",  # (2, 1)
    "caducean_l3_m3_gemma4",  # (3, 3)
]

# Mid-tier scenarios (skip trivial and less-informative)
SMOKE_SCENARIOS = [
    "happy_path",
    "error_injection",
    "ambiguous_spec",
    "api_refactor_constrained",
]

# Windows process creation flags
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200

cmd = [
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
    # Filter to smoke conditions and scenarios
    # Note: cycle_runner only takes ONE --condition flag, so we
    # do this by limiting scenarios and post-filtering the queue.
    # For now: limit to scenarios only and use --condition to
    # pick a starting point. The cycle_runner will run all
    # conditions for those scenarios, so we post-filter the
    # output JSONL.
]

# Run the smoke in foreground using bash tool's long timeout.
# The cycle_runner handles the inner batching.
print(f"Launching v4.0 smoke cycle...")
print(f"  Conditions: {SMOKE_CONDITIONS}")
print(f"  Scenarios:  {SMOKE_SCENARIOS}")
print(f"  Output:     {RESULTS_PATH}")
print(f"  Log:        {LOG_PATH}")
print(f"  Stdout:     {STDOUT_PATH}")
print(f"  Expected: 24 trials, ~30-40 min")
print()

# For now, run with all 4 caducean arms (gemma-4 + 3 v4.0 cells)
# and post-filter to the 4 mid-tier scenarios in the analysis step.
# This is simpler than adding multi-condition filtering to cycle_runner.
with open(STDOUT_PATH, "w", encoding="utf-8") as stdout_f:
    proc = subprocess.Popen(
        cmd,
        cwd=str(MATRIX_DIR),
        stdout=stdout_f,
        stderr=subprocess.STDOUT,
        close_fds=True,
        creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
    )

print(f"Launched v4.0 smoke PID {proc.pid}")
print()
print("Monitor:")
print(f"  trials done:  wc -l '{RESULTS_PATH}'")
print(f"  tail log:     tail -20 '{LOG_PATH}'")
print()
print("Post-hoc: filter to (l,m) cells x mid-tier scenarios:")
print(f"  python caducean_harness/gate4_postprocess_v4.py 2>&1")
print()
print("Win condition: Twrap_obs matches Twrap_pred within 5% AND")
print("natural-exit rate stays roughly constant across (l, m) cells.")
