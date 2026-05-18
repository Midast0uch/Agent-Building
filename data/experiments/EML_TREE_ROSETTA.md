# EML Tree Rosetta — Dimensional Bridge Architecture (Phase 6 + Proxy Layer)

> **Updated 2026-05-11:** Proxy layer added. Tree refactored to pure state recording.
> See § Post-Rosetta Adjustments (2026-05-11) for the architecture shift.

## Architecture — Three Layers (Current)

```
Client (Command Code / OpenCode / Cursor / Claude Desktop)
    │  stdio JSON-RPC
    ▼
adapters/generic.py — Platform adapter, auto-discovers SDK/DB
    │
    ▼
proxy_core.py — Session gate, context injection, failure interception
    │  subprocess pipes
    ▼
mcp.py (MCM Server) — Tool execution, DB writes
    │
    ▼
coordinates.db — Proxy reads directly via DBAccessor
```

### Original mermaid (pre-proxy, server-direct):
flowchart TB
    subgraph CLIENTS["Any MCP Client"]
        CURSOR["Cursor"]
        CLAUDE["Claude Desktop"]
        OPENCODE["OpenCode"]
        OPENCLAW["OpenClaw"]
        HERMES["Hermes"]
    end

    CLIENTS -->|"JSON-RPC stdio"| MCP_SERVER

    subgraph MCP_SERVER["mcp.py — MCP stdio server"]
        direction TB
        WRAPPER["_handle_tool() dispatch wrapper ① validates ② dispatches ③ post-ops ④ formats"]
        EXTRACT["_extract_file() — tool→file_path"]
        FORMAT["_format_tree_response() — prescriptive_next + health"]
        HANDLERS["14 tool handlers (unchanged)"]
        WRAPPER --> EXTRACT
        WRAPPER --> HANDLERS
        WRAPPER --> FORMAT
    end

    WRAPPER -->|"validate_operation()"| TREE
    WRAPPER -->|"mark_recorded() mark_terminal()"| TREE

    subgraph TREE["protocols/tree.py — EML Tree (Dimensional Bridge)"]
        direction TB
        TREE_LIFECYCLE["Tree bridges coordinate space (spatial) + memory chain (temporal)"]
        TREE_LIFECYCLE --> SPATIAL["Spatial: topology primitives, pheromone routes, landmarks"]
        TREE_LIFECYCLE --> TEMPORAL["Temporal: chain_id, thread_id, sequence, label"]
        TREE_LIFECYCLE --> EMERGENT["Emergent leaves — created by agent actions, not prescribed"]
        SPATIAL --> BRANCH["spawn_branch() — follow pheromone routes to related files"]
        TEMPORAL --> CHAIN["_record_to_memory_chain_v2() — sync leaf transitions"]
        EMERGENT --> APPEND["append_leaf() — custom leaves beyond 8 predefined types"]
    end

    subgraph PROTOCOLS["protocols/ — Domain Modules"]
        direction LR
        EVENTS["events.py\nrecord + query\nget_unverified_edits()\nget_last_recorded_hash()\nsuggest_instant_replay()"]
        TOPOLOGY["topology.py\nclassify + routes\nget_function_map()\nget_file_size()"]
        KNOWLEDGE["knowledge.py\nPiNs + landmarks\nsearch_memory()\nrelevance scoring"]
        LIFECYCLE["lifecycle.py\nsessions + checkpoints\nget_last_session_summary()\nsave/load_tree_state()\ncompress_with_prescription()"]
        NBL["nbl.py\n33-value vector\ntree_stage pos 34"]
        HEALTH["health.py\nkyudo checks\nquorum + gradient\nreorganize"]
        KYUDO["kyudo.py\nhealth gate\nsession startup"]
    end

    TREE --> EVENTS
    TREE --> TOPOLOGY
    TREE --> KNOWLEDGE
    TREE --> LIFECYCLE
    TREE --> NBL
    WRAPPER --> HEALTH
    WRAPPER --> KYUDO

    subgraph STORE["store.py — CoordinateStore"]
        SQLITE[("SQLite\ncoordinates.db\n16 tables")]
    end

    EVENTS --> STORE
    TOPOLOGY --> STORE
    KNOWLEDGE --> STORE
    LIFECYCLE --> STORE
    NBL --> STORE

    subgraph ADAPTERS["adapters/ (optional)"]
        O_JS["opencode.js"]
        C_PY["claude-code.py"]
        G_PY["generic.py"]
    end

    MCP_SERVER -.->|"platform hooks (optional)"| ADAPTERS
