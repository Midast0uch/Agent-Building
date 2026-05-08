"""Wire cache into mcp.py — Wave 2.2"""
path = r"C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py"

with open(path, "r", encoding="utf-8") as f:
    c = f.read()

# ── 1. Cache check in _handle_tool ──
old1 = '        try:\n            # \u2500\u2500 Tree validation (always runs, never blocks) \u2500\u2500'
new1 = '''        try:
            # ── Cache check (deterministic operations) ──
            cached = self._check_cache(name, arguments)
            if cached is not None:
                return cached

            # ── Tree validation (always runs, never blocks) ──'''
if old1 in c:
    c = c.replace(old1, new1)
    print("1. Cache check hook added")
else:
    print("1. FAIL: cache check pattern not found")
    # Try alternate
    for alt in ['Tree validation (always runs', 'Tree validation']:
        if alt in c:
            print(f"   Found partial: '{alt}'")

# ── 2. Cache save and invalidation ──
old2 = '            # \u2500\u2500 Format response with tree guidance \u2500\u2500\n            return self._format_tree_response(validation, result)'
new2 = '''            # ── Save to cache (deterministic results) ──
            if file_path:
                self._save_cache_result(name, file_path, result, arguments)

            # ── Format response with tree guidance ──
            return self._format_tree_response(validation, result)'''
if old2 in c:
    c = c.replace(old2, new2)
    print("2. Cache save hook added")
else:
    print("2. FAIL: cache save pattern not found")

# ── 3. Cache invalidation on edit ──
old3 = '                if name in ("edit_file", "write_file") and file_path:\n                    integrity = tree.validate_edit(file_path)'
new3 = '''                if name in ("edit_file", "write_file") and file_path:
                    self._cache.invalidate(file_path)
                    integrity = tree.validate_edit(file_path)'''
if old3 in c:
    c = c.replace(old3, new3)
    print("3. Cache invalidation added")
else:
    print("3. FAIL: cache invalidation pattern not found")

# ── 4. Add cache helper methods ──
old4 = '''
    def _format_tree_response(self, validation, result: list) -> list:'''
new4 = '''
    def _check_cache(self, tool_name: str, arguments: dict) -> "Optional[list]":
        """Check cache for deterministic operations before dispatching handler."""
        file_path = self._extract_file(tool_name, arguments)
        if file_path and tool_name in ("navigate", "targeted_grep", "partial_read", "pin_search", "mcm_recall"):
            cached = self._cache.get(tool_name, file_path, arguments)
            if cached is not None:
                return cached
        return None

    def _save_cache_result(self, tool_name: str, file_path: str, result: list, arguments: dict):
        """Save deterministic tool results to cache after successful execution."""
        if tool_name in ("navigate", "targeted_grep", "partial_read", "pin_search"):
            self._cache.set(tool_name, file_path, result, arguments)
        elif tool_name == "get_session":
            self._cache.set(tool_name, "__session__", result, arguments)

    def _format_tree_response(self, validation, result: list) -> list:'''
if old4 in c:
    c = c.replace(old4, new4)
    print("4. Cache helper methods added")
else:
    print("4. FAIL: cache helper placement not found")
    # Try to find _format_tree_response
    if '_format_tree_response' in c:
        print("   _format_tree_response exists, pattern mismatch on indentation/whitespace")

with open(path, "w", encoding="utf-8", newline="") as f:
    f.write(c)

print("mcp.py cache integration done")
