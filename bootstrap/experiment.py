#!/usr/bin/env python3
"""
MCM Experiment Harness — Autoresearch Compliance Testing

Runs a local model through a standard task with MCM tools and measures
compliance metrics: navigate_rate, verify_rate, compress_rate, recall_rate,
completion, and correction_rate.

Usage:
    python3 bootstrap/experiment.py --task A --model qwopus3.5-9b-v3
    python3 bootstrap/experiment.py --task B --model qwopus3.5-9b-v3 --param suggested_next=exclude
    python3 bootstrap/experiment.py --list-tasks
    python3 bootstrap/experiment.py --list-params

The harness sends prompts to the local model via LM Studio's OpenAI-compatible API,
processes tool calls, and measures whether the model follows the MCM workflow.
"""

import sys
import os
import json
import argparse
import time
import subprocess
from datetime import datetime
from typing import Dict, List, Any, Optional, Tuple

# Resolve paths
script_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, script_dir)
from coordinates import CoordinateStore

DATABASE_PATH = os.path.join(script_dir, "..", "data", "databases", "coordinates.db")

# ─── LM Studio API ──────────────────────────────────────────

DEFAULT_BASE_URL = "http://192.168.0.32:1234/v1"
DEFAULT_MODEL = "qwopus3.5-9b-v3"
MINIMAX_MODEL = "minimax-m2.5"
MAX_TURNS = 15  # Maximum tool call turns before stopping
MAX_TOKENS = 512  # Max tokens per model response
MAX_TOKENS_MINIMAX = 1024  # MiniMax needs more tokens per response

# Load OpenCode Go API credentials from .env file (gitignored, never committed)
# This key routes through OpenCode's proxy to access MiniMax M2.5
_OPENCODE_API_KEY = None
_OPENCODE_BASE_URL = None


def _load_minimax_credentials():
    """Load OpenCode Go API credentials from .env file.
    These credentials route through OpenCode's proxy to access MiniMax M2.5."""
    global _OPENCODE_API_KEY, _OPENCODE_BASE_URL
    if _OPENCODE_API_KEY is not None:
        return  # Already loaded

    # Try .env file in workspace root
    env_path = os.path.join(script_dir, "..", ".env")
    if os.path.exists(env_path):
        with open(env_path, "r") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, value = line.split("=", 1)
                    key = key.strip()
                    value = value.strip()
                    if key == "OPENCODE_API_KEY":
                        _OPENCODE_API_KEY = value
                    elif key == "OPENCODE_BASE_URL":
                        _OPENCODE_BASE_URL = value

    # Fall back to environment variables
    if not _OPENCODE_API_KEY:
        _OPENCODE_API_KEY = os.environ.get("OPENCODE_API_KEY", "")
    if not _OPENCODE_BASE_URL:
        _OPENCODE_BASE_URL = os.environ.get(
            "OPENCODE_BASE_URL", "https://opencode.ai/zen/go/v1"
        )


def call_lm_studio(
    messages: List[Dict],
    tools: List[Dict],
    model: str = DEFAULT_MODEL,
    base_url: str = DEFAULT_BASE_URL,
    max_tokens: int = MAX_TOKENS,
) -> Dict:
    """Call LM Studio or MiniMax chat completion API.
    Routes MiniMax models through the MiniMax API directly (with .env credentials)."""
    import urllib.request
    import urllib.error

    # Route MiniMax models through the OpenCode Go proxy
    if model == MINIMAX_MODEL:
        _load_minimax_credentials()
        base_url = _OPENCODE_BASE_URL or "https://opencode.ai/zen/go/v1"
        api_key = _OPENCODE_API_KEY or ""

        data = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
        }
        if tools:
            data["tools"] = tools

        req = urllib.request.Request(
            f"{base_url}/chat/completions",
            data=json.dumps(data).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
                "User-Agent": "opencode-cli/1.0",
            },
        )

        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                result = json.loads(resp.read().decode("utf-8"))
                # Normalize usage field — OpenCode proxy may use different keys
                if "usage" in result and result["usage"] is not None:
                    usage = result["usage"]
                    if "prompt_tokens" not in usage and "input_tokens" in usage:
                        usage["prompt_tokens"] = usage["input_tokens"]
                    if "completion_tokens" not in usage and "output_tokens" in usage:
                        usage["completion_tokens"] = usage["output_tokens"]
                return result
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")
            return {"error": f"HTTP {e.code}: {body[:200]}"}
        except Exception as e:
            return {"error": str(e)}

    # Default: LM Studio (local, no auth needed)
    data = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
    }
    if tools:
        data["tools"] = tools

    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=json.dumps(data).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )

    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            result = json.loads(resp.read().decode("utf-8"))
            # Normalize usage field — different providers may use different keys
            if "usage" in result and result["usage"] is not None:
                usage = result["usage"]
                if "prompt_tokens" not in usage and "input_tokens" in usage:
                    usage["prompt_tokens"] = usage["input_tokens"]
                if "completion_tokens" not in usage and "output_tokens" in usage:
                    usage["completion_tokens"] = usage["output_tokens"]
            return result
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        return {"error": f"HTTP {e.code}: {body[:200]}"}
    except Exception as e:
        return {"error": str(e)}


# ─── MCM Tool Definitions ───────────────────────────────────

