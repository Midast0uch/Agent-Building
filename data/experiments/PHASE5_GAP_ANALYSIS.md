# Phase 5 Gap Analysis — MCM SDK Improvement Plan

**Generated:** 2026-05-07
**Scope:** Critical review of `MCM_SDK_IMPROVEMENT_PLAN.md` against the current MCM SDK and experimental evidence
**Status:** Each gap needs resolution before implementation begins

---

## SHOWSTOPPERS — Will Break at Runtime

### GAP-1: Integrity Leaf Is Unreachable — Edits Permanently Blocked

**Severity:** Critical
**Location:** `protocols/tree.py` design — `_tool_to_leaf()` + `validate_operation()` + `_check_mandatory_prereqs()`

**The Problem:**
No MCP tool maps to `LeafType.INTEGRITY`. The `_tool_to_leaf()` mapping has no entry that returns `LeafType.INTEGRITY`. The integrity check lives in `validate_edit()`, but `validate_operation()` is what advances the tree and marks leaves as completed.

When the agent calls `edit_file`:
1. `validate_operation("edit_file", ...)` maps to `LeafType.EDIT`
2. `_check_mandatory_prereqs()` checks if `LeafType.INTEGRITY` is in `tree.completed`
3. It's not there — nothing ever adds it
4. Returns `allowed=False` — edit is permanently blocked

The integrity leaf is a mandatory gate that can never be opened.

**Proposed Fix Options:**
- **A:** Make integrity an implicit leaf — auto-visited when transitioning from think→act stage. When the last think-stage leaf completes, integrity is automatically marked as visited (the hash check happens at that point).
- **B:** Merge integrity into the edit handler — `validate_edit()` also marks the integrity leaf as completed when the hash check passes. The edit handler in `mcp.py` calls both `validate_operation()` and `validate_edit()`.
- **C:** Add an explicit integrity tool — a lightweight MCP tool like `check_integrity(file_path)` that the agent calls before editing. This is the most transparent but adds a tool.

**Resolution: Option B + Redirect Philosophy (combined with GAP-5)**

Merge integrity into the edit handler. `validate_edit()` performs the hash check AND marks the integrity leaf as completed when the check passes. The edit handler in `mcp.py` calls both `validate_operation()` and `validate_edit()`.

Combined with GAP-5's redirect resolution: the tree **never blocks** — it always returns `allowed=True`. When the hash check detects unrecorded changes, the edit proceeds but with a strong warning in `prescriptive_next`:

```
⚠ UNRECORDED CHANGES in auth.py. Hash mismatch since last record_edit.
Proceeding, but call record_edit('auth.py') immediately after this edit.
```

This makes the integrity check a **fluid gate** — it informs, doesn't block. The agent always moves forward. The tree tracks what's been visited and what hasn't, and surfaces that state in every response, but never halts progress.

**Why this combination works:**
- 71 experiments never had an explicit integrity step — the harness used post-hoc hash comparison. Option B mirrors what actually worked.
- Round 1 proved blocking kills completion (0%). Redirecting preserves the agent's momentum.
- The integrity information is still surfaced — the agent sees the warning and naturally calls record_edit to clear it. Prescriptive guidance > blocking.
- The tree remains fluid — the agent never gets stuck, but always knows what the tree expects next.

**Implementation impact on tree.py:**
1. `validate_edit()` marks `LeafType.INTEGRITY` as completed when hash check passes
2. `validate_edit()` returns `allowed=True` even on hash mismatch (with warning)
3. `_check_mandatory_prereqs()` never returns `allowed=False` — returns warnings instead
4. `validate_operation()` always returns `allowed=True` — enforcement is prescriptive, not blocking

---

### GAP-2: Duplicate Leaf Removal Breaks Multi-Verify/Multi-Read Sequences

**Severity:** Critical
**Location:** `validate_operation()` — line `tree.remaining = [l for l in tree.remaining if l != leaf]`

**The Problem:**
The list comprehension removes ALL instances of a leaf type from `remaining`. For task variants with repeated leaves:

- `function_add_large`: `[..., VERIFY, VERIFY, RECORD]` — completing one VERIFY removes both
- `refactor`: `[..., READ, READ, ...]` and `[..., VERIFY, VERIFY, VERIFY, ...]` — same issue
- `bug_fix`: `[..., VERIFY, VERIFY, VERIFY, ...]` — same issue

