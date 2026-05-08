p = r'C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py'
with open(p, encoding='utf-8') as f:
    t = f.read()

old = '''        if size <= 500:
            response_data["guidance"] = (
                f"This file is {size} lines. The DB has function topology above. "
                "Use targeted_grep(\\"function_name\\") to find specific insertion points. "
                "Use partial_read(start, end) to read only the relevant section. "
                "Full file read is not recommended for files >50 lines."
            )'''

new = '''        if size <= 500:
            msg = f"This file is {size} lines. The DB has function topology above. "
            msg += "Use targeted_grep('function_name') to find specific insertion points. "
            msg += "Use partial_read(start, end) to read only the relevant section. "
            msg += "Full file read is not recommended for files >50 lines."
            response_data["guidance"] = msg'''

t = t.replace(old, new)

old2 = '''            response_data["guidance"] = (
                f"This file is {size} lines (large). Use navigate() for full topology "
                "and partial_read() for specific sections. Full file read is not "
                "recommended for large files."
            )'''

new2 = '''            msg2 = f"This file is {size} lines (large). Use navigate() for full topology "
            msg2 += "and partial_read() for specific sections. Full file read is not "
            msg2 += "recommended for large files."
            response_data["guidance"] = msg2'''

t = t.replace(old2, new2)

with open(p, 'w', encoding='utf-8') as f:
    f.write(t)

print("Fixed")