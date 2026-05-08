# Bootstrap Protocol — Implementation Plan (Ready)

**Status:** Code explored. All unresolved questions answered. Ready for implementation.

**Note:** SDK is at `C:\Users\midas\mcm-sdk-phase5` (plan originally had typo: `mcm-sdk-phase`).

---

## What We're Solving

The EML Tree Protocol's session gate (three-layer enforcement) requires `get_session()` before any MCM tool works. Layer 1 (dynamic tool registration — `list_tools` returns only `get_session`) relies on `notifications/tools/list_changed` to unlock after initialization. **CommandCode client doesn't handle this notification**, so the full 16-tool list never appears.

The replacement concept: **Server-Mediated Agent Bootstrap** — instead of blocking the agent until it calls `get_session()`, the server intercepts the first MCP tool call, runs `get_session()` internally, then fulfills the original request. Soft teaching via context_health, not hard enforcement via rejection.

---

## Key Decisions Made

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Bootstrap location | `_handle_tool()` in `mcp.py` line ~130 | Single dispatch point, all tool calls flow through here |
| Response format | Prepend auto-bootstrap annotation banner | Compatible with existing `_format_tree_response()` + `prescriptive_next` |
| Layer 1 removal | Remove dynamic tool registration completely | Always return full 16-tool list in `list_tools()`. Auto-bootstrap handles initialization |
| Layer 2 fate | Keep as safety net for non-MCP clients | Falls through to auto-bootstrap before reaching rejection |
| Tree mediation | Mediate THROUGH tree, don't bypass | `validate_operation()` never blocks (allowed=True always), just adds prescriptive guidance |

---

## Code Findings — All Questions Resolved

### 1. `_handle_tool()` dispatch flow (mcp.py lines ~130-340)

Three-layer gate, in order:
1. **Layer 1 — Dynamic Registration** (`list_tools()` at line ~72): When `_recall_done=False`, returns only `get_session` tool. After get_session completes, sends `notifications/tools/list_changed` and re-fetches full 16-tool list.
2. **Layer 2 — Hard Rejection** (`_handle_tool()` at line ~130): Rejects any non-get_session tool with plain-text error when `_recall_done=False`. This is defense-in-depth for clients that cache the tool list.
3. **Layer 3 — Tree Validation** (`validate_operation()` at line ~145): Runs AFTER the gate. Never blocks — `allowed=True` always. Maps tools to tree leaves and generates `prescriptive_next`.

`_recall_done` lifecycle:
- Set `True` in `get_session` handler (line ~155)
- Set `False` in `mcm_compress` handler (line ~225)

`_format_tree_response()` (line ~280): Prepends `validation.prescriptive_next` + `[context: X%]` to response text.

**Interception point confirmed:** Insert auto-bootstrap BEFORE Layer 2 check. When `_recall_done=False` and tool is not `get_session`, run the internal bootstrap sequence, then proceed to normal handler dispatch.

### 2. context_health is NOT in health.py — it's in tree.py

| What | Where | Formula |
|------|-------|---------|
| `context_health` | `tree._session_context_health` | `min(1.0, turns_since_compress / 15)` |
| `context_pressure` | NBL vector position 27 (0-indexed 27, 1-based 28) | `min(999, turn_depth * 30)` |

- `tree.increment_turn()` grows health each tool call
- `tree.reset_context_health()` zeros it — **never called in mcp.py today**
- `health.py` is a DB quorum sensing system (gradient warnings, contracts, table integrity) — unrelated
- **No cold-start penalty exists.** Need to add: when auto-bootstrapping, set `_session_context_health` to 0.25 (penalized) vs explicit get_session which stays at 0.0 (fresh).

### 3. NBL vector structure (nbl.py)

