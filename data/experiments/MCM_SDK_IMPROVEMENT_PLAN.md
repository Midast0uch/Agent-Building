# MCM SDK Improvement Plan — Phase 5 Implementation

## Strategic Goals

1. **Pure MCP Protocol** — Works with any MCP client (Cursor, Claude Code, OpenCode, OpenClaw, Hermes). No client-specific plugin required.
2. **EML Tree as Enforcement** — The tree moves from observational ("this is what happened") to prescriptive ("this is what must happen next"). Every tool call validates against tree state.
3. **Platform-Agnostic** — All Python, no compiled .so/.pyd. Pip-installable everywhere.
4. **Lightweight** — Eliminate redundancy. One new module (`protocols/tree.py`) carries all enforcement logic.
5. **Agent-Controlled Pruning** — Agent decides when to compress. SDK signals context health in every response.

---

## Architecture: Before → After

### Before (Current)
```
mcm-plugin.js (OpenCode hooks)    mcp.py (MCP stdio server)
      ↓                                    ↓
MCMClient.py ────────────→  compiled .so/.pyd protocol modules
      ↓                                    ↓
              CoordinateStore → SQLite (coordinates.db)
```

### After (Target)
```
Any MCP client (Cursor, Claude, OpenCode, OpenClaw, Hermes, etc.)
      ↓
mcp.py (MCP stdio server)
      ↓
protocols/tree.py            ← ENFORCEMENT: validates every tool call
      ↓
MCMClient → CacheLayer → CoordinateStore → SQLite
      ↓
adapters/  (optional)        ← platform hooks for auto-recording
  opencode.js
  claude-code.py
  generic.py
```

---

## The EML Tree Protocol — Architectural Backbone

### The Core Insight

The 71 experiments proved that the agent needs three things to work efficiently:

1. **Know what happened before** (session history, past edits, established patterns)
2. **Know where it is now** (tree position, what leaf is active, what comes next)
3. **Know what's changed** (file hash integrity, unrecorded edits, stale context)

The current SDK provides tools for these but doesn't ENFORCE them. The agent can skip `get_session`, ignore unrecorded edits, and bypass DB search entirely. The tree protocol closes these gaps architecturally.

### Tree Structure (Prescriptive)

```
                    ┌─ START ─┐
                    │          │
                    ▼          │
              ┌─ recall ──┐   │  ← MANDATORY: query DB first
              │           │   │     loads session history, pins, topology
              ▼           │   │     BLOCKS explore until visited
         ┌─ explore ─┐    │   │     (if recall skipped: redirected, not blocked)
         │           │    │   │
         ▼           │    │   │
    ┌─ locate ─┐     │    │   │  ← optional: targeted_grep for function
    │          │     │    │   │
    ▼          │     │    │   │
  read ────────┘     │    │   │
                     │    │   │
         ┌───────────┘    │   │
         ▼                │   │
    ┌─ integrity ──┐      │   │  ← MANDATORY: file hash check
    │              │      │   │     if changed with no record_edit → blocked
    ▼              │      │   │     BLOCKS edit until hash is clean
  edit ────────────┘      │   │
         │                │   │
         ▼                │   │
       verify             │   │
         │                │   │
         ▼                │   │
    ┌─ record ──┐        │   │  ← MANDATORY: record_edit + record_test
    │           │        │   │     BLOCKS completion until visited
    ▼           │        │   │
 TERMINAL ──────┘        │   │  ← tree locks, signals post-completion
                         │   │
                         └───┘
```

### Leaf Types

| Leaf | Stage | Mandatory | What It Does | Blocked Until |
|------|-------|:---:|------|------|
| `recall` | think | ✅ | Queries DB: session history, pins, topology, last session summary | — (first leaf) |
| `explore` | think | — | navigate() to understand file structure | recall visited |
| `locate` | think | — | targeted_grep for specific function/pattern | explore visited |
| `read` | think | — | partial_read or read_file | locate or explore visited |
| `integrity` | act | ✅ | File hash comparison. Flags unrecorded changes. | read visited |
| `edit` | act | — | Make changes to the file | integrity passed |
| `verify` | reflect | — | Run tests, compile checks | edit visited |
| `record` | reflect | ✅ | record_edit + record_test. Marks tree complete. | verify visited |

### Task-Type Tree Variants

The tree structure adapts to task type. These paths are PROVEN by 9 rounds of experiments:

**function_add_small** (<50 lines):
```
recall → explore → read → integrity → edit → verify → record → TERMINAL
```

**function_add_large** (>300 lines):
```
recall → explore → locate → read → integrity → edit → verify×2 → record → TERMINAL
```

