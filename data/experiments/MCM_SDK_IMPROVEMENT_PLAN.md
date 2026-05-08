# MCM SDK Improvement Plan — Phase 5 Implementation

## Strategic Goals

1. **Pure MCP Protocol** — Works with any MCP client (Cursor, Claude Code, OpenCode, OpenClaw, Hermes). No client-specific plugin required.
2. **EML Tree as Architectural Backbone** — The tree moves from observational ("this is what happened") to prescriptive ("this is what the tree recommends next"). Every tool call validates against tree state. The tree never blocks — it redirects through information asymmetry and prescriptive guidance.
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
protocols/tree.py            ← FLUID GATE: validates every tool call, redirects never blocks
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

The current SDK provides tools for these but doesn't GUIDE the agent toward them. The agent can skip `get_session`, ignore unrecorded edits, and bypass DB search entirely. The tree protocol surfaces this state in every response — the agent sees what it's missing and naturally follows the richer path. Enrichment > enforcement.

### Tree Structure (Prescriptive)

```
                    ┌─ START ─┐
                    │          │
                    ▼          │
              ┌─ recall ──┐   │  ← MANDATORY: query DB first (session-scoped, GAP-6)
              │           │   │     loads session history, pins, topology
              ▼           │   │     warns if skipped, never blocks (GAP-5)
         ┌─ explore ─┐    │   │
         │           │    │   │
         ▼           │    │   │
    ┌─ locate ─┐     │    │   │  ← optional: targeted_grep for function
    │          │     │    │   │
    ▼          │     │    │   │
  read ────────┘     │    │   │
                     │    │   │
         ┌───────────┘    │   │
         ▼                │   │
    ┌─ integrity ──┐      │   │  ← MANDATORY: file hash check (implicit, GAP-1)
    │              │      │   │     auto-visited by edit handler
    ▼              │      │   │     warns on hash mismatch, never blocks (GAP-5)
  edit ────────────┘      │   │
         │                │   │
         ▼                │   │
       verify             │   │
         │                │   │
         ▼                │   │
    ┌─ record ──┐        │   │  ← MANDATORY: record_edit + record_test
    │           │        │   │     warns if skipped, never blocks (GAP-5)
    ▼           │        │   │
 TERMINAL ──────┘        │   │  ← tree signals completion in prescriptive_next
                         │   │
                         └───┘
Re-visits to any completed leaf are always allowed (GAP-2, GAP-9).
The tree guides through prescriptive_next, not access control.
```

### Leaf Types

| Leaf | Stage | Mandatory | What It Does | Warns If Skipped |
|------|-------|:---:|------|------|
| `recall` | think | ✅ | Queries DB: session history, pins, topology, last session summary. Session-scoped — one recall completes for all file trees (GAP-6). | — (first leaf) |
| `explore` | think | — | navigate() to understand file structure | "⚠ recall not yet visited. Proceeding without history." |
| `locate` | think | — | targeted_grep for specific function/pattern | — (optional) |
| `read` | think | — | partial_read or read_file | — (optional) |
| `integrity` | act | ✅ | File hash comparison. Auto-visited by edit handler (GAP-1). No explicit tool needed. | "⚠ integrity check pending. validate_edit() runs before edit." |
| `edit` | act | — | Make changes to the file | "⚠ read not yet completed. Read the file before editing." |
| `verify` | reflect | — | Run tests, compile checks | — (optional) |
| `record` | reflect | ✅ | record_edit + record_test. Marks tree complete. | "⚠ record not yet called. Task may appear incomplete in DB." |

**Key change (GAP-5):** The "Blocked Until" column is now "Warns If Skipped." The tree never blocks. All operations proceed — mandatory prereqs produce prescriptive warnings, not access denials.

### Task-Type: Observed, Not Declared (GAP-7)

**GAP-7 Resolution:** Task type is **output**, not input. The tree does not require a `task_type` parameter — it observes behavior through `_tool_to_leaf()` and adapts. The agent's tool calls ARE the behavior signal.

**All trees use the same generic sequence (GAP-2):**
```
recall → explore → locate → read → integrity → edit → verify → record → TERMINAL
```

No duplicate leaves. No hardcoded verify×2 or verify×3 patterns — those were **observed averages**, not requirements. The experiment data showed variability: some bug_fixes needed 1 verify, some needed 4. The tree adapts through content, not structure.

**How the tree adapts:**
1. **Visit counts track behavior** — agent verified 3 times? That's the real path, recorded for pheromone routes
2. **Prescriptive content varies** — a bug_fix VERIFY prescriptive says "run tests, check for regressions" while a function_add_small says "quick compile check" (GAP-8 adaptive prescriptives)
3. **Loop detection** — 3+ re-visits to same leaf triggers: "Already verified 3×. Consider: is another verify necessary?" (GAP-9)
4. **Recorded path becomes task type** — the actual leaf traversal is stored and used for instant replay

**Instant replay (GAP-14):** Repeated tasks are NOT a tree variant. When a previous session's recorded path matches the current task, Wave 3's instant replay (Lever 3) loads that path as a `suggested_plan`. The agent confirms or adapts. The mechanism is different from the tree's leaf validation.

---

## protocols/tree.py — Implementation Design