- 34 positions (`NBL_VECTOR_SIZE = 34`)
- Positions 0-29 set by `_build_fixed_vector()`, positions 30-33 are zero
- `tree_stage` is a SEPARATE `self._tree_stage` attribute (not in the vector)
  - Set via `self.mcm.nbl.set_tree_stage(self._tree_stage_value(tree))` at end of `_handle_tool()`
  - Maps leaf → int: recall=1, explore=2, locate=3, read=4, integrity=4, edit=5, verify=6, record=7, terminal=7
  - Only included in `generate_dict()`, NOT in `generate()` or `generate_rich_text()`
- Position map (0-indexed): 0-2=system, 3-5=sessions, 6-10=topology, 11-13=pins, 14-16=work, 17-23=coordinates, 24-29=dynamic

### 4. Tree protocol (tree.py)

- `validate_operation()` — **never blocks**, `allowed=True` always
- Maps tools to leaves: `get_session`→RECALL, `navigate`→EXPLORE, `mcm_grep`/`mcm_glob`→LOCATE, `read_file`→READ, `edit_file`→EDIT, `run_command`→VERIFY, `record_edit`→RECORD
- RECALL is the STARTING leaf — auto-bootstrap must complete it
- `_prescriptive_for_leaf()` generates guidance like "EML: recall. Query DB first..."
- `_check_mandatory_prereqs()` generates warnings for skipped leaves but never blocks
- Tree persists via `lifecycle.save_tree_state()` and loads via `lifecycle.load_tree_state()`

**Decision: Mediate through tree.** Since `validate_operation()` never blocks, we can call it during auto-bootstrap and it will properly advance the tree through RECALL. The `prescriptive_next` it generates is valuable guidance. No need to bypass.

### 5. Tool registration (list_tools)

- 16 tools total (non-gated list): get_session, navigate, record_edit, record_create, record_test, pin_add, pin_search, pin_list, mcm_compress, mcm_recall, health_check, run_command, read_file, submit_plan, mcm_grep, mcm_glob
- Gated by `_recall_done` wrapping the entire return value
- After get_session: `ctx.session.send_tool_list_changed()` notifies client to re-fetch
- **Change needed:** Always return full 16-tool list. Remove the `if not self._recall_done` guard.

### 6. events.record() / record_edit / record_test chain (events.py + mcp.py)

**Verified coherent.** The event chain is intact:
1. `record_edit("file.py")` → `events.record(event_type="file_edit")` → writes `code_events` row with `detail={"file_hash":"abc123","description":"..."}`
2. `record_test("file.py","pass")` → `get_last_recorded_hash("file.py")` → queries `code_events WHERE file_path=? AND event_type='file_edit'` → extracts hash → tree marks terminal

Both events land in the same `code_events` table. No column mismatch — all 14 phase5 columns (`session_id`, `thread_id`, `score`) exist in the live DB.

**One dormant phase5 bug found:** `get_last_recorded_edit()` (events.py line 623) queries `SELECT id` but column is `event_id`. However, this function is **never called** — dead code. Active path uses `get_last_recorded_hash` which queries `detail` (correct).

**One phase5 design concern:** `get_last_recorded_hash` doesn't filter by `session_id`. A `record_test` in a new session without a preceding `record_edit` would find a hash from an older session — false positive. Pre-existing, not caused by auto-bootstrap. Fix is out of scope here.

### 7. mcm_startup prompt (mcp.py line ~107)

Currently says: "All tools LOCKED until initialized. → get_session() to decode NBL..." — this needs to change to reflect auto-bootstrap behavior.

---

## Prerequisites Before Implementation

**DB Schema Migration Required.** The live DB at `C:\Users\midas\AGENT\data\databases\coordinates.db` has 785 sessions, 4,211 events, and 3,238 chain entries. It must not be deleted. However, the `memory_chain` table has the legacy schema and phase5's `_chain_append` crashes because `sequence` column doesn't exist.

**What's broken:**

