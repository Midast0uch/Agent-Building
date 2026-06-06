# v4 Plan: Winding Numbers as Config Parameter

> **Status:** Drafted 2026-06-06. Implements Option 1 from the
> winding-numbers research shared on the same date. Builds on v3.1
> (runner-level `is_terminal_text` fix) and v3.2 (engine-level
> `TOPO_VIOLATION` exit).

## Why v4

The v3.0 cycle confirmed that the Caducean policy beats the counter on
natural exit rate (+0.29 gemma-4, +0.43 kimi-25) and on the hard
scenarios (caducean 8/8 vs counter 4/8). The v3.1.5 topological charge
metric added diagnostic power: BUDGET exits cluster at |Q|≈0.91
(lone-kink state), NATURAL exits at |Q|≈0.53 (mostly balanced with a
long tail). The remaining question is: **is the engine's effect
universal, or does it depend on the winding geometry?**

Today, the kernel runs implicitly at winding number (l,m)=(1,1) with
`c²_eff = c²(l²+m²) = 2c²`. The field theory predicts that different
(l,m) pairs produce dynamically different equations. v4 tests this
directly.

## What v4 will measure

For each (l,m) candidate, run the v3 scenario matrix and record:

| Metric | Why it matters |
|---|---|
| `Twrap` (wrap time) | Direct test of c²_eff = c²(l²+m²) |
| `natural_exit_rate` | Whether the limit cycle is reached at all |
| `mean_quality` (v3 verifier) | Whether the LLM still produces correct code |
| `mean_xi_per_step` | Phase advance rate per step |
| `mean_amplitude` (max \|u\|) | Whether the attractor stability holds |
| `Q_at_exit` | Wall-pair closure signature |

A clean (l,m) effect would show: Twrap scales as 1/√(l²+m²), while
natural exit rate and quality stay roughly constant. A finding that
natural exit rate changes with (l,m) would mean the engine's
"universal" claim is wrong.

## The matrix

| (l,m) | c²_eff | Predicted Twrap @ s=0.35 | Hypothesis |
|---|---|---|---|
| (1,1) | 2.00 | 12.69 | Baseline (current default) |
| (2,1) | 5.00 | 8.03 | Expansion-biased; faster |
| (1,2) | 5.00 | 8.03 | Compression-biased; faster |
| (2,2) | 8.00 | 6.34 | Fast; same Duffing stability |
| (3,3) | 18.00 | 4.18 | Fastest; same Duffing stability |
| (3,1) | 10.00 | 5.68 | Expansion-heavy |
| (1,3) | 10.00 | 5.68 | Compression-heavy |

7 (l,m) cells × 7 scenarios × 2 seeds × 2 policies (caducean/counter)
= 196 trials. At ~50s/trial that's ~3 hours wall clock. Too long for
a single v4 cycle. **v4 ships in two phases:**

### v4.0 (proof of concept, 28 trials)

Smoke test: (1,1) vs (2,1) vs (1,2) — 3 (l,m) cells × 7 scenarios ×
2 seeds × 1 policy (caducean) = 42 trials. Hmm still big. Drop to 4
representative scenarios: `happy_path` (expansion), `error_injection`
(compression), `ambiguous_spec` (balanced), `api_refactor_constrained`
(hard). 3 × 4 × 2 × 1 = 24 trials, ~25 min. Sufficient to detect a
Twrap effect and any major stability difference.

### v4.1 (full matrix, ~150 trials)

If v4.0 is clean, expand to the full 7-cell matrix across all 7
scenarios × 2 policies. If v4.0 shows the field-theory prediction
fails, **stop and debug** — the engine implementation of c²_eff
scaling has a bug.

## Code changes (kernel)

### `caducean_config.py`

Add two fields:
```python
winding_l: int = 1
winding_m: int = 1
```

Add validation: l, m must be positive ints, with `(l, m) != (0, 0)`.

### `caducean_state.py`

Add field `c_eff: float = math.sqrt(2.0)  # default (1,1)`. This is
the **effective speed** the field theory derives from (l,m).

### `engine.py` (advance_phase)

Current:
```python
state.xi = (state.xi + balance * state.s) % (2 * math.pi)
```