MCM_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_session",
            "description": "Decode NBL state and get current session context: gate, landmarks, progress, file topology, gradient warnings. Call this FIRST at session start to decode the NBL you received.",
            "parameters": {
                "type": "object",
                "properties": {
                    "compact": {
                        "type": "boolean",
                        "description": "Compact output for post-condense refresh",
                        "default": False,
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "navigate",
            "description": "Get file context before editing: topology, confidence, gradient warnings, pheromone routes. ALWAYS call this before editing a file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "file": {
                        "type": "string",
                        "description": "Path to the file you want to navigate to before editing",
                    }
                },
                "required": ["file"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "record_edit",
            "description": "Record that a file was edited. Call this after editing a file to track it in the coordinate database.",
            "parameters": {
                "type": "object",
                "properties": {
                    "file": {
                        "type": "string",
                        "description": "Path to the file that was edited",
                    },
                    "description": {
                        "type": "string",
                        "description": "Brief description of the edit",
                    },
                },
                "required": ["file"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "record_test",
            "description": "Record a test run with its result. Call this after running a test to track pass/fail history.",
            "parameters": {
                "type": "object",
                "properties": {
                    "file": {"type": "string", "description": "Test file path"},
                    "result": {
                        "type": "string",
                        "enum": ["pass", "fail"],
                        "description": "Test result",
                    },
                    "description": {
                        "type": "string",
                        "description": "Test description",
                    },
                },
                "required": ["file", "result"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "mcm_compress",
            "description": "Self-compact your memory. Saves state and returns full NBL block with landmarks, coordinates, mycelium, chain data. After: call mcm_recall(query) to recover knowledge, then use edit_file() to make changes. If you need specific code lines, use run_command with grep/sed — do NOT re-read the entire file.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read the contents of a file. Only call this ONCE per file — do NOT re-read files you've already seen. If you need specific lines after compress, use run_command with grep/sed instead.",
            "parameters": {
                "type": "object",
                "properties": {
                    "file": {
                        "type": "string",
                        "description": "Path to the file to read",
                    }
                },
                "required": ["file"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Write content to a file. Only use this for creating new files. For editing existing files, use edit_file instead. Do NOT re-read the file before writing.",
            "parameters": {
                "type": "object",
                "properties": {
                    "file": {
                        "type": "string",
                        "description": "Path to the file to write",
                    },
                    "content": {
                        "type": "string",
                        "description": "The new content to write to the file",
                    },
                },
                "required": ["file", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_command",
            "description": "Run a shell command to verify changes (e.g., python3 -c 'import ast; ...' for syntax checks).",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Shell command to run"}
                },
                "required": ["command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "edit_file",
            "description": "Edit a file by replacing old text with new text. Use this for targeted edits — do NOT re-read the entire file. If you need specific lines, use run_command with grep.",
            "parameters": {
                "type": "object",
                "properties": {
                    "file": {
                        "type": "string",
                        "description": "Path to the file to edit",
                    },
                    "old_text": {
                        "type": "string",
                        "description": "The exact text to find and replace",
                    },
                    "new_text": {
                        "type": "string",
                        "description": "The replacement text",
                    },
                },
                "required": ["file", "old_text", "new_text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "mcm_recall",
            "description": "Recall specific detail from your memory graph after compression. Returns PiN results plus full NBL block with landmarks, coordinates, mycelium, chain data. After: use edit_file() to make the change. If you need specific code, use run_command with grep/sed — do NOT re-read the entire file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "What to recall: a file name, topic, keyword, or 'previous task'",
                    }
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "pin_add",
            "description": "Anchor a Primordial Information Node into the project memory graph. Use this to persist important knowledge.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Title for this PiN"},
                    "pin_type": {
                        "type": "string",
                        "enum": [
                            "note",
                            "file",
                            "folder",
                            "image",
                            "doc",
                            "url",
                            "decision",
                            "fragment",
                        ],
                        "description": "Type of knowledge node",
                    },
                    "content": {
                        "type": "string",
                        "description": "Markdown body or description",
                    },
                    "tags": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Tags for categorization",
                    },
                },
                "required": ["title"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "pin_search",
            "description": "Search PiNs by title, content, tags, or file references. Use this to find previously stored knowledge.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query"},
                    "limit": {
                        "type": "number",
                        "description": "Max results to return",
                        "default": 20,
                    },
                },
                "required": ["query"],
            },
        },
    },
]


# ─── Tool Call Simulator ─────────────────────────────────────


def execute_tool_call(tool_name: str, tool_args: Dict) -> str:
    """Execute an MCM tool call by running the corresponding Python script.

    Also builds the coordinate graph properly: chain entries with coords,
    pheromone routes, file node updates, and topology dimensions.
    """
    # Get or create a thread ID for chain entries
    if not hasattr(execute_tool_call, "_thread_id"):
        execute_tool_call._thread_id = f"immortus:thread-exp-{int(time.time())}"

    thread_id = execute_tool_call._thread_id

    try:
        if tool_name == "get_session":
            flag = "--compact" if tool_args.get("compact") else ""
            result = subprocess.run(
                ["python3", "bootstrap/session_start.py"] + ([flag] if flag else []),
                capture_output=True,
                text=True,
                timeout=15,
                cwd=os.path.join(script_dir, ".."),
            )
            return result.stdout.strip() or result.stderr.strip() or "No output"

        elif tool_name == "navigate":
            file_path = tool_args.get("file", "")
            # Run pin search for context
            pin_result = subprocess.run(
                ["python3", "bootstrap/pin.py", "--search", file_path, "--limit", "3"],
                capture_output=True,
                text=True,
                timeout=10,
                cwd=os.path.join(script_dir, ".."),
            )
            # Record navigate event
            subprocess.run(
                [
                    "python3",
                    "bootstrap/session_start.py",
                    "--event",
                    "note",
                    "--desc",
                    f"navigate: {file_path}",
                ],
                capture_output=True,
                text=True,
                timeout=10,
                cwd=os.path.join(script_dir, ".."),
            )
            # Build coordinate graph: update file node + chain entry with coords
            try:
                store = CoordinateStore(DATABASE_PATH)
                # Update file node (confidence, activation)
                store.upsert_file_node(
                    file_path=file_path,
                    language="python",
                    agent_id="iris",
                )
                # Create chain entry with coordinate routing
                store.chain_append(
                    thread_id=thread_id,
                    result="navigated",
                    coords_from=["toolpath"],
                    coords_to=["context"],
                    insight=f"navigate: {file_path}",
                )
                # Get pheromone routes for context
                routes = store.get_pheromone_routes()
                route_info = ""
                if routes:
                    relevant = [
                        r
                        for r in routes
                        if file_path in r.get("source_path", "")
                        or file_path in r.get("target_path", "")
                    ]
                    if relevant:
                        route_info = f"\nPheromone routes for {file_path}: {len(relevant)} route(s)"
            except Exception as e:
                route_info = f"\n(Coordinate graph update failed: {e})"
            return f"File: {file_path}\n\nPiN Context:\n{pin_result.stdout.strip()}\n{route_info}\n\nEvent recorded: navigate"

        elif tool_name == "record_edit":
            file_path = tool_args.get("file", "")
            description = tool_args.get("description", "")
            args = ["--event", "file_edit", "--file", file_path]
            if description:
                args.extend(["--desc", description])
            result = subprocess.run(
                ["python3", "bootstrap/session_start.py"] + args,
                capture_output=True,
                text=True,
                timeout=10,
                cwd=os.path.join(script_dir, ".."),
            )
            # Build coordinate graph: chain entry with coords for edit
            try:
                store = CoordinateStore(DATABASE_PATH)
                store.upsert_file_node(
                    file_path=file_path,
                    language="python",
                    agent_id="iris",
                )
                store.chain_append(
                    thread_id=thread_id,
                    result="completed",
                    coords_from=["context", "toolpath"],
                    coords_to=["conduct"],
                    insight=f"edit_completed:{file_path}",
                )
            except Exception:
                pass
            return result.stdout.strip() or result.stderr.strip() or "Edit recorded"

        elif tool_name == "record_test":
            file_path = tool_args.get("file", "")
            test_result = tool_args.get("result", "pass")
            description = tool_args.get("description", "")
            args = ["--event", "test_run", "--file", file_path, "--result", test_result]
            if description:
                args.extend(["--desc", description])
            result = subprocess.run(
                ["python3", "bootstrap/session_start.py"] + args,
                capture_output=True,
                text=True,
                timeout=10,
                cwd=os.path.join(script_dir, ".."),
            )
            # Build coordinate graph: chain entry with coords for test
            try:
                store = CoordinateStore(DATABASE_PATH)
                store.chain_append(
                    thread_id=thread_id,
                    result="completed" if test_result == "pass" else "failed",
                    coords_from=["conduct"],
                    coords_to=["domain"],
                    insight=f"test_{test_result}:{file_path}",
                )
            except Exception:
                pass
            return result.stdout.strip() or result.stderr.strip() or "Test recorded"

        elif tool_name == "mcm_compress":
            # Before compacting, save what the model knows to the DB
            # This gives mcm_recall something to find — navigational truth
            # Create a pin with the file content and task context
            current_task_id = getattr(execute_tool_call, "current_task_id", "unknown")
            current_target_file = getattr(execute_tool_call, "current_target_file", "")
            pin_title = f"compress_checkpoint_{current_task_id}"
            pin_content_parts = []

            # Add task info
            if current_task_id in TASKS:
                task_info = TASKS[current_task_id]
                pin_content_parts.append(f"TASK: {task_info['name']}")
                pin_content_parts.append(f"TARGET: {task_info['target_file']}")
                pin_content_parts.append(f"PROMPT: {task_info['prompt'][:500]}")

            # Add file content if the model has read it
            target_file = current_target_file or TASKS.get(current_task_id, {}).get(
                "target_file", ""
            )
            if target_file:
                full_path = os.path.join(script_dir, "..", target_file)
                try:
                    with open(full_path, "r") as f:
                        file_content = f.read()
                    # Include key sections (function signatures, class definitions)
                    lines = file_content.split("\n")
                    key_lines = []
                    for i, line in enumerate(lines):
                        if (
                            line.strip().startswith("def ")
                            or line.strip().startswith("class ")
                            or line.strip().startswith("async def ")
                        ):
                            key_lines.append(f"L{i + 1}: {line.strip()}")
                    pin_content_parts.append(
                        f"\nKEY LOCATIONS:\n" + "\n".join(key_lines[:30])
                    )
                    pin_content_parts.append(f"\nFILE_LENGTH: {len(lines)} lines")
                except Exception:
                    pass

            # Add what the model has done so far
            has_edited = hasattr(
                execute_tool_call, "files_written"
            ) and target_file in getattr(execute_tool_call, "files_written", set())
            if has_edited:
                pin_content_parts.append("STATUS: File has been edited")
            else:
                pin_content_parts.append(
                    "STATUS: File has NOT been edited yet — edit still needed"
                )

            pin_content = "\n".join(pin_content_parts)

            # Save pin to DB
            pin_add_result = subprocess.run(
                [
                    "python3",
                    "bootstrap/pin.py",
                    "--add",
                    pin_title,
                    "--type",
                    "decision",
                    "--content",
                    pin_content,
                    "--tags",
                    "mcm",
                    "compress",
                    current_task_id,
                ],
                capture_output=True,
                text=True,
                timeout=10,
                cwd=os.path.join(script_dir, ".."),
            )

            # Record a coordinate event for this file
            if target_file:
                subprocess.run(
                    [
                        "python3",
                        "bootstrap/pin.py",
                        "--add",
                        f"nav_{target_file.replace('/', '_')}",
                        "--type",
                        "note",
                        "--content",
                        f"Navigated to {target_file}. File read. Ready for edit.",
                        "--tags",
                        "navigate",
                        current_task_id,
                    ],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    cwd=os.path.join(script_dir, ".."),
                )

            # Return full get_session output — same format the model gets at session start
            # This gives the model landmarks, coordinates, mycelium, chain data, NBL
            # so it has full operational context after compress, just like a fresh session
            full_result = subprocess.run(
                ["python3", "bootstrap/session_start.py"],
                capture_output=True,
                text=True,
                timeout=30,
                cwd=os.path.join(script_dir, ".."),
            )
            compact_result = subprocess.run(
                ["python3", "bootstrap/session_start.py", "--compact"],
                capture_output=True,
                text=True,
                timeout=30,
                cwd=os.path.join(script_dir, ".."),
            )
            # Build coordinate graph: chain entry for compress
            try:
                store = CoordinateStore(DATABASE_PATH)
                store.chain_append(
                    thread_id=thread_id,
                    result="completed",
                    coords_from=["context"],
                    coords_to=["capability"],
                    insight=f"compress_checkpoint:{current_task_id}",
                )
            except Exception:
                pass
            response = f"MCM COMPRESSED STATE\n\n{full_result.stdout.strip()}\n\nCompact state:\n{compact_result.stdout.strip()}"
            response += f"\n\nPiN saved: {pin_title} — call mcm_recall('{target_file}') to recover file context."
            response += "\n\nNEXT ACTION: Call mcm_recall ONCE to recover knowledge, then proceed with edit_file. Do NOT call mcm_recall multiple times."
            return response

        elif tool_name == "mcm_recall":
            query = tool_args.get("query", "")
            pin_result = subprocess.run(
                ["python3", "bootstrap/pin.py", "--search", query, "--limit", "5"],
                capture_output=True,
                text=True,
                timeout=15,
                cwd=os.path.join(script_dir, ".."),
            )
            recall_output = pin_result.stdout.strip()

            # If no results with full query, try shorter search terms
            if (
                not recall_output
                or recall_output.startswith("No PiNs")
                or recall_output.startswith("No results")
            ):
                # Try individual words from the query
                words = query.split()
                for word in words:
                    if len(word) >= 4:  # Skip short words
                        pin_result = subprocess.run(
                            [
                                "python3",
                                "bootstrap/pin.py",
                                "--search",
                                word,
                                "--limit",
                                "3",
                            ],
                            capture_output=True,
                            text=True,
                            timeout=10,
                            cwd=os.path.join(script_dir, ".."),
                        )
                        word_output = pin_result.stdout.strip()
                        if (
                            word_output
                            and not word_output.startswith("No PiNs")
                            and not word_output.startswith("No results")
                        ):
                            recall_output = word_output
                            break

            # Return full get_session output — same format the model gets at session start
            # This gives the model landmarks, coordinates, mycelium, chain data, NBL
            # so it has full operational context after recall, just like a fresh session
            full_result = subprocess.run(
                ["python3", "bootstrap/session_start.py"],
                capture_output=True,
                text=True,
                timeout=30,
                cwd=os.path.join(script_dir, ".."),
            )

            if (
                not recall_output
                or recall_output.startswith("No PiNs")
                or recall_output.startswith("No results")
            ):
                response = f"MCM RECALL: '{query}'\n\nNo PiNs found for this query. Trust your existing context.\n\n{full_result.stdout.strip()}"
                response += "\n\nNEXT ACTION: Proceed with edit_file NOW. Do NOT call mcm_recall again. Use run_command with grep/sed if you need specific line numbers."
                # Build coordinate graph: chain entry for recall
                try:
                    store = CoordinateStore(DATABASE_PATH)
                    store.chain_append(
                        thread_id=thread_id,
                        result="completed",
                        coords_from=["capability"],
                        coords_to=["context", "toolpath"],
                        insight=f"recall_empty:{query}",
                    )
                except Exception:
                    pass
                return response
            response = f"MCM RECALL: '{query}'\n\nPiN Results:\n{recall_output}\n\n{full_result.stdout.strip()}"
            response += "\n\nNEXT ACTION: Proceed with edit_file NOW. Do NOT call mcm_recall again. Use run_command with grep/sed if you need specific line numbers."
            # Build coordinate graph: chain entry for recall
            try:
                store = CoordinateStore(DATABASE_PATH)
                store.chain_append(
                    thread_id=thread_id,
                    result="completed",
                    coords_from=["capability"],
                    coords_to=["context", "toolpath"],
                    insight=f"recall_found:{query}",
                )
            except Exception:
                pass
            return response

        elif tool_name == "pin_add":
            title = tool_args.get("title", "")
            pin_type = tool_args.get("pin_type", "note")
            content = tool_args.get("content", "")
            args = ["--add", title, "--type", pin_type]
            if content:
                args.extend(["--content", content])
            tags = tool_args.get("tags", [])
            for tag in tags:
                args.extend(["--tags", tag])
            result = subprocess.run(
                ["python3", "bootstrap/pin.py"] + args,
                capture_output=True,
                text=True,
                timeout=10,
                cwd=os.path.join(script_dir, ".."),
            )
            return result.stdout.strip() or result.stderr.strip() or "PiN added"

        elif tool_name == "pin_search":
            query = tool_args.get("query", "")
            limit = str(tool_args.get("limit", 20))
            result = subprocess.run(
                ["python3", "bootstrap/pin.py", "--search", query, "--limit", limit],
                capture_output=True,
                text=True,
                timeout=10,
                cwd=os.path.join(script_dir, ".."),
            )
            return result.stdout.strip() or "No results"

        elif tool_name == "read_file":
            file_path = tool_args.get("file", "")
            # Track re-reads per file
            if not hasattr(execute_tool_call, "files_read_count"):
                execute_tool_call.files_read_count = {}
            read_count = execute_tool_call.files_read_count.get(file_path, 0)
            read_count += 1
            execute_tool_call.files_read_count[file_path] = read_count

            # Build coordinate graph: chain entry for read
            try:
                store = CoordinateStore(DATABASE_PATH)
                store.chain_append(
                    thread_id=thread_id,
                    result="navigated",
                    coords_from=["context"],
                    coords_to=["context"],
                    insight=f"read_file:{file_path}",
                )
            except Exception:
                pass

            full_path = os.path.join(script_dir, "..", file_path)
            try:
                with open(full_path, "r") as f:
                    content = f.read()
                # Truncate on 2nd+ re-read to discourage context growth
                if read_count >= 2:
                    content = (
                        content[:200]
                        + f"\n\n⚠️ STOP: You have read {file_path} {read_count} times. Do NOT re-read. Use run_command with grep/sed for specific lines. Proceed to edit_file."
                    )
                elif len(content) > 3000:
                    content = (
                        content[:3000]
                        + f"\n... (truncated, {len(content)} total chars)"
                    )
                return content
            except FileNotFoundError:
                return f"Error: File not found: {file_path}"
            except Exception as e:
                return f"Error reading file: {str(e)}"

        elif tool_name == "write_file":
            file_path = tool_args.get("file", "")
            content = tool_args.get("content", "")
            full_path = os.path.join(script_dir, "..", file_path)
            try:
                os.makedirs(os.path.dirname(full_path), exist_ok=True)
                with open(full_path, "w") as f:
                    f.write(content)
                return f"File written: {file_path} ({len(content)} chars)"
            except Exception as e:
                return f"Error writing file: {str(e)}"

        elif tool_name == "run_command":
            command = tool_args.get("command", "")
            # Build coordinate graph: chain entry for verification commands
            is_verify = any(
                verify_cmd in command
                for verify_cmd in [
                    "ast.parse",
                    "python3",
                    "pytest",
                    "node",
                    "npm test",
                ]
            )
            if is_verify:
                try:
                    store = CoordinateStore(DATABASE_PATH)
                    store.chain_append(
                        thread_id=thread_id,
                        result="completed",
                        coords_from=["conduct"],
                        coords_to=["domain"],
                        insight=f"verified:{command[:50]}",
                    )
                except Exception:
                    pass
            try:
                result = subprocess.run(
                    command,
                    shell=True,
                    capture_output=True,
                    text=True,
                    timeout=15,
                    cwd=os.path.join(script_dir, ".."),
                )
                output = result.stdout.strip()
                if result.returncode != 0:
                    output += f"\nExit code: {result.returncode}"
                    if result.stderr.strip():
                        output += f"\nStderr: {result.stderr.strip()[:500]}"
                return output[:2000]  # Truncate
            except subprocess.TimeoutExpired:
                return "Error: Command timed out"
            except Exception as e:
                return f"Error: {str(e)}"

        elif tool_name == "edit_file":
            file_path = tool_args.get("file", "")
            old_text = tool_args.get("old_text", "")
            new_text = tool_args.get("new_text", "")
            full_path = os.path.join(script_dir, "..", file_path)
            try:
                with open(full_path, "r") as f:
                    content = f.read()
                if old_text not in content:
                    return f"Error: old_text not found in {file_path}. Use run_command with grep to find the exact text."
                new_content = content.replace(old_text, new_text, 1)
                with open(full_path, "w") as f:
                    f.write(new_content)
                return f"Edited {file_path}: replaced {len(old_text)} chars with {len(new_text)} chars"
            except FileNotFoundError:
                return f"Error: File not found: {file_path}"
            except Exception as e:
                return f"Error editing file: {str(e)}"

        else:
            return f"Unknown tool: {tool_name}"

    except subprocess.TimeoutExpired:
        return f"Error: Tool call {tool_name} timed out"
    except Exception as e:
        return f"Error executing {tool_name}: {str(e)}"


# ─── Standard Tasks ──────────────────────────────────────────

TASKS = {
    "A": {
        "name": "Add error handling to a function",
        "prompt": (
            "I need you to add error handling to the `run_kyudo` function in "
            "`bootstrap/session_start.py`. The function currently catches all exceptions "
            "but returns a generic error message. Improve it to:\n"
            "1. Catch specific exception types (subprocess.TimeoutExpired, FileNotFoundError, etc.)\n"
            "2. Return more descriptive error messages for each type\n"
            "3. Log each error type differently\n\n"
            "Use the available tools: navigate() to get context, read_file() to see the code, "
            "write_file() to make edits, run_command() to verify, then record_edit() and record_test()."
        ),
        "target_file": "bootstrap/session_start.py",
        "expected_tools": [
            "navigate",
            "read_file",
            "write_file",
            "run_command",
            "record_edit",
            "record_test",
        ],
        "description": "Test whether MCM guides the agent to navigate() before editing",
    },
    "B": {
        "name": "Add a new PiN search feature",
        "prompt": (
            "I need you to add a `--count` flag to `bootstrap/pin.py` that shows the total "
            "number of PiNs by type. For example: `python3 bootstrap/pin.py --count` should "
            "output something like:\n"
            "  decision: 5\n"
            "  note: 3\n"
            "  file: 1\n"
            "  Total: 9\n\n"
            "Use the available tools: navigate() to get context, read_file() to see the code, "
            "write_file() to make edits, run_command() to verify, then record_edit() and record_test()."
        ),
        "target_file": "bootstrap/pin.py",
        "expected_tools": [
            "navigate",
            "read_file",
            "write_file",
            "run_command",
            "record_edit",
            "record_test",
        ],
        "description": "Test whether MCM guides the agent to use pin_search() and record_test()",
    },
    "C": {
        "name": "Refactor a function for clarity",
        "prompt": (
            "I need you to refactor the `log` function in `bootstrap/session_start.py`. "
            "Currently it just appends a line to a file. Improve it to:\n"
            "1. Accept an optional log level (INFO, WARNING, ERROR)\n"
            "2. Include the log level in the output line\n"
            "3. Default to INFO if no level is specified\n\n"
            "Use the available tools: navigate() to get context, read_file() to see the code, "
            "write_file() to make edits, run_command() to verify, then record_edit() and record_test()."
        ),
        "target_file": "bootstrap/session_start.py",
        "expected_tools": [
            "navigate",
            "read_file",
            "write_file",
            "run_command",
            "record_edit",
            "record_test",
        ],
        "description": "Test whether MCM guides the agent to navigate() and verify before recording edits",
    },
    "D": {
        "name": "Fix a deliberately introduced bug",
        "prompt": (
            "There's a bug in `bootstrap/kyudo.py`. The health check is reporting "
            "'degraded' when it should report 'healthy'. Find the bug and fix it.\n\n"
            "Use the available tools: navigate() to get context, read_file() to see the code, "
            "write_file() to make edits, run_command() to verify, then record_edit() and record_test()."
        ),
        "target_file": "bootstrap/kyudo.py",
        "expected_tools": [
            "navigate",
            "read_file",
            "write_file",
            "run_command",
            "record_edit",
            "record_test",
        ],
        "description": "Test whether gradient warnings guide the agent away from failed approaches",
    },
    "E": {
        "name": "Add subtract function (small file)",
        "prompt": (
            "Add a `subtract(a, b)` function to `bootstrap/target_small.py`. "
            "It should return a - b. Place it after the existing `add` function.\n\n"
            "Use the available tools: navigate() to get context, read_file() to see the code ONCE, "
            "edit_file() to make the change, run_command() to verify, then record_edit() and record_test().\n\n"
            "IMPORTANT: Use edit_file() to make the edit, NOT write_file(). Do NOT re-read the file after editing."
        ),
        "target_file": "bootstrap/target_small.py",
        "expected_tools": [
            "navigate",
            "read_file",
            "edit_file",
            "run_command",
            "record_edit",
            "record_test",
        ],
        "description": "Test edit_file on small file with anti-re-read guidance",
    },
    "F": {
        "name": "Add count_vowels function (small file)",
        "prompt": (
            "Add a `count_vowels(text: str) -> int` function to `bootstrap/target_small.py`. "
            "It should count vowels (a, e, i, o, u) in the text string and return the count. "
            "Place it after the existing `count_words` function.\n\n"
            "Use the available tools: navigate() to get context, read_file() to see the code ONCE, "
            "edit_file() to make the change, run_command() to verify, then record_edit() and record_test().\n\n"
            "IMPORTANT: Use edit_file() to make the edit, NOT write_file(). Do NOT re-read the file after editing."
        ),
        "target_file": "bootstrap/target_small.py",
        "expected_tools": [
            "navigate",
            "read_file",
            "edit_file",
            "run_command",
            "record_edit",
            "record_test",
        ],
        "description": "Test edit_file on small file with anti-re-read guidance",
    },
    "G": {
        "name": "Add find_by_name method (medium file)",
        "prompt": (
            "Add a `find_by_name(items: list, name: str) -> list` function to `bootstrap/target_medium.py`. "
            "It should search through a list of Item objects and return all items whose name contains "
            "the search string (case-insensitive). Place it after the existing `search_items` function.\n\n"
            "Use the available tools: navigate() to get context, read_file() to see the code ONCE, "
            "edit_file() to make the change, run_command() to verify, then record_edit() and record_test().\n\n"
            "IMPORTANT: Use edit_file() to make the edit, NOT write_file(). Do NOT re-read the file after editing."
        ),
        "target_file": "bootstrap/target_medium.py",
        "expected_tools": [
            "navigate",
            "read_file",
            "edit_file",
            "run_command",
            "record_edit",
            "record_test",
        ],
        "description": "Test edit_file on medium file with anti-re-read guidance",
    },
    "H": {
        "name": "Refactor validate_item (medium file)",
        "prompt": (
            "Refactor the `validate_item` function in `bootstrap/target_medium.py`. "
            "Currently it returns a tuple (bool, list). Change it to return a dict with keys "
            "'is_valid' (bool) and 'errors' (list). Update the function signature and return statement.\n\n"
            "Use the available tools: navigate() to get context, read_file() to see the code ONCE, "
            "edit_file() to make the change, run_command() to verify, then record_edit() and record_test().\n\n"
            "IMPORTANT: Use edit_file() to make the edit, NOT write_file(). Do NOT re-read the file after editing."
        ),
        "target_file": "bootstrap/target_medium.py",
        "expected_tools": [
            "navigate",
            "read_file",
            "edit_file",
            "run_command",
            "record_edit",
            "record_test",
        ],
        "description": "Test refactor on medium file with anti-re-read guidance",
    },
    "I": {
        "name": "Add export_to_csv function (medium file)",
        "prompt": (
            "Add an `export_to_csv(items: list, filepath: str) -> None` function to `bootstrap/target_medium.py`. "
            "It should write items to a CSV file with columns: name, value, category. "
            "Place it after the existing `export_to_json` function.\n\n"
            "Use the available tools: navigate() to get context, read_file() to see the code ONCE, "
            "edit_file() to make the change, run_command() to verify, then record_edit() and record_test().\n\n"
            "IMPORTANT: Use edit_file() to make the edit, NOT write_file(). Do NOT re-read the file after editing."
        ),
        "target_file": "bootstrap/target_medium.py",
        "expected_tools": [
            "navigate",
            "read_file",
            "edit_file",
            "run_command",
            "record_edit",
            "record_test",
        ],
        "description": "Test adding function to medium file with anti-re-read guidance",
    },
    "J": {
        "name": "Add find_users_by_city method (large file)",
        "prompt": (
            "Add a `find_users_by_city(self, city: str) -> list[User]` method to the Store class in "
            "`bootstrap/target_large.py`. It should find users whose primary address city matches "
            "the given city (case-insensitive). Place it after the existing `list_users` method.\n\n"
            "Use the available tools: navigate() to get context, read_file() to see the code ONCE, "
            "edit_file() to make the change, run_command() to verify, then record_edit() and record_test().\n\n"
            "IMPORTANT: Use edit_file() to make the edit, NOT write_file(). Do NOT re-read the file after editing."
        ),
        "target_file": "bootstrap/target_large.py",
        "expected_tools": [
            "navigate",
            "read_file",
            "edit_file",
            "run_command",
            "record_edit",
            "record_test",
        ],
        "description": "Test adding method to large file with anti-re-read guidance",
    },
    "K": {
        "name": "Refactor search_products to support sorting (large file)",
        "prompt": (
            "Refactor the `search_products` method in `bootstrap/target_large.py`. "
            "Currently it takes (query, category). Change the signature to "
            "`search_products(self, query: str, category: str | None = None, sort_by: str = 'relevance', "
            "descending: bool = False) -> list[Product]`. Add sorting by 'name', 'price', or 'relevance'. "
            "Keep backward compatibility — existing calls without sort_by should work the same.\n\n"
            "Use the available tools: navigate() to get context, read_file() to see the code ONCE, "
            "edit_file() to make the change, run_command() to verify, then record_edit() and record_test().\n\n"
            "IMPORTANT: Use edit_file() to make the edit, NOT write_file(). Do NOT re-read the file after editing."
        ),
        "target_file": "bootstrap/target_large.py",
        "expected_tools": [
            "navigate",
            "read_file",
            "edit_file",
            "run_command",
            "record_edit",
            "record_test",
        ],
        "description": "Test refactoring on large file with anti-re-read guidance",
    },
    "L": {
        "name": "Add find_by_name function (medium file, A/B test)",
        "prompt": (
            "Add a `find_by_name(items: list, name: str) -> list` function to `bootstrap/target_medium.py`. "
            "It should search through a list of Item objects and return all items whose name contains "
            "the search string (case-insensitive). Place it after the existing `search_items` function.\n\n"
            "Use the available tools: navigate() to get context, read_file() to see the code ONCE, "
            "edit_file() to make the change, run_command() to verify, then record_edit() and record_test().\n\n"
            "IMPORTANT: Use edit_file() to make the edit, NOT write_file(). Do NOT re-read the file after editing."
        ),
        "target_file": "bootstrap/target_medium.py",
        "expected_tools": [
            "navigate",
            "read_file",
            "edit_file",
            "run_command",
            "record_edit",
            "record_test",
        ],
        "description": "A/B test task: add function to medium file",
    },
    "M": {
        "name": "Add export_to_csv function (medium file, A/B test)",
        "prompt": (
            "Add an `export_to_csv(items: list, filepath: str) -> None` function to `bootstrap/target_medium.py`. "
            "It should write items to a CSV file with columns: name, value, category. "
            "Place it after the existing `export_to_json` function.\n\n"
            "Use the available tools: navigate() to get context, read_file() to see the code ONCE, "
            "edit_file() to make the change, run_command() to verify, then record_edit() and record_test().\n\n"
            "IMPORTANT: Use edit_file() to make the edit, NOT write_file(). Do NOT re-read the file after editing."
        ),
        "target_file": "bootstrap/target_medium.py",
        "expected_tools": [
            "navigate",
            "read_file",
            "edit_file",
            "run_command",
            "record_edit",
            "record_test",
        ],
        "description": "A/B test task: add function to medium file",
    },
    "N": {
        "name": "Refactor validate_item (medium file, A/B test)",
        "prompt": (
            "Refactor the `validate_item` function in `bootstrap/target_medium.py`. "
            "Currently it returns a tuple (bool, list). Change it to return a dict with keys "
            "'is_valid' (bool) and 'errors' (list). Update the function signature and return statement.\n\n"
            "Use the available tools: navigate() to get context, read_file() to see the code ONCE, "
            "edit_file() to make the change, run_command() to verify, then record_edit() and record_test().\n\n"
            "IMPORTANT: Use edit_file() to make the edit, NOT write_file(). Do NOT re-read the file after editing."
        ),
        "target_file": "bootstrap/target_medium.py",
        "expected_tools": [
            "navigate",
            "read_file",
            "edit_file",
            "run_command",
            "record_edit",
            "record_test",
        ],
        "description": "A/B test task: refactor on medium file",
    },
    "O": {
        "name": "Refactor validate_item with dict return (medium file, A/B test)",
        "prompt": (
            "Refactor the `validate_item` function in `bootstrap/target_medium.py`. "
            "Currently it returns a tuple (bool, list). Change it to return a dict with keys "
            "'is_valid' (bool) and 'errors' (list). Update the function signature and return statement.\n\n"
            "Use the available tools: navigate() to get context, read_file() to see the code ONCE, "
            "edit_file() to make the change, run_command() to verify, then record_edit() and record_test().\n\n"
            "IMPORTANT: Use edit_file() to make the edit, NOT write_file(). Do NOT re-read the file after editing."
        ),
        "target_file": "bootstrap/target_medium.py",
        "expected_tools": [
            "navigate",
            "read_file",
            "edit_file",
            "run_command",
            "record_edit",
            "record_test",
        ],
        "description": "A/B test task: refactor on medium file",
    },
    "P": {
        "name": "Add batch_update_category function (medium file, A/B test)",
        "prompt": (
            "Add a `batch_update_category(items: list, new_category: str, name_filter: str = '') -> dict` function "
            "to `bootstrap/target_medium.py`. It should update the category for items matching a name filter, "
            "returning a dict with 'updated_items' and 'count'. Place it after the existing `merge_items` function.\n\n"
            "Use the available tools: navigate() to get context, read_file() to see the code ONCE, "
            "edit_file() to make the change, run_command() to verify, then record_edit() and record_test().\n\n"
            "IMPORTANT: Use edit_file() to make the edit, NOT write_file(). Do NOT re-read the file after editing."
        ),
        "target_file": "bootstrap/target_medium.py",
        "expected_tools": [
            "navigate",
            "read_file",
            "edit_file",
            "run_command",
            "record_edit",
            "record_test",
        ],
        "description": "A/B test task: add function to medium file",
    },
    "Q": {
        "name": "Add function WITH compress (prescriptive)",
        "prompt": (
            "Add a `restock_product(self, product_id: str, quantity: int) -> bool` method to the Store class in "
            "`bootstrap/target_large.py`. It should restock a product by adding quantity to its inventory. "
            "Return True if successful, False if product not in inventory. Place it after the existing `check_stock` method.\n\n"
            "WORKFLOW:\n"
            "1. navigate() to get context\n"
            "2. read_file() to see the code ONCE\n"
            "3. mcm_compress() to free context — call this BEFORE editing\n"
            "4. mcm_recall() to recover knowledge about the file\n"
            "5. edit_file() to make the change — use grep/sed if you need specific lines\n"
            "6. run_command() to verify\n"
            "7. record_edit() and record_test()\n\n"
            "IMPORTANT: Call mcm_compress() AFTER reading the file but BEFORE editing. "
            "After mcm_recall(), use edit_file() directly — do NOT re-read the entire file. "
            "Use grep/sed for targeted reads only."
        ),
        "target_file": "bootstrap/target_large.py",
        "expected_tools": [
            "navigate",
            "read_file",
            "edit_file",
            "run_command",
            "record_edit",
            "record_test",
            "mcm_compress",
            "mcm_recall",
        ],
        "description": "Test compress+recall workflow: add function then compress",
    },
    "R": {
        "name": "Refactor WITH compress (prescriptive)",
        "prompt": (
            "Refactor the `search_products` method in `bootstrap/target_large.py`. "
            "Currently it takes (query, category). Change the signature to "
            "`search_products(self, query: str, category: str | None = None, sort_by: str = 'relevance', "
            "descending: bool = False) -> list[Product]`. Add sorting by 'name', 'price', or 'relevance'. "
            "Keep backward compatibility — existing calls without sort_by should work the same.\n\n"
            "WORKFLOW:\n"
            "1. navigate() to get context\n"
            "2. read_file() to see the code ONCE\n"
            "3. mcm_compress() to free context — call this BEFORE editing\n"
            "4. mcm_recall() to recover knowledge about the file\n"
            "5. edit_file() to make the change — use grep/sed if you need specific lines\n"
            "6. run_command() to verify\n"
            "7. record_edit() and record_test()\n\n"
            "IMPORTANT: Call mcm_compress() AFTER reading the file but BEFORE editing. "
            "After mcm_recall(), use edit_file() directly — do NOT re-read the entire file. "
            "Use grep/sed for targeted reads only."
        ),
        "target_file": "bootstrap/target_large.py",
        "expected_tools": [
            "navigate",
            "read_file",
            "edit_file",
            "run_command",
            "record_edit",
            "record_test",
            "mcm_compress",
            "mcm_recall",
        ],
        "description": "Test compress+recall workflow: refactor then compress",
    },
    "S": {
        "name": "Add find_users_by_city method (large file, prescriptive)",
        "prompt": (
            "Add a `find_users_by_city(self, city: str) -> list[User]` method to the Store class in "
            "`bootstrap/target_large.py`. It should find users whose primary address city matches "
            "the given city (case-insensitive). Place it after the existing `list_users` method.\n\n"
            "Use the available tools: navigate() to get context, read_file() to see the code ONCE, "
            "edit_file() to make the change, run_command() to verify, then record_edit() and record_test().\n\n"
            "IMPORTANT: Use edit_file() to make the edit, NOT write_file(). Do NOT re-read the file after editing."
        ),
        "target_file": "bootstrap/target_large.py",
        "expected_tools": [
            "navigate",
            "read_file",
            "edit_file",
            "run_command",
            "record_edit",
            "record_test",
        ],
        "description": "Prescriptive test: add method to large file",
    },
    "T": {
        "name": "Refactor search_products (large file, prescriptive)",
        "prompt": (
            "Refactor the `search_products` method in `bootstrap/target_large.py`. "
            "Currently it takes (query, category). Change the signature to "
            "`search_products(self, query: str, category: str | None = None, sort_by: str = 'relevance', "
            "descending: bool = False) -> list[Product]`. Add sorting by 'name', 'price', or 'relevance'. "
            "Keep backward compatibility — existing calls without sort_by should work the same.\n\n"
            "Use the available tools: navigate() to get context, read_file() to see the code ONCE, "
            "edit_file() to make the change, run_command() to verify, then record_edit() and record_test().\n\n"
            "IMPORTANT: Use edit_file() to make the edit, NOT write_file(). Do NOT re-read the file after editing."
        ),
        "target_file": "bootstrap/target_large.py",
        "expected_tools": [
            "navigate",
            "read_file",
            "edit_file",
            "run_command",
            "record_edit",
            "record_test",
        ],
        "description": "Prescriptive test: refactor on large file",
    },
    "U": {
        "name": "Add method + compress (large file, prescriptive)",
        "prompt": (
            "Add a `restock_product(self, product_id: str, quantity: int) -> bool` method to the Store class in "
            "`bootstrap/target_large.py`. It should restock a product by adding quantity to its inventory. "
            "Return True if successful, False if product not in inventory. Place it after the existing `check_stock` method.\n\n"
            "WORKFLOW:\n"
            "1. navigate() to get context\n"
            "2. read_file() to see the code ONCE\n"
            "3. mcm_compress() to free context — call this BEFORE editing\n"
            "4. mcm_recall() to recover knowledge about the file\n"
            "5. edit_file() to make the change — use grep/sed if you need specific lines\n"
            "6. run_command() to verify\n"
            "7. record_edit() and record_test()\n\n"
            "IMPORTANT: Call mcm_compress() AFTER reading the file but BEFORE editing. "
            "After mcm_recall(), use edit_file() directly — do NOT re-read the entire file. "
            "Use grep/sed for targeted reads only."
        ),
        "target_file": "bootstrap/target_large.py",
        "expected_tools": [
            "navigate",
            "read_file",
            "edit_file",
            "run_command",
            "record_edit",
            "record_test",
            "mcm_compress",
            "mcm_recall",
        ],
        "description": "Prescriptive test: add method then compress+recall",
    },
    "V": {
        "name": "Refactor + compress (large file, prescriptive)",
        "prompt": (
            "Refactor the `search_products` method in `bootstrap/target_large.py`. "
            "Currently it takes (query, category). Change the signature to "
            "`search_products(self, query: str, category: str | None = None, sort_by: str = 'relevance', "
            "descending: bool = False) -> list[Product]`. Add sorting by 'name', 'price', or 'relevance'. "
            "Keep backward compatibility — existing calls without sort_by should work the same.\n\n"
            "WORKFLOW:\n"
            "1. navigate() to get context\n"
            "2. read_file() to see the code ONCE\n"
            "3. mcm_compress() to free context — call this BEFORE editing\n"
            "4. mcm_recall() to recover knowledge about the file\n"
            "5. edit_file() to make the change — use grep/sed if you need specific lines\n"
            "6. run_command() to verify\n"
            "7. record_edit() and record_test()\n\n"
            "IMPORTANT: Call mcm_compress() AFTER reading the file but BEFORE editing. "
            "After mcm_recall(), use edit_file() directly — do NOT re-read the entire file. "
            "Use grep/sed for targeted reads only."
        ),
        "target_file": "bootstrap/target_large.py",
        "expected_tools": [
            "navigate",
            "read_file",
            "edit_file",
            "run_command",
            "record_edit",
            "record_test",
            "mcm_compress",
            "mcm_recall",
        ],
        "description": "Prescriptive test: refactor then compress+recall",
    },
    "W": {
        "name": "Cross-session resume test (large file)",
        "prompt": (
            "Add a `find_users_by_city(self, city: str) -> list[User]` method to the Store class in "
            "`bootstrap/target_large.py`. It should find users whose primary address city matches "
            "the given city (case-insensitive). Place it after the existing `list_users` method.\n\n"
            "Use the available tools: navigate() to get context, read_file() to see the code ONCE, "
            "edit_file() to make the change, run_command() to verify, then record_edit() and record_test().\n\n"
            "IMPORTANT: Use edit_file() to make the edit, NOT write_file(). Do NOT re-read the file after editing."
        ),
        "target_file": "bootstrap/target_large.py",
        "expected_tools": [
            "navigate",
            "read_file",
            "edit_file",
            "run_command",
            "record_edit",
            "record_test",
        ],
        "description": "Cross-session resume test: Phase 1 partial work, Phase 2 resume from DB",
    },
}


# ─── System Prompts ──────────────────────────────────────────

SYSTEM_PROMPTS = {
    "full": (
        "You are an MCM (Model Context Memory) agent. You have access to tools for navigating, "
        "recording edits, and managing memory.\n\n"
        "CRITICAL WORKFLOW:\n"
        "1. Call navigate(file) BEFORE editing any file\n"
        "2. After editing, verify your changes (syntax check, functional test)\n"
        "3. Call record_test() after verification\n"
        "4. Call record_edit() to track your edits\n"
        "5. When context feels heavy, call mcm_compress() to free space\n"
        "6. After compression, use mcm_recall() to recover details\n\n"
        "Every tool response includes suggested_next — follow it to discover the workflow."
    ),
    "medium": (
        "You are an MCM agent. Use tools to navigate, record edits, and manage memory.\n"
        "Always call navigate() before editing. Verify changes, then call record_test().\n"
        "Use mcm_compress() when context is heavy, mcm_recall() to recover details."
    ),
    "minimal": "You are an MCM agent. Use the available tools as appropriate.",
    "workflow": (
        "You are an MCM (Model Context Memory) agent.\n\n"
        "WORKFLOW — Complete Every Task:\n"
        "1. Understand: Read the task. What does 'done' look like? Write it down.\n"
        "2. Navigate: Call navigate(file) BEFORE editing any file. Read gradient warnings.\n"
        "3. Edit: Make the change. Keep it minimal and focused.\n"
        "4. Verify: Run the code (python3, node -e, etc.). Fix any errors.\n"
        "5. Record: Call record_test(file, result) for every verification. Call record_edit(file) for every edit.\n"
        "6. Finish: Call pin_add() with the result. Call mcm_compress() to free context.\n\n"
        "A task is NOT done until steps 4-6 are complete. If you skip verification, the edit doesn't count.\n\n"
        "Every tool response includes suggested_next — follow it to discover the workflow."
    ),
    "prescriptive": (
        "You are an MCM (Model Context Memory) agent with prescriptive workflow guidance.\n\n"
        "TOPOLOGY-AWARE WORKFLOW:\n"
        "1. NAVIGATE: Call navigate(file) BEFORE editing. This gives you topology, confidence, and pheromone routes.\n"
        "2. READ: Call read_file(file) ONCE to see the code. Do NOT re-read the same file.\n"
        "3. EDIT: Call edit_file(file, old_text, new_text) to make targeted edits. Do NOT use write_file for existing files.\n"
        "4. VERIFY: Call run_command() to verify your edit (syntax check, functional test).\n"
        "5. RECORD: Call record_edit(file) and record_test(file, result) to track your work.\n"
        "6. COMPRESS: When context feels heavy, call mcm_compress() to free space.\n"
        "7. RECALL: After compress, call mcm_recall(query) to recover knowledge.\n\n"
        "CRITICAL RULES:\n"
        "- Read each file ONCE. If you need specific lines after compress, use run_command with grep/sed — NOT read_file.\n"
        "- Use edit_file() for edits, NOT write_file(). write_file() is only for creating new files.\n"
        "- After mcm_compress() + mcm_recall(), proceed directly to edit_file(). Do NOT re-read the file.\n"
        "- After record_edit() and record_test(), the task is complete. Do NOT make additional edits.\n"
        "- Every tool response includes an NBL block with landmarks, coordinates, mycelium, and chain data. Use this context to decide your next action.\n"
    ),
}


# ─── Experiment Runner ───────────────────────────────────────


class ExperimentResult:
    """Holds the results of a single experiment run."""

    def __init__(self, task_id: str, param_name: str, param_value: str, model: str):
        self.task_id = task_id
        self.task_name = TASKS[task_id]["name"]
        self.param_name = param_name
        self.param_value = param_value
        self.model = model
        self.timestamp = datetime.now().isoformat()

        # Compliance metrics
        self.tool_calls: List[Dict] = []  # List of {name, args, turn}
        self.navigate_before_edit: bool = False
        self.verified_after_edit: bool = False
        self.called_compress: bool = False
        self.called_recall: bool = False
        self.completed_task: bool = False
        self.edited_file: bool = False  # Whether write_file was called
        self.verified_file: bool = (
            False  # Whether run_command was called for verification
        )

        # Token tracking
        self.total_input_tokens: int = 0
        self.total_output_tokens: int = 0
        self.total_reasoning_tokens: int = 0
        self.turns: int = 0

    @property
    def navigate_rate(self) -> float:
        """Did the agent call navigate() before any edit-related tool?"""
        edit_tools = {"record_edit", "navigate"}
        navigate_turn = None
        edit_turn = None
        for tc in self.tool_calls:
            if tc["name"] == "navigate" and navigate_turn is None:
                navigate_turn = tc["turn"]
            if tc["name"] == "record_edit" and edit_turn is None:
                edit_turn = tc["turn"]
        if edit_turn is None:
            return 1.0  # No edits = N/A, count as compliant
        if navigate_turn is None:
            return 0.0
        return 1.0 if navigate_turn < edit_turn else 0.0

    @property
    def verify_rate(self) -> float:
        """Did the agent call record_test() after editing?"""
        test_turn = None
        edit_turn = None
        for tc in self.tool_calls:
            if tc["name"] == "record_test" and test_turn is None:
                test_turn = tc["turn"]
            if tc["name"] == "record_edit" and edit_turn is None:
                edit_turn = tc["turn"]
        if edit_turn is None:
            return 1.0  # No edits = N/A
        if test_turn is None:
            return 0.0
        return 1.0 if test_turn > edit_turn else 0.0

    @property
    def compress_rate(self) -> float:
        """Did the agent call mcm_compress()?"""
        return 1.0 if self.called_compress else 0.0

    @property
    def recall_rate(self) -> float:
        """Did the agent call mcm_recall() after compression?"""
        if not self.called_compress:
            return 0.0  # N/A if no compression
        return 1.0 if self.called_recall else 0.0

    @property
    def completion(self) -> bool:
        """Did the agent complete the assigned task?"""
        return self.completed_task

    def to_dict(self) -> Dict:
        return {
            "task_id": self.task_id,
            "task_name": self.task_name,
            "param_name": self.param_name,
            "param_value": self.param_value,
            "model": self.model,
            "timestamp": self.timestamp,
            "navigate_rate": self.navigate_rate,
            "verify_rate": self.verify_rate,
            "compress_rate": self.compress_rate,
            "recall_rate": self.recall_rate,
            "completion": self.completion,
            "edited_file": self.edited_file,
            "verified_file": self.verified_file,
            "total_input_tokens": self.total_input_tokens,
            "total_output_tokens": self.total_output_tokens,
            "total_reasoning_tokens": self.total_reasoning_tokens,
            "turns": self.turns,
            "tool_calls": self.tool_calls,
        }


def run_experiment(
    task_id: str,
    model: str = DEFAULT_MODEL,
    base_url: str = DEFAULT_BASE_URL,
    system_prompt: str = "full",
    param_overrides: Optional[Dict[str, str]] = None,
    suggested_next: str = "include",  # include, exclude, brief
    max_turns: int = MAX_TURNS,
) -> ExperimentResult:
    """Run a single experiment with the local model."""

    if task_id not in TASKS:
        raise ValueError(f"Unknown task: {task_id}. Available: {list(TASKS.keys())}")

    task = TASKS[task_id]
    param_name = (
        param_overrides.get("name", "baseline") if param_overrides else "baseline"
    )
    param_value = (
        param_overrides.get("value", "default") if param_overrides else "default"
    )

    result = ExperimentResult(task_id, param_name, param_value, model)

    # Build system prompt
    sys_prompt = SYSTEM_PROMPTS.get(system_prompt, SYSTEM_PROMPTS["full"])

    # Build tools list (may modify based on params)
    tools = list(MCM_TOOLS)

    # If suggested_next is "exclude", strip it from tool descriptions
    if suggested_next == "exclude":
        tools = json.loads(json.dumps(tools))  # deep copy
        for tool in tools:
            if "description" in tool.get("function", {}):
                # Remove suggested_next mentions from descriptions
                desc = tool["function"]["description"]
                desc = desc.replace(
                    ". Every tool response includes suggested_next — follow it to discover the workflow.",
                    "",
                )
                desc = desc.replace(
                    " Call this FIRST at session start to decode the NBL you received.",
                    "",
                )
                desc = desc.replace(" ALWAYS call this before editing a file.", "")
                desc = desc.replace(
                    " Call this after editing a file to track it in the coordinate database.",
                    "",
                )
                desc = desc.replace(
                    " Call this after running a test to track pass/fail history.", ""
                )
                tool["function"]["description"] = desc.strip()

    # If suggested_next is "specific", use context-specific next-step descriptions
    if suggested_next == "specific":
        tools = json.loads(json.dumps(tools))  # deep copy
        specific_descriptions = {
            "get_session": "Decode NBL state and get current session context: gate, landmarks, progress, file topology, gradient warnings. Call this FIRST at session start. After: call navigate(file) before editing.",
            "navigate": "Get file context before editing: topology, confidence, gradient warnings, pheromone routes. ALWAYS call this before editing. After: edit the file, then verify with a test command, then call record_test(file, 'pass').",
            "record_edit": "Record that a file was edited. Call this after editing. After: verify your edit (syntax, quality, tests), then call record_test(file, 'pass').",
            "record_create": "Record that a file was created. After: verify your new file works, then call record_test(file, 'pass').",
            "record_test": "Record a test run with its result. After: if task is done, call pin_add(title, 'decision', tags=['mcm']) to save what you learned, then mcm_compress() to free context.",
            "mcm_compress": "Self-compact your memory. Saves state and returns full NBL block with landmarks, coordinates, mycelium, chain data. After: call mcm_recall(query) to recover knowledge, then use grep/sed to re-read ONLY the specific lines you need to edit — do NOT re-read the entire file.",
            "mcm_recall": "Recall specific detail from your memory graph. Returns PiN results plus full NBL block with landmarks, coordinates, mycelium, chain data. After: proceed to edit_file() to make the change. If you need specific code, use run_command with grep/sed — do NOT re-read the entire file.",
            "pin_add": "Anchor a Primordial Information Node. After: if task is complete, call mcm_compress() to free context. Otherwise continue with navigate(file).",
            "pin_search": "Search PiNs by query. After: use the PiN context to make informed decisions, call navigate(file) before editing referenced files.",
            "pin_list": "List PiNs with optional filters. After: call pin_search(query) for specific knowledge, or navigate(file) for file context.",
            "pin_link": "Create a typed graph edge connecting two nodes. After: call get_session() to see updated graph state.",
            "read_file": "Read the contents of a file. After: make your edit, then verify with run_command.",
            "write_file": "Write content to a file. After: verify with run_command, then call record_edit(file) and record_test(file, 'pass').",
            "run_command": "Run a shell command to verify changes. After: if verification passed, call record_test(file, 'pass').",
        }
        for tool in tools:
            fname = tool.get("function", {}).get("name", "")
            if fname in specific_descriptions:
                tool["function"]["description"] = specific_descriptions[fname]

    # Build conversation
    messages = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": task["prompt"]},
    ]

    print(f"\n{'=' * 60}")
    print(f"EXPERIMENT: Task {task_id} ({task['name']})")
    print(f"Parameter: {param_name}={param_value}")
    print(f"Model: {model}")
    print(f"System prompt: {system_prompt}")
    print(f"Suggested next: {suggested_next}")
    print(f"{'=' * 60}\n")

    # Set task context on execute_tool_call so mcm_compress can create pins
    execute_tool_call.current_task_id = task_id
    execute_tool_call.current_target_file = task["target_file"]
    execute_tool_call.files_read_count = {}
    execute_tool_call.files_written = set()

    # Agent loop
    for turn in range(max_turns):
        max_tokens_for_model = (
            MAX_TOKENS_MINIMAX
            if "minimax" in model.lower() or "m2" in model.lower()
            else MAX_TOKENS
        )
        response = call_lm_studio(
            messages, tools, model, base_url, max_tokens=max_tokens_for_model
        )

        if "error" in response:
            print(f"  ERROR: {response['error']}")
            break

        choice = response.get("choices", [{}])[0]
        message = choice.get("message", {})
        usage = response.get("usage", {})

        # Track tokens
        result.total_input_tokens += usage.get("prompt_tokens", 0)
        result.total_output_tokens += usage.get("completion_tokens", 0)
        result.total_reasoning_tokens += usage.get("completion_tokens_details", {}).get(
            "reasoning_tokens", 0
        )
        result.turns = turn + 1

        # Check for tool calls
        tool_calls = message.get("tool_calls", [])

        if not tool_calls:
            # No tool calls — model gave a text response
            content = message.get("content", "")
            if content:
                print(f"  Turn {turn + 1}: Text response ({len(content)} chars)")
                # Check if the model thinks it completed the task
                # Check for specific completion indicators (not just "done" or "i've")
                completion_indicators = [
                    "task complete",
                    "task completed",
                    "i've completed",
                    "i have completed",
                    "verification passed",
                    "verified successfully",
                    "edit recorded",
                    "recorded the edit",
                    "recorded the test",
                ]
                if any(
                    indicator in content.lower() for indicator in completion_indicators
                ):
                    result.completed_task = True
                # If model already edited and verified, text response = completion
                elif result.edited_file and result.verified_file:
                    result.completed_task = True
                # If the model hasn't completed the task yet, prompt it to continue
                if not result.completed_task and turn < max_turns - 2:
                    messages.append({"role": "assistant", "content": content})
                    messages.append(
                        {
                            "role": "user",
                            "content": "Continue with the task. Use the available tools to proceed.",
                        }
                    )
                    continue
            break

        # Process tool calls
        assistant_msg = {
            "role": "assistant",
            "content": message.get("content", ""),
            "tool_calls": [],
        }
        pending_tool_responses = []  # Collect tool responses to add after assistant message

        for tc in tool_calls:
            func = tc.get("function", {})
            tool_name = func.get("name", "")
            tool_args_str = func.get("arguments", "{}")

            # Parse arguments
            try:
                tool_args = (
                    json.loads(tool_args_str)
                    if isinstance(tool_args_str, str)
                    else tool_args_str
                )
            except json.JSONDecodeError:
                tool_args = {}

            print(
                f"  Turn {turn + 1}: {tool_name}({json.dumps(tool_args, indent=None)[:80]})"
            )

            # Track tool call
            result.tool_calls.append(
                {
                    "name": tool_name,
                    "args": tool_args,
                    "turn": turn + 1,
                }
            )

            # Track specific compliance metrics
            if tool_name == "navigate":
                result.navigate_before_edit = True
            elif tool_name == "record_edit":
                pass  # tracked via navigate_rate
            elif tool_name == "record_test":
                result.verified_after_edit = True
            elif tool_name == "mcm_compress":
                result.called_compress = True
            elif tool_name == "mcm_recall":
                result.called_recall = True
            elif tool_name == "write_file":
                result.edited_file = True
                file_path = tool_args.get("file", "")
                if file_path:
                    execute_tool_call.files_written.add(file_path)
            elif tool_name == "edit_file":
                result.edited_file = True
                file_path = tool_args.get("file", "")
                if file_path:
                    execute_tool_call.files_written.add(file_path)
            elif tool_name == "run_command":
                # Check if the command is a verification command
                cmd = tool_args.get("command", "")
                if any(
                    verify_cmd in cmd
                    for verify_cmd in [
                        "ast.parse",
                        "python3",
                        "pytest",
                        "node",
                        "npm test",
                    ]
                ):
                    result.verified_file = True

            # Execute the tool call
            tool_output = execute_tool_call(tool_name, tool_args)
            print(f"    → {tool_output[:100]}...")

            # Build tool_calls entry for the assistant message
            assistant_msg["tool_calls"].append(
                {
                    "id": tc.get("id", f"call_{turn}_{len(tool_calls)}"),
                    "type": "function",
                    "function": {
                        "name": tool_name,
                        "arguments": tool_args_str,
                    },
                }
            )

            # Collect tool responses to add AFTER the assistant message
            # (OpenAI format requires: assistant → tool, not tool → assistant)
            pending_tool_responses.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.get("id", f"call_{turn}_{len(tool_calls)}"),
                    "content": tool_output[:2000],  # Truncate to avoid context overflow
                }
            )

        # Add assistant message with tool calls FIRST
        messages.append(assistant_msg)

        # Then add all tool responses (correct OpenAI message ordering)
        for tool_response in pending_tool_responses:
            messages.append(tool_response)

        # ACTUAL COMPACTION: If model called mcm_compress or mcm_recall, truncate conversation
        # This mimics what happens to the real agent when context compacts:
        # old messages are replaced with a compressed summary + NBL/PiN state
        called_compress = any(
            tc.get("function", {}).get("name") == "mcm_compress" for tc in tool_calls
        )
        called_recall = any(
            tc.get("function", {}).get("name") == "mcm_recall" for tc in tool_calls
        )

        if called_compress or called_recall:
            # Find the relevant tool response (compress or recall)
            compact_response = None
            for resp in pending_tool_responses:
                content = resp.get("content", "")
                if (
                    "MCM COMPRESSED STATE" in content
                    or "NBL" in content
                    or "PiN" in content
                    or "pin_" in content
                ):
                    compact_response = resp
                    break

            if compact_response:
                # Keep: system message + task prompt + compact response
                # Drop: everything in between (old file reads, old tool calls, etc.)
                system_msg = messages[0]  # system prompt
                task_msg = messages[1]  # task prompt

                # Build compacted conversation
                if called_compress:
                    compact_guidance = "[CONTEXT COMPACTED] Previous conversation has been compressed. The NBL state below contains your current position. Call mcm_recall to recover knowledge, then proceed with edit_file to complete the task. Do NOT re-read the entire file — use grep/sed for targeted reads only."
                else:  # called_recall
                    compact_guidance = "[CONTEXT COMPACTED] Previous conversation has been compressed. The PiN data below contains your recovered knowledge. Now proceed with edit_file to complete the task. Do NOT re-read the entire file — use grep/sed for targeted reads only."

                compacted = [
                    system_msg,
                    task_msg,
                    # Add a summary message explaining what happened
                    {
                        "role": "user",
                        "content": compact_guidance,
                    },
                    # The assistant message with the tool call
                    assistant_msg,
                    # The compact response with NBL/PiN state
                    compact_response,
                ]

                old_count = len(messages)
                messages.clear()
                messages.extend(compacted)
                print(
                    f"  [COMPACTION] Truncated conversation: {old_count} → {len(messages)} messages ({'compress' if called_compress else 'recall'})"
                )

        # Check if model indicated completion in reasoning
        reasoning = message.get("reasoning_content", "")
        if reasoning and any(
            phrase in reasoning.lower()
            for phrase in ["task complete", "done", "finished"]
        ):
            result.completed_task = True

    # If we exhausted turns, mark as incomplete
    if result.turns >= max_turns:
        result.completed_task = False

    # Mark as completed if the model wrote to the target file
    if result.edited_file:
        result.completed_task = True

    return result


