# Gate 4 Focused Report — D-series (l, m) Curve

Step D in the C->B->A->D sequence. 4 focused cells, each with 14 trials (7 scenarios x 2 seeds, caducean + gemma-4). Compares to the v4.0 smoke (8 trials per cell) to confirm or refute the Twrap breakdown at high c_eff.

**Trials analyzed:** 61

**Source files:**
- `output/gate4_d2_focused_results.jsonl`
- `output/gate4_d1_focused_results.jsonl`
- `output/gate4_v3_rerun_results.jsonl (caducean_gemma4 cells only)`

## Per-cell Results

| (l, m) | c_eff | n | NAT | TOPO | BGT | nat_rate | mean_steps | mean_lat (s) | mean_bal | mean_phase/step | Twrap_obs | Twrap_pred | match% | topo/trial |
|--------|-------|---|-----|------|-----|----------|------------|--------------|----------|------------------|-----------|------------|--------|------------|
| (1, 1) | 1.000 | 14 | 14 | 0 | 0 | 100% | 3.6 | 59.6 | 3.00 | 0.9600 | 6.54 | 6.54 | 0.0% | 3.44 |
| (2, 1) | 1.581 | 19 | 14 | 5 | 0 | 74% | 2.9 | 42.7 | 3.00 | 1.5179 | 4.14 | 4.14 | 0.0% | 2.88 |
| (3, 3) | 3.000 | 28 | 28 | 0 | 0 | 100% | 3.8 | 63.3 | 3.00 | 1.8659 | 3.37 | 2.18 | 54.4% | 3.63 |

## c_eff Curve (Twrap_obs vs Twrap_pred)

Sorted by c_eff ascending. match% is `|Twrap_obs - Twrap_pred| / Twrap_pred * 100`.

| c_eff | (l, m) | Twrap_obs | Twrap_pred | match% | verdict |
|-------|--------|-----------|------------|--------|---------|
| 1.000 | (1, 1) | 6.54 | 6.54 | 0.0% | **MATCH** (<5%) |
| 1.581 | (2, 1) | 4.14 | 4.14 | 0.0% | **MATCH** (<5%) |
| 3.000 | (3, 3) | 3.37 | 2.18 | 54.4% | **FALSIFIED** (>30%) |

## Threshold Analysis

**Monotonicity check:** Does Twrap match% grow with c_eff?

- c_eff=1.000 (l=1, m=1): match=0.0% [flat]
- c_eff=1.581 (l=2, m=1): match=0.0% [flat]
- c_eff=3.000 (l=3, m=3): match=54.4% [up]

**Verdict: MONOTONIC** — the Twrap breakdown grows with c_eff. The field theory's leading-order prediction has a smooth degradation, not a sharp threshold.

## D-series vs v4.0 Smoke

The smoke had 8 trials per cell. The D-series has 14. Are the findings consistent?

| (l, m) | smoke n | smoke NAT | smoke match% | D n | D NAT | D match% | delta NAT% | delta match% |
|--------|---------|-----------|--------------|-----|-------|----------|------------|--------------|
| (1, 1) | 8 | 8 | 0.0% | 14 | 14 | 0.0% | +0pp | +0.0pp |
| (2, 1) | 8 | 5 | 0.0% | 19 | 14 | 0.0% | +11pp | +0.0pp |
| (3, 3) | 8 | 8 | 94.7% | 28 | 28 | 54.4% | +0pp | -40.3pp |

## Verdict

- Cells with Twrap MATCH (within 5%): 2 / 3
- Cells with Twrap FALSIFIED (>30% off): 1 / 3

**D-series verdict: PARTIAL.** The hypothesis holds in some cells (low c_eff) but breaks down in others (high c_eff). The threshold is the interesting physics.
- Lowest c_eff with falsification: 3.000
- This suggests a c_eff threshold around 3.00.

**v3.3 safety net activity (caducean arm):**
- 5 TOPO_VIOLATION exits caught by v3.2 engine
- 0 BUDGET exits (the 'real' failures)
- 56 / 61 = 92% natural exit rate
- The v3.3 runner-level bias overrides prevent these from becoming BUDGETs.
