"""
Fix mcp.py: remove duplicate self._tree, add _project_root
"""
import sys
path = r"C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py"

with open(path, 'r', encoding='utf-8') as f:
    content = f.read()

# Remove duplicate self._tree line
old = '        self._tree: Optional["EMLTreeProtocol"] = None\n        self._tree: Optional["EMLTreeProtocol"] = None\n'
if old in content:
    content = content.replace(old, '        self._tree: Optional["EMLTreeProtocol"] = None\n', 1)
    print('[1] Removed duplicate self._tree')
elif 'self._tree' in content:
    print('[1] No duplicate found')
else:
    print('[1] ERROR: self._tree not in file')

# Add _project_root before self.server
if 'self._project_root = os.getcwd()' in content:
    print('[2] _project_root already present')
else:
    old2 = '        self.server = Server("MCM-EML")'
    new2 = '        self._project_root = os.getcwd()\n        self.server = Server("MCM-EML")'
    if old2 in content:
        content = content.replace(old2, new2, 1)
        print('[2] Added _project_root')
    else:
        print('[2] ERROR: server line not found')

with open(path, 'w', encoding='utf-8', newline='') as f:
    f.write(content)
print('[3] Written')
