"""Fix lifecycle.save_tree_state — auto-add tree_state column if missing."""
import sys

path = r"C:\Users\midas\mcm-sdk-phase5\mcm\protocols\lifecycle.py"
with open(path, "r", encoding="utf-8") as f:
    content = f.read()

old = """    def save_tree_state(self, session_id: str, file_path: str, tree_state: dict):
        \"\"\"Persist tree state as JSON in sessions table (alongside NBL).\"""
        import json as _json
        serialized = _json.dumps(tree_state)
        with self.store._conn() as conn:
            conn.execute(
                "UPDATE sessions SET tree_state = ? WHERE session_id = ?",
                (serialized, session_id),
            )"""

new = """    def save_tree_state(self, session_id: str, file_path: str, tree_state: dict):
        \"\"\"Persist tree state as JSON in sessions table (alongside NBL).\"""
        import json as _json
        serialized = _json.dumps(tree_state)
        with self.store._conn() as conn:
            try:
                conn.execute(
                    "UPDATE sessions SET tree_state = ? WHERE session_id = ?",
                    (serialized, session_id),
                )
            except Exception:
                # Column may not exist yet — create it
                conn.execute("ALTER TABLE sessions ADD COLUMN tree_state TEXT")
                conn.execute(
                    "UPDATE sessions SET tree_state = ? WHERE session_id = ?",
                    (serialized, session_id),
                )"""

content = content.replace(old, new)

old2 = """    def load_tree_state(self, session_id: str, file_path: str) -> dict:
        \"\"\"Load persisted tree state or None on cold start.\"""
        with self.store._conn() as conn:"""

new2 = """    def load_tree_state(self, session_id: str, file_path: str) -> dict:
        \"\"\"Load persisted tree state or None on cold start.\"""
        import json as _json
        with self.store._conn() as conn:
            try:
                row = conn.execute(
                    "SELECT tree_state FROM sessions WHERE session_id = ?",
                    (session_id,),
                ).fetchone()
                if row and row.get("tree_state"):
                    return _json.loads(row["tree_state"])
            except Exception:
                pass"""

content = content.replace(old2, new2)

with open(path, "w", encoding="utf-8") as f:
    f.write(content)
print("lifecycle.py patched: tree_state auto-create column, fixed load_tree_state")
