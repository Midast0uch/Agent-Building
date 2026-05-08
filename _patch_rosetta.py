"""Append DB path resolution and startup flow sections to EML Tree Rosetta."""
import os

ROSETTA = r"C:\Users\midas\mcm-sdk-phase5\EML_TREE_ROSETTA.md"
with open(ROSETTA, "r", encoding="utf-8") as f:
    content = f.read()

APPEND = """

---

## Database Path Resolution (2026-05-08)

### Resolution Priority Chain

```
MCM_DB_PATH env var → --db CLI arg → project discovery → fail loudly
```

The MCP server **never silently creates a new database**. If no database is found at any
resolved path, `_resolve_db_path()` raises `FileNotFoundError` with the searched paths.

```python
@staticmethod
def _resolve_db_path(db_path_arg: str = None) -> str:
    # 1. MCM_DB_PATH environment variable (strongest signal)
    env_path = os.environ.get("MCM_DB_PATH")
    if env_path and os.path.isfile(os.path.abspath(env_path)):
        return os.path.abspath(env_path)

    # 2. CLI --db argument (if explicitly provided, not default)
    if db_path_arg and db_path_arg != "coordinates.db":
        abs_arg = os.path.abspath(db_path_arg)
        if os.path.isfile(abs_arg):
            return abs_arg

    # 3. Project-relative discovery
    cwd = os.getcwd()
    for sp in [
        os.path.join(cwd, "data", "databases", "coordinates.db"),
        os.path.join(cwd, "..", "data", "databases", "coordinates.db"),
        os.path.join(cwd, ".commandcode", "coordinates.db"),
    ]:
        if os.path.isfile(os.path.abspath(sp)):
            return os.path.abspath(sp)

    # 4. Check if provided/default path exists directly
    if db_path_arg and os.path.isfile(os.path.abspath(db_path_arg)):
        return os.path.abspath(db_path_arg)

    # 5. No database found — fail loudly
    raise FileNotFoundError(
        "No MCM database found.\\n"
        f"  MCM_DB_PATH env: {'set but not found' if env_path else 'not set'}\\n"
        f"  --db arg: {db_path_arg or 'default (not found)'}\\n"
        f"  Searched: {[os.path.abspath(p) for p in search]}\\n\\n"
        "Set MCM_DB_PATH to your coordinates.db path, or use --db <path>."
    )
```

### Store-Level Guard

`CoordinateStore.__init__()` accepts `create_if_missing=False` (default) in MCP mode.
If the database file doesn't exist, it raises `FileNotFoundError` **before** any
directory creation or schema initialization.

### Bootstrap DB Path Fixes

Both `bootstrap/coordinates.py` (`_resolve_coordinates_db()`) and
`bootstrap/session_start.py` (top-level DATABASE_PATH resolution) now fail loudly
when the primary database is unreachable and no `.local` fallback exists — instead of
silently creating a new empty database at the unreachable path.

---

## MCP Startup Prompt (mcm_startup)

The MCP server registers a **`mcm_startup`** prompt designed to be displayed at
session start by MCP clients that support prompt display:

```
CALL get_session() AS YOUR FIRST ACTION.

This loads the project's coordinate database:
- Session history (what was edited and tested)
- Recording compliance (are your edits tracked?)
- NBL state (your position in the EML tree)
- Related PiNs and decisions

All MCM tools return richer context after get_session.
Skipping get_session means working without project history.
```

This prompt is available alongside the existing `mcm_workflow` prompt.
Clients that auto-display prompts (Claude Desktop) will show it;
others require the agent to request it.

---

## MCM-EML Tool List (14 Tools)

| Tool | Leaf | Purpose |
|------|------|---------|
| `get_session` | RECALL | Query DB: NBL state, session history, recording compliance |
| `navigate` | EXPLORE | File topology, function map, pheromone routes |
| `record_edit` | RECORD | Record file edit. Call immediately after every edit. |
| `record_create` | RECORD | Record file creation |
| `record_test` | RECORD | Record test result. "pass" marks tree TERMINAL. |
| `pin_add` | — | Persist decisions, patterns, knowledge |
| `pin_search` | RECALL | Search PiNs by query |
| `pin_list` | — | List existing PiNs |
| `mcm_compress` | — | Save checkpoint. Call when context >80%. |
| `mcm_recall` | RECALL | Recover context after compression |
| `health_check` | — | Full coordinate database health check |
| `run_command` | VERIFY | Run shell command. python3→python on Windows. |
| `read_file` | READ | Read file. >50 lines: returns topology + truncated view. |
| `submit_plan` | — | Submit complete execution plan for atomic batch execution |

---

## Reasoning Protocol Stub (GAP-8)

`protocols/reasoning.py` is a stub since all guidance flows from the tree protocol's
`_prescriptive_for_leaf()` method. The stub includes a `mode = "smart"` attribute
so that `nbl.py._build_fixed_vector()` doesn't crash when accessing `reasoning.mode`.

---

## Implementation Status (2026-05-08)

### Completed
- Wave 1.1: EML tree protocol (tree.py, 450 lines, fluid gate)
- Wave 1.2-1.4: Dispatch wrapper integrated in mcp.py
- Wave 1.5-1.9: topology.py, events.py, lifecycle.py protocol methods
- Wave 1.10: Tree state persistence (save/load_tree_state)
- A1: Medium-file read_file redirection (>50 lines → topology)
- A2: Re-edit path after failed verify / record_test(fail)
- A3: record_edit prerequisite before record_test → TERMINAL
- A7: python3 → python Windows translation in run_command
- Wave 2.1-2.5: Cache, submit_plan, NBL tree_stage, instant replay, knowledge scoring
- Wave 1.5 integration test: 25/25 PASS → 21/21 PASS
- ✅ **DB path resolution:** _resolve_db_path() + MCM_DB_PATH env var + project discovery
- ✅ **Startup prompt:** mcm_startup tells agent to call get_session() first
- ✅ **store.py:** create_if_missing=False — fails loudly on missing DB
- ✅ **Bootstrap fixes:** coordinates.py + session_start.py fail loudly on unreachable DB

### Next
- Wave 3: Adapters (opencode.js, claude-code.py, cursor.py, generic.py)
- Wave 1.5 live: Test against real MCP client
"""

with open(ROSETTA, "w", encoding="utf-8", newline="") as f:
    f.write(content + APPEND)

print("SDK rosetta updated")

# Also update workspace copy
WORKSPACE = r"C:\Users\midas\AGENT\data\experiments\EML_TREE_ROSETTA.md"
with open(WORKSPACE, "r", encoding="utf-8") as f:
    ws_content = f.read()

with open(WORKSPACE, "w", encoding="utf-8", newline="") as f:
    f.write(ws_content + APPEND)

print("Workspace rosetta updated")