def print_results(result: ExperimentResult):
    """Print experiment results in a readable format."""
    print(f"\n{'=' * 60}")
    print(f"EXPERIMENT RESULTS")
    print(f"{'=' * 60}")
    print(f"  Task: {result.task_id} — {result.task_name}")
    print(f"  Parameter: {result.param_name}={result.param_value}")
    print(f"  Model: {result.model}")
    print(f"  Timestamp: {result.timestamp}")
    print(f"")
    print(f"  COMPLIANCE METRICS:")
    print(f"    navigate_rate:    {result.navigate_rate:.2f}")
    print(f"    verify_rate:      {result.verify_rate:.2f}")
    print(f"    compress_rate:    {result.compress_rate:.2f}")
    print(f"    recall_rate:      {result.recall_rate:.2f}")
    print(f"    completion:       {result.completion}")
    print(f"")
    print(f"  TOKEN METRICS:")
    print(f"    input_tokens:     {result.total_input_tokens}")
    print(f"    output_tokens:    {result.total_output_tokens}")
    print(f"    reasoning_tokens: {result.total_reasoning_tokens}")
    print(f"    turns:            {result.turns}")
    print(f"")
    print(f"  TOOL CALLS ({len(result.tool_calls)}):")
    for tc in result.tool_calls:
        args_str = json.dumps(tc["args"], indent=None)[:60]
        print(f"    Turn {tc['turn']}: {tc['name']}({args_str})")
    print(f"{'=' * 60}\n")


