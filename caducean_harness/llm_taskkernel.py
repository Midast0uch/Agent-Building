"""
llm_taskkernel.py
=================

LLM-backed TaskKernel for Gate 4 (real LLM integration).

Purpose
-------
The mock TaskKernel (mock_taskkernel.py) uses toy counters. This file replaces
the step_fn with a real LLM call. The engine observes (x, y, is_done) the same
way; the difference is that the (x, y) are derived from real LLM output.

Action mapping
--------------
- `caducean` (engine-driven): prompt is augmented with the engine's bias signal.
  - signal.target_u > 0  -> "the engine suggests you should expand"
  - signal.target_u < 0  -> "the engine suggests you should compress"
  - is_neutral            -> no bias added
- `counter` (no engine):   prompt is neutral. LLM self-directs.

LLM output schema
-----------------
We ask the LLM to reply in a simple parseable format. We do NOT trust free-form
JSON (models drift). Instead we use line-tagged output:
    <expand>...</expand>     -> counted in x (line count of inner text)
    <compress>...</compress> -> counted in y
    <done/>                  -> terminates the run
Anything else is logged as a "narrative" line and not counted.

Models
------
- Chutes API: minimax-M2.5 (exact name TBD — see GATE4_HANDOFF.md)
- Ollama cloud: kimi-k2.5:cloud OR nemotron-3-super:cloud (per user spec)
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable

from env_loader import require_env

# --- Backend config ---------------------------------------------------------

CHAT_COMPLETIONS_URL = "https://llm.chutes.ai/v1/chat/completions"
OLLAMA_CHAT_URL = "http://localhost:11434/api/chat"

# Tags the LLM is asked to emit.
#
# We accept BOTH closed (<expand>...</expand>) and unclosed (<expand>...$)
# blocks. Reasoning models (e.g. MiniMax-M2.5) often emit <expand> with
# substantial content but forget to close it. A strict regex would silently
# drop those contributions and report x=0 even when the LLM did substantial
# work. \Z = end of string anchor (MULTILINE not needed for this).
TAG_EXPAND = re.compile(r"<expand>(.*?)(?:</expand>|\Z)", re.DOTALL | re.IGNORECASE)
TAG_COMPRESS = re.compile(
    r"<compress>(.*?)(?:</compress>|\Z)", re.DOTALL | re.IGNORECASE
)
TAG_DONE = re.compile(r"<done\s*/?>", re.IGNORECASE)


@dataclass
class LLMConfig:
    """Per-model LLM settings."""

    backend: str  # "chutes" or "ollama"
    model: str  # e.g. "MiniMax-M2.5" or "kimi-k2.5:cloud"
    api_key_env: str  # env var name holding the bearer token
    max_tokens: int = 400
    temperature: float = 0.0
    timeout_s: float = 120.0  # was 60 — reasoning models (M2.5) need more headroom
    max_retries: int = 3  # was 3 — more retries for sustained 503/5xx waves


@dataclass
class LLMResponse:
    text: str
    expansion_lines: int  # added to x
    compression_lines: int  # added to y
    is_done: bool  # terminates the run
    latency_s: float
    raw: dict[str, Any] = field(default_factory=dict)


# --- HTTP helpers -----------------------------------------------------------


def _post_json(
    url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float
) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def call_chutes(
    messages: list[dict[str, str]], cfg: LLMConfig, tools: list[dict] | None = None
) -> dict[str, Any]:
    key = require_env(cfg.api_key_env)
    payload = {
        "model": cfg.model,
        "messages": messages,
        "max_tokens": cfg.max_tokens,
        "temperature": cfg.temperature,
        "stream": False,
    }
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    return _post_json(CHAT_COMPLETIONS_URL, payload, headers, cfg.timeout_s)


def call_ollama(messages: list[dict[str, str]], cfg: LLMConfig) -> dict[str, Any]:
    key = require_env(cfg.api_key_env)
    payload = {
        "model": cfg.model,
        "messages": messages,
        "stream": False,
        "options": {"num_predict": cfg.max_tokens, "temperature": cfg.temperature},
    }
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    return _post_json(OLLAMA_CHAT_URL, payload, headers, cfg.timeout_s)


def call_llm(
    messages: list[dict[str, str]], cfg: LLMConfig, tools: list[dict] | None = None
) -> dict[str, Any]:
    """Dispatch to the right backend with retries on transient errors.

    Retry policy (post-2026-06-06 fix for M2.5 rate-limit storm):
      - HTTP 429: honor Retry-After header (seconds). Fall back to 2**attempt.
      - HTTP 5xx: exponential backoff, 2**attempt seconds.
      - URLError / TimeoutError: exponential backoff.
      - Total attempts: cfg.max_retries + 1.
    """
    fn = call_chutes if cfg.backend == "chutes" else call_ollama
    last_err: Exception | None = None
    for attempt in range(cfg.max_retries + 1):
        try:
            return fn(messages, cfg, tools)
        except urllib.error.HTTPError as e:
            last_err = e
            if attempt < cfg.max_retries:
                wait_s: float
                if e.code == 429:
                    # Honor Retry-After if present (Chutes sends it on throttles)
                    ra = (
                        e.headers.get("Retry-After")
                        if hasattr(e, "headers") and e.headers
                        else None
                    )
                    if ra is not None:
                        try:
                            wait_s = float(ra)
                        except (TypeError, ValueError):
                            wait_s = 2.0**attempt
                    else:
                        wait_s = 2.0 * (2.0**attempt)
                elif 500 <= e.code < 600:
                    # Honor Retry-After for 503 as well
                    ra = (
                        e.headers.get("Retry-After")
                        if hasattr(e, "headers") and e.headers
                        else None
                    )
                    if ra is not None:
                        try:
                            wait_s = float(ra)
                        except (TypeError, ValueError):
                            wait_s = 2.0 * (2.0**attempt)
                    else:
                        wait_s = 2.0 * (2.0**attempt)
                else:
                    # 4xx other than 429 — do not retry, the request is malformed
                    break
                time.sleep(wait_s)
        except (urllib.error.URLError, TimeoutError) as e:
            last_err = e
            if attempt < cfg.max_retries:
                time.sleep(2.0**attempt)
    raise RuntimeError(
        f"LLM call failed after {cfg.max_retries + 1} attempts: {last_err}"
    )


# --- Response parsing -------------------------------------------------------


def parse_response(text: str) -> tuple[int, int, bool]:
    """Extract (expansion_lines, compression_lines, is_done) from LLM text."""
    exp_blocks = TAG_EXPAND.findall(text)
    com_blocks = TAG_COMPRESS.findall(text)
    done = bool(TAG_DONE.search(text))
    exp_lines = sum(len(b.splitlines()) for b in exp_blocks)
    com_lines = sum(len(b.splitlines()) for b in com_blocks)
    return exp_lines, com_lines, done


def parse_tool_calls(tool_calls: list[dict]) -> tuple[int, int, bool]:
    """Extract (expansion_lines, compression_lines, is_done) from tool calls.

    Expects tool_calls with function name 'engine_action' and arguments:
    {
        "expand": "string content",
        "compress": "string content",
        "done": boolean
    }
    """
    for tc in tool_calls:
        if tc.get("type") == "function":
            func = tc.get("function", {})
            if func.get("name") == "engine_action":
                try:
                    args = json.loads(func.get("arguments", "{}"))
                    expand_text = args.get("expand", "")
                    compress_text = args.get("compress", "")
                    done = args.get("done", False)
                    exp_lines = len(expand_text.splitlines()) if expand_text else 0
                    com_lines = len(compress_text.splitlines()) if compress_text else 0
                    return exp_lines, com_lines, done
                except json.JSONDecodeError:
                    pass
    return 0, 0, False


# --- Engine bias -> prompt injection ----------------------------------------


def bias_phrase_for_signal(target_u: float, threshold: float = 0.05) -> str:
    """Map engine's target_u to a short bias phrase injected into the LLM prompt.

    This is the ONLY way the engine influences the LLM in the 'with engine' mode.
    The mapping is the same default action_classifier used in mock_taskkernel.py
    (target_u > 0 -> expand, < 0 -> compress). It is intentionally minimal.
    """
    if target_u > threshold:
        return (
            "Engine hint: your current work feels under-elaborated. "
            "Lean toward <expand> this step — add a new idea, test case, or branch."
        )
    if target_u < -threshold:
        return (
            "Engine hint: your current work feels over-elaborated. "
            "Lean toward <compress> this step — review, refactor, or simplify."
        )
    return ""  # neutral


# --- TaskKernel step function ----------------------------------------------

SYSTEM_PROMPT_TEMPLATE = """\
You are working on this task:
{task}

