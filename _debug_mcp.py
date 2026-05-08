from pathlib import Path
t = Path(r"C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py").read_text(encoding='utf-8')
old = 'try:\n            if name == "get_session":'
i = t.find(old)
print(f"try line found at: {i}")
print(f"Context: {repr(t[max(0,i-5):i+60])}")
print(f"Matches: {i >= 0}")
