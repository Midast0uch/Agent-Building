#!/usr/bin/env python3
"""
EML Experiment Runner — Run A/B experiments comparing JSON vs EML tree tool calls.

Wraps the existing bootstrap/experiment.py harness with:
1. OpenCodeGo API key and base URL set
2. EML-enhanced system prompt variant
3. Batch execution across models and tasks

Usage:
    OPENCODE_API_KEY=sk-xxx python3 eml_experiment_runner.py --model minimax-m2.5 --task S --config json --runs 3
    OPENCODE_API_KEY=sk-xxx python3 eml_experiment_runner.py --model deepseek-v4-flash --task S --config eml --runs 3
    OPENCODE_API_KEY=sk-xxx python3 eml_experiment_runner.py --batch --runs 3
"""

import os
import sys
import json
import time
import argparse
from datetime import datetime
from typing import Dict, List, Optional
from pathlib import Path

# ─── Configuration ───────────────────────────────────────────────────────────

OPENCODE_API_KEY = os.environ.get("OPENCODE_API_KEY", 
    "sk-d4ioU94EwCXxpVBYRKFTbIJ8tJAXF3tWaabSoJ6rXO4R0ALxDleDiXgDZ8ihVxPs")
OPENCODE_BASE_URL = os.environ.get("OPENCODE_BASE_URL",
    "https://opencode.ai/zen/go/v1")

# EML-enhanced system prompt addition
EML_SYSTEM_PROMPT_ADDITION = """

--- EML Tree Thinking ---

Before each tool call, represent your thinking as an EML tree:

    eml(state, operation)

Where `state` is your current context (what you know, what you've done) 
and `operation` is the tool you want to use.

Example tree for adding a function:
    eml( 1, navigate("target.py") )
    eml( navigate_result, read("target.py") )
    eml( file_content, edit("target.py", old="...", new="...") )
    eml( edit_result, verify("python3 -c ...") )
    eml( verify_result, record_test("target.py", "pass") )

This structure makes the CAUSE → EFFECT → REFLECT chain explicit.
If you just edited a file, the next logical node is verification —
don't add extra nodes unless the verification fails.

Rules:
1. After navigate → read → edit: ONE verification node, then record_test
2. If verification passes: STOP. Don't verify again.
3. If verification fails: ONE fix attempt, then verify again.
4. Never stack more than 2 consecutive verify nodes — that's a spiral.
5. Before calling any tool, ask: "is this the next logical node in my EML tree?"
"""

# ─── Experiment Harness Integration ──────────────────────────────────────────

def setup_experiment_env():
    """Set environment variables for the experiment harness."""
    os.environ["OPENCODE_API_KEY"] = OPENCODE_API_KEY
    os.environ["OPENCODE_BASE_URL"] = OPENCODE_BASE_URL
    print(f"API configured: {OPENCODE_BASE_URL}")
    print(f"Key length: {len(OPENCODE_API_KEY)} chars")


def run_single_experiment(
    task_id: str,
    model: str,
    config: str,  # "json" or "eml"
    run_number: int = 1,
    max_turns: int = 20,
) -> Optional[Dict]:
    """Run a single experiment using the existing harness."""
    setup_experiment_env()
    
    script_dir = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, os.path.join(script_dir, "bootstrap"))
    
    # Import experiment harness
    try:
        from experiment import run_experiment, ExperimentResult
    except ImportError:
        print("ERROR: Could not import experiment.py. Make sure bootstrap/ is in path.")
        return None
    
    print(f"\n--- Run {run_number} | {config.upper()} | {model} | Task {task_id} ---")
    start_time = time.time()
    
    try:
        result = run_experiment(
            task_id=task_id,
            model=model,
            base_url=OPENCODE_BASE_URL,
            system_prompt="full",  # use full prompt as baseline
            param_overrides={
                "name": "format",
                "value": config,
            },
            suggested_next="include",
            max_turns=max_turns,
            reasoning_mode="off",  # clean baseline, no reasoning injection
        )
        
        elapsed = time.time() - start_time
        
        # Add metadata
        result_dict = result.to_dict()
        result_dict["eml_config"] = config
        result_dict["model_used"] = model
        result_dict["run_number"] = run_number
        result_dict["elapsed_seconds"] = round(elapsed, 1)
        
        print(f"  Turns: {result_dict['turns']} | "
              f"Input: {result_dict['total_input_tokens']} | "
              f"Efficiency: {result_dict['total_input_tokens']/max(result_dict['total_output_tokens'],1):.1f} | "
              f"Completed: {result_dict['completion']} | "
              f"Time: {elapsed:.1f}s")
        
        return result_dict
        
    except Exception as e:
        print(f"  ERROR: {e}")
        return None


