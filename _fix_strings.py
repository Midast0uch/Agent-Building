"""Fix broken string literals in _submit_plan_handler"""
path = r"C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py"

with open(path, "r", encoding="utf-8") as f:
    c = f.read()

# Fix the broken multi-line strings in _submit_plan_handler
old = '''        report_text = "## submit_plan Report

"
        report_text += "
".join(report)
        report_text += f"

**State:** {tree_state} | **Steps:** {len(ops_done)}/{len(plan)}"
        report_text += f"
**Prescriptive:** {'Tree COMPLETE' if tree_state == 'terminal' else 'Verify and record remaining steps.'}"'''

new = '''        report_text = "## submit_plan Report\\n\\n"
        report_text += "\\n".join(report)
        report_text += f"\\n\\n**State:** {tree_state} | **Steps:** {len(ops_done)}/{len(plan)}"
        report_text += f"\\n**Prescriptive:** {'Tree COMPLETE' if tree_state == 'terminal' else 'Verify and record remaining steps.'}"'''

if old in c:
    c = c.replace(old, new)
    print("Fixed broken strings")
else:
    print("Pattern not found — searching...")
    # Try a broader pattern
    idx = c.find('report_text = "## submit_plan Report')
    if idx >= 0:
        # Find the end of the handler
        end_idx = c.find("def _read_file_handler", idx)
        if end_idx < 0:
            end_idx = c.find("def _format_tree_response", idx)
        if end_idx > 0:
            broken = c[idx:end_idx]
            print(f"Broken section at index {idx}-{end_idx}:")
            print(repr(broken[:200]))
            # Replace the broken section
            fixed = '''        report_text = "## submit_plan Report\\n\\n"
        report_text += "\\n".join(report)
        report_text += f"\\n\\n**State:** {tree_state} | **Steps:** {len(ops_done)}/{len(plan)}"
        report_text += f"\\n**Prescriptive:** {'Tree COMPLETE' if tree_state == 'terminal' else 'Verify and record remaining steps.'}"

        return [TextContent(type="text", text=json.dumps({"report": report_text}))]
'''
            c = c[:idx] + fixed + c[end_idx:]
            print("Fixed via index replacement")

with open(path, "w", encoding="utf-8", newline="") as f:
    f.write(c)
print("Done")
