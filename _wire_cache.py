"""Wire ResponseCache into mcp.py _handle_tool wrapper"""
path = r"C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py"

with open(path, "r", encoding="utf-8") as f:
    c = f.read()

# 1. Add cache attribute to __init__
c = c.replace(
    "self._tree = self._mcm.tree",
    "self._tree = self._mcm.tree\n        self._cache = self._mcm.cache"
)

# 2. Wire cache into _handle_tool — check before dispatch
# Find the _handle_tool method
old = """        # ── Pre-execution: tree validation ──
        tool_name = name
        file_path = self._extract_file(name, arguments)"""

new = """        # ── Pre-execution: cache check for deterministic ops ──
        cached = self._check_cache(name, arguments)
        if cached is not None:
            return cached

        # ── Pre-execution: tree validation ──
        tool_name = name
        file_path = self._extract_file(name, arguments)"""

if old in c:
    c = c.replace(old, new)
    print("_check_cache hook added")
else:
    print("_check_cache placement not found — searching...")
    if "_extract_file" in c:
        print("  _extract_file found but pattern mismatch")

# 3. Wire cache save after deterministic ops
old2 = """            return self._format_tree_response(validation, result, arguments)"""

new2 = """            result = self._save_cache(name, file_path, result, arguments)
            return self._format_tree_response(validation, result, arguments)"""

if old2 in c:
    c = c.replace(old2, new2)
    print("_save_cache hook added")
else:
    print("_save_cache placement not found")

# 4. Add _check_cache and _save_cache helper methods
# Find a good insertion point — after _extract_file method
marker = "    def _extract_file:"
if marker not in c:
    marker = "def _extract_file(self, tool_name: str, arguments: dict)"

if marker in c:
    pos = c.rfind(marker)
    # Find end of _extract_file method (next class-level or end of file)
    next_def = c.find("\n    def ", pos + len(marker))
    if next_def == -1:
        next_def = c.find("\n    async def ", pos + len(marker))
    if next_def == -1:
        next_def = len(c)
    
    insert = """
    def _check_cache(self, tool_name: str, arguments: dict) -> Optional[dict]:
        file_path = self._extract_file(tool_name, arguments)
        if file_path and tool_name in ("navigate", "targeted_grep", "partial_read", "pin_search", "mcm_recall"):
            cached = self._cache.get(tool_name, file_path, arguments)
            if cached is not None:
                return cached
        return None

    def _save_cache(self, tool_name: str, file_path: str, result: dict, arguments: dict) -> dict:
        if file_path and tool_name in ("navigate", "targeted_grep", "partial_read", "pin_search", "mcm_recall", "get_session"):
            self._cache.set(tool_name, file_path, result, arguments)
        return result
"""
    c = c[:next_def] + insert + c[next_def:]
    print("_check_cache and _save_cache methods added")
else:
    print("Could not find _extract_file method")

# 5. Invalidate cache on edit_file/write_file/record_edit
old3 = """        # Mark tree as recorded after record_edit (paired op)"""
new3 = """        # Invalidate cache after edits (content changed)
        if name in ("edit_file", "write_file"):
            self._cache.invalidate(file_path)

        # Mark tree as recorded after record_edit (paired op)"""

if old3 in c:
    c = c.replace(old3, new3)
    print("Cache invalidation on edit added")
elif "Mark tree as recorded" in c:
    c = c.replace(
        "        # Mark tree as recorded after record_edit (paired op)",
        "        # Invalidate cache after edits (content changed)\n        "
        "if name in (\"edit_file\", \"write_file\"):\n            "
        "self._cache.invalidate(file_path)\n\n        "
        "# Mark tree as recorded after record_edit (paired op)"
    )
    print("Cache invalidation added (alt match)")

# 6. Add import for Optional
if "from typing import Optional" not in c and "from typing import" in c:
    c = c.replace("from typing import ", "from typing import Optional, ")
    print("Optional import added")

with open(path, "w", encoding="utf-8", newline="") as f:
    f.write(c)

print("mcp.py cache integration complete")