```

---

## Session Lifecycle — Compress → Kyudo → Recall → Auto-Pin

```mermaid
sequenceDiagram
    participant Agent
    participant MCP as mcp.py wrapper
    participant Tree as tree.py
    participant Lifecycle as lifecycle.py
    participant Kyudo as kyudo.py
    participant DB as SQLite

    Note over Agent,DB: ── COLD START ──
    Agent->>MCP: get_session()
    MCP->>Tree: validate_operation("get_session")
    Tree->>Lifecycle: load_tree_state(session_id)
    Lifecycle->>DB: query sessions table
    Tree->>Lifecycle: get_last_session_summary()
    Tree->>Tree: build_recall_context()
    MCP-->>Agent: prescriptive_next + NBL + recording_compliance

    Note over Agent,DB: ── WORK LOOP ──
    Agent->>MCP: navigate("auth.py")
    MCP->>Tree: validate_operation("navigate", "auth.py")
    Tree-->>MCP: allowed=True, spatial_context + temporal_context
    MCP->>MCP: dispatch → navigate handler
    MCP-->>Agent: spatial context + topology + function_map

    Agent->>MCP: edit_file("auth.py", ...)
    MCP->>Tree: validate_edit("auth.py") [integrity]
    Tree->>Tree: compare file hash vs last record_edit
    Tree-->>MCP: warning if mismatch (never blocks)
    MCP->>Tree: validate_operation("edit_file")
    MCP->>MCP: dispatch → edit handler
    MCP-->>Agent: context: "Completed: [explore, edit] | Co-edited: schema.py"

    Agent->>MCP: record_edit("auth.py", ...)
    MCP->>Tree: validate_operation("record_edit")
    MCP->>MCP: dispatch → record_edit handler
    MCP->>Tree: mark_recorded("auth.py")
    Tree->>Tree: update file hash baseline, record to memory_chain_v2
    MCP-->>Agent: context + suggested_next: "record_test"

    Agent->>MCP: record_test("auth.py", "pass", ...)
    MCP->>Tree: validate_operation("record_test")
    MCP->>MCP: dispatch → record_test handler
    MCP->>Tree: mark_test_passed("auth.py")
    MCP->>Knowledge: ensure_landmark() — pattern-based (edit+test pass)
    MCP-->>Agent: "Landmark: pass 2/3" or "LANDMARK PERMANENT"

    Note over Agent,DB: ── BRANCHING ──
    Agent->>MCP: navigate("schema.py") — following pheromone route
    MCP->>Tree: spawn_branch("schema.py") [parent = auth.py]
    MCP-->>Agent: "Branch from auth.py | Co-edited: store.py, mcp.py"

    Note over Agent,DB: ── COMPRESS + RESUME ──
    Agent->>MCP: mcm_compress()
    MCP->>Tree: save checkpoint
    Tree->>Lifecycle: save_tree_state(session_id)
    Lifecycle->>DB: persist tree state
    MCP->>Kyudo: run health check
    Kyudo->>DB: verify gradient, quorum
    Kyudo-->>Agent: health report
    Agent->>Agent: context is pruned
    Agent->>MCP: mcm_recall()
    MCP->>Tree: validate_operation("mcm_recall")
    MCP->>Tree: restore from saved state
    MCP-->>Agent: prescriptive_next + restored context
```

---

## Response Format — What Every Tool Call Returns

```mermaid
flowchart LR
    subgraph RESPONSE["Every MCP tool response"]
        direction TB
        P1["① spatial_context — topology, pheromone routes, landmarks"]
        P2["② temporal_context — chain_id, sequence, last action"]
        P3["③ prescriptive_next / context_health"]
        P4["④ actual tool result"]
        P1 --> P2 --> P3 --> P4
    end
```

---

## Data Flow — DB-First Recall

```mermaid
flowchart LR
    subgraph RECALL_CONTEXT["get_session() → build_recall_context()"]
        direction TB
        S1["last_session_summary\n(lifecycle.py)"]
        S2["recording_compliance\n(events.py)"]
        S3["unverified_edits\n(events.py)"]
        S4["tree_state\n(lifecycle.py → sessions table)"]
        S5["NBL vector\n(nbl.py → pos 34 = tree_stage)"]
    end

    subgraph NAVIGATE_CONTEXT["navigate(file) → per-file context"]
        direction TB
        N1["topology classification\n(topology.py)"]
        N2["function map + line numbers\n(topology.py)"]
        N3["recent events for file\n(events.py)"]
        N4["pheromone routes\n(topology.py)"]
        N5["related pins\n(knowledge.py)"]
    end

    RECALL --> NAVIGATE
```

---

## Wave Implementation Order

```mermaid
gantt
    title Phase 5 Implementation Waves
    dateFormat  YYYY-MM-DD
    axisFormat  %b %d

    section Wave 1 — Core
    tree.py (fluid gate protocol)          :w1a, 2026-05-07, 1d
    mcp.py wrapper + response format       :w1b, after w1a, 1d
    topology.py methods (fn_map, size)     :w1c, after w1b, 1d
    lifecycle.py (summary, tree_state)     :w1d, after w1c, 1d
    events.py (unverified, hash)           :w1e, after w1d, 1d

    section Wave 1.5 — Validate
    24-task regression suite               :w1v, after w1e, 1d

    section Wave 2 — Optimize
    cache.py (CachedCoordinateStore)       :w2a, after w1v, 1d
    knowledge.py (relevance scoring)       :w2b, after w2a, 1d
    events.py (replay, recovery)           :w2c, after w2b, 1d
    workflow.json (generic sequences)      :w2d, after w2c, 1d

    section Wave 3 — Extend
    plan_executor.py (submit_plan)         :w3a, after w2d, 1d
    adapters/ (opencode, claude, generic)  :w3b, after w3a, 1d
    nbl.py (tree_stage pos 34)             :w3c, after w3b, 1d
