---
name: eml-experiments
description: Run EML (Exp-Minus-Log) experiment harness for MCM SDK compliance testing. Use this when you need to run experiment comparisons, analyze completion rates, or optimize token efficiency.
tools:
  - shell_command
  - read_file
  - edit_file
---

# EML Experiment Runner

Runs the MCM Experiment Harness (`bootstrap/experiment.py`) against LM Studio or OpenCode API endpoints. Tests agent completion rates, token efficiency, and workflow patterns across 24 task types.

## Quick Start

```bash
python bootstrap/experiment.py --task I --model deepseek-v4-flash --system-prompt eml --reasoning adaptive
```

## Key Commands

| Command | Purpose |
|---------|---------|
| `--list-tasks` | Show all 24 test tasks (A-W) |
| `--list-params` | Show all tunable parameters |
| `--task S` | Run specific task |
| `--optimized` | Run optimized experiment with output quality verification |
| `--refined` | Run with statistical analysis (mean ± std, 3 reps per config) |
| `--batch` | Run batch experiments across tasks and models |
| `--model-adaptive` | Auto-select system prompt, max tokens, max turns per model |
| `--reasoning adaptive` | Enable adaptive reasoning (deadline injection + completion gate) |
| `--system-prompt eml` | Use EML tree-based prompt (vs prescriptive linear) |
| `--max-turns 20` | Safety cap on tool call turns |

## Task Types

- **Simple additions (E, I, S):** 100% completion, 6-9 turns, ~45K avg tokens
- **Refactors (T, V):** Genuinely hard — 0% completion, compress loop kills agent
- **Bug fix (X):** 0% completion, excessive exploration

## Database

Results are persisted to `data/databases/coordinates.db.local` in the `experiment_runs` table. EML trees for completed runs are stored in `eml_tree` column. Pheromone trail weights are tracked in `graph_edges` table (edge ID format: `ts_{source_tool}__{target_tool}`).

## Architecture

- **experiment.py**: Harness entry point, defines tools as JSON schemas, calls LM Studio API directly
- **coordinates.py**: CoordinateStore — SQLite persistence, 13+ tables
- **eml_harness.py**: Core EML tree engine
- **mcm_eml_bridge.py**: JSON ↔ EML tree converter
- **eml_evolution_engine.py**: Dynamic leaf type creation from experiment patterns

The harness is self-contained — no MCP server required. It connects to API endpoints directly.
