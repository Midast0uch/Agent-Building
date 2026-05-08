"""Replace _handle_tool with tree-wrapped version."""
from pathlib import Path

p = Path(r"C:\Users\midas\mcm-sdk-phase5\mcm\mcp.py")
t = p.read_text()

# Find the function boundaries
handle_start = t.index('async def _handle_tool(self, name: str, arguments: dict) -> list[TextContent]:')
handle_def_end = t.index('\n', handle_start) + 1
handle_body_start = t.index('try:', handle_def_end)

# Find end of function (next `async def run` or `def `)
run_idx = t.index('async def run(self):', handle_body_start)
# Go back to find the last line of _handle_tool
# Search backwards from run_idx for the final return
end_search = t.rfind('return [TextContent', 0, run_idx)
last_return_end = t.index('\n', end_search) + 1
# Find the closing of the except block  
except_end = t.index(')]', end_search) + 2
# The except return is on two lines
next_line = t.index('\n', except_end)
if next_line >= run_idx:
    func_end = except_end
else:
    func_end = next_line

# Build the tree-wrapped version
old_body = t[handle_body_start:func_end]

new_body = '''try:
            # ── Tree validation (ALWAYS runs, never blocks) ──
            tree = self._get_tree()
            file_path = self._extract_file(name, arguments)
            validation = None
            result = None
            
            if tree:
                validation = tree.validate_operation(name, file_path, arguments)
                if name in ("edit_file", "write_file") and file_path:
                    integrity = tree.validate_edit(file_path)
                    if integrity.context_warning:
                        validation = integrity

            if name == "get_session":
                compact = arguments.get("compact", False)
                if compact:
                    state = self.mcm.get_state()
                    result = [TextContent(type="text", text=json.dumps({
                        "mode": state.get("mode"),
                        "session_id": state.get("session_id"),
                        "landmarks": len(state.get("state", {}).get("landmarks", [])),
                        "warnings": len(state.get("state", {}).get("warnings", [])),
                    }))]
                else:
                    rich_text = self.mcm.nbl.generate_rich_text()
                    result = [TextContent(type="text", text=rich_text)]

            elif name == "navigate":
                file_path = arguments["file"]
                result = self.mcm.topology.classify(file_path)
                routes = self.mcm.topology.get_pheromone_routes(file_path, limit=4)
                pins = self.mcm.knowledge.search_pins(file_path, limit=3)
                result = [TextContent(type="text", text=json.dumps({
                    "file": file_path,
                    "topology": result,
                    "pheromone_routes": routes,
                    "related_pins": pins,
                    "suggested_next": f"Edit {file_path}, then call record_edit",
                }, indent=2))]

            elif name == "record_edit":
                file_path = arguments["file"]
                description = arguments.get("description", "")
                eid = self.mcm.events.record(
                    agent_id="mcp",
                    event_type="file_edit",
                    description=description,
                    file_path=file_path,
                )
                result = [TextContent(type="text", text=json.dumps({
                    "event_id": eid,
                    "status": "recorded",
                    "suggested_next": f"Run tests, then call record_test('{file_path}', 'pass')",
                }))]

            elif name == "record_create":
                file_path = arguments["file"]
                description = arguments.get("description", "")
                eid = self.mcm.events.record(
                    agent_id="mcp",
                    event_type="file_create",
                    description=description,
                    file_path=file_path,
                )
                result = [TextContent(type="text", text=json.dumps({
                    "event_id": eid,
                    "status": "recorded",
                    "suggested_next": f"Call record_edit('{file_path}') when you edit this file",
                }))]

            elif name == "record_test":
                file_path = arguments["file"]
                test_result = arguments["result"]
                description = arguments.get("description", "")
                eid = self.mcm.events.record_test(
                    test_file=file_path,
                    outcome=test_result,
                    description=description,
                    agent_id="mcp",
                )
                result = [TextContent(type="text", text=json.dumps({
                    "event_id": eid,
                    "status": f"test {test_result}",
                    "suggested_next": "Call mcm_compress() if task is complete",
                }))]

            elif name == "pin_add":
                title = arguments["title"]
                content = arguments.get("content", "")
                pin_type = arguments.get("type", "note")
                tags = arguments.get("tags", [])
                pid = self.mcm.knowledge.add_pin(
                    title=title,
                    pin_type=pin_type,
                    content=content,
                    tags=tags,
                )
                result = [TextContent(type="text", text=json.dumps({
                    "pin_id": pid,
                    "status": "anchored",
                    "suggested_next": "Continue with your task",
                }))]

            elif name == "pin_search":
                query = arguments["query"]
                limit = arguments.get("limit", 5)
                memory = self.mcm.knowledge.search_memory(query, limit=limit)
                result = [TextContent(type="text", text=json.dumps({
                    "query": query,
                    "nbl_context": memory.get("nbl_context", {}),
                    "recent_events": memory.get("recent_events", []),
                    "chain_entries": memory.get("chain_entries", []),
                    "file_nodes": memory.get("file_nodes", []),
                    "pins": memory.get("pins", []),
                    "suggested_next": "Your NBL context is above. Use events, chain, topology, and pins to connect the dots before touching code.",
                }, indent=2))]

            elif name == "pin_list":
                limit = arguments.get("limit", 20)
                results = self.mcm.knowledge.get_pins(limit=limit)
                result = [TextContent(type="text", text=json.dumps(results, indent=2))]

            elif name == "mcm_compress":
                active_task = arguments.get("active_task", "")
                active_files = arguments.get("active_files", [])
                nbl = self.mcm.nbl.generate()
                session_id = self.mcm.get_instance_id()
                self.mcm.lifecycle.save_checkpoint(
                    session_id=session_id,
                    nbl=nbl,
                    active_task=active_task,
                    active_files=active_files,
                )
                # Write force-prune flag
                force_prune_path = Path(
                    os.environ.get("HOME") or os.environ.get("USERPROFILE") or "/tmp"
                ) / ".opencode" / "plugin" / "mcm-force-prune"
                try:
                    force_prune_path.parent.mkdir(parents=True, exist_ok=True)
                    force_prune_path.write_text(str(int(time.time() * 1000)))
                except OSError:
                    pass
                result = [TextContent(type="text", text=json.dumps({
                    "status": "checkpoint_saved",
                    "session_id": session_id,
                    "pruning": "force_prune_scheduled",
                    "suggested_next": "Checkpoint saved + deep prune scheduled. Call mcm_recall(query) to recover knowledge.",
                }))]

            elif name == "mcm_recall":
                query = arguments["query"]
                memory = self.mcm.knowledge.search_memory(query, limit=5)
                nbl = memory.get("nbl_context", {})
                events = memory.get("recent_events", [])
                chain = memory.get("chain_entries", [])
                files = memory.get("file_nodes", [])
                pins = memory.get("pins", [])

                result_text = f'## MCM RECALL: "{query}"\\n\\n'

                if nbl:
                    result_text += "## Your NBL State\\n"
                    result_text += f"Vector: {nbl.get('vector', 'N/A')}\\n"
                    result_text += f"Active files: {nbl.get('active_files', 0)} | Unverified edits: {nbl.get('unverified_edits', 0)}\\n"
                    topo = nbl.get('topology', {})
                    if topo:
                        result_text += f"Topology: {' | '.join(f'{k}:{v}' for k, v in topo.items())}\\n"
                    result_text += "\\n"

                if events:
                    result_text += f"## Recent Events ({len(events)}):\\n"
                    for e in events[:5]:
                        fp = e.get('file_path', 'N/A')
                        et = e.get('event_type', 'unknown')
                        result_text += f"  - {et}: {fp}\\n"
                    result_text += "\\n"

                if chain:
                    result_text += f"## Memory Chain ({len(chain)}):\\n"
                    for c in chain[:3]:
                        insight = c.get('insight', '')
                        if insight:
                            result_text += f"  - {insight[:80]}\\n"
                    result_text += "\\n"

                if files:
                    result_text += f"## Related Files ({len(files)}):\\n"
                    for f in files[:5]:
                        fp = f.get('file_path', 'N/A')
                        conf = f.get('confidence', 0)
                        result_text += f"  - {fp} (confidence: {conf:.2f})\\n"
                    result_text += "\\n"

                if pins:
                    result_text += f"## Related Pins ({len(pins)}):\\n"
                    for p in pins[:5]:
                        result_text += f"  - [{p.get('pin_type', 'note')}] {p.get('title', 'unknown')}\\n"
                else:
                    result_text += "## Related Pins: None found.\\n"

                result_text += "\\nConnect the dots above before searching the codebase."
                result = [TextContent(type="text", text=result_text)]

            elif name == "health_check":
                report = self.mcm.health.check()
                result = [TextContent(type="text", text=json.dumps(report, indent=2))]

            else:
                result = [TextContent(type="text", text=json.dumps({"error": f"Unknown tool: {name}"}))]

            # ── Paired tree operations (after execution) ──
            if tree and result:
                if name == "record_edit":
                    tree.mark_recorded(file_path)
                elif name == "record_test" and arguments.get("result") == "pass":
                    tree.mark_terminal(file_path)
                tree.increment_turn()

            # ── Format response with tree guidance ──
            return self._format_tree_response(validation, result)

        except Exception as e:
            return [TextContent(type="text", text=json.dumps({"error": str(e)}))]'''

