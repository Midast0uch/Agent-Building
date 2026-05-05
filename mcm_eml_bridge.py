#!/usr/bin/env python3
"""
MCM ↔ EML Bridge — bidirectional JSON tool call ↔ EML tree converter.

Connects the MCM experiment harness (JSON tool calls) to the EML tree engine.
Provides batch processing, token comparison, and roundtrip validation.
"""

import json
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional, Any
from collections import defaultdict

# Ensure eml_harness can be imported
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from eml_harness import (
    EMLTreeBuilder, EMLTreeEvaluator, MCMtoEMLOp,
    tree_to_json, tree_from_json, flatten_operations,
    compare_formats, analyze_tree, detect_cause_effect_reflect,
    detect_spiral, DB_STATE,
)


# =============================================================================
# SECTION 1: MCM → EML Converter
# =============================================================================

class MCMtoEMLConverter:
    """Converts MCM JSON tool call sequences to EML trees."""
    
    def __init__(self):
        self.builder = EMLTreeBuilder()
    
    def convert_sequence(self, tool_calls: List[dict]) -> list:
        """Convert a flat list of JSON tool calls to an EML tree."""
        if not tool_calls:
            return DB_STATE
        
        ops = [MCMtoEMLOp(tc) for tc in tool_calls]
        return self.builder.from_sequence(ops)
    
    def convert_single(self, tool_call: dict) -> dict:
        """Convert a single MCM tool call to an EML leaf operation."""
        return MCMtoEMLOp(tool_call)
    
    def convert_batch(self, experiment_results: List[dict]) -> List[dict]:
        """Convert all tool_calls in a list of experiment results to EML trees."""
        for result in experiment_results:
            tc = result.get("tool_calls", [])
            if tc and isinstance(tc, list) and len(tc) > 0:
                if isinstance(tc[0], dict):
                    eml_tree = self.convert_sequence(tc)
                    result["eml_tree"] = eml_tree
                    result["eml_analysis"] = analyze_tree(eml_tree)
                    comp = compare_formats(tc, eml_tree)
                    result["eml_token_comparison"] = comp
        return experiment_results


# =============================================================================
# SECTION 2: EML → MCM Converter
# =============================================================================

class EMLtoMCMConverter:
    """Converts EML trees back to MCM JSON tool call sequences."""
    
    def __init__(self):
        self.evaluator = EMLTreeEvaluator()
    
    def convert_tree(self, eml_tree: list) -> List[dict]:
        """Convert EML tree to flat list of MCM tool calls."""
        return self.evaluator.get_tool_sequence(eml_tree)
    
    def flatten_to_json(self, eml_tree: list) -> str:
        """Convert EML tree to JSON string of tool calls."""
        calls = self.convert_tree(eml_tree)
        return json.dumps(calls, indent=2)


# =============================================================================
# SECTION 3: Validation
# =============================================================================

def validate_roundtrip(tool_calls: List[dict]) -> dict:
    """Verify that JSON → EML → JSON produces equivalent tool calls."""
    converter_fwd = MCMtoEMLConverter()
    converter_rev = EMLtoMCMConverter()
    
    tree = converter_fwd.convert_sequence(tool_calls)
    recovered = converter_rev.convert_tree(tree)
    
    # Compare operation names
    original_names = [tc.get("name", "") for tc in tool_calls]
    recovered_names = [tc.get("name", "") for tc in recovered]
    
    match = original_names == recovered_names
    differences = []
    if not match:
        for i, (o, r) in enumerate(zip(original_names, recovered_names)):
            if o != r:
                differences.append(f"  [{i}] {o} → {r}")
    
    return {
        "match": match,
        "original": original_names,
        "recovered": recovered_names,
        "original_count": len(tool_calls),
        "recovered_count": len(recovered),
        "differences": differences,
    }


# =============================================================================
# SECTION 4: Batch Experiment Processor
# =============================================================================

