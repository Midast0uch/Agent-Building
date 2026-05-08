# EML Tree Rosetta — MCM SDK Phase 5 Architecture

```mermaid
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

    subgraph TREE["protocols/tree.py — EML Tree Protocol"]
        direction TB
        TREE_LIFECYCLE["Tree Lifecycle: init → validate → advance → persist"]
        TREE_LIFECYCLE --> RECALL["RECALL  🔍 get_session + pin_search"]
        TREE_LIFECYCLE --> EXPLORE["EXPLORE  📂 navigate"]
        TREE_LIFECYCLE --> LOCATE["LOCATE  🎯 targeted_grep"]
        TREE_LIFECYCLE --> READ["READ  📖 partial_read / read_file"]
        TREE_LIFECYCLE --> INTEGRITY["INTEGRITY 🔐 hash check (implicit)"]
        TREE_LIFECYCLE --> EDIT["EDIT  ✏️ edit_file / write_file"]
        TREE_LIFECYCLE --> VERIFY["VERIFY  ✅ run_command"]
        TREE_LIFECYCLE --> RECORD["RECORD  💾 record_edit + record_test"]
        TREE_LIFECYCLE --> TERMINAL["TERMINAL  🏁 tree complete"]
        RECALL --> EXPLORE
        EXPLORE --> LOCATE
        LOCATE --> READ
        READ --> INTEGRITY
        INTEGRITY --> EDIT
        EDIT --> VERIFY
        VERIFY --> RECORD
        RECORD --> TERMINAL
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
    Tree-->>MCP: allowed=True, prescriptive_next
    MCP->>MCP: dispatch → navigate handler
    MCP-->>Agent: prescriptive_next + topology + function_map

    Agent->>MCP: edit_file("auth.py", ...)
    MCP->>Tree: validate_edit("auth.py") [integrity]
    Tree->>Tree: compare file hash vs last record_edit
    Tree-->>MCP: warning if mismatch (never blocks)
    MCP->>Tree: validate_operation("edit_file")
    MCP->>MCP: dispatch → edit handler
    MCP-->>Agent: prescriptive_next: "record_edit('auth.py')"

    Agent->>MCP: record_edit("auth.py", ...)
    MCP->>Tree: validate_operation("record_edit")
    MCP->>MCP: dispatch → record_edit handler
    MCP->>Tree: mark_recorded("auth.py")
    Tree->>Tree: update file hash baseline
    MCP-->>Agent: prescriptive_next + suggested_next: "record_test"
    Agent->>MCP: record_test("auth.py", "pass", ...)
    MCP->>Tree: validate_operation("record_test")
    MCP->>MCP: dispatch → record_test handler
    MCP->>Tree: mark_terminal("auth.py")
    Tree->>Tree: LeafType.TERMINAL, tree complete
    MCP-->>Agent: prescriptive_next: "🌲 Tree COMPLETE"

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
        P1["① prescriptive_next  ← FIRST TEXT"]
        P2["② actual tool result"]
        P3["③ context_health: 55%"]
        P4["④ existing suggested_next (preserved)"]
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

## Tree State Transitions

```mermaid
stateDiagram-v2
    [*] --> THINK
    THINK --> THINK: recall → explore → locate → read
    THINK --> ACT: integrity (implicit)
    ACT --> ACT: edit
    ACT --> REFLECT: verify
    REFLECT --> REFLECT: verify (re-visit)
    REFLECT --> TERMINAL: record_edit + record_test(pass)

    state THINK {
        RECALL_STATE: recall — query DB for session history
        EXPLORE_STATE: explore — navigate for topology
        LOCATE_STATE: locate — targeted_grep for function
        READ_STATE: read — partial_read for insertion point
        [*] --> RECALL_STATE
        RECALL_STATE --> EXPLORE_STATE
        EXPLORE_STATE --> LOCATE_STATE
        LOCATE_STATE --> READ_STATE
    }

    state ACT {
        INTEGRITY_STATE: integrity — hash check (auto)
        EDIT_STATE: edit — make changes
        INTEGRITY_STATE --> EDIT_STATE
    }

    state REFLECT {
        VERIFY_STATE: verify — run tests
        RECORD_STATE: record — persist events
        VERIFY_STATE --> RECORD_STATE
    }
