from pathlib import Path
t = Path(r"C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py").read_text(encoding='utf-8')

# Find list_tools ending
i = t.find('health_check')
j = t.find('\n            ]', i)
print(f"health_check tool at {i}, list ends at {j}")
print("---")
print(t[j-100:j+10])
print("---")

# Also find all elif handlers to see where to add run_command
for line_num, line in enumerate(t.split('\n'), 1):
    if 'elif name ==' in line:
        print(f"Line {line_num}: {line.strip()}")
