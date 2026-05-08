with open(r'C:\Users\midas\mcm-sdk-phase5\mcm\protocols\tree.py', encoding='utf-8') as f:
    for i, line in enumerate(f, 1):
        if 'EML:' in line:
            print(f'{i}: {line.strip()}')