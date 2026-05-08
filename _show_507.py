with open(r'C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py', encoding='utf-8') as f:
    lines = f.readlines()
for i in range(504, 518):
    print(f'{i+1}: {repr(lines[i].rstrip())}')