def run_batch(
    tasks: List[str],
    models: List[str],
    configs: List[str],
    runs_per_config: int = 3,
    max_turns: int = 20,
) -> List[Dict]:
    """Run a full batch of experiments across tasks, models, and configs."""
    results = []
    total = len(tasks) * len(models) * len(configs) * runs_per_config
    completed = 0
    
    print(f"\n{'='*60}")
    print(f"EML Experiment Batch")
    print(f"Tasks: {tasks}")
    print(f"Models: {models}")
    print(f"Configs: {configs}")
    print(f"Runs per config: {runs_per_config}")
    print(f"Total experiments: {total}")
    print(f"{'='*60}\n")
    
    for task_id in tasks:
        for model in models:
            for config in configs:
                for run in range(1, runs_per_config + 1):
                    completed += 1
                    print(f"\n[{completed}/{total}] ", end="")
                    
                    result = run_single_experiment(
                        task_id=task_id,
                        model=model,
                        config=config,
                        run_number=run,
                        max_turns=max_turns,
                    )
                    
                    if result:
                        results.append(result)
                        # Save incremental
                        save_results(results)
                    
                    # Rate limiting: 1 call per second
                    if completed < total:
                        time.sleep(1)
    
    return results


def save_results(results: List[Dict], path: str = None):
    """Save experiment results to JSON file."""
    if path is None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = f"data/experiments/eml_batch_{ts}.json"
    
    with open(path, "w") as f:
        json.dump(results, f, indent=2)
    
    print(f"\nResults saved: {path}")
    return path


def analyze_results(results: List[Dict]) -> Dict:
    """Analyze A/B results comparing JSON vs EML."""
    if not results:
        return {"error": "No results"}
    
    json_results = [r for r in results if r.get("eml_config") == "json"]
    eml_results = [r for r in results if r.get("eml_config") == "eml"]
    
    def avg(key, data):
        vals = [r.get(key, 0) for r in data if key in r]
        return sum(vals) / max(len(vals), 1)
    
    def pct_complete(data):
        completed = sum(1 for r in data if r.get("completion", False))
        return completed / max(len(data), 1) * 100
    
    def verify_count(data):
        counts = []
        for r in data:
            tcs = r.get("tool_calls", [])
            count = sum(1 for tc in tcs if tc.get("name") == "run_command")
            counts.append(count)
        return sum(counts) / max(len(counts), 1)
    
    return {
        "json": {
            "n": len(json_results),
            "avg_turns": round(avg("turns", json_results), 1),
            "avg_input_tokens": round(avg("total_input_tokens", json_results), 0),
            "avg_efficiency": round(avg("total_input_tokens", json_results) / max(avg("total_output_tokens", json_results), 1), 1),
            "completion_rate": round(pct_complete(json_results), 1),
            "avg_verifies": round(verify_count(json_results), 1),
        },
        "eml": {
            "n": len(eml_results),
            "avg_turns": round(avg("turns", eml_results), 1),
            "avg_input_tokens": round(avg("total_input_tokens", eml_results), 0),
            "avg_efficiency": round(avg("total_input_tokens", eml_results) / max(avg("total_output_tokens", eml_results), 1), 1),
            "completion_rate": round(pct_complete(eml_results), 1),
            "avg_verifies": round(verify_count(eml_results), 1),
        },
        "comparison": {
            "turn_reduction": round(avg("turns", json_results) - avg("turns", eml_results), 1),
            "token_reduction": round(avg("total_input_tokens", json_results) - avg("total_input_tokens", eml_results), 0),
            "verify_reduction": round(verify_count(json_results) - verify_count(eml_results), 1),
            "completion_delta": round(pct_complete(eml_results) - pct_complete(json_results), 1),
        },
    }


# ─── CLI ─────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="EML Experiment Runner")
    parser.add_argument("--task", default="S", help="Task ID (S, T, I, etc.)")
    parser.add_argument("--model", default="minimax-m2.5", 
                        help="Model name (minimax-m2.5, deepseek-v4-flash)")
    parser.add_argument("--config", default="json", choices=["json", "eml"],
                        help="Config: json (baseline) or eml (tree-enhanced)")
    parser.add_argument("--runs", type=int, default=1, help="Runs per config")
    parser.add_argument("--max-turns", type=int, default=20, help="Max turns")
    parser.add_argument("--batch", action="store_true", 
                        help="Run full batch (both configs, both models, Task S)")
    parser.add_argument("--test-api", action="store_true",
                        help="Test API connectivity only")
    args = parser.parse_args()
    
    if args.test_api:
        setup_experiment_env()
        import requests
        try:
            resp = requests.get(
                f"{OPENCODE_BASE_URL}/models",
                headers={"Authorization": f"Bearer {OPENCODE_API_KEY}"},
                timeout=10
            )
            if resp.status_code == 200:
                data = resp.json()
                models = [m.get('id','') for m in data.get('data',[])]
                print(f"API OK. {len(models)} models available.")
                for m in sorted(models)[:10]:
                    print(f"  {m}")
            else:
                print(f"API error: {resp.status_code} {resp.text[:200]}")
        except Exception as e:
            print(f"API test failed: {e}")
        sys.exit(0)
    
    if args.batch:
        results = run_batch(
            tasks=["S"],
            models=["minimax-m2.5", "deepseek-v4-flash"],
            configs=["json", "eml"],
            runs_per_config=args.runs,
            max_turns=args.max_turns,
        )
    else:
        results = []
        for run in range(1, args.runs + 1):
            r = run_single_experiment(
                task_id=args.task,
                model=args.model,
                config=args.config,
                run_number=run,
                max_turns=args.max_turns,
            )
            if r:
                results.append(r)
                save_results(results)
    
    if results:
        analysis = analyze_results(results)
        print(f"\n{'='*60}")
        print("ANALYSIS")
        print(f"{'='*60}")
        print(json.dumps(analysis, indent=2))
