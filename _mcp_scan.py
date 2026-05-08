with open(r"C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py", "r", encoding="utf-8") as f:
    lines = f.readlines()

with open(r"C:\Users\midas\AGENT\_mcp_check.txt", "w") as out:
    for i, line in enumerate(lines):
        if any(x in line for x in ['_handle_tool', '_extract_file', 'format_tree', 'Mark tree', 'tree.', 'Pre-execution', 'cache', 'Cache']):
            out.write(f"{i}: {line}")
print("Done - check _mcp_check.txt")
