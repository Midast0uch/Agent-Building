# C1 Coupled Runner Report — Coupling Hypothesis Test

Step C1 of the C->B->A->D->C1 sequence. Tests the field-theory
coupling hypothesis: do coupled CaduceanEngine sessions achieve
the predicted Twrap that solo sessions cannot?

## Engine vs Counter (paired by (l, m))

| (l, m) | c_eff | Twrap_pred | Engine match% | Counter match% | efficiency | engine nat | counter nat |
|--------|-------|------------|---------------|----------------|------------|------------|-------------|
| (3, 3) | 3.000 | 2.18 | 0.0% | n/a | 2.42 | 86% | 71% |
| (1, 1) | 1.000 | 6.54 | 0.0% | n/a | 1.88 | 79% | 79% |
| (3, 3) | 3.000 | 2.18 | 0.0% | n/a | 2.08 | 71% | 71% |
| (1, 1) | 1.000 | 6.54 | 0.0% | n/a | 2.08 | 71% | 71% |
| (2, 1) | 1.581 | 4.14 | 0.0% | n/a | 1.62 | 79% | 86% |

## Per-condition details (engine)

| condition | n | nat | bgt | topo | nat_rate | task_Q | mean_steps | mean_lat | Twrap_obs | match% |
|-----------|---|-----|-----|------|----------|--------|------------|----------|-----------|--------|
| coupled_1_1_3_3_gemma4 | 14 | 10 | 0 | 4 | 71% | 0.71 | 1.9 | 28.1s | 6.54 | 0.0% |
| coupled_1_1_gemma4 | 14 | 11 | 0 | 3 | 79% | 0.79 | 1.8 | 27.3s | 6.54 | 0.0% |
| coupled_2_1_3_3_gemma4 | 14 | 11 | 0 | 3 | 79% | 0.79 | 1.9 | 28.6s | 4.14 | 0.0% |
| coupled_3_3_gemma4 | 14 | 12 | 0 | 2 | 86% | 0.86 | 1.7 | 24.8s | 2.18 | 0.0% |
| coupled_trio_3_3_gemma4 | 14 | 10 | 0 | 4 | 71% | 0.71 | 1.9 | 31.9s | 2.18 | 0.0% |

## Per-condition details (counter)

| condition | n | nat | bgt | topo | nat_rate | task_Q | mean_steps | mean_lat | Twrap_obs | match% |
|-----------|---|-----|-----|------|----------|--------|------------|----------|-----------|--------|
| counter_coupled_1_1_3_3_gemma4 | 14 | 10 | 4 | 0 | 71% | 0.71 | 3.9 | 64.6s | n/a | n/a |
| counter_coupled_1_1_gemma4 | 14 | 11 | 3 | 0 | 79% | 0.79 | 3.4 | 53.9s | n/a | n/a |
| counter_coupled_2_1_3_3_gemma4 | 14 | 12 | 2 | 0 | 86% | 0.86 | 3.0 | 40.5s | n/a | n/a |
| counter_coupled_3_3_gemma4 | 14 | 10 | 4 | 0 | 71% | 0.71 | 4.1 | 66.1s | n/a | n/a |
| counter_coupled_trio_3_3_gemma4 | 14 | 10 | 4 | 0 | 71% | 0.71 | 3.9 | 58.6s | n/a | n/a |

## Hypothesis verdict (placeholder — filled by hand after analysis)

- [ ] PRIMARY: coupled_3_3_gemma4 Twrap_obs matches Twrap_pred (within 5%)?
- [ ] CONTROL: coupled_1_1_gemma4 Twrap_obs matches Twrap_pred?
- [ ] EFFICIENCY: counter_steps / engine_steps > 1.0 (engine faster)?
- [ ] COUNTER: counter_coupled_3_3_gemma4 Twrap_obs still falsified?
- [ ] SCALE: coupled_trio_3_3 faster than coupled pair?