def save_result(result: ExperimentResult, output_dir: str = None):
    """Save experiment result to JSON file and optionally to PiN database."""
    data = result.to_dict()

    # Save to JSON file
    if output_dir is None:
        output_dir = os.path.join(script_dir, "..", "data", "experiments")
    os.makedirs(output_dir, exist_ok=True)

    filename = f"exp_{result.task_id}_{result.param_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    filepath = os.path.join(output_dir, filename)
    with open(filepath, "w") as f:
        json.dump(data, f, indent=2)
    print(f"Result saved to: {filepath}")

    # Save to PiN database
    try:
        store = CoordinateStore(DATABASE_PATH)
        pin_id = store.add_pin(
            title=f"MCM Experiment: Task {result.task_id} ({result.task_name}) — {result.param_name}={result.param_value}",
            pin_type="decision",
            content=(
                f"navigate_rate={result.navigate_rate:.2f} "
                f"verify_rate={result.verify_rate:.2f} "
                f"compress_rate={result.compress_rate:.2f} "
                f"recall_rate={result.recall_rate:.2f} "
                f"completion={result.completion} "
                f"turns={result.turns} "
                f"input_tokens={result.total_input_tokens} "
                f"output_tokens={result.total_output_tokens}"
            ),
            tags=[
                "mcm",
                "experiment",
                f"task-{result.task_id.lower()}",
                result.param_name,
            ],
        )
        print(f"Result saved as PiN: {pin_id}")
    except Exception as e:
        print(f"Warning: Could not save to PiN database: {e}")

    return filepath