**refactor:**
```
recall → explore → locate → read×2 → integrity → edit → verify×3 → record → TERMINAL
```

**bug_fix:**
```
recall → explore → locate → read → integrity → edit → verify×3 → record → TERMINAL
```

**repeated_task** (previously solved):
```
recall → [suggested_plan from DB] → integrity → edit → verify → record → TERMINAL
```

---

## protocols/tree.py — Implementation Design

```python
"""
MCM Protocol — EML Tree (Prescriptive)

The tree enforces correct ordering of operations.
Every MCP tool call validates against tree state.
The tree IS the plan, the checkpoint, and the audit trail.
"""

import json, time, hashlib
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any
from enum import Enum


class LeafType(Enum):
    RECALL = "recall"
    EXPLORE = "explore"
    LOCATE = "locate"
    READ = "read"
    INTEGRITY = "integrity"
    EDIT = "edit"
    VERIFY = "verify"
    RECORD = "record"
    TERMINAL = "terminal"


class Stage(Enum):
    THINK = "think"
    ACT = "act"
    REFLECT = "reflect"


MANDATORY_LEAVES = {LeafType.RECALL, LeafType.INTEGRITY, LeafType.RECORD}


@dataclass
class TreePosition:
    """Current position in the EML tree."""
    current_leaf: LeafType
    completed: List[LeafType]
    remaining: List[LeafType]
    stage: Stage
    file_path: str
    file_hash: Optional[str] = None
    hash_verified_at: Optional[float] = None
    unrecorded_changes: bool = False
    context_health: float = 0.0  # 0.0-1.0, 1.0 = full
    turns_since_compress: int = 0


@dataclass 
class TreeValidation:
    """Result of validating an operation against tree state."""
    allowed: bool
    reason: str = ""
    requires_leaf: Optional[LeafType] = None
    prescriptive_next: str = ""
    context_warning: Optional[str] = None


class EMLTreeProtocol:
    """Prescriptive EML tree — enforces correct operation ordering."""

    def __init__(self, store, topology_protocol, knowledge_protocol, events_protocol):
        self.store = store
        self.topology = topology_protocol
        self.knowledge = knowledge_protocol
        self.events = events_protocol
        self._active_trees: Dict[str, TreePosition] = {}

    # ── Tree Lifecycle ──────────────────────────────────────────────────

    def init_tree(self, file_path: str, task_type: str = "function_add_medium") -> TreePosition:
        """Create a new tree for a task.
        
        Task type determines leaf sequence:
        - function_add_small:  recall→explore→read→integrity→edit→verify→record
        - function_add_medium: recall→explore→locate→read→integrity→edit→verify→record
        - function_add_large:  recall→explore→locate→read→integrity→edit→verify×2→record
        - refactor:            recall→explore→locate→read×2→integrity→edit→verify×3→record
        - bug_fix:             recall→explore→locate→read→integrity→edit→verify×3→record
        """
        sequences = {
            "function_add_small": [
                LeafType.RECALL, LeafType.EXPLORE, LeafType.READ,
                LeafType.INTEGRITY, LeafType.EDIT, LeafType.VERIFY, LeafType.RECORD
            ],
            "function_add_medium": [
                LeafType.RECALL, LeafType.EXPLORE, LeafType.LOCATE, LeafType.READ,
                LeafType.INTEGRITY, LeafType.EDIT, LeafType.VERIFY, LeafType.RECORD
            ],
            "function_add_large": [
                LeafType.RECALL, LeafType.EXPLORE, LeafType.LOCATE, LeafType.READ,
                LeafType.INTEGRITY, LeafType.EDIT, LeafType.VERIFY, LeafType.VERIFY, LeafType.RECORD
            ],
            "refactor": [
                LeafType.RECALL, LeafType.EXPLORE, LeafType.LOCATE, LeafType.READ, LeafType.READ,
                LeafType.INTEGRITY, LeafType.EDIT, LeafType.VERIFY, LeafType.VERIFY, LeafType.VERIFY, LeafType.RECORD
            ],
            "bug_fix": [
                LeafType.RECALL, LeafType.EXPLORE, LeafType.LOCATE, LeafType.READ,
                LeafType.INTEGRITY, LeafType.EDIT, LeafType.VERIFY, LeafType.VERIFY, LeafType.VERIFY, LeafType.RECORD
            ],
        }

        leaves = sequences.get(task_type, sequences["function_add_medium"])
        tree = TreePosition(
            current_leaf=leaves[0],
            completed=[],
            remaining=leaves,
            stage=Stage.THINK,
            file_path=file_path,
        )
        self._active_trees[file_path] = tree
        return tree

    def get_tree(self, file_path: str) -> Optional[TreePosition]:
        """Get active tree for a file."""
        return self._active_trees.get(file_path)

    # ── Operation Validation ────────────────────────────────────────────

    def validate_operation(self, tool_name: str, file_path: str,
                           args: dict = None) -> TreeValidation:
        """Validate that this operation is allowed at current tree position.
        
        Core contract:
        - recall REQUIRED before explore (DB-first enforcement)
        - integrity REQUIRED before edit (file hash enforcement)
        - record REQUIRED before terminal (completion enforcement)
        - Mandatory leaves can be skipped but warn heavily
        """
        tree = self._active_trees.get(file_path)
        if not tree:
            tree = self.init_tree(file_path)
            return TreeValidation(
                allowed=True,
                reason="Tree initialized",
                prescriptive_next="Call get_session() first. Search DB before code."
            )

        # Map tool to leaf type
        leaf = self._tool_to_leaf(tool_name)
        if not leaf:
            return TreeValidation(allowed=True, reason="Non-tree operation")

        # Check mandatory prerequisites
        missing = self._check_mandatory_prereqs(tree, leaf)
        if missing:
            return TreeValidation(
                allowed=False,
                reason=f"Mandatory leaf '{missing.value}' not yet visited",
                requires_leaf=missing,
                prescriptive_next=self._prescriptive_for_leaf(missing, tree)
            )

        # Advance tree
        tree.current_leaf = leaf
        if leaf not in tree.completed:
            tree.completed.append(leaf)
            tree.remaining = [l for l in tree.remaining if l != leaf]

        # Update stage
        tree.stage = self._leaf_stage(leaf)

        # Build prescriptive next step
        next_leaf = tree.remaining[0] if tree.remaining else None
        prescriptive = self._prescriptive_for_leaf(next_leaf, tree) if next_leaf else "🌲 Tree COMPLETE"

        # Context health check
        context_warning = self._context_health_warning(tree)

        return TreeValidation(
            allowed=True,
            prescriptive_next=prescriptive,
            context_warning=context_warning
        )

    def validate_edit(self, file_path: str) -> TreeValidation:
        """Pre-edit integrity check — hash comparison."""
        tree = self._active_trees.get(file_path)
        if not tree:
            return TreeValidation(allowed=True)

        current_hash = self._file_hash(file_path)
        last_recorded_hash = self._get_last_recorded_hash(file_path)

        if last_recorded_hash and current_hash != last_recorded_hash:
            # File has changed without record_edit
            tree.unrecorded_changes = True
            return TreeValidation(
                allowed=False,
                reason=f"UNRECORDED CHANGES in {file_path}. Hash mismatch since last record_edit.",
                prescriptive_next=f"Call record_edit('{file_path}') first, OR if intentional: edit_file({file_path}) to proceed."
            )

        # Store baseline hash
        tree.file_hash = current_hash
        tree.hash_verified_at = time.time()
        return TreeValidation(allowed=True)

    def mark_recorded(self, file_path: str):
        """After record_edit — update hash baseline."""
        tree = self._active_trees.get(file_path)
        if tree:
            tree.file_hash = self._file_hash(file_path)
            tree.unrecorded_changes = False

    def mark_terminal(self, file_path: str):
        """Mark tree as complete."""
        tree = self._active_trees.get(file_path)
        if tree:
            tree.current_leaf = LeafType.TERMINAL
            tree.stage = Stage.REFLECT
            tree.completed.append(LeafType.TERMINAL)
            tree.remaining = []

    def is_complete(self, file_path: str) -> bool:
        """Check if tree is in terminal state."""
        tree = self._active_trees.get(file_path)
        return tree is not None and LeafType.TERMINAL in tree.completed

    # ── Session Context (DB-First Recall) ───────────────────────────────

    def build_recall_context(self, file_path: str) -> dict:
        """Build the recall leaf context — everything the agent needs from DB before touching code.

        This IS the DB-first enforcement. Returns:
        - session_history: last session edits, test results, active files
        - related_pins: decisions, fragments, patterns matching this file
        - topology: file primitive, confidence, edit count
        - pheromone_routes: successful paths for this task type
        - unrecorded_edits: files edited but not recorded
        """
        topo = self.topology.classify(file_path) or {}
        pins = self.knowledge.search_pins(file_path, limit=5)
        events = self.events.get_file_history(file_path, limit=10)

        # Session history — what happened last time
        last_session = self.store.get_last_session_summary()

        # Unrecorded edits
        unrecorded = self.store.get_unverified_edits()

        # Function map for surgical reads
        fn_map = self.topology.get_function_map(file_path)

        return {
            "file": file_path,
            "stage": "recall",
            "topology": topo,
            "function_map": fn_map,
            "file_size": topo.get("line_count", self._file_size(file_path)),
            "related_pins": pins,
            "recent_events": events[:5],
            "last_session": last_session,
            "unrecorded_edits": unrecorded,
            "prescriptive_next": "recall ✓. Next: navigate() to explore file structure."
        }

    # ── Context Health ──────────────────────────────────────────────────

    def increment_turn(self, file_path: str):
        """Track turns for context health monitoring."""
        tree = self._active_trees.get(file_path)
        if tree:
            tree.turns_since_compress += 1
            tree.context_health = min(1.0, tree.turns_since_compress / 15)

    def _context_health_warning(self, tree: TreePosition) -> Optional[str]:
        """Generate context health warning if approaching full."""
        if tree.context_health > 0.70:
            return f"⚠ Context: {int(tree.context_health*100)}% full. Consider mcm_compress() soon."
        return None

    # ── Internal Helpers ────────────────────────────────────────────────

    def _tool_to_leaf(self, tool_name: str) -> Optional[LeafType]:
        mapping = {
            "get_session": LeafType.RECALL,
            "pin_search": LeafType.RECALL,
            "mcm_recall": LeafType.RECALL,
            "navigate": LeafType.EXPLORE,
            "targeted_grep": LeafType.LOCATE,
            "partial_read": LeafType.READ,
            "read_file": LeafType.READ,
            "edit_file": LeafType.EDIT,
            "write_file": LeafType.EDIT,
            "run_command": LeafType.VERIFY,
            "bash": LeafType.VERIFY,
            "record_edit": LeafType.RECORD,
            "record_test": LeafType.RECORD,
            "mcm_compress": None,  # Not in tree — side operation
        }
        return mapping.get(tool_name)

    def _leaf_stage(self, leaf: LeafType) -> Stage:
        stages = {
            LeafType.RECALL: Stage.THINK,
            LeafType.EXPLORE: Stage.THINK,
            LeafType.LOCATE: Stage.THINK,
            LeafType.READ: Stage.THINK,
            LeafType.INTEGRITY: Stage.ACT,
            LeafType.EDIT: Stage.ACT,
            LeafType.VERIFY: Stage.REFLECT,
            LeafType.RECORD: Stage.REFLECT,
        }
        return stages.get(leaf, Stage.THINK)

    def _check_mandatory_prereqs(self, tree: TreePosition, leaf: LeafType) -> Optional[LeafType]:
        """Check if mandatory prerequisites for this leaf are met."""
        if leaf in (LeafType.EXPLORE, LeafType.LOCATE, LeafType.READ):
            if LeafType.RECALL not in tree.completed:
                return LeafType.RECALL
        if leaf == LeafType.EDIT:
            if LeafType.INTEGRITY not in tree.completed:
                return LeafType.INTEGRITY
            if LeafType.READ not in tree.completed:
                return LeafType.READ
        return None

    def _prescriptive_for_leaf(self, leaf: LeafType, tree: TreePosition) -> str:
        prescriptives = {
            LeafType.RECALL: "EML: recall. Query DB first: get_session(), pin_search(), then navigate().",
            LeafType.EXPLORE: "EML: explore. navigate() to check topology and function map.",
            LeafType.LOCATE: "EML: locate. targeted_grep for the function name.",
            LeafType.READ: f"EML: read. partial_read({tree.file_path}, start, end) for the insertion point.",
            LeafType.INTEGRITY: f"EML: integrity. File hash check before edit.",
            LeafType.EDIT: f"EML: edit. Make changes, then record_edit({tree.file_path}) immediately.",
            LeafType.VERIFY: "EML: verify. run_command to test. Do NOT re-verify after success.",
            LeafType.RECORD: "EML: record. record_edit() → record_test(). Then task is complete.",
        }
        return prescriptives.get(leaf, "")

    def _file_hash(self, file_path: str) -> str:
        try:
            with open(file_path, "rb") as f:
                return hashlib.sha256(f.read()).hexdigest()[:16]
        except Exception:
            return "0"

    def _file_size(self, file_path: str) -> int:
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                return len(f.readlines())
        except Exception:
            return 0

    def _get_last_recorded_hash(self, file_path: str) -> Optional[str]:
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

---

## How the Tree Enforces Everything We Discussed

### 1. File Hash Integrity (No Silent Edit Drift)

```
Before edit: tree.validate_edit(file_path)
  → compares current file hash vs last recorded hash
  → if mismatch: BLOCKS with "UNRECORDED CHANGES. record_edit() first."
  
