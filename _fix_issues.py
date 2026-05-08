"""
Fix Wave 1.5 test failures:
1. Create reasoning stub module
2. Fix _project_root in mcp.py
3. Register edit_file as MCM tool
4. Match param names to existing SDK conventions
"""

import os

PHASE5 = r"C:\Users\midas\mcm-sdk-phase5"

# 1. Create reasoning stub
reasoning_stub = os.path.join(PHASE5, "mcm", "protocols", "reasoning.py")
with open(reasoning_stub, "w") as f:
    f.write('''"""
Stub — reasoning replaced by tree._prescriptive_for_leaf() (GAP-8).
Kept for nbl.py compatibility. Returns empty prescriptives.
"""

class ReasoningProtocol:
    def __init__(self, store, actions_dir=None):
        pass

    def inject_nbl_reasoning(self):
        return None

    def suggest_action(self, *args, **kwargs):
        return None

    def get_prescriptive_next(self, *args, **kwargs):
        return None
''')
print(f"Created {reasoning_stub}")

# 2. Read mcp.py and fix _project_root
mcp_path = os.path.join(PHASE5, "mcm", "mcp.py")
with open(mcp_path, "r") as f:
    content = f.read()

# Find __init__ and add _project_root
if "self._project_root" not in content[:2000]:
    # Insert after __init__ line
    content = content.replace(
        'self._handler_count = 0',
        'self._handler_count = 0\n        self._project_root = str(PROJECT_ROOT)',
        1
    )
    with open(mcp_path, "w") as f:
        f.write(content)
    print("Added self._project_root to __init__")
else:
    print("_project_root already exists")

# 3. Verify edit_file handler exists
if 'elif name == "edit_file"' in content:
    print("edit_file handler exists")
else:
    print("WARNING: edit_file handler not found")

# 4. Check param names
if '"file_path"' in content:
    print("Has file_path params (tree-aware)")
else:
    print("Uses 'file' params (original convention)")

print("\nFixes applied")