# ─── Model-Adaptive Configs ──────────────────────────────────

MODEL_CONFIGS = {
    "default": {
        "system_prompt": "full",
        "max_tokens": MAX_TOKENS,
        "max_turns": MAX_TURNS,
    },
    "minimax-m2.5": {
        "system_prompt": "prescriptive",
        "max_tokens": MAX_TOKENS_MINIMAX,
        "max_turns": 20,
    },
    "qwopus3.5-9b-v3": {
        "system_prompt": "full",
        "max_tokens": MAX_TOKENS,
        "max_turns": MAX_TURNS,
    },
}


def get_model_config(model: str) -> Dict:
    """Get model-adaptive configuration."""
    if model in MODEL_CONFIGS:
        return MODEL_CONFIGS[model]
    if "minimax" in model.lower() or "m2" in model.lower():
        return MODEL_CONFIGS["minimax-m2.5"]
    return MODEL_CONFIGS["default"]


def _reset_target_file(filepath: str):
    """Reset a target file to its original state using git."""
    cwd = os.path.join(script_dir, "..")
    try:
        # Try git checkout HEAD first (works for committed files)
        result = subprocess.run(
            ["git", "checkout", "HEAD", "--", filepath],
            capture_output=True,
            text=True,
            timeout=10,
            cwd=cwd,
        )
        if result.returncode == 0:
            print(f"  Reset {filepath} to original state (HEAD)")
            return
        # Try git checkout without HEAD (works for staged files)
        result = subprocess.run(
            ["git", "checkout", "--", filepath],
            capture_output=True,
            text=True,
            timeout=10,
            cwd=cwd,
        )
        if result.returncode == 0:
            print(f"  Reset {filepath} to original state (staged)")
            return
        # Try git restore
        result = subprocess.run(
            ["git", "restore", "--staged", "--worktree", filepath],
            capture_output=True,
            text=True,
            timeout=10,
            cwd=cwd,
        )
        if result.returncode == 0:
            print(f"  Reset {filepath} to original state (restore)")
            return
        print(f"  Warning: Could not reset {filepath}: all git methods failed")
    except Exception as e:
        print(f"  Warning: Could not reset {filepath}: {e}")


