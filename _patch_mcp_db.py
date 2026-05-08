"""Patch SDK mcp.py — add _resolve_db_path, startup prompt, MCM_DB_PATH support."""

SRC = r"C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py"
with open(SRC, "r", encoding="utf-8") as f:
    c = f.read()

# === 1. Add sqlite3 import ===
c = c.replace(
    "from mcm import MCMClient",
    "from mcm import MCMClient\nimport sqlite3 as _sqlite3\nimport logging",
)

# === 2. Modify __init__ to use _resolve_db_path ===
old = '    def __init__(self, db_path: str = "coordinates.db", license_key: str = None):\n        self._db_path = db_path'
new = '    def __init__(self, db_path: str = None, license_key: str = None):\n        self._db_path = self._resolve_db_path(db_path)'
c = c.replace(old, new)

# === 3. Fix duplicate _tree line (already there in source) ===
c = c.replace("        self._tree: Optional[EMLTreeProtocol] = None\n        self._tree: Optional[EMLTreeProtocol] = None", "        self._tree: Optional[EMLTreeProtocol] = None")

# === 4. Add _resolve_db_path before _register_handlers ===
old = "    def _register_handlers(self):"
resolve = '''    @staticmethod
    def _resolve_db_path(db_path_arg: str = None) -> str:
        """Resolve database path: env var > CLI arg > project discovery > error.

        NEVER silently creates a new database. Fails loudly if no DB found.
        """
        logger = logging.getLogger("mcm.mcp")

        # 1. MCM_DB_PATH environment variable
        env_path = os.environ.get("MCM_DB_PATH")
        if env_path:
            abs_env = os.path.abspath(env_path)
            if os.path.isfile(abs_env):
                logger.info("MCM: using MCM_DB_PATH=%s", abs_env)
                return abs_env
            logger.warning("MCM: MCM_DB_PATH=%s not found", abs_env)

        # 2. CLI --db argument (if explicitly provided)
        if db_path_arg and db_path_arg != "coordinates.db":
            abs_arg = os.path.abspath(db_path_arg)
            if os.path.isfile(abs_arg):
                logger.info("MCM: using --db=%s", abs_arg)
                return abs_arg
            logger.warning("MCM: --db=%s not found", abs_arg)

        # 3. Project-relative discovery
        cwd = os.getcwd()
        search = [
            os.path.join(cwd, "data", "databases", "coordinates.db"),
            os.path.join(cwd, "..", "data", "databases", "coordinates.db"),
            os.path.join(cwd, ".commandcode", "coordinates.db"),
        ]
        for sp in search:
            abs_sp = os.path.abspath(sp)
            if os.path.isfile(abs_sp):
                logger.info("MCM: discovered DB at %s", abs_sp)
                return abs_sp

        # 4. Check if the provided/default path exists directly (e.g. absolute path)
        if db_path_arg:
            abs_fb = os.path.abspath(db_path_arg)
            if os.path.isfile(abs_fb):
                logger.info("MCM: using direct path %s", abs_fb)
                return abs_fb

        # 5. No database found — fail loudly
        raise FileNotFoundError(
            "No MCM database found.\\n"
            f"  MCM_DB_PATH env: {'set but not found' if env_path else 'not set'}\\n"
            f"  --db arg: {db_path_arg or 'default (not found)'}\\n"
            f"  Searched: {[os.path.abspath(p) for p in search]}\\n\\n"
            "Set MCM_DB_PATH to your coordinates.db path, or use --db <path>."
        )

    def _register_handlers(self):'''
c = c.replace(old, resolve)

# === 5. Add mcm_startup prompt ===
old = '''                Prompt(
                    name="mcm_workflow",
                    description="MCM prescriptive workflow guide",
                ),
            ]'''
new = '''                Prompt(
                    name="mcm_startup",
                    description="MCM-EML startup instructions — display at session start",
                ),
                Prompt(
                    name="mcm_workflow",
                    description="MCM prescriptive workflow guide",
                ),
            ]'''
c = c.replace(old, new)

# === 6. Add mcm_startup case in get_prompt ===
old = '''            if name == "mcm_workflow":'''
new = '''            if name == "mcm_startup":
                return GetPromptResult(
                    description="MCM-EML startup instructions",
                    messages=[PromptMessage(
                        role="user",
                        content=TextContent(text=(
                            "CALL get_session() AS YOUR FIRST ACTION.\\n\\n"
                            "This loads the project's coordinate database:\\n"
                            "- Session history (what was edited and tested)\\n"
                            "- Recording compliance (are your edits tracked?)\\n"
                            "- NBL state (your position in the EML tree)\\n"
                            "- Related PiNs and decisions\\n\\n"
                            "All MCM tools return richer context after get_session.\\n"
                            "Skipping get_session means working without project history."
                        )),
                    )],
                )
            elif name == "mcm_workflow":'''
c = c.replace(old, new)

# === 7. Modify main() to not default --db to "coordinates.db" ===
old = '    parser.add_argument("--db", default="coordinates.db", help="Path to database")'
new = '    parser.add_argument("--db", default=None, help="Path to coordinates.db (default: auto-discover)")'
c = c.replace(old, new)

with open(SRC, "w", encoding="utf-8", newline="") as f:
    f.write(c)

print("mcp.py patched successfully")
