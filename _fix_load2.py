"""Fix lifecycle.py: wrap load_tree_state SQL in try/except."""
path = r"C:\Users\midas\mcm-sdk-phase5\mcm\protocols\lifecycle.py"
with open(path, "r", encoding="utf-8") as f:
    content = f.read()

old = """        import json as _json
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
            return None"""

new = """        import json as _json
        with self.store._conn() as conn:
            try:
                row = conn.execute(
                    "SELECT tree_state FROM sessions WHERE session_id = ?",
                    (session_id,),
                ).fetchone()
                if row and row["tree_state"]:
                    return _json.loads(row["tree_state"])
            except Exception:
                pass
            return None"""

if old in content:
    content = content.replace(old, new)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    print("load_tree_state patched: try/except around SQL")
else:
    print("OLD NOT FOUND - printing the actual block:")
    # Print lines starting from def load_tree_state through the return None
    lines = content.split('\n')
    printing = False
    for i, l in enumerate(lines):
        if 'def load_tree_state' in l:
            printing = True
        if printing:
            print(f"{i+1}|{l}")
        if printing and 'return None' in l:
            break
