p = r'C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py'
with open(p, encoding='utf-8') as f:
    lines = f.readlines()

# Remove lines 568-614 (0-indexed: 567-613) — these are the duplicate _get_tree, _extract_file, _format_tree_response
# Verify the range
print("Removing:")
for i in range(566, 614):
    print(f"  {i+1}: {lines[i].rstrip()[:80]}")

del lines[566:614]  # remove duplicate methods + surrounding blank lines

with open(p, 'w', encoding='utf-8') as f:
    f.writelines(lines)

print(f"\nNew total: {len(lines)} lines")