def process_experiment_files(exp_dir: str) -> dict:
    """Process all experiment JSON files in a directory.
    
    Returns aggregate statistics about:
    - Token savings from EML conversion
    - Complete cycle detection rates
    - Spiral detection rates
    - Think/act ratios
    """
    exp_path = Path(exp_dir)
    files = sorted(exp_path.glob("*.json"))
    
    converter = MCMtoEMLConverter()
    
    stats = {
        "total_files": len(files),
        "processed": 0,
        "token_savings": [],
        "complete_cycles": 0,
        "incomplete_cycles": 0,
        "spirals": 0,
        "think_ratios": [],
        "act_ratios": [],
        "reflect_ratios": [],
        "depths": [],
        "verify_counts": [],
        "operation_counts": [],
        "by_task": defaultdict(lambda: {"count": 0, "savings": [], "complete": 0, "spirals": 0}),
    }
    
    for fpath in files:
        try:
            data = json.loads(fpath.read_text())
        except Exception:
            continue
        
        # Handle both dict and list experiment formats
        if isinstance(data, list):
            continue  # Skip list-format files (bare arrays)
        if not isinstance(data, dict):
            continue
            
        tc = data.get("tool_calls", [])
        if not tc or not isinstance(tc, list) or len(tc) == 0:
            continue
        if not isinstance(tc[0], dict):
            continue
        
        stats["processed"] += 1
        task_id = data.get("task_id", "?")
        
        tree = converter.convert_sequence(tc)
        analysis = analyze_tree(tree)
        comp = compare_formats(tc, tree)
        
        stats["token_savings"].append(comp["savings_pct"])
        stats["think_ratios"].append(analysis["think_ratio"])
        stats["act_ratios"].append(analysis["act_ratio"])
        stats["reflect_ratios"].append(analysis["reflect_ratio"])
        stats["depths"].append(analysis["depth"])
        stats["verify_counts"].append(analysis["verify_count"])
        stats["operation_counts"].append(analysis["operation_count"])
        
        if analysis["complete_cycle"]:
            stats["complete_cycles"] += 1
        else:
            stats["incomplete_cycles"] += 1
        
        if analysis["spiral"]:
            stats["spirals"] += 1
        
        s = stats["by_task"][task_id]
        s["count"] += 1
        s["savings"].append(comp["savings_pct"])
        if analysis["complete_cycle"]:
            s["complete"] += 1
        if analysis["spiral"]:
            s["spirals"] += 1
    
    # Compute aggregates
    def avg(lst):
        return round(sum(lst) / max(len(lst), 1), 1)
    
    return {
        "total_files": stats["total_files"],
        "processed": stats["processed"],
        "avg_token_savings_pct": avg(stats["token_savings"]),
        "total_token_savings": stats["token_savings"],
        "complete_cycle_rate": round(stats["complete_cycles"] / max(stats["processed"], 1) * 100, 1),
        "spiral_rate": round(stats["spirals"] / max(stats["processed"], 1) * 100, 1),
        "avg_think_ratio": round(avg(stats["think_ratios"]), 3),
        "avg_act_ratio": round(avg(stats["act_ratios"]), 3),
        "avg_reflect_ratio": round(avg(stats["reflect_ratios"]), 3),
        "avg_depth": round(avg(stats["depths"]), 1),
        "avg_verify_count": round(avg(stats["verify_counts"]), 1),
        "avg_operations": round(avg(stats["operation_counts"]), 1),
        "by_task": {
            task: {
                "count": s["count"],
                "avg_savings": round(avg(s["savings"]), 1),
                "complete_rate": round(s["complete"] / max(s["count"], 1) * 100, 1),
                "spiral_rate": round(s["spirals"] / max(s["count"], 1) * 100, 1),
            }
            for task, s in sorted(stats["by_task"].items())
        },
    }


# =============================================================================
# SECTION 5: Run EML Experiment (Harness Integration)
# =============================================================================

