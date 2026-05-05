#!/usr/bin/env python3
"""
EML A/B Experiment Runner — Sequential 3x3 JSON vs EML on Task I

Runs 3 JSON baseline + 3 EML constraint experiments sequentially on Task I
using deepseek-v4-flash via OpenCode Go API.

Usage:
    python3 run_eml_ab_experiments.py
"""

import os
import sys
import json
import time
from datetime import datetime

# Set API credentials
os.environ["OPENCODE_API_KEY"] = "sk-d4ioU94EwCXxpVBYRKFTbIJ8tJAXF3tWaabSoJ6rXO4R0ALxDleDiXgDZ8ihVxPs"
os.environ["OPENCODE_BASE_URL"] = "https://opencode.ai/zen/go/v1"

script_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(script_dir, "bootstrap"))

from experiment import (
    run_experiment, ExperimentResult, 
    verify_output_quality, print_results, save_result,
    _reset_target_file
)

MODEL = "deepseek-v4-flash"
TASK = "I"
RUNS = 3
MAX_TURNS = 20


def run_single(task_id: str, config_name: str, run_num: int, eml_constraints: bool = False):
    """Run a single experiment."""
    print(f"\n{'='*70}")
    print(f"EXPERIMENT: Task {task_id} | Config: {config_name} | Run {run_num}/{RUNS}")
    print(f"Model: {MODEL} | EML constraints: {eml_constraints}")
    print(f"{'='*70}")
    
    # Reset target file
    task = run_experiment.__globals__['TASKS'].get(task_id)
    if task and "target_file" in task:
        _reset_target_file(task["target_file"])
    
    start = time.time()
    result = run_experiment(
        task_id=task_id,
        model=MODEL,
        base_url="https://opencode.ai/zen/go/v1",
        system_prompt="eml" if eml_constraints else "full",
        max_turns=MAX_TURNS,
        reasoning_mode="off",
        eml_constraints=eml_constraints,
    )
    elapsed = time.time() - start
    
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
    print(f"    Details:         {result.quality_details[:120]}")
    print(f"    Elapsed:         {elapsed:.1f}s")
    
    save_result(result)
    
    # Reset for next run
    if task and "target_file" in task:
        _reset_target_file(task["target_file"])
    
    return result


def analyze(results_json, results_eml):
    """Compare JSON vs EML results."""
    def avg(key, data):
        vals = [getattr(r, key, 0) for r in data]
        return sum(vals) / max(len(vals), 1)
    
    def pct_complete(data):
        return sum(1 for r in data if r.completion) / max(len(data), 1) * 100
    
    def verify_count(data):
        counts = []
        for r in data:
            count = sum(1 for tc in r.tool_calls if tc.get("name") == "run_command")
            counts.append(count)
        return sum(counts) / max(len(counts), 1)
    
    def re_read_count(data):
        counts = []
        for r in data:
            reads = [tc for tc in r.tool_calls if tc.get("name") == "read_file"]
            file_counts = {}
            for tc in reads:
                f = tc.get("args", {}).get("file", "")
                file_counts[f] = file_counts.get(f, 0) + 1
            re_reads = sum(1 for c in file_counts.values() if c > 1)
            counts.append(re_reads)
        return sum(counts) / max(len(counts), 1)
    
    def spiral_count(data):
        counts = []
        for r in data:
            # Count 3+ consecutive run_command
            max_consec = 0
            curr = 0
            for tc in r.tool_calls:
                if tc.get("name") == "run_command":
                    curr += 1
                    max_consec = max(max_consec, curr)
                else:
                    curr = 0
            counts.append(1 if max_consec >= 3 else 0)
        return sum(counts) / max(len(counts), 1) * 100
    
    analysis = {
        "json_baseline": {
            "n": len(results_json),
            "avg_turns": round(avg("turns", results_json), 1),
            "avg_input_tokens": round(avg("total_input_tokens", results_json), 0),
            "avg_output_tokens": round(avg("total_output_tokens", results_json), 0),
            "completion_rate": round(pct_complete(results_json), 1),
            "functional_rate": round(sum(1 for r in results_json if r.quality_functional) / max(len(results_json), 1) * 100, 1),
            "avg_verifies": round(verify_count(results_json), 1),
            "avg_re_reads": round(re_read_count(results_json), 1),
            "spiral_rate": round(spiral_count(results_json), 1),
        },
        "eml_constraints": {
            "n": len(results_eml),
            "avg_turns": round(avg("turns", results_eml), 1),
            "avg_input_tokens": round(avg("total_input_tokens", results_eml), 0),
            "avg_output_tokens": round(avg("total_output_tokens", results_eml), 0),
            "completion_rate": round(pct_complete(results_eml), 1),
            "functional_rate": round(sum(1 for r in results_eml if r.quality_functional) / max(len(results_eml), 1) * 100, 1),
            "avg_verifies": round(verify_count(results_eml), 1),
            "avg_re_reads": round(re_read_count(results_eml), 1),
            "spiral_rate": round(spiral_count(results_eml), 1),
        },
        "comparison": {},
    }
    
    j = analysis["json_baseline"]
    e = analysis["eml_constraints"]
    analysis["comparison"] = {
        "turn_reduction": round(j["avg_turns"] - e["avg_turns"], 1),
        "token_reduction": round(j["avg_input_tokens"] - e["avg_input_tokens"], 0),
        "verify_reduction": round(j["avg_verifies"] - e["avg_verifies"], 1),
        "re_read_reduction": round(j["avg_re_reads"] - e["avg_re_reads"], 1),
        "spiral_reduction": round(j["spiral_rate"] - e["spiral_rate"], 1),
        "completion_delta": round(e["completion_rate"] - j["completion_rate"], 1),
        "functional_delta": round(e["functional_rate"] - j["functional_rate"], 1),
    }
    
    return analysis


def main():
    print(f"\n{'='*70}")
    print(f"EML A/B EXPERIMENTS: Task {TASK} | {RUNS} runs per config | Model: {MODEL}")
    print(f"{'='*70}")
    
    results_json = []
    results_eml = []
    
    # Run JSON baseline first (3 runs)
    print(f"\n{'='*70}")
    print("PHASE 1: JSON BASELINE")
    print(f"{'='*70}")
    for i in range(1, RUNS + 1):
        r = run_single(TASK, "json", i, eml_constraints=False)
        results_json.append(r)
        if i < RUNS:
            time.sleep(2)  # brief pause between runs
    
    # Run EML constraints (3 runs)
    print(f"\n{'='*70}")
    print("PHASE 2: EML CONSTRAINTS")
    print(f"{'='*70}")
    for i in range(1, RUNS + 1):
        r = run_single(TASK, "eml", i, eml_constraints=True)
        results_eml.append(r)
        if i < RUNS:
            time.sleep(2)
    
    # Analyze
    analysis = analyze(results_json, results_eml)
    
    print(f"\n{'='*70}")
    print("RESULTS SUMMARY")
    print(f"{'='*70}")
    print(json.dumps(analysis, indent=2))
    
    # Save analysis
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = f"data/experiments/eml_ab_analysis_{ts}.json"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(analysis, f, indent=2)
    print(f"\nAnalysis saved: {path}")
    
    return analysis


if __name__ == "__main__":
    main()
