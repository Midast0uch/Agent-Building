"""cycle_runner.py
=================

Batched cycle runner for Gate 4. Designed for the v3 clean cycle:
  - 7 scenarios (5 original + 2 harder: ambiguous_spec, api_refactor_constrained)
  - 4 conditions for v3 (caducean/counter x kimi25/gemma4)
  - 2 seeds (configurable)
  - Output goes to output/gate4_v3_results.jsonl (NEVER overwrites v2)

Why batched?
  v1 launched all 60 trials in a single Python process. Chutes per-key rate
  limits throttled us on M2.5 (24/30 CRASH at step 1). v2 batches trials into
  small groups with cool-downs between batches, AND interleaves M2.5 and
  Gemma-4 trials within each batch so neither Chutes key gets sustained
  pressure. v3 uses the same interleave pattern for kimi vs gemma-4.

Why interleave models?
  Chutes throttles per-API-key. Each Chutes key is mapped to one model in our
  condition matrix. If we ran 5 kimi25 trials back-to-back, key 1 hits a
  sustained-pressure throttle. Interleaving gemma-4 (key 2) trials between
  kimi25 (key 1) trials gives key 1 idle time during gemma-4's network
  round-trip and prevents 429 storms.

v3 generalization (2026-06-06)
  The interleave is now model-agnostic: we group trials by their model
  suffix (extracted from the condition id, e.g. 'caducean_kimi25' -> 'kimi25')
  and round-robin between groups. Single-model cycles (e.g. --condition
  caducean_kimi25) skip the interleave and just chunk into batches.

Usage
-----
    # Full clean v3 cycle (default: 56 trials, batch 4, cool 30s)
    python "C:/Users/midas/AGENT/caducean_harness/cycle_runner.py"

    # Smoke (1 trial only, fast)
    python "C:/Users/midas/AGENT/caducean_harness/cycle_runner.py" --smoke

    # Custom batch / cool / seeds
    python "C:/Users/midas/AGENT/caducean_harness/cycle_runner.py" --batch-size 4 --cooldown-s 60 --seeds 2

    # Limit to one condition (debug)
    python "C:/Users/midas/AGENT/caducean_harness/cycle_runner.py" --condition caducean_kimi25

Output
------
  Per-cycle file:  C:/Users/midas/AGENT/output/gate4_v3_results.jsonl
  Live log:         C:/Users/midas/AGENT/output/cycle_v3.log
  Final pin:       pin_add() at the end with summary stats

Reading the v1/v2 vs v3 data
----------------------------
  v1 = output/gate4_v1_results.jsonl (M2.5 broken, gemma-4 clean)
  v2 = output/gate4_v2_results.jsonl (M2.5 fixed, 2 new scenarios, no full_output)
  v3 = output/gate4_v3_results.jsonl (kimi + gemma-4, with full_output+trajectory)
  All three are kept. The aggregator reads v3 by default; pass --input v2 or
  --input v1 to compare side-by-side.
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
RESULTS_PATH = OUTPUT_DIR / "gate4_v3_results.jsonl"
LOG_PATH = OUTPUT_DIR / "cycle_v3.log"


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


def _model_group(cond_id: str) -> str:
    """Extract the model group from a condition id.

    'caducean_m25'      -> 'm25'
    'counter_m25'       -> 'm25'
    'caducean_kimi25'   -> 'kimi25'
    'counter_gemma4'    -> 'gemma4'

    The policy prefix (caducean/counter) is stripped; caducean and counter
    trials for the same model end up in the same group.
    """
    return cond_id.split("_", 1)[1] if "_" in cond_id else cond_id


def interleave_batches(
    queue: list[tuple[str, str, int]],
    batch_size: int,
    seed: int = 0,
) -> list[list[tuple[str, str, int]]]:
    """Split the queue into batches, interleaving model groups within each.

    Algorithm:
      1. Group trials by model suffix (extracted from condition id).
      2. Shuffle each group deterministically with `random.Random(seed)`.
      3. If only one model group, just chunk into batches of `batch_size`
         (no interleave needed).
      4. Otherwise, round-robin between groups, filling each batch up to
         `batch_size` trials.
      5. Any remainder goes into a final batch.

    Result: each batch has a roughly even mix of model groups, preventing
    any single Chutes key from sustained pressure. Single-model cycles
    (e.g. --condition caducean_kimi25) skip the interleave.
    """
    # Deterministic shuffle so the same seed reproduces the same cycle.
    rng = random.Random(seed)
    rng.shuffle(queue)

    # Group by model suffix
    groups: dict[str, list[tuple[str, str, int]]] = defaultdict(list)
    for t in queue:
        groups[_model_group(t[0])].append(t)
    for g in groups.values():
        rng.shuffle(g)

    if len(groups) == 1:
        # Single model: just chunk
        only = next(iter(groups.values()))
        return [only[i : i + batch_size] for i in range(0, len(only), batch_size)]

    # Multiple models: round-robin between groups
    group_pools = [groups[g] for g in sorted(groups.keys())]
    batches: list[list[tuple[str, str, int]]] = []
    while any(group_pools):
        batch: list[tuple[str, str, int]] = []
        for pool in group_pools:
            if pool:
                batch.append(pool.pop())
            if len(batch) >= batch_size:
                break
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
    p.add_argument(
        "--condition",
        default=None,
        help="Limit to ONE condition id. Use --conditions for multiple.",
    )
    p.add_argument(
        "--conditions",
        nargs="+",
        default=None,
        help="Limit to one or more condition ids (space-separated).",
    )
    p.add_argument(
        "--scenario",
        default=None,
        help="Limit to ONE scenario name. Use --scenarios for multiple.",
    )
    p.add_argument(
        "--scenarios",
        nargs="+",
        default=None,
        help="Limit to one or more scenario names (space-separated).",
    )
    p.add_argument("--out", type=Path, default=RESULTS_PATH, help="Output JSONL path.")
    p.add_argument("--log", type=Path, default=LOG_PATH, help="Live log path.")
    p.add_argument(
        "--interleave-seed", type=int, default=0, help="Seed for interleave shuffle."
    )
    p.add_argument(
        "--skip-existing",
        action="store_true",
        help=(
            "Resume mode: read existing JSONL at --out and skip any "
            "(cond, scen, seed) triples already present. Preserves the "
            "existing file (does NOT unlink)."
        ),
    )
    args = p.parse_args(argv)

    # Filter conditions / scenarios. --condition/--scenario accept
    # ONE id/name; --conditions/--scenarios accept one or more
    # (space-separated). The single-value forms are kept for
    # backward compatibility with the v3.0 launchers.
    conds = CONDITIONS
    if args.condition:
        conds = [c for c in CONDITIONS if c["id"] == args.condition]
        if not conds:
            print(f"Unknown condition: {args.condition}")
            return 2
    elif args.conditions:
        conds = [c for c in CONDITIONS if c["id"] in args.conditions]
        missing = set(args.conditions) - {c["id"] for c in conds}
        if missing:
            print(f"Unknown conditions: {sorted(missing)}")
            return 2
        print(f"Filtered to {len(conds)} conditions: {[c['id'] for c in conds]}")

    scens = SCENARIOS
    if args.scenario:
        scens = [s for s in SCENARIOS if s.name == args.scenario]
        if not scens:
            print(f"Unknown scenario: {args.scenario}")
            return 2
    elif args.scenarios:
        scens = [s for s in SCENARIOS if s.name in args.scenarios]
        missing = set(args.scenarios) - {s.name for s in scens}
        if missing:
            print(f"Unknown scenarios: {sorted(missing)}")
            return 2
        print(f"Filtered to {len(scens)} scenarios: {[s.name for s in scens]}")

    cond_lookup = {c["id"]: c for c in conds}
    scen_lookup = {s.name: s for s in scens}

    queue = build_trial_queue(conds, scens, args.seeds)
    if args.smoke:
        queue = queue[:1]

    # Resume mode: drop any (cond, scen, seed) triple already in the output
    # JSONL. This is the standard pattern when a long cycle was killed and
    # we want to finish it without re-running completed trials.
    if args.skip_existing:
        done: set[tuple[str, str, int]] = set()
        if args.out.exists():
            with args.out.open("r", encoding="utf-8") as f_existing:
                for line in f_existing:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        d = json.loads(line)
                    except json.JSONDecodeError:
                        # Mid-write or corrupt line; ignore.
                        continue
                    key = (
                        d.get("condition"),
                        d.get("scenario"),
                        d.get("seed"),
                    )
                    if all(k is not None for k in key):
                        done.add(key)  # type: ignore[arg-type]
        before = len(queue)
        queue = [t for t in queue if t not in done]
        print(
            f"Resume mode: {len(done)} trials already in {args.out.name}, "
            f"skipped. {len(queue)} remaining (from {before})."
        )

    print(
        f"Queue: {len(queue)} trials, batch_size={args.batch_size}, cooldown={args.cooldown_s}s"
    )

    batches = interleave_batches(queue, args.batch_size, seed=args.interleave_seed)
    print(f"Batches: {len(batches)}")
    # Print per-batch model mix preview
    for i, b in enumerate(batches):
        mix: dict[str, int] = defaultdict(int)
        for t in b:
            mix[_model_group(t[0])] += 1
        parts = " + ".join(f"{n} {g}" for g, n in sorted(mix.items()))
        print(f"  batch {i + 1}: {parts} = {len(b)} trials")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.log.parent.mkdir(parents=True, exist_ok=True)

    # Clear output for a fresh cycle (we archive v1 separately).
    # In resume mode (--skip-existing) we preserve both the JSONL and the log
    # so the resumed cycle appends to the existing data. We open in APPEND
    # mode ("a") rather than write mode ("w") so we don't truncate the
    # existing data.
    if not args.skip_existing:
        args.out.unlink(missing_ok=True)
        args.log.unlink(missing_ok=True)
        open_mode = "w"
    else:
        open_mode = "a"

    overall_t0 = time.time()
    with (
        args.log.open(open_mode, encoding="utf-8") as log_f,
        args.out.open(open_mode, encoding="utf-8") as f_out,
    ):
        log_f.write(f"# Cycle v3 log. {len(queue)} trials, {len(batches)} batches.\n")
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
