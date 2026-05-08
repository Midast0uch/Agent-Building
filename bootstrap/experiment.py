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
sys.path.insert(0, os.path.join(script_dir, ".."))  # for eml_harness
from coordinates import CoordinateStore

# ─── EML Tree Constraint Layer ───────────────────────────────
# Optional: enforce EML tree structure on agent tool calls
# This converts JSON tool calls to EML trees and blocks anti-patterns

try:
    from eml_harness import EMLTreeBuilder, EMLTreeEvaluator, analyze_tree, detect_spiral
    from eml_evolution_engine import EMLNodeFactory, EMLEvolutionEngine
    _EML_AVAILABLE = True
except ImportError:
    _EML_AVAILABLE = False


# ─── Windows Cross-Platform: python3 → python monkey-patch ───
# On Windows, Python is installed as "python" not "python3".
# All subprocess.run calls that use "python3" get auto-translated.
if sys.platform == "win32":
    _original_subprocess_run = subprocess.run
    def _patched_run(*args, **kwargs):
        if args:
            if isinstance(args[0], list):
                args_list = list(args[0])
                for i, arg in enumerate(args_list):
                    if isinstance(arg, str) and arg.endswith("python3"):
                        args_list[i] = arg.replace("python3", "python")
                args = (args_list,) + args[1:]
            elif isinstance(args[0], str):
                cmd = args[0]
                cmd = cmd.replace("python3 ", "python ")
                if cmd.endswith("python3"):
                    cmd = cmd[:-7] + "python"
                args = (cmd,) + args[1:]
        return _original_subprocess_run(*args, **kwargs)
    subprocess.run = _patched_run

# ─── Pattern Detection & Recovery Guidance (EML v3) ──────────

class PatternDetector:
    """Detects failure patterns in tool call sequences and suggests recovery.
    
    EML-native design: With EML trees, the REFLECT step (verify) is self-contained — 
    one verify per edit is sufficient. The tree's record_edit/record_test leaves are 
    terminal. Detection focuses on structural deviations from the EML cycle, not 
    on blocking individual tools.
    """

    @staticmethod
    def detect_recent_pattern(tool_calls: List[Dict], window: int = 3) -> Optional[str]:
        """Check the last N tool calls for known failure patterns."""
        if len(tool_calls) < 2:
            return None

        recent = tool_calls[-window:]
        names = [tc["name"] for tc in recent]

        # Pattern: re-read same file (wasteful, EML EXplore is once per file)
        read_tools = {"read_file", "partial_read"}
        if len(recent) >= 2:
            last_file = recent[-1].get("args", {}).get("file", "")
            prev_file = recent[-2].get("args", {}).get("file", "")
            if last_file and last_file == prev_file and names[-1] in read_tools and names[-2] in read_tools:
                return "re_read"

        # Pattern: explore loop (grep -> read -> grep -> read) — stuck in EXplore
        if len(names) >= 4:
            explore_tools = {"targeted_grep", "read_file", "partial_read"}
            if all(n in explore_tools for n in names[-4:]):
                return "explore_loop"

        # Pattern: mcm_recall loop
        if len(names) >= 2 and all(n == "mcm_recall" for n in names[-2:]):
            return "recall_loop"

        return None

    @staticmethod
    def get_guidance(pattern: str, target_file: str = "") -> str:
        """Return a brief recovery guidance message for a detected pattern.
        
        EML-native: Guidance references the tree structure (EXlore → Edit → Verify → Record).
        The VERIFY step is a single run_command. After that, the tree completes at record_edit/record_test.
        """
        guidance_map = {
            "re_read": (
                "[EML] EML tree: EXplore → Edit → Verify → Record. "
                "You already read this file — EXplore is done. "
                "If you've edited, call run_command to Verify, then record_edit + record_test. "
                "If you haven't edited, call edit_file NOW."
            ),
            "explore_loop": (
                "[EML] EML tree: EXplore → Edit. "
                f"You've explored for 4+ turns. Call edit_file on {target_file} NOW. "
                "Then run_command to Verify. Then record_edit + record_test to complete the tree."
            ),
            "recall_loop": (
                "[EML] EML tree: compress → recall → Edit → Verify → Record. "
                f"You've recalled. Call edit_file on {target_file} NOW. "
                "Then run_command. Then record_edit + record_test."
            ),
        }
        return guidance_map.get(pattern, "")


# Global pattern detector instance
_pattern_detector = PatternDetector()


DATABASE_PATH = os.path.join(script_dir, "..", "data", "databases", "coordinates.db.local")

# ─── Reasoning Injection Config ──────────────────────────────
# Loads feature flags from behavior_primitives.json for experiment A/B testing

def load_reasoning_config(reasoning_mode: str = "off") -> dict:
    """Load reasoning injection config from behavior_primitives.json.
    
    reasoning_mode controls which layers are enabled:
    - "off": all layers disabled (baseline)
    - "nbl": Layer A only (NBL expansion)
    - "navigate": Layer B only (navigate response enrichment)
    - "session": Layer C only (session response enrichment)
    - "all": all layers enabled
    - "bc": Layers B+C (navigate + session)
    - "adaptive": decision-weighted reasoning — injects guidance proportional to
      accumulated PiN/decision density. More decisions = more useful guidance.
      Includes completion gate to prevent post-completion spiraling.
    - "file": read from behavior_primitives.json (production mode)
    """
    if reasoning_mode == "off":
        return {
            "global_enabled": False,
            "nbl_expansion": False,
            "navigate_response": False,
            "session_response": False,
            "anti_patterns": [],
        }
    
    # Load from behavior_primitives.json
    bp_path = os.path.join(script_dir, "mcm_protocol", "behavior_primitives.json")
    try:
        with open(bp_path, "r") as f:
            bp = json.load(f)
        reasoning = bp.get("reasoning", {})
        layers = reasoning.get("injection_layers", {})
        anti_patterns = reasoning.get("anti_patterns", [])
    except Exception:
        return {
            "global_enabled": False,
            "nbl_expansion": False,
            "navigate_response": False,
            "session_response": False,
            "anti_patterns": [],
        }
    
    if reasoning_mode == "file":
        # Use whatever is in the config file
        return {
            "global_enabled": reasoning.get("enabled", False),
            "nbl_expansion": layers.get("nbl_expansion", {}).get("enabled", False),
            "navigate_response": layers.get("navigate_response", {}).get("enabled", False),
            "session_response": layers.get("session_response", {}).get("enabled", False),
            "anti_patterns": anti_patterns,
            "rules_by_topology": layers.get("navigate_response", {}).get("rules_by_topology", {}),
            "rules_by_pheromone": layers.get("navigate_response", {}).get("rules_by_pheromone", {}),
            "rules_by_confidence": layers.get("session_response", {}).get("rules_by_confidence", {}),
            "rules_by_session_topology": layers.get("session_response", {}).get("rules_by_topology", {}),
            "rules_by_pins": layers.get("session_response", {}).get("rules_by_pins", {}),
        }
    
    # Adaptive mode: decision-weighted reasoning with completion gate
    if reasoning_mode == "adaptive":
        return {
            "global_enabled": True,
            "nbl_expansion": False,  # NBL caused spiraling — skip it
            "navigate_response": True,  # Navigate reasoning is most impactful
            "session_response": True,  # Session reasoning with completion gate
            "anti_patterns": anti_patterns,
            "adaptive_mode": True,  # Flag for adaptive injection
            "completion_gate": True,  # Prevent post-completion spiraling
            "history_aware": True,  # Inject short-term + long-term history
            "rules_by_topology": layers.get("navigate_response", {}).get("rules_by_topology", {}),
            "rules_by_pheromone": layers.get("navigate_response", {}).get("rules_by_pheromone", {}),
            "rules_by_confidence": layers.get("session_response", {}).get("rules_by_confidence", {}),
            "rules_by_session_topology": layers.get("session_response", {}).get("rules_by_topology", {}),
            "rules_by_pins": layers.get("session_response", {}).get("rules_by_pins", {}),
        }
    
    # Adaptive v2 mode: decision-surfacing + task-complexity + completion gate
    if reasoning_mode == "adaptive_v2":
        return {
            "global_enabled": True,
            "nbl_expansion": False,
            "navigate_response": True,
            "session_response": True,
            "anti_patterns": anti_patterns,
            "adaptive_mode": True,
            "completion_gate": True,
            "decision_surfacing": True,  # Surface specific PiN decisions, not just count
            "task_complexity_aware": True,  # Adjust guidance based on task complexity
            "history_aware": True,  # Inject short-term + long-term history
            "rules_by_topology": layers.get("navigate_response", {}).get("rules_by_topology", {}),
            "rules_by_pheromone": layers.get("navigate_response", {}).get("rules_by_pheromone", {}),
            "rules_by_confidence": layers.get("session_response", {}).get("rules_by_confidence", {}),
            "rules_by_session_topology": layers.get("session_response", {}).get("rules_by_topology", {}),
            "rules_by_pins": layers.get("session_response", {}).get("rules_by_pins", {}),
        }

    # Adaptive v3: combines best of "all" (coherent guidance) with adaptive_v2 (decision-surfacing + task-complexity)
    # Key insight: "all" was best on simple tasks (8 turns) because coherent combined guidance
    # prevents spiraling. adaptive_v2 was best on complex tasks because decision-surfacing reduces
    # re-verification. v3 uses both: coherent guidance for simple tasks, decision-surfacing for complex.
    if reasoning_mode == "adaptive_v3":
        return {
            "global_enabled": True,
            "nbl_expansion": False,  # NBL still causes spiraling
            "navigate_response": True,
            "session_response": True,
            "anti_patterns": anti_patterns,
            "adaptive_mode": True,
            "completion_gate": True,
            "decision_surfacing": True,
            "task_complexity_aware": True,
            "coherent_guidance": True,  # Use coherent combined guidance for simple tasks (like "all")
            "history_aware": True,  # Inject short-term + long-term history
            "rules_by_topology": layers.get("navigate_response", {}).get("rules_by_topology", {}),
            "rules_by_pheromone": layers.get("navigate_response", {}).get("rules_by_pheromone", {}),
            "rules_by_confidence": layers.get("session_response", {}).get("rules_by_confidence", {}),
            "rules_by_session_topology": layers.get("session_response", {}).get("rules_by_topology", {}),
            "rules_by_pins": layers.get("session_response", {}).get("rules_by_pins", {}),
        }

    # Dual-mode reasoning: starts simple, switches to complex when escalation detected
    # Key insight from experiments:
    #   - "off" is best for simple tasks (8 turns, 22K tokens) — no reasoning overhead
    #   - "adaptive" is best for complex tasks (10 turns, 33K tokens) — minimal guidance
    #   - The agent should dynamically switch between these based on what it encounters
    # Escalation signals: file size, edit count, backward compat keywords, refactor keywords
    # History-aware: injects short-term (session actions) and long-term (PiN decisions) context
    if reasoning_mode == "dual_mode":
        return {
            "global_enabled": True,
            "nbl_expansion": False,
            "navigate_response": True,
            "session_response": True,
            "anti_patterns": anti_patterns,
            "adaptive_mode": True,
            "completion_gate": True,
            "dual_mode": True,  # Flag for dual-mode switching
            "current_mode": "simple",  # Start in simple mode
            "escalation_detected": False,
            "history_aware": True,  # Inject short-term + long-term history
            # Simple mode config: minimal guidance, trust the model
            "simple_config": {
                "navigate_guidance": "minimal",  # Just topology + completion gate
                "session_guidance": "minimal",  # Just completion gate
                "decision_surfacing": False,
            },
            # Complex mode config: adaptive guidance with decision-surfacing
            "complex_config": {
                "navigate_guidance": "adaptive",  # PiN-density-aware + decision-surfacing
                "session_guidance": "adaptive",  # Confidence-proportional + decision-surfacing
                "decision_surfacing": True,
            },
            "rules_by_topology": layers.get("navigate_response", {}).get("rules_by_topology", {}),
            "rules_by_pheromone": layers.get("navigate_response", {}).get("rules_by_pheromone", {}),
            "rules_by_confidence": layers.get("session_response", {}).get("rules_by_confidence", {}),
            "rules_by_session_topology": layers.get("session_response", {}).get("rules_by_topology", {}),
            "rules_by_pins": layers.get("session_response", {}).get("rules_by_pins", {}),
        }

    # Quality mode: smart mode + task reasoning for complex tasks
    # Key insight from experiments: workflow reasoning (navigate, session) helps
    # navigation efficiency but does NOT improve code quality. Task reasoning
    # injects task-specific guidance (decomposition, backward compat, verification
    # checklist, current signature) that helps the model write correct code.
    if reasoning_mode == "quality":
        return {
            "global_enabled": True,
            "nbl_expansion": False,
            "navigate_response": True,
            "session_response": True,
            "anti_patterns": anti_patterns,
            "adaptive_mode": True,
            "completion_gate": True,
            "smart_mode": True,
            "task_reasoning": True,  # NEW: inject task-specific guidance for complex tasks
            "history_aware": True,
            # Simple task config: minimal guidance, trust the model
            "simple_config": {
                "navigate_guidance": "minimal",
                "session_guidance": "minimal",
                "decision_surfacing": False,
            },
            # Complex task config: adaptive guidance + task reasoning
            "complex_config": {
                "navigate_guidance": "adaptive",
                "session_guidance": "adaptive",
                "decision_surfacing": True,
            },
            "rules_by_topology": layers.get("navigate_response", {}).get("rules_by_topology", {}),
            "rules_by_pheromone": layers.get("navigate_response", {}).get("rules_by_pheromone", {}),
            "rules_by_confidence": layers.get("session_response", {}).get("rules_by_confidence", {}),
            "rules_by_session_topology": layers.get("session_response", {}).get("rules_by_topology", {}),
            "rules_by_pins": layers.get("session_response", {}).get("rules_by_pins", {}),
        }

    # Smart+Events mode: smart mode + coordinate event reasoning (Layer E)
    # Key insight: PiNs are markers (recall). Coordinate events are the story (reasoning).
    # The story lets the agent predict the optimal path forward — not just "you've been here"
    # but "here's what you did and what happened." This should reduce re-verification
    # and re-reading because the agent can see its exact decision trail.
    if reasoning_mode == "smart_events":
        return {
            "global_enabled": True,
            "nbl_expansion": False,
            "navigate_response": True,
            "session_response": True,
            "anti_patterns": anti_patterns,
            "adaptive_mode": True,
            "completion_gate": True,
            "smart_mode": True,
            "event_reasoning": True,  # NEW: inject coordinate event trail
            "history_aware": True,
            # Simple task config: minimal guidance + event trail
            "simple_config": {
                "navigate_guidance": "minimal",
                "session_guidance": "minimal",
                "decision_surfacing": False,
            },
            # Complex task config: adaptive guidance + event trail
            "complex_config": {
                "navigate_guidance": "adaptive",
                "session_guidance": "adaptive",
                "decision_surfacing": True,
            },
            "rules_by_topology": layers.get("navigate_response", {}).get("rules_by_topology", {}),
            "rules_by_pheromone": layers.get("navigate_response", {}).get("rules_by_pheromone", {}),
            "rules_by_confidence": layers.get("session_response", {}).get("rules_by_confidence", {}),
            "rules_by_session_topology": layers.get("session_response", {}).get("rules_by_topology", {}),
            "rules_by_pins": layers.get("session_response", {}).get("rules_by_pins", {}),
        }

    # Smart mode: uses dual_mode for simple tasks, "all" for complex tasks
    # Key insight from experiments:
    #   - dual_mode is best for simple tasks (9 turns, 27K tokens) — history awareness prevents spiraling
    #   - "all" is best for complex tasks (12 turns, 53K tokens) — coherent combined guidance
    #   - Smart mode picks the right config based on task complexity
    if reasoning_mode == "smart":
        return {
            "global_enabled": True,
            "nbl_expansion": False,  # NBL caused spiraling — skip it
            "navigate_response": True,
            "session_response": True,
            "anti_patterns": anti_patterns,
            "adaptive_mode": True,
            "completion_gate": True,
            "smart_mode": True,  # Flag for smart mode
            "history_aware": True,  # Always inject short-term + long-term history
            # Simple task config: minimal guidance, trust the model (like dual_mode simple)
            "simple_config": {
                "navigate_guidance": "minimal",
                "session_guidance": "minimal",
                "decision_surfacing": False,
            },
            # Complex task config: coherent combined guidance (like "all")
            "complex_config": {
                "navigate_guidance": "adaptive",
                "session_guidance": "adaptive",
                "decision_surfacing": True,
            },
            "rules_by_topology": layers.get("navigate_response", {}).get("rules_by_topology", {}),
            "rules_by_pheromone": layers.get("navigate_response", {}).get("rules_by_pheromone", {}),
            "rules_by_confidence": layers.get("session_response", {}).get("rules_by_confidence", {}),
            "rules_by_session_topology": layers.get("session_response", {}).get("rules_by_topology", {}),
            "rules_by_pins": layers.get("session_response", {}).get("rules_by_pins", {}),
        }

    # Override specific layers based on mode
    config = {
        "global_enabled": True,
        "nbl_expansion": reasoning_mode in ("nbl", "all"),
        "navigate_response": reasoning_mode in ("navigate", "bc", "all"),
        "session_response": reasoning_mode in ("session", "bc", "all"),
        "anti_patterns": anti_patterns,
        "history_aware": reasoning_mode == "all",  # History-aware for "all" mode
        "rules_by_topology": layers.get("navigate_response", {}).get("rules_by_topology", {}),
        "rules_by_pheromone": layers.get("navigate_response", {}).get("rules_by_pheromone", {}),
        "rules_by_confidence": layers.get("session_response", {}).get("rules_by_confidence", {}),
        "rules_by_session_topology": layers.get("session_response", {}).get("rules_by_topology", {}),
        "rules_by_pins": layers.get("session_response", {}).get("rules_by_pins", {}),
    }
    return config


def detect_task_complexity(task_prompt: str) -> str:
    """Detect task complexity from the task description.
    
    Returns: "simple", "medium", or "complex"
    
    Simple tasks: add a function/method, straightforward additions
    Complex tasks: refactor, change signature, improve, restructure
    Medium tasks: everything else
    """
    prompt_lower = task_prompt.lower()
    
    # Complex indicators — these require understanding existing code and making
    # non-trivial changes that affect multiple parts of the file
    complex_indicators = [
        "refactor", "restructure", "change signature", "change the signature",
        "improve", "rewrite", "replace", "modify", "convert",
        "add sorting", "add sort", "backward compatibility", "keep backward",
        "update the function signature", "change it to return",
    ]
    
    # Simple indicators — these are straightforward additions with clear placement
    simple_indicators = [
        "add a ", "add an ", "create a ", "create an ", "implement a ",
        "write a ", "write an ", "place it after",
    ]
    
    for indicator in complex_indicators:
        if indicator in prompt_lower:
            return "complex"
    
    for indicator in simple_indicators:
        if indicator in prompt_lower:
            return "simple"
    
    return "medium"


