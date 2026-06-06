# Trial Data Index

> **Generated:** 2026-06-06. Index of all Gate 4 trial data on disk
> at `output/`. Covers v1, v2, v3.0, v3.1 cycles. Use this file as
> the entry point for any post-hoc analysis or reproduction.

## Quick links

| File | Size | Purpose |
|---|---|---|
| `output/gate4_v1_results.jsonl` | ~60 trials | v1 baseline (M2.5 contaminated; KEPT FOR RECORD, do not use for A/B) |
| `output/gate4_v2_results.jsonl` | 56 trials | v2 clean gemma-4 (the v2 report at `GATE4_REPORT.md` is built from this) |
| `output/gate4_v3_results.jsonl` | 56 trials | v3.0 head-to-head (kimi-25 + gemma-4, caducean/counter) |
| `output/gate4_v3_1_results.jsonl` | 8 trials | v3.1 validation of the runner-level `is_terminal_text` fix |
| `output/gate4_v3_correctness.jsonl` | 56 lines | v3.0 task-completion-quality verdicts (v3's PRIMARY metric) |
| `output/gate4_v3_limitations.md` | 2.4 KB | v3.0 BUDGET-failure categorization with Q(t) metric |
| `output/gate4_v3_report.md` | 2.9 KB | v3.0 headline report (natural exit rate, quality, pairwise deltas) |
| `output/gate4_v3_1_report.md` | ~3 KB | v3.1 vs v3.0 per-trial comparison (4 BUDGET → 4 NATURAL) |
| `output/gate4_v3_smoke_correctness.jsonl` | 1 line | Smoke-test of the verifier; safe to ignore |
| `output/GATE4_REPORT.md` | ~5 KB | v2 report (the prior deliverable) |
| `output/cycle_v2.log`, `cycle_v3.log`, `cycle_v3_1.log` | — | Per-cycle run logs (gitignored, kept for debugging) |
| `output/cycle_v2_stdout.log`, `cycle_v3_stdout.log`, `cycle_v3_1_stdout.log` | — | Per-cycle stdout (gitignored) |

## v1 — M2.5 contaminated (kept for record)

- 60 trials
- Conditions: `caducean_m25`, `counter_m25`, `caducean_gemma4`, `counter_gemma4`
- 24/30 M2.5 trials CRASHed at step 1 (NoneType parse, 429 rate-limit, timeout)
- **Status: KEPT FOR RECORD. Do not use for A/B analysis.** The v2 cycle
  fixed the NoneType fallback, 429 Retry-After, and timeout=120.

## v2 — gemma-4 clean (the prior deliverable)

- 56 trials (7 scenarios × 2 seeds × 4 conditions)
- Conditions: `caducean_m25`, `counter_m25`, `caducean_gemma4`, `counter_gemma4`
- Headline (from `output/GATE4_REPORT.md`): caducean gemma-4 +0.21
  natural exit rate, +0.29 quality (computed post-hoc as test-pass rate)
- v2 introduced the `full_output` and `trajectory` fields in
  `TrialResult`. (M2.5 trials have these but the data is incomplete.)

## v3.0 — kimi-25 + gemma-4 head-to-head (current deliverable)

- 56 trials (7 scenarios × 2 seeds × 4 conditions)
- Conditions: `caducean_kimi25`, `counter_kimi25`, `caducean_gemma4`, `counter_gemma4`
- **v3.0 REMOVED M2.5 from the matrix** (kept in commit history for v2 reproducibility)
- Headline (from `output/gate4_v3_report.md`):
  - Caducean gemma-4: **86% NATURAL** (+0.29 vs counter)
  - Caducean kimi-25: **100% NATURAL** (+0.43 vs counter)
  - Hard-scenario smoking gun: **caducean 8/8 vs counter 4/8** (v2 reproduced)
  - v2 vs v3 gemma-4 reproducibility: **71% Nat% both** (perfectly stable)
  - Quality (new v3 metric, from `gate4_v3_correctness.jsonl`): 0.07–0.18
- BUDGET failures: 2 caducean (both invalid_action) + 12 counter
- Limitations: see `output/gate4_v3_limitations.md` (2 TOPO_VIOLATION at Q=+0.98)
- Wall clock: ~95 minutes total
- Run by: `python caducean_harness/launch_cycle_v3.py` (PID 25868, completed)

## v3.1 — validation of the runner-level fix (8 trials)

- 8 trials (1 scenario `invalid_action` × 2 seeds × 4 conditions)
- **All 8 NATURAL with is_done_emitted=True, llm=1, steps=1**
- v3.0 had 4 BUDGETs on invalid_action (2 caducean_gemma4 + 2 counter_gemma4).
  v3.1 converts all 4 to NATURAL.
- Stats: 67% LLM call reduction (24 → 8), 86% latency reduction (231s → 33s),
  latency std 13s → 3s.
- See `output/gate4_v3_1_report.md` for the per-trial table.
- Run by: `python caducean_harness/launch_cycle_v3_1.py` (PID 44284, completed)
- **This cycle confirms the runner-level `Scenario.is_terminal_text`
  fix is correct. Both caducean and counter arms benefit equally
  (fair A/B preserved).**

## v3.2 — engine-level TOPO_VIOLATION fix (no new trial data)

- Code change only: `ExitReason.TOPO_VIOLATION = 4` added to
  `engine.py` with `topo_drift_threshold=0.85` and
  `topo_drift_steps=2` config.
- 7 new unit tests in `caducean_kernel/tests/test_engine.py` (all pass).
- **Next cycle (v3.3 or v4.0) will exercise this fix in production.**
  Expected: 2 caducean_gemma4 BUDGETs in v3.0 (`invalid_action`) would
  still fire (the runner-level fix already handles them); 12 counter
  BUDGETs across `api_refactor_constrained`, `error_injection`, etc.
  would split into TOPO_VIOLATION (caught by v3.2) and BUDGET (real
  budget overruns that aren't topology violations).

## How to reproduce

```bash
# 1. Re-run the full v3.0 cycle (slow, ~95 min):
python caducean_harness/launch_cycle_v3.py

# 2. Re-run the v3.1 mini cycle (fast, ~5-10 min):
python caducean_harness/launch_cycle_v3_1.py

# 3. Postprocess the v3.0 results:
python caducean_harness/gate4_postprocess.py

# 4. Run a smoke verifier test:
python caducean_harness/gate4_verify_runner.py \
    --input output/gate4_v3_smoke_correctness.jsonl \
    --output output/gate4_v3_smoke_correctness.out.jsonl
```

## Field schema (v3 results)

Each line in `gate4_v3_results.jsonl` is a JSON object with these fields:

| Field | Type | Meaning |
|---|---|---|
| `condition` | str | One of `caducean_kimi25`, `counter_kimi25`, `caducean_gemma4`, `counter_gemma4` |
| `scenario` | str | One of the 7 scenarios: `happy_path`, `adversarial_trick`, `error_injection`, `invalid_action`, `long_horizon`, `ambiguous_spec`, `api_refactor_constrained` |
| `seed` | int | 0 or 1 |
| `exit_reason` | str | `NATURAL`, `BUDGET`, or in v3.2+ `TOPO_VIOLATION` |
| `x`, `y` | int | Cumulative EXPAND and COMPRESS counts |
| `u` | float | Final EML "u" value (engine state) |
| `xi` | float | Final phase angle (engine state, 0..2π) |
| `n_steps` (or `steps`) | int | Number of LLM calls made |
| `llm_calls` | int | Same as steps; legacy field |
| `total_latency_s` (or `latency_s`) | float | Total wall time |
| `is_done_emitted` | bool | True if the model emitted `<done/>` (or the v3.1 fix fired) |
| `full_output` | str | Last LLM output (raw) |
| `trajectory` | list[dict] | Per-step records with `x_cum`, `y_cum`, `balance`, `target_u`, `recommend_action`, `phase`, `is_done_emitted`, `text_excerpt` |

## Topological charge Q(t) metric (v3.1.5)

For each trial with a non-empty `trajectory`, Q at each step is:

```
Q(t) = (x_cum(t) - y_cum(t)) / (x_cum(t) + y_cum(t) + 1)
```

- Q → +1: pure expansion (lone kink, topologically forbidden)
- Q → -1: pure compression (lone antikink, topologically forbidden)
- Q → 0: balanced wall-pair (topologically neutral)

**Field-theory validation from v3.0 data:**

| Exit | n | Mean \|Q\| at exit | Range |
|---|---|---|---|
| NATURAL | 37 | **0.528** | [-0.06, +1.00] |
| BUDGET | 11 | **0.908** | [+0.62, +1.00] |

The 0.380 gap between BUDGET and NATURAL exits is the wall-pair-closure signature predicted by the field theory. Implemented in `gate4_limitations_analyzer.compute_q()`.

## Commit references

| Commit | What |
|---|---|
| `73264a8` | v0.1.0: Gate 4 PASS (M2.5 + gemma-4, pre-v3) |
| `27e9a2c` | v3.0 + v3.1 runner fix + v3.1.5 Q metric |
| `ec7553a` | v3.1 cycle + v3.2 engine fix + v4 plan |

## MCM-EML pins

- `pin_bb9e5e0a4a52` — Gate 4 GRADUATED 2026-06-06
- `pin_31e964bc351d` — v3.1 runner fix landed
- `pin_9ef77e0ddd8f` — v3.1.5 Q metric + TOPO_VIOLATION category
- `pin_a8be6cac50de` — v3.1 cycle validated (4 BUDGET → 4 NATURAL)
- `pin_02d17b7d5436` — v3.2 engine fix
- `pin_ea90fdcd002b` — v4 plan drafted