```python
"""
MCM Protocol — EML Tree (Fluid Gate)

The tree guides correct ordering of operations through prescriptive signals,
never blocking. Every MCP tool call validates against tree state and receives
prescriptive_next guidance. Enforcement is via information asymmetry —
the agent gets richer context when following the tree, not halted when it doesn't.

Key design decision (GAP-5 resolution): Redirect, never block.
The tree always returns allowed=True. Mandatory prereqs produce warnings,
not blocks. Round 1 proved blocking kills completion (0%).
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
    INTEGRITY = "integrity"   # Auto-visited by validate_edit(); no explicit tool
    EDIT = "edit"
    VERIFY = "verify"
    RECORD = "record"
    TERMINAL = "terminal"


class Stage(Enum):
    THINK = "think"
    ACT = "act"
    REFLECT = "reflect"


# Generic sequence — all trees use the same leaves (GAP-7: no task_type variants)
# Task type is OUTPUT (observed behavior), not INPUT (pre-declaration)
GENERIC_SEQUENCE = [
    LeafType.RECALL,
    LeafType.EXPLORE,
    LeafType.LOCATE,
    LeafType.READ,
    LeafType.INTEGRITY,   # Implicit — visited by validate_edit(), not by a tool
    LeafType.EDIT,
    LeafType.VERIFY,
    LeafType.RECORD,
]


@dataclass
class TreePosition:
    """Current position in the EML tree."""
    session_id: str                          # GAP-6: links trees to a session
    current_leaf: LeafType
    completed: List[LeafType]
    remaining: List[LeafType]
    stage: Stage
    file_path: str
    file_hash: Optional[str] = None
    hash_verified_at: Optional[float] = None
    unrecorded_changes: bool = False
    visit_counts: Dict[str, int] = field(default_factory=dict)  # GAP-7: behavior observation


@dataclass 
class TreeValidation:
    """Result of validating an operation against tree state.

    GAP-5: allowed is ALWAYS True. Blocking kills completion (Round 1: 0%).
    Enforcement is prescriptive, not access control.
    """
    allowed: bool  # Always True — redirect, never block
    reason: str = ""
    prescriptive_next: str = ""
    context_warning: Optional[str] = None
    context_health: float = 0.0


class EMLTreeProtocol:
    """Fluid EML tree — guides correct operation ordering through prescriptive signals.

    Enforcement mechanism (GAP-5): information asymmetry, not access control.
    The agent follows the tree because it provides richer context at each step,
    not because it's forced to. Skipping mandatory leaves degrades context quality,
    not halts progress.
    """

    def __init__(self, store, topology_protocol, knowledge_protocol, events_protocol, lifecycle_protocol):
        self.store = store
        self.topology = topology_protocol
        self.knowledge = knowledge_protocol
        self.events = events_protocol
        self.lifecycle = lifecycle_protocol                        # GAP-10: tree persistence
        self._active_trees: Dict[str, TreePosition] = {}
        self._session_turns_since_compress: int = 0                # GAP-11: session-level health
        self._session_context_health: float = 0.0

    # ── Tree Lifecycle ──────────────────────────────────────────────────

    def init_tree(self, file_path: str, session_id: str = "") -> TreePosition:
        """Create a new tree for a task.

        GAP-7: All trees use the same generic sequence. No task_type parameter.
        The tree observes behavior via _tool_to_leaf() and adapts prescriptive_next
        based on what the agent actually does. Task type is output, not input.

        GAP-10: On cold start, tries to load persisted tree state from lifecycle.
        Falls back to fresh tree if no saved state exists.
        """
        # Try loading persisted state first (GAP-10)
        if session_id and self.lifecycle:
            state = self.lifecycle.load_tree_state(session_id, file_path)
            if state:
                tree = self._deserialize_tree(state)
                self._active_trees[file_path] = tree
                return tree

        leaves = list(GENERIC_SEQUENCE)
        tree = TreePosition(
            session_id=session_id,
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

    # ── Session-Scoped Recall (GAP-6) ───────────────────────────────────

    def _mark_session_recall_complete(self, session_id: str):
        """When recall leaf completes, mark it done for ALL trees in this session.

        GAP-6: Recall is session-scoped. The agent calls get_session() once.
        All file trees in the same session share recall completion.
        Each file tree independently runs explore→locate→read→integrity→edit→verify→record.
        """
        for tree in self._active_trees.values():
            if tree.session_id == session_id and LeafType.RECALL not in tree.completed:
                tree.completed.append(LeafType.RECALL)

    # ── Operation Validation ────────────────────────────────────────────

    def validate_operation(self, tool_name: str, file_path: str,
                           args: dict = None) -> TreeValidation:
        """Validate operation against tree state. NEVER BLOCKS (GAP-5).

        Core contract:
        - All operations proceed — allowed is always True
        - Mandatory prereqs produce warnings, not blocks
        - prescriptive_next always tells the agent what the tree recommends next
        - context_warning carries enforcement signal when prereqs aren't met
        """
        tree = self._active_trees.get(file_path)
        if not tree:
            tree = self.init_tree(file_path)
            return TreeValidation(
                allowed=True,
                reason="Tree initialized",
                prescriptive_next="Call get_session() first. Search DB before code.",
                context_health=self._session_context_health
            )

        # Map tool to leaf type
        leaf = self._tool_to_leaf(tool_name)
        if not leaf:
            return TreeValidation(
                allowed=True,
                reason="Non-tree operation",
                context_health=self._session_context_health
            )

        # Check mandatory prerequisites — produces warnings, not blocks (GAP-5)
        warning = self._check_mandatory_prereqs(tree, leaf)
        prescriptive_next = ""

        # Track visit for behavior observation (GAP-7)
        key = leaf.value
        tree.visit_counts[key] = tree.visit_counts.get(key, 0) + 1

        # Handle re-visit vs advance
        if leaf not in tree.completed:
            # First visit — advance tree
            tree.completed.append(leaf)
            tree.remaining = [l for l in tree.remaining if l != leaf]

            # Session-scoped recall (GAP-6)
            if leaf == LeafType.RECALL and tree.session_id:
                self._mark_session_recall_complete(tree.session_id)

        # Update current leaf position
        tree.current_leaf = leaf
        tree.stage = self._leaf_stage(leaf)

        # Build prescriptive next step
        next_leaf = tree.remaining[0] if tree.remaining else None
        if next_leaf:
            prescriptive_next = self._prescriptive_for_leaf(next_leaf, tree)
        else:
            prescriptive_next = "🌲 Tree COMPLETE"

        # Combine prereq warnings with prescriptive
        if warning:
            prescriptive_next = warning + " " + prescriptive_next

        return TreeValidation(
            allowed=True,
            prescriptive_next=prescriptive_next,
            context_warning=warning,
            context_health=self._session_context_health
        )

    def validate_edit(self, file_path: str) -> TreeValidation:
        """Pre-edit integrity check — hash comparison. Never blocks (GAP-1 + GAP-5).

        GAP-1: This method IS the integrity leaf. It performs the hash check AND
        marks LeafType.INTEGRITY as completed. No separate integrity tool needed.

        GAP-5: Always returns allowed=True. Hash mismatch produces a warning
        in prescriptive_next, not a block. The agent proceeds with the edit
        and is guided to call record_edit afterwards.
        """
        tree = self._active_trees.get(file_path)
        if not tree:
            return TreeValidation(
                allowed=True,
                context_health=self._session_context_health
            )

        current_hash = self._file_hash(file_path)
        last_recorded_hash = self.events.get_last_recorded_hash(file_path)  # GAP-4: events, not store

        warning = ""
        if last_recorded_hash and current_hash != last_recorded_hash:
            tree.unrecorded_changes = True
            warning = (
                f"⚠ UNRECORDED CHANGES in {file_path}. Hash mismatch since last record_edit. "
                f"Proceeding, but call record_edit('{file_path}') immediately after this edit."
            )
        else:
            # Hash is clean — mark integrity as visited (GAP-1)
            if LeafType.INTEGRITY not in tree.completed:
                tree.completed.append(LeafType.INTEGRITY)
                tree.remaining = [l for l in tree.remaining if l != LeafType.INTEGRITY]
            tree.file_hash = current_hash
            tree.hash_verified_at = time.time()

        return TreeValidation(
            allowed=True,
            prescriptive_next=warning or f"integrity ✓. Edit {file_path}.",
            context_warning=warning or None,
            context_health=self._session_context_health
        )

    def mark_recorded(self, file_path: str):
        """After record_edit — update hash baseline."""
        tree = self._active_trees.get(file_path)
        if tree:
            tree.file_hash = self._file_hash(file_path)
            tree.unrecorded_changes = False
        # Persist after leaf advance (GAP-10)
        if tree and tree.session_id and self.lifecycle:
            self.lifecycle.save_tree_state(tree.session_id, file_path, self._serialize_tree(tree))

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

        Returns targeted, file-specific context. Replaces the broadcast model with
        "gate, don't dump" — the agent declares its target, the DB returns only
        that file's context.

        Returns:
        - session_history: last session edits, test results, active files
          (from lifecycle.get_last_session_summary() — GAP-3: new method)
        - related_pins: decisions, fragments, patterns matching this file
        - topology: file primitive, confidence, edit count
        - function_map: def/class line numbers for surgical reads
          (from topology.get_function_map() — GAP-3: new method)
        - pheromone_routes: successful paths for this task type
        - unrecorded_edits: files edited but not recorded
          (from events.get_unverified_edits() — GAP-3: new method)
        """
        topo = self.topology.classify(file_path) or {}
        pins = self.knowledge.search_pins(file_path, limit=5)
        events = self.events.get_file_history(file_path, limit=10)

        # Session history — from lifecycle, not store (GAP-3 method placement)
        last_session = self.lifecycle.get_last_session_summary() if self.lifecycle else {}

        # Unrecorded edits — from events, not store (GAP-3 method placement)
        unrecorded = self.events.get_unverified_edits() if self.events else []

        # Function map for surgical reads (GAP-3: new topology method)
        fn_map = self.topology.get_function_map(file_path) if self.topology else {}
        file_size = self.topology.get_file_size(file_path) if self.topology else self._file_size(file_path)

        return {
            "file": file_path,
            "stage": "recall",
            "topology": topo,
            "function_map": fn_map,
            "file_size": topo.get("line_count", file_size),
            "related_pins": pins,
            "recent_events": events[:5],
            "last_session": last_session,
            "unrecorded_edits": unrecorded,
            "recording_compliance": self._recording_health(),
            "prescriptive_next": "recall ✓. Next: navigate() to explore file structure."
        }

    def _recording_health(self) -> dict:
        """Session-level recording compliance — replaces plugin auto-hooks.
        
        Returns counts that the agent sees in every get_session() response:
        - edits_recorded / total_edits → compliance percentage
        - tests_recorded / total_tests → test coverage
        - unrecorded file list
        
        Healthy sessions maintain 100% compliance. The agent sees degradation
        and naturally calls record_edit to restore it — self-reinforcing.
        """
        edits = self.events.get_unverified_edits() if self.events else []
        return {
            "unrecorded_edits": len(edits),
            "unrecorded_files": [e.get("file_path", "?") for e in edits],
            "status": "healthy" if not edits else f"degraded ({len(edits)} unrecorded)"
        }

    # ── Context Health (Session-Level — GAP-11) ─────────────────────────

    def increment_turn(self):
        """Track turns at session level (GAP-11). Context window is shared across all operations."""
        self._session_turns_since_compress += 1
        self._session_context_health = min(1.0, self._session_turns_since_compress / 15)

    def _context_health_warning(self) -> Optional[str]:
        """Generate context health warning if approaching full (GAP-11: session-level)."""
        if self._session_context_health > 0.70:
            pct = int(self._session_context_health * 100)
            return f"⚠ Context: {pct}% full. Consider mcm_compress() soon."
        return None

    # ── Internal Helpers ────────────────────────────────────────────────

    def _tool_to_leaf(self, tool_name: str) -> Optional[LeafType]:
        """Map MCP tool to leaf type. No INTEGRITY tool — integrity is auto-visited by validate_edit() (GAP-1)."""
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

    def _check_mandatory_prereqs(self, tree: TreePosition, leaf: LeafType) -> Optional[str]:
        """Check if mandatory prerequisites are met. Returns warning string, NOT a block (GAP-5).

        GAP-5: Never returns a leaf type to block on. Returns a user-visible warning
        that gets prepended to prescriptive_next. The operation ALWAYS proceeds.

        GAP-16: Degraded mode — if a prereq can't complete (DB down, network issue),
        the warning informs but operations continue.
        """
        if leaf == LeafType.EXPLORE and LeafType.RECALL not in tree.completed:
            return "⚠ recall not yet visited. Call get_session() for DB context. Proceeding without history — risk of stale context."
        if leaf == LeafType.EDIT:
            warnings = []
            if LeafType.READ not in tree.completed:
                warnings.append("⚠ read not yet completed. Read the file before editing.")
            if LeafType.INTEGRITY not in tree.completed:
                # Integrity is auto-visited by validate_edit() — this should rarely trigger
                warnings.append("⚠ integrity check pending. validate_edit() will run before edit.")
            return " ".join(warnings) if warnings else None
        return None

    def _prescriptive_for_leaf(self, leaf: LeafType, tree: TreePosition) -> str:
        """Adaptive prescriptive — varies based on context (GAP-8).

        GAP-8: Absorbs reasoning.py's adaptive capabilities. Prescriptives adapt
        based on context health, visit counts, integrity warnings, and behavior patterns.
        """
        base = {
            LeafType.RECALL: "EML: recall. Query DB first: get_session(), pin_search(), then navigate().",
            LeafType.EXPLORE: "EML: explore. navigate() to check topology and function map.",
            LeafType.LOCATE: "EML: locate. targeted_grep for the function name.",
            LeafType.READ: f"EML: read. partial_read({tree.file_path}, start, end) for the insertion point.",
            LeafType.INTEGRITY: "EML: integrity. File hash check. Proceed with edit if hash is clean.",
            LeafType.EDIT: f"EML: edit. Make changes, then record_edit({tree.file_path}) immediately.",
            LeafType.VERIFY: "EML: verify. run_command to test.",
            LeafType.RECORD: "EML: record. record_edit() → record_test(). Then task is complete.",
        }.get(leaf, "")

        # Adaptive layer (GAP-8 + GAP-9 loop detection)
        if self._session_context_health > 0.85:
            base += " ⚠ Context near full. Complete current leaf, then mcm_compress()."

        verify_count = tree.visit_counts.get("verify", 0)
        if leaf == LeafType.VERIFY and verify_count > 1:
            base += f" Already verified {verify_count}x. Consider: is another verify necessary?"

        edit_count = tree.visit_counts.get("edit", 0)
        if leaf == LeafType.EDIT and edit_count > 2:
            base += " Multiple edits detected. Consider: are all changes correct?"

        if tree.unrecorded_changes:
            base += f" ⚠ Unrecorded changes. Call record_edit('{tree.file_path}') to sync."

        return base

    # ── Persistence (GAP-10) ────────────────────────────────────────────

    def _serialize_tree(self, tree: TreePosition) -> dict:
        """Serialize tree state for lifecycle persistence."""
        return {
            "session_id": tree.session_id,
            "file_path": tree.file_path,
            "current_leaf": tree.current_leaf.value,
            "completed": [l.value for l in tree.completed],
            "remaining": [l.value for l in tree.remaining],
            "stage": tree.stage.value,
            "file_hash": tree.file_hash,
            "hash_verified_at": tree.hash_verified_at,
            "unrecorded_changes": tree.unrecorded_changes,
            "visit_counts": tree.visit_counts,
        }

    def _deserialize_tree(self, state: dict) -> TreePosition:
        """Restore tree from persisted state."""
        return TreePosition(
            session_id=state["session_id"],
            current_leaf=LeafType(state["current_leaf"]),
            completed=[LeafType(l) for l in state["completed"]],
            remaining=[LeafType(l) for l in state["remaining"]],
            stage=Stage(state["stage"]),
            file_path=state["file_path"],
            file_hash=state.get("file_hash"),
            hash_verified_at=state.get("hash_verified_at"),
            unrecorded_changes=state.get("unrecorded_changes", False),
            visit_counts=state.get("visit_counts", {}),
        )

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
```