Reply each turn with structured tags. Format:
  <expand>your new idea / new code / new test case</expand>
  <compress>your review / simplification / refactor</compress>
  <done/>  -- only when the task is fully complete and verified

You may emit zero, one, or both of <expand> and <compress> per turn. Emit <done/>
only when you are confident the work is finished and reviewed.
{bias}\
"""

# Function calling tool schema for engine actions
ENGINE_ACTION_TOOL = {
    "type": "function",
    "function": {
        "name": "engine_action",
        "description": "Provide engine action for this step",
        "parameters": {
            "type": "object",
            "properties": {
                "expand": {
                    "type": "string",
                    "description": "New code, ideas, exploration, or forward progress (each line counts as 1 expand)",
                },
                "compress": {
                    "type": "string",
                    "description": "Review, refactor, cleanup, or backward progress (each line counts as 1 compress)",
                },
                "done": {
                    "type": "boolean",
                    "description": "True if task is complete and ready for NATURAL exit",
                },
            },
            "required": ["expand", "compress", "done"],
        },
    },
}

SYSTEM_PROMPT_TEMPLATE_FC = """\
You are working on this task:
{task}

Use the engine_action tool to provide your action for this step.
- expand: new code, ideas, exploration, or forward progress
- compress: review, refactor, cleanup, or backward progress  
- done: true if task is complete and ready for NATURAL exit

