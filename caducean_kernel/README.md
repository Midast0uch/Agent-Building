# caducean-kernel

A physics-governed agent loop kernel. Replaces `while steps < max_steps` with a
Duffing-oscillator-driven loop that exits when the cognitive trajectory reaches
a natural completion state.

## What you get

- **Endogenous exit** — the loop terminates when the physics say it's done
- **Self-correction** — failures perturb the system, not destroy it (Duffing restoring force)
- **Cross-session momentum** — phase state persists between runs
- **Phase-aware behavior** — recommendations change with cognitive phase
- **5-line integration** — drop into any existing agent loop

## Install

    pip install -e C:/Users/midas/AGENT/caducean_kernel

## Quickstart (5 lines)

```python
from caducean_kernel import CaduceanEngine, CaduceanPolicy

engine = CaduceanEngine()
policy = CaduceanPolicy(engine, session_id="agent-run-1")

while policy.should_continue(step, max_steps=200):
    rec = policy.recommend()
    result = your_agent.step(rec)
    policy.update(result)

print(policy.snapshot())
```

## Public API (8 names)

```python
from caducean_kernel import (
    CaduceanEngine, CaduceanState, CaduceanConfig,  # engine
    Action, ExitReason,                            # enums
    EMLCalculator,                                  # EML
    LoopPolicy, CaduceanPolicy, CounterPolicy,      # policies
)
```

## Why it works

The 4D state vector `(x, y, ξ, u)` is governed by the Duffing double-well potential
`V(u) = -au²/2 + bu⁴/4`. The restoring force `F(u) = au - bu³` always pushes the
system toward a stable attractor. Lyapunov stability is proven analytically;
in practice this means no sequence of agent failures can permanently destabilize
the loop.

See `C:/Users/midas/AGENT/docs/caducean-engine-deep-analysis.md` for the full
mathematical treatment.

## Validation

Validated through `C:/Users/midas/AGENT/caducean_harness/`:

- **Gates 1-3 — synthetic**: Duffing / Lyapunov / limit-cycle claims from the
  math chapter. 130 runs by default; see `caducean_harness/progress.md` after
  `caducean-harness run-batch`.
- **Gate 4 — real LLM A/B**: see `output/GATE4_REPORT.md`. Caducean vs counter
  on a frontier (M2.5) and a mid (gemma-4 31B) model across 7 scenarios
  (5 carry-over, 2 hard). Headline: caducean beats counter by **+0.21** on
  M2.5 and **+0.29** on gemma-4 on natural-exit rate. Counter policy goes
  0/8 on the two hard scenarios; caducean gemma-4 goes 4/4.

What we have **not** validated (be honest about scope):

- HumanEval / SWE-bench / standard code-gen benchmarks
- Multi-agent or multi-session scenarios
- Adversarial input robustness
- Providers other than Chutes
- Quality-of-output scoring (we use the binary "did the LLM emit `<done/>`")

## License

Proprietary — IRISVOICE Research.