After the first VERIFY completes, the tree jumps directly to RECORD, skipping the additional verifications that the experiments proved were necessary for complex tasks.

**Resolution: Option B — Allow re-visits, remove duplicates from sequences**

No duplicate leaves in any sequence. A single VERIFY in every tree variant. The agent can re-visit any completed leaf freely — the tree stays at its current position, the operation proceeds, and `prescriptive_next` still points to the next uncompleted leaf.

**Why the data supports this:**
- The verify×2 and verify×3 patterns are **observed averages**, not hard requirements. The experiment data shows variability — some bug_fixes need 1 verify, some need 4.
- Agents naturally re-verify when needed — they did it in the experiments without being told "verify 3 times." The tree's prescriptive_next after edit says "verify with run_command," and agents follow that guidance.
- Hardcoding verify×3 assumes every bug_fix needs exactly 3 — but the data shows range, not precision.
- This aligns with the redirect philosophy (GAP-5): the tree guides, doesn't constrain.

**Updated sequences (no duplicates):**
```python
"function_add_small": [RECALL, EXPLORE, READ, INTEGRITY, EDIT, VERIFY, RECORD],
"function_add_medium": [RECALL, EXPLORE, LOCATE, READ, INTEGRITY, EDIT, VERIFY, RECORD],
"function_add_large": [RECALL, EXPLORE, LOCATE, READ, INTEGRITY, EDIT, VERIFY, RECORD],
"refactor": [RECALL, EXPLORE, LOCATE, READ, INTEGRITY, EDIT, VERIFY, RECORD],
"bug_fix": [RECALL, EXPLORE, LOCATE, READ, INTEGRITY, EDIT, VERIFY, RECORD],
```

All variants now have the same leaf types — the difference is in the **prescriptive guidance**, not the sequence structure. A bug_fix tree's VERIFY prescriptive says "run tests, check for regressions" while a function_add_small says "quick compile check." The tree adapts through content, not structure.

**Implementation impact on tree.py:**
1. Remove all duplicate leaves from sequences dict
2. Re-visits to completed leaves: `allowed=True`, tree position unchanged, `prescriptive_next` still points to next uncompleted leaf
3. Track visit count per leaf for analytics (not enforcement) — useful for pheromone routes
4. This also partially resolves GAP-9 (backward navigation) — re-visits are allowed by design

**Risk mitigation:** Without a minimum verify count, an agent might skip verification. But the data shows agents verify when they should — the prescriptive guidance after edit is sufficient. The integrity check (GAP-1 resolution) also creates a natural incentive: unverified edits leave hash mismatches that accumulate warnings.

---

### GAP-3: Three Methods Called by Tree Don't Exist in Current SDK ✅ RESOLVED

**Severity:** Critical
**Location:** `build_recall_context()` in tree.py design
**Status:** Confirmed — methods don't exist. Resolution: add to Wave 1 implementation plan.

**SDK Audit Results:**
| Method Called by Tree | Exists in SDK? | Closest Equivalent | Gap |
|-----------------------|---------------|-------------------|-----|
| `self.store.get_last_session_summary()` | ❌ No | `lifecycle.get_active_session()` returns raw session row, not a summary | Need dedicated summary method |
| `self.store.get_unverified_edits()` | ❌ No (public) | `nbl._get_unverified_edits()` — private, NBL-internal, queries raw SQL | Need public method on store or events |
| `self.topology.get_function_map(file_path)` | ❌ No | Nothing — no function-level topology exists | Need to add to topology.py |
| `self.events.get_file_history(file_path)` | ✅ Yes | Exists on `events.py` — ready to use | None |
| `self.topology.classify(file_path)` | ✅ Yes | Exists on `topology.py` — ready to use | None |
| `self.knowledge.search_pins(file_path)` | ✅ Yes | Exists on `knowledge.py` — ready to use | None |

**Context from SDK Architecture:**
The current `get_session` handler (mcp.py line 201) has two modes:
- `compact=True` → returns mode, session_id, landmarks count, warnings count (~100 tokens)
- `compact=False` → calls `nbl.generate_rich_text()` + reasoning injection (~500 tokens, the "broadcast")

