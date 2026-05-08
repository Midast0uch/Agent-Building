p = r'C:\Users\midas\mcm-sdk-phase5\mcm\protocols\events.py'
with open(p, encoding='utf-8') as f:
    t = f.read()

# The last method ends with )" on its own line, followed by blank lines.
# Find the last "    def " to know the last method name
last_def = t.rindex('    def ')
# Find the next occurrence of something at class-level or EOF
# Add after the last method body ends

# Find where _build_session_edges ends and class ends
# Look for the pattern: whitespace at dedent level indicating end of method
# Simplest: find the last line with content then append before class dedent

# Let me find the end of _build_session_edges
marker = '    def _build_session_edges'
pos = t.rindex(marker)
# Find the last non-empty unindented line before class's final dedent
# The file has no class-ending pattern visible, let me find the end of the file
# and add before it

# Strategy: Find the last method body end, then insert new methods
# The last method _build_session_edges doesn't end in a clear marker.
# Let me use a different approach - find the actual end of the EventsProtocol class

# The class starts at 'class EventsProtocol:'
class_start = t.index('class EventsProtocol:')
# Count indentation of methods (4 spaces)
# The class ends at first non-indented, non-blank line after class start (but there's module-level stuff)
# Actually, the file probably ends inside the class. Let me check.

# Find the last 5 '    def ' entries - they show method hierarchy
parts = t.split('\n')
for i in range(len(parts)-5, len(parts)):
    print(f'{i}: {parts[i].rstrip()[:80]}')

# Class should end where indentation goes back to 0-level (after class body)
# In a Python file, the class often goes to the end. 
# Let me just find the very last indented line and insert before it (before end of class).

# Actually let me look for the pattern of the class being the only top-level thing
# The class has indented methods, and the class itself is at top level.
# The file ends inside the class. So I'll insert before the end of the file.