After edit: tree.mark_recorded(file_path)
  → stores new baseline hash
  
Before navigate: integrity check in recall context
  → flags unrecorded edits across ALL files
```

### 2. DB-First Recall (Never Skip History)

```
First operation on any file:
  tree.validate_operation("navigate", file) → BLOCKED
  reason: "Mandatory leaf 'recall' not yet visited"
  prescriptive: "Query DB first: get_session(), pin_search()"

Agent must call get_session() or pin_search() first.
These populate the recall context:
  - last session summary (what was edited, what passed/failed)
  - related pins and decisions
  - topology and function map
  - unrecorded edits across project
```

### 3. Prescriptive Next Step (Every Response)

```
After every successful operation:
  response.prescriptive_next = "EML: explore ✓. Next: targeted_grep for function name."
  response.context_health = "55% full"
  
Agent never wonders "what do I do next?" — the tree tells it.
```

### 4. Post-Completion Detection

```
After record_test("pass") + tree is complete:
  tree.mark_terminal(file_path)
  
Any subsequent navigate/read on this file:
  tree.validate_operation("navigate", file) 
  → returns "🌲 Tree COMPLETE. Task is done." (still allowed but warned)
```

### 5. Context Health (Agent-Controlled Pruning)

```
Every tool call: tree.increment_turn(file_path)
  response.context_health: 55%, 70%, 85%, 95%...

