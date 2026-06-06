# Gate 4 v4.0 Smoke Report — Winding Numbers (l, m)

Step A in the C->B->A->D sequence. Validates the v4.0 kernel field-theory prediction: `Twrap_pred = 2*pi / (s * sqrt(c^2_eff))` where `c^2_eff = l^2 + m^2`.

**Trials analyzed:** 12

## Per-cell Results

| (l, m) | c_eff | n | NATURAL | TOPO_VIO | BUDGET | nat_rate | mean_steps | mean_lat (s) | mean_balance | mean_phase/step | topo_overrides/trial |
|--------|-------|---|---------|----------|--------|----------|------------|--------------|--------------|------------------|----------------------|
| (1, 1) | 1.000 | 6 | 6 | 0 | 0 | 1.00 | 3.8 | 59.2 | 3.00 | 0.9600 | 3.2 |
| (2, 1) | 1.581 | 6 | 4 | 2 | 0 | 0.67 | 2.5 | 36.0 | 3.00 | 1.5179 | 2.2 |

## Twrap_obs vs Twrap_pred

`Twrap_pred = 2*pi / (s * sqrt(c^2_eff))` with s=0.32 (kernel default). `Twrap_obs = 2*pi / (mean_phase_per_step)` measured from the trajectory.

| (l, m) | Twrap_pred (steps) | Twrap_obs (steps) | match % | within 5%? |
|--------|--------------------|--------------------|---------|-----------|
| (1, 1) | 6.54 | 6.54 | 0.0% | YES |
| (2, 1) | 4.14 | 4.14 | 0.0% | YES |

## v4.0 Win Conditions

1. **Twrap_obs matches Twrap_pred within 5% in all cells.** YES (2/2 cells match)
2. **Natural-exit rate roughly constant across cells (range < 0.30).** NO (range = 0.33)

**VERDICT: Twrap matches but natural-exit rate varies. Engine's universal-effect claim is partially confirmed (phase dynamics scale as predicted) but exit-rate stability may depend on (l, m).**

## What the v3.3 topo_bias did

Across 10 NATURAL trials, the runner's v3.3 bias fired 28 times (mean 2.80 per trial). The bias is the prevent-half of the v3.2 detect + v3.3 prevent loop on topology violations.
