# Gate 4 v4.0 Smoke Report — Winding Numbers (l, m)

Step A in the C->B->A->D sequence. Validates the v4.0 kernel field-theory prediction: `Twrap_pred = 2*pi / (s * sqrt(c^2_eff))` where `c^2_eff = l^2 + m^2`.

**Trials analyzed:** 24

## Per-cell Results

| (l, m) | c_eff | n | NATURAL | TOPO_VIO | BUDGET | nat_rate | mean_steps | mean_lat (s) | mean_balance | mean_phase/step | topo_overrides/trial |
|--------|-------|---|---------|----------|--------|----------|------------|--------------|--------------|------------------|----------------------|
| (1, 1) | 1.000 | 8 | 8 | 0 | 0 | 1.00 | 3.6 | 54.6 | 3.00 | 0.9600 | 3.0 |
| (2, 1) | 1.581 | 8 | 5 | 3 | 0 | 0.62 | 2.8 | 40.6 | 3.00 | 1.5179 | 2.4 |
| (3, 3) | 3.000 | 8 | 8 | 0 | 0 | 1.00 | 4.4 | 86.1 | 3.00 | 1.4794 | 4.1 |

## Twrap_obs vs Twrap_pred

`Twrap_pred = 2*pi / (s * sqrt(c^2_eff))` with s=0.32 (kernel default). `Twrap_obs = 2*pi / (mean_phase_per_step)` measured from the trajectory.

| (l, m) | Twrap_pred (steps) | Twrap_obs (steps) | match % | within 5%? |
|--------|--------------------|--------------------|---------|-----------|
| (1, 1) | 6.54 | 6.54 | 0.0% | YES |
| (2, 1) | 4.14 | 4.14 | 0.0% | YES |
| (3, 3) | 2.18 | 4.25 | 94.7% | no |

## v4.0 Win Conditions

1. **Twrap_obs matches Twrap_pred within 5% in all cells.** NO (2/3 cells match)
2. **Natural-exit rate roughly constant across cells (range < 0.30).** NO (range = 0.38)

**VERDICT: Neither win condition met. v4.0 hypothesis is wrong.**

## What the v3.3 topo_bias did

Across 21 NATURAL trials, the runner's v3.3 bias fired 69 times (mean 3.29 per trial). The bias is the prevent-half of the v3.2 detect + v3.3 prevent loop on topology violations.
