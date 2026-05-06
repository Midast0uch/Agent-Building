import re

with open('bootstrap/session_start.py', 'r', encoding='utf-8') as f:
    content = f.read()

# Print what we're looking for
print('Looking for:', repr('def log(message: str):'))
print('In content:', 'def log(message: str):' in content)

# Replace the function signature
old_sig = 'def log(message: str):'
new_sig = 'def log(message: str, level: str = "INFO"):'
if old_sig in content:
    content = content.replace(old_sig, new_sig, 1)
    print("Replaced signature")
else:
    print("Could not find signature")

# Now let's look for the exact content around the log function
idx = content.find('def log')
print(f"Found def log at index: {idx}")
if idx >= 0:
    print(f"Content: {repr(content[idx:idx+100])}")

with open('bootstrap/session_start.py', 'w', encoding='utf-8') as f:
    f.write(content)