"""
gate4_postprocess_focused.py
============================

Step D postprocess: aggregates the 4 D-series focused runs + the
v3.0 re-run into a single focused report. The D-series is designed
to extend the v4.0 smoke's 3-cell c_eff curve to 4 cells (1,1),
(2,1), (4,1), (3,3), with enough trials per cell to confirm or
refute the (3, 3) Twrap falsification and identify the threshold.

Reads:
  - output/gate4_d2_focused_results.jsonl  (3, 3) -- 14 trials
  - output/gate4_d1_focused_results.jsonl  (2, 1) -- 14 trials
  - output/gate4_d3_focused_results.jsonl  (1, 1) -- 14 trials
  - output/gate4_d4_focused_results.jsonl  (4, 1) -- 14 trials
  - output/gate4_v3_rerun_results.jsonl     (4 v3 cells from re-run)

Writes:
  - output/gate4_focused_report.md

What it produces
----------------
1. Per-cell table: (l, m), c_eff, n, n_natural, n_topo, n_budget,
   Twrap_obs, Twrap_pred, match_pct, mean_topology_overrides
2. c_eff curve: sorted by c_eff, shows where the Twrap breakdown
   starts (the falsification point)
3. Threshold verdict: monotonic? sharp threshold? or smooth decay?
4. Comparison to v4.0 smoke: are the D-series findings consistent
   with the smoke (n=8 per cell) or do they refine/refute them?

Usage
-----
    python "C:/Users/midas/AGENT/caducean_harness/gate4_postprocess_focused.py"

    python "C:/Users/midas/AGENT/caducean_harness/gate4_postprocess_focused.py" \\
        --inputs output/gate4_d2_focused_results.jsonl \\
                 output/gate4_d1_focused_results.jsonl \\
                 output/gate4_d3_focused_results.jsonl \\
                 output/gate4_d4_focused_results.jsonl \\
        --v3-rerun output/gate4_v3_rerun_results.jsonl \\
        --output  output/gate4_focused_report.md
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any

# Reuse the helpers from gate4_postprocess_v4 so the math is identical
from gate4_postprocess_v4 import (
    CELL_MAP,
    c_eff,
    load_jsonl,
    trajectory_mean_balance,
    trajectory_phase_per_step,
    trajectory_topo_override_count,
)


# Default file list (in D2 -> D1 -> D3 -> D4 order, matching the
# master launcher). The v3.0 re-run provides an additional (1, 1)
# baseline from the v3 matrix.
DEFAULT_INPUTS = [
    "output/gate4_d2_focused_results.jsonl",  # (3, 3) -- user priority
    "output/gate4_d1_focused_results.jsonl",  # (2, 1)
    "output/gate4_d3_focused_results.jsonl",  # (1, 1) -- focused
    "output/gate4_d4_focused_results.jsonl",  # (4, 1) -- new cell
]
DEFAULT_V3_RERUN = "output/gate4_v3_rerun_results.jsonl"
DEFAULT_OUTPUT = "output/gate4_focused_report.md"


def filter_to_v4_cells(trials: list[dict]) -> list[dict]:
    """Keep only trials that have a (l, m) cell in CELL_MAP."""
    return [t for t in trials if t.get("condition") in CELL_MAP]


def aggregate_by_cell(
    trials: list[dict],
) -> dict[tuple[int, int], dict[str, Any]]:
    """Same math as v4 postprocess, but per source. Returns one
    entry per (l, m) cell."""
    by_cell: dict[tuple[int, int], list[dict]] = defaultdict(list)
    for t in trials:
        cond = t.get("condition", "")
        if cond not in CELL_MAP:
            continue
        l, m = CELL_MAP[cond]
        by_cell[(l, m)].append(t)

    out: dict[tuple[int, int], dict[str, Any]] = {}
    for (l, m), cell_trials in by_cell.items():
        n = len(cell_trials)
        n_natural = sum(1 for t in cell_trials if t.get("exit_reason") == "NATURAL")
        n_topo = sum(1 for t in cell_trials if t.get("exit_reason") == "TOPO_VIOLATION")
        n_budget = sum(1 for t in cell_trials if t.get("exit_reason") == "BUDGET")
        n_compressed = sum(
            1 for t in cell_trials if t.get("exit_reason") == "COMPRESSED"
        )

        natural = [t for t in cell_trials if t.get("exit_reason") == "NATURAL"]
        # Filter out trials with < 2 trajectory steps before computing
        # mean_phase_per_step. The 1-step case (e.g., invalid_action exits
        # at step 0 with is_done_emitted=True) gives phase_per_step=0.0,
        # which inflates Twrap_obs to infinity and breaks the match
        # calculation. The v4.0 smoke excluded invalid_action so this
        # issue didn't appear there; the D-series uses ALL 7 scenarios
        # so it must be handled.
        natural_with_phase = [t for t in natural if len(t.get("trajectory") or []) >= 2]

        if natural_with_phase:
            mean_steps = statistics.mean(t.get("steps", 0) for t in natural_with_phase)
            mean_latency = statistics.mean(
                t.get("total_latency_s", 0.0) for t in natural_with_phase
            )
            mean_balance = statistics.mean(
                trajectory_mean_balance(t) for t in natural_with_phase
            )
            mean_pps = statistics.mean(
                trajectory_phase_per_step(t) for t in natural_with_phase
            )
            mean_overrides = statistics.mean(
                trajectory_topo_override_count(t) for t in natural_with_phase
            )
            twrap_obs = (2 * math.pi / mean_pps) if mean_pps > 0 else float("inf")
        else:
            mean_steps = mean_latency = mean_balance = mean_pps = 0.0
            mean_overrides = 0.0
            twrap_obs = float("inf")

        s_default = 0.32
        c_e = c_eff(l, m)
        balance_for_pred = mean_balance if natural else 1.0
        twrap_pred = 2 * math.pi / (s_default * c_e * balance_for_pred)

        if math.isfinite(twrap_obs) and twrap_pred > 0:
            match_pct = abs(twrap_obs - twrap_pred) / twrap_pred * 100.0
        else:
            match_pct = 999.0

        out[(l, m)] = {
            "l": l,
            "m": m,
            "c_eff": c_e,
            "n": n,
            "n_natural": n_natural,
            "n_topo": n_topo,
            "n_budget": n_budget,
            "n_compressed": n_compressed,
            "natural_exit_rate": n_natural / n if n else 0.0,
            "mean_steps": mean_steps,
            "mean_latency": mean_latency,
            "mean_balance": mean_balance,
            "mean_phase_per_step": mean_pps,
            "mean_topo_overrides": mean_overrides,
            "twrap_obs": twrap_obs,
            "twrap_pred": twrap_pred,
            "twrap_match_pct": match_pct,
        }
    return out


def merge_cells(
    *cell_dicts: dict[tuple[int, int], dict[str, Any]],
) -> dict[tuple[int, int], dict[str, Any]]:
    """Merge per-source cell dicts into one combined cell dict.

    Re-aggregates from the raw trials stored under "_raw_trials" in
    each input dict. If a source has no _raw_trials, we keep the
    first non-empty result (the v3.0 re-run contributes 1, 1 from a
    different arm).
    """
    by_cell_raw: dict[tuple[int, int], list[dict]] = defaultdict(list)
    for cd in cell_dicts:
        for (l, m), entry in cd.items():
            raw = entry.get("_raw_trials")
            if raw:
                by_cell_raw[(l, m)].extend(raw)
    return aggregate_by_cell([t for ts in by_cell_raw.values() for t in ts])


# --- Report rendering -----------------------------------------------------


def render_report(
    cells: dict[tuple[int, int], dict[str, Any]],
    smoke_cells: dict[tuple[int, int], dict[str, Any]],
    total_trials: int,
    source_files: list[str],
) -> str:
    lines: list[str] = []
    lines.append("# Gate 4 Focused Report — D-series (l, m) Curve")
    lines.append("")
    lines.append(
        "Step D in the C->B->A->D sequence. 4 focused cells, each with "
        "14 trials (7 scenarios x 2 seeds, caducean + gemma-4). Compares "
        "to the v4.0 smoke (8 trials per cell) to confirm or refute the "
        "Twrap breakdown at high c_eff."
    )
    lines.append("")
    lines.append(f"**Trials analyzed:** {total_trials}")
    lines.append("")
    lines.append("**Source files:**")
    for f in source_files:
        lines.append(f"- `{f}`")
    lines.append("")

    if not cells:
        lines.append(
            "> **No trials found.** The D-series cycle may not be complete yet."
        )
        return "\n".join(lines)

    # 1. Per-cell table
    lines.append("## Per-cell Results")
    lines.append("")
    lines.append(
        "| (l, m) | c_eff | n | NAT | TOPO | BGT | nat_rate | mean_steps | mean_lat (s) | mean_bal | mean_phase/step | Twrap_obs | Twrap_pred | match% | topo/trial |"
    )
    lines.append(
        "|--------|-------|---|-----|------|-----|----------|------------|--------------|----------|------------------|-----------|------------|--------|------------|"
    )
    # Sort by c_eff ascending so the curve is monotonic in the table
    for (l, m), c in sorted(cells.items(), key=lambda kv: kv[1]["c_eff"]):
        c_e = c["c_eff"]
        rate = c["natural_exit_rate"] * 100
        twrap_obs_str = (
            f"{c['twrap_obs']:.2f}" if math.isfinite(c["twrap_obs"]) else "INF"
        )
        twrap_pred_str = f"{c['twrap_pred']:.2f}"
        lines.append(
            f"| ({l}, {m}) | {c_e:.3f} | {c['n']} | {c['n_natural']} | "
            f"{c['n_topo']} | {c['n_budget']} | {rate:.0f}% | "
            f"{c['mean_steps']:.1f} | {c['mean_latency']:.1f} | "
            f"{c['mean_balance']:.2f} | {c['mean_phase_per_step']:.4f} | "
            f"{twrap_obs_str} | {twrap_pred_str} | "
            f"{c['twrap_match_pct']:.1f}% | {c['mean_topo_overrides']:.2f} |"
        )
    lines.append("")

    # 2. c_eff curve
    lines.append("## c_eff Curve (Twrap_obs vs Twrap_pred)")
    lines.append("")
    lines.append(
        "Sorted by c_eff ascending. match% is `|Twrap_obs - Twrap_pred| / Twrap_pred * 100`."
    )
    lines.append("")
    lines.append("| c_eff | (l, m) | Twrap_obs | Twrap_pred | match% | verdict |")
    lines.append("|-------|--------|-----------|------------|--------|---------|")
    for (l, m), c in sorted(cells.items(), key=lambda kv: kv[1]["c_eff"]):
        twrap_obs_str = (
            f"{c['twrap_obs']:.2f}" if math.isfinite(c["twrap_obs"]) else "INF"
        )
        twrap_pred_str = f"{c['twrap_pred']:.2f}"
        if c["twrap_match_pct"] < 5.0:
            verdict = "**MATCH** (<5%)"
        elif c["twrap_match_pct"] < 30.0:
            verdict = "**PARTIAL** (5-30%)"
        else:
            verdict = "**FALSIFIED** (>30%)"
        lines.append(
            f"| {c['c_eff']:.3f} | ({l}, {m}) | {twrap_obs_str} | "
            f"{twrap_pred_str} | {c['twrap_match_pct']:.1f}% | {verdict} |"
        )
    lines.append("")

    # 3. Threshold analysis
    lines.append("## Threshold Analysis")
    lines.append("")
    sorted_cells = sorted(cells.items(), key=lambda kv: kv[1]["c_eff"])
    if len(sorted_cells) >= 2:
        lines.append("**Monotonicity check:** Does Twrap match% grow with c_eff?")
        lines.append("")
        prev_match = 0.0
        monotonic = True
        for (l, m), c in sorted_cells:
            this_match = c["twrap_match_pct"]
            direction = (
                "up"
                if this_match > prev_match
                else "down"
                if this_match < prev_match
                else "flat"
            )
            lines.append(
                f"- c_eff={c['c_eff']:.3f} (l={l}, m={m}): match={this_match:.1f}% [{direction}]"
            )
            if this_match < prev_match - 5.0:  # 5% tolerance
                monotonic = False
            prev_match = this_match
        lines.append("")
        if monotonic:
            lines.append(
                "**Verdict: MONOTONIC** — the Twrap breakdown grows with c_eff. The field theory's leading-order prediction has a smooth degradation, not a sharp threshold."
            )
        else:
            # Find the sharpest jump
            max_jump = 0.0
            max_jump_loc = None
            prev_match = 0.0
            for (l, m), c in sorted_cells:
                jump = c["twrap_match_pct"] - prev_match
                if abs(jump) > max_jump:
                    max_jump = jump
                    max_jump_loc = (l, m, c["c_eff"])
                prev_match = c["twrap_match_pct"]
            if max_jump_loc:
                l, m, ce = max_jump_loc
                lines.append(
                    f"**Verdict: NON-MONOTONIC** — the largest jump is at c_eff={ce:.3f} (l={l}, m={m}) with delta={max_jump:+.1f}%. The breakdown has structure, not a smooth curve."
                )
        lines.append("")

    # 4. Smoke vs D-series comparison
    if smoke_cells:
        lines.append("## D-series vs v4.0 Smoke")
        lines.append("")
        lines.append(
            "The smoke had 8 trials per cell. The D-series has 14. Are the findings consistent?"
        )
        lines.append("")
        lines.append(
            "| (l, m) | smoke n | smoke NAT | smoke match% | D n | D NAT | D match% | delta NAT% | delta match% |"
        )
        lines.append(
            "|--------|---------|-----------|--------------|-----|-------|----------|------------|--------------|"
        )
        for (l, m), c in sorted(cells.items(), key=lambda kv: kv[1]["c_eff"]):
            smoke_c = smoke_cells.get((l, m))
            if not smoke_c:
                continue
            smoke_rate = smoke_c["natural_exit_rate"] * 100
            d_rate = c["natural_exit_rate"] * 100
            lines.append(
                f"| ({l}, {m}) | {smoke_c['n']} | {smoke_c['n_natural']} | "
                f"{smoke_c['twrap_match_pct']:.1f}% | {c['n']} | {c['n_natural']} | "
                f"{c['twrap_match_pct']:.1f}% | "
                f"{d_rate - smoke_rate:+.0f}pp | "
                f"{c['twrap_match_pct'] - smoke_c['twrap_match_pct']:+.1f}pp |"
            )
        lines.append("")

    # 5. Verdict
    lines.append("## Verdict")
    lines.append("")
    if not cells:
        lines.append("> No data yet.")
    else:
        n_match = sum(1 for c in cells.values() if c["twrap_match_pct"] < 5.0)
        n_falsified = sum(1 for c in cells.values() if c["twrap_match_pct"] > 30.0)
        n_cells = len(cells)
        lines.append(f"- Cells with Twrap MATCH (within 5%): {n_match} / {n_cells}")
        lines.append(
            f"- Cells with Twrap FALSIFIED (>30% off): {n_falsified} / {n_cells}"
        )
        lines.append("")
        if n_falsified == 0:
            lines.append(
                "**D-series verdict: HYPOTHESIS CONFIRMED.** The simple `Twrap ~ 1/c_eff` scaling holds across all measured cells."
            )
        elif n_match == 0:
            lines.append(
                "**D-series verdict: HYPOTHESIS FALSIFIED in all cells.** The leading-order field theory is wrong; a higher-order correction is needed."
            )
        else:
            lines.append(
                "**D-series verdict: PARTIAL.** The hypothesis holds in some cells (low c_eff) but breaks down in others (high c_eff). The threshold is the interesting physics."
            )
            falsified_cells = [
                ((l, m), c)
                for (l, m), c in cells.items()
                if c["twrap_match_pct"] > 30.0
            ]
            if falsified_cells:
                min_ce_falsified = min(c["c_eff"] for _, c in falsified_cells)
                lines.append(
                    f"- Lowest c_eff with falsification: {min_ce_falsified:.3f}"
                )
                lines.append(
                    f"- This suggests a c_eff threshold around {min_ce_falsified:.2f}."
                )
        lines.append("")
        total_budget = sum(c["n_budget"] for c in cells.values())
        total_topo = sum(c["n_topo"] for c in cells.values())
        total_natural = sum(c["n_natural"] for c in cells.values())
        total_n = sum(c["n"] for c in cells.values())
        lines.append(f"**v3.3 safety net activity (caducean arm):**")
        lines.append(f"- {total_topo} TOPO_VIOLATION exits caught by v3.2 engine")
        lines.append(f"- {total_budget} BUDGET exits (the 'real' failures)")
        lines.append(
            f"- {total_natural} / {total_n} = {total_natural / max(total_n, 1) * 100:.0f}% natural exit rate"
        )
        lines.append(
            f"- The v3.3 runner-level bias overrides prevent these from becoming BUDGETs."
        )

    return "\n".join(lines) + "\n"


# --- CLI -----------------------------------------------------------------


def main() -> int:
    parser = argparse.ArgumentParser(description="Gate 4 focused D-series postprocess")
    parser.add_argument(
        "--inputs",
        nargs="*",
        default=DEFAULT_INPUTS,
        help="D-series result files (jsonl)",
    )
    parser.add_argument(
        "--v3-rerun",
        default=DEFAULT_V3_RERUN,
        help="v3.0 re-run result file (for (1,1) baseline from a different arm)",
    )
    parser.add_argument(
        "--smoke",
        default="output/gate4_v4_0_smoke_results.jsonl",
        help="v4.0 smoke result file (for comparison)",
    )
    parser.add_argument(
        "--output",
        default=DEFAULT_OUTPUT,
        help="Output report path",
    )
    args = parser.parse_args()

    # Load D-series trials
    d_trials: list[dict] = []
    sources_used: list[str] = []
    for path in args.inputs:
        p = Path(path)
        if not p.exists():
            print(f"  [skip] {path} (not found)")
            continue
        trials = load_jsonl(p)
        d_trials.extend(trials)
        sources_used.append(path)
        print(f"  [ok]   {path}: {len(trials)} trials")

    # Also load v3.0 re-run for the (1, 1) caducean_gemma4 cell
    p = Path(args.v3_rerun)
    if p.exists():
        trials = load_jsonl(p)
        d_trials.extend(filter_to_v4_cells(trials))
        sources_used.append(f"{args.v3_rerun} (caducean_gemma4 cells only)")
        print(f"  [ok]   {args.v3_rerun}: {len(filter_to_v4_cells(trials))} v4 cells")

    # Load v4.0 smoke for comparison
    smoke_cells: dict[tuple[int, int], dict[str, Any]] = {}
    p_smoke = Path(args.smoke)
    if p_smoke.exists():
        smoke_trials = load_jsonl(p_smoke)
        smoke_cells = aggregate_by_cell(smoke_trials)
        print(f"  [ok]   {args.smoke}: {len(smoke_trials)} smoke trials for comparison")

    print(f"\nTotal D-series trials with v4 cells: {len(d_trials)}")
    cells = aggregate_by_cell(d_trials)
    print(f"Cells found: {sorted(cells.keys())}")

    report = render_report(cells, smoke_cells, len(d_trials), sources_used)
    p_out = Path(args.output)
    p_out.parent.mkdir(parents=True, exist_ok=True)
    p_out.write_text(report, encoding="utf-8")
    print(f"\nWrote report to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
