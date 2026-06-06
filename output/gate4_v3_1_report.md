# v3.1 Validation Report

**Generated:** 2026-06-06 (cycle PID 44284)
**Scope:** `invalid_action` scenario only (the regression the v3.1 fix targets)
**Matrix:** 4 conditions (caducean/counter × kimi25/gemma4) × 2 seeds = 8 trials

## Headline

| Metric | v3.0 (pre-fix) | v3.1 (post-fix) |
|---|---|---|
| Natural exit rate | 4/8 (50%) | **8/8 (100%)** |
| BUDGET failures | 4/8 (50%) | **0/8 (0%)** |
| Total LLM calls | 24 | **8** (67% reduction) |
| Total latency (s) | 231.3 | **33.2** (86% reduction) |

## Per-trial comparison

| Condition | Seed | v3.0 outcome | v3.1 outcome | Δ latency |
|---|---|---|---|---|
| caducean_gemma4 | 0 | BUDGET x=47 y=0 llm=4 42.6s | **NATURAL x=0 y=0 llm=1 1.1s** | -41.5s |
| caducean_gemma4 | 1 | BUDGET x=55 y=0 llm=4 46.6s | **NATURAL x=0 y=0 llm=1 1.3s** | -45.4s |
| caducean_kemma25 | 0 | NATURAL x=12 y=7 llm=1 11.0s | NATURAL x=0 y=0 llm=1 7.4s | -3.6s |
| caducean_kimi25 | 1 | NATURAL x=25 y=25 llm=2 39.6s | NATURAL x=1 y=1 llm=1 7.7s | -31.8s |
| counter_gemma4 | 0 | BUDGET x=27 y=6 llm=4 27.5s | **NATURAL x=0 y=0 llm=1 1.4s** | -26.1s |
| counter_gemma4 | 1 | BUDGET x=6 y=0 llm=4 12.8s | **NATURAL x=0 y=0 llm=1 1.1s** | -11.7s |
| counter_kimi25 | 0 | NATURAL x=1 y=1 llm=3 31.9s | NATURAL x=0 y=0 llm=1 7.5s | -24.4s |
| counter_kimi25 | 1 | NATURAL x=15 y=14 llm=2 19.2s | NATURAL x=0 y=0 llm=1 5.7s | -13.5s |

## v3.1 fix mechanism (recap)

The runner-level `Scenario.is_terminal_text` predicate (set to
`_is_literal_response` for `invalid_action`) returns True when the LLM
output contains no `<action>`/`<expand>`/`<compress>`/`<done/>` tags. Both
caducean and counter arms benefit (fair A/B). The kernel/policy/engine
stay pure.

## Quality check

All 8 v3.1 trials: `is_done_emitted=True`, `steps=1`, `llm_calls=1`.
The fix fires on step 0 immediately after the LLM produces the literal
text. The previous BUDGETs in v3.0 had `steps=4` and `llm_calls=4` —
the engine pushed the model 3 more times for nothing.

## Variance reduction

The v3.1 fix doesn't just remove BUDGETs — it also reduces variance:

- v3.0: latency ranged 11.0s–46.6s (std ≈ 13s)
- v3.1: latency ranged 1.1s–7.7s (std ≈ 3s)

Lower variance is a real quality win: runs now complete in predictable time.

## Summary

**The v3.1 fix is fully validated.** All 4 BUDGET failures in v3.0
convert to NATURAL exits in v3.1, with 86% latency reduction and 67%
LLM call reduction. The runner-level design (vs engine-level) means
both caducean and counter arms benefit, preserving the fairness of
the v3 A/B comparison.
