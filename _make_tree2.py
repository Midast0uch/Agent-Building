"""Script to create mcm/protocols/tree.py - full version"""
import os

lines = []
lines.append('''"""
MCM Protocol - EML Tree (Fluid Gate)

The tree guides correct ordering of operations through prescriptive signals,
never blocking. Every MCP tool call validates against tree state and receives
prescriptive_next guidance. Enforcement is via information asymmetry -
the agent gets richer context when following the tree, not halted when it doesn't.

Key design decision (GAP-5 resolution): Redirect, never block.
The tree always returns allowed=True. Mandatory prereqs produce warnings,
not blocks. Round 1 proved blocking kills completion (0%%).
The tree IS the plan, the checkpoint, and the audit trail.
"""

import json
import time
import hashlib
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any
from enum import Enum

from ..store import CoordinateStore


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


GENERIC_SEQUENCE = [
    LeafType.RECALL,
    LeafType.EXPLORE,
    LeafType.LOCATE,
    LeafType.READ,
    LeafType.INTEGRITY,
    LeafType.EDIT,
    LeafType.VERIFY,
    LeafType.RECORD,
]


@dataclass
class TreePosition:
    """Current position in the EML tree."""
    session_id: str
    current_leaf: LeafType
    completed: List[LeafType]
    remaining: List[LeafType]
    stage: Stage
    file_path: str
    file_hash: Optional[str] = None
    hash_verified_at: Optional[float] = None
    unrecorded_changes: bool = False
    visit_counts: dict = field(default_factory=dict)


@dataclass
class TreeValidation:
    """Result of validating an operation against tree state."""
    allowed: bool
    reason: str = ""
    prescriptive_next: str = ""
    context_warning: Optional[str] = None
    context_health: float = 0.0


class EMLTreeProtocol:
    """Fluid EML tree - guides correct operation ordering through prescriptive signals."""

    def __init__(self, store, topology_protocol=None, knowledge_protocol=None,
                 events_protocol=None, lifecycle_protocol=None):
        self.store = store
        self.topology = topology_protocol
        self.knowledge = knowledge_protocol
        self.events = events_protocol
        self.lifecycle = lifecycle_protocol
        self._active_trees: Dict[str, TreePosition] = {}
        self._session_turns_since_compress: int = 0
        self._session_context_health: float = 0.0

    def init_tree(self, file_path: str, session_id: str = "") -> TreePosition:
        """Create a new tree for a task."""
        if session_id and self.lifecycle:
            try:
                state = self.lifecycle.load_tree_state(session_id, file_path)
                if state:
                    tree = self._deserialize_tree(state)
                    self._active_trees[file_path] = tree
                    return tree
            except Exception:
                pass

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
        return self._active_trees.get(file_path)

    def _mark_session_recall_complete(self, session_id: str):
        if not session_id:
            return
        for tree in self._active_trees.values():
            if tree.session_id == session_id and LeafType.RECALL not in tree.completed:
                tree.completed.append(LeafType.RECALL)

    def validate_operation(self, tool_name: str, file_path: str,
                           args: dict = None) -> TreeValidation:
        """Validate operation against tree state. NEVER BLOCKS."""
        tree = self._active_trees.get(file_path)
        if not tree:
            tree = self.init_tree(file_path)
            return TreeValidation(
                allowed=True,
                reason="Tree initialized",
                prescriptive_next="Call get_session() first. Search DB before code.",
                context_health=self._session_context_health
            )

        leaf = self._tool_to_leaf(tool_name)
        if not leaf:
            return TreeValidation(
                allowed=True,
                reason="Non-tree operation",
                context_health=self._session_context_health
            )

        warning = self._check_mandatory_prereqs(tree, leaf)
        prescriptive_next = ""

        key = leaf.value
        tree.visit_counts[key] = tree.visit_counts.get(key, 0) + 1

        if leaf not in tree.completed:
            tree.completed.append(leaf)
            tree.remaining = [l for l in tree.remaining if l != leaf]
            if leaf == LeafType.RECALL and tree.session_id:
                self._mark_session_recall_complete(tree.session_id)

        tree.current_leaf = leaf
        tree.stage = self._leaf_stage(leaf)

        next_leaf = tree.remaining[0] if tree.remaining else None
        if next_leaf:
            prescriptive_next = self._prescriptive_for_leaf(next_leaf, tree)
        else:
            prescriptive_next = "TREE COMPLETE"

        if warning:
            prescriptive_next = warning + " " + prescriptive_next

        return TreeValidation(
            allowed=True,
            prescriptive_next=prescriptive_next,
            context_warning=warning,
            context_health=self._session_context_health
        )

    def validate_edit(self, file_path: str) -> TreeValidation:
        """Pre-edit integrity check. Never blocks."""
        tree = self._active_trees.get(file_path)
        if not tree:
            return TreeValidation(allowed=True, context_health=self._session_context_health)

        current_hash = self._file_hash(file_path)
        last_recorded_hash = None
        if self.events:
            try:
                last_recorded_hash = self.events.get_last_recorded_hash(file_path)
            except Exception:
                pass

        warning = ""
        if last_recorded_hash and current_hash != last_recorded_hash:
            tree.unrecorded_changes = True
            warning = (
                f"WARNING: UNRECORDED CHANGES in {file_path}. "
                f"Hash mismatch since last record_edit. "
                f"Proceeding, but call record_edit('{file_path}') immediately after this edit."
            )
        else:
            if LeafType.INTEGRITY not in tree.completed:
                tree.completed.append(LeafType.INTEGRITY)
                tree.remaining = [l for l in tree.remaining if l != LeafType.INTEGRITY]
            tree.file_hash = current_hash
            tree.hash_verified_at = time.time()

        return TreeValidation(
            allowed=True,
            prescriptive_next=warning or f"integrity OK. Edit {file_path}.",
            context_warning=warning or None,
            context_health=self._session_context_health
        )

    def mark_recorded(self, file_path: str):
        tree = self._active_trees.get(file_path)
        if tree:
            tree.file_hash = self._file_hash(file_path)
            tree.unrecorded_changes = False
        if tree and tree.session_id and self.lifecycle:
            try:
                self.lifecycle.save_tree_state(
                    tree.session_id, file_path, self._serialize_tree(tree)
                )
            except Exception:
                pass

    def mark_terminal(self, file_path: str):
        tree = self._active_trees.get(file_path)
        if tree:
            tree.current_leaf = LeafType.TERMINAL
            tree.stage = Stage.REFLECT
            tree.completed.append(LeafType.TERMINAL)
            tree.remaining = []

    def is_complete(self, file_path: str) -> bool:
        tree = self._active_trees.get(file_path)
        return tree is not None and LeafType.TERMINAL in tree.completed

    def build_recall_context(self, file_path: str) -> dict:
        topo = self.topology.classify(file_path) if self.topology else {}
        pins = []
        if self.knowledge:
            try:
                pins = self.knowledge.search_pins(file_path, limit=5)
            except Exception:
                pass

        events = []
        if self.events:
            try:
                events = self.events.get_file_history(file_path, limit=10)
            except Exception:
                pass

        last_session = {}
        if self.lifecycle:
            try:
                last_session = self.lifecycle.get_last_session_summary()
            except Exception:
                pass

        unrecorded = []
        if self.events:
            try:
                unrecorded = self.events.get_unverified_edits()
            except Exception:
                pass

        fn_map = {}
        if self.topology:
            try:
                fn_map = self.topology.get_function_map(file_path)
            except Exception:
                pass

        file_size = 0
        if self.topology:
            try:
                file_size = self.topology.get_file_size(file_path)
            except Exception:
                pass

        return {
            "file": file_path,
            "stage": "recall",
            "topology": topo,
            "function_map": fn_map,
            "file_size": topo.get("line_count", file_size),
            "related_pins": pins,
            "recent_events": events[:5] if events else [],
            "last_session": last_session,
            "unrecorded_edits": unrecorded,
            "recording_compliance": self._recording_health(),
            "prescriptive_next": "recall OK. Next: navigate() to explore file structure."
        }

    def _recording_health(self) -> dict:
        edits = []
        if self.events:
            try:
                edits = self.events.get_unverified_edits()
            except Exception:
                pass
        return {
            "unrecorded_edits": len(edits) if edits else 0,
            "unrecorded_files": [e.get("file_path", "?") for e in edits] if edits else [],
            "status": "healthy" if not edits else f"degraded ({len(edits) if edits else 0} unrecorded)"
        }

    def increment_turn(self):
        self._session_turns_since_compress += 1
        self._session_context_health = min(1.0, self._session_turns_since_compress / 15)

    def reset_context_health(self):
        self._session_turns_since_compress = 0
        self._session_context_health = 0.0

    def _context_health_warning(self) -> Optional[str]:
        if self._session_context_health > 0.70:
            pct = int(self._session_context_health * 100)
            return f"WARNING: Context: {pct}%% full. Consider mcm_compress() soon."
        return None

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
            "mcm_compress": None,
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
        if leaf == LeafType.EXPLORE and LeafType.RECALL not in tree.completed:
            return (
                "WARNING: recall not yet visited. Call get_session() for DB context. "
                "Proceeding without history - risk of stale context."
            )
        if leaf == LeafType.EDIT:
            warnings = []
            if LeafType.READ not in tree.completed:
                warnings.append(
                    "WARNING: read not yet completed. Read the file before editing."
                )
            if LeafType.INTEGRITY not in tree.completed:
                warnings.append(
                    "WARNING: integrity check pending. validate_edit() will run before edit."
                )
            return " ".join(warnings) if warnings else None
        return None

    def _prescriptive_for_leaf(self, leaf: LeafType, tree: TreePosition) -> str:
        base = {
            LeafType.RECALL: "EML: recall. Query DB first: get_session(), pin_search(), then navigate().",
            LeafType.EXPLORE: "EML: explore. navigate() to check topology and function map.",
            LeafType.LOCATE: "EML: locate. targeted_grep for the function name.",
            LeafType.READ: f"EML: read. partial_read({tree.file_path}, start, end) for the insertion point.",
            LeafType.INTEGRITY: "EML: integrity. File hash check. Proceed with edit if hash is clean.",
            LeafType.EDIT: f"EML: edit. Make changes, then record_edit({tree.file_path}) immediately.",
            LeafType.VERIFY: "EML: verify. run_command to test.",
            LeafType.RECORD: "EML: record. record_edit() -> record_test(). Then task is complete.",
        }.get(leaf, "")

        if self._session_context_health > 0.85:
            base += " WARNING: Context near full. Complete current leaf, then mcm_compress()."

        verify_count = tree.visit_counts.get("verify", 0)
        if leaf == LeafType.VERIFY and verify_count > 1:
            base += (
                f" Already verified {verify_count}x. Consider: is another verify necessary?"
            )

        edit_count = tree.visit_counts.get("edit", 0)
        if leaf == LeafType.EDIT and edit_count > 2:
            base += " Multiple edits detected. Consider: are all changes correct?"

        if tree.unrecorded_changes:
            base += (
                f" WARNING: Unrecorded changes. Call record_edit('{tree.file_path}') "
                f"to sync."
            )

        return base

    def _serialize_tree(self, tree: TreePosition) -> dict:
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
''')

with open('mcm/protocols/tree.py', 'w', encoding='utf-8') as f:
    f.write(''.join(lines))
print(f'Created tree.py: {len("".join(lines))} bytes')