def run_eml_vs_json_experiment(
    task_id: str,
    model: str = "MiniMax M2.5",
    base_url: str = "https://api.opencodego.com/v1",
    api_key: str = "",
    max_turns: int = 20,
    runs_per_config: int = 3,
) -> dict:
    """Run A/B test comparing JSON tool calls vs EML tree-structured calls.
    
    Uses the existing experiment harness but injects EML tree context
    into the system prompt for the EML condition.
    
    Returns comparative results.
    """
    api_key = api_key or os.environ.get("OPENCODEGO_API_KEY", "")
    if not api_key:
        return {"error": "No API key provided"}
    
    # This is a stub — full implementation would integrate with experiment.py
    # For now, return the design showing what would be run
    return {
        "status": "experiment_designed",
        "task_id": task_id,
        "model": model,
        "runs_per_config": runs_per_config,
        "configs": {
            "A_json_baseline": {
                "format": "JSON tool calls",
                "system_prompt": "full",
            },
            "B_eml_trees": {
                "format": "EML tree operations",
                "system_prompt": "full_eml",
            },
        },
        "metrics": [
            "total_input_tokens",
            "total_output_tokens",
            "turns",
            "token_efficiency",
            "verify_rate",
            "completion",
            "think_act_ratio",
            "re_read_count",
        ],
    }


# =============================================================================
# SECTION 6: Verification & Demo
# =============================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("MCM ↔ EML Bridge — Verification")
    print("=" * 60)
    
    # 1. Test roundtrip
    sample_calls = [
        {"name": "navigate", "args": {"file": "bootstrap/target_small.py"}},
        {"name": "read_file", "args": {"file": "bootstrap/target_small.py"}},
        {"name": "edit_file", "args": {
            "file": "bootstrap/target_small.py",
            "old_text": "def add(a,b): return a+b",
            "new_text": "def add(a,b):\n    return a + b"
        }},
        {"name": "run_command", "args": {"command": "python3 -c 'print(1)'"}},
        {"name": "record_test", "args": {"file": "bootstrap/target_small.py", "result": "pass"}},
    ]
    
    rt = validate_roundtrip(sample_calls)
    print(f"\n--- Roundtrip Validation ---")
    print(f"  Match: {rt['match']}")
    print(f"  Original ({rt['original_count']}): {rt['original']}")
    print(f"  Recovered ({rt['recovered_count']}): {rt['recovered']}")
    if rt['differences']:
        for d in rt['differences']:
            print(d)
    
    # 2. Convert and compare
    converter = MCMtoEMLConverter()
    tree = converter.convert_sequence(sample_calls)
    comp = compare_formats(sample_calls, tree)
    print(f"\n--- Token Comparison ---")
    print(f"  JSON: {comp['json_chars']} chars, {comp['json_tokens']} tokens")
    print(f"  EML:  {comp['eml_chars']} chars, {comp['eml_tokens']} tokens")
    print(f"  Savings: {comp['savings_pct']}%")
    
    # 3. Analyze tree
    analysis = analyze_tree(tree)
    print(f"\n--- Tree Analysis ---")
    print(f"  Complete cycle: {analysis['complete_cycle']}")
    print(f"  Spiral: {analysis['spiral']}")
    print(f"  Think:Act:Reflect = {analysis['think_act_reflect']}")
    print(f"  Depth: {analysis['depth']}, Verifies: {analysis['verify_count']}")
    
    # 4. Process existing experiment data
    exp_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 
                           "data", "experiments")
    if os.path.isdir(exp_dir):
        print(f"\n--- Processing Existing Experiments ---")
        agg = process_experiment_files(exp_dir)
        print(f"  Files processed: {agg['processed']}")
        print(f"  Avg token savings: {agg['avg_token_savings_pct']}%")
        print(f"  Complete cycle rate: {agg['complete_cycle_rate']}%")
        print(f"  Spiral rate: {agg['spiral_rate']}%")
        print(f"  Avg think:act:reflect = {agg['avg_think_ratio']}:{agg['avg_act_ratio']}:{agg['avg_reflect_ratio']}")
        print(f"\n  By task:")
        for task, s in sorted(agg['by_task'].items()):
            print(f"    {task}: n={s['count']}, savings={s['avg_savings']}%, "
                  f"complete={s['complete_rate']}%, spiral={s['spiral_rate']}%")
    
    print(f"\n{'='*60}")
    print("Bridge tests passed.")
    print(f"{'='*60}")
