# EML Tree Experiments — Design Document

## Problem Statement

The MCM agent experiences a **think→act→reflect disconnect**:
- **50.6%** of tool calls are `run_command` (verification loops)
- **20.7%** are think/navigate tools (under-thinking)
- **39.4%** failure rate — mostly post-completion spiraling or text-only
- JSON tool calls are flat sequences — no inherent connection between cause and effect

The core issue: **the agent treats each operation as separate**. There's no structural link
between `navigate(file)` → `read_file(file)` → `edit_file(file, args)` → `run_command(cmd)`.
The agent doesn't "know" that the verification is causally connected to the edit.

## Hypothesis

**EML trees can reduce the think/act disconnect by encoding every operation as a binary tree
where left = context/state and right = operation.** The tree structure makes the
cause→effect→reflect chain explicit:

```
        eml
       /   \
    eml     verify
   /   \      |
state  edit  run_command(py_compile)
  |      |
 1    eml
     /   \
  read   edit_args
   |
 file.py
```

This tree naturally encodes:
1. **Cause**: `eml(state, navigate(file))` — I navigated to this file
2. **Effect**: `eml(cause, edit(args))` — I edited it
3. **Reflect**: `eml(effect, verify(cmd))` — I verified the edit

Versus JSON:
```json
[{"name":"navigate"}, {"name":"read_file"}, {"name":"edit_file"}, {"name":"run_command"}]
```
— a flat list with no expressed causal relationships.

## Experiments

### Experiment E1: Token Efficiency

**Question**: Does EML tree encoding use fewer tokens than JSON tool calls?

**Method**: Convert 10 random experiment records from `data/experiments/` to EML tree format.
Measure token count of JSON vs EML representation. 

**Metrics**:
- Token count (cl100k_base tokenizer)
- Compression ratio

**Expected**: EML trees should be more compact for deep chains (cause→effect→reflect)
because they avoid redundant key names and encode nesting naturally.

### Experiment E2: Verification Loop Reduction

**Question**: Does encoding the causal chain reduce verification loops?

**Method**: Run 5 experiments each with:
- A: Standard JSON tool calls (baseline)
- B: EML tree-structured tool calls

Both use the same model (qwopus3.5-9b-v3 or MiniMax M2.5), same task (Task S: add method).

**Metrics**:
- Number of `run_command` calls
- Total turns
- Completion rate
- Token efficiency

**Hypothesis**: EML trees should reduce verification loops because the agent can see
that verification is already embedded in the tree structure.

### Experiment E3: Think/Act Balance

**Question**: Does EML tree structure encourage better think/act balance?

**Method**: Measure the ratio of think tools (navigate, get_session, mcm_recall) to
act tools (edit_file, run_command, record_edit) in both JSON and EML experiments.

**Metrics**:
- Think/act ratio
- Navigate rate
- Verify rate
- Re-read count

**Hypothesis**: EML trees should increase think proportion because the tree structure
requires explicitly encoding state at each level.

### Experiment E4: Cause-Effect-Reflect Chain Detection

**Question**: Can we automatically detect when the agent is in a think→act→reflect
loop using EML tree patterns?

**Method**: Parse existing experiment tool calls into EML trees. Look for tree patterns
that indicate a complete cycle:

```
eml(eml(eml(1, navigate), edit), record_test)  → complete cycle
eml(eml(1, navigate), edit)                     → incomplete (no reflection)
eml(1, run_command)                              → bare verification (spiral)
```

**Metrics**:
- Percentage of trees with complete cycles
- Average tree depth
- Spiral detection accuracy

### Experiment E5: Gradient-Based Optimization of Agent Decisions

**Question**: Can we train EML tree parameters to optimize agent efficiency?

**Method**: Use the EML paper's symbolic regression approach:
1. Encode agent decisions as parameterized EML trees (α, β, γ weights per node)
2. Train via gradient descent on historical experiment data
3. Goal: predict optimal next tool call given current state

**Metrics**:
- Prediction accuracy of next tool call
- Efficiency improvement vs baseline

## Data Format Comparison

### JSON (current)
```json
{
  "tool_calls": [
    {"name": "navigate", "args": {"file": "target.py"}, "turn": 1},
    {"name": "read_file", "args": {"file": "target.py"}, "turn": 2},
    {"name": "edit_file", "args": {"file": "target.py", "old_text": "...", "new_text": "..."}, "turn": 3},
    {"name": "run_command", "args": {"command": "python3 -c '...'"}, "turn": 4},
    {"name": "record_edit", "args": {"file": "target.py", "description": "..."}, "turn": 5},
    {"name": "record_test", "args": {"file": "target.py", "result": "pass"}, "turn": 6}
  ]
}
```
- Tokens: ~350
- Flat list, no causal structure
- Each entry self-contained

### EML Tree (proposed)
```json
[
  "eml",
  ["eml",
    ["eml", 1, {"navigate": "target.py"}],
    {"edit_file": {"file": "target.py", "old": "...", "new": "..."}}
  ],
  {"record": {"file": "target.py", "verify": "python3 -c '...'"}}
]
```
- Tokens: ~180 (est.)
- Tree structure encodes causal chain
- State flows from root to leaves

## Implementation Plan

1. `eml_harness.py` — Core EML tree data structure, evaluator, compiler
2. `mcm_eml_bridge.py` — JSON ↔ EML converter
3. `nbl_to_eml_converter.py` — NBL numbers → EML tree
4. `hyphae_example.ipynb` — Demo cause→effect→reflect loop
5. `mcp_eml_endpoint.py` — MCP endpoint for native EML trees
6. Experiment runner extension in `experiment.py`

## Success Criteria

- EML tree encoding uses ≥20% fewer tokens than JSON for chains of depth ≥3
- EML experiments show ≥15% reduction in verification calls
- EML think/act ratio improves from 20.7% to ≥30%
- Complete cause→effect→reflect cycles detectable in ≥60% of trees
