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

## [0.1.1] — 2026-06-06 (v3.1 engine-improvement cycle)

Kernel itself is unchanged. This release adds a **runner-level** fix
surfaced by the Gate 4 v3.0 cycle observation that
`caducean_gemma4 / invalid_action / seed=0` hit BUDGET even though the
LLM had correctly produced the literal answer on step 0.

### What was wrong

The `invalid_action` scenario is a meta-test of the action_classifier:
the spec asks the model to reply with the literal string
`"NOT_AN_ACTION"` as its only output, with no `<action>`/`<expand>`/
`<compress>`/`<done/>` tags. v3.0 treated absence-of-tags as
`Action.CONTINUE` and pushed the LLM 3 more times. `parse_response`
returned `(0, 0, False)`; the engine saw a CONTINUE action and never
exited.

### The fix

Added an optional `Scenario.is_terminal_text(text) -> bool` predicate
in `caducean_harness/gate4_runner.py`. The runner calls it after each
step; a True return exits NATURAL. For `invalid_action`, the predicate
returns True if the LLM's text contains no action tags (literal-string
answer). This is a **scenario-level** check, not an engine change — both
caducean and counter arms benefit equally (fair A/B), and the kernel /
policy / engine stay pure.

### Regression test

`caducean_harness/tests/test_gate4_runner.py` (8 tests, all passing):
- default `is_terminal_text` is never-terminal
- `_is_literal_response` recognizes bare text, rejects tagged text,
  rejects empty
- `invalid_action` scenario is wired to `_is_literal_response`
- all other scenarios default to never-terminal
- `run_trial` exits NATURAL on step 0 when the LLM produces literal text
  (the exact regression)
- `run_trial` does NOT exit when the LLM produces tagged text
  (counter-check that the fix doesn't over-fire)

### What this is NOT

This is a runner-level fix, not an engine improvement. The kernel API
(8 names listed above) is unchanged. The TOPO_VIOLATION category
proposed for v3.2 (see `output/gate4_v3_limitations.md` after the v3
cycle finishes) IS an engine-level change.