---

## How the Tree Guides (Redirects, Never Blocks)

**Core philosophy (GAP-5):** The tree enforces through **information asymmetry**, not access control. An agent that skips recall doesn't get blocked — it just doesn't get the useful context (session history, related pins, function map). An agent that skips integrity doesn't get blocked — it just accumulates hash mismatch warnings. The natural consequence of skipping mandatory leaves is degraded context quality, not halted progress.

This is what worked in the experiments: the agent follows the tree because the tree provides value at each step, not because it's forced to. Round 1 proved blocking kills completion (0%).

### 1. File Hash Integrity (No Silent Edit Drift) — GAP-1

```
Before edit: tree.validate_edit(file_path)
  → compares current file hash vs last recorded hash (from events.get_last_recorded_hash())
  → if mismatch: allowed=True, prescriptive_next warns:
    "⚠ UNRECORDED CHANGES in auth.py. Hash mismatch since last record_edit.
     Proceeding, but call record_edit('auth.py') immediately after this edit."
  → if clean: marks LeafType.INTEGRITY as completed, edit proceeds silently
  
After edit: tree.mark_recorded(file_path)
  → stores new baseline hash
  → persists tree state via lifecycle.save_tree_state()
  
Before navigate: recall context returns unverified_edits list
  → flags unrecorded edits across ALL files (from events.get_unverified_edits())
```