New:
```python
state.xi = (state.xi + balance * state.s * state.c_eff) % (2 * math.pi)
```

The phase advance rate scales with c_eff, which is the winding-number
signature.

### `engine.py` (state init)

When `init_session` is called, compute `c_eff = math.sqrt(l**2 + m**2)`
from the config and store it on the state.

### `policy.py` (CaduceanPolicy.recommend)

The current `recommend` logic uses `state.s` as the basis for the
EXPAND/COMPRESS bias. The new version should also scale by c_eff so
the action magnitude is consistent with the new phase advance rate.
Default behavior at (1,1) is unchanged (c_eff = √2 ≈ 1.414, but the
old behavior was implicit c_eff = 1; this needs a one-time
calibration in `CaduceanConfig` to keep `(1,1)` identical to v3).

### `mock_taskkernel.py` and `llm_taskkernel.py`

No change — the wiring is engine-state-driven, and the state has the
new `c_eff` field.

## Code changes (harness)

### `gate4_runner.py` (conditions)

Add `c_eff` to the `Config` payload for each condition. For v4.0, the
4 scenarios × 3 (l,m) cells = 12 distinct conditions × 2 seeds = 24
trials. v4 cycle will iterate over (l,m) cells.

### `gate4_runner.py` (scenarios)

Reuse v3 scenarios unchanged. Same 7 scenarios test the same code
patterns; the (l,m) variation is a kernel-level change.

### `gate4_postprocess.py`

Add v4 paths:
```python
--results    output/gate4_v4_results.jsonl
--correct    output/gate4_v4_correctness.jsonl
--limitations output/gate4_v4_limitations.md
--report     output/gate4_v4_report.md
```

The postprocess is shape-stable across v3/v4; only the input/output
paths change.

## Headline table for the v4 report

| (l,m) | Twrap pred | Twrap obs | Nat% | Mean Q@exit | Quality |
|---|---|---|---|---|---|
| (1,1) | 12.69 | ? | ? | ? | ? |
| (2,1) | 8.03 | ? | ? | ? | ? |
| (1,2) | 8.03 | ? | ? | ? | ? |
| (2,2) | 6.34 | ? | ? | ? | ? |
| (3,3) | 4.18 | ? | ? | ? | ? |

If Twrap obs matches Twrap pred within 5%, the field-theory
prediction is confirmed in the engine. That's the v4 win condition.

## Risk register

| Risk | Probability | Impact | Mitigation |
|---|---|---|---|
| v4.0 shows Twrap doesn't scale | Medium | High | Stop, debug c_eff scaling in advance_phase |
| (1,1) no longer matches v3 results | Low | Medium | Calibration: pick s' such that s'·c_eff = s·1.414 |
| (3,3) too fast for LLM to follow | Medium | Medium | Drop (3,3) from v4.0, evaluate in v4.1 |
| EML signal interacts poorly with new c_eff | Medium | Medium | v3.2's TOPO_VIOLATION catches wall-pair failures cleanly |
| The 24-trial v4.0 lacks statistical power | Medium | Low | Run 4 seeds per (l,m) cell if v4.0 is ambiguous |

## What v4 is NOT

- **Not** an option 2 experiment (winding as workload classifier) —
  that requires the `WorkloadSpec.winding` field and a separate
  matched-winding vs baseline comparison. Save for v5.
- **Not** an option 4 experiment (coupling via resonance) — that
  requires paired-session harness code, fundamentally new. Save for
  v5.
- **Not** a validation of the EML-as-c_eff(t) claim — that needs a
  Gate 2b rerun with `balance=1.0` constant. Separate experiment.

## Open questions for user

1. Should v4.0 keep kimi-25 in the model mix? The v3.0 cycle was
   ~95 min for 56 trials with kimi included. v4.0 with kimi would be
   24 trials ≈ 40 min. Acceptable.
2. Should the 3 (l,m) cells in v4.0 be (1,1)/(2,1)/(1,2), or
   (1,1)/(2,2)/(3,3)? The first tests expansion/compression bias.
   The second tests speed only.
3. The `c_eff` scaling changes the dynamics. Should I preserve
   (1,1)→v3 behavior by calibration, or accept a one-time
   "renormalization" of the (1,1) cell's Twrap?
