"""Remove duplicate _resolve_db_path from mcp.py."""
SRC = r"C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py"
with open(SRC, "r", encoding="utf-8") as f:
    c = f.read()

# Find both occurrences
marker = "@staticmethod\n    def _resolve_db_path"
from_idx = c.find(marker)
second_idx = c.find(marker, from_idx + 1)
print(f"First at {from_idx}, second at {second_idx}")

# Find next method after second
after_second = c[second_idx:]
next_def = after_second.find("\n    def _register_handlers")
if next_def > 0:
    remove_end = second_idx + next_def
    c = c[:second_idx - 1] + c[remove_end:]
    with open(SRC, "w", encoding="utf-8", newline="") as f:
        f.write(c)
    print("Duplicate removed")
else:
    print("Could not find end of duplicate method")