```

---

## Key Decisions (Gap Resolution Map)

```mermaid
mindmap
  root((EML Tree Protocol))
    Redirect Never Block
      GAP-5: allowed always True
      GAP-16: no escape hatch needed
      GAP-1: integrity implicit in edit handler
    Single Wrapper Architecture
      mcp.py: one _handle_tool() dispatch
      50+ integration points → 1
      Existing handlers unchanged
    Session-Scoped Recall
      GAP-6: session_id on TreePosition
      One recall = all file trees
      NBL encodes session-level state
    Task Type Is Output
      GAP-7: no task_type parameter
      Tree observes behavior via _tool_to_leaf()
      All trees start generic
    Adaptive Prescriptives
      GAP-8: delete reasoning.py
      Context health + visit counts
      Information asymmetry, not enforcement
    Recording Compliance
      Existing chain preserved
      recording_compliance in get_session()
      Terminal leaf requires record_test(pass)
    Tree Persistence
      GAP-10: lifecycle.py owns state
      Save after every leaf advance
      Resume on cold start
    Context Health
      GAP-11: session-level tracking
      turns_since_compress on protocol instance
      Agent-controlled pruning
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

## Post-Rosetta Adjustments (2026-05-07)

### Revised Tree Lifecycle with Re-Edit Paths

```mermaid
stateDiagram-v2
    [*] --> RECALL
    RECALL --> EXPLORE
    EXPLORE --> LOCATE
    LOCATE --> READ
    READ --> INTEGRITY
    INTEGRITY --> EDIT
    EDIT --> VERIFY
    VERIFY --> EDIT : test fails
    VERIFY --> RECORD : test passes
    RECORD --> EDIT : record_test(fail) or no record_edit
    RECORD --> TERMINAL : record_edit ✓ + record_test(pass)
    TERMINAL --> [*]
```

**Key rules:**
- `record_test(fail)` loops back to EDIT
- `record_test` without prior `record_edit` for same file → guidance, stays in RECORD
- Medium-file `read_file` (>50 lines) returns topology + truncated content, redirects to `partial_read`
- `submit_plan` and `replay_task` shortcut the entire lifecycle

### NBL `tree_stage` Encoding (Position 34)

| Value | Stage | Meaning |
|:---:|-------|---------|
| 0 | UNINITIALIZED | Cold start, no recall done |
| 1 | RECALL | `get_session()` called, session context loaded |
| 2 | EXPLORE | File navigated, topology known |
| 3 | LOCATE | Target function located via grep / partial read |
| 4 | READ | Insertion point read |
| 5 | EDIT | Changes made (`edit_file` / `write_file`) |
| 6 | VERIFY | Tests run |
| 7 | RECORD | `record_edit` + `record_test(pass)` complete; TERMINAL |

This allows the DB to query exact session position without decoding the full tree state.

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

## Database Path Resolution (2026-05-08)

### Resolution Priority Chain

```
MCM_DB_PATH env var → --db CLI arg → project discovery → fail loudly
```

The MCP server **never silently creates a new database**. If no database is found at any
resolved path, `_resolve_db_path()` raises `FileNotFoundError` with the searched paths.