| Table | Legacy columns | Phase5 needs | Status |
|-------|---------------|-------------|--------|
| `memory_chain` | `entry_id` (PK), `prev_ref`, `session_ts`, `coords_from`, `coords_to`, `nbl_outcome`, `result`, `insight`, `landmark_id`, `overlap_count` | `sequence`, `role`, `content`, `metadata` | **Missing 4 columns** |
| `code_events` | Extra `sequence INTEGER` column | `session_id`, `thread_id`, `score`, etc. | **OK — all phase5 columns present** |
| `sessions` | Standard schema | `tree_state TEXT` (added by migration at runtime) | **OK — has ALTER TABLE fallback** |

**Root cause:** Phase5's `_init_db()` does `SELECT 1 FROM coordinate_path LIMIT 1` and if rows exist, returns immediately — skipping ALL schema creation AND migrations. The legacy DB has coordinate_path data, so phase5 never adds its columns.

**Fix (requires editing `schema.py` and `store.py`):**

1. **`store.py` `_init_db()`:** After fast-path probe, still run migrations via `_apply_migrations()`:
```python
if db_exists:
    try:
        probe = sqlite3.connect(self.db_path, timeout=5)
        probe.execute("SELECT 1 FROM coordinate_path LIMIT 1")
        probe.close()
        self._apply_migrations()  # ← ADD: run migrations on existing DB
        return
    except Exception:
        pass
```

2. **`schema.py`:** Add migration entry for legacy memory_chain upgrade:
```sql
-- Check if phase5 columns exist, add if missing
ALTER TABLE memory_chain ADD COLUMN sequence INTEGER;
ALTER TABLE memory_chain ADD COLUMN role TEXT DEFAULT 'system';
ALTER TABLE memory_chain ADD COLUMN content TEXT DEFAULT '';
ALTER TABLE memory_chain ADD COLUMN metadata TEXT DEFAULT '{}';
```

3. **`events.py` `_chain_append()`:** Generate `entry_id` for legacy compatibility since the PK is still `entry_id`:
```python
import uuid, time
entry_id = f"chain:{int(time.time()*1000)}-{uuid.uuid4().hex[:3]}"
conn.execute(
    "INSERT INTO memory_chain "
    "(entry_id, thread_id, session_id, sequence, role, content, metadata, created_at) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
    (entry_id, thread_id, session_id, seq, role, content, meta, time.time()),
)
```

This preserves all 3,238 legacy chain entries while enabling phase5 writes. Zero data loss.

---

## Implementation Plan

### Phase 1: Transparent Auto-Initialization (Core)

**File:** `C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py`

**Step 1 — Remove Layer 1 (dynamic registration):**
In `list_tools()`, remove the `if not self._recall_done` gate. Always return the full 16-tool list.

**Step 2 — Add auto-bootstrap in `_handle_tool()`:**
Insert before the Layer 2 gate check. CRITICAL: Must handle the tree's "first call returns early" quirk (validate_operation returns "Tree initialized" when a file has no tree yet, even if RECALL is inherited). Fix: pre-initialize the target file's tree during auto-bootstrap so validate_operation sees an existing tree and doesn't return early.

```python
# ── AUTO-BOOTSTRAP: Server-Mediated Agent Initialization ──
if not self._recall_done and name != "get_session":
    self._recall_done = True
    session_id = self.mcm.get_instance_id()
    tree = self._get_tree()

    # Create sentinel tree so all future trees inherit RECALL as completed
    sentinel = tree.init_tree("__mcm_session__", session_id=session_id)
    if LeafType.RECALL not in sentinel.completed:
        sentinel.completed.append(LeafType.RECALL)
        sentinel.remaining = [l for l in sentinel.remaining if l != LeafType.RECALL]

    # Pre-initialize tree for the target file (prevents "Tree initialized" early return)
    file_path = self._extract_file(name, arguments)
    if file_path:
        tree.init_tree(file_path, session_id=session_id)

    # Cold-start penalty on first-ever auto-bootstrap only
    if not self._auto_bootstrapped_ever:
        tree._session_context_health = 0.25
    self._auto_bootstrapped_ever = True

    self._auto_bootstrapped = True  # One-shot banner for response formatting
```