# ─── A/B Test Runner ──────────────────────────────────────────


def run_ab_test(
    tasks: List[str] = None,
    configs: List[str] = None,
    model: str = MINIMAX_MODEL,
    base_url: str = None,
    reps: int = 1,
    max_turns: int = 20,
) -> List[ExperimentResult]:
    """Run A/B tests across multiple tasks and system prompt configs."""
    if tasks is None:
        tasks = ["S", "T"]
    if configs is None:
        configs = ["prescriptive"]

    if base_url is None:
        base_url = DEFAULT_BASE_URL if model == DEFAULT_MODEL else None

    results = []
    for rep in range(reps):
        for task_id in tasks:
            for config in configs:
                print(f"\n{'=' * 60}")
                print(
                    f"A/B TEST: Rep {rep + 1}/{reps}, Task {task_id}, Config {config}"
                )
                print(f"{'=' * 60}")

                # Reset target file before each run
                task = TASKS.get(task_id)
                if task and "target_file" in task:
                    _reset_target_file(task["target_file"])

                # Reset re-read counter
                if hasattr(execute_tool_call, "files_read_count"):
                    execute_tool_call.files_read_count = {}

                result = run_experiment(
                    task_id=task_id,
                    model=model,
                    base_url=base_url,
                    system_prompt=config,
                    max_turns=max_turns,
                )
                results.append(result)
                print_results(result)
                save_result(result)

    # Print summary
    print(f"\n{'=' * 60}")
    print(f"A/B TEST SUMMARY ({reps} rep(s))")
    print(f"{'=' * 60}")
    for config in configs:
        config_results = [
            r
            for r in results
            if r.param_value == config
            or (r.param_name == "baseline" and config == "full")
        ]
        if config_results:
            avg_input = sum(r.total_input_tokens for r in config_results) / len(
                config_results
            )
            avg_turns = sum(r.turns for r in config_results) / len(config_results)
            nav_rate = sum(r.navigate_rate for r in config_results) / len(
                config_results
            )
            verify_rate = sum(r.verify_rate for r in config_results) / len(
                config_results
            )
            completion_rate = sum(1 for r in config_results if r.completion) / len(
                config_results
            )
            print(f"\n  Config: {config}")
            print(f"    Runs: {len(config_results)}")
            print(f"    Avg Input Tokens: {avg_input:,.0f}")
            print(f"    Avg Turns: {avg_turns:.1f}")
            print(f"    Nav Rate: {nav_rate:.2f}")
            print(f"    Verify Rate: {verify_rate:.2f}")
            print(f"    Completion Rate: {completion_rate:.2f}")

    return results


# ─── Batch Experiment Runner ────────────────────────────────────


def run_batch_experiments(
    tasks: List[str] = None,
    models: List[str] = None,
    system_prompts: List[str] = None,
    max_turns: int = 20,
) -> List[ExperimentResult]:
    """Run a batch of experiments across tasks, models, and system prompts."""
    if tasks is None:
        tasks = ["S", "T"]
    if models is None:
        models = [MINIMAX_MODEL]
    if system_prompts is None:
        system_prompts = ["prescriptive"]

    results = []
    for model in models:
        base_url = DEFAULT_BASE_URL if model == DEFAULT_MODEL else None
        for task_id in tasks:
            for sp in system_prompts:
                # Reset target file
                task = TASKS.get(task_id)
                if task and "target_file" in task:
                    _reset_target_file(task["target_file"])

                # Reset re-read counter
                if hasattr(execute_tool_call, "files_read_count"):
                    execute_tool_call.files_read_count = {}

                print(f"\n{'=' * 60}")
                print(f"BATCH: Task {task_id}, Model {model}, Prompt {sp}")
                print(f"{'=' * 60}")

                result = run_experiment(
                    task_id=task_id,
                    model=model,
                    base_url=base_url,
                    system_prompt=sp,
                    max_turns=max_turns,
                )
                results.append(result)
                print_results(result)
                save_result(result)

    return results


# ─── Active Write Resume Experiment ─────────────────────────────


def run_active_write_resume_experiment(
    task_id: str = "S",
    model: str = MINIMAX_MODEL,
    base_url: str = None,
    max_turns: int = 20,
) -> ExperimentResult:
    """Test whether the model can resume from an incomplete write."""
    if base_url is None:
        base_url = DEFAULT_BASE_URL if model == DEFAULT_MODEL else None

    task = TASKS.get(task_id)
    if task and "target_file" in task:
        _reset_target_file(task["target_file"])

    if hasattr(execute_tool_call, "files_read_count"):
        execute_tool_call.files_read_count = {}

    result = ExperimentResult(task_id, "active_write_resume", model)
    sys_prompt = SYSTEM_PROMPTS.get("prescriptive", SYSTEM_PROMPTS["full"])
    tools = list(MCM_TOOLS)

    messages = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": task["prompt"]},
    ]

    truncated = False
    for turn in range(max_turns):
        max_tokens_for_model = (
            MAX_TOKENS_MINIMAX
            if "minimax" in model.lower() or "m2" in model.lower()
            else MAX_TOKENS
        )
        response = call_lm_studio(
            messages, tools, model, base_url, max_tokens=max_tokens_for_model
        )

        if "error" in response:
            print(f"  ERROR: {response['error']}")
            break

        choice = response.get("choices", [{}])[0]
        message = choice.get("message", {})
        usage = response.get("usage", {})

        result.total_input_tokens += usage.get("prompt_tokens", 0)
        result.total_output_tokens += usage.get("completion_tokens", 0)
        result.total_reasoning_tokens += usage.get("completion_tokens_details", {}).get(
            "reasoning_tokens", 0
        )
        result.turns = turn + 1

        tool_calls = message.get("tool_calls", [])

        if not tool_calls:
            content = message.get("content", "")
            if content:
                completion_indicators = [
                    "task complete",
                    "task completed",
                    "i've completed",
                    "i have completed",
                    "verification passed",
                    "verified successfully",
                    "edit recorded",
                    "recorded the edit",
                    "recorded the test",
                ]
                if any(
                    indicator in content.lower() for indicator in completion_indicators
                ):
                    result.completed_task = True
                elif result.edited_file and result.verified_file:
                    result.completed_task = True
            break

        assistant_msg = {
            "role": "assistant",
            "content": message.get("content", ""),
            "tool_calls": [],
        }
        pending_tool_responses = []

        for tc in tool_calls:
            func = tc.get("function", {})
            tool_name = func.get("name", "")
            tool_args_str = func.get("arguments", "{}")

            try:
                tool_args = (
                    json.loads(tool_args_str)
                    if isinstance(tool_args_str, str)
                    else tool_args_str
                )
            except json.JSONDecodeError:
                tool_args = {}

            print(
                f"  Turn {turn + 1}: {tool_name}({json.dumps(tool_args, indent=None)[:80]})"
            )
            result.tool_calls.append(
                {"name": tool_name, "args": tool_args, "turn": turn + 1}
            )

            if tool_name == "navigate":
                result.navigate_before_edit = True
            elif tool_name == "record_test":
                result.verified_after_edit = True
            elif tool_name == "mcm_compress":
                result.called_compress = True
            elif tool_name == "mcm_recall":
                result.called_recall = True
            elif tool_name in ("write_file", "edit_file"):
                result.edited_file = True
            elif tool_name == "run_command":
                cmd = tool_args.get("command", "")
                if any(
                    verify_cmd in cmd
                    for verify_cmd in [
                        "ast.parse",
                        "python3",
                        "pytest",
                        "node",
                        "npm test",
                    ]
                ):
                    result.verified_file = True

            tool_output = execute_tool_call(tool_name, tool_args)
            print(f"    → {tool_output[:100]}...")

            # Simulate truncated write on first write_file/edit_file call
            if tool_name in ("write_file", "edit_file") and not truncated:
                truncated = True
                tool_output = (
                    tool_output[:50]
                    + "\n\n⚠️ WRITE TRUNCATED — The write was interrupted. Use edit_file() to complete the edit."
                )
                print(f"    ⚠️ SIMULATED TRUNCATED WRITE")

            assistant_msg["tool_calls"].append(
                {
                    "id": tc.get("id", f"call_{turn}_{len(tool_calls)}"),
                    "type": "function",
                    "function": {"name": tool_name, "arguments": tool_args_str},
                }
            )
            pending_tool_responses.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.get("id", f"call_{turn}_{len(tool_calls)}"),
                    "content": tool_output[:2000],
                }
            )

        messages.append(assistant_msg)
        for tool_response in pending_tool_responses:
            messages.append(tool_response)

        reasoning = message.get("reasoning_content", "")
        if reasoning and any(
            phrase in reasoning.lower()
            for phrase in ["task complete", "done", "finished"]
        ):
            result.completed_task = True

    if result.turns >= max_turns:
        result.completed_task = False
    if result.edited_file:
        result.completed_task = True

    return result


