p = r'C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py'
with open(p, encoding='utf-8') as f:
    lines = f.readlines()

# Remove lines 519-520 (0-indexed: 518-519) — the duplicate empty _get_tree stub
# Line 519: ''
# Line 520: '    def _get_tree() ...' (empty, no body)
del lines[519]  # blank line
del lines[519]  # duplicate _get_tree

with open(p, 'w', encoding='utf-8') as f:
    f.writelines(lines)

print("Removed duplicate")