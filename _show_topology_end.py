p = r'C:\Users\midas\mcm-sdk-phase5\mcm\protocols\topology.py'
with open(p, encoding='utf-8') as f:
    lines = f.readlines()
for i in range(len(lines)-15, len(lines)):
    print(f'{i+1}: {lines[i].rstrip()}')