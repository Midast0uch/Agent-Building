"""cycle_runner.py
=================

Batched cycle runner for Gate 4. Designed for the v2 clean cycle:
  - 7 scenarios (5 original + 2 harder: ambiguous_spec, api_refactor_constrained)
  - 4 conditions (caducean_m25, counter_m25, caducean_gemma4, counter_gemma4)
  - 2 seeds (configurable)
  - Output goes to output/gate4_v2_results.jsonl (NEVER overwrites v1)

Why batched?
  v1 launched all 60 trials in a single Python process. Chutes per-key rate
  limits throttled us on M2.5 (24/30 CRASH at step 1). v2 batches trials into
  small groups with cool-downs between batches, AND interleaves M2.5 and
  Gemma-4 trials within each batch so neither Chutes key gets sustained
  pressure.

Why interleave models?
  Chutes throttles per-API-key. Each Chutes key is mapped to one model in our
  condition matrix. If we ran 5 m25 trials back-to-back, key 1 hits a
  sustained-pressure throttle. Interleaving gemma-4 (key 2) trials between
  m25 (key 1) trials gives key 1 idle time during gemma-4's network round-trip
  and prevents 429 storms.

Usage
-----
    # Full clean v2 cycle (default: 56 trials, batch 6, cool 30s)
    python "C:/Users/midas/AGENT/caducean_harness/cycle_runner.py"

    # Smoke (1 trial only, fast)
    python "C:/Users/midas/AGENT/caducean_harness/cycle_runner.py" --smoke

    # Custom batch / cool / seeds
    python "C:/Users/midas/AGENT/caducean_harness/cycle_runner.py" --batch-size 4 --cooldown-s 60 --seeds 2

    # Limit to one condition (debug)
    python "C:/Users/midas/AGENT/caducean_harness/cycle_runner.py" --condition caducean_m25

Output
------
  Per-cycle file:  C:/Users/midas/AGENT/output/gate4_v2_results.jsonl
  Live log:         C:/Users/midas/AGENT/output/cycle_v2.log
  Final pin:       pin_add() at the end with summary stats

Reading the v1 vs v2 data
-------------------------
  v1 = output/gate4_v1_results.jsonl (M2.5 broken, gemma-4 clean)
  v2 = output/gate4_v2_results.jsonl (M2.5 fixed, gemma-4 re-run, 2 new scenarios)
  Both are kept. The aggregator reads v2 by default; pass --input v1 to
  compare side-by-side.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from collections import Counter, defaultdict
from dataclasses import asdict
from pathlib import Path

# --- Path setup (mirror _run.py so this file can be run directly) ---------
_HERE = Path(__file__).resolve().parent  # AGENT/caducean_harness/
_ROOT = _HERE.parent  # AGENT/
# Harness is NOT src-layout: AGENT/caducean_harness is the package itself,
# so AGENT (the parent) must be on sys.path for "from env_loader import ..."
_HARNESS_PARENT = _ROOT
# Kernel IS src-layout: caducean_kernel/src contains the package.
_KERNEL_SRC = _ROOT / "caducean_kernel" / "src"
for p in (str(_HARNESS_PARENT), str(_KERNEL_SRC)):
    if p not in sys.path:
        sys.path.insert(0, p)

from env_loader import load_env
from gate4_runner import CONDITIONS, SCENARIOS, run_trial

load_env()

# --- IO paths ---------------------------------------------------------------

MATRIX_DIR = Path("C:/Users/midas/AGENT/caducean_harness")
OUTPUT_DIR = MATRIX_DIR.parent / "output"
RESULTS_PATH = OUTPUT_DIR / "gate4_v2_results.jsonl"
LOG_PATH = OUTPUT_DIR / "cycle_v2.log"


# --- Trial queue construction ----------------------------------------------


def build_trial_queue(
    conditions: list[dict],
    scenarios: list,
    seeds: int,
) -> list[tuple[str, str, int]]:
    """Return list of (condition_id, scenario_name, seed) triples.

    For a clean cycle, the simplest order is: condition-major, then scenario,
    then seed. We then re-order within batches to interleave models.
    """
    queue: list[tuple[str, str, int]] = []
    for cond in conditions:
        for scen in scenarios:
            for seed in range(seeds):
                queue.append((cond["id"], scen.name, seed))
    return queue


def interleave_batches(
    queue: list[tuple[str, str, int]],
    batch_size: int,
    seed: int = 0,
) -> list[list[tuple[str, str, int]]]:
    """Split the queue into batches, interleaving m25 and gemma4 within each.

    Algorithm:
      1. Group trials by model suffix (m25 / gemma4).
      2. Alternate which suffix starts each batch (deterministic per seed).
      3. Fill each batch up to batch_size, taking one trial at a time from
         the alternating suffix pools.
      4. Any remainder goes into a final batch (may be all one model).

    Result: each batch has a roughly even mix of m25 and gemma4 trials,
    preventing either Chutes key from sustained pressure.
    """
    m25 = [t for t in queue if t[0].endswith("_m25")]
    g4 = [t for t in queue if t[0].endswith("_gemma4")]
    assert len(m25) + len(g4) == len(queue), "every trial must be m25 or gemma4"

    # Deterministic shuffle so the same seed reproduces the same cycle.
    rng = random.Random(seed)
    rng.shuffle(m25)
    rng.shuffle(g4)

    batches: list[list[tuple[str, str, int]]] = []
    # Alternate which pool feeds first in each batch (g4 first this cycle).
    flip = True
    while m25 or g4:
        batch: list[tuple[str, str, int]] = []
        for _ in range(batch_size):
            if not m25 and not g4:
                break
            # Pick from alternating pools. g4 first in batch 0, m25 first
            # in batch 1, etc.
            if (flip and g4) or (not flip and not m25):
                if g4:
                    batch.append(g4.pop())
                elif m25:
                    batch.append(m25.pop())
            else:
                if m25:
                    batch.append(m25.pop())
                elif g4:
                    batch.append(g4.pop())
            flip = not flip
        batches.append(batch)
    return batches


# --- Run a single batch -----------------------------------------------------


def run_batch(
    batch: list[tuple[str, str, int]],
    cond_lookup: dict[str, dict],
    scen_lookup: dict[str, any],
    f_out,
    log_f,
    batch_idx: int,
    n_batches: int,
) -> dict:
    """Run all trials in a batch sequentially, write per-trial JSONL, return summary."""
    log_f.write(f"\n=== BATCH {batch_idx + 1}/{n_batches} ({len(batch)} trials) ===\n")
    log_f.flush()
    t0 = time.time()
    exits: Counter = Counter()
    conditions_seen: Counter = Counter()
    for i, (cond_id, scen_name, seed) in enumerate(batch):
        cond = cond_lookup[cond_id]
        scen = scen_lookup[scen_name]
        msg = f"  [{i + 1}/{len(batch)}] {cond_id} / {scen_name} / seed={seed}"
        print(msg, flush=True)
        log_f.write(msg + "\n")
        log_f.flush()
        try:
            t = time.time()
            r = run_trial(cond, scen, seed)
            dt = time.time() - t
            line = json.dumps(asdict(r))
            f_out.write(line + "\n")
            f_out.flush()
            exits[r.exit_reason] += 1
            conditions_seen[cond_id] += 1
            log_f.write(
                f"    -> {r.exit_reason} x={r.x:.0f} y={r.y:.0f} llm={r.llm_calls} {dt:.1f}s\n"
            )
            log_f.flush()
        except Exception as e:
            log_f.write(f"    !! ORCHESTRATOR ERROR: {type(e).__name__}: {e}\n")
            log_f.flush()
    dt = time.time() - t0
    summary = {
        "batch_idx": batch_idx,
        "n_trials": len(batch),
        "exits": dict(exits),
        "conditions": dict(conditions_seen),
        "batch_duration_s": dt,
    }
    log_f.write(f"  batch done in {dt:.1f}s. exits={dict(exits)}\n")
    log_f.flush()
    return summary


# --- Main -------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Cycle runner: batched, interleaved Gate 4 cycle."
    )
    p.add_argument("--smoke", action="store_true", help="One trial only.")
    p.add_argument("--seeds", type=int, default=2, help="Seeds per (cond, scen).")
    p.add_argument("--batch-size", type=int, default=6, help="Trials per batch.")
    p.add_argument(
        "--cooldown-s", type=float, default=30.0, help="Sleep between batches."
    )
    p.add_argument("--condition", default=None, help="Limit to one condition id.")
    p.add_argument("--scenario", default=None, help="Limit to one scenario name.")
    p.add_argument("--out", type=Path, default=RESULTS_PATH, help="Output JSONL path.")
    p.add_argument("--log", type=Path, default=LOG_PATH, help="Live log path.")
    p.add_argument(
        "--interleave-seed", type=int, default=0, help="Seed for interleave shuffle."
    )
    args = p.parse_args(argv)

    # Filter conditions / scenarios
    conds = CONDITIONS
    if args.condition:
        conds = [c for c in CONDITIONS if c["id"] == args.condition]
        if not conds:
            print(f"Unknown condition: {args.condition}")
            return 2
    scens = SCENARIOS
    if args.scenario:
        scens = [s for s in SCENARIOS if s.name == args.scenario]
        if not scens:
            print(f"Unknown scenario: {args.scenario}")
            return 2

    cond_lookup = {c["id"]: c for c in conds}
    scen_lookup = {s.name: s for s in scens}

    queue = build_trial_queue(conds, scens, args.seeds)
    if args.smoke:
        queue = queue[:1]
    print(
        f"Queue: {len(queue)} trials, batch_size={args.batch_size}, cooldown={args.cooldown_s}s"
    )

    batches = interleave_batches(queue, args.batch_size, seed=args.interleave_seed)
    print(f"Batches: {len(batches)}")
    # Print per-batch model mix preview
    for i, b in enumerate(batches):
        n_m25 = sum(1 for t in b if t[0].endswith("_m25"))
        n_g4 = sum(1 for t in b if t[0].endswith("_gemma4"))
        print(f"  batch {i + 1}: {n_m25} m25 + {n_g4} gemma4 = {len(b)} trials")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.log.parent.mkdir(parents=True, exist_ok=True)

    # Clear output for a fresh cycle (we archive v1 separately).
    args.out.unlink(missing_ok=True)
    args.log.unlink(missing_ok=True)

    overall_t0 = time.time()
    with (
        args.log.open("w", encoding="utf-8") as log_f,
        args.out.open("w", encoding="utf-8") as f_out,
    ):
        log_f.write(f"# Cycle v2 log. {len(queue)} trials, {len(batches)} batches.\n")
        log_f.write(f"# conditions: {[c['id'] for c in conds]}\n")
        log_f.write(f"# scenarios: {[s.name for s in scens]}\n")
        log_f.write(f"# seeds per cell: {args.seeds}\n\n")
        log_f.flush()

        all_summaries: list[dict] = []
        for i, batch in enumerate(batches):
            summary = run_batch(
                batch, cond_lookup, scen_lookup, f_out, log_f, i, len(batches)
            )
            all_summaries.append(summary)
            if i + 1 < len(batches):
                cool_msg = f"  cooling down {args.cooldown_s}s ..."
                print(cool_msg, flush=True)
                log_f.write(cool_msg + "\n")
                log_f.flush()
                time.sleep(args.cooldown_s)

    overall_dt = time.time() - overall_t0
    print(f"\n=== CYCLE COMPLETE: {len(queue)} trials in {overall_dt / 60:.1f} min ===")
    print(f"Output: {args.out}")
    print(f"Log:    {args.log}")
    # Quick rollup
    total_exits: Counter = Counter()
    for s in all_summaries:
        for k, v in s["exits"].items():
            total_exits[k] += v
    print(f"Exit distribution: {dict(total_exits)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
