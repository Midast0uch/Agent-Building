# MCM Protocol — AGENT Workspace

## Active Database
- **Path:** `data/databases/coordinates.db.local` (local copy, not WSL junction)
- **Schema:** 13+ tables — landmarks, graph_edges, experiment_runs, leaf_types, memory_chain, code_events, coordinate_path, etc.
- **Key tables for analysis:** `experiment_runs` (all experiment results with EML trees), `graph_edges` (pheromone trail weights), `leaf_types` (dynamic leaf node registry)

## Experiment Harness
- **Entry point:** `bootstrap/experiment.py`
- **API:** Calls LM Studio directly (no MCP server needed)
- **Reasoning modes:** `off`, `adaptive`, `adaptive_v2`, `adaptive_v3`, `dual_mode`, `smart`, `smart_events`, `quality`, `file`
- **System prompts:** `full`, `medium`, `minimal`, `workflow`, `prescriptive`, `reasoning`, `eml`
- **Three config modes:** `--optimized` (single), `--refined` (3 reps + stats), `--batch` (multi-task/multi-model)

## Bootstrap MCP Server (optional integration)
- **Location:** `~/.opencode/mcp-server/index.js`
- **Transport:** stdio (MCP SDK v2)
- **15 tools** including get_session, navigate, pin_add, mcm_compress, etc.
- **Register in Command Code:** Use `/mcp` to add
- **Command:** `node C:\Users\midas\.opencode\mcp-server\index.js`
- **Guard:** Only activates for AGENT workspace (checks WORKSPACE_ROOT)

## Key Files
- `bootstrap/coordinates.py` — CoordinateStore (3132 lines, all SQLite operations)
- `bootstrap/session_start.py` — IRIS entry point (NBL generation, KYUDO health gate)
- `bootstrap/experiment.py` — EML experiment harness (self-contained, direct API calls)
- `bootstrap/eml_harness.py` — Core EML tree engine
- `bootstrap/mcm_eml_bridge.py` — JSON ↔ EML converter
- `bootstrap/eml_evolution_engine.py` — Dynamic leaf type evolution
- `bootstrap/reasoning/` — ReasoningEngine with 5 injection modules
- `bootstrap/mcm_protocol/behavior_primitives.json` — Single source of truth for behavior config
- `SESSION_PHEROMONE_PHASE3.md` — Latest session documentation

## EML Roadmap Status
- ✅ Phase 1: Pattern Detection & Guidance
- ✅ Phase 2: DB Persistence (experiment_runs.eml_tree column)
- ✅ Phase 3: Pheromone Routing (turn-by-turn nudges + post-run trail updates)
- 🔄 Phase 4: Gradient Optimization (EMLSymbolicRegressor stub, needs training loop)

## Experiment Results Snapshot (2026-05-05)
- **Simple tasks (E, I, S):** 28/30 completion (93%), avg 9.1 turns, 48K tokens
- **Refactors (T, V):** 1/4 completion (25%), avg 13.5 turns, 83K tokens

## Working Directory
- `bootstrap/target_small.py`, `target_medium.py`, `target_large.py` — test targets
- ALWAYS use `_reset_target_file()` before experiment runs to ensure clean baselines
- HEAD commit `01f941f` has clean baselines (`git checkout HEAD -- target_*.py`)
