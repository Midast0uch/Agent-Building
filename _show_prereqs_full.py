with open(r'C:\Users\midas\mcm-sdk-phase5\mcm\protocols\tree.py', encoding='utf-8') as f:
    lines = f.readlines()
for i in range(357, 378):
    print(f'{i+1}: {lines[i].rstrip()}')