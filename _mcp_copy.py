#!/usr/bin/env python3
"""
MCM SDK — MCP Server (Model Context Protocol)

Thin adapter exposing MCM tools via the Model Context Protocol.
Works with any MCP-compatible client:
  - Claude Desktop
  - Cursor (with MCP support)
  - OpenCode
  - Any MCP client

This replaces the old OpenCode-specific 811-line MCP server.
All logic lives in the compiled SDK — this file just wraps it.

Usage:
    python -m mcm.mcp
    # Or after pip install:
    mcm-mcp

The server uses stdio transport (MCP standard) and exposes:
  - 10 tools (get_session, navigate, record_edit, record_test, etc.)
  - 1 resource (mcm://state)
  - 1 prompt (mcm://workflow)
"""

import json
import sys
import asyncio
import os
import time
from pathlib import Path
from typing import Sequence

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import (
    TextContent,
    Tool,
    Resource,
    Prompt,
    GetPromptResult,
    PromptMessage,
)

from mcm import MCMClient
from mcm.protocols.tree import EMLTreeProtocol
from mcm.protocols.tree import EMLTreeProtocol


class MCMMcpServer:
    """Thin MCP adapter around MCMClient.
    
    MCMClient is lazily initialized on first tool call to avoid blocking
    MCP server startup with database probes. Only the first request pays
    the init cost; subsequent calls use the cached client.
    """

    def __init__(self, db_path: str = "coordinates.db", license_key: str = None):
        self._db_path = db_path
        self._license_key = license_key
        self._mcm: Optional["MCMClient"] = None
        self._tree: Optional[EMLTreeProtocol] = None
        self._tree: Optional[EMLTreeProtocol] = None
        self.server = Server("MCM-EML")
        self._register_handlers()

    @property
    def mcm(self) -> "MCMClient":
        """Lazy-init MCMClient on first access. Safe — only one init per server."""
        if self._mcm is None:
            self._mcm = MCMClient(db_path=self._db_path, license_key=self._license_key)
        return self._mcm

    def _register_handlers(self):
        @self.server.list_tools()
        async def list_tools() -> list[Tool]:
            return [
                Tool(
                    name="get_session",
                    description="Decode NBL state and get current context. Call FIRST at session start.",
                    inputSchema={"type": "object", "properties": {"compact": {"type": "boolean", "default": False}}, "required": []},
                ),
                Tool(
                    name="navigate",
                    description="Get file topology, confidence, and pheromone routes before editing. ALWAYS call before editing a file.",
                    inputSchema={"type": "object", "properties": {"file": {"type": "string"}}, "required": ["file"]},
                ),
                Tool(
                    name="record_edit",
                    description="Record a file edit event. Call after editing.",
                    inputSchema={"type": "object", "properties": {"file": {"type": "string"}, "description": {"type": "string"}}, "required": ["file"]},
                ),
                Tool(
                    name="record_create",
                    description="Record a file creation event. Call after creating a new file.",
                    inputSchema={"type": "object", "properties": {"file": {"type": "string"}, "description": {"type": "string"}}, "required": ["file"]},
                ),
                Tool(
                    name="record_test",
                    description="Record a test run result. Call after running tests.",
                    inputSchema={"type": "object", "properties": {"file": {"type": "string"}, "result": {"type": "string", "enum": ["pass", "fail"]}, "description": {"type": "string"}}, "required": ["file", "result"]},
                ),
                Tool(
                    name="pin_add",
                    description="Anchor a Primordial Information Node. Persist decisions, references, code patterns.",
                    inputSchema={"type": "object", "properties": {"title": {"type": "string"}, "content": {"type": "string"}, "type": {"type": "string", "default": "note"}, "tags": {"type": "array", "items": {"type": "string"}}}, "required": ["title"]},
                ),
                Tool(
                    name="pin_search",
                    description="Search PiNs by query. Use to recall knowledge.",
                    inputSchema={"type": "object", "properties": {"query": {"type": "string"}, "limit": {"type": "integer", "default": 5}}, "required": ["query"]},
                ),
                Tool(
                    name="pin_list",
                    description="List all PiNs. Use when you want to see all knowledge nodes, not search.",
                    inputSchema={"type": "object", "properties": {"limit": {"type": "integer", "default": 20}}, "required": []},
                ),
                Tool(
                    name="mcm_compress",
                    description="Save a checkpoint of current state. Call ONCE after completing a task.",
                    inputSchema={"type": "object", "properties": {"active_task": {"type": "string"}, "active_files": {"type": "array", "items": {"type": "string"}}}, "required": []},
                ),
                Tool(
                    name="mcm_recall",
                    description="Recall specific detail from memory after compression.",
                    inputSchema={"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
                ),
                Tool(
                    name="health_check",
                    description="Run a full health check on the coordinate database.",
                    inputSchema={"type": "object", "properties": {}, "required": []},
                ),
                Tool(
                    name="run_command",
                    description="Run a shell command. python3 -> python on Windows. Use for verification.",
                    inputSchema={"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]},
                ),
                Tool(
                    name="read_file",
                    description="Read file contents. For files >50 lines, returns function topology + truncated view instead of full content. Use partial_read for specific sections.",
                    inputSchema={"type": "object", "properties": {"file": {"type": "string"}}, "required": ["file"]},
                ),
            ]

        @self.server.list_resources()
        async def list_resources() -> list[Resource]:
            return [
                Resource(
                    uri="mcm://state",
                    name="MCM State",
                    mimeType="application/json",
                    description="Current NBL state, topology, landmarks, and warnings",
                ),
            ]

        @self.server.read_resource()
        async def read_resource(uri: str) -> str:
            if uri == "mcm://state":
                state = self.mcm.get_state()
                return json.dumps(state, indent=2)
            return "{}"

        @self.server.list_prompts()
        async def list_prompts() -> list[Prompt]:
            return [
                Prompt(
                    name="mcm_workflow",
                    description="MCM prescriptive workflow guide",
                ),
            ]

        @self.server.get_prompt()
        async def get_prompt(name: str, arguments: dict = None) -> GetPromptResult:
            if name == "mcm_workflow":
                return GetPromptResult(
                    description="MCM workflow",
                    messages=[
                        PromptMessage(
                            role="user",
                            content=TextContent(
                                text=(
                                    "MCM Workflow:\n"
                                    "1. get_session() — decode NBL state at session start\n"
                                    "2. navigate(file) — check topology before editing\n"
                                    "3. Edit the file (your normal workflow)\n"
                                    "4. record_edit(file) — track the change\n"
                                    "5. Run tests\n"
                                    "6. record_test(file, result) — track test outcome\n"
                                    "7. mcm_compress() — save checkpoint when task is done\n"
                                    "8. pin_add(title) — anchor decisions as PiNs\n"
                                )
                            ),
                        ),
                    ],
                )
            return GetPromptResult(description="", messages=[])

        @self.server.call_tool()
        async def call_tool(name: str, arguments: dict) -> list[TextContent]:
            return await self._handle_tool(name, arguments)

    async def _handle_tool(self, name: str, arguments: dict) -> list[TextContent]:
        try:
            # ── Tree validation (always runs, never blocks) ──
            tree = self._get_tree()
            file_path = self._extract_file(name, arguments)
            validation = None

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
                    return [TextContent(type="text", text=json.dumps({
                        "mode": state.get("mode"),
                        "session_id": state.get("session_id"),
                        "landmarks": len(state.get("state", {}).get("landmarks", [])),
                        "warnings": len(state.get("state", {}).get("warnings", [])),
                    }))]
                else:
                    rich_text = self.mcm.nbl.generate_rich_text()
                    return [TextContent(type="text", text=rich_text)]

            elif name == "navigate":
                file_path = arguments["file"]
                result = self.mcm.topology.classify(file_path)
                routes = self.mcm.topology.get_pheromone_routes(file_path, limit=4)
                pins = self.mcm.knowledge.search_pins(file_path, limit=3)
                return [TextContent(type="text", text=json.dumps({
                    "file": file_path,
                    "topology": result,
                    "pheromone_routes": routes,
                    "related_pins": pins,
                    "suggested_next": f"Edit {file_path}, then call record_edit('{file_path}')",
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
                return [TextContent(type="text", text=json.dumps({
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
                return [TextContent(type="text", text=json.dumps({
                    "event_id": eid,
                    "status": "recorded",
                    "suggested_next": f"Call record_edit('{file_path}') when you edit this file",
                }))]

            elif name == "record_test":
                file_path = arguments["file"]
                result = arguments["result"]
                description = arguments.get("description", "")
                eid = self.mcm.events.record_test(
                    test_file=file_path,
                    outcome=result,
                    description=description,
                    agent_id="mcp",
                )
                return [TextContent(type="text", text=json.dumps({
                    "event_id": eid,
                    "status": f"test {result}",
                    "suggested_next": "Call mcm_compress() if task is complete",
                }))]

            elif name == "run_command":
                command = arguments["command"]
                # Platform translation: python3 -> python on Windows
                if sys.platform == "win32":
                    command = command.replace("python3", "python")
                import subprocess
                try:
                    proc = subprocess.run(
                        command, shell=True, capture_output=True, text=True,
                        timeout=30, cwd=self._project_root or "."
                    )
                    stdout = proc.stdout.strip()
                    stderr = proc.stderr.strip()
                    exit_code = proc.returncode
                    result_text = json.dumps({
                        "exit_code": exit_code,
                        "stdout": stdout[-2000:] if len(stdout) > 2000 else stdout,
                        "stderr": stderr[-500:] if len(stderr) > 500 else stderr,
                        "command": command,
                    })
                except subprocess.TimeoutExpired:
                    result_text = json.dumps({"error": "Command timed out after 30s", "command": command})
                except FileNotFoundError:
                    result_text = json.dumps({"error": f"Command not found: {command.split()[0] if command else ''}", "command": command})
                result = [TextContent(type="text", text=result_text)]

            elif name == "read_file":
                result = self._read_file_handler(arguments["file"])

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
                return [TextContent(type="text", text=json.dumps({
                    "pin_id": pid,
                    "status": "anchored",
                    "suggested_next": "Continue with your task",
                }))]

            elif name == "pin_search":
                query = arguments["query"]
                limit = arguments.get("limit", 5)
                memory = self.mcm.knowledge.search_memory(query, limit=limit)
                return [TextContent(type="text", text=json.dumps({
                    "query": query,
                    "nbl_context": memory.get("nbl_context", {}),
                    "recent_events": memory.get("recent_events", []),
                    "chain_entries": memory.get("chain_entries", []),
                    "file_nodes": memory.get("file_nodes", []),
                    "pins": memory.get("pins", []),
                    "suggested_next": "Your NBL context is above. Use events, chain, topology, and pins to connect the dots before searching the codebase.",
                }, indent=2))]

            elif name == "pin_list":
                limit = arguments.get("limit", 20)
                results = self.mcm.knowledge.get_pins(limit=limit)
                return [TextContent(type="text", text=json.dumps(results, indent=2))]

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
                # Write force-prune flag: the OpenCode plugin's messages.transform
                # hook reads this file and triggers aggressive pruning on the next turn,
                # clearing read outputs and oversized tool results immediately.
                force_prune_path = Path(
                    os.environ.get("HOME") or os.environ.get("USERPROFILE") or "/tmp"
                ) / ".opencode" / "plugin" / "mcm-force-prune"
                try:
                    force_prune_path.parent.mkdir(parents=True, exist_ok=True)
                    force_prune_path.write_text(str(int(time.time() * 1000)))
                except OSError:
                    pass  # Non-fatal — pruning will still happen on threshold
                return [TextContent(type="text", text=json.dumps({
                    "status": "checkpoint_saved",
                    "session_id": session_id,
                    "pruning": "force_prune_scheduled",
                    "suggested_next": "Checkpoint saved + deep prune scheduled. Call mcm_recall(query) to recover knowledge — use grep for specific lines, do NOT re-read entire files.",
                }))]

            elif name == "mcm_recall":
                query = arguments["query"]
                memory = self.mcm.knowledge.search_memory(query, limit=5)
                nbl = memory.get("nbl_context", {})
                events = memory.get("recent_events", [])
                chain = memory.get("chain_entries", [])
                files = memory.get("file_nodes", [])
                pins = memory.get("pins", [])

                result_text = f"## MCM RECALL: \"{query}\"\n\n"

                # NBL Context first
                if nbl:
                    result_text += f"## Your NBL State\n"
                    result_text += f"Vector: {nbl.get('vector', 'N/A')}\n"
                    result_text += f"Active files: {nbl.get('active_files', 0)} | Unverified edits: {nbl.get('unverified_edits', 0)}\n"
                    topo = nbl.get('topology', {})
                    if topo:
                        result_text += f"Topology: {' | '.join(f'{k}:{v}' for k, v in topo.items())}\n"
                    result_text += "\n"

                # Recent events
                if events:
                    result_text += f"## Recent Events ({len(events)}):\n"
                    for e in events[:5]:
                        fp = e.get('file_path', 'N/A')
                        et = e.get('event_type', 'unknown')
                        result_text += f"  • {et}: {fp}\n"
                    result_text += "\n"

                # Memory chain
                if chain:
                    result_text += f"## Memory Chain ({len(chain)}):\n"
                    for c in chain[:3]:
                        insight = c.get('insight', '')
                        if insight:
                            result_text += f"  • {insight[:80]}\n"
                    result_text += "\n"

                # File nodes
                if files:
                    result_text += f"## Related Files ({len(files)}):\n"
                    for f in files[:5]:
                        fp = f.get('file_path', 'N/A')
                        conf = f.get('confidence', 0)
                        result_text += f"  • {fp} (confidence: {conf:.2f})\n"
                    result_text += "\n"

                # Pins
                if pins:
                    result_text += f"## Related Pins ({len(pins)}):\n"
                    for p in pins[:5]:
                        result_text += f"  • [{p.get('pin_type', 'note')}] {p.get('title', 'unknown')}\n"
                else:
                    result_text += "## Related Pins: None found.\n"

                result_text += "\nConnect the dots above before searching the codebase."
                return [TextContent(type="text", text=result_text)]

            elif name == "health_check":
                report = self.mcm.health.check()
                return [TextContent(type="text", text=json.dumps(report, indent=2))]

            else:
                return [TextContent(type="text", text=json.dumps({"error": f"Unknown tool: {name}"}))]

            # ── Paired tree operations (after execution) ──
            if tree and result:
                if name == "record_edit":
                    tree.mark_recorded(file_path)
                elif name == "record_test":
                    # A2: Only advance to TERMINAL on "pass". Fail stays in REFLECT.
                    # A3: Check record_edit exists before marking terminal.
                    test_result = arguments.get("result", "")
                    if test_result == "pass":
                        # A3: verify record_edit exists for this file in current session
                        if self.mcm.events:
                            last_recorded = self.mcm.events.get_last_recorded_hash(file_path)
                            if last_recorded is None:
                                # No record_edit found — override prescriptive
                                validation.prescriptive_next = (
                                    f"⚠️  No record_edit found for {file_path}. "
                                    f"Call record_edit('{file_path}') first, "
                                    f"then record_test('{file_path}', 'pass')."
                                )
                            else:
                                tree.mark_terminal(file_path)
                        else:
                            tree.mark_terminal(file_path)
                    else:
                        # A2: record_test(fail) — don't advance, guide re-edit
                        validation.prescriptive_next = (
                            f"record_test() indicated failure for {file_path}. "
                            f"Re-edit {file_path} and ensure tests pass before recording a 'pass'."
                        )
                elif name == "run_command":
                    # A2: Detect test failure from exit code
                    try:
                        if result and result[0].text:
                            run_data = json.loads(result[0].text)
                            exit_code = run_data.get("exit_code", 0)
                            if exit_code != 0:
                                validation.prescriptive_next = (
                                    f"Tests failed (exit {exit_code}). "
                                    f"Correct the issue in {file_path} (edit_file) and re-verify."
                                )
                    except Exception:
                        pass
                tree.increment_turn()

            # ── Format response with tree guidance ──
            return self._format_tree_response(validation, result)

        except Exception as e:
            return [TextContent(type="text", text=json.dumps({"error": str(e)}))]

    def _read_file_handler(self, file_path: str) -> list:
        """File read with size-based redirection (A1).
        
        ≤50 lines: full content
        51-500 lines: function map + first 50 lines + redirect to partial_read
        >500 lines: function map + redirect to navigate/partial_read
        """
        from pathlib import Path
        
        try:
            size = self.mcm.topology.get_file_size(file_path)
        except Exception:
            size = 0
        
        # Read full content for very small files
        if size <= 50:
            try:
                content = Path(file_path).read_text(encoding="utf-8", errors="replace")
                return [TextContent(type="text", text=content)]
            except Exception as e:
                return [TextContent(type="text", text=json.dumps({"error": str(e)}))]
        
        # Medium/large: return topology + truncated content + redirection
        try:
            fn_map = self.mcm.topology.get_function_map(file_path)
        except Exception:
            fn_map = {}
        
        # First 50 lines for context
        try:
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                first_lines = "".join(f.readline() for _ in range(50))
        except Exception:
            first_lines = "(could not read file)"
        
        response_data = {
            "file": file_path,
            "size_lines": size,
            "function_map": fn_map,
            "first_50_lines": first_lines,
        }
        
        if size <= 500:
            response_data["guidance"] = (
                f"This file is {size} lines. The DB has function topology above. "
                "Use targeted_grep('function_name') to find specific insertion points. "
                "Use partial_read(start, end) to read only the relevant section. "
                "Full file read is not recommended for files >50 lines."
            )
        else:
            msg2 = f"This file is {size} lines (large). Use navigate() for full topology "
            msg2 += "and partial_read() for specific sections. Full file read is not "
            msg2 += "recommended for large files."
            response_data["guidance"] = msg2
        
        return [TextContent(type="text", text=json.dumps(response_data, indent=2))]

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
        """Extract file_path from tool arguments."""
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
        Existing handler JSON is preserved unchanged.
        """
        if not result or not result[0].text:
            return result

        text = result[0].text

        if validation and validation.prescriptive_next:
            prefix = validation.prescriptive_next + "\n\n"
            if validation.context_health and validation.context_health > 0:
                prefix += f"[context: {int(validation.context_health*100)}%]\n"
            text = prefix + text

        return [TextContent(type="text", text=text)]

    async def run(self):
        async with stdio_server() as streams:
            await self.server.run(
                streams[0],
                streams[1],
                self.server.create_initialization_options(),
            )


def main():
    import argparse
    parser = argparse.ArgumentParser(description="MCM MCP Server")
    parser.add_argument("--db", default="coordinates.db", help="Path to database")
    parser.add_argument("--license", default=None, help="License key")
    args = parser.parse_args()

    server = MCMMcpServer(db_path=args.db, license_key=args.license)
    asyncio.run(server.run())


if __name__ == "__main__":
    main()
