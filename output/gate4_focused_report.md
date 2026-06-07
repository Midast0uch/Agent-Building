# Gate 4 Focused Report — D-series (l, m) Curve

Step D in the C->B->A->D sequence. 4 focused cells, each with 14 trials (7 scenarios x 2 seeds, caducean + gemma-4). Compares to the v4.0 smoke (8 trials per cell) to confirm or refute the Twrap breakdown at high c_eff.

**Trials analyzed:** 98

**Source files:**
- `output/gate4_d2_focused_results.jsonl`
- `output/gate4_d1_focused_results.jsonl`
- `output/gate4_d3_focused_results.jsonl`
- `output/gate4_d4_focused_results.jsonl`
- `output/gate4_v3_rerun_results.jsonl (caducean_gemma4 cells only)`

## Per-cell Results

| (l, m) | c_eff | n | NAT | TOPO | BGT | nat_rate | mean_steps | mean_lat (s) | mean_bal | mean_phase/step | Twrap_obs | Twrap_pred | match% | topo/trial |
|--------|-------|---|-----|------|-----|----------|------------|--------------|----------|------------------|-----------|------------|--------|------------|
| (1, 1) | 1.000 | 28 | 26 | 2 | 0 | 93% | 3.4 | 59.0 | 3.00 | 0.9600 | 6.54 | 6.54 | 0.0% | 3.20 |
| (2, 1) | 1.581 | 28 | 20 | 8 | 0 | 71% | 2.8 | 42.8 | 3.00 | 1.5179 | 4.14 | 4.14 | 0.0% | 2.67 |
| (4, 1) | 2.915 | 14 | 10 | 4 | 0 | 71% | 3.0 | 48.1 | 3.00 | 2.7989 | 2.24 | 2.24 | 0.0% | 2.75 |
| (3, 3) | 3.000 | 28 | 28 | 0 | 0 | 100% | 3.8 | 63.3 | 3.00 | 1.8659 | 3.37 | 2.18 | 54.4% | 3.63 |

## c_eff Curve (Twrap_obs vs Twrap_pred)

Sorted by c_eff ascending. match% is `|Twrap_obs - Twrap_pred| / Twrap_pred * 100`.

| c_eff | (l, m) | Twrap_obs | Twrap_pred | match% | verdict |
|-------|--------|-----------|------------|--------|---------|
| 1.000 | (1, 1) | 6.54 | 6.54 | 0.0% | **MATCH** (<5%) |
| 1.581 | (2, 1) | 4.14 | 4.14 | 0.0% | **MATCH** (<5%) |
| 2.915 | (4, 1) | 2.24 | 2.24 | 0.0% | **MATCH** (<5%) |
| 3.000 | (3, 3) | 3.37 | 2.18 | 54.4% | **FALSIFIED** (>30%) |

## Threshold Analysis

**Monotonicity check:** Does Twrap match% grow with c_eff?

- c_eff=1.000 (l=1, m=1): match=0.0% [flat]
- c_eff=1.581 (l=2, m=1): match=0.0% [flat]
- c_eff=2.915 (l=4, m=1): match=0.0% [up]
- c_eff=3.000 (l=3, m=3): match=54.4% [up]

**Verdict: MONOTONIC** — the Twrap breakdown grows with c_eff. The field theory's leading-order prediction has a smooth degradation, not a sharp threshold.

## D-series vs v4.0 Smoke

The smoke had 8 trials per cell. The D-series has 14. Are the findings consistent?

| (l, m) | smoke n | smoke NAT | smoke match% | D n | D NAT | D match% | delta NAT% | delta match% |
|--------|---------|-----------|--------------|-----|-------|----------|------------|--------------|
| (1, 1) | 8 | 8 | 0.0% | 28 | 26 | 0.0% | -7pp | +0.0pp |
| (2, 1) | 8 | 5 | 0.0% | 28 | 20 | 0.0% | +9pp | +0.0pp |
| (3, 3) | 8 | 8 | 94.7% | 28 | 28 | 54.4% | +0pp | -40.3pp |

## Verdict

- Cells with Twrap MATCH (within 5%): 3 / 4
- Cells with Twrap FALSIFIED (>30% off): 1 / 4

**D-series verdict: PARTIAL.** The hypothesis holds in some cells (low c_eff) but breaks down in others (high c_eff). The threshold is the interesting physics.
- Lowest c_eff with falsification: 3.000
- This suggests a c_eff threshold around 3.00.

**v3.3 safety net activity (caducean arm):**
- 14 TOPO_VIOLATION exits caught by v3.2 engine
- 0 BUDGET exits (the 'real' failures)
- 84 / 98 = 86% natural exit rate
- The v3.3 runner-level bias overrides prevent these from becoming BUDGETs.