Agent sees the fill percentage in every response.
Decides when to mcm_compress() — fully agent-controlled.
No automatic pruning, no hooks required.
```

---

## Session Startup Redesign — Tree-Enforced Lean Context

### The Problem

With the OpenCode plugin, session startup injects 2,650 tokens into the agent's context:
- System prompt: compact NBL (~50 tokens) via `system.transform` hook
- First message: rich NBL + AGENT.md + workflow (~800 tokens) via `chat.message` hook
- First `get_session()` call: decoded NBL, full topology distribution, all warnings, chain data (~500 tokens)
- First `navigate()` call: full file topology + PiN context + pheromone routes (~1,200 tokens)

This is a **broadcast** — the agent gets context for every file in the project whether it works on them or not. And it requires platform-specific hooks.

### The Guaranteed Solution: Gate, Don't Dump

Since the tree now REQUIRES `get_session()` before any file operation, every agent calls it — no platform injection needed. The tree blocks `navigate()` until recall is visited. This flips the model from **"here's everything upfront"** to **"tell me what you're working on, I'll tell you what you need."**

### New Session Startup Flow

```
Agent starts session on any MCP client
  ↓
Agent describes task — tries to call navigate("auth.py")
  ↓
  tree.validate_operation("navigate", "auth.py")
  → BLOCKED: "Mandatory leaf 'recall' not yet visited"
  → prescriptive: "Call get_session() first."
  ↓
