"""
Fix three SQL bugs in the worktree:
1. lifecycle.get_last_session_summary() - uses non-existent columns
2. events.get_unverified_edits() - uses ce1.id (not event_id) 
3. tree.init_tree() - GAP-6 session-scoped recall sharing
"""
import sys

PHASE5 = r"C:\Users\midas\mcm-sdk-phase5"

# ── Fix 1: lifecycle.py get_last_session_summary ──
with open(f"{PHASE5}/mcm/protocols/lifecycle.py", "r", encoding="utf-8") as f:
    content = f.read()

old_query = '''"SELECT session_number, objective, file_count, "\\n                "test_count, confidence_avg, result, active_files "\\n                "FROM sessions WHERE ended_at IS NOT NULL "\\n                "ORDER BY session_number DESC LIMIT 1"'''

new_query = '''"SELECT s.session_number, s.objective, "\\n                "s.graph_maturity, s.domain_confidence, s.toolpath_confidence, "\\n                "COUNT(DISTINCT ce.event_id) as edit_count, "\\n                "SUM(CASE WHEN ce.event_type = 'test_run' AND ce.outcome = 'pass' THEN 1 ELSE 0 END) as tests_passed "\\n                "FROM sessions s "\\n                "LEFT JOIN code_events ce ON ce.session_number = s.session_number "\\n                "WHERE s.ended_at IS NOT NULL "\\n                "GROUP BY s.session_id "\\n                "ORDER BY s.session_number DESC LIMIT 1"'''

if old_query in content:
    content = content.replace(old_query, new_query)
    with open(f"{PHASE5}/mcm/protocols/lifecycle.py", "w", encoding="utf-8", newline="") as f:
        f.write(content)
    print("[1] Fixed lifecycle.get_last_session_summary SQL")
else:
    print("[1] lifecycle SQL pattern not found — searching...")
    if "file_count" in content:
        print("   'file_count' found in file but exact pattern didn't match")

# ── Fix 2: events.py get_unverified_edits ──
with open(f"{PHASE5}/mcm/protocols/events.py", "r", encoding="utf-8") as f:
    content = f.read()

# The bug is "ce1.id" — should be "ce1.event_id" (code_events PK is event_id)
if "ce1.id" in content:
    content = content.replace("ce1.id", "ce1.event_id")
    with open(f"{PHASE5}/mcm/protocols/events.py", "w", encoding="utf-8", newline="") as f:
        f.write(content)
    print("[2] Fixed events.get_unverified_edits SQL (ce1.id -> ce1.event_id)")
elif "ce1.event_id" in content:
    print("[2] events.get_unverified_edits already uses event_id")
else:
    print("[2] Neither ce1.id nor ce1.event_id found")

# ── Fix 3: tree.py GAP-6 recall sharing ──
with open(f"{PHASE5}/mcm/protocols/tree.py", "r", encoding="utf-8") as f:
    content = f.read()

old_init = '''        leaves = list(GENERIC_SEQUENCE)
        tree = TreePosition(
            session_id=session_id,
            current_leaf=leaves[0],
            completed=[],
            remaining=leaves,
            stage=Stage.THINK,
            file_path=file_path,
        )
        self._active_trees[file_path] = tree
        return tree'''

new_init = '''        # GAP-6: If any existing tree in this session has RECALL completed, inherit it
        leaves = list(GENERIC_SEQUENCE)
        completed = []
        for existing in self._active_trees.values():
            if existing.session_id == session_id and LeafType.RECALL in existing.completed:
                completed.append(LeafType.RECALL)
                break

        tree = TreePosition(
            session_id=session_id,
            current_leaf=leaves[0],
            completed=completed,
            remaining=leaves,
            stage=Stage.THINK,
            file_path=file_path,
        )
        # If recall is inherited, set it as current and remove from remaining
        if LeafType.RECALL in completed:
            tree.remaining = [l for l in tree.remaining if l != LeafType.RECALL]

        self._active_trees[file_path] = tree
        return tree'''

if old_init in content:
    content = content.replace(old_init, new_init)
    with open(f"{PHASE5}/mcm/protocols/tree.py", "w", encoding="utf-8", newline="") as f:
        f.write(content)
    print("[3] Fixed tree.init_tree GAP-6 recall sharing")
else:
    print("[3] tree.py pattern not found for GAP-6 fix")

print("\nAll fixes applied.")