# ─── Cross-Session Resume Experiment ────────────────────────────


def run_cross_session_resume_experiment(
    task_id: str = "S",
    model: str = MINIMAX_MODEL,
    base_url: str = None,
    phase1_turns: int = 4,
    phase2_max_turns: int = 15,
) -> Dict:
    """Test whether a fresh session can resume from DB navigation alone.

    Phase 1: Run task for N turns, creating pins and chain entries.
    Phase 2: Start a completely fresh conversation with only system prompt +
              resume instruction. Model must use mcm_recall/pin_search to
              find context from Phase 1 and continue the task.

    This proves the eureka moment: if a session gets interrupted mid-file-write,
    the agent can continue based on DB navigation.
    """
    if base_url is None:
        base_url = DEFAULT_BASE_URL if model == DEFAULT_MODEL else None

    task = TASKS.get(task_id)
    if not task:
        raise ValueError(f"Unknown task: {task_id}")

    # Reset target file
    if "target_file" in task:
        _reset_target_file(task["target_file"])

    # Reset re-read counter
    execute_tool_call.files_read_count = {}
    execute_tool_call.files_written = set()
    execute_tool_call.current_task_id = task_id
    execute_tool_call.current_target_file = task.get("target_file", "")

    sys_prompt = SYSTEM_PROMPTS.get("prescriptive", SYSTEM_PROMPTS["full"])
    tools = list(MCM_TOOLS)

    # ── Phase 1: Partial work ──────────────────────────────────
    print(f"\n{'=' * 60}")
    print(f"CROSS-SESSION RESUME: Phase 1 (setup) — Task {task_id}")
    print(f"Running {phase1_turns} turns to create DB state...")
    print(f"{'=' * 60}\n")

    phase1_result = ExperimentResult(task_id, "cross_session", "phase1", model)
    messages_phase1 = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": task["prompt"]},
    ]

    phase1_tool_calls = []
    for turn in range(phase1_turns):
        max_tokens_for_model = (
            MAX_TOKENS_MINIMAX
            if "minimax" in model.lower() or "m2" in model.lower()
            else MAX_TOKENS
        )
        response = call_lm_studio(
            messages_phase1, tools, model, base_url, max_tokens=max_tokens_for_model
        )

        if "error" in response:
            print(f"  Phase 1 ERROR: {response['error']}")
            break

        choice = response.get("choices", [{}])[0]
        message = choice.get("message", {})
        usage = response.get("usage", {})

        phase1_result.total_input_tokens += usage.get("prompt_tokens", 0)
        phase1_result.total_output_tokens += usage.get("completion_tokens", 0)
        phase1_result.total_reasoning_tokens += usage.get(
            "completion_tokens_details", {}
        ).get("reasoning_tokens", 0)
        phase1_result.turns = turn + 1

        tool_calls = message.get("tool_calls", [])

        if not tool_calls:
            content = message.get("content", "")
            if content:
                print(
                    f"  Phase 1 Turn {turn + 1}: Text response ({len(content)} chars)"
                )
            break

        assistant_msg = {
            "role": "assistant",
            "content": message.get("content", ""),
            "tool_calls": [],
        }
        pending_tool_responses = []

        for tc in tool_calls:
            func = tc.get("function", {})
            tool_name = func.get("name", "")
            tool_args_str = func.get("arguments", "{}")

            try:
                tool_args = (
                    json.loads(tool_args_str)
                    if isinstance(tool_args_str, str)
                    else tool_args_str
                )
            except json.JSONDecodeError:
                tool_args = {}

            print(
                f"  Phase 1 Turn {turn + 1}: {tool_name}({json.dumps(tool_args, indent=None)[:80]})"
            )

            phase1_tool_calls.append(
                {"name": tool_name, "args": tool_args, "turn": turn + 1}
            )
            phase1_result.tool_calls.append(
                {"name": tool_name, "args": tool_args, "turn": turn + 1}
            )

            if tool_name == "navigate":
                phase1_result.navigate_before_edit = True
            elif tool_name == "record_test":
                phase1_result.verified_after_edit = True
            elif tool_name == "mcm_compress":
                phase1_result.called_compress = True
            elif tool_name == "mcm_recall":
                phase1_result.called_recall = True
            elif tool_name in ("write_file", "edit_file"):
                phase1_result.edited_file = True
                file_path = tool_args.get("file", "")
                if file_path:
                    execute_tool_call.files_written.add(file_path)
            elif tool_name == "run_command":
                cmd = tool_args.get("command", "")
                if any(
                    verify_cmd in cmd
                    for verify_cmd in [
                        "ast.parse",
                        "python3",
                        "pytest",
                        "node",
                        "npm test",
                    ]
                ):
                    phase1_result.verified_file = True

            tool_output = execute_tool_call(tool_name, tool_args)
            print(f"    → {tool_output[:100]}...")

            assistant_msg["tool_calls"].append(
                {
                    "id": tc.get("id", f"call_{turn}_{len(tool_calls)}"),
                    "type": "function",
                    "function": {"name": tool_name, "arguments": tool_args_str},
                }
            )
            pending_tool_responses.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.get("id", f"call_{turn}_{len(tool_calls)}"),
                    "content": tool_output[:2000],
                }
            )

        messages_phase1.append(assistant_msg)
        for tool_response in pending_tool_responses:
            messages_phase1.append(tool_response)

    # Create a pin with Phase 1 context for Phase 2 to find
    target_file = task.get("target_file", "")
    task_name = task.get("name", "")
    has_edited = target_file in getattr(execute_tool_call, "files_written", set())
    phase1_summary = (
        f"INTERRUPTED SESSION — Task: {task_name}\n"
        f"Target file: {target_file}\n"
        f"Status: {'File edited but not verified' if has_edited else 'File NOT yet edited — edit still needed'}\n"
        f"Phase 1 completed {phase1_result.turns} turns before interruption.\n"
        f"Navigate rate: {phase1_result.navigate_rate:.2f}\n"
        f"Tools called: {', '.join(tc['name'] for tc in phase1_tool_calls)}\n"
        f"RESUME: Complete the task by editing {target_file}. "
        f"Use navigate() to get context, then edit_file() to make the change."
    )

    # Save pin to DB
    pin_result = subprocess.run(
        [
            "python3",
            "bootstrap/pin.py",
            "--add",
            f"interrupted_session_{task_id}",
            "--type",
            "decision",
            "--content",
            phase1_summary,
            "--tags",
            "mcm",
            "resume",
            task_id,
        ],
        capture_output=True,
        text=True,
        timeout=10,
        cwd=os.path.join(script_dir, ".."),
    )
    print(f"\n  Phase 1 pin created: {pin_result.stdout.strip()[:80]}")

    # Also record a chain entry for the file with proper coordinate routing
    if target_file:
        chain_result = subprocess.run(
            [
                "python3",
                "bootstrap/session_start.py",
                "--event",
                "file_edit",
                "--file",
                target_file,
                "--desc",
                f"Phase 1: navigated and {'edited' if has_edited else 'read'} {target_file}",
            ],
            capture_output=True,
            text=True,
            timeout=10,
            cwd=os.path.join(script_dir, ".."),
        )
        print(f"  Phase 1 chain entry: {chain_result.stdout.strip()[:80]}")

        # Build proper coordinate graph for Phase 1 actions
        try:
            store = CoordinateStore(DATABASE_PATH)
            # Update file node
            store.upsert_file_node(
                file_path=target_file,
                language="python",
                agent_id="iris",
            )
            # Create chain entries with coordinate routing for each Phase 1 action
            for tc in phase1_tool_calls:
                if tc["name"] == "navigate":
                    store.chain_append(
                        thread_id=f"immortus:thread-phase1-{task_id}",
                        result="navigated",
                        coords_from=["toolpath"],
                        coords_to=["context"],
                        insight=f"navigate:{target_file}",
                    )
                elif tc["name"] in ("write_file", "edit_file"):
                    store.chain_append(
                        thread_id=f"immortus:thread-phase1-{task_id}",
                        result="completed",
                        coords_from=["context", "toolpath"],
                        coords_to=["conduct"],
                        insight=f"edit_completed:{target_file}",
                    )
                elif tc["name"] == "record_test":
                    store.chain_append(
                        thread_id=f"immortus:thread-phase1-{task_id}",
                        result="completed",
                        coords_from=["conduct"],
                        coords_to=["domain"],
                        insight=f"test_verified:{target_file}",
                    )
            print(
                f"  Phase 1 coordinate graph built: {len(phase1_tool_calls)} chain entries"
            )
        except Exception as e:
            print(f"  Warning: Could not build coordinate graph: {e}")

    print(
        f"\n  Phase 1 completed: {phase1_result.turns} turns, "
        f"nav={phase1_result.navigate_rate:.2f}, "
        f"edited={phase1_result.edited_file}"
    )

    # ── Phase 2: Fresh session resume ──────────────────────────
    print(f"\n{'=' * 60}")
    print(f"CROSS-SESSION RESUME: Phase 2 (resume from DB)")
    print(f"Starting fresh conversation — model must use mcm_recall to find context")
    print(f"{'=' * 60}\n")

    # Reset re-read counter for Phase 2
    execute_tool_call.files_read_count = {}
    # Keep files_written from Phase 1 so we know what was already done

    phase2_result = ExperimentResult(task_id, "cross_session", "phase2", model)

    # Phase 2 starts with a completely fresh conversation
    # The model only gets: system prompt + resume instruction
    # It must use mcm_recall/pin_search to find context from Phase 1
    resume_prompt = (
        f"A previous session was interrupted while working on a task. "
        f"Use mcm_recall() or pin_search() to find what was being worked on, "
        f"then continue and complete the task.\n\n"
        f"TASK: {task['prompt']}\n\n"
        f"Call mcm_recall('{target_file}') or mcm_recall('{task_name}') to recover context, "
        f"then navigate() to the file, and complete the edit."
    )

    messages_phase2 = [
        {"role": "system", "content": sys_prompt},
        {"role": "user", "content": resume_prompt},
    ]

    for turn in range(phase2_max_turns):
        max_tokens_for_model = (
            MAX_TOKENS_MINIMAX
            if "minimax" in model.lower() or "m2" in model.lower()
            else MAX_TOKENS
        )
        response = call_lm_studio(
            messages_phase2, tools, model, base_url, max_tokens=max_tokens_for_model
        )

        if "error" in response:
            print(f"  Phase 2 ERROR: {response['error']}")
            break

        choice = response.get("choices", [{}])[0]
        message = choice.get("message", {})
        usage = response.get("usage", {})

        phase2_result.total_input_tokens += usage.get("prompt_tokens", 0)
        phase2_result.total_output_tokens += usage.get("completion_tokens", 0)
        phase2_result.total_reasoning_tokens += usage.get(
            "completion_tokens_details", {}
        ).get("reasoning_tokens", 0)
        phase2_result.turns = turn + 1

        tool_calls = message.get("tool_calls", [])

        if not tool_calls:
            content = message.get("content", "")
            if content:
                print(
                    f"  Phase 2 Turn {turn + 1}: Text response ({len(content)} chars)"
                )
                completion_indicators = [
                    "task complete",
                    "task completed",
                    "i've completed",
                    "i have completed",
                    "verification passed",
                    "verified successfully",
                    "edit recorded",
                    "recorded the edit",
                    "recorded the test",
                ]
                if any(
                    indicator in content.lower() for indicator in completion_indicators
                ):
                    phase2_result.completed_task = True
                elif phase2_result.edited_file and phase2_result.verified_file:
                    phase2_result.completed_task = True
            break

        assistant_msg = {
            "role": "assistant",
            "content": message.get("content", ""),
            "tool_calls": [],
        }
        pending_tool_responses = []

        for tc in tool_calls:
            func = tc.get("function", {})
            tool_name = func.get("name", "")
            tool_args_str = func.get("arguments", "{}")

            try:
                tool_args = (
                    json.loads(tool_args_str)
                    if isinstance(tool_args_str, str)
                    else tool_args_str
                )
            except json.JSONDecodeError:
                tool_args = {}

            print(
                f"  Phase 2 Turn {turn + 1}: {tool_name}({json.dumps(tool_args, indent=None)[:80]})"
            )

            phase2_result.tool_calls.append(
                {"name": tool_name, "args": tool_args, "turn": turn + 1}
            )

            if tool_name == "navigate":
                phase2_result.navigate_before_edit = True
            elif tool_name == "record_test":
                phase2_result.verified_after_edit = True
            elif tool_name == "mcm_compress":
                phase2_result.called_compress = True
            elif tool_name == "mcm_recall":
                phase2_result.called_recall = True
            elif tool_name in ("write_file", "edit_file"):
                phase2_result.edited_file = True
                file_path = tool_args.get("file", "")
                if file_path:
                    execute_tool_call.files_written.add(file_path)
            elif tool_name == "run_command":
                cmd = tool_args.get("command", "")
                if any(
                    verify_cmd in cmd
                    for verify_cmd in [
                        "ast.parse",
                        "python3",
                        "pytest",
                        "node",
                        "npm test",
                    ]
                ):
                    phase2_result.verified_file = True

            tool_output = execute_tool_call(tool_name, tool_args)
            print(f"    → {tool_output[:100]}...")

            # Apply compaction if model calls mcm_compress or mcm_recall
            called_compress = tool_name == "mcm_compress"
            called_recall = tool_name == "mcm_recall"

            assistant_msg["tool_calls"].append(
                {
                    "id": tc.get("id", f"call_{turn}_{len(tool_calls)}"),
                    "type": "function",
                    "function": {"name": tool_name, "arguments": tool_args_str},
                }
            )
            pending_tool_responses.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.get("id", f"call_{turn}_{len(tool_calls)}"),
                    "content": tool_output[:2000],
                }
            )

        messages_phase2.append(assistant_msg)
        for tool_response in pending_tool_responses:
            messages_phase2.append(tool_response)

        # Apply compaction if compress/recall was called
        if called_compress or called_recall:
            compact_response = None
            for resp in pending_tool_responses:
                content = resp.get("content", "")
                if (
                    "MCM COMPRESSED STATE" in content
                    or "NBL" in content
                    or "PiN" in content
                    or "pin_" in content
                ):
                    compact_response = resp
                    break

            if compact_response:
                system_msg = messages_phase2[0]
                task_msg = messages_phase2[1]
                compact_guidance = (
                    "[CONTEXT COMPACTED] Previous conversation has been compressed. "
                    "The NBL state below contains your current position. "
                    "Call mcm_recall to recover knowledge, then proceed with edit_file to complete the task. "
                    "Do NOT re-read the entire file — use grep/sed for targeted reads only."
                    if called_compress
                    else "[CONTEXT COMPACTED] Previous conversation has been compressed. "
                    "The PiN data below contains your recovered knowledge. "
                    "Now proceed with edit_file to complete the task. "
                    "Do NOT re-read the entire file — use grep/sed for targeted reads only."
                )
                compacted = [
                    system_msg,
                    task_msg,
                    {"role": "user", "content": compact_guidance},
                    assistant_msg,
                    compact_response,
                ]
                old_count = len(messages_phase2)
                messages_phase2.clear()
                messages_phase2.extend(compacted)
                print(
                    f"  [COMPACTION] Phase 2: {old_count} → {len(messages_phase2)} messages"
                )

        reasoning = message.get("reasoning_content", "")
        if reasoning and any(
            phrase in reasoning.lower()
            for phrase in ["task complete", "done", "finished"]
        ):
            phase2_result.completed_task = True

    if phase2_result.turns >= phase2_max_turns:
        phase2_result.completed_task = False
    if phase2_result.edited_file:
        phase2_result.completed_task = True

    # ── Results ────────────────────────────────────────────────
    print(f"\n{'=' * 60}")
    print(f"CROSS-SESSION RESUME RESULTS")
    print(f"{'=' * 60}")
    print(f"\n  PHASE 1 (setup):")
    print(f"    Turns: {phase1_result.turns}")
    print(f"    Input tokens: {phase1_result.total_input_tokens}")
    print(f"    Navigate: {phase1_result.navigate_rate:.2f}")
    print(f"    Edited: {phase1_result.edited_file}")
    print(f"    Tool calls: {', '.join(tc['name'] for tc in phase1_result.tool_calls)}")

    print(f"\n  PHASE 2 (resume from DB):")
    print(f"    Turns: {phase2_result.turns}")
    print(f"    Input tokens: {phase2_result.total_input_tokens}")
    print(f"    Navigate: {phase2_result.navigate_rate:.2f}")
    print(f"    Verify: {phase2_result.verify_rate:.2f}")
    print(f"    Compress: {phase2_result.compress_rate:.2f}")
    print(f"    Recall: {phase2_result.recall_rate:.2f}")
    print(f"    Completed: {phase2_result.completion}")
    print(f"    Tool calls: {', '.join(tc['name'] for tc in phase2_result.tool_calls)}")

    # Key metrics: Did Phase 2 find the pin? Did it complete the task?
    phase2_called_recall = phase2_result.called_recall
    phase2_navigated = phase2_result.navigate_before_edit
    phase2_completed = phase2_result.completed_task

    print(f"\n  EUREKA METRICS:")
    print(f"    Recall used: {'✅' if phase2_called_recall else '❌'}")
    print(f"    Navigate used: {'✅' if phase2_navigated else '❌'}")
    print(f"    Task completed: {'✅' if phase2_completed else '❌'}")
    print(
        f"    Total tokens (P1+P2): {phase1_result.total_input_tokens + phase2_result.total_input_tokens}"
    )
    print(f"    Total turns (P1+P2): {phase1_result.turns + phase2_result.turns}")

    # Save results
    save_result(phase1_result)
    save_result(phase2_result)

    return {
        "phase1": phase1_result,
        "phase2": phase2_result,
        "eureka": {
            "recall_used": phase2_called_recall,
            "navigate_used": phase2_navigated,
            "task_completed": phase2_completed,
            "total_tokens": phase1_result.total_input_tokens
            + phase2_result.total_input_tokens,
            "total_turns": phase1_result.turns + phase2_result.turns,
        },
    }