The tree's `build_recall_context()` replaces the broadcast with targeted queries — each method returns only what's relevant to the file being worked on. This is architecturally correct and aligns with "gate, don't dump." But the three methods need to be created.

**Resolution:**
Add to Wave 1 implementation steps:
- 1.7: `mcm/store.py` → Add `get_last_session_summary()` — queries sessions table for last N sessions' edits, test results, active files
- 1.8: `mcm/store.py` or `mcm/protocols/events.py` → Add `get_unverified_edits()` — queries code_events for files with edits but no corresponding record_edit event. Could be on events.py (querying event data) or store.py (as a cross-table query)
- 1.9: `mcm/protocols/topology.py` → Add `get_function_map(file_path)` + `get_file_size(file_path)` — parse file for def/class line numbers, return function-level topology

These are prerequisites for `build_recall_context()` which is the core of the recall leaf.

---

### GAP-4: `_get_last_recorded_hash()` Accesses Store Private Method ✅ RESOLVED

**Severity:** High
**Location:** `tree.py` design — `_get_last_recorded_hash()`
**Status:** Resolved — add `get_last_recorded_hash()` to events.py

**The Problem:**
The method directly accesses `self.store._conn()`, writing raw SQL against the store's private connection. This:
- Breaks encapsulation (tree shouldn't know store's SQL schema)
- Will break when Wave 2 wraps the store in `CachedCoordinateStore` (the private `_conn` may not exist or may behave differently)
- Creates a hidden coupling between tree.py and the code_events table schema

**Current SDK Architecture:** Each protocol owns its domain's queries. `events.py` already has `get_file_history()`, `get_file_node()`, `get_file_region_failures()` — all query code_events. `store.py` is infrastructure only (schema, connections, projects).

**Resolution — Add to events.py:**
```python
# In mcm/protocols/events.py
def get_last_recorded_hash(self, file_path: str) -> Optional[str]:
    """Get file hash from last record_edit event."""
    with self.store._conn() as conn:
        row = conn.execute(
            "SELECT detail FROM code_events WHERE file_path = ? AND event_type = 'file_edit' "
            "ORDER BY created_at DESC LIMIT 1",
            (file_path,),
        ).fetchone()
        if row and row["detail"]:
            try:
                detail = json.loads(row["detail"])
                return detail.get("file_hash")
            except Exception:
                pass
        return None
```

Tree calls `self.events.get_last_recorded_hash(file_path)` instead of raw SQL. This also resolves the Wave 2 cache layer compatibility — the cache layer wraps events.py methods, not raw SQL access.

**Additional Methods Placement (GAP-3 follow-through):**
| Method | Where It Goes | Why |
|--------|--------------|-----|
| `get_last_session_summary()` | `lifecycle.py` | Queries sessions table — lifecycle's domain |
| `get_unverified_edits()` | `events.py` | Queries code_events for edit-without-record patterns |
| `get_function_map(file_path)` | `topology.py` | Parses file for def/class line numbers — topology's domain |
| `get_file_size(file_path)` | `topology.py` | File size is topology metadata |
| `get_last_recorded_hash(file_path)` | `events.py` | Queries code_events detail field — events' domain |

---

## ARCHITECTURAL GAPS — Design-Level Issues

### GAP-5: Blocking vs Redirecting Contradicts Round 1 Evidence

**Severity:** Critical (design decision)
**Location:** Tree diagram says "BLOCKS explore until visited" but parenthetical says "(if recall skipped: redirected, not blocked)"

**The Problem:**
The plan's diagram and code say `allowed=False` (blocking). The parenthetical says "redirected, not blocked." These are opposite behaviors. The experimental evidence is clear:

- **Round 1:** Blocking/constraint layers → **0% completion**
- **Round 2:** Forced think→act→reflect → agent resists, completion drops
- **Anti-pattern table:** "Blocking/constraint layers → 0% completion. Better: Enable, don't block. Redirection to DB, not restriction."

If the tree blocks `navigate()` when recall isn't visited, it's repeating the Round 1 mistake with a different name. If it redirects (allowed=True + heavy warning + prescriptive guidance), the code needs to be rewritten to never return `allowed=False` for mandatory prereqs.

**This is the most important design decision in the entire plan.**