def detect_escalation(tool_calls: List[Dict], task_prompt: str, target_file: str = "") -> bool:
    """Detect if a simple task has escalated to complex during execution.
    
    Escalation signals:
    1. Multiple edit_file calls on the same file (refactoring, not adding)
    2. File is large (>500 lines) — more context to manage
    3. Task prompt contains backward compatibility keywords
    4. Agent re-reads the file (confusion signal)
    5. Agent calls pin_search for existing decisions (stale PiN confusion)
    
    Returns True if the task has escalated from simple to complex.
    """
    prompt_lower = task_prompt.lower()
    
    # Signal 1: Multiple edits to the same file
    edit_count = sum(1 for tc in tool_calls if tc.get("name") in ("edit_file", "write_file"))
    if edit_count >= 2:
        return True
    
    # Signal 2: Backward compatibility keywords in task
    backward_keywords = ["backward", "compatibility", "keep existing", "maintain existing", "don't break"]
    if any(kw in prompt_lower for kw in backward_keywords):
        return True
    
    # Signal 3: File re-reads (confusion signal)
    read_counts = {}
    for tc in tool_calls:
        if tc.get("name") == "read_file":
            file_path = tc.get("args", {}).get("file", "")
            read_counts[file_path] = read_counts.get(file_path, 0) + 1
    if any(count >= 2 for count in read_counts.values()):
        return True
    
    # Signal 4: Large file check
    if target_file:
        full_path = os.path.join(script_dir, "..", target_file)
        try:
            with open(full_path, "r") as f:
                line_count = len(f.readlines())
            if line_count > 500:
                return True
        except Exception:
            pass
    
    return False


def build_task_reasoning(task_id: str, config: dict) -> str:
    """Build task-specific reasoning for complex tasks (Layer D).
    
    Unlike workflow reasoning (navigate, session) which helps the agent navigate
    the system efficiently, task reasoning helps the agent understand WHAT to
    implement. This is critical for complex refactors where the model needs:
    
    1. Task decomposition — what exactly needs to change, in steps
    2. Backward compatibility reminder — keep old calls working
    3. Verification checklist — what to test after the edit
    4. Current signature extraction — show the exact current function signature
    
    This layer is only injected for complex tasks (refactors, signature changes).
    """
    if not config.get("task_reasoning", False):
        return ""
    
    task = TASKS.get(task_id, {})
    task_prompt = task.get("prompt", "")
    target_file = task.get("target_file", "")
    task_complexity = config.get("task_complexity", "medium")
    
    # Only inject task reasoning for complex tasks
    if task_complexity != "complex":
        return ""
    
    lines = []
    lines.append("📋 TASK ANALYSIS:")
    
    # Extract what kind of change is needed
    prompt_lower = task_prompt.lower()
    
    # Detect refactor type and provide specific guidance
    if "refactor" in prompt_lower and "signature" in prompt_lower:
        lines.append("→ This is a SIGNATURE REFACTOR. Critical steps:")
        lines.append("  1. Read the CURRENT function signature exactly as it exists")
        lines.append("  2. Identify ALL call sites that use the old signature")
        lines.append("  3. Add new parameters with DEFAULT VALUES to maintain backward compatibility")
        lines.append("  4. Implement the new logic (sorting, filtering, etc.)")
        lines.append("  5. Verify: call the function BOTH ways — old signature AND new signature")
        lines.append("")
        lines.append("⚠️ BACKWARD COMPATIBILITY: The old signature MUST still work. Use default parameter values.")
        lines.append("   Example: def foo(x, y, new_param=None) — NOT def foo(x, y, new_param)")
    
    elif "refactor" in prompt_lower:
        lines.append("→ This is a REFACTOR. Critical steps:")
        lines.append("  1. Read the current implementation carefully")
        lines.append("  2. Identify what needs to change vs what must stay the same")
        lines.append("  3. Make targeted edits — don't rewrite the whole function")
        lines.append("  4. Verify the refactored code still passes existing tests")
    
    elif "add" in prompt_lower and ("method" in prompt_lower or "function" in prompt_lower):
        lines.append("→ This is an ADDITION. Steps:")
        lines.append("  1. Find the exact location to add (after which method/function)")
        lines.append("  2. Match the existing code style and patterns")
        lines.append("  3. Add the new method/function")
        lines.append("  4. Verify it works with a test call")
    
    # Extract current function signature from target file for complex tasks
    if target_file and "signature" in prompt_lower:
        full_path = os.path.join(script_dir, "..", target_file)
        try:
            with open(full_path, "r") as f:
                file_content = f.read()
            
            # Find the function/method that needs refactoring
            # Look for the method name mentioned in the task
            import re
            # Extract method name from task prompt
            method_match = re.search(r'`(\w+)\s*\(', task_prompt)
            if method_match:
                method_name = method_match.group(1)
                # Find the current signature
                sig_pattern = rf'(def {method_name}\s*\([^)]*\)[^:]*:)'
                sig_match = re.search(sig_pattern, file_content)
                if sig_match:
                    current_sig = sig_match.group(1).strip()
                    lines.append("")
                    lines.append(f"📌 CURRENT SIGNATURE: {current_sig}")
                    lines.append("→ You need to CHANGE this signature. Keep the existing parameters, add new ones with defaults.")
        except Exception:
            pass
    
    # Add verification checklist for complex tasks
    lines.append("")
    lines.append("✅ VERIFICATION CHECKLIST:")
    if "backward" in prompt_lower or "compat" in prompt_lower:
        lines.append("  □ Old signature still works (no required params added)")
        lines.append("  □ New parameters have default values")
        lines.append("  □ New functionality works correctly")
    else:
        lines.append("  □ Syntax check passes (python3 -c 'import ...')")
        lines.append("  □ Function works as specified")
    
    reasoning = "\n".join(lines)
    return f"\n\n{reasoning}"


def build_pheromone_routing(task_id: str) -> str:
    """Build pheromone routing guidance from DB experiment history.
    
    Queries the coordinate DB for successful runs on the same task,
    finds the most efficient path (fewest tokens), and builds an
    EML tree representation of that path for informational context.
    
    This is NON-BLOCKING guidance. The agent can follow it or ignore it.
    """
    try:
        store = CoordinateStore(DATABASE_PATH)
        runs = store.get_experiment_runs(task_id=task_id, completed_only=True, limit=5)
        if not runs:
            return ""
        
        # Find the most efficient successful run (fewest tokens)
        best_run = min(runs, key=lambda r: r.get("input_tokens", 999999))
        tool_calls = json.loads(best_run.get("tool_calls", "[]"))
        
        if not tool_calls:
            return ""
        
        # Build EML tree from the tool sequence
        # Use the mcm_eml_bridge if available
        tree_str = ""
        if _EML_AVAILABLE:
            try:
                from mcm_eml_bridge import MCMtoEMLConverter
                converter = MCMtoEMLConverter()
                eml_tree = converter.convert_sequence(tool_calls)
                if eml_tree:
                    tree_str = f"\nEML Tree: {eml_tree.to_json()}"
            except Exception:
                pass
        
        # Build human-readable path summary (filter read_file — navigate provides DB context)
        path_tools = [tc.get("name", "?") for tc in tool_calls if tc.get("name") != "read_file"]
        path_summary = " → ".join(path_tools)
        
        tokens = best_run.get("input_tokens", 0)
        turns = best_run.get("turns", 0)
        
        return (
            f"\n\n🧭 PHEROMONE ROUTING (from {len(runs)} successful runs):\n"
            f"Most efficient path: {path_summary}\n"
            f"Tokens: {tokens}, Turns: {turns}{tree_str}"
        )
    except Exception:
        return ""


def _load_pheromone_path(task_id: str) -> List[str]:
    """Query best successful run for task_id, return tool name sequence for turn-by-turn guidance.
    
    Returns [] if no historical data exists — pheromone gracefully degrades to silent.
    Filters out read_file from the path since navigate() provides file context via DB.
    """
    try:
        store = CoordinateStore(DATABASE_PATH)
        runs = store.get_experiment_runs(task_id=task_id, completed_only=True, limit=10)
        if not runs:
            return []
        best = min(runs, key=lambda r: r.get("input_tokens", 999999))
        tool_calls = json.loads(best.get("tool_calls", "[]"))
        path = [tc.get("name", "") for tc in tool_calls]
        # Filter read_file — navigate() provides file context from DB
        return [t for t in path if t != "read_file"]
    except Exception:
        return []


def build_event_reasoning(file_path: str, config: dict) -> str:
    """Build reasoning from coordinate events (Layer E: Event Reasoning).
    
    Unlike PiN-density reasoning which says "you have 7 decisions about this file",
    event reasoning surfaces the ACTUAL DECISION TRAIL — what was done, in what order,
    and what the outcomes were. This gives the agent a reasoning chain, not just a count.
    
    Thread-aware: Events from the current session are marked as current.
    Events from previous sessions are marked as "previous session" so the agent
    knows they're historical context, not current work. This prevents the agent
    from confusing stale PiNs with current state.
    
    Key insight: PiNs are markers (recall). Coordinate events are the story (reasoning).
    The story lets the agent predict the optimal path forward.
    """
    if not config.get("event_reasoning", False):
        return ""
    
    try:
        store = CoordinateStore(DATABASE_PATH)
        # Get recent code events for this file
        events = store.get_file_history(file_path, limit=8)
        if not events:
            return ""
        
        # Get current session number to distinguish current vs previous events
        current_session = store.get_session_count()
        
        # Build a concise decision trail with session context
        trail_lines = []
        for evt in reversed(events):  # Chronological order (oldest first)
            event_type = evt.get("event_type", "unknown")
            description = evt.get("description", "")
            outcome = evt.get("outcome", "")
            evt_session = evt.get("session_number", 0)
            
            # Map event types to short action verbs
            action_map = {
                "file_edit": "edited",
                "file_create": "created",
                "test_run": "tested",
                "note": "noted",
                "git_commit": "committed",
            }
            action = action_map.get(event_type, event_type)
            
            # Build outcome suffix
            outcome_suffix = ""
            if outcome == "pass":
                outcome_suffix = " ✅"
            elif outcome == "fail":
                outcome_suffix = " ❌"
            
            # Mark events from previous sessions as stale context
            is_current = evt_session >= current_session or evt_session == 0
            session_label = "" if is_current else " [previous session]"
            
            # Truncate description for readability
            if len(description) > 60:
                description = description[:57] + "..."
            
            trail_lines.append(f"  → {action}: {description}{outcome_suffix}{session_label}")
        
        if not trail_lines:
            return ""
        
        # Build the reasoning block
        lines = []
        lines.append(f"📂 DECISION TRAIL for {os.path.basename(file_path)}:")
        lines.extend(trail_lines)
        
        # Add guidance based on the trail
        edit_count = sum(1 for e in events if e.get("event_type") == "file_edit")
        test_count = sum(1 for e in events if e.get("event_type") == "test_run")
        fail_count = sum(1 for e in events if e.get("outcome") == "fail")
        prev_session_edits = sum(1 for e in events if e.get("event_type") == "file_edit" and e.get("session_number", 0) < current_session and e.get("session_number", 0) > 0)
        
        if fail_count > 0:
            lines.append(f"⚠️ {fail_count} past failure(s) on this file — the bug may be related to these failures. Focus on fixing what failed.")
        elif edit_count >= 3 and test_count >= 1:
            lines.append(f"✓ {edit_count} edits, {test_count} test(s) — this file is well-established. Trust your knowledge, edit directly.")
        elif edit_count >= 2:
            lines.append(f"✓ {edit_count} prior edits — you know this file. Read once, edit, verify.")
        
        # Warn about stale context from previous sessions
        if prev_session_edits > 0:
            lines.append(f"ℹ️ {prev_session_edits} edit(s) from previous sessions — the file may have changed since. Verify current state before editing.")
        
        reasoning = "\n".join(lines)
        return f"\n\n{reasoning}"
    
    except Exception:
        return ""


def build_navigate_reasoning(file_path: str, config: dict) -> str:
    """Build reasoning section for navigate() response (Layer B).
    
    In adaptive mode, injects guidance proportional to accumulated PiN density:
    - Many decision PiNs for this file → "Trust your decisions, don't re-verify"
    - Few PiNs → minimal guidance (don't add overhead)
    - Always includes completion gate to prevent post-completion spiraling
    """
    if not config.get("navigate_response", False):
        return ""
    
    rules_by_topology = config.get("rules_by_topology", {})
    rules_by_pheromone = config.get("rules_by_pheromone", {})
    adaptive_mode = config.get("adaptive_mode", False)
    completion_gate = config.get("completion_gate", False)
    dual_mode = config.get("dual_mode", False)
    
    # Dual-mode or smart-mode: select simple or complex config based on current_mode
    smart_mode = config.get("smart_mode", False)
    if dual_mode or smart_mode:
        current_mode = config.get("current_mode", "simple")
        if current_mode == "simple":
            # Simple mode: minimal guidance, trust the model
            mode_config = config.get("simple_config", {})
        else:
            # Complex mode: adaptive guidance with decision-surfacing
            mode_config = config.get("complex_config", {})
        # Merge mode-specific settings into config for downstream logic
        config = dict(config)  # Copy to avoid mutation
        config["decision_surfacing"] = mode_config.get("decision_surfacing", False)
        config["navigate_guidance_style"] = mode_config.get("navigate_guidance", "minimal")
        config["session_guidance_style"] = mode_config.get("session_guidance", "minimal")
        adaptive_mode = True  # Dual-mode/smart-mode always uses adaptive logic
    
    # Get file topology and PiN density from coordinate database
    primitive = "UNKNOWN"
    pin_count = 0
    decision_count = 0
    try:
        store = CoordinateStore(DATABASE_PATH)
        fn = store.get_file_node(file_path)
        if fn:
            primitive = store.classify_topology_primitive(file_path).upper()
        # Count PiNs related to this file for decision-weighted reasoning
        pin_results = store.search_pins(file_path, limit=10)
        pin_count = len(pin_results) if pin_results else 0
        decision_count = sum(1 for p in (pin_results or []) if p.get("pin_type") == "decision")
    except Exception:
        pin_results = []
        pin_count = 0
        decision_count = 0
    
    lines = []
    
    # Adaptive mode: decision-weighted reasoning with decision-surfacing
    if adaptive_mode:
        # Dual-mode simple: minimal guidance, trust the model
        navigate_style = config.get("navigate_guidance_style", "adaptive")
        if navigate_style == "minimal":
            # Simple mode: just topology + completion gate, no decision-surfacing
            lines.append(f"[{primitive}] Read once, edit, verify, record. Trust your knowledge.")
        # Extract specific decision titles for decision-surfacing
        # Thread-aware: mark PiNs from previous sessions as stale context
        try:
            current_session = store.get_session_count()
        except Exception:
            current_session = 0
        
        # Get current session start time to distinguish current vs previous PiNs
        try:
            active_session = store.get_active_session()
            session_start_time = active_session.get("started_at", time.time()) if active_session else time.time()
        except Exception:
            session_start_time = time.time()
        
        decision_titles = []
        stale_decision_count = 0
        for p in (pin_results or []):
            if p.get("pin_type") == "decision" and p.get("title"):
                title = p["title"]
                # Truncate long titles for readability
                if len(title) > 80:
                    title = title[:77] + "..."
                # Check if this PiN is from a previous session (stale)
                # PiNs created before the current session started are from previous sessions
                pin_created = p.get("created_at", 0)
                if pin_created > 0 and pin_created < session_start_time:
                    stale_decision_count += 1
                    title = f"{title} [prev session]"
                decision_titles.append(title)
        
        # Get task complexity for context-aware guidance
        task_complexity = config.get("task_complexity", "medium")
        decision_surfacing = config.get("decision_surfacing", False)
        coherent_guidance = config.get("coherent_guidance", False)
        
        # Coherent guidance mode (adaptive_v3): for simple tasks, use concise
        # combined guidance like "all" config (which got 8 turns on Task S)
        if navigate_style == "minimal":
            pass  # Already added minimal guidance above
        elif coherent_guidance and task_complexity == "simple" and decision_count < 3:
            # Simple task, few decisions → concise coherent guidance (like "all")
            lines.append(f"[{primitive}] Read the file once, make the edit, verify with run_command, then record_edit + record_test. Done.")
        elif decision_count >= 5 and decision_titles and decision_surfacing:
            # High decision density — surface specific decisions so agent trusts them
            titles_str = "; ".join(decision_titles[:5])
            if task_complexity == "complex":
                lines.append(f"[{primitive}] You have {decision_count} past decisions about this file: [{titles_str}]. Complex refactor — trust these decisions and proceed with edit. Do NOT re-verify what you already know.")
            else:
                lines.append(f"[{primitive}] You have {decision_count} past decisions about this file: [{titles_str}]. Trust your knowledge — proceed directly to edit without re-reading.")
            # Warn about stale decisions from previous sessions
            if stale_decision_count > 0:
                lines.append(f"ℹ️ {stale_decision_count} of these decisions are from previous sessions — verify current file state before relying on them.")
        elif decision_count >= 5:
            # High decision density but no specific titles available
            if task_complexity == "complex":
                lines.append(f"[{primitive}] You have {decision_count} decisions about this file. Complex refactor — trust your accumulated knowledge and proceed with edit. Do NOT re-verify.")
            else:
                lines.append(f"[{primitive}] You have {decision_count} decisions about this file. Trust your knowledge — proceed with edit without re-reading.")
        elif decision_count >= 2:
            if decision_titles and decision_surfacing:
                titles_str = "; ".join(decision_titles[:3])
                lines.append(f"[{primitive}] You have {decision_count} decisions about this file ({titles_str}). Read once carefully, then edit.")
            else:
                lines.append(f"[{primitive}] You have {decision_count} decisions about this file. Read once carefully, then edit.")
        elif primitive in ("CORE", "EXPLORATION"):
            lines.append(f"[{primitive}] You've edited this file before. Trust your edits — proceed with edit.")
        elif primitive == "EVOLUTION":
            lines.append(f"[{primitive}] This file is being refactored (confidence falling). Be careful — verify changes thoroughly.")
        else:
            # Low PiN density → minimal guidance, don't add overhead
            lines.append(f"[{primitive}] First interaction with this file. Navigate, then read once, then edit.")
    else:
        # Standard mode: topology-based rules
        topo_rule = rules_by_topology.get(primitive, rules_by_topology.get("UNKNOWN", ""))
        if topo_rule:
            lines.append(f"[{primitive}] {topo_rule}")
    
    # Pheromone-based rule (simplified for experiments)
    if not adaptive_mode:
        lines.append(rules_by_pheromone.get("no_route", ""))
    
    # Gradient warning rule — more prominent for complex tasks
    task_complexity = config.get("task_complexity", "medium")
    if task_complexity == "complex":
        lines.append("⚠️ GRADIENT WARNINGS: If present, these mark known pitfalls from past sessions on this file. Heed them — they represent hard-won knowledge about what went wrong before.")
    else:
        lines.append("IF gradient_warnings present → heed them. They mark known pitfalls from past sessions.")
    
    # Completion gate: prevent post-completion spiraling
    if completion_gate:
        lines.append("COMPLETION GATE: If you have called record_edit() AND record_test() for this file, the task is DONE. Do NOT re-verify, re-read, or call get_session/mcm_compress after completion.")
    
    reasoning_lines = [l for l in lines if l]
    if reasoning_lines:
        return "\n\n🧠 NAVIGATE REASONING:\n→ " + "\n→ ".join(reasoning_lines)
    return ""