Note: `_auto_bootstrapped_ever` is ALSO set in the get_session handler (Step 4), so explicit get_session prevents future cold-start penalties too.

**Step 3 — Modify response formatting:**
In `_format_tree_response()` or after handler dispatch, check `self._auto_bootstrapped`. If True, prepend:
```
⚠️ AUTO-BOOTSTRAPPED — Session initialized transparently.
   context_health: 25% (cold start penalty)
   prescriptive_next: "Call get_session() explicitly next time for full enrichment"

[original response]
```

**Step 4 — Handle explicit get_session() with no penalty:**
In the `get_session` handler (`elif name == "get_session":`), add `self._auto_bootstrapped_ever = True` alongside the existing `self._recall_done = True`. This ensures:
- Explicit get_session → no cold-start penalty now or after future compresses
- The tree's `_session_context_health` stays at 0.0 (clean start)

**Step 5 — Record auto-bootstrap event in DB for audit trail:**
Add an `events.record()` call during auto-bootstrap so every transparent initialization leaves a trace in `code_events`. Also record explicit get_session calls for symmetry.

```python
# In auto-bootstrap block:
self.mcm.events.record(
    agent_id="mcp",
    event_type="auto_bootstrap",
    description=f"Transparent session initialization (tool: {name})",
    outcome="cold_start" if not self._auto_bootstrapped_ever else "re_bootstrap",
)

# In get_session handler (alongside _recall_done = True):
self.mcm.events.record(
    agent_id="mcp",
    event_type="get_session",
    description="Explicit session initialization",
    outcome="clean_start",
)
```

This creates a queryable trail: `SELECT * FROM code_events WHERE event_type IN ('auto_bootstrap', 'get_session')`.

**Step 6 — Handle mcm_compress() re-gating:**
Already sets `_recall_done = False`. Next tool call will auto-bootstrap again. Add `tree.reset_context_health()` call during compress to reset the turn counter.

**Step 7 — Update mcm_startup prompt:**
Change from "All tools LOCKED" to:
```
MCM-EML active. Auto-bootstrapping on first tool call.
→ get_session() for explicit initialization (higher context_health).
→ Any tool call will trigger transparent initialization.
```

### Future: Sampling Mediation (Multi-Client Only)

Only applicable when MCM server connects to a client with a SEPARATE LLM (Claude Desktop, Cursor). With CommandCode, the sampled LLM IS the calling agent — circular and pointless.

Implementation would use `session.create_message()` to send `sampling/createMessage` asking the LLM "Should I call get_session()?" Requires client to declare `sampling` capability.

### Future: Elicitation Confirmation (Compliance Scenarios)

Only applicable when user consent is required before initialization (compliance-sensitive environments). Pauses tool execution with `session.elicit_form()` to ask user "Confirm auto-init?" Requires client to declare `elicitation.form` capability. Contradicts zero-friction principle — not a Phase 1 concern.

---

## Response Format (Finalized)

**Auto-bootstrapped response:**
```
⚠️ AUTO-BOOTSTRAPPED — Session initialized transparently.
   context_health: 25% (cold start penalty: -10%)
   prescriptive_next: "Call get_session() explicitly next time for full enrichment"

[original tool response follows...]
```

**Explicit get_session() response:**
```
✅ Session loaded.
   context_health: 0%
   prescriptive_next: "navigate(file) to begin work"

[full rich text...]
```

**Post-compress auto-bootstrap:**
```
⚠️ RE-BOOTSTRAPPED — Session reloaded after compression.
   context_health: 0% (fresh after compress)
   prescriptive_next: "Continue with your task"
```

---

## MCP Spec Verification — Sampling & Elicitation

