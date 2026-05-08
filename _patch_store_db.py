"""Patch SDK store.py — add create_if_missing parameter, fail loudly on missing DB."""

SRC = r"C:\Users\midas\mcm-sdk-phase5\mcm\store.py"
with open(SRC, "r", encoding="utf-8") as f:
    c = f.read()

# === Modify __init__ to add create_if_missing ===
old = '''    def __init__(self, db_path: str):
        self.db_path = db_path
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._persistent_conn: sqlite3.Connection | None = None
        self._init_db()'''

new = '''    def __init__(self, db_path: str, create_if_missing: bool = False):
        self.db_path = os.path.abspath(db_path)
        # NEVER silently create a database in MCP server mode
        if not os.path.isfile(self.db_path):
            if not create_if_missing:
                raise FileNotFoundError(
                    f\"Database not found: {self.db_path}\\n\"
                    \"Create one first, or use --db to specify the correct path.\"
                )
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._persistent_conn: sqlite3.Connection | None = None
        self._init_db()'''

c = c.replace(old, new)

with open(SRC, "w", encoding="utf-8", newline="") as f:
    f.write(c)

print("store.py patched successfully")