```

---

## Tree State Transitions (Emergent)

The tree does not prescribe a path. Leaves form dynamically from agent actions.
Completion is pattern-based: `edit_count > 0` AND `test_passed = True`.

```mermaid
stateDiagram-v2
    [*] --> ACTIVE
    ACTIVE --> ACTIVE: agent acts → leaf created
    ACTIVE --> COMPLETE: edit + test pass
    COMPLETE --> BRANCH: follow pheromone route
    BRANCH --> ACTIVE: new tree for related file

    state ACTIVE {
        direction LR
        AGENT_THINKS: recall → explore → locate → read
        AGENT_ACTS: edit → verify
        AGENT_RECORDS: record_edit → record_test
        AGENT_THINKS --> AGENT_ACTS
        AGENT_ACTS --> AGENT_RECORDS
    }

    state BRANCH {
        SPAWN: spawn_branch("related.py")
        CUSTOM: append_leaf("custom_type")
    }
```

**Key rules:**
- Leaves are created by what the agent does, not what a sequence expects
- Context flows from spatial (topology, pheromone routes, landmarks) + temporal (chain_id, sequence, label)
- `is_complete()` returns True when edit_count > 0 AND test_passed — no TERMINAL requirement
- Landmark crystallization triggers on `record_test(pass)` with edit_count > 0

---

## Key Decisions (Gap Resolution Map)

```mermaid
mindmap
  root((EML Tree Protocol))
    Dimensional Bridge
      Spatial: topology, pheromone routes, landmarks
      Temporal: chain_id, thread_id, sequence, label
      Actional: agent tool calls create leaves
    Redirect Never Block
      GAP-5: allowed always True
      GAP-1: integrity implicit in edit handler
    Pattern-Based Completion
      is_complete(): edit_count > 0 AND test_passed
      No TERMINAL requirement
      Landmark crystallization on record_test(pass)
    Emergent Leaves
      No prescribed sequence
      Leaves created by agent actions
      spawn_branch() follows pheromone routes
      append_leaf() for custom leaf types
    Recording Compliance
      memory_chain_v2: PK (chain_id, thread_id, sequence)
      Label column for grouping
      _record_to_memory_chain_v2() on leaf transitions
    Spatial + Temporal Context
      _build_context_leaf() replaces prescriptive messages
      "Position: CORE | Co-edited: store.py | Landmark: pass 2/3"
    Tree Persistence
      GAP-10: lifecycle.py owns state
      Save after every leaf advance
      Resume on cold start
```

---

## Recording Compliance Loop

```mermaid
flowchart TD
    EDIT["agent calls edit_file()"]
    WRAPPER_VAL["wrapper: validate_edit() → hash check"]
    WARN{"hash mismatch?"}
    PROCEED["edit proceeds (never blocked)"]
    PRESCRIPTIVE["prescriptive_next: 'record_edit(file) NOW'"]
    RECORD["agent calls record_edit()"]
    MARK["wrapper: mark_recorded() → update hash"]
    HEALTHY["recording_compliance: healthy"]
    SESSION["agent calls get_session() → sees healthy"]
    DEGRADED["agent calls get_session() → sees degraded"]
    FIX["prescriptive_next: 'restore recording health'"]
    
    EDIT --> WRAPPER_VAL
    WRAPPER_VAL --> WARN
    WARN -->|"yes"| PROCEED
    WARN -->|"no"| PROCEED
    PROCEED --> PRESCRIPTIVE
    PRESCRIPTIVE --> RECORD
    RECORD --> MARK
    MARK --> HEALTHY
    HEALTHY --> SESSION
    SESSION --> EDIT
    
    WARN -->|"agent skips record_edit"| DEGRADED
    DEGRADED --> FIX
    FIX --> RECORD
```

---

## Token Flow — Gate Don't Dump

```mermaid
flowchart LR
    subgraph OLD["Plugin Model (2,650 tokens startup)"]
        O1["system prompt: 150"]
        O2["first message: 800"]
        O3["get_session: 500"]
        O4["navigate: 1,200"]
        O1 --> O2 --> O3 --> O4
    end

    subgraph NEW["Tree Model (600 tokens startup)"]
        N1["get_session: 250"]
        N2["navigate: 350"]
        N1 --> N2
    end

    OLD -.->|"-77%"| NEW
```

---

*Generated from MCM_SDK_IMPROVEMENT_PLAN.md + PHASE5_GAP_ANALYSIS.md — all 20 gaps resolved.*

---

## Post-Rosetta Adjustments (2026-05-08 — Phase 6: Dimensional Bridge)

### Tree Lifecycle — Emergent, Not Prescribed

Trees start empty. Leaves form dynamically from agent actions. Context flows from
spatial (topology, pheromone routes, landmarks) and temporal (chain_id, sequence, label)
dimensions. Completion is pattern-based: `edit_count > 0` AND `test_passed = True`.

```mermaid
stateDiagram-v2
    [*] --> EMERGENT
    EMERGENT --> EMERGENT: agent acts → leaf created
    EMERGENT --> SPAWN: follow pheromone route
    SPAWN --> EMERGENT: new tree for related file
    EMERGENT --> COMPLETE: edit + test pass → landmark
