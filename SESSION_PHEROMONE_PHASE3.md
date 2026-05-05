# Session: Pheromone Routing Phase 3 Completion + EML Integration

**Date:** 2026-05-05
**Session scope:** Complete the EML Harness Improvement Roadmap Phase 3 (Pheromone-Weighted Tree Routing) and integrate Phase 2 (EML Tree Persistence) + Phase 4 (Gradient Optimization stub) into the active experiment harness.

---

## What Was Built

### 1. V Task Re-scoped (File Collision Fix)
Prior to this session, Tasks T and V both targeted `search_products` in `target_large.py`. Running T then V would leave a polluted baseline for V. 
**Fix:** V now refactors `get_products_by_category` (untouched since initial commit, 1 param, needs sorting params added). T and V no longer share a target function.

### 2. EML Tree Persistence (Phase 2 Completion)
Every completed experiment now saves its EML tree (via `MCMtoEMLConverter.convert_sequence()`) to the `experiment_runs.eml_tree` column as compact JSON. This captures the exact cause→effect→reflect structure of each successful run.

### 3. Pheromone Trail Reinforcement (Phase 3 Completion)
After every experiment, `_update_pheromone_trail()` creates/updates `tool_sequence` edges in `graph_edges`:
- **Success:** Edge weight compounds up (factor 1.1×, max 5.0)
- **Failure:** Edge weight decays down (factor 0.85×, min 0.1)
- Edge ID format: `ts_{source_tool}__{target_tool}` (global across tasks)

**Current edge weights after 6 runs:**
- `partial_read → edit_file`: **1.21** (rewarded production path)
- `edit_file → run_command`: **0.96** (verify path)
- `targeted_grep → partial_read`: **0.33** (explore-loop penalty)
- `mcm_compress → mcm_recall`: **0.85** (decay from failure runs)

### 4. Turn-by-Turn Pheromone Nudging (Phase 3 Completion)
Before turn 1, the harness queries the best historical run for the current task and loads its tool sequence as the `_pheromone_path`. During each turn, the agent's tool call is compared against the expected path. If it deviates, a soft nudge is injected:

```
[Pheromone Nudge] Expected: run_command. You called targeted_grep. 
Consider the proven path: run_command → record_edit → record_test
```

This is non-blocking guidance — the agent can ignore it. It fired correctly on Task I rep 2 (agent verified twice before recording instead of once).

### 5. EMLSymbolicRegressor Hint (Phase 4 Stub)
Before turn 1, the system prompt includes an optimizer hint from `EMLSymbolicRegressor.predict()`:

```
[Optimizer Hint] Predicted next action for current state: {'edit': 0.6, 'verify': 0.3, 'record': 0.1}. 
Sequence guidance: navigate → edit_file → run_command → record_test
```

Currently a stub — will be trained on experiment data in a future session.

### 6. Windows Cross-Platform Fixes
- **`navigate()` crash:** Fixed unbound `pin_results` variable when DB query throws
- **`targeted_grep` now works on Windows:** Uses `findstr` and PowerShell `Select-String` as fallbacks
- **DB path:** Uses local backup `coordinates.db.local` instead of WSL junction point

### 7. Deadline Threshold Adjustment
- Simple tasks: deadline at turn 9, force-stop at turn 13
- Complex tasks: deadline at turn 11, force-stop at turn 15
- Increases breathing room for agents that use 5-7 turns exploring before editing

---

## Experiment Results

| Run | Task | Turns | Input Tokens | Completed | EML Tree | Notes |
|-----|------|-------|-------------|-----------|----------|-------|
| 1 | I | 11 | 54,586 | ✅ | No | Pre-fix (navigate error) |
| 2 | V | 15 | 74,511 | ❌ | No | Pre-fix (targeted_grep broken) |
| 3 | I | 12 | 61,090 | ❌ | Yes | targeted_grep broken, wasted 3 turns |
| 4 | I | 12 | 60,240 | ❌ | Yes | " |
| 5 | I | 10 | 49,659 | ✅ | Yes | **First clean run with all fixes** |
| 6 | I | 14 | 68,920 | ✅ | Yes | Pheromone nudges fired, agent verified 2× |
| 7 | V | 16 | 77,568 | ❌ | Yes | Compress→recall→re-navigate loop |
| 8 | V | 16 | 77,699 | ❌ | Yes | Edited at turn 14 but no time to record |

### Simple Task (I) Results
- **2/2 completion** on properly configured runs (after fixes)
- **~50-69K tokens, 10-14 turns**
- Path: navigate → targeted_grep → partial_read → edit_file → run_command → record_edit → record_test

### Complex Task (V) Results
- **0/2 completion** — refactors remain genuinely hard
- **~78K tokens, 16 turns (hit force-stop)**
- Problem: Agent explores too much (10+ explore operations), compresses at wrong time, loses context, re-navigates
- Close on rep 2: edit made at turn 14, verified at 15, ran out of turns for record_edit/record_test

---

## Files Modified

| File | Changes |
|------|---------|
| `bootstrap/experiment.py` | +EML tree persistence in save_result, +_update_pheromone_trail, +_load_pheromone_path, +turn-by-turn nudge, +EMLSymbolicRegressor hint, +Windows targeted_grep/sed fixes, +deadline threshold adjustment, +V task re-scoped, +pin_results fallback fix, database path fix |
| `bootstrap/coordinates.py` | +upsert_tool_sequence_edge method in CoordinateStore |

---

## What Still Needs Work

1. **Refactors (T, V) remain unsolved** — the agent explores 8-10 operations before editing, compresses prematurely, loses context, re-reads. The compress loop documented in the roadmap is the primary blocker.
2. **Phase 4 full implementation** — the EMLSymbolicRegressor is a stub. Needs a training loop that feeds `experiment_runs.eml_tree` data into the optimizer.
3. **Clean data run across all tasks** — need a full batch run (E, I, S, T, V) with fresh baselines per task to get statistically valid completion data.
4. **`record_edit`/`record_test` always throw errors on Windows** — `session_start.py` line 72 crashes. These don't block completion (text-based detection still works) but the tools themselves are non-functional on Windows.

---

## Integration Notes

The experiment harness (`bootstrap/experiment.py`) is fully self-contained and does NOT require the bootstrap MCP server. It calls LM Studio's API directly, defines tool schemas as JSON, and executes tool calls locally. The CoordinateStore connects directly to the SQLite DB.

### Command Code Integration (Built This Session)

**Memory file:** `COMMANDCODE.md` — session-state instructions for all future sessions

**Skill:** `.commandcode/skills/eml-experiments/SKILL.md` — load with `/skills` or `@eml-experiments`

**MCP Server registration (via `/mcp`):**
```
Name: mcm-bootstrap
Command: node C:\Users\midas\.opencode\mcp-server\index.js
Transport: stdio
Guard: Auto-exits if WORKSPACE_ROOT doesn't contain "AGENT"
```

The bootstrap MCP server was originally built for OpenCode (`~/.opencode/`). It uses the standard MCP SDK protocol (stdio transport) — the same protocol Command Code speaks. The server has 15 tools (get_session, navigate, pin_add, mcm_compress, mcm_recall, etc.) that interact with `data/databases/coordinates.db`. Registering it in Command Code enables these tools in this workspace.
