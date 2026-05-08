"""Add NBL tree_stage encoding (A4) — bump vector to 34, add tree_stage at position 31"""
import re

# 1. Update constants.py
cpath = r"C:\Users\midas\mcm-sdk-phase5\mcm\constants.py"
with open(cpath, "r", encoding="utf-8") as f:
    cc = f.read()
cc = cc.replace("NBL_VECTOR_SIZE = 30", "NBL_VECTOR_SIZE = 34")
with open(cpath, "w", encoding="utf-8", newline="") as f:
    f.write(cc)
print("1. NBL_VECTOR_SIZE 30 -> 34")

# 2. Update nbl.py
npath = r"C:\Users\midas\mcm-sdk-phase5\mcm\protocols\nbl.py"
with open(npath, "r", encoding="utf-8") as f:
    nc = f.read()

# 2a. Add tree_stage attribute to __init__
nc = nc.replace(
    "self.actions_dir = actions_dir",
    "self.actions_dir = actions_dir\n        self._tree_stage = 0  # A4: EML tree stage (0-7)"
)

# 2b. Add set_tree_stage method
nc = nc.replace(
    '    def generate(self) -> str:\n        """Generate the fixed 30-number NBL vector.',
    '    def set_tree_stage(self, stage: int):\n        """A4: Update tree stage for NBL position 31."""\n        self._tree_stage = stage\n\n    def generate(self) -> str:\n        """Generate the fixed 34-number NBL vector.'
)

# 2c. Update docstring
nc = nc.replace(
    'Returns exactly 30 space-separated zero-padded integers (000-999).',
    'Returns exactly 34 space-separated zero-padded integers (000-999).'
)
nc = nc.replace(
    '"Encodes/decodes agent state into a fixed 30-number vector.',
    '"Encodes/decodes agent state into a fixed 34-number vector.'
)

# 2d. Add tree_stage to _build_fixed_vector result
nc = nc.replace(
    '        vector.append(min(999, work_items.get("pending", 0)))\n\n        return vector',
    '        vector.append(min(999, work_items.get("pending", 0)))\n\n        # Position 31: EML tree stage (0=uninitialized, 1=recall, 2=explore, 3=locate, 4=read, 5=edit, 6=verify, 7=record/terminal)\n        vector.append(self._tree_stage)\n\n        return vector'
)

# 2e. Update generate_dict to include tree_stage
nc = nc.replace(
    '"nbl": self.generate(),',
    '"nbl": self.generate(),\n            "tree_stage": self._tree_stage,'
)

with open(npath, "w", encoding="utf-8", newline="") as f:
    f.write(nc)
print("2. nbl.py: tree_stage attribute, set_tree_stage(), vector position 31")

# 3. Update mcp.py wrapper to call nbl.set_tree_stage after tree advancement
mpath = r"C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py"
with open(mpath, "r", encoding="utf-8") as f:
    mc = f.read()

# Add nbl stage update after tree.increment_turn
mc = mc.replace(
    '                tree.increment_turn()',
    '                tree.increment_turn()\n                self.mcm.nbl.set_tree_stage(self._tree_stage_value(tree))'
)

# Add _tree_stage_value helper method
marker = '    def _extract_file(self, name: str, arguments: dict) -> str:'
helper = '''    def _tree_stage_value(self, tree) -> int:
        """A4: Map tree position to NBL stage value."""
        if tree is None:
            return 0
        stage_map = {
            "recall": 1, "explore": 2, "locate": 3, "read": 4,
            "integrity": 4, "edit": 5, "verify": 6, "record": 7, "terminal": 7,
        }
        for tree_pos in tree._active_trees.values():
            return stage_map.get(tree_pos.current_leaf.value, 0)
        return 0

'''
if marker in mc:
    mc = mc.replace(marker, helper + marker)
    print("3. mcp.py: nbl.set_tree_stage() + _tree_stage_value() helper")
else:
    print("3. FAIL: _extract_file not found in mcp.py")

with open(mpath, "w", encoding="utf-8", newline="") as f:
    f.write(mc)

print("\nA4 NBL tree_stage encoding complete")
