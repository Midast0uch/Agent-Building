import sys, os, json, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.abspath(__file__)))

task_id = sys.argv[1] if len(sys.argv) > 1 else "B"

from bootstrap.experiment import run_experiment, print_results, save_result

start = time.time()
result = run_experiment(
    task_id=task_id,
    model=os.environ.get("MINIMAX_MODEL", "minimax-m2.5"),
    base_url=os.environ.get("MINIMAX_BASE_URL", "https://opencode.ai/zen/go/v1"),
    system_prompt="eml",
    max_turns=18,
    reasoning_mode="adaptive",
)
elapsed = time.time() - start

print(f"\n=== RESULT ===")
print(f"TASK: {task_id}")
print(f"COMPLETED: {result.completion_types}")
print(f"TURNS: {result.total_turns}")
print(f"INPUT_TOKENS: {result.input_tokens}")
print(f"OUTPUT_TOKENS: {result.output_tokens}")
print(f"ELAPSED: {elapsed:.0f}s")
print(f"TOOLS: {result.tool_calls}")

# Save to file
outfile = f"data/experiments/task_{task_id}_quick.json"
save_result(result)

# Also dump key fields
summary = {
    "task": task_id,
    "completed": result.completion_types,
    "turns": result.total_turns,
    "input_tokens": result.input_tokens,
    "output_tokens": result.output_tokens,
    "elapsed_s": round(elapsed, 1),
}
with open(outfile, "w") as f:
    json.dump(summary, f, indent=2)
print(f"\nSaved to {outfile}")
