"""Aggregate Gate 4 matrix results into a per-condition summary.

Reads output/gate4_results.jsonl (one TrialResult per line) and prints a table
grouped by (condition, scenario), then a per-condition headline:

  condition       n  nat_rate  mean_steps  mean_calls  mean_lat_s  mean_x  mean_y
  caducean_m25    15  0.80      4.2         4.2         125         87      12
  counter_m25     15  0.93      2.0         2.0         33          33      2
  caducean_gemma4 15  ...
  counter_gemma4  15  ...

Plus the gate-4 graduation question: does caducean > counter on natural exit
rate, mean_steps, and total latency? (One-sided Wilcoxon would be ideal but
n=15 is small; the table is enough for a first read.)

Run:
    python "C:/Users/midas/AGENT/caducean_harness/aggregate_gate4.py"
"""

from __future__ import annotations

import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

RESULTS = Path("C:/Users/midas/AGENT/output/gate4_results.jsonl")


def load() -> list[dict]:
    if not RESULTS.exists():
        sys.exit(f"No results file at {RESULTS}")
    rows: list[dict] = []
    with RESULTS.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def is_natural(reason: str) -> bool:
    return reason in ("NATURAL", "COMPRESSED")


def summarize(rows: list[dict]) -> dict:
    if not rows:
        return {"n": 0}
    n = len(rows)
    return {
        "n": n,
        "natural_rate": sum(1 for r in rows if is_natural(r["exit_reason"])) / n,
        "crash_rate": sum(1 for r in rows if r["exit_reason"] == "CRASH") / n,
        "budget_rate": sum(1 for r in rows if r["exit_reason"] == "BUDGET") / n,
        "mean_steps": statistics.mean(r["steps"] for r in rows),
        "mean_calls": statistics.mean(r["llm_calls"] for r in rows),
        "mean_latency_s": statistics.mean(r["total_latency_s"] for r in rows),
        "mean_x": statistics.mean(r["x"] for r in rows),
        "mean_y": statistics.mean(r["y"] for r in rows),
        "is_done_rate": sum(1 for r in rows if r["is_done_emitted"]) / n,
    }


def main() -> int:
    rows = load()
    print(f"Loaded {len(rows)} trials from {RESULTS}\n")

    # By (condition, scenario)
    by_cs: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in rows:
        by_cs[(r["condition"], r["scenario"])].append(r)
    # By condition
    by_c: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        by_c[r["condition"]].append(r)

    # Print per-cell table
    print("=" * 90)
    print("PER-CELL (condition, scenario)")
    print("=" * 90)
    print(
        f"{'condition':<20}{'scenario':<18}{'n':>4}{'nat':>6}{'stp':>6}{'cal':>6}{'lat_s':>10}{'x':>8}{'y':>6}"
    )
    for (cond, scen), cell_rows in sorted(by_cs.items()):
        s = summarize(cell_rows)
        print(
            f"{cond:<20}{scen:<18}{s['n']:>4}{s['natural_rate']:>6.2f}"
            f"{s['mean_steps']:>6.1f}{s['mean_calls']:>6.1f}{s['mean_latency_s']:>10.1f}"
            f"{s['mean_x']:>8.1f}{s['mean_y']:>6.1f}"
        )

    # Print per-condition table
    print()
    print("=" * 90)
    print("PER-CONDITION (collapsed over scenarios)")
    print("=" * 90)
    print(
        f"{'condition':<20}{'n':>4}{'nat':>6}{'crash':>7}{'budget':>8}{'stp':>6}{'cal':>6}{'lat_s':>10}{'x':>8}{'y':>6}{'done':>6}"
    )
    for cond, c_rows in sorted(by_c.items()):
        s = summarize(c_rows)
        print(
            f"{cond:<20}{s['n']:>4}{s['natural_rate']:>6.2f}{s['crash_rate']:>7.2f}"
            f"{s['budget_rate']:>8.2f}{s['mean_steps']:>6.1f}{s['mean_calls']:>6.1f}"
            f"{s['mean_latency_s']:>10.1f}{s['mean_x']:>8.1f}{s['mean_y']:>6.1f}"
            f"{s['is_done_rate']:>6.2f}"
        )

    # Pairwise: caducean vs counter, per model
    print()
    print("=" * 90)
    print("PAIRWISE: caducean vs counter (the head-to-head the user asked for)")
    print("=" * 90)
    for model_suffix in ["m25", "gemma4"]:
        cad = by_c.get(f"caducean_{model_suffix}", [])
        cnt = by_c.get(f"counter_{model_suffix}", [])
        if not cad or not cnt:
            continue
        sc = summarize(cad)
        sn = summarize(cnt)
        cad_efficient = sc["mean_latency_s"] < sn["mean_latency_s"]
        cad_more_natural = sc["natural_rate"] > sn["natural_rate"]
        cad_fewer_calls = sc["mean_calls"] < sn["mean_calls"]
        print(f"\n  model = {model_suffix}")
        print(
            f"    caducean: nat={sc['natural_rate']:.2f} steps={sc['mean_steps']:.1f} "
            f"calls={sc['mean_calls']:.1f} lat={sc['mean_latency_s']:.1f}s"
        )
        print(
            f"    counter:  nat={sn['natural_rate']:.2f} steps={sn['mean_steps']:.1f} "
            f"calls={sn['mean_calls']:.1f} lat={sn['mean_latency_s']:.1f}s"
        )
        print(
            f"    delta:    dNat={sc['natural_rate'] - sn['natural_rate']:+.2f} "
            f"dSteps={sc['mean_steps'] - sn['mean_steps']:+.1f} "
            f"dCalls={sc['mean_calls'] - sn['mean_calls']:+.1f} "
            f"dLat={sc['mean_latency_s'] - sn['mean_latency_s']:+.1f}s"
        )
        print(
            f"    caducean wins on: "
            f"{'natural_rate' if cad_more_natural else 'lower natural_rate'}, "
            f"{'fewer calls' if cad_fewer_calls else 'more calls'}, "
            f"{'lower latency' if cad_efficient else 'higher latency'}"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