```python
@staticmethod
def _resolve_db_path(db_path_arg: str = None) -> str:
    # 1. MCM_DB_PATH environment variable (strongest signal)
    env_path = os.environ.get("MCM_DB_PATH")
    if env_path and os.path.isfile(os.path.abspath(env_path)):
        return os.path.abspath(env_path)

    # 2. CLI --db argument (if explicitly provided, not default)
    if db_path_arg and db_path_arg != "coordinates.db":
        abs_arg = os.path.abspath(db_path_arg)
        if os.path.isfile(abs_arg):
            return abs_arg

    # 3. Project-relative discovery
    cwd = os.getcwd()
    for sp in [
        os.path.join(cwd, "data", "databases", "coordinates.db"),
        os.path.join(cwd, "..", "data", "databases", "coordinates.db"),
        os.path.join(cwd, ".commandcode", "coordinates.db"),
    ]:
        if os.path.isfile(os.path.abspath(sp)):
            return os.path.abspath(sp)

    # 4. Check if provided/default path exists directly
    if db_path_arg and os.path.isfile(os.path.abspath(db_path_arg)):
        return os.path.abspath(db_path_arg)

    # 5. No database found — fail loudly
    raise FileNotFoundError(
        "No MCM database found.\n"
        f"  MCM_DB_PATH env: {'set but not found' if env_path else 'not set'}\n"
        f"  --db arg: {db_path_arg or 'default (not found)'}\n"
        f"  Searched: {[os.path.abspath(p) for p in search]}\n\n"
        "Set MCM_DB_PATH to your coordinates.db path, or use --db <path>."
    )
```

### Store-Level Guard

`CoordinateStore.__init__()` accepts `create_if_missing=False` (default) in MCP mode.
If the database file doesn't exist, it raises `FileNotFoundError` **before** any
directory creation or schema initialization.

### Bootstrap DB Path Fixes

Both `bootstrap/coordinates.py` (`_resolve_coordinates_db()`) and
`bootstrap/session_start.py` (top-level DATABASE_PATH resolution) now fail loudly
when the primary database is unreachable and no `.local` fallback exists — instead of
silently creating a new empty database at the unreachable path.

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

## MCM-EML Tool List (14 Tools)

| Tool | Leaf | Purpose |
|------|------|---------|
| `get_session` | RECALL | Query DB: NBL state, session history, recording compliance |
| `navigate` | EXPLORE | File topology, function map, pheromone routes |
| `record_edit` | RECORD | Record file edit. Call immediately after every edit. |
| `record_create` | RECORD | Record file creation |
| `record_test` | RECORD | Record test result. "pass" marks tree TERMINAL. |
| `pin_add` | — | Persist decisions, patterns, knowledge |
| `pin_search` | RECALL | Search PiNs by query |
| `pin_list` | — | List existing PiNs |
| `mcm_compress` | — | Save checkpoint. Call when context >80%. |
| `mcm_recall` | RECALL | Recover context after compression |
| `health_check` | — | Full coordinate database health check |
| `run_command` | VERIFY | Run shell command. python3→python on Windows. |
| `read_file` | READ | Read file. >50 lines: returns topology + truncated view. |
| `submit_plan` | — | Submit complete execution plan for atomic batch execution |

---

## Reasoning Protocol Stub (GAP-8)

`protocols/reasoning.py` is a stub since all guidance flows from the tree protocol's
`_prescriptive_for_leaf()` method. The stub includes a `mode = "smart"` attribute
so that `nbl.py._build_fixed_vector()` doesn't crash when accessing `reasoning.mode`.

---

## Implementation Status (2026-05-08)

### Completed
- Wave 1.1: EML tree protocol (tree.py, 450 lines, fluid gate)
- Wave 1.2-1.4: Dispatch wrapper integrated in mcp.py
- Wave 1.5-1.9: topology.py, events.py, lifecycle.py protocol methods
- Wave 1.10: Tree state persistence (save/load_tree_state)
- A1: Medium-file read_file redirection (>50 lines → topology)
- A2: Re-edit path after failed verify / record_test(fail)
- A3: record_edit prerequisite before record_test → TERMINAL
- A7: python3 → python Windows translation in run_command
- Wave 2.1-2.5: Cache, submit_plan, NBL tree_stage, instant replay, knowledge scoring
- Wave 1.5 integration test: 25/25 PASS → 21/21 PASS
- ✅ **DB path resolution:** _resolve_db_path() + MCM_DB_PATH env var + project discovery
- ✅ **Startup prompt:** mcm_startup tells agent to call get_session() first
- ✅ **store.py:** create_if_missing=False — fails loudly on missing DB
- ✅ **Bootstrap fixes:** coordinates.py + session_start.py fail loudly on unreachable DB

### Next
- Wave 3: Adapters (opencode.js, claude-code.py, cursor.py, generic.py)
- Wave 1.5 live: Test against real MCP client
