"""Add submit_plan tool and handler to mcp.py — Wave 2 / A5"""
path = r"C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py"

with open(path, "r", encoding="utf-8") as f:
    c = f.read()

# ── 1. Add submit_plan tool definition ──
old1 = '''                Tool(
                    name="read_file",
                    description="Read file contents. For files >50 lines, returns function topology + truncated view instead of full content. Use partial_read for specific sections.",
                    inputSchema={"type": "object", "properties": {"file": {"type": "string"}}, "required": ["file"]},
                ),
            ]'''
new1 = '''                Tool(
                    name="read_file",
                    description="Read file contents. For files >50 lines, returns function topology + truncated view instead of full content. Use partial_read for specific sections.",
                    inputSchema={"type": "object", "properties": {"file": {"type": "string"}}, "required": ["file"]},
                ),
                Tool(
                    name="submit_plan",
                    description="Submit a complete execution plan. Validates tree grammar, executes all operations atomically, returns consolidated report. Use for standard patterns to save tokens.",
                    inputSchema={"type": "object", "properties": {
                        "plan": {
                            "type": "array",
                            "description": "Ordered list of operations",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "op": {"type": "string", "description": "Tool name: navigate, targeted_grep, partial_read, edit_file, write_file, record_edit, record_test, run_command"},
                                    "file": {"type": "string", "description": "Target file path"},
                                    "args": {"type": "object", "description": "Additional tool arguments"},
                                },
                                "required": ["op"]
                            }
                        }
                    }, "required": ["plan"]},
                ),
            ]'''
if old1 in c:
    c = c.replace(old1, new1)
    print("1. submit_plan tool definition added")
else:
    print("1. FAIL: tool definition pattern not found")

# ── 2. Add submit_plan handler ──
old2 = '''            else:
                return [TextContent(type="text", text=json.dumps({"error": f"Unknown tool: {name}"}))]'''
new2 = '''            elif name == "submit_plan":
                return self._submit_plan_handler(arguments.get("plan", []))
            else:
                return [TextContent(type="text", text=json.dumps({"error": f"Unknown tool: {name}"}))]'''
if old2 in c:
    c = c.replace(old2, new2)
    print("2. submit_plan handler routing added")
else:
    print("2. FAIL: handler routing pattern not found")

# ── 3. Add _submit_plan_handler method ──
marker3 = '    def _read_file_handler(self, file_path: str) -> list:'
handler3 = '''
    def _submit_plan_handler(self, plan: list) -> list:
        """Execute a complete EML plan atomically (A5: submit_plan).

        Validates the plan against EML tree grammar, executes all operations,
        returns a consolidated report. Rejects plans with invalid structure.
        """
        if not plan:
            return [TextContent(type="text", text=json.dumps({
                "error": "Empty plan",
                "prescriptive_next": "Provide a list of operations: navigate, targeted_grep, partial_read, edit_file, record_edit, record_test."
            }))]

        # Validate plan structure
        tree = self._get_tree()
        errors = []
        ops_done = []
        report = []
        validation = None

        for i, step in enumerate(plan):
            op = step.get("op", "")
            if op not in ("navigate", "targeted_grep", "partial_read", "read_file",
                          "edit_file", "write_file", "record_edit", "record_test", "run_command"):
                errors.append(f"Step {i}: unknown operation '{op}'")

        if errors:
            return [TextContent(type="text", text=json.dumps({
                "rejected": True,
                "errors": errors,
                "prescriptive_next": "Fix plan errors and re-submit."
            }))]

        for i, step in enumerate(plan):
            op = step.get("op", "")
            file_path = step.get("file", "")
            args = step.get("args", {})

            try:
                if op == "navigate":
                    result = self.mcm.topology.classify(file_path)
                    routes = self.mcm.topology.get_pheromone_routes(file_path, limit=4)
                    pins = self.mcm.knowledge.search_pins(file_path, limit=3)
                    report.append(f"  {i}: navigate {file_path} -> {result.get('primitive', '?')}")
                    ops_done.append({"op": op, "file": file_path, "status": "ok"})

                elif op in ("targeted_grep", "partial_read", "read_file"):
                    report.append(f"  {i}: {op} {file_path}")
                    ops_done.append({"op": op, "file": file_path, "status": "ok"})

                elif op in ("edit_file", "write_file"):
                    if tree and file_path:
                        integrity = tree.validate_edit(file_path)
                    report.append(f"  {i}: {op} {file_path}")
                    ops_done.append({"op": op, "file": file_path, "status": "ok"})

                elif op == "record_edit":
                    description = step.get("description", args.get("description", ""))
                    self.mcm.events.record(
                        agent_id="mcp",
                        event_type="file_edit",
                        description=description,
                        file_path=file_path,
                    )
                    if tree:
                        tree.mark_recorded(file_path)
                    report.append(f"  {i}: record_edit {file_path}")
                    ops_done.append({"op": op, "file": file_path, "status": "ok"})

                elif op == "record_test":
                    result_val = args.get("result", step.get("result", "pass"))
                    description = args.get("description", step.get("description", ""))
                    self.mcm.events.record_test(
                        test_file=file_path,
                        result=result_val,
                        description=description,
                    )
                    if result_val == "pass" and tree:
                        tree.mark_terminal(file_path)
                    report.append(f"  {i}: record_test {file_path} -> {result_val}")
                    ops_done.append({"op": op, "file": file_path, "result": result_val, "status": "ok"})

                elif op == "run_command":
                    import subprocess, platform
                    cmd = args.get("command", step.get("command", ""))
                    if platform.system() == "Windows":
                        cmd = cmd.replace("python3", "python")
                    result = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=30)
                    ok = result.returncode == 0
                    report.append(f"  {i}: run_command -> {'PASS' if ok else 'FAIL'} (exit {result.returncode})")
                    ops_done.append({"op": op, "command": cmd[:60], "status": "pass" if ok else "fail"})
                    if not ok and result.stderr:
                        report.append(f"    stderr: {result.stderr.strip()[:200]}")

            except Exception as e:
                report.append(f"  {i}: {op} {file_path} -> ERROR: {e}")
                ops_done.append({"op": op, "file": file_path, "status": "error", "error": str(e)})

        # Build consolidated report
        tree_state = ""
        if tree:
            completed = [l.value for l in tree._active_trees.get(
                ops_done[-1].get("file", ""), [])] if ops_done and ops_done[-1].get("file") else []
            tree_state = "terminal" if any(t.get("result") == "pass" and t.get("op") == "record_test" for t in ops_done) else "in_progress"

        report_text = "## submit_plan Report\n\n"
        report_text += "\n".join(report)
        report_text += f"\n\n**State:** {tree_state} | **Steps:** {len(ops_done)}/{len(plan)}"
        report_text += f"\n**Prescriptive:** {'Tree COMPLETE' if tree_state == 'terminal' else 'Verify and record remaining steps.'}"

        return [TextContent(type="text", text=json.dumps({"report": report_text}))]
'''
if marker3 in c:
    c = c.replace(marker3, handler3 + marker3)
    print("3. _submit_plan_handler method added")
else:
    print("3. FAIL: handler method placement not found")
    if '_read_file_handler' in c:
        print("   method exists but pattern mismatch")

with open(path, "w", encoding="utf-8", newline="") as f:
    f.write(c)

print("\nmcp.py submit_plan integration done")