**Why integrity is an implicit leaf (GAP-1):** No MCP tool maps to LeafType.INTEGRITY. The integrity check lives in `validate_edit()`, which IS the integrity leaf — it performs the hash check AND marks the leaf as completed. The edit handler in `mcp.py` calls both `validate_operation()` and `validate_edit()`. This mirrors what worked in the experiments: post-hoc hash comparison without an explicit integrity step.

### 2. DB-First Recall (Never Skip History) — GAP-6

```
First operation on any file:
  tree.validate_operation("navigate", file)
  → if recall not visited: allowed=True, warning prepended to prescriptive_next:
    "⚠ recall not yet visited. Call get_session() for DB context. 
     Proceeding without history — risk of stale context."
  → prescriptive_next: "EML: explore. navigate() to check topology and function map."

Agent calls get_session() — recall context is returned:
  - last session summary (from lifecycle.get_last_session_summary())
  - related pins and decisions (from knowledge.search_pins())
  - topology and function map (from topology.classify() + topology.get_function_map())
  - unrecorded edits across project (from events.get_unverified_edits())
  
Session-scoped recall (GAP-6): When recall completes in one file's tree,
all file trees in the same session are marked as recall-complete.
Each file tree independently runs explore→locate→read→integrity→edit→verify→record.
```

### 3. Prescriptive Next Step (Every Response)

```
After every operation:
  response.prescriptive_next = "EML: explore ✓. Next: targeted_grep for function name."
  response.context_health = "55% full"
  
Adaptive layer (GAP-8):
  - Context >85%: "⚠ Context near full. Complete current leaf, then mcm_compress()."
  - Verify×3+: "Already verified 3x. Consider: is another verify necessary?"
  - Unrecorded changes: "⚠ Unrecorded changes. Call record_edit() to sync."
  
Agent never wonders "what do I do next?" — the tree tells it.
```

### 4. Post-Completion Detection

```
After record_test("pass") + tree is complete:
  tree.mark_terminal(file_path)
  
Any subsequent navigate/read on this file:
  tree.validate_operation("navigate", file) 
  → returns "🌲 Tree COMPLETE. Task is done." (still allowed)
```

### 5. Context Health (Agent-Controlled Pruning) — GAP-11

```
Every tool call: tree.increment_turn()  # session-level, not per-file
  response.context_health: 55%, 70%, 85%, 95%...

Agent sees the fill percentage in every response.
Decides when to mcm_compress() — fully agent-controlled.
No automatic pruning, no hooks required.
```

### 6. Multi-File Coordination — GAP-6

```
Session = task. One session = one task.
TreePosition.session_id links all file trees to the session.

When recall completes for one file:
  → _mark_session_recall_complete(session_id)
  → ALL file trees in the session get RECALL marked as completed

After recall, each file tree independently runs:
  explore → locate → read → integrity → edit → verify → record
```

### 7. Behavior Observation — GAP-7, GAP-9

```
The tree IS the behavior recognizer:
  - _tool_to_leaf() maps every tool call to a leaf
  - visit_counts track per-leaf frequency
  - _prescriptive_for_leaf() adapts based on observed patterns
  - Loop detection (3+ re-visits): escalates warnings
  - Recorded path becomes task type for instant replay (GAP-14)
```

### 8. Native Tool Bypass — GAP-12

```
The tree can't see native client tools (bash, read_file via client). Instead:

1. MCM tools are the attractive path — they return prescriptive_next, DB context,
   session history, and function maps. Native tools return raw data only.
   Agents naturally prefer MCM tools because they give richer context.

2. Integrity leaf is the safety net — if the agent uses a native edit,
   the next MCM tool call triggers a hash check:
   "⚠ File changed outside MCM. Call record_edit() to sync."

3. Recall context warns upfront: "Use MCM tools (navigate, record_edit)
   for full context tracking."
```

### 9. Degraded Mode — GAP-16

```
If a mandatory prereq can't complete (DB down, network issue):
  → tree warns but allows operations to proceed
  → "⚠ recall not available (DB error). Proceeding in degraded mode."
  → No "escape hatch" needed — the tree never blocks (GAP-5)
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

The tree's prescriptive guidance makes `get_session()` the attractive first step — no platform injection needed. The tree warns when `navigate()` is called before recall, and the prescriptive_next guides the agent to call `get_session()` first. This flips the model from **"here's everything upfront"** to **"tell me what you're working on, I'll tell you what you need."**

**Key methods and their domain placement (GAP-3, GAP-4):**

| Method | Domain Protocol | Purpose |
|--------|:---:|---|
| `get_last_session_summary()` | `lifecycle.py` | Queries sessions table for last N sessions' edits, test results, active files |
| `get_unverified_edits()` | `events.py` | Queries code_events for files with edits but no corresponding record_edit event |
| `get_function_map(file_path)` | `topology.py` | Parse file for def/class line numbers, return function-level topology |
| `get_file_size(file_path)` | `topology.py` | File size is topology metadata |
| `get_last_recorded_hash(file_path)` | `events.py` | Queries code_events detail field for last recorded file hash |
| `get_file_history(file_path)` | `events.py` | ✅ Already exists — ready to use |
| `classify(file_path)` | `topology.py` | ✅ Already exists — ready to use |
| `search_pins(file_path)` | `knowledge.py` | ✅ Already exists — ready to use |

### New Session Startup Flow

```
Agent starts session on any MCP client
  ↓
Agent describes task — tries to call navigate("auth.py")
  ↓
  tree.validate_operation("navigate", "auth.py")
  → allowed: True (never blocks, GAP-5)
  → prescriptive_next: "⚠ recall not yet visited. Call get_session() for DB context.
    Proceeding without history — risk of stale context.
    EML: explore. navigate() to check topology and function map."
  ↓
Agent calls get_session()          ← 250 tokens (LEAN)
  ├─ NBL string (50 tokens)       — same compact vector, unchanged
  ├─ Last session summary          — "edited auth.py, test passed, confidence 0.85"
  ├─ Recording compliance          — "healthy — 0 unrecorded edits" (always present)
  ├─ Unverified edits count        — "2 files have unrecorded changes"
  ├─ Tree state                    — "stage=think, leaf=recall"
  ├─ prescriptive_next             — "recall ✓. Next: navigate()"
  └─ context_health                — "0%"
  ↓
Agent calls navigate("auth.py")    ← 350 tokens (RICH, file-specific)
  ├─ Topology for auth.py only     — primitive, confidence, line count, edit count
  ├─ Function map                  — line numbers of every def/class (GAP-3: topology.get_function_map())
  ├─ Recent events for auth.py     — last edit, last test result (events.get_file_history())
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

## MCP Client Configuration — Optimized by Experiment Data

The MCM SDK registers as an MCP server via standard client configuration. Tool descriptions follow the **prescriptive format proven in 264 experiments** (EML_VS_JSON_ANALYSIS.md): state what the tool does, when to use it, and what comes next.

### Registration Config (One-Time Setup)

The SDK registers as **MCM-EML** to avoid conflict with the original MCM SDK.

#### Command Code

```
{
  "mcpServers": {
    "MCM-EML": {
      "command": "python",
      "args": ["-m", "mcm.mcp"],
      "cwd": "/path/to/your/project"
    }
  }
}
```

#### OpenCode

```
{
  "mcpServers": {
    "MCM-EML": {
      "command": "python",
      "args": ["-m", "mcm.mcp"],
      "cwd": "/path/to/your/project",
      "env": {
        "MCM_HOME": "/path/to/your/project/.commandcode"
      }
    }
  }
}
```

#### Claude Desktop / Cursor / Generic

```
{
  "mcpServers": {
    "MCM-EML": {
      "command": "python",
      "args": ["-m", "mcm.mcp"],
      "cwd": "/path/to/your/project"
    }
  }
}
```

### Tool Descriptions (Optimized from Experiment Data)