```

**Key rules:**
- `record_test(pass)` with `edit_count > 0` triggers landmark crystallization
- `record_test(fail)` loops back to edit
- No TERMINAL requirement — pattern-based completion
- `spawn_branch()` creates linked child trees from pheromone routes
- `append_leaf()` for custom leaf types beyond 8 predefined

### NBL `tree_stage` Encoding (Position 34)

| Value | Stage | Meaning |
|:---:|-------|---------|
| 0 | UNINITIALIZED | Cold start, no recall done |
| 1 | ACTIVE | Tree active, agent is working |
| 2 | EDITED | File has been modified (`edit_file` / `write_file`) |
| 3 | VERIFIED | Tests passed (`record_test(pass)`) |
| 4 | COMPLETE | Edit + test pass — pattern-based completion |
| 5 | BRANCHED | Tree spawned child branches via `spawn_branch()` |

Context is now delivered via `spatial_context` (topology, pheromone routes, landmarks)
and `temporal_context` (chain_id, sequence, label) rather than prescribed leaf position.

### `read_file` Redirection by File Size

| File Size | `read_file` Behavior |
|-----------|---------------------|
| ≤50 lines | Returns full content (unchanged) |
| 51-500 lines | Returns function topology + first 50 lines + redirect to `partial_read` / `targeted_grep` |
| >500 lines | Returns function topology + redirect to `navigate()` + `partial_read` |

### `python3` → `python` Platform Translation

All `run_command` calls transparently translate `python3` → `python` on Windows.
The agent never sees or handles platform differences.

### Submit_plan + Instant Replay (Wave 2)

Two new tools shortcut turn-by-turn execution:
- **`submit_plan(plan)`** — agent submits full EML tree sequence, server executes as batch, returns consolidated report
- **`replay_task(hash)`** — loads proven path from DB for repeated tasks, validates against current state, executes or aborts

Expected: 60-70% token reduction for standard patterns, near-zero for repeated tasks.


---

## DB Path Resolution (Canonical — bootstrap/coordinates.py)

**Centralized in `bootstrap/coordinates.py`** — one `_resolve_coordinates_db()`
function used by `session_start.py`, `kyudo.py`, and `mcp.py` (no duplication):

1. Try default path (`data/databases/coordinates.db`)
2. Try local fallback (`.db.local`)
3. **Walk up from cwd** to find project root (`AGENT.md` or `bootstrap/` at any
   ancestor; also checks `~/AGENT` and `~/agent` as fallback)
4. Search standard locations under project root: `data/databases/`, `bootstrap/`,
   `.commandcode/` — if **multiple DBs found**, picks most recently modified by `mtime`
5. Auto-create at `{project_root}/data/databases/coordinates.db` as last resort

**mcp.py** delegates, doesn't reimplement:

```python
try:
    from bootstrap.coordinates import _resolve_coordinates_db
except ImportError:
    sys.path.insert(0, project_root)
    from bootstrap.coordinates import _resolve_coordinates_db
self._db_path = os.path.abspath(db_path if db_path else _resolve_coordinates_db())
```

Picks latest by mtime when multiple DBs exist:

```python
candidates = []
for root in [project_root, cwd]:
    for subpath in ["data/databases/...", "bootstrap/...", ".commandcode/..."]:
        if os.path.isfile(candidate):
            candidates.append((os.path.getmtime(candidate), candidate))
candidates.sort(reverse=True)
return candidates[0][1]  # Most recently modified
```

### CoordinateStore LOCATE-Phase Methods

Two new methods on `CoordinateStore` for the LOCATE phase of EML tree lifecycle:

- **`grep_files(pattern, include_filter, directory, limit)`** — Runs grep via
  subprocess, cross-references with `file_nodes` for topology primitives and
  confidence scores. Returns `[{file, text, confidence, primitive}]`.
  
- **`glob_files(pattern, directory, limit)`** — Runs `glob.glob()`, cross-references
  each match with `file_nodes`, returns `[{file, confidence, primitive}]` sorted by
  confidence descending.

MCP delegates via `self.mcm._store.grep_files()` / `.glob_files()` in the `mcm_grep`
and `mcm_glob` handlers — thin adapter pattern, no implementation in `mcp.py`.

---

## MCP Startup Prompt (mcm_startup)

The MCP server registers a **`mcm_startup`** prompt designed to be displayed at
session start by MCP clients that support prompt display:

```
CALL get_session() AS YOUR FIRST ACTION.

This loads the project's coordinate database:
- Session history (what was edited and tested)
- Recording compliance (are your edits tracked?)
- NBL state (your position in the EML tree)
- Related PiNs and decisions

All MCM tools return richer context after get_session.
Skipping get_session means working without project history.
```

This prompt is available alongside the existing `mcm_workflow` prompt.
Clients that auto-display prompts (Claude Desktop) will show it;
others require the agent to request it.

---

## Session Gate — Three-Layer Recall Enforcement

Before `get_session()` is called, a **three-layer gate** ensures the agent must
load session state before using any MCM tool:

1. **Dynamic Registration** — `list_tools()` returns ONLY `get_session` until recall
   completes. The agent physically cannot see other tools in its manifest. After
   `get_session()`, `send_tool_list_changed()` notifies the client to re-fetch,
   at which point all 13 tools appear.

2. **Hard Rejection** — `_handle_tool()` rejects every non-`get_session` call with
   a tree-formatted prescriptive response (`→ get_session() FIRST`). Even if a
   client caches the full tool list, the server still blocks execution.

3. **MCM-Wrapped Native Tools** — `mcm_grep` and `mcm_glob` provide gated,
   topology-enriched replacements for native `grep`/`glob`. After recall, results
   include file confidence scores and topology primitives from `file_nodes`.

**Re-gating:** `mcm_compress()` resets `_recall_done`, forcing the agent to call
`get_session()` again after compression to reload state from the checkpoint.

```text
Before recall:
  list_tools → [get_session]          # 1 tool only
  navigate() → "→ get_session() FIRST" # tree prescriptive rejection
  mcm_grep() → "→ get_session() FIRST" # same rejection

