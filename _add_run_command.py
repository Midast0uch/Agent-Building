"""Add run_command tool + handler with python3 translation."""
from pathlib import Path
import sys

SRC = Path(r"C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py")
t = SRC.read_text(encoding='utf-8')

# === 1. Add run_command to tool list (after health_check) ===
health_end = t.index('                ),\n            ]')
run_command_tool = '''                ),
                Tool(
                    name="run_command",
                    description="Run a shell command. python3 -> python on Windows. Use for verification.",
                    inputSchema={"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]},
                ),
            ]'''

t = t.replace('                ),\n            ]', run_command_tool, 1)
print("1. Tool added to list_tools")

# === 2. Add handler in _handle_tool (before pin_add) ===
old_pin_add = '            elif name == "pin_add":'
run_command_handler = '''            elif name == "run_command":
                command = arguments["command"]
                # Platform translation: python3 -> python on Windows
                if sys.platform == "win32":
                    command = command.replace("python3", "python")
                import subprocess
                try:
                    proc = subprocess.run(
                        command, shell=True, capture_output=True, text=True,
                        timeout=30, cwd=self._project_root or "."
                    )
                    stdout = proc.stdout.strip()
                    stderr = proc.stderr.strip()
                    exit_code = proc.returncode
                    result_text = json.dumps({
                        "exit_code": exit_code,
                        "stdout": stdout[-2000:] if len(stdout) > 2000 else stdout,
                        "stderr": stderr[-500:] if len(stderr) > 500 else stderr,
                        "command": command,
                    })
                except subprocess.TimeoutExpired:
                    result_text = json.dumps({"error": "Command timed out after 30s", "command": command})
                except FileNotFoundError:
                    result_text = json.dumps({"error": f"Command not found: {command.split()[0] if command else ''}", "command": command})
                result = [TextContent(type="text", text=result_text)]

            elif name == "pin_add":'''

t = t.replace(old_pin_add, run_command_handler, 1)
print("2. Handler added")

# === 3. Add sys import if not already present ===
if 'import sys' not in t.split('\n')[0:20]:
    # Find first import line after "import asyncio"
    i = t.find('import asyncio\n')
    t = t[:i] + 'import sys\n' + t[i:]

SRC.write_text(t, encoding='utf-8')
print("3. Done")