# Replace the body
t = t[:handle_body_start] + new_body + t[func_end:]

# Now add the helper methods before `async def run`
# Find where `async def run` is
run_start = t.index('async def run(self):')
helpers = '''
    def _get_tree(self) -> "Optional[EMLTreeProtocol]":
        """Lazy-init EML tree protocol from MCM client components."""
        if self._tree is None and self._mcm is not None:
            self._tree = EMLTreeProtocol(
                store=self._mcm._store,
                topology_protocol=self._mcm.topology,
                knowledge_protocol=self._mcm.knowledge,
                events_protocol=self._mcm.events,
                lifecycle_protocol=self._mcm.lifecycle,
            )
        return self._tree

    def _extract_file(self, name: str, arguments: dict) -> str:
        """Extract file_path from tool arguments. Returns empty string if not applicable."""
        file_tools = {
            "navigate": "file",
            "edit_file": "file",
            "write_file": "file",
            "record_edit": "file",
            "record_create": "file",
            "record_test": "file",
            "partial_read": "file",
            "read_file": "file",
            "targeted_grep": "file",
        }
        if name in file_tools:
            return arguments.get(file_tools[name], "")
        return ""

    def _format_tree_response(self, validation, result: list) -> list:
        """Format tool response with tree guidance prepended.
        
        prescriptive_next is ALWAYS the first text the agent reads.
        context_health is always visible.
        Existing handler JSON is preserved unchanged behind the guidance.
        """
        if not result or not result[0].text:
            return result
        
        text = result[0].text
        
        # Prepend tree prescriptive_next as FIRST text (never buried)
        if validation and validation.prescriptive_next:
            prefix = validation.prescriptive_next + "\\n\\n"
            # Also add context health if available
            if validation.context_health and validation.context_health > 0:
                prefix += f"[context: {int(validation.context_health*100)}%]\\n"
            text = prefix + text
        
        return [TextContent(type="text", text=text)]

'''

t = t[:run_start] + helpers + '\n' + t[run_start:]

p.write_text(t, encoding='utf-8')
print("Done — mcp.py updated with tree wrapper")
