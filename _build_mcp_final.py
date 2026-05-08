"""Build the new mcp.py with tree wrapper — FIXED reassembly."""
from pathlib import Path

SRC = Path(r"C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py")
t = SRC.read_text(encoding='utf-8')

# === 1. Add tree import ===
t = t.replace(
    "from mcm import MCMClient\n",
    "from mcm import MCMClient\nfrom mcm.protocols.tree import EMLTreeProtocol\n",
    1
)

# === 2. Add tree init in __init__ ===
t = t.replace(
    '        self._mcm: Optional["MCMClient"] = None\n',
    '        self._mcm: Optional["MCMClient"] = None\n        self._tree: Optional[EMLTreeProtocol] = None\n',
    1
)

# === 3. Remove reasoning blocks from handlers ===
# get_session reasoning block  
old = (
    "                    # Append reasoning context as functional fallback\n"
    "                    try:\n"
    '                        reasoning = self.mcm.reasoning.inject_nbl_reasoning()\n'
    "                        if reasoning:\n"
    '                            rich_text += "\\n\\n## Reasoning\\n" + reasoning\n'
    "                    except Exception:\n"
    "                        pass  # Never let reasoning break the session\n"
)
t = t.replace(old, "")

# navigate reasoning block
old = (
    "                # Append file-specific reasoning as fallback guidance\n"
    "                try:\n"
    "                    nav_reasoning = self.mcm.reasoning.inject_navigate_reasoning(file_path)\n"
    "                except Exception:\n"
    '                    nav_reasoning = ""\n'
)
t = t.replace(old, "")

# navigate reasoning field
t = t.replace('                    "reasoning": nav_reasoning,\n', "")

# === 4. Modify _handle_tool body ===
handle_start = t.index('async def _handle_tool(self, name: str, arguments: dict) -> list[TextContent]:')
try_start = t.index('\n', handle_start) + 1  # skip def and blank line
# Find the try: after the function signature
try_line = t.index("        try:\n", try_start)
body_start = try_line + len("        try:\n")

# Find function end — the next `async def` or `def `
next_def = t.index('\n    async def run(self):', try_line)

# Split
prefix = t[:body_start]
body = t[body_start:next_def]
suffix = t[next_def:]

# Insert tree validation between try: and first if name ==
old_first_if = '            if name == "get_session":'
tree_validation = '''            # ── Tree validation (always runs, never blocks) ──
            tree = self._get_tree()
            file_path = self._extract_file(name, arguments)
            validation = None

            if tree:
                validation = tree.validate_operation(name, file_path, arguments)
                if name in ("edit_file", "write_file") and file_path:
                    integrity = tree.validate_edit(file_path)
                    if integrity.context_warning:
                        validation = integrity

'''

body = body.replace(old_first_if, tree_validation + old_first_if, 1)

# Replace all `return [` with `result = [`
body = body.replace('\n            return [', '\n            result = [')

# Replace the except block
old_except = '\n        except Exception as e:\n            return [TextContent(type="text", text=json.dumps({"error": str(e)}))]'
new_except = '''
            # ── Paired tree operations (after execution) ──
            if tree and result:
                if name == "record_edit":
                    tree.mark_recorded(file_path)
                elif name == "record_test" and arguments.get("result") == "pass":
                    tree.mark_terminal(file_path)
                tree.increment_turn()

            # ── Format response with tree guidance ──
            return self._format_tree_response(validation, result)

        except Exception as e:
            return [TextContent(type="text", text=json.dumps({"error": str(e)}))]'''

body = body.replace(old_except, new_except, 1)

# Reassemble
t = prefix + body + suffix

# === 5. Add helper methods before run ===
helpers = '''
    def _get_tree(self) -> "Optional[EMLTreeProtocol]":
        """Lazy-init EML tree protocol from MCM client components."""
        if self._tree is None and self._mcm is not None:
            self._tree = EMLTreeProtocol(
                store=self._mcm._store,
                topology_protocol=self._mcm.topology,
                knowledge_protocol=self._mcm.knowledge,
                events_protocol=self._mcm.events,
                lifecycle_protocol=self._mcm.lifecycle,
            )
        return self._tree

    def _extract_file(self, name: str, arguments: dict) -> str:
        """Extract file_path from tool arguments."""
        file_tools = {
            "navigate": "file",
            "edit_file": "file",
            "write_file": "file",
            "record_edit": "file",
            "record_create": "file",
            "record_test": "file",
            "partial_read": "file",
            "read_file": "file",
            "targeted_grep": "file",
        }
        if name in file_tools:
            return arguments.get(file_tools[name], "")
        return ""

    def _format_tree_response(self, validation, result: list) -> list:
        """Format tool response with tree guidance prepended."""
        if not result or not result[0].text:
            return result

        text = result[0].text

        if validation and validation.prescriptive_next:
            prefix = validation.prescriptive_next + "\\n\\n"
            if validation.context_health and validation.context_health > 0:
                prefix += f"[context: {int(validation.context_health*100)}%]\\n"
            text = prefix + text

        return [TextContent(type="text", text=text)]

'''

run_idx = t.index('\n    async def run(self):')
t = t[:run_idx] + helpers + '\n' + t[run_idx:]

# === Write ===
SRC.write_text(t, encoding='utf-8')
print("Done")
