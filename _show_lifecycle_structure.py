p = r'C:\Users\midas\mcm-sdk-phase5\mcm\protocols\lifecycle.py'
with open(p, encoding='utf-8') as f:
    lines = f.readlines()
for i, line in enumerate(lines):
    if line.strip().startswith('def ') or line.strip().startswith('class '):
        print(f'{i+1}: {line.rstrip()[:90]}')