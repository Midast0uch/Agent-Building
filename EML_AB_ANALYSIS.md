# EML vs JSON Baseline: A/B Experiment Analysis

## Experiment Design

**Task:** Task I — Add `export_to_csv` function to `bootstrap/target_medium.py`  
**Model:** deepseek-v4-flash (via OpenCode Go API)  
**Runs:** 3 JSON baseline + 3 EML constraints = 6 total  
**Execution:** Sequential (JSON first, then EML)

### Configurations
- **JSON Baseline:** `system_prompt="full"`, `eml_constraints=False`, `reasoning_mode="off"`
- **EML Constraints:** `system_prompt="eml"`, `eml_constraints=True`, `reasoning_mode="off"`

---

## Results Summary

| Metric | JSON Baseline | EML Constraints | Delta |
|--------|--------------|-----------------|-------|
| Avg Turns | 13.3 | 17.7 | +4.4 |
| Avg Input Tokens | 53,718 | 62,929 | +9,211 |
| Avg Output Tokens | 2,185 | 2,793 | +608 |
| Completion Rate | 100% | 100% | 0% |
| Functional Rate | 100% | 100% | 0% |
| Avg Verifies | 8.0 | 4.0 | **-4.0** |
| Avg Re-reads | 0.3 | 0.0 | **-0.3** |
| Spiral Rate | 100% | **0%** | **-100%** |

---

## Key Findings

### 1. Spiral Elimination: 100%

**EML constraints completely eliminated verification spirals.**

In all 3 JSON baseline runs, the model performed 3+ consecutive `run_command` calls after editing — the classic "just to be sure" spiral:
- Turn 8: syntax check
- Turn 9: functional test (failed due to wrong cwd)
- Turn 10: retry functional test
- Turn 11: another functional test

With EML constraints, the spiral guard blocked the 3rd consecutive verify. The model was forced to proceed to `record_edit` + `record_test` instead.

### 2. Verification Reduction: 50%

EML reduced average verification commands from **8.0 to 4.0** — a 50% reduction. This is significant because excessive verification is the primary driver of token bloat in agent workflows.

### 3. Re-read Elimination: 100%

EML blocked all re-reads of the target file. In JSON baseline run 2, the model re-read `bootstrap/target_medium.py` at turn 3. With EML constraints, re-reads were blocked and the model was forced to use `grep`/`sed` instead.

### 4. The Cost Problem: +17% Tokens

EML constraints **increased** total turns and tokens. This is counter-intuitive — we expected EML to *reduce* tokens by eliminating spirals.

**Root cause:** When the EML constraint layer blocks an action, the model doesn't know what to do next. It tries alternative paths that consume turns:
- `mcm_recall()` to recover "lost" knowledge
- `pin_search()` to find hints
- `get_session()` to check state
- `navigate()` again (already done)

These detours add 4-7 extra turns before the model finally edits. The agent lacks a **dynamic recovery strategy** — it can't invent new leaf nodes when standard paths are blocked.

---

## What This Means for EML Integration

### The Core Insight

EML trees are not just a data format — they are a **reasoning framework**. When an agent hits a constraint, it should be able to:

1. **Recognize the block** as a structural violation
2. **Mutate the tree** to find an alternative path
3. **Create new leaf nodes** if no existing path works

The current implementation blocks bad behavior but doesn't teach the agent what to do instead.

### Needed: Dynamic Leaf Creation

The EML evolution engine must give the agent the ability to **invent new operations at runtime**. Examples:

- When `read_file` is blocked (re-read guard), create a `grep_target` leaf
- When `run_command` is blocked (spiral guard), create a `trust_edit` leaf
- When `mcm_recall` returns nothing, create a `reconstruct_from_memory` leaf

These are not pre-defined tools — they are **emergent operations** that the agent creates based on the current constraint.

### The Agent ↔ EML Loop

```
Agent wants to verify again
    ↓
EML constraint layer blocks it (spiral guard)
    ↓
Agent asks: "what leaf node type handles 'blocked verification'?"
    ↓
EML NodeFactory: no built-in type for this
    ↓
Agent creates new leaf type: "proceed_to_record" 
    → action: skip verification, trust the edit, call record_test
    ↓
EML tree mutates: eml(blocked_verify, proceed_to_record)
    ↓
Agent executes new leaf → task completes in fewer turns
```

---

## Recommendations

### Short-term (Experiment Harness)

1. **Add constraint guidance messages** — when a block happens, tell the agent EXACTLY what to do next:
   - "Re-read blocked → use `grep` or `sed` for specific lines"
   - "Verify blocked → proceed to `record_edit` + `record_test`"
   - "Completion guard → STOP, task is done"

2. **Track blocked actions** — measure not just what the agent did, but what it TRIED to do and was blocked. This reveals the true spiral rate.

### Medium-term (EML Engine)

3. **Implement dynamic leaf creation** — allow the agent to register new leaf types via the EML NodeFactory:
   ```python
   factory.register("proceed_to_record", ["file"], category="recover")
   factory.register("grep_target", ["file", "pattern"], category="think")
   ```

4. **Add recovery leaf templates** — pre-register recovery operations for common blocks:
   - `recover_from_reread_block` → use grep/sed
   - `recover_from_spiral_block` → proceed to record
   - `recover_from_empty_recall` → reconstruct from task description

### Long-term (MCM SDK Integration)

5. **EML as native tool format** — instead of converting JSON ↔ EML at the boundary, make EML the native format for tool definitions. The model emits EML trees directly.

6. **Real-time tree evolution** — the EML tree should mutate based on success/failure feedback. Failed paths are pruned; successful paths are reinforced.

---

## Provable Data

| Claim | Evidence | Confidence |
|-------|----------|------------|
| EML eliminates spirals | 3/3 EML runs: 0% spiral rate | **High** |
| EML reduces verifies | 8.0 → 4.0 avg (-50%) | **High** |
| EML blocks re-reads | 0.3 → 0.0 avg re-reads | **High** |
| EML increases turns (currently) | 13.3 → 17.7 avg (+33%) | **High** |
| EML increases tokens (currently) | 53,718 → 62,929 (+17%) | **High** |
| Dynamic leaves would fix cost | Theoretical — needs testing | **Medium** |

---

## Next Steps

1. **Improve constraint guidance** — add explicit "what to do instead" messages
2. **Re-run experiments** — measure if guidance reduces the turn/token overhead
3. **Implement dynamic leaf creation** — give the agent recovery operations
4. **Re-run with dynamic leaves** — measure spiral rate, turns, tokens with full EML engine
5. **Integrate into MCM SDK** — only after provable cost reduction

---

*Generated: 2026-05-05*  
*Model: deepseek-v4-flash*  
*API: OpenCode Go (https://opencode.ai/zen/go/v1)*