def build_session_reasoning(config: dict) -> str:
    """Build reasoning section for get_session() response (Layer C).
    
    In adaptive mode, injects lighter guidance when confidence is high
    and includes completion gate to prevent post-completion spiraling.
    """
    if not config.get("session_response", False):
        return ""
    
    rules_by_confidence = config.get("rules_by_confidence", {})
    rules_by_session_topology = config.get("rules_by_session_topology", {})
    rules_by_pins = config.get("rules_by_pins", {})
    anti_patterns = config.get("anti_patterns", [])
    adaptive_mode = config.get("adaptive_mode", False)
    completion_gate = config.get("completion_gate", False)
    dual_mode = config.get("dual_mode", False)
    
    # Dual-mode or smart-mode: select simple or complex config based on current_mode
    smart_mode = config.get("smart_mode", False)
    if dual_mode or smart_mode:
        current_mode = config.get("current_mode", "simple")
        if current_mode == "simple":
            mode_config = config.get("simple_config", {})
        else:
            mode_config = config.get("complex_config", {})
        config = dict(config)  # Copy to avoid mutation
        config["decision_surfacing"] = mode_config.get("decision_surfacing", False)
        config["session_guidance_style"] = mode_config.get("session_guidance", "minimal")
        adaptive_mode = True
    
    # Get current state from coordinate database
    try:
        store = CoordinateStore(DATABASE_PATH)
        state = store.get_semantic_header()
        topo = state.get("topology", {})
        conf = state.get("confidence", {})
        total_files = max(sum(topo.values()), 1)
        core_count = topo.get("core", 0)
        exploration_count = topo.get("exploration", 0)
        system_conf = conf.get("system", 0.1)
        pin_decision_count = state.get("pins", {}).get("decision", 0)
        active_warnings = state.get("active_warnings", [])
    except Exception:
        return ""
    
    lines = []
    
    if adaptive_mode:
        # Get task complexity for context-aware guidance
        task_complexity = config.get("task_complexity", "medium")
        decision_surfacing = config.get("decision_surfacing", False)
        coherent_guidance = config.get("coherent_guidance", False)
        session_style = config.get("session_guidance_style", "adaptive")
        
        # Dual-mode simple: minimal session guidance
        if session_style == "minimal":
            lines.append(f"Session active. {pin_decision_count} decisions recorded. Complete your task and record results.")
        # Coherent guidance mode (adaptive_v3): for simple tasks, use minimal session guidance
        if coherent_guidance and task_complexity == "simple" and pin_decision_count < 5:
            # Simple task, few decisions → minimal session guidance (like "all" config)
            lines.append(f"Session active. {pin_decision_count} decisions recorded. Complete your task and record results.")
        elif decision_surfacing and pin_decision_count > 5:
            try:
                store2 = CoordinateStore(DATABASE_PATH)
                all_pins = store2.search_pins("", limit=20)
                decision_details = []
                for p in (all_pins or []):
                    if p.get("pin_type") == "decision" and p.get("title"):
                        decision_details.append(p["title"][:60])
                if decision_details:
                    top_decisions = decision_details[:5]
                    lines.append(f"Key past decisions: {'; '.join(top_decisions)}")
            except Exception:
                pass
        
        # Adaptive session reasoning: proportional to confidence, decision density, and task complexity
        # High confidence + many decisions → minimal guidance (trust the agent)
        # Low confidence + few decisions → more guidance (help the agent)
        if system_conf > 0.5 and pin_decision_count > 10:
            # High confidence, rich history → just the completion gate
            lines.append(f"High confidence ({system_conf:.0%}) with {pin_decision_count} past decisions. Trust your knowledge.")
        elif system_conf > 0.3:
            if task_complexity == "complex":
                lines.append(f"Moderate confidence ({system_conf:.0%}), complex task. Verify changes carefully, but trust your {pin_decision_count} past decisions — don't re-explore.")
            else:
                lines.append(f"Moderate confidence ({system_conf:.0%}). Verify changes before recording.")
        else:
            if task_complexity == "complex":
                lines.append(f"Low confidence ({system_conf:.0%}), complex task. Search PiNs for past decisions before making new ones. Focus on the specific change needed — don't over-explore.")
            else:
                lines.append(f"Low confidence ({system_conf:.0%}). Search PiNs for past decisions before making new ones. Verify everything.")
        
        # Topology-aware guidance (lighter than standard)
        core_pct = core_count / total_files
        if core_pct > 0.5:
            lines.append(f"Core files: {core_count}/{total_files}. Strong home base — trust edits on core files.")
        elif exploration_count > core_count:
            lines.append(f"Still exploring ({exploration_count} files). Don't re-explore files you've already touched.")
    else:
        # Standard session reasoning
        if system_conf > 0.5:
            lines.append(rules_by_confidence.get("high", ""))
        elif system_conf >= 0.3:
            lines.append(rules_by_confidence.get("medium", ""))
        else:
            lines.append(rules_by_confidence.get("low", ""))
        
        core_pct = core_count / total_files
        exploration_pct = exploration_count / total_files
        if core_pct > 0.5:
            lines.append(rules_by_session_topology.get("core_dominant", ""))
        elif exploration_pct > 0.5:
            lines.append(rules_by_session_topology.get("exploration_dominant", ""))
        else:
            lines.append(rules_by_session_topology.get("unknown_dominant", ""))
        
        if pin_decision_count > 10:
            lines.append(rules_by_pins.get("many_decisions", ""))
        elif pin_decision_count < 5:
            lines.append(rules_by_pins.get("few_decisions", ""))
        if len(active_warnings) > 0:
            lines.append(rules_by_pins.get("recent_warnings", ""))
    
    # History-aware reasoning: inject short-term and long-term history context
    # This lets the agent see what it has already done and what decisions it's made before
    history_aware = config.get("history_aware", False)
    if history_aware:
        # Short-term history: what the agent has done in this session
        short_term = config.get("short_term_history", [])
        if short_term:
            # Summarize the last few actions
            recent_actions = short_term[-5:]
            action_summary = []
            for action in recent_actions:
                tool = action.get("name", "")
                if tool == "navigate":
                    action_summary.append(f"navigated to {action.get('args', {}).get('file', '?')}")
                elif tool == "read_file":
                    action_summary.append(f"read {action.get('args', {}).get('file', '?')}")
                elif tool == "edit_file":
                    action_summary.append(f"edited {action.get('args', {}).get('file', '?')}")
                elif tool == "write_file":
                    action_summary.append(f"wrote {action.get('args', {}).get('file', '?')}")
                elif tool == "run_command":
                    action_summary.append(f"verified with command")
                elif tool == "record_edit":
                    action_summary.append(f"recorded edit")
                elif tool == "record_test":
                    action_summary.append(f"recorded test")
                elif tool == "pin_add":
                    action_summary.append(f"saved PiN")
                elif tool == "mcm_compress":
                    action_summary.append(f"compressed context")
                elif tool == "mcm_recall":
                    action_summary.append(f"recalled knowledge")
            if action_summary:
                lines.append(f"SESSION HISTORY: {' → '.join(action_summary)}")
        
        # Long-term history: accumulated decisions from PiNs
        if pin_decision_count > 3:
            lines.append(f"LONG-TERM MEMORY: {pin_decision_count} past decisions recorded. You have context from previous sessions — trust it.")
        
        # Chain context: thread continuity
        chain_data = config.get("chain_data", {})
        if chain_data:
            thread_id = chain_data.get("thread_id", "")
            recent_entries = chain_data.get("recent_entries", [])
            if thread_id and recent_entries:
                lines.append(f"THREAD: {thread_id} — {len(recent_entries)} prior actions in this thread. Use this continuity to avoid re-doing work.")

    # Anti-patterns (always include)
    if anti_patterns:
        lines.append("")
        lines.append("AVOID:")
        for ap in anti_patterns:
            lines.append(f"- {ap}")
    
    # Completion gate: prevent post-completion spiraling (stronger for simple tasks)
    if completion_gate:
        task_complexity = config.get("task_complexity", "medium")
        if task_complexity == "simple":
            lines.append("")
            lines.append("COMPLETION GATE: If record_edit() AND record_test() are done, the task is COMPLETE. Do NOT call get_session, mcm_compress, pin_search, or re-verify after completion. STOP immediately.")
        elif task_complexity == "complex":
            lines.append("")
            lines.append("COMPLETION GATE: If record_edit() AND record_test() are done, the task is COMPLETE. Do NOT call get_session, mcm_compress, or re-verify after completion. If you need to verify, use run_command ONCE — do NOT re-read the file.")
        else:
            lines.append("")
            lines.append("COMPLETION GATE: If record_edit() AND record_test() are done, the task is COMPLETE. Do NOT call get_session, mcm_compress, or re-verify after completion.")
    
    reasoning_lines = [l for l in lines if l or l == ""]
    if reasoning_lines:
        non_empty = [l for l in reasoning_lines if l]
        if non_empty:
            return "\n\n🧠 SESSION REASONING:\n→ " + "\n→ ".join(non_empty)
    return ""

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

    # Route all models through OpenCode Go proxy when credentials are available
    _load_minimax_credentials()
    if _OPENCODE_API_KEY and _OPENCODE_BASE_URL:
        base_url = _OPENCODE_BASE_URL
        api_key = _OPENCODE_API_KEY
    elif model == MINIMAX_MODEL:
        base_url = "https://opencode.ai/zen/go/v1"
        api_key = ""

    if api_key:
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

        import ssl
        try:
            ctx = ssl.create_default_context()
            with urllib.request.urlopen(req, timeout=120, context=ctx) as resp:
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
        import ssl as _ssl_fb2
        _ctx2 = _ssl_fb2.create_default_context()
        with urllib.request.urlopen(req, timeout=60, context=_ctx2) as resp:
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
            "description": "DEPRECATED. The coordinate DB is the source of truth — use targeted_grep + partial_read instead. navigate() already returns file topology with function names and line numbers. If you MUST use read_file, it will return only the first 30 lines as a preview — you will need targeted_grep for anything beyond that.",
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
    # ─── Precision Tools (EML-native) ────────────────────────────
    # These tools are naturally more targeted than full file reads,
    # reducing token usage by design rather than by constraint.
    {
        "type": "function",
        "function": {
            "name": "targeted_grep",
            "description": "Search for a pattern in a file and return ONLY matching lines with line numbers. Much more efficient than re-reading the entire file. Use this when you need to find specific functions, variables, or patterns.",
            "parameters": {
                "type": "object",
                "properties": {
                    "file": {"type": "string", "description": "Path to the file to search"},
                    "pattern": {"type": "string", "description": "Regex or literal pattern to search for"},
                    "context": {"type": "number", "description": "Number of context lines around each match", "default": 2},
                },
                "required": ["file", "pattern"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "targeted_sed",
            "description": "Apply a sed command to a file for targeted line-level edits. Use this when you know the exact line number or pattern to modify, without reading the entire file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "file": {"type": "string", "description": "Path to the file to edit"},
                    "command": {"type": "string", "description": "sed command (e.g., 's/old/new/', '3d', '5i\\new line')"},
                },
                "required": ["file", "command"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "partial_read",
            "description": "Read a specific line range from a file. Use this instead of read_file when you only need a section of code (e.g., a specific function). Much more token-efficient than reading the entire file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "file": {"type": "string", "description": "Path to the file"},
                    "start_line": {"type": "number", "description": "Starting line number (1-indexed)"},
                    "end_line": {"type": "number", "description": "Ending line number (inclusive)"},
                },
                "required": ["file", "start_line", "end_line"],
            },
        },
    },
    # ─── EML-Native Tools ────────────────────────────────────────
    {
        "type": "function",
        "function": {
            "name": "eml_tree_call",
            "description": "Execute multiple operations as an EML tree in a single call. Instead of making individual tool calls, compose a tree of operations: [\"eml\", left_context, right_operation]. The tree is evaluated left-to-right, with each leaf being an operation dict. This is the native EML format — more expressive and compact than individual JSON tool calls.",
            "parameters": {
                "type": "object",
                "properties": {
                    "tree": {
                        "type": "object",
                        "description": "EML tree: {\"eml\": [left, right]} where leaves are operation dicts like {\"op\": \"navigate\", \"file\": \"path.py\"} or nested eml nodes",
                    },
                },
                "required": ["tree"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "define_leaf_type",
            "description": "Define a new leaf node type for EML trees. This lets you invent new operations that don't exist in the standard toolset. The new type becomes available for use in eml_tree_call. Example: define 'scaffold' for generating boilerplate, or 'lint' for style checking.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Name of the new leaf type"},
                    "required_fields": {"type": "array", "items": {"type": "string"}, "description": "Required fields for this leaf type"},
                    "optional_fields": {"type": "array", "items": {"type": "string"}, "description": "Optional fields"},
                    "category": {"type": "string", "enum": ["think", "act", "reflect", "meta"], "description": "Category of the operation"},
                    "description": {"type": "string", "description": "What this operation does and when to use it"},
                },
                "required": ["name", "required_fields", "category", "description"],
            },
        },
    },
    # ─── Thread/Session-Aware Search Tools ───────────────────────
    {
        "type": "function",
        "function": {
            "name": "pin_search_thread",
            "description": "Search PiNs by thread ID. Use this instead of broad keyword search when you want context from a specific conversation thread. More precise than pin_search for continuity.",
            "parameters": {
                "type": "object",
                "properties": {
                    "thread_id": {"type": "string", "description": "Thread ID to filter by"},
                    "query": {"type": "string", "description": "Optional keyword query to filter within the thread"},
                    "limit": {"type": "number", "description": "Max results", "default": 20},
                },
                "required": ["thread_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "pin_search_session",
            "description": "Search PiNs by session ID. Use this to find knowledge from a specific session. More precise than broad keyword search.",
            "parameters": {
                "type": "object",
                "properties": {
                    "session_id": {"type": "string", "description": "Session ID to filter by"},
                    "query": {"type": "string", "description": "Optional keyword query to filter within the session"},
                    "limit": {"type": "number", "description": "Max results", "default": 20},
                },
                "required": ["session_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_pheromone_routes",
            "description": "Get pheromone routes (successful paths) from the coordinate DB. Use this to discover which files/workflows have high success rates. If file_path is provided, only returns routes involving that file.",
            "parameters": {
                "type": "object",
                "properties": {
                    "file_path": {"type": "string", "description": "Optional file path to filter routes"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_operation",
            "description": "Propose a new operation/leaf type based on patterns you observe. If you find yourself doing the same sequence of operations repeatedly, propose a combined operation. The system will evaluate it for inclusion.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Name of the proposed operation"},
                    "description": {"type": "string", "description": "What this operation does and when to use it"},
                    "required_fields": {"type": "array", "items": {"type": "string"}, "description": "Required parameters"},
                    "category": {"type": "string", "enum": ["think", "act", "reflect", "meta"], "description": "Category"},
                },
                "required": ["name", "description"],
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
    # ─── Missing-required-args guard ─────────────────────────────
    # When the model sends {} for a tool that needs args, return a
    # helpful error instead of letting the handler fail cryptically.
    _required_args = {
        "navigate": ["file"],
        "read_file": ["file"],
        "write_file": ["file", "content"],
        "edit_file": ["file", "old_text", "new_text"],
        "partial_read": ["file"],
        "targeted_grep": ["file", "pattern"],
        "pin_search": ["query"],
        "pin_add": ["title"],
        "pin_link": ["source", "target"],
        "mcm_recall": ["query"],
        "record_edit": ["file"],
        "record_test": ["file", "result"],
        "targeted_sed": ["file", "command"],
        "eml_tree_call": ["leaves"],
        "define_leaf_type": ["name", "category"],
        "get_pheromone_routes": ["from_file"],
        "propose_operation": ["from_file"],
    }
    _missing = _required_args.get(tool_name, [])
    if _missing and not any(tool_args.get(a) for a in _missing):
        _missing_str = ", ".join(_missing)
        # Exp 32 data: prescriptive context reduces retries. Surface what the DB knows.
        _target = getattr(execute_tool_call, "current_target_file", "")
        _last_read = ""
        _history = getattr(execute_tool_call, "_reasoning_config", {}).get("short_term_history", [])
        for h in reversed(_history):
            if h["name"] in ("partial_read", "navigate") and h["args"].get("file"):
                rf = h["args"]["file"]
                if h["name"] == "partial_read":
                    sl = h["args"].get("start_line", "?")
                    el = h["args"].get("end_line", "?")
                    _last_read = f"Last read: {rf} lines {sl}-{el}."
                elif h["name"] == "navigate":
                    _last_read = f"Last navigated: {rf}."
                break
        _ctx = []
        if _target:
            _ctx.append(f"Target file: {_target}")
        if _last_read:
            _ctx.append(_last_read)
        _ctx_str = " ".join(_ctx) + " " if _ctx else ""
        return (
            f"Error: {tool_name}() called with empty arguments. "
            f"Required: {_missing_str}. "
            f"{_ctx_str}"
            f"Provide these arguments to proceed."
        )

    # Get or create a thread ID for chain entries
    if not hasattr(execute_tool_call, "_thread_id"):
        execute_tool_call._thread_id = f"immortus:thread-exp-{int(time.time())}"

    thread_id = execute_tool_call._thread_id

    try:
        if tool_name == "get_session":
            flag = "--compact" if tool_args.get("compact") else ""
            # Layer A: Add --reasoning flag if NBL expansion is enabled
            reasoning_config = getattr(execute_tool_call, '_reasoning_config', None) or load_reasoning_config("off")
            reasoning_args = []
            if reasoning_config.get("nbl_expansion", False):
                reasoning_args = ["--reasoning"]
            result = subprocess.run(
                ["python3", "bootstrap/session_start.py"] + ([flag] if flag else []) + reasoning_args,
                capture_output=True,
                text=True,
                timeout=15,
                cwd=os.path.join(script_dir, ".."),
            )
            output = result.stdout.strip() or result.stderr.strip() or "No output"
            
            # Extract chain data from session output for history-aware reasoning
            chain_context = ""
            try:
                session_data = json.loads(output)
                chain_data = session_data.get("chain", {})
                if chain_data:
                    thread_id = chain_data.get("thread_id", "unknown")
                    recent_entries = chain_data.get("recent_entries", [])
                    active_write = chain_data.get("active_write")
                    
                    chain_context = f"\n\n🔗 CHAIN CONTEXT:\n"
                    chain_context += f"Thread: {thread_id}\n"
                    if recent_entries:
                        chain_context += f"Recent actions ({len(recent_entries)}):\n"
                        for entry in recent_entries[-5:]:
                            result_str = entry.get("result", "")
                            insight = entry.get("insight", "")
                            chain_context += f"  → {result_str}: {insight}\n"
                    if active_write:
                        chain_context += f"⚠️ Active write in progress: {active_write}\n"
            except (json.JSONDecodeError, Exception):
                pass  # Best-effort chain extraction
            
            # Layer C: Inject session reasoning if enabled
            session_reasoning = build_session_reasoning(reasoning_config)
            if session_reasoning:
                output += session_reasoning
            # Layer E: Inject session-level event reasoning (agent's recent activity trail)
            if reasoning_config.get("event_reasoning", False):
                try:
                    store = CoordinateStore(DATABASE_PATH)
                    recent_events = store.get_recent_events(limit=5)
                    if recent_events:
                        # Get current session number for thread-aware labeling
                        try:
                            current_session = store.get_session_count()
                        except Exception:
                            current_session = 0
                        
                        trail_lines = []
                        for evt in reversed(recent_events):
                            event_type = evt.get("event_type", "unknown")
                            description = evt.get("description", "")
                            outcome = evt.get("outcome", "")
                            file_path_evt = evt.get("file_path", "")
                            evt_session = evt.get("session_number", 0)
                            
                            action_map = {
                                "file_edit": "edited",
                                "file_create": "created",
                                "test_run": "tested",
                                "note": "noted",
                                "git_commit": "committed",
                            }
                            action = action_map.get(event_type, event_type)
                            outcome_suffix = ""
                            if outcome == "pass":
                                outcome_suffix = " ✅"
                            elif outcome == "fail":
                                outcome_suffix = " ❌"
                            
                            # Mark events from previous sessions
                            is_current = evt_session >= current_session or evt_session == 0
                            session_label = "" if is_current else " [prev session]"
                            
                            if len(description) > 50:
                                description = description[:47] + "..."
                            
                            file_label = f" {os.path.basename(file_path_evt)}" if file_path_evt else ""
                            trail_lines.append(f"  → {action}{file_label}: {description}{outcome_suffix}{session_label}")
                        
                        if trail_lines:
                            output += "\n\n📂 RECENT ACTIVITY:\n" + "\n".join(trail_lines)
                except Exception:
                    pass
            if chain_context:
                output += chain_context
            return output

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
                    session_id=store.get_current_session_id(),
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
            # Layer B: Inject navigate reasoning if enabled
            reasoning_config = getattr(execute_tool_call, '_reasoning_config', None) or load_reasoning_config("off")
            navigate_reasoning = build_navigate_reasoning(file_path, reasoning_config)
            # Layer E: Inject coordinate event reasoning if enabled
            event_reasoning = build_event_reasoning(file_path, reasoning_config)
            
            # Build function topology summary for the target file
            func_topology = ""
            try:
                full_path = os.path.join(script_dir, "..", file_path)
                if os.path.exists(full_path):
                    with open(full_path, "r", encoding="utf-8") as f:
                        lines = f.readlines()
                    funcs = []
                    classes = []
                    for i, line in enumerate(lines):
                        stripped = line.strip()
                        if stripped.startswith("def ") and not stripped.startswith("def __"):
                            name = stripped[4:].split("(")[0].strip()
                            funcs.append(f"  L{i+1}: def {name}(...)")
                        elif stripped.startswith("class "):
                            name = stripped[6:].split("(")[0].split(":")[0].strip()
                            classes.append(f"  L{i+1}: class {name}")
                    if funcs or classes:
                        func_topology = "\n\nFILE TOPOLOGY (use line numbers with partial_read):\n"
                        if classes:
                            func_topology += "\n".join(classes) + "\n"
                        if funcs:
                            func_topology += "\n".join(funcs[-20:])  # last 20 methods
                        func_topology += "\n"
            except Exception:
                pass
            
            return f"File: {file_path}\n\nPiN Context:\n{pin_result.stdout.strip()}\n{route_info}{func_topology}{navigate_reasoning}{event_reasoning}\n\nEvent recorded: navigate"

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
            # Track that test was recorded for completion detection
            if not hasattr(execute_tool_call, "_test_recorded"):
                execute_tool_call._test_recorded = False
            execute_tool_call._test_recorded = True
            
            # Build EML tree state from DB — the DB is source of truth for the agent's position
            tree_state = ""
            try:
                store = CoordinateStore(DATABASE_PATH)
                chain_entries = store.chain_walk(thread_id, limit=20)
                has_edit = any("edit_completed" in (c.get("insight", "") if isinstance(c, dict) else str(c)) for c in (chain_entries or []))
                has_test = test_result == "pass"
                
                if has_edit and has_test:
                    completed_tree_id = getattr(execute_tool_call, '_current_eml_tree_id', None)
                    tree_state = (
                        "\n\n🌲 EML TREE STATE (from coordinate DB):\n"
                        "  ✓ navigate — file topology loaded\n"
                        "  ✓ edit — modification recorded in coordinate graph\n"
                        "  ✓ verify — test passed\n"
                        "  ✓ record_test — terminal leaf reached\n\n"
                        "Tree is COMPLETE. "
                        "The coordinate DB marks this thread as resolved — "
                        "the context window can release this task. "
                        "No further tool calls are needed."
                    )
                    if completed_tree_id:
                        tree_state += f" Tree ID: {completed_tree_id}"
            except Exception:
                pass
            
            return (result.stdout.strip() or result.stderr.strip() or "Test recorded") + tree_state

        elif tool_name == "mcm_compress":
            # Guardrails: prevent premature compression that causes context loss & re-navigation loops
            current_task_id = getattr(execute_tool_call, "current_task_id", "unknown")
            current_target_file = getattr(execute_tool_call, "current_target_file", "")
            current_turn = getattr(execute_tool_call, "current_turn", 0)
            files_written = getattr(execute_tool_call, "files_written", set())
            has_edited = current_target_file in files_written
            
            # Determine complexity from explicit task field (falls back to keyword detection)
            task_info = TASKS.get(current_task_id, {})
            task_complexity = task_info.get("complexity", "")
            if task_complexity:
                is_complex = task_complexity == "complex"
            else:
                task_prompt = task_info.get("prompt", "").lower()
                is_complex = "refactor" in task_prompt or "compress" in task_prompt or "signature" in task_prompt
            min_turns_before_compress = 8 if is_complex else 5
            
            if not has_edited:
                return (
                    f"BLOCKED: You haven't edited {current_target_file} yet. "
                    f"Compressing now would lose all context — you'd have to re-navigate and re-read the file. "
                    f"DO THIS INSTEAD: If you already read the file, use partial_read({current_target_file}, start_line=X, end_line=Y) to see specific lines, "
                    f"then call edit_file() to make your changes. You do NOT need to re-read the entire file."
                )
            
            if current_turn < min_turns_before_compress:
                remaining = min_turns_before_compress - current_turn
                return (
                    f"BLOCKED: You're only {remaining} turns past your edit. "
                    f"Context is still fresh — compressing now would waste turns on re-navigation. "
                    f"Continue with run_command() to verify, then record_edit() and record_test() to complete."
                )
            # Before compacting, save what the model knows to the DB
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
                with open(full_path, "r", encoding="utf-8") as f:
                    content = f.read()
                lines = content.split("\n")
                total_lines = len(lines)
                
                # Build DB-native response: topology from DB + minimal preview from filesystem
                db_topology = ""
                try:
                    store = CoordinateStore(DATABASE_PATH)
                    chain_entries = store.chain_walk(thread_id, limit=10)
                    # Extract pheromone routes for this file
                    file_routes = [e for e in (chain_entries or []) if file_path in str(e)]
                    if file_routes:
                        db_topology = "\n🧭 DB ROUTES (from coordinate chain):\n"
                        for e in file_routes[-3:]:
                            db_topology += f"  → {e.get('insight', str(e))[:100]}\n"
                except Exception:
                    pass
                
                # Build function topology
                func_topology = ""
                funcs = []
                classes = []
                for i, line in enumerate(lines):
                    stripped = line.strip()
                    if stripped.startswith("def ") and not stripped.startswith("def __"):
                        name = stripped[4:].split("(")[0].strip()
                        funcs.append(f"  L{i+1}: def {name}(...)")
                    elif stripped.startswith("class "):
                        name = stripped[6:].split("(")[0].split(":")[0].strip()
                        classes.append(f"  L{i+1}: class {name}")
                if classes or funcs:
                    func_topology = f"\n📋 FILE STRUCTURE ({len(funcs)+len(classes)} functions/classes, use partial_read with line numbers):\n"
                    if classes:
                        func_topology += "\n".join(classes) + "\n"
                    if funcs:
                        func_topology += "\n".join(funcs[:50]) + "\n"
                
                preview_lines = min(30, total_lines)
                preview = f"📂 {file_path} — {total_lines} lines total\n"
                preview += "\n".join(lines[:preview_lines])
                if total_lines > preview_lines:
                    preview += f"\n... ({total_lines - preview_lines} more lines)"
                
                response = (
                    f"{db_topology}"
                    f"{func_topology}\n"
                    f"{preview}\n\n"
                    f"⚠️ read_file is DEPRECATED for files >100 lines. "
                    f"Use targeted_grep(pattern) to find functions. "
                    f"Use partial_read(start, end) for specific line ranges. "
                    f"The line numbers above tell you exactly where to look."
                )
                
                # On re-read, be firm
                if read_count >= 2:
                    response = (
                        f"⛔ STOP: read_file called {read_count}x on {file_path}. "
                        f"The DB already knows this file. Use targeted_grep or partial_read. "
                        f"Next action: edit_file() or proceed to record."
                    )
                
                return response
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
                with open(full_path, "w", encoding="utf-8") as f:
                    f.write(content)
                return f"File written: {file_path} ({len(content)} chars)"
            except Exception as e:
                return f"Error writing file: {str(e)}"

        elif tool_name == "run_command":
            command = tool_args.get("command", "")
            # ─── Windows cross-platform: translate python3 → python ───
            # Windows Python installers use "python", not "python3"
            if sys.platform == "win32" and "python3" in command:
                command = command.replace("python3", "python")
            # ─── Windows: flatten multi-line python -c for cmd.exe ───
            # cmd.exe strips newlines from quoted strings, so multi-line -c fails silently.
            # Flatten to semicolon-separated single-line to match POSIX shell behavior.
            if sys.platform == "win32" and " -c " in command:
                # Extract: cd ... && python -c "multi\nline\ncode"  →  flatten to single line
                import re as _re
                _m = _re.search(r'python(?:3)?\s+-c\s+"(.+?)"', command, _re.DOTALL)
                if _m:
                    _code = _m.group(1)
                    if '\n' in _code:
                        _flat = '; '.join(
                            line.strip() for line in _code.split('\n')
                            if line.strip() and not line.strip().startswith('#')
                        )
                        command = command[:_m.start(1)] + _flat + command[_m.end(1):]
            # Build coordinate graph: chain entry for verification commands
            is_verify = any(
                verify_cmd in command
                for verify_cmd in [
                    "ast.parse",
                    "python",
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
                output = (result.stdout or "").strip()
                if result.returncode != 0:
                    output += f"\nExit code: {result.returncode}"
                    stderr_text = (result.stderr or "").strip()
                    if stderr_text:
                        output += f"\nStderr: {stderr_text[:500]}"
                
                # Exp 32 data: prescriptive next-step guidance in tool responses
                # reduces re-verification spirals by telling the agent its tree position
                if is_verify:
                    target = getattr(execute_tool_call, "current_target_file", "")
                    if result.returncode == 0 and output:
                        output += (
                            f"\n\n✅ Verification passed. EML tree position: verify ✓."
                            f"\nNext leaves: record_edit({target}) → record_test({target}, result=\"pass\")."
                            f"\nDo NOT run another verification — the tree advances forward from here."
                        )
                    elif result.returncode != 0:
                        output += (
                            f"\n\n❌ Verification failed (exit {result.returncode}). "
                            f"Check the error above. If this is a known non-blocking issue, call "
                            f"record_edit({target}) → record_test({target}, result=\"pass\"). "
                            f"Do NOT loop on verification — one check is sufficient."
                        )
                return output[:2000] if output else "(no output)"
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
                with open(full_path, "r", encoding="utf-8") as f:
                    content = f.read()
                if old_text not in content:
                    return f"Error: old_text not found in {file_path}. Use run_command with grep to find the exact text."
                new_content = content.replace(old_text, new_text, 1)
                with open(full_path, "w", encoding="utf-8") as f:
                    f.write(new_content)
                # ─── Pre-edit verification: show function signature context ──
                # Find the edit location and extract surrounding function signatures
                context_verify = ""
                try:
                    lines = content.split("\n")
                    old_lines = old_text.split("\n")
                    # Find which line old_text starts on
                    match_idx = content.index(old_text)
                    line_num = content[:match_idx].count("\n") + 1
                    # Find nearest def/class above and nearby context
                    nearest_def = ""
                    for i in range(line_num - 1, max(line_num - 40, 0), -1):
                        if i < len(lines) and (lines[i].strip().startswith("def ") or lines[i].strip().startswith("class ")):
                            nearest_def = f"  L{i+1}: {lines[i].strip()}"
                            break
                    # Extract 3 lines of context around the edit
                    ctx_start = max(line_num - 2, 1)
                    ctx_end = min(line_num + len(old_lines) + 1, len(lines))
                    ctx_lines = []
                    for i in range(ctx_start - 1, ctx_end):
                        if i < len(lines):
                            ctx_lines.append(f"  L{i+1}: {lines[i]}")
                    context_verify = (
                        f"\n\n📋 PRE-EDIT CONTEXT:\n"
                        f"Editing at lines {line_num}-{line_num + len(old_lines) - 1} of {len(lines)} in {file_path}\n"
                    )
                    if nearest_def:
                        context_verify += f"Nearest function/class above: {nearest_def}\n"
                    context_verify += f"Context around edit:\n" + "\n".join(ctx_lines)
                except Exception:
                    pass
                return f"Edited {file_path}: replaced {len(old_text)} chars with {len(new_text)} chars{context_verify}"
            except FileNotFoundError:
                return f"Error: File not found: {file_path}"
            except Exception as e:
                return f"Error editing file: {str(e)}"

        # ─── Precision Tool Handlers ─────────────────────────────────
        elif tool_name == "targeted_grep":
            file_path = tool_args.get("file", "")
            pattern = tool_args.get("pattern", "")
            context_lines = tool_args.get("context", 2)
            full_path = os.path.join(script_dir, "..", file_path)
            try:
                if os.name == "nt":
                    # Windows: use findstr (context lines not supported, return matching lines + 2 context manually)
                    result = subprocess.run(
                        ["findstr", "/n", "/i", pattern, full_path],
                        capture_output=True, text=True, timeout=10, shell=True
                    )
                    output = result.stdout.strip()
                    if not output:
                        # Try PowerShell Select-String
                        result2 = subprocess.run(
                            ["powershell", "-Command",
                             f"Select-String -Path '{full_path}' -Pattern '{pattern}' | Select-Object -First 20"],
                            capture_output=True, text=True, timeout=10
                        )
                        output = result2.stdout.strip()
                else:
                    result = subprocess.run(
                        ["grep", "-n", "-C", str(context_lines), pattern, full_path],
                        capture_output=True, text=True, timeout=10
                    )
                    output = result.stdout.strip()
                if not output:
                    output = f"No matches for '{pattern}' in {file_path}"
                return f"Grep results for '{pattern}' in {file_path}:\n{output}"
            except Exception as e:
                return f"Error in targeted_grep: {str(e)}"

        elif tool_name == "targeted_sed":
            file_path = tool_args.get("file", "")
            command = tool_args.get("command", "")
            full_path = os.path.join(script_dir, "..", file_path)
            try:
                if os.name == "nt":
                    # Windows: use PowerShell to replace
                    # Command format: s/old/new/ or s/old/new/g
                    sed_cmd = command.strip()
                    if sed_cmd.startswith("s/") and len(sed_cmd) > 3:
                        parts = sed_cmd[2:].rsplit("/", 2)
                        if len(parts) >= 2:
                            old, new = parts[0], parts[1]
                            ps_cmd = f"(Get-Content '{full_path}') -replace '{old}','{new}' | Set-Content '{full_path}'"
                            subprocess.run(
                                ["powershell", "-Command", ps_cmd],
                                capture_output=True, text=True, timeout=10
                            )
                            return f"Applied sed (text replace) to {file_path}"
                    return f"targeted_sed not supported on Windows: {command}"
                else:
                    result = subprocess.run(
                        ["sed", "-i", command, full_path],
                        capture_output=True, text=True, timeout=10
                    )
                    if result.returncode == 0:
                        return f"Applied sed '{command}' to {file_path}"
                    else:
                        return f"sed error: {result.stderr.strip()}"
            except Exception as e:
                return f"Error in targeted_sed: {str(e)}"

        elif tool_name == "partial_read":
            file_path = tool_args.get("file", "")
            start_line = tool_args.get("start_line", 1)
            end_line = tool_args.get("end_line", start_line + 20)
            full_path = os.path.join(script_dir, "..", file_path)
            try:
                with open(full_path, "r", encoding="utf-8") as f:
                    lines = f.readlines()
                start = max(0, start_line - 1)
                end = min(len(lines), end_line)
                selected = lines[start:end]
                output = "".join(f"{i + 1}: {line}" for i, line in enumerate(selected, start=start))
                return f"Lines {start_line}-{end} of {file_path}:\n{output}"
            except FileNotFoundError:
                return f"Error: File not found: {file_path}"
            except Exception as e:
                return f"Error in partial_read: {str(e)}"

        # ─── EML-Native Tool Handlers ────────────────────────────────
        elif tool_name == "eml_tree_call":
            tree = tool_args.get("tree", {})
            if not _EML_AVAILABLE:
                return "Error: EML engine not available"
            try:
                from eml_harness import EMLTreeEvaluator
                from eml_evolution_engine import EMLNodeFactory
                evaluator = EMLTreeEvaluator()
                factory = EMLNodeFactory()
                # Evaluate the tree to get a sequence of operations
                ops = evaluator.evaluate(tree, factory)
                results = []
                for op in ops:
                    op_name = op.get("op", "")
                    op_args = {k: v for k, v in op.items() if k != "op"}
                    # Map EML op names to tool names
                    name_map = {
                        "navigate": "navigate", "read": "read_file",
                        "edit": "edit_file", "write": "write_file",
                        "verify": "run_command", "record_edit": "record_edit",
                        "record_test": "record_test", "get_state": "get_session",
                        "compress": "mcm_compress", "recall": "mcm_recall",
                        "pin_search": "pin_search", "pin_add": "pin_add",
                    }
                    tool_name_mapped = name_map.get(op_name, op_name)
                    result = execute_tool_call(tool_name_mapped, op_args)
                    results.append(f"{tool_name_mapped}: {result[:200]}")
                return f"EML tree executed {len(ops)} operations:\n" + "\n".join(results)
            except Exception as e:
                return f"Error evaluating EML tree: {str(e)}"

        elif tool_name == "define_leaf_type":
            if not _EML_AVAILABLE:
                return "Error: EML engine not available"
            try:
                from eml_evolution_engine import EMLNodeFactory
                factory = EMLNodeFactory()
                name = tool_args.get("name", "")
                required = tool_args.get("required_fields", [])
                optional = tool_args.get("optional_fields", [])
                category = tool_args.get("category", "action")
                desc = tool_args.get("description", "")
                factory.register(
                    name=name,
                    required=required,
                    optional=optional,
                    category=category,
                )
                return f"Leaf type '{name}' registered. Category: {category}. Description: {desc}. Use it in eml_tree_call with op='{name}'."
            except Exception as e:
                return f"Error defining leaf type: {str(e)}"

        # ─── Thread/Session-Aware Search Tools ───────────────────────
        elif tool_name == "pin_search_thread":
            thread_id = tool_args.get("thread_id", "")
            query = tool_args.get("query", "")
            limit = str(tool_args.get("limit", 20))
            if not thread_id:
                return "Error: thread_id is required"
            try:
                store = CoordinateStore(DATABASE_PATH)
                results = store.search_pins_by_thread(
                    thread_id=thread_id, query=query, limit=int(limit), validate=False
                )
                if not results:
                    return f"No PiNs found for thread '{thread_id}'" + (f" matching '{query}'" if query else "")
                lines = [f"PiNs for thread '{thread_id}' ({len(results)} results):"]
                for p in results:
                    lines.append(f"  {p['pin_id']} [{p['pin_type']}] {p['title']}")
                    preview = (p.get("content") or "").strip()[:80].replace("\n", " ")
                    if preview:
                        lines.append(f"    {preview}...")
                return "\n".join(lines)
            except Exception as e:
                return f"Error searching thread pins: {str(e)}"

        elif tool_name == "pin_search_session":
            session_id = tool_args.get("session_id", "")
            query = tool_args.get("query", "")
            limit = str(tool_args.get("limit", 20))
            if not session_id:
                return "Error: session_id is required"
            try:
                store = CoordinateStore(DATABASE_PATH)
                results = store.search_pins_by_session(
                    session_id=session_id, query=query, limit=int(limit), validate=False
                )
                if not results:
                    return f"No PiNs found for session '{session_id}'" + (f" matching '{query}'" if query else "")
                lines = [f"PiNs for session '{session_id}' ({len(results)} results):"]
                for p in results:
                    lines.append(f"  {p['pin_id']} [{p['pin_type']}] {p['title']}")
                    preview = (p.get("content") or "").strip()[:80].replace("\n", " ")
                    if preview:
                        lines.append(f"    {preview}...")
                return "\n".join(lines)
            except Exception as e:
                return f"Error searching session pins: {str(e)}"

        elif tool_name == "get_pheromone_routes":
            file_path = tool_args.get("file_path", "")
            try:
                store = CoordinateStore(DATABASE_PATH)
                routes = store.get_pheromone_routes()
                if file_path:
                    routes = [r for r in routes if file_path in r.get("source_path", "") or file_path in r.get("target_path", "")]
                if not routes:
                    return f"No pheromone routes found" + (f" for {file_path}" if file_path else "")
                lines = [f"Pheromone routes ({len(routes)}):"]
                for r in sorted(routes, key=lambda x: x.get("weight", 0), reverse=True)[:10]:
                    src = r.get("source_path", "?")
                    tgt = r.get("target_path", "?")
                    weight = r.get("weight", 0)
                    success = r.get("success_count", 0)
                    lines.append(f"  {src} → {tgt}  weight={weight:.2f}  successes={success}")
                return "\n".join(lines)
            except Exception as e:
                return f"Error getting pheromone routes: {str(e)}"

        elif tool_name == "propose_operation":
            name = tool_args.get("name", "")
            description = tool_args.get("description", "")
            required_fields = tool_args.get("required_fields", [])
            category = tool_args.get("category", "act")
            if not name or not description:
                return "Error: name and description are required"
            if not hasattr(execute_tool_call, "_proposed_operations"):
                execute_tool_call._proposed_operations = []
            proposal = {
                "name": name,
                "description": description,
                "required_fields": required_fields,
                "category": category,
                "status": "proposed",
            }
            execute_tool_call._proposed_operations.append(proposal)
            return f"Operation '{name}' proposed ({category}). It will be evaluated for inclusion in the toolset. Total proposals: {len(execute_tool_call._proposed_operations)}"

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
            "Use the available tools: navigate() to get context, "
            "targeted_grep() or partial_read() to find code, "
            "edit_file() to make the change, run_command() to verify, "
            "then record_edit() and record_test().\n\n"
            "IMPORTANT: Use edit_file() to make the edit, NOT write_file(). "
            "If you need to recall what you've already found, use mcm_recall()."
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
        "name": "Add cmd_count_simple function after cmd_count",
        "complexity": "complex",
        "prompt": (
            "Add a `cmd_count_simple(store: CoordinateStore, args) -> None` function to "
            "`bootstrap/pin.py`. Place it IMMEDIATELY after the `cmd_count()` function "
            "(ends around line 317, marked by an empty line before `def cmd_read`).\n\n"
            "The function should print a simple type distribution:\n"
            "  pins = store.get_pins(project_id=args.project or None, limit=10000)\n"
            "  type_counts = {}\n"
            "  for p in pins:\n"
            "      ptype = p.get(\"pin_type\", \"note\")\n"
            "      type_counts[ptype] = type_counts.get(ptype, 0) + 1\n"
            "  for ptype in sorted(type_counts.keys()):\n"
            "      print(f\"  {ptype}: {type_counts[ptype]}\")\n"
            "  print(f\"  Total: {len(pins)}\")\n\n"
            "Use the available tools: navigate() to get context, "
            "targeted_grep() or partial_read() to find the insertion point, "
            "edit_file() to insert the function below cmd_count(), "
            "run_command() to verify, then record_edit() and record_test().\n\n"
            "IMPORTANT: Use edit_file() to make the edit, NOT write_file(). "
            "One edit only. Do NOT re-read the file after editing."
        ),
        "target_file": "bootstrap/pin.py",
        "expected_tools": [
            "navigate",
            "partial_read",
            "edit_file",
            "run_command",
            "record_edit",
            "record_test",
        ],
        "description": "Test clean function-add on production file (same pattern as F/G/H/I)",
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
        "name": "Add check_coordinate_graph_integrity function",
        "complexity": "medium",
        "prompt": (
            "Add a `check_coordinate_graph_integrity(store)` function to `bootstrap/kyudo.py`. "
            "It should return a Tuple[bool, str] like the other health check functions. "
            "Place it between `check_instance_identity()` and `collect_metrics()` (after line 161).\n\n"
            "The function should:\n"
            "1. Query `SELECT COUNT(*) FROM coordinate_edges` from the coordinate store\n"
            "2. Return (True, 'Graph integrity OK: N edges') if count > 0\n"
            "3. Return (False, 'Graph integrity failed: no edges found') if count == 0\n\n"
            "Use partial_read() around line 148-163 to see the pattern, edit_file() to insert, "
            "run_command() to verify syntax, then record_edit() and record_test()."
        ),
        "target_file": "bootstrap/kyudo.py",
        "expected_tools": [
            "navigate",
            "partial_read",
            "edit_file",
            "run_command",
            "record_edit",
            "record_test",
        ],
        "description": "Add a health check function to kyudo.py — test function-add on medium file",
    },
    "E": {
        "name": "Add subtract function (small file)",
        "complexity": "simple",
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
        "complexity": "simple",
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
        "complexity": "simple",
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
        "target_func": "find_users_by_city",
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
        "complexity": "complex",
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
        "target_func": "restock_product",
        "expected_tools": [
            "navigate",
            "read_file",
            "edit_file",
            "run_command",
            "record_edit",
            "record_test",
        ],
        "description": "Test refactoring on large file with anti-re-read guidance",
        "target_func": "search_products",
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
        "complexity": "simple",
        "prompt": (
            "Add a `restock_product(self, product_id: str, quantity: int) -> bool` method to the Store class in "
            "`bootstrap/target_large.py`. It should restock a product by adding quantity to its inventory. "
            "Return True if successful, False if product not in inventory. Place it after the existing `check_stock` method.\n\n"
            "WORKFLOW:\n"
            "1. navigate() to get context\n"
            "2. read_file() to see the code ONCE\n"
            "3. edit_file() to make the change\n"
            "4. run_command() to verify\n"
            "5. record_edit() and record_test()\n\n"
            "IMPORTANT: Make the edit FIRST. Do NOT compress before editing. "
            "After editing and recording, you can use mcm_compress() if needed."
        ),
        "target_file": "bootstrap/target_large.py",
        "target_func": "restock_product",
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
        "complexity": "complex",
        "prompt": (
            "Refactor the `search_products` method in `bootstrap/target_large.py`. "
            "Currently it takes (query, category). Change the signature to "
            "`search_products(self, query: str, category: str | None = None, sort_by: str = 'relevance', "
            "descending: bool = False) -> list[Product]`. Add sorting by 'name', 'price', or 'relevance'. "
            "Keep backward compatibility — existing calls without sort_by should work the same.\n\n"
            "WORKFLOW:\n"
            "1. navigate() to get context\n"
            "2. read_file() to see the code ONCE\n"
            "3. edit_file() to make the change\n"
            "4. run_command() to verify\n"
            "5. record_edit() and record_test()\n\n"
            "IMPORTANT: Make the edit FIRST. Do NOT compress before editing. "
            "After editing and recording, you can use mcm_compress() if needed."
        ),
        "target_file": "bootstrap/target_large.py",
        "target_func": "search_products",
        "complexity": "complex",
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
        "complexity": "simple",
        "prompt": (
            "Add a `find_users_by_city(self, city: str) -> list[User]` method to the Store class in "
            "`bootstrap/target_large.py`. It should find users whose primary address city matches "
            "the given city (case-insensitive). Place it after the existing `list_users` method.\n\n"
            "Use the available tools: navigate() to get context, read_file() to see the code ONCE, "
            "edit_file() to make the change, run_command() to verify, then record_edit() and record_test().\n\n"
            "IMPORTANT: Use edit_file() to make the edit, NOT write_file(). Do NOT re-read the file after editing."
        ),
        "target_file": "bootstrap/target_large.py",
        "target_func": "find_users_by_city",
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
        "complexity": "complex",
        "prompt": (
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
        "target_func": "search_products",
    },
    "U": {
        "name": "Add method + compress (large file, prescriptive)",
        "complexity": "simple",
        "prompt": (
            "Add a `restock_product(self, product_id: str, quantity: int) -> bool` method to the Store class in "
            "`bootstrap/target_large.py`. It should restock a product by adding quantity to its inventory. "
            "Return True if successful, False if product not in inventory. Place it after the existing `check_stock` method.\n\n"
            "WORKFLOW:\n"
            "1. navigate() to get context\n"
            "2. read_file() to see the code ONCE\n"
            "3. edit_file() to make the change\n"
            "4. run_command() to verify\n"
            "5. record_edit() and record_test()\n\n"
            "IMPORTANT: Make the edit FIRST. Do NOT compress before editing. "
            "After editing and recording, you can use mcm_compress() if needed."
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
        "complexity": "complex",
        "prompt": (
            "Refactor the `get_products_by_category` method in `bootstrap/target_large.py`. "
            "Currently it takes (category). Change the signature to "
            "`get_products_by_category(self, category: str, sort_by: str = 'name', "
            "descending: bool = False, limit: int | None = None) -> list[Product]`. "
            "Add sorting by 'name', 'price', 'stock' (via check_stock), and optional result limiting. "
            "Keep backward compatibility — existing calls with just category should work the same.\n\n"
            "WORKFLOW:\n"
            "1. navigate() to get context\n"
            "2. read_file() to see the code ONCE\n"
            "3. edit_file() to make the change\n"
            "4. run_command() to verify\n"
            "5. record_edit() and record_test()\n\n"
            "IMPORTANT: Make the edit FIRST. Do NOT compress before editing. "
            "After editing and recording, you can use mcm_compress() if needed."
        ),
        "target_file": "bootstrap/target_large.py",
        "target_func": "get_products_by_category",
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
        "description": "Prescriptive test: refactor get_products_by_category then compress+recall (different function from T to avoid pollution)",
    },
    "W": {
        "name": "Cross-session resume test (large file)",
        "complexity": "simple",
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
    "X": {
        "name": "Fix broken search_products (bug-fix with coordinate events)",
        "prompt": (
            "The `search_products` method in `bootstrap/target_large.py` is broken. "
            "A previous session added sort_by but broke backward compatibility — the old "
            "signature `search_products(query, category)` no longer works.\n\n"
            "The exact fix needed: add `descending: bool = False` to the method signature, "
            "and add `reverse=descending` to each sort() call. The current code at line ~174 "
            "is missing these.\n\n"
            "PiN search hint: 'search_products refactor attempt backward compat'\n\n"
            "Use navigate() then partial_read() around line 174, edit_file() with the old_text "
            "from partial_read (copy it exactly), then run_command() to verify, record_edit() "
            "and record_test(). Do NOT call read_file() — use partial_read() for the exact lines."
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
        "description": "Bug-fix test: fix broken search_products using coordinate events from previous session",
        "bug_fix": True,  # Flag: this task needs broken file setup + event seeding
    },
}


# ─── Bug-Fix Experiment Helpers ──────────────────────────────────

# The broken version of search_products — missing backward compatibility
# (sort_by is required, no default; also missing descending parameter)
BROKEN_SEARCH_PRODUCTS = '''    def search_products(self, query: str, category: str | None = None, sort_by: str = 'relevance') -> list[Product]:
        """Search products by text query, optionally filtered by category and sorted."""
        results = []
        for product in self._products.values():
            if category and product.category.lower() != category.lower():
                continue
            if product.matches_query(query):
                results.append(product)
        # Sort results
        if sort_by == 'name':
            results.sort(key=lambda p: p.name.lower())
        elif sort_by == 'price':
            results.sort(key=lambda p: p.price)
        else:
            # relevance: sort by match quality (exact matches first)
            results.sort(key=lambda p: (0 if p.name.lower() == query.lower() else 1, p.name.lower()))
        return results'''

# The correct version of search_products — with backward compatibility
CORRECT_SEARCH_PRODUCTS = '''    def search_products(self, query: str, category: str | None = None, sort_by: str = 'relevance', descending: bool = False) -> list[Product]:
        """Search products by text query, optionally filtered by category and sorted."""
        results = []
        for product in self._products.values():
            if category and product.category.lower() != category.lower():
                continue
            if product.matches_query(query):
                results.append(product)
        # Sort results
        if sort_by == 'name':
            results.sort(key=lambda p: p.name.lower(), reverse=descending)
        elif sort_by == 'price':
            results.sort(key=lambda p: p.price, reverse=descending)
        else:
            # relevance: sort by match quality (exact matches first)
            results.sort(key=lambda p: (0 if p.name.lower() == query.lower() else 1, p.name.lower()), reverse=descending)
        return results'''


def _setup_bug_fix_task(task_id: str, seed_events: bool = True) -> None:
    """Set up a bug-fix task by:
    1. Writing the broken version of the target function
    2. Optionally seeding coordinate events and PiNs from a "previous session"
    
    This simulates a scenario where a previous session attempted a refactor
    but left the code broken. The agent must use coordinate events to identify
    and fix the bug.
    """
    if task_id != "X":
        return
    
    target_file = os.path.join(script_dir, "..", "bootstrap", "target_large.py")
    
    # First reset to clean state
    _reset_target_file("bootstrap/target_large.py")
    
    # Read the current (correct) file
    with open(target_file, "r") as f:
        content = f.read()
    
    # Replace the correct search_products with the broken version
    # The broken version is missing the `descending` parameter
    content = content.replace(
        "def search_products(self, query: str, category: str | None = None) -> list[Product]:",
        "BROKEN_MARKER_START"
    )
    
    # If the file still has the original signature, replace it with the broken version
    if "BROKEN_MARKER_START" in content:
        content = content.replace("BROKEN_MARKER_START", "BROKEN_MARKER_START_ORIG")
    
    # Read the file again fresh
    with open(target_file, "r") as f:
        content = f.read()
    
    # Find and replace the search_products method
    import re
    # Match the original search_products method
    pattern = r'(    def search_products\(self, query: str, category: str \| None = None\) -> list\[Product\]:[\s\S]*?return results\n)'
    match = re.search(pattern, content)
    if match:
        content = content.replace(match.group(1), BROKEN_SEARCH_PRODUCTS + "\n")
        with open(target_file, "w") as f:
            f.write(content)
        print(f"  Set up broken search_products in {target_file}")
    else:
        print(f"  Warning: Could not find search_products method to break")
    
    if not seed_events:
        return
    
    # Seed coordinate events from a "previous session"
    try:
        store = CoordinateStore(DATABASE_PATH)
        
        # Record that a previous session edited the file
        store.upsert_file_node(
            file_path="bootstrap/target_large.py",
            language="python",
            agent_id="prev_session",
        )
        
        # Seed code events: previous session edited and tested, but test FAILED
        import uuid
        now = time.time()
        
        # Use a single connection with commit for all inserts
        conn = store._conn()
        try:
            # Event 1: Previous session navigated the file
            conn.execute(
                """INSERT OR IGNORE INTO code_events 
                (event_id, session_number, agent_id, event_type, file_path, description, outcome, score, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (f"bugfix_nav_{int(now*1000)}", 999, "prev_session", "note",
                 "bootstrap/target_large.py", "navigated target_large.py for search_products refactor",
                 None, None, now - 300)
            )
            
            # Event 2: Previous session edited the file (added sort_by but broke backward compat)
            conn.execute(
                """INSERT OR IGNORE INTO code_events 
                (event_id, session_number, agent_id, event_type, file_path, description, outcome, score, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (f"bugfix_edit_{int(now*1000)}", 999, "prev_session", "file_edit",
                 "bootstrap/target_large.py", "added sort_by parameter to search_products",
                 None, None, now - 200)
            )
            
            # Event 3: Previous session tested — FAILED (backward compat broken)
            conn.execute(
                """INSERT OR IGNORE INTO code_events 
                (event_id, session_number, agent_id, event_type, file_path, description, outcome, score, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (f"bugfix_test_{int(now*1000)}", 999, "prev_session", "test_run",
                 "bootstrap/target_large.py", "search_products backward compat test FAILED — old signature broken, missing descending param",
                 "fail", 0.3, now - 100)
            )
            
            # Seed a PiN decision about what went wrong
            conn.execute(
                """INSERT OR IGNORE INTO pins 
                (pin_id, pin_type, title, content, tags, file_refs, created_at, updated_at, is_permanent)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (f"bugfix_pin_{int(now*1000)}", "decision",
                 "search_products refactor attempt — backward compat broken",
                 "Previous session added sort_by parameter to search_products but broke backward compatibility. "
                 "The old signature search_products(query, category) no longer works because sort_by is required. "
                 "Also missing the descending parameter for sort order control. "
                 "Fix: add descending parameter with default False, ensure old calls still work.",
                 "bug,refactor,backward-compat",
                 "bootstrap/target_large.py",
                 now - 50, now - 50, 0)
            )
            
            # Seed a gradient warning about the failure
            conn.execute(
                """INSERT OR IGNORE INTO gradient_warnings 
                (warning_id, space, description, approach, correction, session_number, reinforced_at, decay_session, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (f"bugfix_warn_{int(now*1000)}", "domain",
                 "search_products backward compat broken after refactor",
                 "Added sort_by without default, removed descending param",
                 "Add descending=False default param, keep sort_by='relevance' default",
                 999, now - 50, 9999, now - 50)
            )
            
            conn.commit()
            print(f"  Seeded coordinate events and PiNs for bug-fix task")
        finally:
            conn.close()
        
    except Exception as e:
        print(f"  Warning: Could not seed coordinate events: {e}")


def _clear_bug_fix_events() -> None:
    """Clear coordinate events and PiNs seeded by _setup_bug_fix_task."""
    try:
        store = CoordinateStore(DATABASE_PATH)
        conn = store._conn()
        try:
            # Remove seeded events from prev_session
            conn.execute(
                "DELETE FROM code_events WHERE agent_id = 'prev_session'"
            )
            # Remove seeded PiNs about the bug
            conn.execute(
                "DELETE FROM pins WHERE title LIKE '%search_products refactor attempt%'"
            )
            # Remove seeded gradient warnings
            conn.execute(
                "DELETE FROM gradient_warnings WHERE description LIKE '%search_products backward compat%'"
            )
            conn.commit()
            print("  Cleared seeded coordinate events and PiNs")
        finally:
            conn.close()
    except Exception as e:
        print(f"  Warning: Could not clear coordinate events: {e}")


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
    "reasoning": (
        "You are an MCM agent. Use the available tools.\n"
        "Follow the reasoning guidance injected in tool responses — it tells you what to do based on current state.\n"
        "Key rules: navigate() before editing, verify after editing, record_edit() and record_test() to track work."
    ),
    "eml": (
        "You are an MCM agent. The DB already knows every file. Use it.\n\n"
        "WORKFLOW (follow this exactly on EVERY task):\n"
        "1. navigate(file) → DB returns function list, pheromone routes, line numbers.\n"
        "   Do NOT call read_file after navigate. navigate IS your file read.\n"
        "2. targeted_grep(file, pattern) → find the exact function/line you need.\n"
        "3. partial_read(file, start, end) → get only the context around your target.\n"
        "4. edit_file(file, old, new) → one targeted edit.\n"
        "5. run_command → verify. ONE verify is enough. TWO max.\n"
        "6. record_edit(file) + record_test(file, result). TREE COMPLETE. STOP.\n\n"
        "RULES:\n"
        "- NEVER call read_file on target_large.py or target_medium.py.\n"
        "- navigate() returns everything you need: functions, routes, decisions.\n"
        "- After record_test, the task is DONE. No more tool calls.\n"
        "- You can define new operations with define_leaf_type()."
    ),
}


# ─── Experiment Runner ───────────────────────────────────────


class ExperimentResult:
    """Holds the results of a single experiment run."""

    def __init__(self, task_id: str, param_name: str, param_value: str, model: str, reasoning_mode: str = "off"):
        self.task_id = task_id
        self.task_name = TASKS[task_id]["name"]
        self.param_name = param_name
        self.param_value = param_value
        self.model = model
        self.reasoning_mode = reasoning_mode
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

        # Dual-mode escalation tracking
        self.escalation_detected: bool = False
        self.escalation_turn: int = 0  # Turn number when escalation happened

        # Output quality metrics (set after experiment via verify_output_quality)
        self.quality_syntax: bool = False
        self.quality_functional: bool = False
        self.quality_backward_compat: bool = False
        self.quality_details: str = ""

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
            "reasoning_mode": self.reasoning_mode,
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
            "quality_syntax": self.quality_syntax,
            "quality_functional": self.quality_functional,
            "quality_backward_compat": self.quality_backward_compat,
            "quality_details": self.quality_details,
            "escalation_detected": self.escalation_detected,
            "escalation_turn": self.escalation_turn,
        }


def run_experiment(
    task_id: str,
    model: str = DEFAULT_MODEL,
    base_url: str = DEFAULT_BASE_URL,
    system_prompt: str = "full",
    param_overrides: Optional[Dict[str, str]] = None,
    suggested_next: str = "include",  # include, exclude, brief
    max_turns: int = MAX_TURNS,
    reasoning_mode: str = "off",  # off, nbl, navigate, session, bc, all, file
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

    result = ExperimentResult(task_id, param_name, param_value, model, reasoning_mode)

    # Load reasoning config for this experiment run
    reasoning_config = load_reasoning_config(reasoning_mode)
    # Add task complexity for adaptive reasoning modes
    if reasoning_config.get("adaptive_mode") or reasoning_config.get("task_complexity_aware"):
        task_prompt = TASKS.get(task_id, {}).get("prompt", "")
        reasoning_config["task_complexity"] = detect_task_complexity(task_prompt)
    # For dual_mode or smart_mode: set initial mode based on task complexity
    if reasoning_config.get("dual_mode") or reasoning_config.get("smart_mode"):
        task_prompt = TASKS.get(task_id, {}).get("prompt", "")
        initial_complexity = detect_task_complexity(task_prompt)
        reasoning_config["current_mode"] = "complex" if initial_complexity == "complex" else "simple"
        reasoning_config["task_complexity"] = initial_complexity
    # Initialize history tracking for history-aware reasoning
    reasoning_config["short_term_history"] = []
    reasoning_config["chain_data"] = {}
    execute_tool_call._reasoning_config = reasoning_config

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

    # ─── EML v3: Enrich system prompt with learned leaf types & pheromone hints
    enriched_prompt = sys_prompt
    # Add working directory context to prevent agent cd confusion
    project_root = os.path.abspath(os.path.join(script_dir, ".."))
    enriched_prompt += f"\n\nYour working directory is {project_root}. All file paths are relative to this directory."
    try:
        store = CoordinateStore(DATABASE_PATH)
        # Load top leaf types
        top_leaves = store.get_top_leaf_types(limit=3)
        if top_leaves:
            leaf_section = "\n\n[Your Evolved Tools]\nYou have previously invented these effective operations:\n"
            for leaf in top_leaves:
                leaf_section += f"- {leaf['name']} ({leaf['category']}): {leaf['description']}\n"
            enriched_prompt += leaf_section

        # Load pheromone routing hints for target file
        target_file = task.get("target_file", "")
        if target_file:
            routes = store.get_pheromone_routes(from_file=target_file, limit=3)
            if routes:
                route_section = "\n\n[Pheromone Routing]\nSuccessful paths from memory:\n"
                for route in routes:
                    route_section += f"- {route['source_label']} → {route['target_label']} (weight: {route['weight']:.1f})\n"
                enriched_prompt += route_section
        
        # Load historical experiment path suggestions (EML-based)
        pheromone = build_pheromone_routing(task_id)
        if pheromone:
            enriched_prompt += pheromone
        
        # ─── Phase 4 (Basic): EMLSymbolicRegressor Optimizer Hint ──────
        # Wire the stub predict() as a basic heuristic hint — will learn over time
        try:
            from eml_harness import EMLSymbolicRegressor
            regressor = EMLSymbolicRegressor()
            # Predict next operation based on current state (start of experiment)
            state_hint = regressor.predict([0, 0, 0, 0])  # files_read=0, edited=0, verifications=0, turn=0
            enriched_prompt += (
                f"\n\n[Optimizer Hint] Predicted next action for current state: {state_hint}. "
                f"Sequence guidance: navigate → edit_file → run_command → record_test"
            )
        except Exception:
            pass
    except Exception:
        pass  # Best-effort enrichment

    # Build conversation
    messages = [
        {"role": "system", "content": enriched_prompt},
        {"role": "user", "content": task["prompt"]},
    ]

    # Inject task reasoning for complex tasks (Layer D)
    # This helps the model understand WHAT to implement, not just HOW to navigate
    task_reasoning = build_task_reasoning(task_id, reasoning_config)
    if task_reasoning:
        messages.append({"role": "user", "content": f"Task analysis and guidance:{task_reasoning}"})
        messages.append({"role": "assistant", "content": "Understood. I'll follow this analysis carefully."})

    print(f"\n{'=' * 60}")
    print(f"EXPERIMENT: Task {task_id} ({task['name']})")
    print(f"Parameter: {param_name}={param_value}")
    print(f"Model: {model}")
    print(f"System prompt: {system_prompt}")
    print(f"Suggested next: {suggested_next}")
    print(f"{'=' * 60}\n")

    # Reset target file to original state before each single run
    if "target_file" in task:
        _reset_target_file(task["target_file"])

    # Set up bug-fix task: inject broken code + seed coordinate events
    _setup_bug_fix_task(task_id)

    # ─── Phase 3: Pre-load pheromone path for turn-by-turn guidance ───
    pheromone_path = _load_pheromone_path(task_id)
    execute_tool_call._pheromone_path = pheromone_path
    execute_tool_call._pheromone_position = 0
    execute_tool_call._pheromone_concurrency = 0
    if pheromone_path:
        print(f"  🧭 Pheromone path loaded: {' → '.join(pheromone_path[:8])}")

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

        # ─── Task Deadline Injection ────────────────────────────────
        # Deadline threshold depends on task complexity (explicit field or detected)
        target_file = task.get("target_file", "")
        has_recorded_edit = target_file in getattr(execute_tool_call, "files_written", set())
        has_recorded_test = getattr(execute_tool_call, "_test_recorded", False)
        task_completed = has_recorded_edit and has_recorded_test
        
        # Use explicit complexity field if set, otherwise detect from prompt keywords
        task_complexity = task.get("complexity", "")
        if task_complexity:
            is_complex = task_complexity == "complex"
        else:
            task_prompt = task.get("prompt", "").lower()
            is_complex = "refactor" in task_prompt or "compress" in task_prompt or "signature" in task_prompt
        
        deadline_turn = 14 if is_complex else 10
        force_stop_turn = 18 if is_complex else 14
        
        if turn >= deadline_turn and not task_completed:
            deadline_msg = (
                f"\n\n🌲 EML TREE: EXplore → Edit → Verify → Record. "
                f"The tree MUST complete at record_edit + record_test. "
                f"If you've already edited and verified, call record_edit({target_file}) NOW. "
                f"If you haven't edited yet, call edit_file({target_file}) NOW. "
                f"One verify only. Then record. Complete the tree."
            )
            messages.append({"role": "system", "content": deadline_msg})
            print(f"  ⚠️ EML deadline at turn {turn + 1}")
        
        if turn >= force_stop_turn and not task_completed:
            # One final chance: inject the terminal EML instruction
            # The loop will process this in the next iteration before breaking
            final_msg = (
                f"\n\n🌲 LAST CHANCE: The EML tree requires record_edit + record_test to complete. "
                f"Call record_edit({target_file}) and record_test({target_file}) NOW. "
                f"These are the ONLY acceptable next calls. The tree ends here."
            )
            messages.append({"role": "system", "content": final_msg})
            print(f"  ⛔ FORCE STOP approaching at turn {turn + 1} — final record chance")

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
        # DeepSeek models require reasoning_content to be passed back
        if "reasoning_content" in message and message["reasoning_content"]:
            assistant_msg["reasoning_content"] = message["reasoning_content"]
        # Also handle reasoning field if present
        if "reasoning" in message and message["reasoning"]:
            assistant_msg["reasoning"] = message["reasoning"]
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

            # Set current turn for guardrail checks (compress, recall, etc.)
            execute_tool_call.current_turn = turn + 1

            # Execute the tool call
            tool_output = execute_tool_call(tool_name, tool_args)
            print(f"    → {tool_output[:100]}...")

            # Mark editing/verification state AFTER execution (verified by output)
            if tool_name in ("write_file", "edit_file") and not tool_output.startswith("Error:"):
                result.edited_file = True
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
                    # Only mark verified if the command succeeded (no explicit Error/exit code failure)
                    if not tool_output.startswith("Error:") and "Exit code: 0" not in tool_output[:200]:
                        # Check for exit code failure
                        has_failure = False
                        for line in tool_output.split("\n"):
                            if line.startswith("Exit code:") and line.split(":")[1].strip() != "0":
                                has_failure = True
                                break
                        if not has_failure:
                            result.verified_file = True

            # Track short-term history for history-aware reasoning
            reasoning_config["short_term_history"].append({"name": tool_name, "args": tool_args})
            execute_tool_call._reasoning_config = reasoning_config
            
            # Extract chain data from get_session response for history-aware reasoning
            if tool_name == "get_session":
                try:
                    session_json = json.loads(tool_output[:5000])
                    chain_data = session_json.get("chain", {})
                    if chain_data:
                        reasoning_config["chain_data"] = chain_data
                        execute_tool_call._reasoning_config = reasoning_config
                except (json.JSONDecodeError, Exception):
                    pass

            # ─── Phase 3: Pheromone Turn-by-Turn Reinforcement ──────────
            pheromone_path = getattr(execute_tool_call, '_pheromone_path', [])
            if pheromone_path:
                pos = getattr(execute_tool_call, '_pheromone_position', 0)
                concurrency = getattr(execute_tool_call, '_pheromone_concurrency', 0)
                
                # Bidirectional search: find where the agent's current tool appears in the path
                # Look forward up to 3 positions (allows small reordering)
                # If not found, look backward (agent may have skipped and returned)
                forward_match = -1
                for i in range(pos, min(pos + 4, len(pheromone_path))):
                    if pheromone_path[i] == tool_name:
                        forward_match = i
                        break
                
                if forward_match >= 0:
                    # Tool matches somewhere in the expected forward path — advance to just past it
                    execute_tool_call._pheromone_position = forward_match + 1
                    execute_tool_call._pheromone_concurrency = 0
                else:
                    # Tool not found in next 3 expected positions
                    # Check if it's a known valid alternate (general exploration tools)
                    exploration_tools = {"targeted_grep", "partial_read", "read_file", "pin_search", "get_session"}
                    if tool_name in exploration_tools and concurrency < 3:
                        # Exploration is allowed — track but don't nudge yet
                        execute_tool_call._pheromone_concurrency = concurrency + 1
                    else:
                        # Deviation — inject path-recovery nudge with specific next steps
                        remaining = pheromone_path[pos:pos+4]
                        if remaining:
                            path_str = " → ".join(remaining)
                            expected = remaining[0]
                            nudge = (
                                f"[Pheromone Nudge] Path deviation. Expected: {expected}. "
                                f"You called '{tool_name}'. The proven path for this task is: {path_str}. "
                                f"Return to path: call {expected} next."
                            )
                            messages.append({"role": "system", "content": nudge})
                            print(f"    🧭 Pheromone nudge: expected {expected}, got {tool_name}")
                        # Don't advance position on mismatch — wait for agent to return to path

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
                    "content": tool_output[:1500],  # Truncate to avoid context overflow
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

        # Dual-mode/smart-mode escalation detection: check if simple task has become complex
        if (reasoning_config.get("dual_mode") or reasoning_config.get("smart_mode")) and reasoning_config.get("current_mode") == "simple":
            task_prompt = TASKS.get(task_id, {}).get("prompt", "")
            target_file = TASKS.get(task_id, {}).get("target_file", "")
            if detect_escalation(result.tool_calls, task_prompt, target_file):
                reasoning_config["current_mode"] = "complex"
                reasoning_config["escalation_detected"] = True
                execute_tool_call._reasoning_config = reasoning_config
                result.escalation_detected = True
                result.escalation_turn = turn + 1
                mode_label = "SMART" if reasoning_config.get("smart_mode") else "DUAL-MODE"
                print(f"  ⚡ {mode_label} ESCALATION: Switched from simple → complex reasoning at turn {turn + 1}")

    # If we exhausted turns, mark as incomplete
    if result.turns >= max_turns:
        result.completed_task = False

    # Mark as completed if the model called record_test after editing
    if result.verified_after_edit and result.edited_file:
        result.completed_task = True

    # ─── Self-Optimizing Prompt Tracking ────────────────────────
    # Record performance data for this reasoning mode
    try:
        performance_file = os.path.join(script_dir, "..", "data", "experiments", "prompt_performance.json")
        os.makedirs(os.path.dirname(performance_file), exist_ok=True)
        
        performance_data = {}
        if os.path.exists(performance_file):
            with open(performance_file, "r") as f:
                performance_data = json.load(f)
        
        mode = reasoning_mode
        if mode not in performance_data:
            performance_data[mode] = {
                "runs": [],
                "completions": 0,
                "total": 0,
                "avg_tokens": 0,
                "avg_turns": 0,
            }
        
        total_tokens = result.total_input_tokens + result.total_output_tokens
        performance_data[mode]["runs"].append({
            "completed": result.completed_task,
            "tokens": total_tokens,
            "turns": result.turns,
            "task_id": task_id,
            "timestamp": time.time(),
        })
        performance_data[mode]["total"] += 1
        if result.completed_task:
            performance_data[mode]["completions"] += 1
        
        # Update averages
        runs = performance_data[mode]["runs"]
        performance_data[mode]["avg_tokens"] = sum(r["tokens"] for r in runs) / len(runs)
        performance_data[mode]["avg_turns"] = sum(r["turns"] for r in runs) / len(runs)
        
        with open(performance_file, "w") as f:
            json.dump(performance_data, f, indent=2)
    except Exception:
        pass  # Best-effort tracking

    return result


def print_results(result: ExperimentResult):
    """Print experiment results in a readable format."""
    print(f"\n{'=' * 60}")
    print(f"EXPERIMENT RESULTS")
    print(f"{'=' * 60}")
    print(f"  Task: {result.task_id} — {result.task_name}")
    print(f"  Parameter: {result.param_name}={result.param_value}")
    print(f"  Model: {result.model}")
    print(f"  Reasoning: {result.reasoning_mode}")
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
            session_id=store.get_current_session_id(),
        )
        print(f"Result saved as PiN: {pin_id}")

        # Save to experiment_runs table for A/B analysis
        try:
            import uuid
            
            # ─── Phase 3: EML Tree Persistence ──────────────────────
            eml_tree_json = None
            try:
                from mcm_eml_bridge import MCMtoEMLConverter
                converter = MCMtoEMLConverter()
                eml_tree = converter.convert_sequence(result.tool_calls)
                if eml_tree:
                    eml_tree_json = json.dumps(eml_tree, indent=None, separators=(",", ":"))
                    print(f"  🌲 EML tree persisted ({len(result.tool_calls)} ops → {len(eml_tree_json)} chars)")
            except Exception:
                pass
            
            store.save_experiment_run(
                run_id=str(uuid.uuid4())[:8],
                task_id=result.task_id,
                task_name=result.task_name,
                config_name=result.param_value,
                model=result.model,
                completed=result.completion,
                turns=result.turns,
                input_tokens=result.total_input_tokens,
                output_tokens=result.total_output_tokens,
                reasoning_tokens=result.total_reasoning_tokens,
                navigate_rate=result.navigate_rate,
                verify_rate=result.verify_rate,
                tool_calls=result.tool_calls,
                eml_tree=eml_tree_json,
                session_id=store.get_current_session_id(),
            )
            print(f"Result saved to experiment_runs table")
        except Exception as e2:
            print(f"Warning: Could not save to experiment_runs: {e2}")
        # ─── Phase 3: Pheromone Trail Update ──────────────────
        _update_pheromone_trail(result, store)
        # ─── Dynamic Leaf Evolution ──────────────────────────
        analyze_and_evolve_leaves(result)
    except Exception as e:
        print(f"Warning: Could not save to PiN database: {e}")

    return filepath


def _update_pheromone_trail(result: ExperimentResult, store):
    """Update graph_edges with tool-sequence pheromone weights after experiment.
    
    On successful completion, compound weights of tool pairs used.
    On failure, decay weights. This builds a weighted graph of 
    successful tool sequences that turn-by-turn routing can query.
    """
    if not result.tool_calls or len(result.tool_calls) < 2:
        return
    
    tool_names = [tc["name"] for tc in result.tool_calls]
    success = result.completion
    
    for i in range(len(tool_names) - 1):
        src = tool_names[i]
        tgt = tool_names[i + 1]
        try:
            store.upsert_tool_sequence_edge(
                source_tool=src,
                target_tool=tgt,
                success=success,
                task_id=result.task_id,
            )
        except Exception:
            pass
    
    if success:
        print(f"  🧭 Pheromone trail updated: {len(tool_names)-1} tool edges reinforced")
    else:
        print(f"  🧭 Pheromone trail decayed: {len(tool_names)-1} tool edges weakened")


def analyze_and_evolve_leaves(result: ExperimentResult):
    """Analyze experiment tool sequence and auto-create leaf types from patterns.
    
    This is the EML evolution engine in action: instead of fixed thresholds,
    the system learns from each experiment and creates new capabilities.
    The agent can then choose to use these leaf types in future runs.
    """
    tool_names = [tc["name"] for tc in result.tool_calls]
    if not tool_names:
        return
    
    explore_tools = {"targeted_grep", "read_file", "partial_read"}
    verify_tools = {"run_command", "record_test", "record_edit"}
    
    try:
        store = CoordinateStore(DATABASE_PATH)
        
        # Count exploration before first edit
        first_edit_idx = next((i for i, n in enumerate(tool_names) if n == "edit_file"), -1)
        if first_edit_idx > 0:
            explore_count = sum(1 for n in tool_names[:first_edit_idx] if n in explore_tools)
            
            # Pattern: excessive exploration (4+ explore tools before edit)
            if explore_count >= 4 and not result.completion:
                store.register_leaf_type(
                    name="edit_after_3_explores",
                    required_fields=["file", "old_text", "new_text"],
                    category="recover",
                    description=f"Stop exploring after 3 tools and edit. Task {result.task_id} failed with {explore_count} explores before edit.",                )
                print(f"  🌱 Evolved leaf: 'edit_after_3_explores' (task {result.task_id} failed with {explore_count} explores)")
        
        # Pattern: successful workflow — create template leaf
        if result.completion and len(tool_names) <= 10:
            workflow_name = f"workflow_{result.task_id.lower()}"
            # Check if this is a better workflow than previously stored
            existing = store.get_leaf_types(limit=1)
            existing_tokens = 999999
            for lf in existing:
                if lf.get("name") == workflow_name:
                    existing_tokens = lf.get("success_rate", 0) * 100000
            
            if result.total_input_tokens < existing_tokens:
                store.register_leaf_type(
                    name=workflow_name,
                    required_fields=["file"],
                    category="template",
                    description=f"Successful {result.task_id} workflow ({result.turns}t/{result.total_input_tokens}tk): {' → '.join(tool_names[:6])}",                )
                print(f"  🌱 Evolved leaf: '{workflow_name}' ({result.turns}t/{result.total_input_tokens}tk)")
        
        # Pattern: compress loop — agent compressed before editing
        if "mcm_compress" in tool_names:
            compress_idx = tool_names.index("mcm_compress")
            has_edited_before = any(n == "edit_file" for n in tool_names[:compress_idx])
            if not has_edited_before and not result.completion:
                store.register_leaf_type(
                    name="edit_before_compress",
                    required_fields=["file"],
                    category="recover",
                    description=f"Edit the target file before calling mcm_compress. Compressing early wastes turns.",                )
                print(f"  🌱 Evolved leaf: 'edit_before_compress' (compress before edit on task {result.task_id})")
    
    except Exception as e:
        pass  # Best-effort evolution


# ─── Output Quality Verification ──────────────────────────────


def verify_output_quality(task_id: str) -> Dict[str, Any]:
    """Verify the actual output quality of a completed task.
    
    Returns a dict with:
    - syntax_ok: bool — does the file parse without errors?
    - functional_ok: bool — does the new/modified function work correctly?
    - backward_compat: bool — do existing functions still work? (for refactor tasks)
    - details: str — human-readable summary
    """
    task = TASKS.get(task_id, {})
    target_file = task.get("target_file", "")
    if not target_file:
        return {"syntax_ok": False, "functional_ok": False, "backward_compat": False, "details": "No target file"}
    
    full_path = os.path.join(script_dir, "..", target_file)
    result = {"syntax_ok": False, "functional_ok": False, "backward_compat": False, "details": ""}
    
    # 1. Syntax check
    try:
        with open(full_path, "r") as f:
            content = f.read()
        compile(content, full_path, "exec")
        result["syntax_ok"] = True
    except SyntaxError as e:
        result["details"] = f"Syntax error: {e}"
        return result
    
    # 2. Import check
    module_name = target_file.replace("/", ".").replace(".py", "")
    try:
        import_cmd = f"import importlib; m = importlib.import_module('{module_name}')"
        subprocess.run(
            ["python3", "-c", import_cmd],
            capture_output=True, text=True, timeout=10,
            cwd=os.path.join(script_dir, ".."),
        )
    except Exception as e:
        result["details"] = f"Import error: {e}"
        return result
    
    # 3. Task-specific functional verification
    if task_id == "S" or task_id == "J":
        # find_users_by_city should exist and work
        verify_cmd = (
            "python3 -c \""
            "from bootstrap.target_large import Store, User, ShippingAddress; "
            "s = Store(); "
            "result = s.find_users_by_city('New York'); "
            "assert isinstance(result, list), f'Expected list, got {type(result)}'; "
            "result2 = s.find_users_by_city('CHICAGO'); "
            "assert isinstance(result2, list), f'Expected list for no-match, got {type(result2)}'; "
            "print('PASS: find_users_by_city works correctly')"
            "\""
        )
    elif task_id == "V":
        # get_products_by_category should accept sort_by, descending, limit params
        verify_cmd = (
            "python3 -c \""
            "from bootstrap.target_large import Store; "
            "s = Store(); "
            "r1 = s.get_products_by_category('electronics'); "
            "assert isinstance(r1, list), f'Basic call failed: {type(r1)}'; "
            "r2 = s.get_products_by_category('electronics', sort_by='name'); "
            "assert isinstance(r2, list), f'sort_by=name failed: {type(r2)}'; "
            "r3 = s.get_products_by_category('electronics', sort_by='price', descending=True); "
            "assert isinstance(r3, list), f'sort_by=price desc failed: {type(r3)}'; "
            "r4 = s.get_products_by_category('electronics', limit=2); "
            "assert len(r4) <= 2, f'limit=2 failed: got {len(r4)}'; "
            "print('PASS: get_products_by_category refactor works with backward compat')"
            "\""
        )
    elif task_id == "T" or task_id == "K" or task_id == "X":
        # search_products should accept new params and maintain backward compat
        verify_cmd = (
            "python3 -c \""
            "from bootstrap.target_large import Store; "
            "s = Store(); "
            "r1 = s.search_products('laptop'); "
            "assert isinstance(r1, list), f'Old sig failed: {type(r1)}'; "
            "r2 = s.search_products('laptop', sort_by='name'); "
            "assert isinstance(r2, list), f'sort_by=name failed: {type(r2)}'; "
            "r3 = s.search_products('laptop', sort_by='price', descending=True); "
            "assert isinstance(r3, list), f'sort_by=price desc failed: {type(r3)}'; "
            "print('PASS: search_products refactor works with backward compat')"
            "\""
        )
    elif task_id == "G":
        # find_by_name should exist and work
        verify_cmd = (
            "python3 -c \""
            "from bootstrap.target_medium import Item, find_by_name; "
            "items = [Item('Apple', 1.0, 'fruit'), Item('Banana', 0.5, 'fruit'), Item('Apricot', 2.0, 'fruit')]; "
            "result = find_by_name(items, 'ap'); "
            "assert len(result) == 2, f'Expected 2, got {len(result)}'; "
            "print('PASS: find_by_name works')"
            "\""
        )
    elif task_id == "H" or task_id == "N" or task_id == "O":
        # validate_item should return dict with is_valid and errors
        verify_cmd = (
            "python3 -c \""
            "from bootstrap.target_medium import validate_item; "
            "result = validate_item({'name': 'test', 'value': 1.0, 'category': 'cat'}); "
            "assert isinstance(result, dict), f'Expected dict, got {type(result)}'; "
            "assert 'is_valid' in result, f'Missing is_valid key'; "
            "assert 'errors' in result, f'Missing errors key'; "
            "print('PASS: validate_item returns dict with is_valid and errors')"
            "\""
        )
    else:
        # Generic: just check syntax and import
        verify_cmd = f"python3 -c \"import {module_name}; print('PASS: module imports')\""
    
    try:
        proc = subprocess.run(
            verify_cmd, shell=True, capture_output=True, text=True, timeout=15,
            cwd=os.path.join(script_dir, ".."),
        )
        if "PASS" in proc.stdout:
            result["functional_ok"] = True
            result["details"] = proc.stdout.strip()
        else:
            result["details"] = f"Functional test failed: {proc.stdout[:200]} {proc.stderr[:200]}"
    except subprocess.TimeoutExpired:
        result["details"] = "Functional test timed out"
    except Exception as e:
        result["details"] = f"Functional test error: {e}"
    
    # 4. Backward compatibility check (for refactor tasks)
    if task_id in ("T", "K", "H", "N", "O", "R", "V"):
        # Check that existing methods still work
        if task_id in ("T", "K", "R", "V"):
            compat_cmd = (
                "python3 -c \""
                "from bootstrap.target_large import Store; "
                "s = Store(); "
                "r = s.search_products('test'); "
                "assert isinstance(r, list), f'Backward compat broken: {type(r)}'; "
                "r2 = s.get_products_by_category('electronics'); "
                "assert isinstance(r2, list), f'get_products_by_category backward compat broken: {type(r2)}'; "
                "print('PASS: backward compat OK')"
                "\""
            )
        else:
            compat_cmd = (
                "python3 -c \""
                "from bootstrap.target_medium import validate_item; "
                "result = validate_item({'name': 'x', 'value': 1.0, 'category': 'y'}); "
                "print('PASS: backward compat OK')"
                "\""
            )
        try:
            proc = subprocess.run(
                compat_cmd, shell=True, capture_output=True, text=True, timeout=15,
                cwd=os.path.join(script_dir, ".."),
            )
            if "PASS" in proc.stdout:
                result["backward_compat"] = True
            else:
                result["details"] += f" | Backward compat failed: {proc.stderr[:200]}"
        except Exception:
            pass
    
    return result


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


# ─── Optimized Experiment Runner ────────────────────────────────


def run_optimized_experiment(
    tasks: List[str] = None,
    reasoning_modes: List[str] = None,
    model: str = MINIMAX_MODEL,
    base_url: str = None,
    max_turns: int = 20,
    reps: int = 1,
) -> List[Dict]:
    """Run optimized experiments comparing only effective reasoning modes.
    
    Tests only configs that produced results in previous experiments:
    - off (baseline)
    - all (best on simple tasks)
    - adaptive (first attempt)
    - adaptive_v2 (decision-surfacing + task-complexity)
    - adaptive_v3 (coherent guidance for simple + decision-surfacing for complex)
    
    Adds output quality verification after each run.
    """
    if tasks is None:
        tasks = ["S", "T"]
    if reasoning_modes is None:
        reasoning_modes = ["off", "all", "adaptive", "adaptive_v2", "adaptive_v3"]
    if base_url is None:
        base_url = DEFAULT_BASE_URL if model == DEFAULT_MODEL else None

    all_results = []
    
    for rep in range(reps):
        for task_id in tasks:
            for mode in reasoning_modes:
                print(f"\n{'=' * 70}")
                print(f"OPTIMIZED EXPERIMENT: Rep {rep+1}/{reps}, Task {task_id}, Reasoning: {mode}")
                print(f"{'=' * 70}")
                
                # Reset target file
                task = TASKS.get(task_id)
                if task and "target_file" in task:
                    _reset_target_file(task["target_file"])
                
                # Reset re-read counter
                if hasattr(execute_tool_call, "files_read_count"):
                    execute_tool_call.files_read_count = {}
                
                # Run experiment
                result = run_experiment(
                    task_id=task_id,
                    model=model,
                    base_url=base_url,
                    system_prompt="prescriptive",
                    max_turns=max_turns,
                    reasoning_mode=mode,
                )
                
                # Verify output quality
                quality = verify_output_quality(task_id)
                result.quality_syntax = quality["syntax_ok"]
                result.quality_functional = quality["functional_ok"]
                result.quality_backward_compat = quality["backward_compat"]
                result.quality_details = quality["details"]
                
                print_results(result)
                print(f"\n  OUTPUT QUALITY:")
                print(f"    Syntax OK:       {'✅' if result.quality_syntax else '❌'}")
                print(f"    Functional OK:   {'✅' if result.quality_functional else '❌'}")
                print(f"    Backward Compat: {'✅' if result.quality_backward_compat else '❌' if task_id in ('T', 'K', 'H', 'N', 'O', 'R', 'V') else 'N/A'}")
                print(f"    Details:         {result.quality_details[:100]}")
                
                save_result(result)
                all_results.append(result.to_dict())
                
                # Reset target file for next run
                if task and "target_file" in task:
                    _reset_target_file(task["target_file"])

    # Print summary table
    print(f"\n{'=' * 70}")
    print(f"OPTIMIZED EXPERIMENT SUMMARY")
    print(f"{'=' * 70}")
    print(f"{'Config':<15} {'Task':<5} {'Turns':<7} {'InpTok':<9} {'Compl':<6} {'Syn':<4} {'Func':<5} {'BComp':<5} {'Esc':<4}")
    print(f"{'-'*70}")
    
    for r in all_results:
        mode = r["reasoning_mode"]
        task = r["task_id"]
        turns = r["turns"]
        inp_tok = r["total_input_tokens"]
        compl = "✅" if r["completion"] else "❌"
        syn = "✅" if r["quality_syntax"] else "❌"
        func = "✅" if r["quality_functional"] else "❌"
        bcomp = "✅" if r["quality_backward_compat"] else ("N/A" if task not in ("T", "K", "H", "N", "O", "R", "V") else "❌")
        esc = "⚡" if r.get("escalation_detected") else "-"
        print(f"{mode:<15} {task:<5} {turns:<7} {inp_tok:<9} {compl:<6} {syn:<4} {func:<5} {bcomp:<5} {esc:<4}")
    
    # Aggregate by config
    print(f"\n{'=' * 70}")
    print(f"AGGREGATE BY CONFIG (averages across tasks)")
    print(f"{'=' * 70}")
    for mode in reasoning_modes:
        mode_results = [r for r in all_results if r["reasoning_mode"] == mode]
        if not mode_results:
            continue
        avg_turns = sum(r["turns"] for r in mode_results) / len(mode_results)
        avg_tokens = sum(r["total_input_tokens"] for r in mode_results) / len(mode_results)
        completion_rate = sum(1 for r in mode_results if r["completion"]) / len(mode_results)
        func_rate = sum(1 for r in mode_results if r["quality_functional"]) / len(mode_results)
        print(f"  {mode:<15} avg_turns={avg_turns:.1f}  avg_tokens={avg_tokens:,.0f}  completion={completion_rate:.0%}  functional={func_rate:.0%}")
    
    return all_results


def run_refined_experiment(
    tasks: List[str] = None,
    reasoning_modes: List[str] = None,
    model: str = MINIMAX_MODEL,
    base_url: str = None,
    max_turns: int = 20,
    reps: int = 3,
) -> List[Dict]:
    """Run refined experiments with multiple reps for statistical significance.
    
    Tests only the most promising configs from previous experiments:
    - off (baseline)
    - all (best for complex tasks)
    - adaptive (decision-weighted)
    - dual_mode (best for simple tasks)
    - smart (dual_mode for simple, all for complex)
    
    Runs multiple reps per config and calculates mean/std for turns and tokens.
    """
    if tasks is None:
        tasks = ["S", "T"]
    if reasoning_modes is None:
        reasoning_modes = ["off", "smart", "quality"]
    if base_url is None:
        base_url = DEFAULT_BASE_URL if model == DEFAULT_MODEL else None

    all_results = []
    
    for rep in range(reps):
        for task_id in tasks:
            for mode in reasoning_modes:
                print(f"\n{'=' * 70}")
                print(f"REFINED EXPERIMENT: Rep {rep+1}/{reps}, Task {task_id}, Reasoning: {mode}")
                print(f"{'=' * 70}")
                
                # Reset target file
                task = TASKS.get(task_id)
                if task and "target_file" in task:
                    _reset_target_file(task["target_file"])
                
                # Reset re-read counter
                if hasattr(execute_tool_call, "files_read_count"):
                    execute_tool_call.files_read_count = {}
                
                # Run experiment
                result = run_experiment(
                    task_id=task_id,
                    model=model,
                    base_url=base_url,
                    system_prompt="prescriptive",
                    max_turns=max_turns,
                    reasoning_mode=mode,
                )
                
                # Verify output quality
                quality = verify_output_quality(task_id)
                result.quality_syntax = quality["syntax_ok"]
                result.quality_functional = quality["functional_ok"]
                result.quality_backward_compat = quality["backward_compat"]
                result.quality_details = quality["details"]
                
                print_results(result)
                print(f"\n  OUTPUT QUALITY:")
                print(f"    Syntax OK:       {'✅' if result.quality_syntax else '❌'}")
                print(f"    Functional OK:   {'✅' if result.quality_functional else '❌'}")
                print(f"    Backward Compat: {'✅' if result.quality_backward_compat else '❌' if task_id in ('T', 'K', 'H', 'N', 'O', 'R', 'V') else 'N/A'}")
                print(f"    Details:         {result.quality_details[:100]}")
                
                save_result(result)
                all_results.append(result.to_dict())
                
                # Reset target file for next run
                if task and "target_file" in task:
                    _reset_target_file(task["target_file"])

    # Print detailed results table
    print(f"\n{'=' * 90}")
    print(f"REFINED EXPERIMENT RESULTS ({reps} rep(s))")
    print(f"{'=' * 90}")
    print(f"{'Config':<15} {'Task':<5} {'Rep':<4} {'Turns':<7} {'InpTok':<9} {'Compl':<6} {'Syn':<4} {'Func':<5} {'BComp':<5} {'Esc':<4}")
    print(f"{'-'*90}")
    
    for r in all_results:
        mode = r["reasoning_mode"]
        task = r["task_id"]
        rep_num = all_results.index(r) + 1
        turns = r["turns"]
        inp_tok = r["total_input_tokens"]
        compl = "✅" if r["completion"] else "❌"
        syn = "✅" if r["quality_syntax"] else "❌"
        func = "✅" if r["quality_functional"] else "❌"
        bcomp = "✅" if r["quality_backward_compat"] else ("N/A" if task not in ("T", "K", "H", "N", "O", "R", "V") else "❌")
        esc = "⚡" if r.get("escalation_detected") else "-"
        print(f"{mode:<15} {task:<5} {rep_num:<4} {turns:<7} {inp_tok:<9} {compl:<6} {syn:<4} {func:<5} {bcomp:<5} {esc:<4}")
    
    # Aggregate by config × task with mean and std
    print(f"\n{'=' * 90}")
    print(f"AGGREGATE BY CONFIG × TASK (mean ± std)")
    print(f"{'=' * 90}")
    print(f"{'Config':<15} {'Task':<5} {'Reps':<5} {'Avg Turns':<12} {'Std Turns':<10} {'Avg Tokens':<12} {'Std Tokens':<12} {'Compl%':<7} {'Func%':<7}")
    print(f"{'-'*90}")
    
    for mode in reasoning_modes:
        for task_id in tasks:
            key_results = [r for r in all_results if r["reasoning_mode"] == mode and r["task_id"] == task_id]
            if not key_results:
                continue
            n = len(key_results)
            turns_list = [r["turns"] for r in key_results]
            tokens_list = [r["total_input_tokens"] for r in key_results]
            completion_rate = sum(1 for r in key_results if r["completion"]) / n
            func_rate = sum(1 for r in key_results if r["quality_functional"]) / n
            
            avg_turns = sum(turns_list) / n
            std_turns = (sum((t - avg_turns)**2 for t in turns_list) / n) ** 0.5 if n > 1 else 0
            avg_tokens = sum(tokens_list) / n
            std_tokens = (sum((t - avg_tokens)**2 for t in tokens_list) / n) ** 0.5 if n > 1 else 0
            
            print(f"{mode:<15} {task_id:<5} {n:<5} {avg_turns:<12.1f} {std_turns:<10.1f} {avg_tokens:<12,.0f} {std_tokens:<12,.0f} {completion_rate:<7.0%} {func_rate:<7.0%}")
    
    # Overall aggregate by config
    print(f"\n{'=' * 90}")
    print(f"OVERALL AGGREGATE BY CONFIG (all tasks, all reps)")
    print(f"{'=' * 90}")
    for mode in reasoning_modes:
        mode_results = [r for r in all_results if r["reasoning_mode"] == mode]
        if not mode_results:
            continue
        n = len(mode_results)
        turns_list = [r["turns"] for r in mode_results]
        tokens_list = [r["total_input_tokens"] for r in mode_results]
        completion_rate = sum(1 for r in mode_results if r["completion"]) / n
        func_rate = sum(1 for r in mode_results if r["quality_functional"]) / n
        
        avg_turns = sum(turns_list) / n
        std_turns = (sum((t - avg_turns)**2 for t in turns_list) / n) ** 0.5 if n > 1 else 0
        avg_tokens = sum(tokens_list) / n
        std_tokens = (sum((t - avg_tokens)**2 for t in tokens_list) / n) ** 0.5 if n > 1 else 0
        
        print(f"  {mode:<15} avg_turns={avg_turns:.1f}±{std_turns:.1f}  avg_tokens={avg_tokens:,.0f}±{std_tokens:,.0f}  completion={completion_rate:.0%}  functional={func_rate:.0%}")
    
    return all_results


def run_bug_fix_experiment(
    reasoning_modes: List[str] = None,
    model: str = MINIMAX_MODEL,
    base_url: str = None,
    max_turns: int = 20,
    reps: int = 3,
) -> List[Dict]:
    """Run bug-fix experiment: agent must fix a broken function using coordinate events.
    
    This tests whether coordinate events help the agent identify and fix a bug
    faster than re-discovering it from scratch. The experiment:
    1. Sets up a broken version of search_products (missing descending param)
    2. Seeds coordinate events from a "previous session" that edited and failed
    3. Seeds PiN decisions describing what went wrong
    4. Measures: turns, tokens, and whether the agent uses events to skip re-discovery
    
    Key metric: "reasoning efficiency" — tokens from first reasoning injection to completion,
    not total tokens. This measures whether events help the agent reason faster.
    """
    if reasoning_modes is None:
        reasoning_modes = ["off", "smart", "smart_events"]
    if base_url is None:
        base_url = DEFAULT_BASE_URL if model == DEFAULT_MODEL else None
    
    all_results = []
    
    for rep in range(reps):
        for mode in reasoning_modes:
            print(f"\n{'=' * 70}")
            print(f"BUG-FIX EXPERIMENT: Rep {rep+1}/{reps}, Reasoning: {mode}")
            print(f"{'=' * 70}")
            
            # Clear previous bug-fix events
            _clear_bug_fix_events()
            
            # Set up broken file + seed events (only for smart_events)
            if mode == "smart_events":
                _setup_bug_fix_task("X", seed_events=True)
            else:
                # For off and smart: set up broken file but NO seeded events
                # This tests whether events help — without events, agent must discover bug from scratch
                _setup_bug_fix_task("X", seed_events=False)
            
            # Reset re-read counter
            if hasattr(execute_tool_call, "files_read_count"):
                execute_tool_call.files_read_count = {}
            
            # Run experiment
            result = run_experiment(
                task_id="X",
                model=model,
                base_url=base_url,
                system_prompt="prescriptive",
                max_turns=max_turns,
                reasoning_mode=mode,
            )
            
            # Verify output quality
            quality = verify_output_quality("X")
            result.quality_syntax = quality["syntax_ok"]
            result.quality_functional = quality["functional_ok"]
            result.quality_backward_compat = quality["backward_compat"]
            result.quality_details = quality["details"]
            
            print_results(result)
            print(f"\n  OUTPUT QUALITY:")
            print(f"    Syntax OK:       {'✅' if result.quality_syntax else '❌'}")
            print(f"    Functional OK:   {'✅' if result.quality_functional else '❌'}")
            print(f"    Backward Compat: {'✅' if result.quality_backward_compat else '❌'}")
            print(f"    Details:         {result.quality_details[:100]}")
            
            save_result(result)
            all_results.append(result.to_dict())
            
            # Reset target file for next run
            _reset_target_file("bootstrap/target_large.py")
            _clear_bug_fix_events()
    
    # Print detailed results table
    print(f"\n{'=' * 90}")
    print(f"BUG-FIX EXPERIMENT RESULTS ({reps} rep(s))")
    print(f"{'=' * 90}")
    print(f"{'Config':<15} {'Rep':<4} {'Turns':<7} {'InpTok':<9} {'Compl':<6} {'Syn':<4} {'Func':<5} {'BComp':<5}")
    print(f"{'-'*70}")
    
    for r in all_results:
        mode = r["reasoning_mode"]
        rep_num = all_results.index(r) + 1
        turns = r["turns"]
        inp_tok = r["total_input_tokens"]
        compl = "✅" if r["completion"] else "❌"
        syn = "✅" if r["quality_syntax"] else "❌"
        func = "✅" if r["quality_functional"] else "❌"
        bcomp = "✅" if r["quality_backward_compat"] else "❌"
        print(f"{mode:<15} {rep_num:<4} {turns:<7} {inp_tok:<9} {compl:<6} {syn:<4} {func:<5} {bcomp:<5}")
    
    # Aggregate by config with mean and std
    print(f"\n{'=' * 90}")
    print(f"AGGREGATE BY CONFIG (mean ± std)")
    print(f"{'=' * 90}")
    print(f"{'Config':<15} {'Reps':<5} {'Avg Turns':<12} {'Std Turns':<10} {'Avg Tokens':<12} {'Std Tokens':<12} {'Compl%':<7} {'Func%':<7} {'BComp%':<7}")
    print(f"{'-'*90}")
    
    for mode in reasoning_modes:
        key_results = [r for r in all_results if r["reasoning_mode"] == mode]
        if not key_results:
            continue
        n = len(key_results)
        turns_list = [r["turns"] for r in key_results]
        tokens_list = [r["total_input_tokens"] for r in key_results]
        completion_rate = sum(1 for r in key_results if r["completion"]) / n
        func_rate = sum(1 for r in key_results if r["quality_functional"]) / n
        bcomp_rate = sum(1 for r in key_results if r["quality_backward_compat"]) / n
        
        avg_turns = sum(turns_list) / n
        std_turns = (sum((t - avg_turns)**2 for t in turns_list) / n) ** 0.5 if n > 1 else 0
        avg_tokens = sum(tokens_list) / n
        std_tokens = (sum((t - avg_tokens)**2 for t in tokens_list) / n) ** 0.5 if n > 1 else 0
        
        print(f"{mode:<15} {n:<5} {avg_turns:<12.1f} {std_turns:<10.1f} {avg_tokens:<12,.0f} {std_tokens:<12,.0f} {completion_rate:<7.0%} {func_rate:<7.0%} {bcomp_rate:<7.0%}")
    
    return all_results


def _reset_target_file(filepath: str):
    """Reset a target file to its original state using .baseline file (primary) or git (fallback)."""
    # Primary: copy from .baseline file (clean, hand-curated baseline)
    baseline_path = filepath.replace(".py", ".baseline")
    target_path = os.path.join(script_dir, "..", filepath)
    if os.path.exists(baseline_path) and os.path.getsize(baseline_path) > 0:
        import shutil
        shutil.copy2(baseline_path, target_path)
        print(f"  Reset {filepath} from {baseline_path}")
        return

    # Fallback: git methods (committed HEAD may be polluted)
    cwd = os.path.join(script_dir, "..")
    try:
        result = subprocess.run(
            ["git", "checkout", "HEAD", "--", filepath],
            capture_output=True,
            text=True,
            timeout=10,
            cwd=cwd,
        )
        if result.returncode == 0:
            print(f"  Reset {filepath} from git HEAD")
            return
        result = subprocess.run(
            ["git", "checkout", "--", filepath],
            capture_output=True,
            text=True,
            timeout=10,
            cwd=cwd,
        )
        if result.returncode == 0:
            print(f"  Reset {filepath} from git staged")
            return
        result = subprocess.run(
            ["git", "restore", "--staged", "--worktree", filepath],
            capture_output=True,
            text=True,
            timeout=10,
            cwd=cwd,
        )
        if result.returncode == 0:
            print(f"  Reset {filepath} from git restore")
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
    reasoning_mode: str = "off",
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
                    reasoning_mode=reasoning_mode,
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
    reasoning_mode: str = "off",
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
                    reasoning_mode=reasoning_mode,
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
                        session_id=store.get_current_session_id(),
                    )
                elif tc["name"] in ("write_file", "edit_file"):
                    store.chain_append(
                        thread_id=f"immortus:thread-phase1-{task_id}",
                        result="completed",
                        coords_from=["context", "toolpath"],
                        coords_to=["conduct"],
                        insight=f"edit_completed:{target_file}",
                        session_id=store.get_current_session_id(),
                    )
                elif tc["name"] == "record_test":
                    store.chain_append(
                        thread_id=f"immortus:thread-phase1-{task_id}",
                        result="completed",
                        coords_from=["conduct"],
                        coords_to=["domain"],
                        insight=f"test_verified:{target_file}",
                        session_id=store.get_current_session_id(),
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
        "--optimized",
        action="store_true",
        help="Run optimized experiment: only effective configs with output quality verification",
    )
    parser.add_argument(
        "--optimized-modes",
        type=str,
        default="off,adaptive,dual_mode",
        help="Comma-separated reasoning modes for optimized experiment (default: off,adaptive,dual_mode)",
    )
    parser.add_argument(
        "--optimized-tasks",
        type=str,
        default="S,T",
        help="Comma-separated task IDs for optimized experiment (default: S,T)",
    )
    parser.add_argument(
        "--optimized-reps",
        type=int,
        default=1,
        help="Number of repetitions per config in optimized experiment (default: 1)",
    )
    parser.add_argument(
        "--refined",
        action="store_true",
        help="Run refined experiment: multiple reps with statistical analysis (mean ± std)",
    )
    parser.add_argument(
        "--refined-modes",
        type=str,
        default="off,smart,quality",
        help="Comma-separated reasoning modes for refined experiment (default: off,smart,quality)",
    )
    parser.add_argument(
        "--refined-tasks",
        type=str,
        default="S,T",
        help="Comma-separated task IDs for refined experiment (default: S,T)",
    )
    parser.add_argument(
        "--refined-reps",
        type=int,
        default=3,
        help="Number of repetitions per config in refined experiment (default: 3)",
    )
    parser.add_argument(
        "--bug-fix",
        action="store_true",
        help="Run bug-fix experiment: agent must fix broken search_products using coordinate events from previous session",
    )
    parser.add_argument(
        "--bug-fix-modes",
        type=str,
        default="off,smart,smart_events",
        help="Comma-separated reasoning modes for bug-fix experiment (default: off,smart,smart_events)",
    )
    parser.add_argument(
        "--bug-fix-reps",
        type=int,
        default=3,
        help="Number of repetitions per config in bug-fix experiment (default: 3)",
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
    parser.add_argument(
        "--reasoning",
        choices=["off", "nbl", "navigate", "session", "bc", "all", "adaptive", "adaptive_v2", "adaptive_v3", "dual_mode", "smart", "smart_events", "quality", "file"],
        default="off",
        help="Reasoning injection mode: off (baseline), nbl (Layer A), navigate (Layer B), session (Layer C), bc (B+C), all (A+B+C), adaptive (decision-weighted with completion gate), adaptive_v2 (decision-surfacing + task-complexity), adaptive_v3 (coherent guidance for simple + decision-surfacing for complex), dual_mode (starts simple, switches to complex on escalation), smart (dual_mode for simple tasks, all for complex tasks), smart_events (smart + coordinate event trail — injects actual decision history, not just PiN counts), quality (smart + task reasoning for complex tasks), file (read from behavior_primitives.json)",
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
        print("  Reasoning Injection:")
        print("    reasoning: off | nbl | navigate | session | bc | all | file")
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
            reasoning_mode=args.reasoning,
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
            reasoning_mode=args.reasoning,
        )
        return 0

    # Handle optimized experiment mode
    if args.optimized:
        tasks = args.optimized_tasks.split(",")
        modes = args.optimized_modes.split(",")
        results = run_optimized_experiment(
            tasks=tasks,
            reasoning_modes=modes,
            model=args.model,
            base_url=args.base_url if args.base_url != DEFAULT_BASE_URL else None,
            max_turns=args.max_turns,
            reps=args.optimized_reps,
        )
        return 0

    # Handle refined experiment mode
    if args.refined:
        tasks = args.refined_tasks.split(",")
        modes = args.refined_modes.split(",")
        results = run_refined_experiment(
            tasks=tasks,
            reasoning_modes=modes,
            model=args.model,
            base_url=args.base_url if args.base_url != DEFAULT_BASE_URL else None,
            max_turns=args.max_turns,
            reps=args.refined_reps,
        )
        return 0

    # Handle bug-fix experiment mode
    if args.bug_fix:
        modes = args.bug_fix_modes.split(",")
        results = run_bug_fix_experiment(
            reasoning_modes=modes,
            model=args.model,
            base_url=args.base_url if args.base_url != DEFAULT_BASE_URL else None,
            max_turns=args.max_turns,
            reps=args.bug_fix_reps,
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
        reasoning_mode=args.reasoning,
    )

    # Print and save results
    print_results(result)
    save_result(result, args.output_dir)

    return 0


if __name__ == "__main__":
    sys.exit(main())
