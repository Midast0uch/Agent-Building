"""Fix lifecycle.py: auto-add tree_state column."""
path = r"C:\Users\midas\mcm-sdk-phase5\mcm\protocols\lifecycle.py"
with open(path, "r", encoding="utf-8") as f:
    content = f.read()

marker = "serialized = _json.dumps(tree_state)\n            conn.execute(\n                \"UPDATE sessions SET tree_state = ? WHERE session_id = ?\",\n                (serialized, session_id),\n            )"

replacement = """serialized = _json.dumps(tree_state)
            try:
                conn.execute(
                    "UPDATE sessions SET tree_state = ? WHERE session_id = ?",
                    (serialized, session_id),
                )
            except Exception:
                conn.execute("ALTER TABLE sessions ADD COLUMN tree_state TEXT")
                conn.execute(
                    "UPDATE sessions SET tree_state = ? WHERE session_id = ?",
                    (serialized, session_id),
                )"""

if marker in content:
    content = content.replace(marker, replacement)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    print("lifecycle.py patched: auto-create tree_state column")
else:
    # try to find any line with serialized = 
    lines = content.split('\n')
    for i, l in enumerate(lines):
        if 'serialized = _json.dumps(tree_state)' in l:
            print(f"Found at line {i+1}: {l}")
    print("MARKER NOT FOUND - need different match")
