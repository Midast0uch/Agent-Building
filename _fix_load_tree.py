"""Fix lifecycle.py: load_tree_state auto-handles missing column."""
path = r"C:\Users\midas\mcm-sdk-phase5\mcm\protocols\lifecycle.py"
with open(path, "r", encoding="utf-8") as f:
    content = f.read()

# Find the load_tree_state block
marker = "        import json as _json\n        with self.store._conn() as conn:\n            row = conn.execute(\n                \"SELECT tree_state FROM sessions WHERE session_id = ?\",\n                (session_id,),\n            ).fetchone()\n            if row and row[\"tree_state\"]:\n                return _json.loads(row[\"tree_state\"])"

replacement = """        import json as _json
        with self.store._conn() as conn:
            try:
                row = conn.execute(
                    "SELECT tree_state FROM sessions WHERE session_id = ?",
                    (session_id,),
                ).fetchone()
                if row and row["tree_state"]:
                    return _json.loads(row["tree_state"])
            except Exception:
                pass"""

if marker in content:
    content = content.replace(marker, replacement)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    print("lifecycle.py patched: load_tree_state try/except")
else:
    print(f"MARKER NOT FOUND")
    lines = content.split('\n')
    for i, l in enumerate(lines):
        if 'def load_tree_state' in l:
            for j in range(i, i+20):
                print(f"{j+1}|{lines[j]}")
            break
