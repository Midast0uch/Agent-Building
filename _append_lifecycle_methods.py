p = r'C:\Users\midas\mcm-sdk-phase5\mcm\protocols\lifecycle.py'
with open(p, encoding='utf-8') as f:
    t = f.read()

if not t.endswith('\n'):
    t += '\n'

t += '''
    def get_last_session_summary(self):
        """Return summary of last completed session (GAP-3).

        Queries sessions table for the most recent session with ended_at set.
        Returns dict with: session_number, objective, file_count, test_count,
        confidence_avg, result — or empty dict if no prior session.

        Called by tree.build_recall_context() for recall leaf context.
        Placed on lifecycle.py — sessions table is lifecycle's domain (GAP-3).
        """
        with self.store._conn() as conn:
            row = conn.execute(
                "SELECT session_number, objective, file_count, "
                "test_count, confidence_avg, result, active_files "
                "FROM sessions WHERE ended_at IS NOT NULL "
                "ORDER BY session_number DESC LIMIT 1"
            ).fetchone()
            if row:
                return dict(row)
            return {}

    def save_tree_state(self, session_id: str, file_path: str, tree_state: dict):
        """Persist tree state as JSON in sessions table (GAP-10).

        Called after every leaf advance via tree.mark_recorded().
        Stores tree position, completed leaves, file hash, and visit counts.
        Survives MCP server restarts.
        """
        import json as _json
        with self.store._conn() as conn:
            serialized = _json.dumps(tree_state)
            conn.execute(
                "UPDATE sessions SET tree_state = ? WHERE session_id = ?",
                (serialized, session_id),
            )

    def load_tree_state(self, session_id: str, file_path: str):
        """Load persisted tree state from sessions table (GAP-10).

        Returns deserialized dict or None on cold start / missing state.
        Called by tree.init_tree() before creating a fresh tree.
        """
        import json as _json
        with self.store._conn() as conn:
            row = conn.execute(
                "SELECT tree_state FROM sessions WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            if row and row["tree_state"]:
                try:
                    return _json.loads(row["tree_state"])
                except Exception:
                    pass
            return None
'''

with open(p, 'w', encoding='utf-8') as f:
    f.write(t)

print("Added 3 methods to lifecycle.py")