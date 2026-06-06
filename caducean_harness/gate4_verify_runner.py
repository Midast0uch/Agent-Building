"""
gate4_verify_runner.py
======================

CLI for running gate4_verifier against a Gate 4 trial-results JSONL.

Reads each line of --input (a trial dict with 'full_output' and 'scenario'),
runs the scenario-specific verifier, and writes one verdict per line to
--output.

Usage
-----
    # Verify v3.0 results
    python "C:/Users/midas/AGENT/caducean_harness/gate4_verify_runner.py" \\
        --input  output/gate4_v3_results.jsonl \\
        --output output/gate4_v3_correctness.jsonl

    # Verify v2 results (gemma-4 re-run from v3 will have full_output;
    # the v2 results also do, so this works for both.)
    python "C:/Users/midas/AGENT/caducean_harness/gate4_verify_runner.py" \\
        --input  output/gate4_v2_results.jsonl \\
        --output output/gate4_v2_correctness.jsonl
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

# Path setup: caducean_harness is the package itself (not src-layout), so the
# parent of caducean_harness must be on sys.path.
import sys

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from gate4_verifier import verify_trial  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Run gate4_verifier on a results JSONL.")
    p.add_argument(
        "--input",
        type=Path,
        default=Path("C:/Users/midas/AGENT/output/gate4_v3_results.jsonl"),
        help="Input JSONL of trial results (must have full_output + scenario).",
    )
    p.add_argument(
        "--output",
        type=Path,
        default=Path("C:/Users/midas/AGENT/output/gate4_v3_correctness.jsonl"),
        help="Output JSONL of correctness verdicts.",
    )
    p.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Limit to first N trials (0 = no limit). Useful for smoke.",
    )
    args = p.parse_args(argv)

    if not args.input.exists():
        print(f"ERROR: input file not found: {args.input}")
        return 2

    args.output.parent.mkdir(parents=True, exist_ok=True)
    # Clear output (don't append to a previous run's verdicts)
    args.output.unlink(missing_ok=True)

    t0 = time.time()
    n_total = 0
    n_with_full_output = 0
    n_passed = 0  # score >= 0.99 (essentially perfect)
    n_partial = 0  # 0.01 <= score <= 0.99
    n_failed = 0  # score == 0.0
    score_sum = 0.0
    by_scenario: dict[str, list[float]] = {}
    by_condition: dict[str, list[float]] = {}

    with (
        args.input.open("r", encoding="utf-8") as f_in,
        args.output.open("w", encoding="utf-8") as f_out,
    ):
        for i, line in enumerate(f_in):
            line = line.strip()
            if not line:
                continue
            try:
                trial = json.loads(line)
            except json.JSONDecodeError as e:
                print(f"  !! line {i + 1}: JSON decode error: {e}")
                continue
            n_total += 1
            if trial.get("full_output"):
                n_with_full_output += 1
            verdict = verify_trial(trial, trial.get("scenario", "?"))
            score = verdict.get("score", 0.0)
            score_sum += score
            if score >= 0.99:
                n_passed += 1
            elif score > 0.0:
                n_partial += 1
            else:
                n_failed += 1
            by_scenario.setdefault(verdict["scenario"], []).append(score)
            by_condition.setdefault(verdict["condition"], []).append(score)
            f_out.write(json.dumps(verdict) + "\n")
            f_out.flush()
            if args.limit and n_total >= args.limit:
                break

    dt = time.time() - t0
    print(f"\n=== VERIFY COMPLETE: {n_total} trials in {dt:.1f}s ===")
    print(f"With full_output: {n_with_full_output}/{n_total}")
    if n_total:
        print(
            f"Score: mean={score_sum / n_total:.3f}  "
            f"perfect={n_passed}  partial={n_partial}  zero={n_failed}"
        )
    print(f"Output: {args.output}")
    # By-scenario breakdown
    if by_scenario:
        print("\nBy scenario:")
        for scen, scores in sorted(by_scenario.items()):
            mean = sum(scores) / len(scores)
            print(f"  {scen:30s} n={len(scores):3d}  mean={mean:.3f}")
    # By-condition breakdown
    if by_condition:
        print("\nBy condition:")
        for cond, scores in sorted(by_condition.items()):
            mean = sum(scores) / len(scores)
            print(f"  {cond:30s} n={len(scores):3d}  mean={mean:.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