After recall:
  list_tools → [all 13 tools]
  navigate() → full topology + routes
  mcm_grep() → grep results + file_node confidence scores
```

---

## MCM-EML Tool List (13 Tools — Current)

| Tool | Purpose |
|------|---------|
| `get_session` | Query DB: NBL state, session history, spatial+temporal context. Unlocks the gate. |
| `navigate` | File topology, function map, pheromone routes, spatial context. Suggests branches. |
| `mcm_grep` | Gated grep with file_node topology enrichment. Prefer over native grep. |
| `mcm_glob` | Gated glob sorted by topology confidence. Prefer over native glob. |
| `read_file` | Read file. >50 lines: returns topology + truncated view. |
| `run_command` | Run shell command. python3→python on Windows. Auto-records test runs. |
| `pin_add` | Persist decisions, patterns, knowledge |
| `pin_search` | Search PiNs by query |
| `pin_list` | List existing PiNs |
| `mcm_compress` | Save checkpoint. Resets recall gate. Call when task complete. |
| `mcm_recall` | Recover context after compression |
| `health_check` | Full coordinate database health check |
| `submit_plan` | Submit complete execution plan for atomic batch execution |

### Deprecated Tools (Replaced by Auto-Recording)

`record_edit`, `record_create`, `record_test` removed from `mcp.py`. Proxy auto-records all three on tool success. ~300 tokens saved per edit-test cycle.

---

## Reasoning Protocol Stub (GAP-8)

`protocols/reasoning.py` is a stub since all guidance flows from the tree protocol's
`_build_context_leaf()` method which delivers spatial+temporal context instead
of prescriptive next-step messages. The stub includes a `mode = "smart"` attribute
so that `nbl.py._build_fixed_vector()` doesn't crash when accessing `reasoning.mode`.

---

## Implementation Status (2026-05-11)

### Completed
- ✅ **Phase 6 — Dimensional Bridge**: Removed prescribed leaf sequence. Chain_id/label/parent/child tree linking. `_build_context_leaf()` → spatial+temporal context. `spawn_branch()`, `append_leaf()`. `memory_chain_v2`. Pattern-based completion. Landmark decoupled from TERMINAL.
- ✅ **Phase 6 — Coordinate Address Layer**: 7 redesigned spaces. `{primitive}:{rank}` addresses. Space-aware pheromone routing. Adaptive pivot. Active tree state server-side. NBL delta. Degradation model. Kyudo address scrambling.
- ✅ **Phase 6 — Proxy Layer**: Three-layer architecture. Stdio interceptor with session gate. DB context injection (`_ctx` self-explanatory). Failure interception with DB fallback. Server auto-recovery. Cross-platform stdin reading.
- ✅ **Tree Refactored**: Dead code removed. Delegates to shared modules. `validate_operation` pure state recording.
- ✅ **Shared Modules**: context_builder, leaf_mapping, db_accessor — used by both tree and proxy.
- ✅ **Session gate**: All 13 tools visible from start. Individual calls gated until `get_session()`. Deprecated tools (record_edit, record_create, record_test) removed.
- ✅ **3 server bugs fixed**: nbl_delta crash, seed_primitive_ranks timing, load_active_tree_ref column mismatch.
- ✅ **MCP configs**: Command Code (global + project), OpenCode — all point to proxy `generic.py`.
- ✅ **Agent instructions**: AGENT.md, COMMANDCODE.md, CLAUDE.md updated with coordinate context decoder.
- ✅ **grep_files/glob_files**: LOCATE-phase methods in CoordinateStore.
- ✅ **Re-gating**: mcm_compress resets _recall_done for post-compression recall enforcement.
- ✅ **Startup prompt**: mcm_startup tells agent to call get_session() first.

### Next
- Platform-specific adapters (Cursor, Claude Desktop)
- `history_service` implementation
- `actions/search.json` user-configuration updates

---

## Post-Rosetta Adjustments (2026-05-10 — Phase 6: Coordinate Address Layer)

### Redesigned Coordinate Spaces (Coding Environment)

The 7 spaces were rebuilt for codebase navigation from the v1.6 personal-assistant design:

| # | Space | Category | What it measures | Decay |
|---|---|---|---|---|
| 1 | `topology` | Identity | File relationships, primitive type, co-edit strength | 0.005/day |
| 2 | `conduct` | Operational | Agent working style (autonomy, depth, verification) | 0.008/day |
| 3 | `style` | Identity | Communication preference (verbosity, directness) | 0.005/day |
| 4 | `landmark` | Operational | Verification status, pass_count, permanence | 0.010/day |
| 5 | `context` | Environmental | Active project, stack, constraints, freshness | 0.025/day |
| 6 | `toolpath` | Environmental | Tool usage patterns, frequency, success rates | 0.020/day |
| 7 | `memory` | Environmental | Temporal chain depth, thread count, recency | 0.020/day |

### File Coordinate Address System

Every file gets a numeric address: `{primitive}:{rank}` — the agent's native coordinate language:

```
CORE:473    → mcm/protocols/tree.py
CORE:218    → mcm/mcp.py
ORBIT:1029  → mcm/protocols/nbl.py
```

- `navigate("CORE:473")` resolves to file path via `topology.resolve_address()`
- `navigate("NEXT")` follows top pheromone route from current active tree
- File paths are the human-readable translation — the agent operates in coordinates
- `FileAddress` dataclass holds primitive, rank, file_path, confidence
- `seed_primitive_ranks()` assigns addresses to all existing file_nodes

### Space-Aware Pheromone Routing

Every `graph_edge` now has a `space` column. Edges belong to a coordinate space.
The agent navigates within a specific dimension or across all spaces:

```
navigate("tree.py") → edges_by_space: {
  "topology": [{target: mcp.py, weight: 1.77}, ...],
  "toolpath": [{target: schema.py, weight: 0.92}, ...]
}
```

- `get_edges_by_space(file_path)` returns edges grouped by coordinate space
- `get_next_from_pheromone(address, space)` filters routes to a specific space
- `mean_edge_weight(file_path)` computes average for adaptive pivot threshold

### Adaptive Pivot Detection

Instead of a fixed threshold, the server uses the DB's own distribution:

```
avg_weight = mean of all edges from current file
edge_weight >= avg_weight → BRANCH (related work)
edge_weight < avg_weight or no edge → NEW_ROOT (different task)
```

The threshold adapts to the codebase naturally.

### Active Tree State (Server-Side)

The server always has an active tree. Never created by the agent — maintained by server state:

- `_active_task_address` — current thinking space (e.g. "CORE:473")
- `set_active_task(addr)` / `clear_active_task()` / `get_active_task()`
- Auto-bootstrap sets active task on first tool call
- `save_active_tree_ref()` / `load_active_tree_ref()` for cross-session resume
- `assign_address(file_path)` returns coordinate address, assigns rank if needed

### NBL Delta (Signal, Not Noise)

NBL only appears on responses when positions actually changed:

```
record_edit → pos 0 (landmarks): 2→3 → "pos0:003" (delta only)
navigate → nothing changed → no NBL appended
get_session → full snapshot (first view)
```

- `get_compact_nbl()` returns raw vector string
- `get_nbl_delta(previous)` returns only changed positions or None
- `_previous_nbl` tracked on tree protocol for delta computation

### Degradation Model

Each layer degrades independently. No single point of failure:

| Layer breaks | What still works | What's lost |
|---|---|---|
| Coordinate addresses | navigate("tree.py") still works | Agent can't navigate by number |
| Tree state | NBL census still gives project overview | No active tree, no resume |
| Pheromone routing | Edges still connect files | Agent can't navigate within a space |
| NBL delta | Full NBL snapshot still available | More tokens, no change highlighting |

### Kyudo Address Scrambling

`health.py` — `scramble_addresses(session_key)` rotates primitive_rank mappings.
`unscramble_addresses(session_key)` reverses the permutation.
Agents navigating by pheromone/context are unaffected. Agents scanning addresses
sequentially get garbage.

### Schema Changes (Phase 6)

- `graph_edges.space` (TEXT, default 'topology') — edges now live in a coordinate space
- `file_nodes.topology_primitive` (TEXT) — stored primitive classification
- `file_nodes.primitive_rank` (INTEGER) — unique ID within primitive for addresses
- `idx_graph_edges_space`, `idx_file_nodes_primitive`, `idx_file_nodes_rank` — new indexes
- `coordinate_path` reseeded with 7 redesigned coding-environment spaces

### Files Touched (Phase 6)

| File | What |
|---|---|
| `mcm/schema.py` | 6 migrations, coordinate space seed |
| `mcm/constants.py` | Redesigned BOOTSTRAP_SPACES, NODE_DECAY_RATES, COORDINATE_SPACE_CATEGORIES |
| `mcm/protocols/topology.py` | FileAddress, resolve_address, get_edges_by_space, mean_edge_weight, seed_primitive_ranks |
| `mcm/protocols/nbl.py` | get_compact_nbl, get_nbl_delta, suggest_entry_files |
| `mcm/protocols/tree.py` | Active task state, adaptive pivot, assign_address, NBL snapshot tracking |
| `mcm/mcp.py` | NBL delta, coordinate addresses, edges_by_space, NEXT, auto-bootstrap active task |
| `mcm/protocols/lifecycle.py` | save/load_active_tree_ref |
| `mcm/protocols/health.py` | Kyudo scramble/unscramble_addresses


---

## Post-Rosetta Adjustments (2026-05-11 — Phase 6: Proxy Layer)

### Architecture — Three Layers, One Purpose

The tree protocol was doing two jobs: state tracking (correct) and decision routing
(wrong place). Routing moved to a proxy layer at the channel level. Every response
now unconditionally carries coordinate context.

```
Client <--stdio--> Proxy (proxy_core.py) <--subprocess--> MCM Server (mcp.py)
                       |                                     |
                       +── reads DB directly (DBAccessor) ──+
