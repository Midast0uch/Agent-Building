with open(r'C:\Users\midas\mcm-sdk-phase5\mcm\protocols\tree.py', encoding='utf-8') as f:
    lines = f.readlines()
for i, line in enumerate(lines):
    if '_check_mandatory_prereqs' in line or 'prescriptive_for_leaf' in line or i in range(320, 360):
        print(f'{i+1}: {line.rstrip()[:100]}')