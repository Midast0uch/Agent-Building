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

## [0.1.2] — 2026-06-06 (v3.2 + v3.3: detect + prevent topology violations)

Two paired improvements, both surfaced by the Gate 4 v3.0 cycle: the
v3.1 fix converted the action-classifier category of BUDGET failures
(2 of 14), but the remaining 12 BUDGET failures were a fundamentally
different mode — wall-pair / lone-kink topology failures, all on hard
scenarios, all with |Q(t_exit)| > 0.85.

The new `topological charge` Q(t) = (x-y)/(x+y+1) is the diagnostic
metric that separated the two failure modes. See
`output/gate4_v3_limitations.md` for the data and
`caducean_harness/gate4_limitations_analyzer.py` for the
implementation.

### v3.2 — kernel-level detection (engine change)

Added `ExitReason.TOPO_VIOLATION = 4` to `caducean_kernel.engine`.
The engine now tracks a per-session `topo_drift_steps` counter and
exits with `TOPO_VIOLATION` if |Q| > 0.85 for 2 consecutive steps.
This is the **detect** half of the topology-violation loop.

**New config fields** (with backwards-compatible defaults):
```python
CaduceanConfig(
    ...
    topo_drift_threshold=0.85,  # |Q| threshold
    topo_drift_steps=2,         # consecutive steps
)
```

The 2-step consecutive requirement means a single COMPRESS action
(which drops |Q|) lets the model self-correct before the engine
bails. Tests: 7 new in `caducean_kernel/tests/test_engine.py`.

### v3.3 — runner-level prevention (runner change)

Added a `_topo_bias` override in `caducean_harness/gate4_runner.py`.
When the system is in a lone-kink state (|Q| > 0.70, stricter than
the engine's 0.85 threshold) and the LLM would make things worse
(EXPAND on Q>0 or COMPRESS on Q<0), the runner overrides the action.
Applied to the **caducean arm only** — counter is the control for
A/B fairness.

**Why 0.70 and not 0.85?** At 0.85 the engine is 1 step from
TOPO_VIOLATION. 0.70 gives the LLM a 2-step buffer to self-correct
before the engine bails. This is the **prevent** half.

The override is recorded in the trajectory dict as `topo_override`
(e.g., `"EXPAND->COMPRESS (Q=+0.75 > 0.7)"`) for post-hoc analysis.
Tests: 9 new in `caducean_harness/tests/test_gate4_runner.py`.

### Net effect

v3.0 had 14 BUDGET across 56 trials (2 invalid_action, 12 topology).
v3.1 (runner) fixes invalid_action. v3.2 (kernel) detects topology.
v3.3 (runner) prevents topology. The re-run cycle (Step C, ~95 min)
is validating the full stack on the v3.0 matrix.

## [0.1.3] — 2026-06-06 (v4.0: winding numbers drive c_eff scaling)

The first field-theory prediction test in Gate 4. The kernel's
attractor geometry is now parametrized by integer winding numbers
(l, m) that scale the phase advance rate.

### The physics

In the original model, the phase advance rate is `s` (from
`CaduceanConfig`). The Twrap prediction is
`Twrap = 2π / (s · c_eff · balance)`, where `c_eff` is a winding-
dependent scaling factor. Higher winding numbers mean the phase
wraps faster, so Twrap is shorter.

The normalization: `c_eff = sqrt(l² + m²) / sqrt(2)`, so
`c_eff(1, 1) = 1.0`. This preserves v3 default behavior at the
(1, 1) baseline while letting higher windings run faster:

| (l, m) | c_eff | Twrap(s=0.32) |
|--------|-------|---------------|
| (1, 1) | 1.00  | 19.63         |
| (2, 1) | 1.58  | 12.42         |
| (3, 3) | 3.00  |  6.54         |

### What changed

- New config fields on `CaduceanConfig` (defaults preserve v3 behavior):
  ```python
  CaduceanConfig(
      ...
      winding_l: int = 1,
      winding_m: int = 1,  # both default to 1, giving c_eff=1.0
  )
  ```
- `CaduceanState.c_eff: float = 1.0` is the computed value, set
  once in `init_session` from the config's winding numbers.
- `advance_phase` multiplies its phase increment by `c_eff` so the
  phase wraps faster at higher windings.
- `init_session(start=...)` correctly uses the **engine's** c_eff,
  not the source state's, when a new session is started from an
  existing state (decoupled by design).

### What did NOT change

- `Action`, `ExitReason`, `EMLCalculator`, `EMLSource` are unchanged.
- `EXPAND`/`COMPRESS` updates in `engine.update()` use the raw `s`
  (not `s · c_eff`) — correct field-theory decoupling: the phase
  wraps faster while the attractor geometry is preserved.
- Public API list (8 names) is unchanged; c_eff is on the state
  object, not the constructor.

### Tests

11 new tests in `caducean_kernel/tests/test_engine.py`:
- `c_eff` computation for (1,1), (2,1), (3,3)
- normalization preserves v3 default at (1, 1)
- `c_eff` is on `CaduceanState`, not config
- `advance_phase` scales with `c_eff`
- `init_session(start=...)` uses the engine's c_eff, not source's
- rejects `winding_l < 1` or `winding_m < 1` in `__post_init__`

### v4.0 smoke cycle

Step A in the C→B→A→D sequence: 24 trials, 3 (l,m) cells ×
4 scenarios × 2 seeds × 1 policy (caducean). The win condition
is `Twrap_obs` matches `Twrap_pred` within 5% AND natural-exit
rate stays roughly constant across cells. See
`docs/PLAN_v4_WINDING_NUMBERS.md` for the full design.