The engine uses your expand/compress counts to update its physics state.
{bias}\
"""


def make_step_fn(
    task: str,
    cfg: LLMConfig,
    use_engine: bool,
    get_signal: Callable[[], Any] | None = None,
) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """Build a step_fn suitable for the engine.

    The step_fn signature mirrors mock_taskkernel.step_fn: it takes the current
    engine observation dict and returns an update dict with keys:
        - text:        the LLM reply
        - x:           expansion-line delta
        - y:           compression-line delta
        - is_done:     whether the LLM emitted <done/>
        - latency_s:   call latency

    `get_signal` is a callable that returns the current DirectionSignal (or None).
    The caller (gate4_runner) is responsible for session management: it should
    call `engine.recommend(session_id)` BEFORE each step_fn call and stash the
    result so get_signal() returns the fresh signal.
    """
    history: list[dict[str, str]] = [
        {"role": "system", "content": SYSTEM_PROMPT_TEMPLATE.format(task=task, bias="")}
    ]

    def step_fn(obs: dict[str, Any]) -> dict[str, Any]:
        # Build bias phrase from current engine signal (if used)
        bias = ""
        if use_engine and get_signal is not None:
            try:
                sig = get_signal()
                if sig is not None:
                    bias = bias_phrase_for_signal(getattr(sig, "target_u", 0.0))
            except Exception:
                bias = ""  # never let engine errors break the LLM call
        # Rewrite system message with current bias (cheap, no message tree)
        history[0] = {
            "role": "system",
            "content": SYSTEM_PROMPT_TEMPLATE.format(
                task=task, bias=(" " + bias) if bias else ""
            ),
        }
        # User prompt nudges the LLM with the most recent observation
        user_msg = (
            f"step={obs.get('step_count', 0)} "
            f"x={obs.get('x', 0.0):.1f} y={obs.get('y', 0.0):.1f} "
            f"phase={obs.get('phase', 0.0):.2f}. Continue."
        )
        messages = history + [{"role": "user", "content": user_msg}]
        # Call
        t0 = time.time()
        raw = call_llm(messages, cfg)
        dt = time.time() - t0
        # Extract text. Reasoning models (e.g. MiniMax-M2.5) sometimes return
        # content=null and stash the actual answer in reasoning_content.
        # Without this fallback, parse_response(None) raises TypeError and the
        # whole trial CRASHes at step 1.
        if cfg.backend == "chutes":
            msg = raw["choices"][0]["message"]
            text = msg.get("content") or msg.get("reasoning_content") or ""
        else:
            text = raw.get("message", {}).get("content", "")
        # Parse structured tags
        exp, com, done = parse_response(text)
        # Push assistant turn into history (capped, to keep prompts small)
        history.append({"role": "assistant", "content": text})
        if len(history) > 6:
            # keep system + last 4 turns
            del history[1:-4]
        return {
            "text": text,
            "x": float(exp),
            "y": float(com),
            "is_done": done,
            "latency_s": dt,
            "raw": raw,
        }

    return step_fn


# --- Function calling step function -----------------------------------------


def make_step_fn_function_calling(
    task: str,
    cfg: LLMConfig,
    use_engine: bool,
    get_signal: Callable[[], Any] | None = None,
    tools: list[dict[str, Any]] | None = None,
) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """Create step function using function calling (tool use) instead of tag parsing.

    Mirrors make_step_fn signature and behavior so it is a drop-in replacement
    for the gate4_runner call site:
        - Maintains conversation history (capped at 6 messages)
        - Dynamically injects engine bias per step via get_signal()
        - Returns same dict format: text, x, y, is_done, latency_s, raw, tool_calls
        - Falls back to tag parsing if model doesn't emit tool calls
          (graceful degradation for non-tool-supporting models)

    Parameters
    ----------
    tools : list[dict] | None
        Tool schemas to pass to the LLM. If None, defaults to [ENGINE_ACTION_TOOL].
        For benchmark-specific schemas (e.g. SWE-bench needs a `patch` field),
        pass a custom schema here. Multiple tools can be passed.
    """
    if tools is None:
        tools = [ENGINE_ACTION_TOOL]
    history: list[dict[str, str]] = [
        {
            "role": "system",
            "content": SYSTEM_PROMPT_TEMPLATE_FC.format(task=task, bias=""),
        }
    ]

    def step_fn(obs: dict[str, Any]) -> dict[str, Any]:
        # Build bias phrase from current engine signal (if used).
        # Reuse the same bias_phrase_for_signal() as make_step_fn so both
        # step_fns inject identical bias text — paired A/B is exact.
        bias = ""
        if use_engine and get_signal is not None:
            try:
                sig = get_signal()
                if sig is not None:
                    bias = bias_phrase_for_signal(getattr(sig, "target_u", 0.0))
            except Exception:
                bias = ""  # never let engine errors break the LLM call

        # Rewrite system message with current bias (cheap, no message tree)
        history[0] = {
            "role": "system",
            "content": SYSTEM_PROMPT_TEMPLATE_FC.format(
                task=task, bias=(" " + bias) if bias else ""
            ),
        }

        # User prompt nudges the LLM with the most recent observation
        user_msg = (
            f"step={obs.get('step_count', 0)} "
            f"x={obs.get('x', 0.0):.1f} y={obs.get('y', 0.0):.1f} "
            f"phase={obs.get('phase', 0.0):.2f}. Continue."
        )
        messages = history + [{"role": "user", "content": user_msg}]

        # Call LLM with function calling
        t0 = time.time()
        raw = call_llm(messages, cfg, tools=tools)
        dt = time.time() - t0

        # Extract text and tool calls. Reasoning models (e.g. MiniMax-M2.5) sometimes
        # return content=null and stash the actual answer in reasoning_content.
        if cfg.backend == "chutes":
            msg = raw["choices"][0]["message"]
            text = msg.get("content") or msg.get("reasoning_content") or ""
            tool_calls = msg.get("tool_calls", []) or []
        else:
            msg = raw.get("message", {})
            text = msg.get("content", "")
            tool_calls = msg.get("tool_calls", []) or []

        # Parse tool calls first (function calling path)
        exp, com, done = parse_tool_calls(tool_calls)

        # Fallback to text parsing if no tool calls (tag parsing path).
        # This is the "graceful degradation" guarantee: if the model
        # emits <expand>/<compress>/<done> tags instead of a tool call,
        # we still get correct x/y/done counts. Tag parsing and tool
        # calls use the same accumulator, so the engine update is identical.
        if exp == 0 and com == 0 and not done:
            exp, com, done = parse_response(text)

        # Push assistant turn into history (capped, to keep prompts small)
        history.append({"role": "assistant", "content": text})
        if len(history) > 6:
            # keep system + last 4 turns
            del history[1:-4]

        return {
            "text": text,
            "x": float(exp),
            "y": float(com),
            "is_done": done,
            "latency_s": dt,
            "raw": raw,
            "tool_calls": tool_calls,
        }

    return step_fn


# --- Step-fn factory selector -----------------------------------------------
#
# v3.4: paired A/B framework. Both step_fn factories share the same call
# signature (task, cfg, use_engine, get_signal) and the same return contract
# ({text, x, y, is_done, latency_s, raw, ...}). The factory selector lets
# gate4_runner choose per-condition which path to exercise, so the A/B is
# apples-to-apples (same model, same scenario, same seed — only the parsing
# path differs).


def make_step_fn_auto(
    task: str,
    cfg: LLMConfig,
    use_engine: bool,
    get_signal: Callable[[], Any] | None = None,
    mode: str = "tags",
    tools: list[dict[str, Any]] | None = None,
) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """Select step_fn factory by mode.

    Parameters
    ----------
    mode : str
        "tags"              -> make_step_fn (regex parsing, universal compat)
        "function_calling"  -> make_step_fn_function_calling (structured JSON)
    tools : list[dict] | None
        Tool schemas to pass to the LLM (only used in function_calling mode).
        If None, defaults to [ENGINE_ACTION_TOOL]. For benchmark-specific
        schemas (e.g. SWE-bench needs a `patch` field), pass a custom schema
        here. Ignored in tags mode.

    The selector is the SINGLE dispatch point. Tests pin both modes; the
    runner picks one per condition. New modes (e.g. "json_mode") plug in here.
    """
    if mode == "function_calling":
        return make_step_fn_function_calling(
            task, cfg, use_engine, get_signal, tools=tools
        )
    if mode == "tags":
        return make_step_fn(task, cfg, use_engine, get_signal)
    raise ValueError(
        f"Unknown step_fn mode: {mode!r}. Use 'tags' or 'function_calling'."
    )


# --- Self-test (manual only) -----------------------------------------------

if __name__ == "__main__":
    print("LLM TaskKernel module loaded. Use gate4_runner.py to run scenarios.")
    print(f"Chutes URL: {CHAT_COMPLETIONS_URL}")
    print(f"Ollama URL: {OLLAMA_URL}")
    print(
        "Set CHUTES_API_KEY and OLLAMA_CLOUD_KEY in .env or env vars before calling call_llm()."
    )
