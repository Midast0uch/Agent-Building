with open(r'C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py', encoding='utf-8') as f:
    for i, line in enumerate(f, 1):
        if 495 <= i <= 515:
            print(f'{i}: {line.rstrip()}')