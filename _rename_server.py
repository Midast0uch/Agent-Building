p = r'C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py'
with open(p, encoding='utf-8') as f:
    t = f.read()

t = t.replace('Server("mcm")', 'Server("MCM-EML")')

with open(p, 'w', encoding='utf-8') as f:
    f.write(t)

print("OK")