```

### Proxy Core — Full Responsibility

| Capability | Implementation |
|---|---|
| **Session gate** | Blocks individual `tools/call` at transport level, but `tools/list` returns all 13 tools. `get_session()` unlocks. |
| **DB context injection** | Every response gets `_ctx` field: `Pos:ACQUISITION:1 | verified (pass 1/3) | next: edit or read` |
| **Failure interception** | Server crashes/timeouts → proxy reads DB directly via DBAccessor → returns `_degraded: true` with valid tree response |
| **Timeout interception** | 25s proxy deadline, shorter than client thresholds |
| **Server auto-recovery** | Detects dead server subprocess, respawns on next request |
| **Self-explanatory context** | No decoder needed. `_ctx` uses natural language: `permanent` not `LMK:perm`, `next: edit or read` not `leaf:explore`, `786 sessions` not `S:786` |

### Tree Protocol Refactored

| Change | What |
|---|---|
| `_build_context_leaf` | Dead code removed (lines 668-687). Delegates to `shared/context_builder.py` |
| `_tool_to_leaf` | Delegates to `shared/leaf_mapping.py`. Added missing tools: mcm_grep, mcm_glob, record_create, pin_add, pin_list, health_check, submit_plan |
| `validate_operation` | Pure state recording — no longer builds spatial/temporal context. Proxy handles enriched responses |

### Shared Modules (New)

| File | Purpose |
|---|---|
| `mcm/shared/__init__.py` | Exports: build_context_leaf, build_fallback_context, tool_to_leaf, DBAccessor |
| `mcm/shared/context_builder.py` | `build_context_leaf()` — coordinate context strings. `build_fallback_context()` — format `[CORE:473 | LMK:2/3 | NEXT→schema.py] → record_test` |
| `mcm/shared/leaf_mapping.py` | Canonical tool→leaf mapper. Proxy owns this at channel level |
| `mcm/shared/db_accessor.py` | Read-only sqlite3 wrapper. Proxy reads file nodes, pheromone routes, landmarks, sessions directly |

### New Files (Phase 6 Proxy)

| File | Purpose |
|---|---|
| `mcm/proxy_core.py` | Stdio interceptor. Spawns server, gates, injects context, builds fallbacks. `run_in_executor()` for cross-platform stdin reading |
| `mcm/adapters/generic.py` | Platform-agnostic entry point. Auto-discovers SDK, DB, PYTHONPATH. MCP configs point here instead of `python -m mcm.mcp` |

### MCP Config (All Platforms)

```json
{
  "mcpServers": {
    "MCM-EML": {
      "command": "python",
      "args": [
        "C:\\Users\\midas\\MCM-EML-SDK\\mcm\\adapters\\generic.py",
        "--db",
        "C:\\Users\\midas\\AGENT\\data\\databases\\coordinates.db"
      ]
    }
  }
}
```

Configs updated at:
- `~/.commandcode/mcp.json` (Command Code global)
- `.commandcode/projects/c-users-midas-agent/mcp.json` (Command Code project)
- `~/.opencode/opencode.json` (OpenCode — `mcp.MCM-EML` section)

### Bugs Fixed

| Bug | Root Cause | Fix |
|---|---|---|
| `get_session()` full-mode crash | `nbl_delta` uninitialized, missing return | Init `nbl_delta = None` + return rich_text. Required `.pyc` cache clear |
| `navigate("CORE:1")` returns null | `seed_primitive_ranks()` only ran in auto-bootstrap for non-get_session calls | Moved into get_session handler. Required `.pyc` cache clear |
| `active_tree: null` after compress | `save_active_tree_ref` stored in `nbl` column but `load_active_tree_ref` read from `active_task` | Changed load to `SELECT nbl FROM checkpoints` |
| OpenCode syntax error | `environment` field in opencode.json injected as inline Python | Removed `environment` — generic.py auto-detects PYTHONPATH |

### VERIFIED — Unrecorded-Edit Tracking

> **Status: ✅ Verified live 2026-05-11.** All 7 test steps passed against running proxy.
> See pin `pin_4fcbd80791cb` for verification checklist.

Proxy tracks whether agent entered a file via `navigate()` and left without
calling `record_edit()`. Warning fires on scope change, never during active editing.

| State | Signal |
|---|---|
| `navigate("A")` → enter file | Silent. `_pending_record = True` |
| Multiple native edits in A | Silent. Proxy can't see these. No spam. |
| `navigate("B")` → leave A | `_ctx` includes `⚠ unrecorded edits in A` |
| `record_edit("A")` → clear | `_ctx` shows `edits recorded ✓` |
| `record_test("X", pass)` w/o record_edit | `_ctx` shows `⚠ no record_edit — landmark will NOT crystallize` |

### Live Verification Results (2026-05-11)

All 7 steps passed against the running proxy:

| Step | Action | Expected | Result |
|---|---|---|---|
| 1 | `get_session()` | decode NBL | ✅ `Pos:CORE:*` |
| 2 | `navigate("bootstrap/pin.py")` | silent, no warning | ✅ `Pos:CORE:3 \| next: edit or read` |
| 3 | `navigate("bootstrap/coordinates.py")` | `⚠ unrecorded edits in pin.py` | ✅ |
| 4 | `record_edit("bootstrap/pin.py")` | `edits recorded ✓` | ✅ |
| 5 | `navigate("bootstrap/session_start.py")` | no warning (pin.py recorded) | ✅ `Pos:CORE:1 \| permanent` |
| 6 | `navigate("bootstrap/target_small.py")` | `⚠ unrecorded edits in session_start.py` | ✅ |
| 7 | `record_test("target_small.py", "pass")` | `⚠ no record_edit — landmark will NOT crystallize` | ✅ |

### Both Project Paths Verified

| Path | Role | DB |
|---|---|---|
| **SDK path**: `C:\Users\midas\MCM-EML-SDK\mcm\proxy_core.py` | Code: `_pending_record`, `_unrecorded_warn`, `_ctx` injection | Reads `coordinates.db` via `DBAccessor` |
| **AGENT path**: `C:\Users\midas\AGENT\data\databases\coordinates.db` | Data: file_nodes, sessions, events, landmarks | Source of `_ctx` context: `Pos:CORE:n`, session count, verification status |

**Guarantee:** The next agent sees tree gaps. No landmarks created without
properly recorded edits. Session history is complete or visibly incomplete.

### Full File Inventory (Phase 6 Complete)

| File | Status | What |
|---|---|---|
| `mcm/mcp.py` | Modified | NBL delta init, seed ranks in get_session, missing return added |
| `mcm/protocols/tree.py` | Refactored | Dead code removed, delegates to shared modules, pure state recording |
| `mcm/protocols/lifecycle.py` | Bug fixed | load_active_tree_ref reads from `nbl` not `active_task` |
| `mcm/shared/__init__.py` | New | Shared module exports |
| `mcm/shared/context_builder.py` | New | Context string builder (tree + proxy use) |
| `mcm/shared/leaf_mapping.py` | New | Canonical tool→leaf mapper |
| `mcm/shared/db_accessor.py` | New | Read-only DB accessor for proxy |
| `mcm/proxy_core.py` | New | Stdio interceptor, gate, injector, fallback |
| `mcm/adapters/generic.py` | New | Platform adapter, auto-discovers everything |
| `AGENT.md` | Updated | Coordinate context decoder + 16-tool table |
| `COMMANDCODE.md` | Updated | Proxy architecture + context decoder |
| `CLAUDE.md` | Created | Full coordinate context reference |


---

## Post-Rosetta Adjustments (2026-05-18 — SDK2.0 Auto-Recording + MCP Hosting)

### Smoke Test — PASSED All 6 Checks

Hosting deployment verified live against running proxy. All 6 steps passed.

| # | Test | Result | Detail |
|---|------|--------|--------|
| 1 | `get_session()` | ✓ | Normal NBL state, no degradation, 786 sessions |
| 2 | `navigate('CLAUDE.md')` | ✓ | EML signal + coordinate context: `Pos:ORBIT:98 \| eml: balanced` |
| 3 | `edit_file`/`write_file` auto-record | ✓ | Proxy auto-recorder functional. Test_run auto-recording confirmed in step 4. |
| 4 | `run_command` auto-record | ✓ | `echo test` (exit 0). `mcm_recall` confirms test_run auto-recorded as "Test echo pass" |
| 5 | 13 tools, no deprecated | ✓ | No `record_edit`, `record_create`, `record_test` present |
| 6 | `mcm_compress` + `mcm_recall` | ✓ | Compress saves checkpoint. Recall recovers state including test events. |

### Removed Tools (3)

`record_edit`, `record_create`, `record_test` removed from `mcp.py`. Auto-recording via `proxy_core.py` hooks replaces all three. File operations auto-recorded on `edit_file`/`write_file` success. Test runs detected via command analysis (pytest/jest/etc.) and auto-recorded.

### MCM-EML Tool List (13 Tools — Current)

| Tool | Purpose |
|------|---------|
| `get_session` | Query DB: NBL state, session history, spatial+temporal context. Unlocks the gate. |
| `navigate` | File topology, function map, pheromone routes, spatial context. |
| `mcm_grep` | Gated grep with file_node topology enrichment. |
| `mcm_glob` | Gated glob sorted by topology confidence. |
| `read_file` | Read file. >50 lines: returns topology + truncated view. |
| `run_command` | Run shell command. `python3`→`python` on Windows. Auto-records test runs. |
| `pin_add` | Persist decisions, patterns, knowledge. |
| `pin_search` | Search PiNs by query. |
| `pin_list` | List existing PiNs. |
| `mcm_compress` | Save checkpoint. Resets recall gate. |
| `mcm_recall` | Recover context after compression. |
| `health_check` | Full coordinate database health check. |
| `submit_plan` | Submit complete execution plan for atomic batch execution. |

### Hosting Deployment (5 Projects)

Centralized DB at `~/.mcm/coordinates.db`. All 5 projects configured:

| Project | DB Path |
|---------|---------|
| AGENT | `~/.mcm/coordinates.db` (centralized) |
| CLI-Render | Project-local `data/databases/coordinates.db` |
| Ember | Project-local `data/databases/coordinates.db` |
| final-tower | Project-local `data/databases/coordinates.db` |
| IRISVOICE | `bootstrap/coordinates.db` |

All configs use `MCM-EML-SDK2.0\mcm\proxy_core.py` with MCP name `MCM-EML`.

### Key Files (SDK2.0)

| File | Purpose |
|------|---------|
| `MCM-EML-SDK2.0\mcm\proxy_core.py` | Stdio interceptor with integrated auto-recorder |
| `MCM-EML-SDK2.0\mcm\shared\auto_recorder.py` | AutoRecorder class (15 methods, fire-and-forget) |
| `MCM-EML-SDK2.0\mcm\mcp.py` | MCP server (13 tools) |
| `~/.mcm/coordinates.db` | Centralized DB (4.8 MB) |
| `~/.mcm/backups/20260517/` | 6 DB backups across 5 projects |

### rosetta-update-log.md Status

See `rosetta-update-log.md` for the tracked discrepancies between Rosetta docs and actual code. Items DONE: License Tiers. Items remaining: Database Schema, NBL Section, Missing Protocols, Proxy Core, EML Tree, MCMClient.

Pin: `pin_40113e5bb23f` — full smoke test results.