Agent calls get_session()          ← 250 tokens (LEAN)
  ├─ NBL string (50 tokens)       — same compact vector, unchanged
  ├─ Last session summary          — "edited auth.py, test passed, confidence 0.85"
  ├─ Unverified edits count        — "2 files have unrecorded changes"
  ├─ Tree state                    — "stage=think, leaf=recall"
  ├─ prescriptive_next             — "recall ✓. Next: navigate()"
  └─ context_health                — "0%"
  ↓
Agent calls navigate("auth.py")    ← 350 tokens (RICH, file-specific)
  ├─ Topology for auth.py only     — primitive, confidence, line count, edit count
  ├─ Function map                  — line numbers of every def/class
  ├─ Recent events for auth.py     — last edit, last test result
  ├─ Weighted pheromone route      — best path + success rate + avg tokens
  └─ prescriptive_next             — "explore ✓. Next: targeted_grep"
  ↓
Agent works on the task
```

### What get_session() Does NOT Return (Moved to navigate)

| Removed from get_session | Available via navigate() |
|--------------------------|--------------------------|
| Full topology distribution (all 5 primitives) | Topology for the file being navigated |
| Decoded NBL interpretation | Tree stage already tells the agent where it is |
| All active warnings with full text | Warnings flagged per-file on navigate |
| Verbose chain data | Recent events for the specific file |
| Reasoning guidance text | Tree prescriptive_next IS the reasoning |
| Full landmark list | Available via `pin_list` if needed |

### Token Comparison: Plugin vs Tree-Enforced

| Context Source | Plugin (Current) | Tree-Enforced (New) |
|----------------|:---:|:---:|
| System prompt injection | 150 tokens | **0** |
| First message injection | 800 tokens | **0** |
| get_session() response | 500 tokens | **250 tokens** |
| navigate() response | 1,200 tokens | **350 tokens** |
| **Total session startup** | **2,650 tokens** | **600 tokens** |

**-77% session startup overhead.** No platform-specific hooks. No pre-injected context. Context arrives on-demand, file-specific, when the tree says the agent needs it.

### Why Gate > Injection

Injection is broadcast — the agent gets topology for 50 files it may never touch. Those tokens inflate every subsequent turn in the conversation history. The tree gate is handshake — the agent declares its target, the DB returns only that file's context.

---

## DB Backward Compatibility

### Existing Coordinate Databases Are Fully Preserved

The tree protocol adds to the existing schema — it does not replace or migrate it. All existing data (sessions, code_events, pins, experiment_runs, landmarks, pheromone routes) remain fully readable and searchable.

### Tree State Storage

Tree state lives as a JSON object in the existing `sessions` table (in the `state` or `detail` text column):

```json
{
  "tree": {
    "file": "auth.py",
    "current_leaf": "recall",
    "completed": ["recall"],
    "remaining": ["explore", "locate", "read", "integrity", "edit", "verify", "record"],
    "stage": "think",
    "file_hash": "a1b2c3d4e5f6",
    "hash_verified_at": 1715123456.789,
    "turns_since_compress": 0
  }
}
```

**Zero new tables required.** The tree reads existing `code_events`, `pins`, and `sessions` for recall context. It writes only the tree_state JSON blob back to the session row.

### NBL Backward Compatibility

Current NBL: 33 values. New NBL: appends `tree_stage` as position 34.

```python
def decode_nbl(nbl_vector):
    tree_stage = 0  # default: think (backward compatible)
    if len(nbl_vector) >= 34:
        tree_stage = nbl_vector[33]
        # 0 = think, 1 = act, 2 = reflect, 3 = terminal
