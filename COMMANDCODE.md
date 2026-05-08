# MCM-EML — AGENT Workspace

## MCM-EML MCP Server (Phase 5)

### Registration (Command Code / Generic MCP Client)

```json
{
  "mcpServers": {
    "MCM-EML": {
      "command": "python",
      "args": ["-m", "mcm.mcp"],
      "cwd": "/path/to/your/project",
      "env": {
        "MCM_DB_PATH": "/path/to/your/project/data/databases/coordinates.db"
      }
    }
  }
}
```

For this workspace:
```json
{
  "mcpServers": {
    "MCM-EML": {
      "command": "python",
      "args": ["-m", "mcm.mcp", "--db", "C:/Users/midas/AGENT/data/databases/coordinates.db"],
      "cwd": "C:/Users/midas/AGENT"
    }
  }
}
```

### Database Path Resolution Priority
1. `MCM_DB_PATH` environment variable (strongest signal)
2. `--db` CLI argument
3. Project-relative discovery (`data/databases/coordinates.db`, `../data/databases/coordinates.db`, `.commandcode/coordinates.db`)
4. **Fails loudly** if no database found — never silently creates a new one

### Active Database
- **Path:** `data/databases/coordinates.db` (primary, may be WSL junction)
- **Fallback:** `data/databases/coordinates.db.local` (if WSL junction unreachable)
- **Schema:** 16+ tables — landmarks, graph_edges, experiment_runs, leaf_types, memory_chain, code_events, coordinate_path, sessions, pins, checkpoints, etc.

## Phase 5 Implementation Status (2026-05-07)

### Completed
- ✅ Wave 1.1: EML tree protocol (`protocols/tree.py`, 450 lines)
- ✅ Wave 1.2-1.4: Dispatch wrapper integrated in `mcp.py`
- ✅ Wave 1.5-1.9: topology.py, events.py, lifecycle.py protocol methods
- ✅ Wave 1.10: Tree state persistence (save/load_tree_state)
- ✅ A1: Medium-file read_file redirection (>50 lines → topology)
- ✅ A2: Re-edit path after failed verify / record_test(fail)
- ✅ A3: record_edit prerequisite before record_test → TERMINAL
- ✅ A7: python3 → python Windows translation in run_command
- ✅ Wave 2.1-2.5: Cache, submit_plan, NBL tree_stage, instant replay, knowledge scoring
- ✅ Wave 1.5 integration test: 25/25 PASS → 21/21 PASS
- ✅ DB path resolution fix: MCM_DB_PATH env var + project discovery
- ✅ Startup prompt: mcm_startup tells agent to call get_session() first
- ✅ store.py create_if_missing=False — fails loudly on missing DB
- ✅ bootstrap coordinates.py — fails loudly on unreachable DB
- ✅ bootstrap session_start.py — fails loudly on unreachable DB

### Next
- Wave 3: Adapters (opencode.js, claude-code.py, cursor.py, generic.py)
- Wave 1.5 live: Test against real MCP client

## MCM-EML Tools (14 tools)

| Tool | Leaf | Purpose |
|------|------|---------|
| get_session | RECALL | Query DB: NBL state, session history, recording compliance |
| navigate | EXPLORE | File topology, function map, pheromone routes |
| record_edit | RECORD | Record file edit in DB. Call immediately after every edit. |
| record_create | RECORD | Record file creation |
| record_test | RECORD | Record test result. "pass" marks tree TERMINAL. |
| pin_add | — | Persist decisions, patterns, knowledge |
| pin_search | RECALL | Search PiNs by query |
| pin_list | — | List existing PiNs |
| mcm_compress | — | Save checkpoint. Call when context >80%. |
| mcm_recall | RECALL | Recover context after compression |
| health_check | — | Full coordinate database health check |
| run_command | VERIFY | Run shell command. python3→python on Windows. ONE verify is enough. |
| read_file | READ | Read file. >50 lines: returns topology + truncated view. |
| submit_plan | — | Submit complete execution plan for atomic batch execution |

## Experiment Harness
- **Entry point:** `bootstrap/experiment.py`
- **API:** Calls LM Studio directly (no MCP server needed)
- **Reasoning modes:** `off`, `adaptive`, `adaptive_v2`, `adaptive_v3`, `dual_mode`, `smart`, `smart_events`, `quality`, `file`
- **System prompts:** `full`, `medium`, `minimal`, `workflow`, `prescriptive`, `reasoning`, `eml`
- **Three config modes:** `--optimized` (single), `--refined` (3 reps + stats), `--batch` (multi-task/multi-model)

## Key Files
- `bootstrap/coordinates.py` — CoordinateStore (SQLite operations)
- `bootstrap/session_start.py` — IRIS entry point (NBL generation, KYUDO health gate)
- `bootstrap/experiment.py` — EML experiment harness
- `bootstrap/eml_harness.py` — Core EML tree engine
- `bootstrap/mcm_eml_bridge.py` — JSON ↔ EML converter
- `AGENT.md` — Agent workflow instructions for MCM-EML
- `data/experiments/MCM_SDK_IMPROVEMENT_PLAN.md` — Phase 5 implementation plan

## SDK Source
- **Location:** `C:\Users\midas\mcm-sdk-phase5\mcm\`
- **Branch:** `phase5-eml-tree`
- **Key files for debugging:** `mcp.py`, `store.py`, `protocols/tree.py`, `client.py`

## EML Roadmap Status
- ✅ Phase 1: Pattern Detection & Guidance
- ✅ Phase 2: DB Persistence (experiment_runs.eml_tree column)
- ✅ Phase 3: Pheromone Routing
- ✅ Phase 4: Gradient Optimization
- 🔄 Phase 5: EML Tree Protocol + MCP Server (in progress)