### Sampling (`sampling/createMessage`)

MCP spec defines this as a **Server→Client request**. The server sends `sampling/createMessage` to the client's LLM and waits for a response. Client declares `sampling` in `ClientCapabilities` with optional sub-capabilities:
- `sampling.context` — supports `includeContext` parameter
- `sampling.tools` — supports tool calling during sampling

**For bootstrap:** Server would send "Should I call get_session()?" to the LLM, then act on the response.

**Verdict: NOT VIABLE for CommandCode.** With CommandCode as the client, the LLM being sampled IS the same agent context that's making tool calls. Asking "should I call get_session?" is circular — the agent either already knows to call it or doesn't. Sampling mode could be useful when this MCP server connects to a different client (Claude Desktop, Cursor), where the client's LLM is separate.

### Elicitation (`elicitation/create`)

MCP spec defines this as a **Server→Client request**. The server asks the user for input via a form or URL. Client declares `elicitation` in `ClientCapabilities` with at least one mode:
- `elicitation.form` — structured data entry (server sends schema, user fills form)
- `elicitation.url` — out-of-band URL navigation (OAuth, credentials)

**For bootstrap:** Server would pause execution, ask user "Confirm auto-init?", wait for response, then proceed or decline.

**Verdict: VIABLE but counterproductive.** This adds a user-facing prompt popup — directly contradicts the "zero friction" design principle. Only useful if there's a genuine need for user consent before initialization (compliance-sensitive environments).

### Current Server Capability State

The MCM server calls `server.create_initialization_options()` with **no custom NotificationOptions** — this means:
- `tools.listChanged = False` — server doesn't declare the capability to send tool list change notifications
- Yet `send_tool_list_changed()` IS called after get_session — clients may silently ignore it
- This is part of why Layer 1 fails with CommandCode: the notification is sent but the server never declared it could send it

### Decision: Transparent Mode Only for Phase 1

Sampling and Elicitation are valid MCP protocol features but add complexity with no benefit for the CommandCode use case. They're documented here for future multi-client scenarios but are **not part of the Phase 1 implementation.**

---

## Files to Modify

### Prerequisite (DB migration):
```
C:\Users\midas\mcm-sdk-phase5\mcm\
├── schema.py           ← Add memory_chain migration ALTER TABLE statements
├── store.py            ← Fix _init_db() to run migrations on existing DBs
└── protocols\
    └── events.py       ← Fix _chain_append() to generate entry_id for legacy PK
```

### Auto-Bootstrap (core implementation):
```
C:\Users\midas\mcm-sdk-phase5\mcm\
└── mcp.py              ← _handle_tool(), list_tools(), _format_tree_response(),
                           get_session handler, mcm_compress handler, mcm_startup prompt
```

After migration, tree.py needs no changes — `reset_context_health()` and `_session_context_health` are already public enough.

---

## Confidence Assessment

**Confidence: 95%**

The MCP spec verification eliminated the main unknowns. Sampling and Elicitation are Server→Client requests that add no value for the CommandCode use case. Transparent auto-bootstrap requires zero client capability dependencies and works with any MCP client.

The code is well-structured for this change:
- `_handle_tool()` is a clean single dispatch point — interception is a one-location change
- `validate_operation()` already never blocks — mediating through the tree is safe by design
- `_recall_done` already handles gate state — auto-bootstrap reuses the same flag
- `_format_tree_response()` already prepends guidance — auto-bootstrap banner fits the same pattern
- No dependency on `send_tool_list_changed()` — we pre-register all tools, so notification is unnecessary

**Remaining 5% — Edge cases:**
1. Tool call arrives while auto-bootstrap is async (not an issue with stdio — requests are serial)
2. Behavior when coordinates.db is missing or corrupted (existing get_session error handling covers this)
3. First tool call IS `get_session` — the auto-bootstrap should detect and skip, letting the normal handler run with no penalty