```

| DB Version | NBL Length | Tree Behavior |
|------------|:---:|---|
| Old DB (pre-tree) | 33 values | tree_stage defaults to 0 (think). Tree initializes fresh on first navigate. |
| New DB (tree-enabled) | 34 values | tree_stage decoded from position 34. Tree resumes from saved state. |

**No migration required.** Old DBs start with tree in "think" stage and catch up with whatever the agent does. New sessions get the full 34-value NBL.

### File Hash Integrity with Existing Event Data

File hashes are stored in the `code_events` table's `detail` JSON field alongside each `record_edit` event:

```json
{
  "description": "Added reset_password function",
  "file_hash": "a1b2c3d4e5f6"
}
```

Old `record_edit` events without a `file_hash` field → treated as "no baseline yet" → first edit passes integrity check → hash gets stored on the next `record_edit`. The tree catches up without any schema change.

### Existing Experiment Data

All 71+ experiments, 11 rounds, 3 models, 24 tasks (A–X), and all PiNs in the `experiment_runs`, `pins`, and `code_events` tables are untouched by the tree protocol. The tree reads from these tables for recall context, pheromone routes, and session history — it does not modify or migrate them.

---

## Optional Adapters — `adapters/` Directory

Each adapter is 20-30 lines. Catches native tool calls and calls MCM record tools. Platforms without hook support don't need them — the tree still enforces recording via integrity checks.

```
adapters/
  opencode.js       ← tool.execute.after hook
  claude-code.py    ← MCP middleware wrapper
  cursor.py         ← MCP server wrapper
  generic.py        ← stdio proxy for platforms without hooks
