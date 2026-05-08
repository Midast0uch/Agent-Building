p = r'C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py'
with open(p, encoding='utf-8') as f:
    for i, l in enumerate(f, 1):
        if 'Server' in l: print(f'{i}: {l.rstrip()}')
        if i > 70: break
