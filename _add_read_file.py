"""Add read_file tool with medium-file redirection (A1)."""
from pathlib import Path

SRC = Path(r"C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py")
t = SRC.read_text(encoding='utf-8')

# === 1. Add read_file to tool list (after run_command) ===
old_cmd_end = 'name="run_command",\n                    description="Run a shell command. python3 -> python on Windows. Use for verification.",\n                    inputSchema={"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]},\n                ),'

read_file_tool = '''name="run_command",
                    description="Run a shell command. python3 -> python on Windows. Use for verification.",
                    inputSchema={"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]},
                ),
                Tool(
                    name="read_file",
                    description="Read file contents. For files >50 lines, returns function topology + truncated view instead of full content. Use partial_read for specific sections.",
                    inputSchema={"type": "object", "properties": {"file": {"type": "string"}}, "required": ["file"]},
                ),'''

t = t.replace(old_cmd_end, read_file_tool, 1)
print("1. read_file tool added to list")

# === 2. Add handler after run_command handler (before pin_add) ===
old_run_cmd_handler_end = 'result = [TextContent(type="text", text=result_text)]\n\n            elif name == "pin_add":'

read_file_handler = '''result = [TextContent(type="text", text=result_text)]

            elif name == "read_file":
                result = self._read_file_handler(arguments["file"])

            elif name == "pin_add":'''

t = t.replace(old_run_cmd_handler_end, read_file_handler, 1)
print("2. read_file handler added")

# === 3. Add _read_file_handler method (before _get_tree) ===
old_get_tree = '''    def _get_tree(self) -> "Optional[EMLTreeProtocol]":'''

read_file_method = '''    def _read_file_handler(self, file_path: str) -> list:
        """File read with size-based redirection (A1).
        
        ≤50 lines: full content
        51-500 lines: function map + first 50 lines + redirect to partial_read
        >500 lines: function map + redirect to navigate/partial_read
        """
        from pathlib import Path
        
        try:
            size = self.mcm.topology.get_file_size(file_path)
        except Exception:
            size = 0
        
        # Read full content for very small files
        if size <= 50:
            try:
                content = Path(file_path).read_text(encoding="utf-8", errors="replace")
                return [TextContent(type="text", text=content)]
            except Exception as e:
                return [TextContent(type="text", text=json.dumps({"error": str(e)}))]
        
        # Medium/large: return topology + truncated content + redirection
        try:
            fn_map = self.mcm.topology.get_function_map(file_path)
        except Exception:
            fn_map = {}
        
        # First 50 lines for context
        try:
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                first_lines = "".join(f.readline() for _ in range(50))
        except Exception:
            first_lines = "(could not read file)"
        
        response_data = {
            "file": file_path,
            "size_lines": size,
            "function_map": fn_map,
            "first_50_lines": first_lines,
        }
        
        if size <= 500:
            response_data["guidance"] = (
                f"This file is {size} lines. The DB has function topology above. "
                "Use targeted_grep(\"function_name\") to find specific insertion points. "
                "Use partial_read(start, end) to read only the relevant section. "
                "Full file read is not recommended for files >50 lines."
            )
        else:
            response_data["guidance"] = (
                f"This file is {size} lines (large). Use navigate() for full topology "
                "and partial_read() for specific sections. Full file read is not "
                "recommended for large files."
            )
        
        return [TextContent(type="text", text=json.dumps(response_data, indent=2))]

    def _get_tree(self) -> "Optional[EMLTreeProtocol]":'''

t = t.replace(old_get_tree, read_file_method + '\n\n' + old_get_tree, 1)
print("3. _read_file_handler method added")

SRC.write_text(t, encoding='utf-8')
print("Done")
