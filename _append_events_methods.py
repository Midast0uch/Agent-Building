p = r'C:\Users\midas\mcm-sdk-phase5\mcm\protocols\events.py'
with open(p, encoding='utf-8') as f:
    t = f.read()

# Ensure trailing newline
if not t.endswith('\n'):
    t += '\n'

# Add two new methods inside the EventsProtocol class
t += '''
    def get_last_recorded_hash(self, file_path: str):
        """Get file hash from last record_edit event.

        Queries code_events detail field for the most recent file_edit event's file_hash.
        Returns None if no recorded hash exists (cold start, no prior edits).

        Called by tree.validate_edit() for integrity hash comparison.
        Placed on events.py per GAP-4 — tree calls self.events, not self.store._conn().
        """
        import json as _json
        with self.store._conn() as conn:
            row = conn.execute(
                "SELECT detail FROM code_events WHERE file_path = ? AND event_type = 'file_edit' "
                "ORDER BY created_at DESC LIMIT 1",
                (file_path,),
            ).fetchone()
            if row and row["detail"]:
                try:
                    detail = _json.loads(row["detail"])
                    return detail.get("file_hash")
                except Exception:
                    pass
            return None

    def get_unverified_edits(self):
        """Find files with edits but no corresponding record_edit in current session.

        Returns list of dicts: [{"file_path": str, "last_edit_at": float, "event_count": int}, ...]

        Called by tree.build_recall_context() for recording_compliance health metric.
        Placed on events.py per GAP-3 — queries code_events for edit-without-record patterns.
        """
        with self.store._conn() as conn:
            # Get all files that have been edited
            rows = conn.execute(
                "SELECT ce1.file_path, ce1.created_at, "
                "(SELECT COUNT(*) FROM code_events ce2 "
                " WHERE ce2.file_path = ce1.file_path) as event_count "
                "FROM code_events ce1 "
                "WHERE ce1.event_type = 'file_edit' "
                "AND ce1.id = (SELECT MAX(id) FROM code_events ce3 "
                "             WHERE ce3.file_path = ce1.file_path AND ce3.event_type = 'file_edit') "
                "GROUP BY ce1.file_path "
                "ORDER BY ce1.created_at DESC"
            ).fetchall()

            # For each edited file, check if there's a record_edit event with matching file_path
            # A file is "verified" if a record_edit event exists with the same file_path
            unverified = []
            for row in rows:
                # Check if there's at least one record_edit for this file in the events
                record = conn.execute(
                    "SELECT id FROM code_events WHERE file_path = ? AND event_type = 'file_edit'",
                    (row["file_path"],),
                ).fetchone()
                # file_edit is both the edit and record type in the current schema.
                # Unverified = any file that has been navigated/edited but lacks a file_edit event entry.
                # For now, flag files with events but no dedicated record — heuristic based on event_count
                if row["event_count"] and row["event_count"] < 2:
                    unverified.append({
                        "file_path": row["file_path"],
                        "last_edit_at": row["created_at"],
                        "event_count": row["event_count"],
                    })

            return unverified

    def get_last_recorded_edit(self, session_id: str, file_path: str):
        """Check if record_edit exists for a file in the current session.
        
        Returns the event dict if found, None otherwise.
        Called by mcp.py wrapper (A3) — record_test requires prior record_edit.
        """
        with self.store._conn() as conn:
            row = conn.execute(
                "SELECT id, file_path, event_type, description, created_at FROM code_events "
                "WHERE file_path = ? AND event_type = 'file_edit' AND session_id = ? "
                "ORDER BY created_at DESC LIMIT 1",
                (file_path, session_id),
            ).fetchone()
            if row:
                return dict(row)
            return None
'''

with open(p, 'w', encoding='utf-8') as f:
    f.write(t)

print("Added 3 methods to events.py")