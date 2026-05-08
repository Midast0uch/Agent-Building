"""Add tree wrapper to mcp.py — import, init, _handle_tool wrapper."""
from pathlib import Path

p = Path(r"C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py")
t = p.read_text()

# 1. Add tree import after MCMClient import
old_import = "from mcm import MCMClient\n"
new_import = "from mcm import MCMClient\nfrom mcm.protocols.tree import EMLTreeProtocol\n"
t = t.replace(old_import, new_import)

# 2. Add tree init in __init__ after self._mcm
old_init = '        self._mcm: Optional["MCMClient"] = None\n'
new_init = '        self._mcm: Optional["MCMClient"] = None\n        self._tree: Optional[EMLTreeProtocol] = None\n'
t = t.replace(old_init, new_init)

# 3. Get the _handle_tool method lines
lines = t.split('\n')

# Find _handle_tool definition
handle_start = None
for i, line in enumerate(lines):
    if 'async def _handle_tool(self, name: str, arguments: dict)' in line:
        handle_start = i
        break

if handle_start is None:
    print("ERROR: _handle_tool not found")
    exit(1)

# Find the first line inside _handle_tool (the try: block)
try_line = None
for i in range(handle_start + 1, min(handle_start + 10, len(lines))):
    if lines[i].strip() == 'try:':
        try_line = i
        break

if try_line is None:
    print("ERROR: try not found in _handle_tool")
    exit(1)

# Find the end of the try/except block (matching the except at same indentation)
indent = ' ' * 8  # _handle_tool uses 8-space indent
except_line = None
for i in range(handle_start, len(lines)):
    if lines[i].startswith(indent + 'except Exception:'):
        except_line = i
        break

if except_line is None:
    print("ERROR: except not found")
    exit(1)

# Insert the wrapper between `async def _handle_tool(...):` and `try:`
wrapper_code = """        # ── Tree wrapper: validate before, pair after, format ──
        tree = self._get_tree()
        file_path = self._extract_file(name, arguments)
        validation = None
        
        if tree:
            validation = tree.validate_operation(name, file_path, arguments)
            if name in ('edit_file', 'write_file'):
                integrity = tree.validate_edit(file_path)
                if integrity.context_warning:
                    validation = TreeValidation(
                        allowed=True,
                        prescriptive_next=integrity.prescriptive_next + '. ' + validation.prescriptive_next,
                        context_warning=integrity.context_warning,
                        context_health=tree._session_context_health,
                    )
"""

# Insert the wrapper code as new lines before try:
new_lines = lines[:try_line]
new_lines.extend(wrapper_code.split('\n'))
new_lines.extend(lines[try_line:])

# Now we need to also add post-execution paired ops.
# After the try/except block, before returning, add:
# - paired ops for record_edit (mark_recorded)
# - paired ops for record_test/record_create (mark_terminal)
# - increment turn
# - format response with tree guidance

# Find the end of the except block
post_except = except_line + 1
# Skip to after except block (the next line that's not continuation of except)
# Actually, let me find where the function ends
func_end = None
brace_count = 0
for i in range(handle_start + 1, len(lines)):
    line = lines[i]
    if 'def ' in line and i > handle_start + 1 and line.startswith('    def ') or line.startswith('    async def '):
        func_end = i - 1
        break

# Actually, let me find the `return` inside the except handler and the end of function
# Find where the function returns its response
return_lines = []
for i in range(handle_start, len(lines)):
    if lines[i].strip().startswith('return [TextContent'):
        return_lines.append(i)

# The last return in the function is the one after all elif blocks
# Let me find the block that contains the returns
# Actually, let me just find where each handler block ends and gets its results
# Simpler approach: find `result = await self.server._process_tool_call` or similar
# Let me look at the structure more closely.

# Actually, looking at the code, each handler returns directly.
# The wrapper needs to intercept these returns. 
# Better approach: replace the entire _handle_tool with a wrapped version.

# Let me read the current file and find where _handle_tool ends
# by looking for the next method definition or end of class

for i in range(handle_start + 1, len(lines)):
    if lines[i].startswith('    async def ') or lines[i].startswith('    def '):
        if i > handle_start:
            func_end = i
            break

# Now build the new file with the wrapper
out_lines = []
i = 0
while i < len(lines):
    line = lines[i]
    
    if i == handle_start:
        # Start of _handle_tool - write the function signature
        out_lines.append(line)
        out_lines.append('        """Handle tool call with tree validation wrapper.')
        out_lines.append('')
        out_lines.append('        Tree validates before execution, handles paired operations after.')
        out_lines.append('        All responses are formatted with prescriptive_next + context_health.')
        out_lines.append('        Existing handler logic is unchanged.')
        out_lines.append('        """')
        
        # Write the wrapper beginning
        out_lines.append('        tree = self._get_tree()')
        out_lines.append('        file_path = self._extract_file(name, arguments)')
        out_lines.append('        validation = None')
        out_lines.append('')
        out_lines.append('        if tree:')
        out_lines.append('            validation = tree.validate_operation(name, file_path, arguments)')
        out_lines.append('            if name in (\"edit_file\", \"write_file\"):')
        out_lines.append('                integrity = tree.validate_edit(file_path)')
        out_lines.append('                if integrity.context_warning:')
        out_lines.append('                    validation = integrity')
        out_lines.append('')
        out_lines.append('        # ── Execute handler (unchanged) ──')
        
        # Skip to try: inside the function
        i = try_line
        
    elif return_lines and i in return_lines:
        # Before each return, add paired ops and formatting
        out_lines.append('')
        out_lines.append('            # ── Paired operations ──')
        out_lines.append('            if tree:')
        out_lines.append('                if name == \"record_edit\":')
        out_lines.append('                    tree.mark_recorded(file_path)')
        out_lines.append('                elif name in (\"record_test\", \"record_create\") and arguments.get(\"result\") == \"pass\":')
        out_lines.append('                    tree.mark_terminal(file_path)')
        out_lines.append('                tree.increment_turn()')
        out_lines.append('')
        out_lines.append('            # ── Format response ──')
        out_lines.append('            return self._format_tree_response(validation, result)')
        out_lines.append('')
        i += 1  # skip the original return line
        # Skip original return continuation lines
        while i < len(lines) and (lines[i].strip().startswith('[') or lines[i].strip().startswith('TextContent') or lines[i].strip().startswith(']') or lines[i].strip().startswith('return')):
            i += 1
        continue
    
    out_lines.append(line)
    i += 1

Path(p.parent / 'mcp_fixed.py').write_text('\n'.join(out_lines))
print(f"Written to mcp_fixed.py")
print(f"Handle start: {handle_start}, try: {try_line}, except: {except_line}, returns: {return_lines}")