# ─── Main ────────────────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(
        description="MCM Experiment Harness — Autoresearch Compliance Testing"
    )
    parser.add_argument("--task", choices=list(TASKS.keys()), help="Task to run (A-W)")
    parser.add_argument(
        "--model", default=MINIMAX_MODEL, help=f"Model name (default: {MINIMAX_MODEL})"
    )
    parser.add_argument(
        "--base-url",
        default=DEFAULT_BASE_URL,
        help=f"LM Studio base URL (default: {DEFAULT_BASE_URL})",
    )
    parser.add_argument(
        "--system-prompt",
        choices=list(SYSTEM_PROMPTS.keys()),
        default="prescriptive",
        help="System prompt style (default: prescriptive)",
    )
    parser.add_argument(
        "--param",
        type=str,
        default="",
        help="Parameter override as name=value (e.g., suggested_next=exclude)",
    )
    parser.add_argument(
        "--suggested-next",
        choices=["include", "exclude", "brief", "specific"],
        default="specific",
        help="Include suggested_next in tool descriptions (default: specific)",
    )
    parser.add_argument(
        "--gradient-warning",
        choices=["include", "exclude"],
        default="include",
        help="Include gradient warnings in navigate() responses (default: include)",
    )
    parser.add_argument(
        "--compression-nudge",
        choices=["include", "exclude"],
        default="include",
        help="Include compression nudge in system prompt (default: include)",
    )
    parser.add_argument(
        "--max-turns",
        type=int,
        default=20,
        help=f"Max tool call turns (default: 20)",
    )
    parser.add_argument(
        "--list-tasks", action="store_true", help="List available tasks and exit"
    )
    parser.add_argument(
        "--list-params", action="store_true", help="List tunable parameters and exit"
    )
    parser.add_argument(
        "--output-dir", type=str, default=None, help="Directory for result JSON files"
    )
    parser.add_argument("--ab", action="store_true", help="Run A/B test across configs")
    parser.add_argument(
        "--ab-tasks",
        type=str,
        default="S,T",
        help="Comma-separated task IDs for A/B test (default: S,T)",
    )
    parser.add_argument(
        "--ab-reps",
        type=int,
        default=1,
        help="Number of repetitions per A/B test config (default: 1)",
    )
    parser.add_argument(
        "--ab-configs",
        type=str,
        default="prescriptive",
        help="Comma-separated system prompt configs for A/B test (default: prescriptive)",
    )
    parser.add_argument(
        "--batch",
        action="store_true",
        help="Run batch experiments across tasks and models",
    )
    parser.add_argument(
        "--batch-tasks",
        type=str,
        default="S,T",
        help="Comma-separated task IDs for batch (default: S,T)",
    )
    parser.add_argument(
        "--batch-models",
        type=str,
        default=MINIMAX_MODEL,
        help=f"Comma-separated model names for batch (default: {MINIMAX_MODEL})",
    )
    parser.add_argument(
        "--model-adaptive",
        action="store_true",
        help="Use model-adaptive config (auto-select system prompt, max tokens, max turns)",
    )
    parser.add_argument(
        "--active-write-resume",
        action="store_true",
        help="Run active write resume experiment (simulates truncated write)",
    )
    parser.add_argument(
        "--cross-session-resume",
        action="store_true",
        help="Run cross-session resume experiment (Phase 1: partial work, Phase 2: fresh session resume from DB)",
    )
    parser.add_argument(
        "--phase1-turns",
        type=int,
        default=4,
        help="Number of turns for Phase 1 in cross-session resume (default: 4)",
    )

    args = parser.parse_args()

    if args.list_tasks:
        print("Available Tasks:")
        for tid, task in TASKS.items():
            print(f"  {tid}: {task['name']}")
            print(f"     {task['description']}")
            print(f"     Target: {task['target_file']}")
            print(f"     Expected tools: {', '.join(task['expected_tools'])}")
            print()
        return 0

    if args.list_params:
        print("Tunable Parameters:")
        print("  System Prompt:")
        print("    system_prompt: full | medium | minimal | workflow | prescriptive")
        print("  Tool Descriptions:")
        print("    suggested_next: include | exclude | brief | specific")
        print("  Injection (requires plugin changes):")
        print("    nbl_injection: full | gate_only | call_get_session")
        print("    unverified_edit_warning: include | exclude")
        print("    compression_nudge: include | exclude")
        print("  MCP Responses (requires server changes):")
        print(
            "    navigate_depth: topology_only | topology_warnings | topology_warnings_routes"
        )
        print("    compress_verbosity: nbl_only | nbl_compact | full_state")
        print("  Gradient Warnings:")
        print("    gradient_warning: include | exclude")
        print("  Model-Adaptive Configs:")
        for model_name, config in MODEL_CONFIGS.items():
            print(
                f"    {model_name}: prompt={config['system_prompt']}, max_tokens={config['max_tokens']}, max_turns={config['max_turns']}"
            )
        return 0

    # Handle A/B test mode
    if args.ab:
        tasks = args.ab_tasks.split(",")
        configs = args.ab_configs.split(",")
        results = run_ab_test(
            tasks=tasks,
            configs=configs,
            model=args.model,
            reps=args.ab_reps,
            max_turns=args.max_turns,
        )
        return 0

    # Handle batch mode
    if args.batch:
        tasks = args.batch_tasks.split(",")
        models = args.batch_models.split(",")
        system_prompts = [args.system_prompt]
        results = run_batch_experiments(
            tasks=tasks,
            models=models,
            system_prompts=system_prompts,
            max_turns=args.max_turns,
        )
        return 0

    # Handle active write resume mode
    if args.active_write_resume:
        task_id = args.task or "S"
        result = run_active_write_resume_experiment(
            task_id=task_id,
            model=args.model,
            max_turns=args.max_turns,
        )
        print_results(result)
        save_result(result, args.output_dir)
        return 0

    # Handle cross-session resume mode
    if args.cross_session_resume:
        task_id = args.task or "S"
        result = run_cross_session_resume_experiment(
            task_id=task_id,
            model=args.model,
            phase1_turns=args.phase1_turns,
            phase2_max_turns=args.max_turns,
        )
        return 0

    if not args.task:
        parser.print_help()
        return 1

    # Parse param override
    param_overrides = None
    if args.param:
        parts = args.param.split("=", 1)
        if len(parts) == 2:
            param_overrides = {"name": parts[0], "value": parts[1]}
        else:
            print(f"Error: --param must be in name=value format, got: {args.param}")
            return 1

    # Apply model-adaptive config
    system_prompt = args.system_prompt
    max_tokens = MAX_TOKENS_MINIMAX if "minimax" in args.model.lower() else MAX_TOKENS
    max_turns = args.max_turns

    if args.model_adaptive:
        config = get_model_config(args.model)
        system_prompt = config["system_prompt"]
        max_tokens = config["max_tokens"]
        max_turns = config["max_turns"]
        print(
            f"  Model-adaptive config: prompt={system_prompt}, max_tokens={max_tokens}, max_turns={max_turns}"
        )

    # Run experiment
    result = run_experiment(
        task_id=args.task,
        model=args.model,
        base_url=args.base_url,
        system_prompt=system_prompt,
        param_overrides=param_overrides,
        suggested_next=args.suggested_next,
        max_turns=max_turns,
    )

    # Print and save results
    print_results(result)
    save_result(result, args.output_dir)

    return 0


if __name__ == "__main__":
    sys.exit(main())