**Resolution: Redirect, never block (Option A)**

`validate_operation()` always returns `allowed=True`. Mandatory prereqs that aren't met produce a strong warning in `prescriptive_next` and `context_warning`, but the operation proceeds. The tree still tracks what's been visited and what hasn't.

This applies uniformly to ALL mandatory leaves:
- **Recall not visited before explore:** Warning: "⚠ recall not yet visited. Call get_session() for DB context. Proceeding without history — risk of stale context."
- **Integrity not passed before edit:** Warning: "⚠ unrecorded changes detected. Call record_edit() after this edit. Proceeding — hash mismatch will persist until recorded."
- **Record not called before terminal:** Warning: "⚠ record not yet called. Call record_edit() + record_test() to complete the tree. Task may appear incomplete in DB."

**Why redirect > block:**
- Round 1: blocking → 0% completion. This is the strongest signal in the entire dataset.
- Round 2: forced structure → agent resists, completion drops.
- The experiments never blocked recall — they made it *attractive* (prescriptive guidance, useful context). The agent called get_session() because the response was valuable, not because it was forced.
- The EML tree is supposed to make the system **fluid**. Blocking is the opposite of fluid.

**How enforcement works without blocking:**
The tree enforces through **information asymmetry**, not access control. An agent that skips recall doesn't get blocked — it just doesn't get the useful context (session history, related pins, function map). An agent that skips integrity doesn't get blocked — it just accumulates hash mismatch warnings that make the DB state increasingly noisy. The natural consequence of skipping mandatory leaves is degraded context quality, not halted progress.

This is the same mechanism that worked in the experiments: the agent follows the tree because the tree provides value at each step, not because it's forced to.

**Implementation impact on tree.py:**
1. `validate_operation()` never returns `allowed=False`
2. `_check_mandatory_prereqs()` returns warnings, not blocks
3. `TreeValidation.allowed` is always `True`
4. `TreeValidation.context_warning` carries the enforcement signal
5. `TreeValidation.prescriptive_next` always tells the agent what the tree recommends next

---

### GAP-6: Multi-File Tasks Have No Coordination ✅ RESOLVED

**Severity:** High (before resolution) → Low (after)
**Location:** `_active_trees: Dict[str, TreePosition]` — keyed by file_path only
**Status:** Resolved — add `session_id` to TreePosition, recall is session-scoped

**The Problem:**
Trees are per-file. Real tasks touch multiple files. A refactor touching 5 files creates 5 independent trees, each insisting on its own recall→explore→read→integrity→edit sequence.

**The Data:**
- All 71 experiments were single-file per task. Multi-file coordination was never tested.
- `get_session()` is called once per session, not per file — the NBL encodes session-level state
- The current SDK already has `lifecycle.start_session()` returning a `session_id`
- Session = task. One session = one task.

**Resolution — Session-scoped recall:**
Add `session_id` to `TreePosition`. When recall is completed in any tree, mark it complete for ALL trees in the same session. After recall, each file tree independently runs explore→read→integrity→edit→verify→record.

```python
@dataclass
class TreePosition:
    session_id: str           # ← NEW: links trees to a session
    current_leaf: LeafType
    completed: List[LeafType]
    remaining: List[LeafType]
    stage: Stage
    file_path: str
    ...

class EMLTreeProtocol:
    def _mark_session_recall_complete(self, session_id: str):
        """When recall leaf completes, mark it done for all trees in this session."""
        for tree in self._active_trees.values():
            if tree.session_id == session_id and LeafType.RECALL not in tree.completed:
                tree.completed.append(LeafType.RECALL)
```

**Result:** The agent gets one `get_session()` response with NBL + session-level tree state. Then navigates each file independently. Each file shows its own `prescriptive_next`. No complex task-tree hierarchy needed — the session ID is the natural coordination key, already proven by the experiment architecture.

---

### GAP-7: Task Type Is Never Determined ✅ RESOLVED

**Severity:** High (before resolution) → Resolved (task type is output, not input)
**Location:** `init_tree(file_path, task_type="function_add_medium")`
**Status:** Resolved — the tree observes behavior; task type is the path the agent actually takes, not a pre-declaration.

**The Problem:**
`init_tree()` requires a task type, but the plan never specifies who provides it.

