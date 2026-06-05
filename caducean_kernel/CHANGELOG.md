# Changelog

All notable changes to `caducean-kernel` are recorded here. The format is
loosely [Keep a Changelog](https://keepachangelog.com) without the
boilerplate dates — this is an internal research package.

## [0.1.0] — 2026-06-06

Initial release. The kernel has been through the full harness
graduation: synthetic gates 1-3 (Duffing / Lyapunov / limit-cycle)
plus a real-LLM A/B test on two model sizes (Gate 4, see
`output/GATE4_REPORT.md`).

**Public API (8 names, unchanged since pre-0.1.0):**

```python
from caducean_kernel import (
    CaduceanEngine, CaduceanState, CaduceanConfig,  # engine
    Action, ExitReason,                            # enums
    EMLCalculator, EMLSource,                       # EML
    LoopPolicy, CaduceanPolicy, CounterPolicy,      # policies
)
```

**Validations run (Gate 4):**

- 56-trial A/B on `MiniMaxAI/MiniMax-M2.5-TEE` and `google/gemma-4-31B-turbo-TEE`
  via Chutes
- 7 scenarios (5 carry-over + 2 new hard: `ambiguous_spec`,
  `api_refactor_constrained`)
- Caducean +0.21 / +0.29 on natural-exit rate vs counter
- 2 total crashes out of 56 trials (vs 24/60 in the contaminated v1 run)
- 0 rate-limit storms thanks to the batched interleave design in the
  cycle runner

**Distribution notes:**

- Proprietary license (IRISVOICE Research)
- No external runtime dependencies
- Python >= 3.10
- Tests: `pytest caducean_kernel/tests/`
