p = r'C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py'
with open(p, encoding='utf-8') as f:
    lines = f.readlines()

# Fix line 508 - replace inner "function_name" with 'function_name'
# Line 508 (0-indexed: 507): "Use targeted_grep("function_name") to find specific insertion points. "
lines[507] = '                "Use targeted_grep(\'function_name\') to find specific insertion points. "\n'

with open(p, 'w', encoding='utf-8') as f:
    f.writelines(lines)

print("Fixed line 508")