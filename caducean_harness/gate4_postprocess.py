"""
Gate4 v3 postprocess — one command chains verify -> limitations -> report.

Usage:
    python caducean_harness/gate4_postprocess.py [--results PATH] [--correctness PATH] [--report PATH]

Defaults:
    --results     output/gate4_v3_results.jsonl
    --correctness output/gate4_v3_correctness.jsonl
    --limitations output/gate4_v3_limitations.md
    --report      output/gate4_v3_report.md
    --v2-results  output/gate4_v2_results.jsonl  (optional v2 vs v3 comparison)
    --v2-report   output/GATE4_REPORT.md         (optional, for trend)

Run this ONCE after the v3 cycle finishes (cycle_v3.log stops growing for 5+ min).
Idempotent — safe to re-run. Overwrites the 3 output files.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path


HERE = Path(__file__).resolve().parent
HARNESS = HERE
ROOT = HERE.parent


def count_lines(p: Path) -> int:
    if not p.exists():
        return 0
    with p.open("r", encoding="utf-8") as f:
        return sum(1 for _ in f)


def run(cmd: list[str], label: str) -> int:
    print(f"\n>>> {label}")
    print("    $", " ".join(cmd))
    t0 = time.time()
    rc = subprocess.call(cmd, cwd=str(ROOT))
    dt = time.time() - t0
    print(f"    rc={rc} in {dt:.1f}s")
    return rc


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--results", default="output/gate4_v3_results.jsonl")
    ap.add_argument("--correctness", default="output/gate4_v3_correctness.jsonl")
    ap.add_argument("--limitations", default="output/gate4_v3_limitations.md")
    ap.add_argument("--report", default="output/gate4_v3_report.md")
    ap.add_argument("--v2-results", default="output/gate4_v2_results.jsonl")
    ap.add_argument("--v2-report", default="output/GATE4_REPORT.md")
    ap.add_argument(
        "--skip-verify",
        action="store_true",
        help="Skip verifier step (use existing correctness file)",
    )
    ap.add_argument("--skip-limitations", action="store_true")
    ap.add_argument("--skip-report", action="store_true")
    args = ap.parse_args()

    results = Path(args.results)
    if not results.exists():
        print(f"ERROR: results file not found: {results}")
        print("       Is the v3 cycle running? Check: powershell Get-Process python")
        return 1

    n = count_lines(results)
    print(f"Results: {results}  ({n} trials)")

    if n < 50:
        print(f"WARNING: only {n} trials in results file. v3 should produce 56.")
        resp = input("    Continue anyway? [y/N] ")
        if resp.lower() != "y":
            print("Aborted.")
            return 2

    # 1. Verifier
    if not args.skip_verify:
        rc = run(
            [
                sys.executable,
                str(HARNESS / "gate4_verify_runner.py"),
                "--input",
                str(results),
                "--output",
                str(args.correctness),
            ],
            "1/3 verify: runs gate4_verifier on each trial",
        )
        if rc != 0:
            print(f"ERROR: verifier exited with rc={rc}")
            return rc
    else:
        print(">>> 1/3 verify: SKIPPED")

    # 2. Limitations analyzer
    if not args.skip_limitations:
        rc = run(
            [
                sys.executable,
                str(HARNESS / "gate4_limitations_analyzer.py"),
                "--input",
                str(results),
                "--output",
                str(args.limitations),
            ],
            "2/3 limitations: categorizes BUDGET failures + engine fix proposals",
        )
        if rc != 0:
            print(f"ERROR: limitations analyzer exited with rc={rc}")
            return rc
    else:
        print(">>> 2/3 limitations: SKIPPED")

    # 3. Report aggregator
    if not args.skip_report:
        cmd = [
            sys.executable,
            str(HARNESS / "gate4_report_v3.py"),
            "--results",
            str(results),
            "--correct",
            str(args.correctness),
            "--output",
            str(args.report),
        ]
        if Path(args.v2_results).exists():
            cmd += ["--v2-results", str(args.v2_results)]
        rc = run(cmd, "3/3 report: aggregates v3 + correctness + v2 trend")
        if rc != 0:
            print(f"ERROR: report generator exited with rc={rc}")
            return rc
    else:
        print(">>> 3/3 report: SKIPPED")

    print("\nPostprocess complete.")
    for label, p in [
        ("correctness", args.correctness),
        ("limitations", args.limitations),
        ("report", args.report),
    ]:
        sz = Path(p).stat().st_size if Path(p).exists() else 0
        print(f"  {label:12s} {p}  ({sz} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
