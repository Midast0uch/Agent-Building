# Adaptive Engine Plan — From Hardcoded Configs to Self-Tuning Physics

**Status**: Planning phase — based on all accumulated C1+C2 data (240 trials)
**Goal**: Engine that self-tunes coupling, walk speed, and safety net from task characteristics
**Gate 1 Target**: All 3 tiers PASS with adaptive config (no hardcoded tier configs)

---

## Current State (Data Summary)

| Tier | Budget | NATURAL | TOPO_VIOLATION | Efficiency | Gate 1 |
|------|--------|---------|----------------|------------|--------|
| Short (C1) | 4-12 | 77% | 23% | 2.01x | **3/3 PASS** |
| Mid (C2) | 30-70 | 42% | 58% | 11.47x | **1/3 PASS** |
| Long (C2) | 150-200 | 100% | 0% | 22.75x | **3/3 PASS** |

**Key Finding**: Engine physics works correctly. Safety net misidentifies stable limit cycles as drift at mid-tier.

---

## Root Cause Analysis (from all data)

1. **Engine physics is adaptive**: `c_eff` from coupling, `Q` and `phase` evolve dynamically
2. **Safety net is static**: Hardcoded `topo_drift_threshold` and `topo_drift_steps`
3. **Mid-tier valley**: Budget 30-70 runs long enough for Q to exceed threshold, but not long enough for 5 drift steps
4. **Trajectory vs internal state**: LLM output (Q=0.853) ≠ engine state (Q=0.903) — safety net uses internal state correctly

---

## Adaptive Engine Architecture (Target)

```
┌─────────────────────────────────────────────────────────────┐
│                    ADAPTIVE ENGINE                          │
├─────────────────────────────────────────────────────────────┤
│  TASK ANALYZER                                              │
│  ├── budget → auto-tune s = k / budget                      │
│  ├── complexity → auto-select coupling (l,m)                │
│  └── horizon → set safety net params                        │
├─────────────────────────────────────────────────────────────┤
│  ADAPTIVE SAFETY NET                                        │
│  ├── Track phase drift rate d(phase)/dt                     │
│  ├── If constant → limit cycle → DON'T trigger              │
│  ├── If accelerating → drift → trigger                      │
│  └── Auto-tune threshold from observed Q range              │
├─────────────────────────────────────────────────────────────┤
│  CORE PHYSICS (unchanged)                                   │
│  ├── c_eff = sqrt(l²+m²)/sqrt(2)                            │
│  ├── Twrap = 2π / (s · c_eff · balance)                     │
│  ├── Q = (x-y)/(x+y+1)                                      │
│  └── should_continue() = physics decision                   │
└─────────────────────────────────────────────────────────────┘
```

---

## Experiment Sequence (Track 1 First — Skill Discipline)

### Phase 1: Prove Engine Works Without Safety Net (Week 1)

**C3: Safety Net Ablation**
- Run mid-tier with `topo_drift_threshold=1.0` (effectively disabled)
- Hypothesis: NATURAL rate jumps from 42% → 70%+
- Metric: task_Q, natural_exit_rate, efficiency
- Pairing: Same (condition, scenario, seed) with counter

**C4: Long-tier Without Safety Net**
- Verify long-tier stays at 100% NATURAL
- Confirm safety net not needed for long tasks

### Phase 2: Adaptive Safety Net (Week 2)

**C5: Limit Cycle Detector**
- Implement `d(phase)/dt` tracking in engine
- If `|d²(phase)/dt²| < ε` for N steps → limit cycle → suppress TOPO_VIOLATION
- Test on mid-tier: should recover NATURAL without disabling safety net

**C6: Auto-threshold from Q Range**
- Observe Q range during first 10 steps
- Set threshold = max(|Q|) + margin
- Test: threshold adapts to task, not hardcoded

### Phase 3: Auto-tune Walk Speed (Week 3)

**C7: s = k / budget**
- Derive k from short-tier: s=0.32, budget=8 → k≈2.56
- For mid-tier budget=50: s=2.56/50=0.051
- For long-tier budget=150: s=2.56/150=0.017
- Test: Twrap scales with budget, engine completes ~1 cycle

**C8: s from Task Complexity**
- Simple tasks (happy_path): higher s
- Complex tasks (refactor): lower s
- Auto-detect from task description embedding

### Phase 4: Adaptive Coupling (Week 4)

**C9: Coupling Escalation**
- Start with (1,1) for all tasks
- If TOPO_VIOLATION or BUDGET → escalate to (2,1) → (3,3)
- If NATURAL at (1,1) → stay at (1,1)
- Test: Engine discovers right coupling per task

**C10: Parallelism from Task Structure**
- Analyze task for independent subtasks
- Map to coupling: N subtasks → N sessions
- Test: Multi-file refactor → trio coupling

### Phase 5: Gate 1 Clearance (Week 5)

**C11: Full Adaptive Gate 1 Run**
- All 3 tiers with adaptive config (no hardcoded tier params)
- Target: 3/3 PASS on all tiers
- If PASS → Gate 1 cleared, advance to Gate 2

---

## Success Criteria (Track 1 Metrics)

| Experiment | task_Q | natural_exit | efficiency | Gate 1 |
|------------|--------|--------------|------------|--------|
| C3 (no safety net) | ≥0.70 | ≥0.70 | ≥1.10 | Mid PASS |
| C5 (adaptive net) | ≥0.70 | ≥0.70 | ≥1.10 | Mid PASS |
| C7 (auto s) | ≥0.70 | ≥0.70 | ≥1.10 | All PASS |
| C9 (adaptive coupling) | ≥0.70 | ≥0.70 | ≥1.10 | All PASS |
| C11 (full adaptive) | ≥0.70 | ≥0.70 | ≥1.10 | **GATE 1 CLEAR** |

---

## Implementation Notes

### Files to Modify
- `caducean_kernel/src/caducean_engine.py` — adaptive safety net, auto-tune
- `caducean_harness/gate4_coupled_runner.py` — task analyzer, config generator
- `caducean_harness/launch_cycle_c3.py` — new launcher for adaptive experiments

### Backward Compatibility
- Keep hardcoded configs as fallback
- Feature flag: `adaptive_mode=True/False`
- Existing C1/C2/C3 data remains valid for comparison

### Pairing Rule (Skill Discipline)
- Every adaptive experiment paired with counter control
- Same (workload_id, seed) for exact A/B
- Counter remains `while steps < max_steps` — sacred

---

## Risk Mitigation

| Risk | Mitigation |
|------|------------|
| Adaptive safety net too permissive | Track TOPO_VIOLATION rate, cap at 10% |
| Auto-tune s makes engine too slow | Min s = 0.05, max s = 0.5 |
| Coupling escalation loops | Max 3 escalations, then BUDGET |
| Overfitting to mid-tier | Validate on short + long every experiment |

---

## Timeline

| Week | Experiments | Deliverable |
|------|-------------|-------------|
| 1 | C3, C4 | Safety net ablation proof |
| 2 | C5, C6 | Adaptive safety net working |
| 3 | C7, C8 | Auto-tune s working |
| 4 | C9, C10 | Adaptive coupling working |
| 5 | C11 | **Gate 1 CLEAR** |

---

## Next Action

**Immediate**: Implement C3 (safety net ablation) — simplest test, highest information gain.
If NATURAL rate jumps to 70%+, the safety net is the only blocker.
Then C5 (adaptive safety net) — the real fix.