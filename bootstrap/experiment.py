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
            "description": "Self-compact your memory. Saves all current state to the database and returns a dense NBL you can continue from. Use this when your context feels heavy.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read the contents of a file. Use this to see the current code before making edits.",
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
            "description": "Write content to a file. Use this to make edits. Always read the file first with read_file.",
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
            "name": "mcm_recall",
            "description": "Recall specific detail from your memory graph after compression. Searches PiNs, file topology, gradient warnings for the query.",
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
    """Execute an MCM tool call by running the corresponding Python script."""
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
            return f"File: {file_path}\n\nPiN Context:\n{pin_result.stdout.strip()}\n\nEvent recorded: navigate"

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
            return result.stdout.strip() or result.stderr.strip() or "Test recorded"

        elif tool_name == "mcm_compress":
            nbl_result = subprocess.run(
                ["python3", "bootstrap/session_start.py", "--nbl"],
                capture_output=True,
                text=True,
                timeout=10,
                cwd=os.path.join(script_dir, ".."),
            )
            compact_result = subprocess.run(
                ["python3", "bootstrap/session_start.py", "--compact"],
                capture_output=True,
                text=True,
                timeout=10,
                cwd=os.path.join(script_dir, ".."),
            )
            return f"MCM COMPRESSED STATE\n\nNBL: {nbl_result.stdout.strip()}\n\nCompact state:\n{compact_result.stdout.strip()}"

        elif tool_name == "mcm_recall":
            query = tool_args.get("query", "")
            pin_result = subprocess.run(
                ["python3", "bootstrap/pin.py", "--search", query, "--limit", "5"],
                capture_output=True,
                text=True,
                timeout=10,
                cwd=os.path.join(script_dir, ".."),
            )
            return f"MCM RECALL: '{query}'\n\nPiN Results:\n{pin_result.stdout.strip()}"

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
            # Resolve relative to workspace root
            full_path = os.path.join(script_dir, "..", file_path)
            try:
                with open(full_path, "r") as f:
                    content = f.read()
                # Truncate to avoid context overflow
                if len(content) > 3000:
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
            "mcm_compress": "Self-compact your memory. Saves state and returns dense NBL. After: call mcm_recall(query) if you need detail from before compression, then continue your task.",
            "mcm_recall": "Recall specific detail from your memory graph. After: use the recalled context to continue, call navigate(file) before editing.",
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

    # Agent loop
    for turn in range(max_turns):
        response = call_lm_studio(messages, tools, model, base_url)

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
                if any(
                    phrase in content.lower()
                    for phrase in [
                        "done",
                        "complete",
                        "finished",
                        "i've",
                        "i have",
                        "success",
                    ]
                ):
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


# ─── Main ────────────────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(
        description="MCM Experiment Harness — Autoresearch Compliance Testing"
    )
    parser.add_argument(
        "--task", choices=list(TASKS.keys()), help="Task to run (A, B, C, or D)"
    )
    parser.add_argument(
        "--model", default=DEFAULT_MODEL, help=f"Model name (default: {DEFAULT_MODEL})"
    )
    parser.add_argument(
        "--base-url",
        default=DEFAULT_BASE_URL,
        help=f"LM Studio base URL (default: {DEFAULT_BASE_URL})",
    )
    parser.add_argument(
        "--system-prompt",
        choices=list(SYSTEM_PROMPTS.keys()),
        default="full",
        help="System prompt style (default: full)",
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
        default="include",
        help="Include suggested_next in tool descriptions (default: include)",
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
        default=MAX_TURNS,
        help=f"Max tool call turns (default: {MAX_TURNS})",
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
        print("    system_prompt: full | medium | minimal | workflow")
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

    # Run experiment
    result = run_experiment(
        task_id=args.task,
        model=args.model,
        base_url=args.base_url,
        system_prompt=args.system_prompt,
        param_overrides=param_overrides,
        suggested_next=args.suggested_next,
        max_turns=args.max_turns,
    )

    # Print and save results
    print_results(result)
    save_result(result, args.output_dir)

    return 0


if __name__ == "__main__":
    sys.exit(main())