```

**Adapter contract (generic.py):**
```python
"""
Generic MCM adapter — proxy for platforms without hooks.
Wraps MCP server stdio. Intercepts edit_file/write_file,
auto-calls record_edit if tree integrity check passes.
"""
```

Adapters are NOT part of the SDK core. They're reference implementations users can copy. The SDK works fully without them — the tree's integrity check flags unrecorded edits regardless.

---

## What Gets Removed

| File/Dir | Reason |
|----------|--------|
| `mcm-plugin/` (entire directory) | Replaced by optional `adapters/` + tree enforcement |
| `.so`/`.pyd` compiled files | Plain Python with obfuscation |
| `license.py` compiled module | Rewritten as thin HTTP client |
| `kyudo.py` standalone | Redundant with `health.py` Kyudo class |
| `actions/suggested.json` | Replaced by tree's dynamic `prescriptive_next` |

---

## What Gets Reduced / Changed

| File | Change |
|------|--------|
| `store.py` | → plain Python. Wrapped in cache layer. |
| `protocols/reasoning.py` | Removed. All guidance flows from tree protocol. |
| `protocols/lifecycle.py` | + `compress_with_prescription()` auto-creates PiN |
| `protocols/events.py` | + missing-args recovery, + `suggest_instant_replay()` |
| `protocols/knowledge.py` | + relevance scoring, + make `search_memory()` primary |
| `protocols/nbl.py` | + tree state flags in NBL vector |
| `protocols/topology.py` | + `get_file_size()`, + `get_function_map()` |
| `mcp.py` | + tree validation in every handler, + context health in every response |

---

## What Gets Created

| File | Purpose |
|------|---------|
| `mcm/protocols/tree.py` | **Centerpiece.** EML tree enforcement — validates every operation, enforces ordering, tracks integrity, signals health. |
| `mcm/protocols/cache.py` | CachedCoordinateStore — transparent cache for deterministic results |
| `mcm/protocols/plan_executor.py` | `submit_plan` with SQLite SAVEPOINT checkpoint recovery |
| `adapters/` directory | Optional platform hook adapters (3 files, ~30 lines each) |

---

## Implementation Order (3 Waves)

### Wave 1: Tree Protocol + Core Enforcement (First)
The tree is the foundation — everything else depends on it.

| Step | File | Action |
|------|------|--------|
| 1.1 | NEW `mcm/protocols/tree.py` | Implement EMLTreeProtocol with all validation, integrity, recall context |
| 1.2 | `mcm/mcp.py` | Route every handler through `tree.validate_operation()` |
| 1.3 | `mcm/mcp.py` | Add `prescriptive_next` and `context_health` to every response |
| 1.4 | `mcm/mcp.py` | Add post-completion detection via `tree.is_complete()` |
| 1.5 | `mcm/protocols/topology.py` | Add `get_file_size()`, `get_function_map()` for recall context |
| 1.6 | `mcm/protocols/lifecycle.py` | Add `compress_with_prescription()` |

### Wave 2: Cache + Search + Recovery (Second)
Performance layer and edge case handling.

| Step | File | Action |
|------|------|--------|
| 2.1 | NEW `mcm/protocols/cache.py` | CachedCoordinateStore |
| 2.2 | `mcm/client.py` | Wrap store in cache layer |
| 2.3 | `mcm/protocols/knowledge.py` | Rewrite `_score_pin()` with coordinate-aware weighting |
| 2.4 | `mcm/protocols/knowledge.py` | Make `search_memory()` primary, text search fallback |
| 2.5 | `mcm/protocols/events.py` | Add missing-args recovery + file context |
| 2.6 | `mcm/protocols/events.py` | Add `suggest_instant_replay()` |
| 2.7 | `mcm/protocols/actions/workflow.json` | Rewrite with task-type tree variants |

### Wave 3: Plan-First Execution + Adapters (Third)
Phase 5 levers and platform integrations.

| Step | File | Action |
|------|------|--------|
| 3.1 | NEW `mcm/protocols/plan_executor.py` | Submit_plan with SQLite SAVEPOINT checkpoint recovery |
| 3.2 | `mcm/mcp.py` | Add `submit_plan` MCP tool |
| 3.3 | NEW `adapters/generic.py` | Generic stdio proxy adapter |
| 3.4 | NEW `adapters/opencode.js` | OpenCode tool.execute.after adapter |
| 3.5 | NEW `adapters/claude-code.py` | Claude Code middleware adapter |
| 3.6 | `mcm/protocols/nbl.py` | Add tree state flags to NBL vector |

---

## Decisions

| # | Decision | Rationale |
|---|----------|-----------|
| 1 | **SQLite SAVEPOINT** for submit_plan | Microsecond rollback, no file I/O, no journaling. Fits lightweight. |
| 2 | **Auto-create PiN on compress** | Exp 33: cross-session resume fails without PiN saved at compress time. |
| 3 | **API-based license gating** | MCP server validates against remote endpoint at startup. `MCM_OFFLINE_MODE` fallback. |
| 4 | **Function-map in navigate()** | Round 9: function line numbers enable surgical `partial_read`. Cached per Wave 2. |
| 5 | **Tree as enforcement, adapters as optional** | Tree works for every MCP client. Adapters add auto-recording for platforms with hooks. |
| 6 | **Agent-controlled pruning** | Tree signals context health. Agent decides when to compress. No automatic pruning. |

---

## What the Tree Fixes (Was Broken, Now Enforced)

| Was Broken | How Tree Fixes It |
|-----------|-------------------|
| Agent edits file, forgets record_edit → DB stale | `integrity` leaf: hash check blocks edit until recorded. Post-navigate flags unrecorded changes. |
| Agent skips DB, goes straight to filesystem grep | `recall` leaf: BLOCKS explore until get_session/pin_search visited. |
| Agent doesn't see session history | `recall` context: returns last session summary, recent events, related pins. |
| Agent re-reads after compress | Prescriptive recall: "ALREADY EDITED: file.py. Do NOT re-edit." in every recall response. |
| Agent re-verifies after completion | `terminal` leaf: tree locks. Subsequent navigate/read warned "Tree COMPLETE." |
| Context fills up silently | `context_health` in every response: 70%, 85%, 95%. Agent sees fill and compresses. |
| No enforcement of DB-first workflow | Tree REQUIRES recall before explore. Agent MUST query DB before touching code. |

---

## Benchmarks: Experimental Evidence

All claims backed by 71+ live experiments across 11 rounds, 3 models, 24 tasks.

### Core Metrics (Post-Round 11 Baseline)

| Metric | Value | Source |
|--------|-------|--------|
| Tasks completed | 23/24 (95.8%) | `pin_09857083e6f5` |
| Avg tokens per task | 78,000 | Round 11 aggregate |
| Token reduction vs Round 8 | -25.8% | `pin_9394a50007e5` |
| Models validated | 3 (deepseek-v4-flash, minimax-m2.5, qwopus3.5-9b-v3) | All 11 rounds |

### Prescriptive Guidance (PROVEN — Exp 32)

| Format | Turns | Input Tokens | Re-reads | Re-navigates |
|--------|-------|-------------|----------|-------------|
| Descriptive ("edit_completed: file.py") | 5 | 12,723 | Yes | Yes |
| **Prescriptive ("ALREADY EDITED. NEXT: verify → record")** | **3** | **6,724** | **No** | **No** |

**47% token reduction, zero re-reads.** Source: `pin_999699159b52`

### Task Shape > Prompt Engineering (PROVEN — 9 rounds)

Task B: CLI-plumbing → 0% completion. Reshaped to function-add → 100%, 10 turns, 54K. Source: `pin_069fd84c317f`
Task D: Bug hunt → 0%. Reshaped to function-add → 100%, 8 turns, 39K. Source: `pin_ca6c14a851e6`

### Prescriptive Recall (PROVEN — Exp 32, 33)

ALL 4 configs re-read after recall with descriptive data. Prescriptive eliminated re-reads. Fresh-agent resume from DB: 16 turns, 51K, zero prior conversation. Source: `pin_999699159b52`, `pin_b2c849890add`

### Cached Responses (DESIGNED — Lever 2)

73% of per-turn tokens are tool responses. navigate() topology, partial_read() results are deterministic. Caching eliminates >36% of tokens. Source: `pin_29623d190852`

### submit_plan (DESIGNED — Lever 1)

10-turn task: 73% tokens on tool response I/O, agent output only 5%. submit_plan: 10 turns → 2-3 turns. 50K → 10-15K. Source: `pin_29623d190852`

### Instant Replay (DESIGNED — Lever 3)

Matching previous task → pre-filled EML tree → agent confirms. Near-zero token cost. Source: `pin_2727572a77bf`

### Anti-Patterns (DO NOT REPEAT)

| Anti-Pattern | Source |
|-------------|--------|
| Blocking/constraint layers → 0% completion | Round 1 |
| Minimal prompts → catastrophic failure | Exp 29, `pin_ac94a50d2752` |
| Removing get_session() → +50% exploration | Exp 28a |
| Raw pheromone routes → +38% tokens | Exp 25, `pin_2727572a77bf` |

### Token Savings Projection

| Change | Reduction | Cumulative | Status |
|--------|----------|------------|--------|
| Baseline | 78,000 avg | 78,000 | Measured R11 |
| + Tree enforcement (recall, integrity, prescriptive) | ~15K | 63,000 | **PROVEN** Exp 32 |
| + Task-type variants | ~10K | 53,000 | **PROVEN** 9 rounds |
| + Prescriptive recall | ~8K | 45,000 | **PROVEN** Exp 32 |
| + Cached responses | ~16K | 29,000 | Designed L2 |
| + submit_plan | ~19K | <10,000 | Designed L1 |
| + Instant replay | near-zero | <5,000 | Designed L3 |

**Target: <10K tokens per repeated task, <15K per novel task.**

---

*Plan generated from 71+ live experiments across 11 rounds, 3 models, 24 tasks.*
*Primary source: EML_SDK_IMPROVEMENT_REPORT.md*