Each description is ~15-30 tokens. The format follows the proven prescriptive pattern: what → when → next.

| Tool | Leaf | Description |
|------|------|-------------|
| `get_session` | RECALL | "Query DB for session state, recording compliance, last session summary, and tree position. Call at session start before any file operation." |
| `navigate` | EXPLORE | "Get file topology: function map, line numbers, confidence, pheromone routes. navigate returns everything needed to locate insertion points — no need to call read_file after." |
| `pin_search` | RECALL | "Search PiNs for decisions, patterns, and context related to a file or topic." |
| `mcm_recall` | RECALL | "Recall specific detail from memory graph after compression. Use for recovering context." |
| `targeted_grep` | LOCATE | "Search file for specific function/pattern. Returns matching lines with line numbers." |
| `partial_read` | READ | "Read specific line range of a file. Use after navigate or targeted_grep to get exact context around your target." |
| `read_file` | READ | "Read full file contents (redirected to DB-native topology for files >100 lines). Prefer navigate + partial_read for targeted context." |
| `edit_file` | EDIT | "Make a targeted edit (old→new replacement). Call record_edit immediately after every edit." |
| `write_file` | EDIT | "Write new file contents. Call record_edit immediately after." |
| `run_command` | VERIFY | "🔴 ONE verify is enough. Run tests or syntax checks. Do NOT call run_command repeatedly — after verification passes, proceed to record_test." |
| `record_edit` | RECORD | "Record a file edit in the DB. Stores file hash for integrity tracking. Call immediately after every edit_file or write_file." |
| `record_test` | RECORD | "Record a test result. A 'pass' result marks this file's tree as complete. The task is DONE after this." |
| `mcm_compress` | (health) | "Save state and compress context. Call when context_health shows >80%. Returns compact NBL. Use mcm_recall to recover afterward." |
| `pin_add` | (knowledge) | "Save a decision, pattern, or knowledge fragment to the DB. Use after completing a task to persist what you learned." |
| `pin_list` | (knowledge) | "List existing PiNs with optional type filtering." |

### Design Decisions (Backed by Experiment Data)

| Decision | Data Source | Why |
|----------|-------------|-----|
| `run_command` anti-loop warning | 50.6% of all calls are verification (264 experiments) | The #1 token waste is re-verification. "ONE verify is enough" halves wasted reflect cycles |
| `navigate` says "no need to call read_file" | navigate returns function map + line numbers (Round 9) | 12.6% of calls are read_file. Replacing full reads with topology saves 25.8% tokens |
| `record_edit` says "immediately after every edit" | Only 5.9% of calls are record_edit (264 experiments) | Recording is undersized in current behavior. "Immediately" makes it a paired action |
| `record_test` says "task is DONE" | 39.4% failure rate from post-completion spirals | The completion signal must be explicit. "DONE" prevents re-verification |
| `partial_read` positioned before `read_file` | 80-90% natural adoption of precision tools | Agents prefer surgical reads when available. List order guides toward efficiency |
| `get_session` says "before any file operation" | Tree's recall leaf gates exploration | Prescriptive ordering: DB first, filesystem second |
| No `eml_tree_call` exposed | 0% adoption across 240+ experiments | The agent never used native EML format. Individual tool calls are the proven interface |
| Descriptions are ~15-30 tokens each | Tool responses are 73% of all tokens | Optimizing the config saves single-digit tokens; optimizing tool responses saves thousands |

---

## Recording Compliance — Replacing Plugin Hooks with Prescriptive Chain

**The problem you flagged:** Without the OpenCode plugin's `tool.execute.after` hook that auto-called `record_edit` after every edit, will the agent consistently record its edits? Warnings are passive — what makes recording actually happen?

**What already works:** The current SDK's `mcp.py` handlers return `suggested_next` after every tool call:

```
record_edit  → suggested_next: "Run tests to verify, then call record_test(file, 'pass')"
record_test  → suggested_next: "If task complete: pin_add() → mcm_compress()"
pin_add      → suggested_next: "Continue with your task"
```

This chain is proven — the mcm-plugin (`mcm-plugin.ts`) calls `kyudo` at session start/compress, and the agent recalls with `mcm_recall` after compress. The tree doesn't replace this chain — it **augments it** with tree position, context health, recording compliance, and integrity warnings.

**How the tree strengthens it:** Not by auto-recording, but by making recording the agent's natural completion instinct.

### The Mechanism

```
After every edit → mcp.py handler response format (Step 1.3):

┌─────────────────────────────────────────────────────────┐
│ 🔴 RECORD REQUIRED: record_edit('auth.py')              │  ← prescriptive_next FIRST
│                                                         │
│ Edit applied to auth.py (lines 120-145)                 │  ← edit confirmation
│                                                         │
│ Tree: edit ✓ → next: verify. run_command to test.       │  ← tree position
│ Health: 1 unrecorded edit                               │  ← recording compliance
└─────────────────────────────────────────────────────────┘
```

The prescriptive_next is the **first text** the agent reads — always visible, never buried. After edit, it says "record_edit now." After verify, it says "record_test now." After record, it says "task complete."

### Self-Reinforcing Recording Loop

```
Agent calls get_session() at any point:
  └─ recording_compliance: { "unrecorded_edits": 3, "status": "degraded" }
     ↓
Agent sees: "Session health: degraded — 3 unrecorded edits"
     ↓
Agent's natural response: call record_edit() to restore health to "healthy"
     ↓
Next get_session() → recording_compliance: { "status": "healthy" }
     ↓
Agent learns: recording = healthy session. Skipping = degraded session.
```

### Why This Works (Experimental Evidence)

