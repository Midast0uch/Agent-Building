"""Add replay_task tool + handler to mcp.py (A6)"""
path = r"C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py"
with open(path, "r", encoding="utf-8") as f:
    c = f.read()

# 1. Add tool definition after submit_plan
replay_tool = '''        Tool(name="replay_task",
             description="Replay a previously successful task from the DB. Provide a task name or run_id to execute the proven path instantly. Near-zero token cost for repeated tasks.",
             inputSchema={
                 "type": "object",
                 "properties": {
                     "task_name": {"type": "string", "description": "Task name to match (e.g., 'add_find_users_by_city')"},
                     "run_id": {"type": "string", "description": "Specific run_id to replay"},
                 },
                 "required": [],
             }),
'''

c = c.replace(
    'Tool(name="submit_plan",',
    replay_tool + '        Tool(name="submit_plan",'
)

# 2. Add replay_task handler before submit_plan handler
replay_handler = '''            elif name == "replay_task":
                result = await self._replay_task_handler(arguments)

'''
c = c.replace(
    '            elif name == "submit_plan":',
    replay_handler + '            elif name == "submit_plan":'
)

# 3. Add _replay_task_handler method before _submit_plan_handler
replay_method = '''    async def _replay_task_handler(self, arguments: dict) -> list[TextContent]:
        """A6: Execute a previously successful task path from the DB."""
        task_name = arguments.get("task_name", "")
        run_id = arguments.get("run_id", "")

        replay = self.mcm.events.suggest_instant_replay(task_name=task_name)
        if not replay or not replay.get("available"):
            return [TextContent(type="text", text=json.dumps({
                "error": f"No completed replay found for task_name='{task_name}'",
                "replay_available": False
            }))]

        # Get the best matching run
        best = replay["best"]
        tool_calls = best.get("tool_calls", [])
        eml_tree = best.get("eml_tree", {})

        # Prefer eml_tree plan over raw tool_calls
        plan = eml_tree.get("plan", []) if eml_tree else []
        if not plan and tool_calls:
            plan = tool_calls

        if not plan:
            return [TextContent(type="text", text=json.dumps({
                "error": "Replay found but no executable plan stored",
                "match": best
            }))]

        # Validate and execute the plan
        plan_text = json.dumps(plan)
        validation = self.mcm.tree.validate_plan(plan) if hasattr(self.mcm.tree, 'validate_plan') else None

        ops_done = []
        for step in plan:
            op = step.get("op", step.get("tool", ""))
            file = step.get("file", step.get("file_path", ""))
            args = step.get("args", step.get("arguments", {}))
            if not op:
                continue

            try:
                handler_args = {"file_path": file, **args} if file else args
                handler_args["description"] = step.get("description", "replay_task execution")
                result = await self._dispatch_handler(op, handler_args)
                ops_done.append({"op": op, "file": file, "result": "ok"})
            except Exception as e:
                ops_done.append({"op": op, "file": file, "result": f"failed: {e}"})
                break

        # Mark terminal if all succeeded
        if all(o["result"] == "ok" for o in ops_done):
            for step in ops_done:
                f = step.get("file")
                if f:
                    tree = self._get_tree()
                    if tree:
                        tree.mark_terminal(f)

        tree_state = "terminal" if all(o["result"] == "ok" for o in ops_done) else "in_progress"
        return [TextContent(type="text", text=json.dumps({
            "report": f"## replay_task\nSource: {best.get('task_name','')} ({best.get('turns',0)}t/{best.get('input_tokens',0)}tk)\\n\\nState: {tree_state} | Steps: {len(ops_done)}/{len(plan)}",
            "steps": ops_done,
            "state": tree_state
        }))]

'''
c = c.replace(
    '    async def _submit_plan_handler(self,',
    replay_method + '    async def _submit_plan_handler(self,'
)

with open(path, "w", encoding="utf-8", newline="") as f:
    f.write(c)
print("Added replay_task tool + handler to mcp.py")
