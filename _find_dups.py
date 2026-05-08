with open(r'C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py', encoding='utf-8') as f:
    lines = f.readlines()

# Check for duplicate method definitions
seen = {}
for i, line in enumerate(lines):
    stripped = line.strip()
    if stripped.startswith('def '):
        name = stripped.split('(')[0].replace('def ', '')
        if name in seen:
            print(f"DUPE: {name} at line {i+1} (first at {seen[name]+1})")
        else:
            seen[name] = i

# Show top-level defs
print(f"\nTotal lines: {len(lines)}")
for i, line in enumerate(lines):
    stripped = line.strip()
    if stripped.startswith('def ') and (i > 430):
        print(f"Line {i+1}: {stripped}")
