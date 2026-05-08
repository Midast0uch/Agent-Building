p = r'C:\Users\midas\mcm-sdk-phase5\mcm\protocols\topology.py'
with open(p, encoding='utf-8') as f:
    lines = f.readlines()
# Show first 50 lines  
for i in range(0, min(50, len(lines))):
    print(f'{i+1}: {lines[i].rstrip()}')