**The Resolution — Task type is output, not input:**
With GAP-2 resolved (no duplicate leaves, re-visits allowed), all trees start with the same generic sequence: `recall → explore → locate → read → integrity → edit → verify → record`. The tree adapts by:

1. **Tracking visit counts per leaf** — agent verified 3 times? That's the real path
2. **Adapting prescriptive_next based on observed behavior** — first verify failed? "Verify again — this looks like a bug_fix pattern"
3. **Recording the actual path in the session** — that BECOMES the task type for instant replay (GAP-14)

**The tree IS the behavior recognizer.** `_tool_to_leaf()` already maps every tool call to a leaf. The agent's tool calls ARE the behavior signal. No MCP tool for task type declaration needed. No SDK inference needed. The tree starts generic and the agent's actual behavior shapes it.

`init_tree()` no longer needs a `task_type` parameter. The `sequences` dict with hardcoded variants is removed. All trees use the same generic sequence — the difference is in what the agent actually does, which the tree observes and records.

---

### GAP-8: Removing reasoning.py Loses Adaptive Guidance ✅ RESOLVED

**Severity:** High (before resolution) → Resolved (tree absorbs reasoning's adaptive capabilities)
**Location:** Plan says "protocols/reasoning.py → Removed. All guidance flows from tree protocol."
**Status:** Resolved — delete reasoning.py, move its adaptive logic into tree's prescriptive generation.

**The Problem (apparent):**
The tree's `_prescriptive_for_leaf()` returns static strings. Removing reasoning.py would replace adaptive guidance (context-aware, confidence-aware, escalation-based) with static prescriptives. This appeared to be a regression.

**What the experiment data actually shows:**
reasoning.py was NOT tested in the EML harness experiments. What WAS proven:
1. **Prescriptive format** — "ALREADY EDITED. NEXT: verify → record" (47% token reduction, Exp 32)
2. **Pattern detection** — recognizing re-reads, verify loops, exploration spirals (~70% detection rate)
3. **Adaptive deadlines** — turn-based urgency injection (adaptive reasoning saved ~40% tokens, Round 5)

**Resolution — Tree absorbs reasoning's capabilities:**
The tree already handles #1 (prescriptive_next) and #2 (behavior observation from GAP-7). For #3, the tree's `context_health` signal replaces deadline injection — the agent sees fill percentage and adapts naturally. Delete `reasoning.py` and make `_prescriptive_for_leaf()` adaptive:

```python
def _prescriptive_for_leaf(self, leaf: LeafType, tree: TreePosition) -> str:
    """Adaptive prescriptive — varies based on context."""
    base = {
        LeafType.RECALL: "EML: recall. Query DB first...",
        LeafType.VERIFY: "EML: verify. run_command to test.",
        ...
    }.get(leaf, "")
    
    # Adaptive layer — context-aware guidance
    if tree.context_health > 0.85:
        base += " ⚠ Context near full. Complete current leaf, then mcm_compress()."
    if leaf == LeafType.VERIFY and tree.verify_count > 1:
        base += " Already verified. Consider: is another verify necessary?"
    
    return base
```

The tree's prescriptives become adaptive based on: context health, visit counts, integrity warnings, and observed behavior patterns. No separate reasoning module needed.

---

### GAP-9: No Backward Navigation — Tree Only Advances ✅ RESOLVED

**Severity:** Medium (before resolution) → Resolved (re-visits allowed + behavior observation handles loops)
**Location:** `validate_operation()` — tree only appends to `completed`, never removes
**Status:** Resolved by GAP-2 + GAP-7.

**The Problem (apparent):**
The tree only moves forward. Real agent workflows need backward movement on edit failure or verify failure.

**Resolution — Re-visits allowed, loop detection via behavior observation:**
GAP-2 removed duplicate leaves and allows re-visits — the agent can call any completed leaf's tool again freely. The tree doesn't block it. Loop detection (3+ re-visits to same leaf) is caught by GAP-7's behavior observation — `_prescriptive_for_leaf()` adapts: "Already verified 3 times. Consider: is another verify necessary?"

**Experimental Evidence:** The experiments showed agents naturally re-read and re-edit on failure. The harness never blocked this. The tree matches that behavior.

---

### GAP-10: Tree State Is In-Memory Only — Lost on MCP Server Restart ✅ RESOLVED

**Severity:** High (before resolution) → Resolved (persist via lifecycle.py's session management)
**Location:** `_active_trees: Dict[str, TreePosition]` — Python dict, no persistence
**Status:** Resolved — lifecycle.py owns session state (including tree), tree.py asks lifecycle on init.

**The Problem:**
If the MCP server process restarts, all in-memory tree state is lost. The plan mentions storing tree state in the sessions table but the design has no save/load methods.

**Resolution — lifecycle.py owns tree persistence:**
Tree state is session-level data, same scope as the NBL. lifecycle.py already manages sessions, writes to the sessions table, and generates NBL. Tree state goes there — one less cross-module dependency. tree.py stays focused on validation logic.

```python
# lifecycle.py
def save_tree_state(self, session_id: str, tree_state: dict):
    """Persist tree state as JSON in sessions table (alongside NBL)."""

def load_tree_state(self, session_id: str) -> Optional[dict]:
    """Return tree state dict or None on cold start."""

# tree.py — on init
def __init__(self, store, topology, knowledge, events, lifecycle):
    self.lifecycle = lifecycle
    state = self.lifecycle.load_tree_state(session_id)
    if state:
        self._active_trees = self._deserialize_trees(state)
```

Saved after every leaf advance. Loaded on cold start before creating new trees.

---

### GAP-11: Context Health Is Per-File, Not Per-Session ✅ RESOLVED

**Severity:** Medium (before resolution) → Resolved (health tracked at session level)
**Location:** `TreePosition.context_health` + `increment_turn()`
**Status:** Resolved — move health tracking to `EMLTreeProtocol` instance, not per `TreePosition`.

**The Problem:**
`context_health` is per tree (per file), but the context window is shared across all operations. Three files = 3 different percentages, none reflecting reality.

**Resolution — Session-level health:**
Move `turns_since_compress` and `context_health` from `TreePosition` to `EMLTreeProtocol`:

```python
class EMLTreeProtocol:
    def __init__(self, ...):
        self._session_turns_since_compress: int = 0
        self._session_context_health: float = 0.0

    def increment_turn(self):
        self._session_turns_since_compress += 1
        self._session_context_health = min(1.0, self._session_turns_since_compress / 15)
```

Every response returns the same session-level health, regardless of which file the agent is working on.

---

## EDGE CASES

### GAP-12: Agent Can Bypass Tree Using Native Client Tools ✅ RESOLVED

**Severity:** Medium (before resolution) → Resolved (integrity safety net + MCM tools are the attractive path)
**Location:** Tree only validates MCP tool calls
**Status:** Resolved — redirect, don't block. Integrity leaf catches non-MCM edits. MCM tools provide context the agent wants.

**The Problem:**
MCP clients provide native tools (bash, read_file, edit_file) alongside MCM's tools. The tree can't see or validate native tool calls.

**Resolution — Make MCM the attractive path, integrity the safety net:**
The tree doesn't block native tools (can't). Instead:

1. **MCM tools are the attractive path** — they return prescriptive_next, DB context, session history, and function maps. Native tools return raw data only. The agent naturally prefers MCM tools because they give richer context.
2. **Integrity leaf is the safety net** — if the agent uses a native edit, the next MCM tool call triggers a hash check. The mismatch gets flagged: "⚠ File changed outside MCM. Call record_edit() to sync."
3. **Recall context warns upfront** — `build_recall_context()` includes: "Use MCM tools (navigate, record_edit) for full context tracking."

**Experimental Evidence:** The experiments showed agents naturally use precision tools (targeted_grep, partial_read) when available — no forcing required. MCM tools succeed by being BETTER, not by being the only option. This is redirect, not block.

---

### GAP-13: Concurrent Agents on the Same File ✅ RESOLVED

**Severity:** Low
**Status:** Resolved — low priority, rare in practice. Hash mismatch warnings distinguish "unrecorded" from "external change" in prescriptive text. No architectural change needed.

---

### GAP-14: The `repeated_task` Variant Has No Implementation ✅ RESOLVED

**Severity:** Medium (before resolution) → Resolved (it's not a tree variant — it's instant replay)
**Location:** Plan lists it as a tree variant, but it's not in `init_tree()`'s sequences dict
**Status:** Resolved by GAP-7 + Wave 3.

**Resolution — Repeated tasks are instant replay, not a tree variant:**
With GAP-7 (task type is output, not input), the tree doesn't have variants at all. A repeated task is one where the recorded path from a previous session matches the current task. Wave 3's instant replay (Lever 3) loads that path as a `suggested_plan`. The agent confirms or adapts. No separate tree type needed — the mechanism is different from the tree's leaf validation.

---

### GAP-15: SAVEPOINT Can't Rollback Filesystem Changes ✅ RESOLVED

**Severity:** High (for submit_plan) → Resolved (agent fixes its own mistakes from context)
**Location:** Wave 3 — `plan_executor.py` with SQLite SAVEPOINT
**Status:** Resolved — accept filesystem side effects. Return failure context, not rollbacks.

**The Problem:**
SQLite SAVEPOINT restores DB state but `edit_file` modifies the filesystem. Rolling back DB doesn't un-edit the file.

**Resolution — Return failure context, trust the agent to recover:**
Submit_plan on step failure returns:
- Failed step index + error
- Current DB state (events recorded, pins available)
- Pheromone route for recovery
- Prescriptive_next for fixing

The agent has behavior observation (GAP-7), scored events, and PiN context. It knows what failed and why — it can fix the file itself. File snapshots (full file copy) are wasteful when context enables self-correction. Git-based restoration available as optional fallback for users who want atomic rollback.

**Experimental Evidence:** The harness never rolled back filesystem changes. Agents recovered from failed edits by re-editing with better context. The pattern works.

---

### GAP-16: No Escape Hatch When Mandatory Leaves Can't Complete ✅ RESOLVED

**Severity:** Medium → Resolved by GAP-5
**Status:** Resolved by GAP-5 (redirect, never block). Mandatory prereqs don't block — they redirect with warnings. No "escape" needed. If recall can't complete (DB down, network issue), the tree warns but allows operations to proceed in degraded mode.

---

### GAP-17: Token Savings Projection Double-Counts Overlapping Savings ✅ RESOLVED

**Severity:** Low (planning, not runtime) → Resolved (documentation fix)
**Status:** Resolved — savings categorized into independent groups. Guidance-related savings (tree + prescriptive + task-type variants) and I/O-related savings (caching or submit_plan, not both) don't double-count. Realistic target: ~34K per novel task, <10K for repeated tasks with instant replay.

---

## STRATEGIC CONCERNS

### GAP-18: No Testing Strategy for the Tree Protocol ✅ RESOLVED

**Severity:** High → Resolved (Wave 1.5 added)
**Status:** Resolved — added Wave 1.5 validation between Wave 1 and Wave 2. Run existing 24-task experiment suite against tree-enabled SDK. Compare completion rates and token costs against Round 11 baseline. If any task regresses, fix before proceeding to Wave 2.

**Implementation:** Use the existing experiment harness (`bootstrap/experiment.py`) with tree as MCP backend. All 24 tasks (A-X) as regression suite.

---

### GAP-19: Migration Path from Current System to Target Is Undefined ✅ RESOLVED

**Severity:** Medium → Resolved (two-phase migration defined)
**Status:** Resolved — three-phase migration:

1. **Phase A: Tree runs alongside plugin** — Both systems active. Tree validates, plugin records. No behavior change. Existing users unaffected.
2. **Phase B: Tree replaces plugin injection** — Tree's NBL in get_session(). Plugin hooks disabled. Tree's prescriptive_next replaces plugin's guidance.
3. **Phase C: Plugin fully removed** — Tree handles everything. Adapters provide optional auto-recording for platforms with hook support (Wave 3).

---

### GAP-20: NBL in get_session() — How Does the Tree Provide It? ✅ RESOLVED

**Severity:** Medium → Resolved (composition clarified)
**Status:** Resolved — `get_session()` composes: (1) `nbl.py` generates 33-value NBL vector (unchanged), (2) `tree.py` appends tree_stage as position 34, (3) combined 34-value NBL returned. The tree augments NBL, doesn't replace it. Tree state is stored separately in lifecycle.py's session row (GAP-10), NBL gets the compact tree_stage flag only.

---

## RESOLUTION TRACKER

| Gap | Status | Resolution | Date |
|-----|--------|-----------|------|
| GAP-1 | ✅ Resolved | Option B + redirect: integrity merged into edit handler, never blocks, warns on hash mismatch | 2026-05-07 |
| GAP-2 | ✅ Resolved | Option B: remove duplicates, allow re-visits. Tree adapts through prescriptive content, not sequence structure | 2026-05-07 |
| GAP-3 | ✅ Resolved | Confirmed: 3 new methods needed (not in SDK). Added to Wave 1 plan. `get_file_history()` already exists in events.py | 2026-05-07 |
| GAP-4 | ✅ Resolved | Add `get_last_recorded_hash()` to events.py. Tree calls `self.events.` not `self.store._conn()`. All 5 new methods placed on their domain protocols | 2026-05-07 |
| GAP-5 | ✅ Resolved | Option A: redirect never block. Enforcement via information asymmetry, not access control | 2026-05-07 |
| GAP-6 | ✅ Resolved | Add `session_id` to TreePosition. Recall is session-scoped — one recall completes for all trees in same session. NBL already encodes session-level state | 2026-05-07 |
| GAP-7 | ✅ Resolved | Task type is output, not input. Tree observes behavior via `_tool_to_leaf()`. All trees start generic, adapt based on actual agent behavior. `init_tree()` drops `task_type` param | 2026-05-07 |
| GAP-8 | ✅ Resolved | Delete reasoning.py. Tree absorbs adaptive capabilities: `_prescriptive_for_leaf()` becomes dynamic based on context health, visit counts, integrity. reasoning.py wasn't tested in EML experiments — prescriptive tree guidance was | 2026-05-07 |
| GAP-9 | ✅ Resolved | Resolved by GAP-2 (re-visits allowed) + GAP-7 (behavior observation detects loops). Agent re-visits freely. Loop detection escalates warnings at 3+ re-visits | 2026-05-07 |
| GAP-10 | ✅ Resolved | lifecycle.py owns tree persistence (session-level data, same scope as NBL). tree.py calls `lifecycle.load_tree_state()` on init. Saved after every leaf advance | 2026-05-07 |
| GAP-11 | ✅ Resolved | Move `context_health` and `turns_since_compress` to `EMLTreeProtocol` instance (session-level). All trees share the same health percentage | 2026-05-07 |
| GAP-12 | ✅ Resolved | Redirect, don't block. Integrity leaf catches non-MCM edits as safety net. MCM tools are the attractive path (richer context). Agents naturally prefer them — proven by experiments | 2026-05-07 |
| GAP-13 | ✅ Resolved | Low priority. Hash mismatch warning refined to distinguish "unrecorded edit" vs "external change." No architectural change | 2026-05-07 |
| GAP-14 | ✅ Resolved | Not a tree variant — it's instant replay (Wave 3). Previous session's recorded path loaded as suggested_plan. Tree has no variants (GAP-7) | 2026-05-07 |
| GAP-15 | ✅ Resolved | Option C as primary — return failure context (failed step + DB state + pheromone route). Agent self-corrects. File snapshots (A) and git (B) as optional fallbacks | 2026-05-07 |
| GAP-16 | ✅ Resolved | Resolved by GAP-5 (redirect never block). No mandatory prereq blocks. Degraded mode on DB/network failure | 2026-05-07 |
| GAP-17 | ✅ Resolved | Documentation fix. Realistic target: ~34K novel tasks, <10K repeated (instant replay only) | 2026-05-07 |
| GAP-18 | ✅ Resolved | Wave 1.5 added — run 24-task experiment suite against tree-enabled SDK. Compare vs Round 11 baseline. Fix regressions before Wave 2 | 2026-05-07 |
| GAP-19 | ✅ Resolved | Three-phase migration: A) tree + plugin coexist, B) tree replaces plugin injection, C) plugin removed, adapters optional | 2026-05-07 |
| GAP-20 | ✅ Resolved | nbl.py generates 33-value vector. tree.py appends tree_stage as position 34. Combined in get_session(). Tree augments NBL, doesn't replace it | 2026-05-07 |

---

*Analysis generated from review of MCM_SDK_IMPROVEMENT_PLAN.md against current MCM SDK architecture and 71+ experimental results.*