| Experiment Finding | How the Tree Applies It |
|---|---|
| Agents follow prescriptive guidance (Exp 32: zero re-reads) | Prescriptive_next is the FIRST text in every response |
| Completion dependence drives recording (harness required record_edit to finish) | Tree's terminal leaf only activates after record → task stays "incomplete" |
| Agents prefer healthy state (Round 5: context health signals reduced token waste) | Recording compliance is a visible session metric the agent wants to maintain |
| Blocking kills behavior (Round 1: 0% completion) | Recording is never forced — it's incentivized through health visibility |
| **Existing suggested_next chain** | Current mcp.py already chains: `record_edit → record_test → pin_add → compress`. Tree augments (doesn't replace) this proven chain with tree position + recording health. |

---

## mcp.py Handler Integration — Vulnerability Analysis

The mcp.py rewrite is the **highest-risk implementation step** because every tool handler needs modification. A missed handler means the tree doesn't advance for that leaf.

### Handler Risk Matrix (Resolved by Wrapper)

The wrapper architecture (Wave 1 steps 1.2-1.4) eliminates per-handler risk. The risks below are documented for context — the single `_handle_tool()` dispatch wrapper handles all of them in one place. Handler code is unchanged.

| Handler | Risk | Paired Ops | What Could Go Wrong (If No Wrapper) |
|---------|:---:|:---:|---|
| `get_session` | 🔴 High | `tree.build_recall_context()` | Redesign: tree state + NBL + recording_compliance. Old broadcast format must be replaced. Wrong format = agent misses tree position. |
| `navigate` | 🟡 Medium | `tree.validate_operation()` | Already well-structured. Existing `suggested_next` already guides to edit. Tree adds `explore ✓` position. |
| `record_edit` | 🔴 High | `validate_operation()` + **`mark_recorded()`** | **Paired operation**: must call mark_recorded() to update integrity hash. Missing it = perpetual "unrecorded changes" warning. |
| `record_test` | 🔴 High | `validate_operation()` + **`mark_terminal()`** | **Paired operation**: must call mark_terminal() on pass. Missing it = tree never completes = agent keeps working on done task. |
| `edit_file` | 🟡 Medium | `validate_edit()` (integrity) | Hash comparison. Windows encoding bugs (CRLF, UTF-8) can cause false mismatches. |
| `run_command` | 🟢 Low | `validate_operation()` | Anti-loop warning in prescriptive_next. Straightforward. |
| `pin_add/search/list` | 🟢 Low | `validate_operation()` (recall) | Non-tree operations mostly. Returns allowed=True with position unchanged. |
| `targeted_grep/partial_read/read_file` | 🟢 Low | `validate_operation()` | Straightforward. Tree advances through explore/locate/read leaves. |
| `mcm_compress` | 🟡 Medium | Checkpoint save | Non-tree operation. Context health updated. Must not block mid-task. |
| `mcm_recall` | 🟢 Low | `validate_operation()` (re-visit) | Re-visit recall leaf. Tree position unchanged. |
| `write_file` | 🟡 Medium | Same as edit_file | Existing handler uses record_create for new files. Tree treats as EDIT leaf. |

### Shared Risks (All Handlers)

| Risk | Impact | Mitigation |
|------|--------|------------|
| **Response format inconsistency** | Some handlers prepend prescriptive_next, some don't → agent gets inconsistent guidance | Single `_format_response()` helper used by every handler |
| **Exception swallowing** | Tree validation raises exception → caught too broadly → agent never sees error → silent degradation | Redirect: exceptions caught, tree degrades gracefully, error logged |
| **Tree state desync** | Handler calls validate_operation but response fails → tree advanced in memory, agent didn't see result | Transactional: advance tree only after response succeeds |
| **Missing the paired call** | record_edit missing mark_recorded() or record_test missing mark_terminal() → integrity/tree broken silently | Code review checklist. Wave 1.5 regression suite catches both |

### Why mcp.py Is the Weakest Link — Resolved by Wrapper Architecture

The original plan had per-handler tree calls spread across 12 handlers × 5 components = 50+ integration points. One missed `mark_recorded()` silently breaks integrity for an entire session.

**Resolution:** The single `_handle_tool()` dispatch wrapper (Wave 1 steps 1.2-1.4) collapses 50 integration points → **1**. The wrapper handles tree validation before every execution, paired operations after, and response formatting — all in one place. Individual handlers are unchanged and don't know the tree exists.

**Confidence: 83% → ~95%** after wrapper. Wave 1.5 still runs 24-task regression suite to validate end-to-end.

### What `get_session()` Returns for Recording Health

```
get_session() response:
  ├─ NBL: "stage=think, leaf=recall"
  ├─ Last session: "edited auth.py, test passed, confidence 0.85"
  ├─ Recording compliance: "healthy — 0 unrecorded edits"     ← ALWAYS PRESENT
  │   OR: "degraded — 3 unrecorded edits (auth.py, db.py, config.py)"
  ├─ prescriptive_next: "recall ✓. Next: navigate()"
  └─ context_health: "0%"
```

The recording compliance metric never disappears. Every `get_session()` returns it. The agent can't escape seeing the degradation. It becomes a persistent signal, just like the plugin's hook was — but visible, not automatic.

This creates a **verifiable loop**: the agent calls get_session(), sees recording health, acts to restore it by calling record_edit, verifies it's healthy on next get_session(). No hooks needed because the agent's own check-in creates the accountability.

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
| `protocols/lifecycle.py` | + `compress_with_prescription()` auto-creates PiN, + `get_last_session_summary()` (GAP-3), + `save_tree_state()` / `load_tree_state()` for tree persistence (GAP-10) |
| `protocols/events.py` | + `get_unverified_edits()` (GAP-3), + `get_last_recorded_hash(file_path)` (GAP-4), + missing-args recovery, + `suggest_instant_replay()` |
| `protocols/knowledge.py` | + relevance scoring, + make `search_memory()` primary |
| `protocols/nbl.py` | + tree state flags in NBL vector (position 34, GAP-20) |
| `protocols/topology.py` | + `get_file_size()`, + `get_function_map()` (GAP-3) |
| `mcp.py` | + single `_handle_tool()` dispatch wrapper — tree validation before every execution, paired operations after, response formatting. **Zero changes to existing handler logic.** Existing `suggested_next` chain (`record_edit → record_test → pin_add → compress`) preserved untouched. Tree augments from outside via wrapper. |

---

## What Gets Created

| File | Purpose |
|------|---------|
| `mcm/protocols/tree.py` | **Centerpiece.** Fluid gate EML tree — validates every operation (never blocks), enforces ordering via prescriptive guidance, tracks integrity through hash comparison, signals context health. |
| `mcm/protocols/cache.py` | CachedCoordinateStore — transparent cache for deterministic results |
| `mcm/protocols/plan_executor.py` | `submit_plan` with SQLite SAVEPOINT checkpoint recovery (returns failure context, not atomic rollback — GAP-15) |
| `adapters/` directory | Optional platform hook adapters (4 files, ~30 lines each) |

---

## Implementation Order (3 Waves)

### Wave 1: Tree Protocol + Core Enforcement (First)
The tree is the foundation — everything else depends on it.

| Step | File | Action |
|------|------|--------|
| 1.1 | NEW `mcm/protocols/tree.py` | Implement EMLTreeProtocol with fluid gate validation, recall context, adaptive prescriptives |
| 1.2 | `mcm/mcp.py` | Add single `_handle_tool()` dispatch wrapper — one entry point that calls `tree.validate_operation()` before every tool execution, handles paired operations (`mark_recorded()`, `mark_terminal()`) after execution, and formats every response with `prescriptive_next`. **Zero changes to existing handler logic.** |
| 1.3 | `mcm/mcp.py` | Add `_format_tree_response()` — prepends `prescriptive_next` as first text, appends `context_health`. Used by wrapper only. Existing `suggested_next` chain in handlers is preserved untouched. |
| 1.4 | `mcm/mcp.py` | Add `_extract_file()` — maps tool name → file_path from arguments. Simple mapping for `navigate`, `edit_file`, `write_file`, `record_edit`, `record_test`, `partial_read`, `read_file`, `targeted_grep` (~15 lines). |
| 1.5 | `mcm/protocols/topology.py` | Add `get_file_size()`, `get_function_map()` for recall context |
| 1.6 | `mcm/protocols/lifecycle.py` | Add `compress_with_prescription()` |
| 1.7 | `mcm/protocols/lifecycle.py` | Add `get_last_session_summary()` — queries sessions table for last N sessions (GAP-3) |
| 1.8 | `mcm/protocols/events.py` | Add `get_unverified_edits()` — queries code_events for edit-without-record patterns (GAP-3) |
| 1.9 | `mcm/protocols/events.py` | Add `get_last_recorded_hash()` — queries code_events detail field for last recorded hash (GAP-4) |
| 1.10 | `mcm/protocols/lifecycle.py` | Add `save_tree_state()` / `load_tree_state()` for tree persistence across server restarts (GAP-10) |

### Wave 1.5: Regression Validation (GAP-18)

**GAP-18 Resolution:** Before proceeding to Wave 2, run the existing 24-task experiment suite against tree-enabled SDK. Compare completion rates and token costs against Round 11 baseline. If any task regresses, fix before proceeding.

| Step | File | Action |
|------|------|--------|
| 1.5.1 | `bootstrap/experiment.py` | Run all 24 tasks (A-X) with tree as MCP backend |
| 1.5.2 | Analysis | Compare completion rate and token cost vs Round 11 baseline |
| 1.5.3 | Fix | Resolve any regressions before Wave 2 proceeds |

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
| 2.7 | `mcm/protocols/actions/workflow.json` | Rewrite with generic EML tree sequences (no task-type variants — GAP-7) |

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
| 5 | **Tree as guidance, adapters as optional** | Tree works for every MCP client via prescriptive redirection (never blocks). Adapters add auto-recording for platforms with hooks. (GAP-5: redirect, never block) |
| 6 | **Agent-controlled pruning** | Tree signals session-level context health (GAP-11). Agent decides when to compress. No automatic pruning. |
| 7 | **Task type is output, not input** | All trees use the same generic sequence. The tree observes behavior via `_tool_to_leaf()` and visit counts. Recorded path becomes task type for instant replay. (GAP-7) |
| 9 | **Prescriptive_next is always text-visible** | Prepended as first text in every MCP tool response. Never in a separate JSON field that clients might not render. The agent always reads the tree's guidance. |
| 10 | **Recording compliance replaces plugin hooks** | Plugin auto-recorded via `tool.execute.after`. Tree makes recording health a persistent, visible session metric. Agent sees degradation and restores it. Self-reinforcing, not automatic. |

---

## What the Tree Fixes (Was Broken, Now Enforced)

| Was Broken | How Tree Fixes It |
|-----------|-------------------|
| Agent edits file, forgets record_edit → DB stale | `validate_edit()` hash check warns: "⚠ Unrecorded changes. Call record_edit() after this edit." Edit proceeds (never blocked). Warning clears on record_edit. (GAP-1) |
| Agent skips DB, goes straight to filesystem grep | `recall` prescriptive: "⚠ recall not yet visited. Call get_session() for DB context." Explore proceeds but degraded. Rich DB context incentivizes recall. (GAP-5) |
| Agent doesn't see session history | `recall` context: returns last session summary, recent events, related pins. Targeted per-file, not broadcast. (GAP-6) |
| Agent re-reads after compress | Prescriptive recall: "ALREADY EDITED: file.py. Do NOT re-edit." in every recall response. |
| Agent re-verifies after completion | `terminal` leaf: subsequent navigate/read returns "🌲 Tree COMPLETE. Task is done." Still allowed. |
| Context fills up silently | `context_health` in every response: 70%, 85%, 95%. Agent sees fill and compresses. Session-level tracking (GAP-11). |
| No DB-first workflow guidance | Tree prescriptive_next guides recall→explore sequence. Information asymmetry (richer context from DB) makes following the tree self-rewarding. |
| Server restart loses tree state | lifecycle.py persists tree state after every leaf advance. Cold start resumes from saved state. (GAP-10) |
| Multi-file tasks uncoordinated | session_id on TreePosition. One recall completes for all file trees in session. Each file tree runs independently after. (GAP-6) |
| Native tool bypass breaks tracking | MCM tools return richer context (prescriptive_next, DB data). Integrity hash check catches non-MCM edits as warnings. (GAP-12) |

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

### Token Savings Projection (GAP-17: No Double-Counting)

Savings categorized into independent groups. Guidance-related savings (tree + prescriptive + prescriptive recall) and I/O-related savings (caching OR submit_plan, not both) don't double-count.

| Change | Reduction | Cumulative | Group | Status |
|--------|----------|------------|-------|--------|
| Baseline | 78,000 avg | 78,000 | — | Measured R11 |
| + Tree guidance (recall, prescriptive, prescriptive recall) | ~20K | 58,000 | Guidance | **PROVEN** Exp 32,33 |
| + Adaptive prescriptives (context-aware, GAP-8) | ~6K | 52,000 | Guidance | **PROVEN** reasoning.py saved ~40% |
| + Cached I/O responses | ~16K | 36,000 | I/O | Designed L2 |
| + Instant replay (repeated tasks) | ~26K | <10,000 | Plan | Designed L3 |

**Realistic targets (GAP-17):** ~34K per novel task. <10K for repeated tasks with instant replay. Cached I/O and submit_plan are mutually exclusive I/O savings — caching reduces per-turn token responses; submit_plan reduces turns. Both achieve similar absolute savings through different mechanisms.

---

*Plan generated from 71+ live experiments across 11 rounds, 3 models, 24 tasks.*
*Primary source: EML_SDK_IMPROVEMENT_REPORT.md*

---

## 🛑 IMPLEMENTATION STOP MARKER — 2026-05-07

**Wave 1.1 COMPLETE:** `mcm/protocols/tree.py` created (450 lines, all key methods)
**Wave 1.2-1.4 COMPLETE:** `mcm/mcp.py` dispatch wrapper integrated (`_handle_tool`, `_get_tree`, `_extract_file`, `_format_tree_response`)
**NEXT:** Wave 1.5 (topology methods) after post-rosetta adjustments are integrated

**Open items below this marker are unapplied to code — review before continuing.**

---

# Post-Rosetta Adjustments & Enhancements

**Date:** 2026-05-07
**Context:** After architecture review of the EML Tree Rosetta, these adjustments
fill gaps in medium-file handling, re-edit paths, recording prerequisites, NBL encoding,
plan-first execution, instant replay, and Windows compatibility.

---

## A1. Medium-File `read_file` Redirection (Fix for B, C, D 0% Completion)

**Problem:** Round 9 showed 0% completion on medium-file (~250-line) tasks. The agent
ignores DB-native topology and reads the entire file via `read_file`, leading to
confusion and missed deadlines.

**Adjustment:**
- In the `read_file` handler (inside the wrapper's dispatch), when the target file's
  size (from `topology.get_file_size(file)`) is >50 lines and ≤500 lines, the response
  **must not** return raw file contents. Instead return:
  - Function topology from `topology.get_function_map(file)` with line numbers
  - Truncated first 50 lines (for context)
  - Prominent redirection message:
    ```
    ⚠️  This file is {N} lines. The DB has function topology available.
        Use targeted_grep("function_name") to find specific insertion points.
        Use partial_read(start, end) to read only the relevant section.
        Full file read is not recommended for files >50 lines.
    ```
- Files ≤50 lines: `read_file` returns full content (unchanged)
- Files >500 lines: existing DB-native redirection via `navigate()` is sufficient;
  `read_file` returns topology + truncated content as above

**Implementation:** Redirection, not a block. Agent can still call `partial_read` for
specific sections. Goal: prevent accidental full-file consumption.

**Expected Impact:** Medium-file refactors → ≥80% completion (matches large-file tasks)

---

## A2. Re-Edit Path After Failed Verification / `record_test(fail)`

**Problem:** The state diagram shows `VERIFY → RECORD → TERMINAL` but doesn't define
what happens when verification fails. Refactors stall — agent can't fix failing imports
and never reaches a passing `record_test`.

**Adjustment:**
- When `run_command` returns exit code ≠ 0, `prescriptive_next` says:
  ```
  Tests failed. Correct the issue in <file> (edit_file) and re-verify.
  ```
  Tree position stays in `VERIFY` (or cycles to `EDIT`), visit count incremented.

- When `record_test("file", "fail")` is called, the wrapper does **not** advance to
  TERMINAL. Instead:
  ```
  record_test() indicated failure. Re-edit <file> and ensure tests pass
  before recording a 'pass'.
  ```
  Tree position stays at REFLECT or transitions to EDIT.

- Terminal leaf reached **only** when `record_test("file", "pass")` is called.

**State Diagram Update:**
```
VERIFY (test passes) → RECORD → TERMINAL
VERIFY (test fails)  → EDIT    (re-edit)
RECORD (record_test fail) → EDIT (re-edit)
```

---

## A3. `record_edit` Prerequisite for Terminal State

**Problem:** Historical data shows agents sometimes call `record_test` without first
calling `record_edit`, skipping structured edit event recording. This breaks recording
compliance, making edits untraceable.

**Adjustment:**
- Tree requires `record_edit` for the edited file **before** `record_test` can advance
  to TERMINAL for that file.
- When `record_test` is called and no `record_edit` exists for the same file in the
  current session, the wrapper returns:
  ```
  ⚠️  No record_edit found for this file. Call record_edit("file.py") first,
      then record_test("file.py", "pass").
  ```
  Tree position is **not** advanced to TERMINAL.

**Implementation:** Wrapper queries `events.get_last_recorded_edit(session_id, file)`
before calling `mark_terminal()`. If None, responds with guidance.

**Expected Impact:** Recording compliance → 100% for all completed tasks.

---

## A4. NBL `tree_stage` Encoding (Position 34)

**Problem:** The plan mentions `tree_stage` at NBL position 34 but doesn't define
its enumeration values.

**Adjustment — fixed integer encoding:**

| Value | Stage Name | Meaning |
|-------|------------|---------|
| 0 | UNINITIALIZED | Cold start, no recall done |
| 1 | RECALL | `get_session()` called, session context loaded |
| 2 | EXPLORE | File navigated, topology known |
| 3 | LOCATE | Target function located via grep / partial read |
| 4 | READ | Insertion point read |
| 5 | EDIT | Changes made (`edit_file` / `write_file`) |
| 6 | VERIFY | Tests run |
| 7 | RECORD | `record_edit` + `record_test(pass)` complete; TERMINAL |

- NBL updated at each tree advancement by the wrapper via `nbl.set_tree_stage(session_id, stage_value)`
- On cold start, `get_session()` loads last session's NBL and uses tree_stage to
  reconstruct recall context and suggest next leaf

---

## A5. `submit_plan` Tool — Plan-First Execution (Wave 2)

**Problem:** Turn-by-turn execution wastes tokens on endless tool-response round-trips.
The agent knows the ideal EML tree sequence but has no way to execute it atomically.

**Adjustment:**
- New MCP tool: `submit_plan(plan: List[Operation])`
- `Operation` dict: `{"op": "navigate", "file": "..."}`, `{"op": "edit_file", ...}`, etc.
- Wrapper validates the plan:
  1. Each operation checked against EML tree grammar (valid path: RECALL→EXPLORE→LOCATE→READ→EDIT→VERIFY→RECORD)
  2. Spiral detection (≤2 consecutive verify leaves)
  3. If validation fails, rejected with specific guidance
- If valid, plan executed as batch with single consolidated response:
  - Per-edit results and verification
  - Final tree state: TERMINAL if all steps succeeded
- Agent receives one message; no further turns needed

**Expected Impact:** 10-14 turn tasks (~70K tokens) → 1-2 turns (~15-20K tokens).
**60-70% token reduction** for standard completion patterns.

**Implementation Note:** Plan execution must respect same tree advancement and
persistence calls (`mark_recorded`, `mark_terminal`).

---

## A6. Instant Replay from DB (Exponential Lever 2)

**Problem:** Many tasks are repeated (same file, same function pattern). Agent
rediscovers the same successful path each time. DB now stores complete EML trees
for completed tasks.

**Adjustment:**
- When `get_session()` runs, check `experiment_runs` for previously completed run
  with same `task_class`, same `target_file`, completion status = 1
- If found with stored `eml_tree`, response includes:
  ```
  📋 Instant replay available: This task was completed in 12 turns / 60K tokens
     on 2026-05-05. Call replay_task("<task_hash>") to execute the proven path.
  ```
- New tool `replay_task(task_hash)`:
  1. Retrieves stored EML tree
  2. Validates against current file state (insertion point still empty, no conflicts)
  3. Executes sequence as batch (similar to `submit_plan`)
  4. Returns verification report, marks tree TERMINAL
- If file state changed (function exists, lines shifted), replay aborted with
  guidance to proceed manually

**Expected Impact:** Repeated tasks → near-zero token cost (one `replay_task` call).

---

## A7. `python3` → `python` Translation on Windows

**Problem:** All refactor verification steps use `python3`, which fails on Windows
(where the command is `python`). This single issue caused the majority of refactor
stalls in Rounds 6-9.

**Adjustment:**
- In `run_command` handler, before executing the command, apply platform-aware
  translation:
  - If OS is Windows, replace `python3` with `python`
  - If command starts with `cd some/path && python3 ...`, transform to
    `cd some/path && python ...`
- Translation happens transparently in MCP server; agent never needs to know

**Expected Impact:** Windows refactors become as reliable as Linux/macOS.

---

## A8. Revised Tree Lifecycle

```
RECALL → EXPLORE → LOCATE → READ → INTEGRITY → EDIT → VERIFY
                  ↑                              │
                  │ (verify fails)               │ (verify passes)
                  └──────────────────────────────┘
                                     │
                                     ▼
                                  RECORD (record_edit required)
                                     │
                                     ▼
                               record_test(pass)
                                     │
                                     ▼
                                  TERMINAL
```

**Key rules:**
- `record_test(fail)` loops back to **EDIT**
- `record_test` without prior `record_edit` for same file → guidance, stays in RECORD
- Medium-file `read_file` redirection ensures READ stage uses precision tools
- `submit_plan` and `replay_task` shortcut the entire lifecycle

---

## Updated Implementation Waves

| Wave | Changes |
|------|---------|
| **Wave 1** | Core Rosetta + medium-file redirection (A1) + re-edit path (A2) + `record_edit` prerequisite (A3) + `python3` fix (A7) + lifecycle revision |
| **Wave 1.5** | 24-task regression, confirm completion → ~95% |
| **Wave 2** | `submit_plan` (A5) + Instant replay (A6) + NBL `tree_stage` encoding (A4) |
| **Wave 3** | Adapters, polishing |

---

## 📍 IMPLEMENTATION RESUME POINT

**Stopped after:** Wave 2 core items complete
**Completed:**
- Wave 1.1: `mcm/protocols/tree.py` — fluid gate EML tree (450 lines)
- Wave 1.2-1.4: `mcm/mcp.py` — dispatch wrapper with prescriptive_next + context_health
- Wave 1.5-1.9: `topology.py`, `events.py`, `lifecycle.py` protocol methods
- Wave 1.10: `lifecycle.py` (save/load_tree_state)
- A7: `run_command` MCM tool with `python3` → `python` Windows translation
- A1: `read_file` MCM tool with medium-file redirection
- A2: Re-edit path after failed verify / record_test(fail)
- A3: record_edit prerequisite before record_test → TERMINAL
- Wave 1.5 integration test: 25/25 PASS
- Wave 2.1: `mcm/protocols/cache.py` — ResponseCache with TTL + invalidation
- Wave 2.2: `client.py` + `mcp.py` cache integration (check before dispatch, save after)
- A5: `submit_plan` MCP tool — plan validation + batch execution
- A4: NBL `tree_stage` encoding — position 34, `set_tree_stage()` in wrapper
- A6: Instant replay — `suggest_instant_replay()` in events.py + `replay_task` tool
- Wave 2.3: `knowledge.py` `_score_pin` → coordinate-aware (recency +12, file_confidence +8, edit_freq +5, permanent +3)
- Wave 2.4: `knowledge.py` `search_memory` confirmed primary (docstring updated)
- Wave 2.5: `events.py` missing-args recovery — auto-store `file_hash` in record(), auto-infer `covers_files` in record_test()
- `lifecycle.py` tree_state column auto-create + load try/except
- Integration test: 21/21 PASS (rerun after Wave 2.3-2.5)

**Next steps:** Wave 3 (adapters — opencode.js, claude-code.py, cursor.py, generic.py) OR Wave 1.5 live (test against real MCP client)
**Branch:** `phase5-eml-tree` in `C:\Users\midas\mcm-sdk-phase5`
**Commit:** `397fa84` (Wave 2.3-2.5: knowledge scoring + events recovery + lifecycle fix)

