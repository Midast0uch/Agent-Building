# MCM Bootstrap Setup Guide

This guide covers setting up the **Layer 1 MCM Bootstrap** — the development-time memory system for CLI/IDE coding sessions. It provides persistent memory, topology-aware navigation, context compaction with recall, and anti-re-read enforcement.

> **Layer 2 (Application Mycelium)** is a separate system that runs inside the IRISVOICE Tauri app. It is documented in `MCM Protocol Rosetta.md`.

## What You Get

- **Persistent memory** across sessions (PiNs, coordinates, chain data)
- **Topology-aware navigation** (the agent knows what it's already read/edited)
- **Context compaction with recall** (compress context, resume from DB)
- **Cross-session resume** (interrupted sessions can continue from where they left off)
- **Anti-re-read enforcement** (78% token reduction proven in experiments)
- **Prescriptive workflow guidance** (44% more token-efficient than naive prompts)
- **Auto-recording** (navigate, read, glob, grep, bash verify — all recorded automatically)
- **Config-driven behavior** (change workflow, chain format, suggested next steps via JSON)

## Architecture

```
┌──────────────────────────────────────────────────────────────┐
│                         OpenCode                              │
│  ┌──────────────┐  ┌──────────────┐  ┌────────────────────┐  │
│  │ bootstrap.ts  │  │  DCP Plugin   │  │    MCP Server      │  │
│  │  (7 hooks)    │  │ (context mgmt) │  │  (15 tools +       │  │
│  │  auto-record  │  │               │  │   suggested_next)   │  │
│  └──────┬────────┘  └──────┬───────┘  └─────────┬──────────┘  │
│         │                  │                     │             │
│         └──────────────────┼─────────────────────┘             │
│                            │                                   │
│  ┌─────────────────────────┼─────────────────────────────┐     │
│  │  behavior_primitives.json  ◄── single source of truth  │     │
│  │  • Prescriptive workflow    • Chain data format        │     │
│  │  • Topology settings        • Suggested next steps      │     │
│  │  • Event recording mappings • Model-adaptive configs   │     │
│  └─────────────────────────┼─────────────────────────────┘     │
└────────────────────────────┼──────────────────────────────────┘
                             │
                    ┌────────▼─────────┐
                    │  coordinates.db   │
                    │  (SQLite)         │
                    │                   │
                    │  • PiNs           │
                    │  • Coordinates    │
                    │  • Chain data      │
                    │  • Landmarks      │
                    │  • Checkpoints    │
                    │  • File topology  │
                    │  • Code events    │
                    └───────────────────┘
```

## Prerequisites

- [OpenCode](https://opencode.ai) installed
- Python 3.9+ with `sqlite3` module
- Node.js 18+ (for MCP server and plugins)
- An LLM provider (OpenCode supports OpenAI, Anthropic, local models via LM Studio, etc.)

## Step 1: Clone and Install

```bash
# Clone the repository
git clone <your-repo-url> ~/Agent
cd ~/Agent

# Python dependencies — just stdlib + sqlite3, no pip install needed

# Install Node.js dependencies for MCP server
cd ~/.opencode/mcp-server
npm install

# Install DCP plugin
cd ~/.opencode
npm install @tarquinen/opencode-dcp
```

## Step 2: Configure OpenCode

Create `~/.opencode/opencode.json`:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "plugin": [
    "file:///path/to/.opencode/plugin/bootstrap.ts",
    "oh-my-opencode-slim",
    "@tarquinen/opencode-dcp"
  ],
  "mcp": {
    "bootstrap": {
      "type": "local",
      "command": ["node", "/path/to/.opencode/mcp-server/index.js"],
      "enabled": true,
      "environment": {
        "WORKSPACE_ROOT": "/path/to/your/project"
      }
    }
  },
  "provider": {
    "opencode-go": {
      "models": {
        "minimax-m2.5": {
          "name": "MiniMax M2.5 (tool executor)"
        }
      }
    }
  },
  "permission": {
    "edit": "allow",
    "bash": "allow",
    "webfetch": "allow",
    "grep": "allow",
    "glob": "allow"
  }
}
```

## Step 3: Configure DCP Plugin

Create `.opencode/dcp.jsonc`:

```jsonc
{
  "$schema": "https://raw.githubusercontent.com/Opencode-DCP/opencode-dynamic-context-pruning/master/dcp.schema.json",
  "enabled": true,
  "debug": false,
  "pruneNotification": "minimal",

  "compress": {
    "enabled": true,
    "permission": "allow",
    "mode": "range",
    "summaryBuffer": true,
    "maxContextLimit": 999999,
    "minContextLimit": 999999,
    "nudgeFrequency": 999,
    "iterationNudgeThreshold": 999,
    "nudgeForce": "soft",
    "showCompression": false,
    "protectUserMessages": true,
    "protectedTools": [
      "navigate", "get_session", "mcm_compress", "mcm_recall",
      "pin_add", "pin_search", "pin_list", "pin_link",
      "record_edit", "record_test", "record_create",
      "bootstrap_get_session", "bootstrap_navigate",
      "bootstrap_record_edit", "bootstrap_record_test"
    ]
  },

  "turnProtection": {
    "enabled": true,
    "turns": 6
  },

  "strategies": {
    "deduplication": {
      "enabled": true,
      "protectedTools": [
        "navigate", "get_session", "mcm_compress", "mcm_recall",
        "pin_add", "pin_search", "pin_list", "pin_link",
        "record_edit", "record_test", "record_create",
        "bootstrap_get_session", "bootstrap_navigate",
        "bootstrap_record_edit", "bootstrap_record_test"
      ]
    },
    "purgeErrors": {
      "enabled": true,
      "turns": 4,
      "protectedTools": ["navigate", "get_session", "mcm_compress", "mcm_recall"]
    }
  },

  "commands": {
    "enabled": true,
    "protectedTools": [
      "navigate", "get_session", "mcm_compress", "mcm_recall",
      "pin_add", "pin_search", "pin_list", "pin_link",
      "record_edit", "record_test", "record_create"
    ]
  },

  "protectedFilePatterns": [
    "bootstrap/coordinates.py",
    "bootstrap/session_start.py",
    "bootstrap/pin.py",
    "data/coordinates.db"
  ]
}
```

## Step 4: Configure Subagent Models

Create `~/.config/opencode/oh-my-opencode-slim.json`:

```json
{
  "preset": "openai",
  "presets": {
    "openai": {
      "orchestrator": {
        "model": "opencode-go/glm-5.1",
        "skills": ["*"],
        "mcps": ["websearch"]
      },
      "oracle": {
        "model": "opencode-go/glm-5.1",
        "variant": "high",
        "skills": [],
        "mcps": []
      },
      "librarian": {
        "model": "opencode-go/minimax-m2.5-free",
        "variant": "low",
        "skills": [],
        "mcps": ["websearch", "context7", "grep_app"]
      },
      "explorer": {
        "model": "opencode-go/minimax-m2.5-free",
        "variant": "low",
        "skills": [],
        "mcps": []
      },
      "designer": {
        "model": "opencode-go/minimax-m2.5-free",
        "variant": "medium",
        "skills": ["agent-browser"],
        "mcps": []
      },
      "fixer": {
        "model": "opencode-go/minimax-m2.5-free",
        "variant": "low",
        "skills": [],
        "mcps": []
      }
    }
  }
}
```

## Step 5: Initialize the Database

```bash
cd ~/Agent
python3 bootstrap/session_start.py
```

This creates `data/databases/coordinates.db` with all 16 required tables (coordinates, pins, chain, landmarks, checkpoints, file_nodes, graph_edges, code_events, sessions, work_items, gradient_warnings, contracts, instance_registry, project_registry, pin_links, landmark_bridges).

## Step 6: Verify Installation

```bash
# Test the coordinate database
python3 -c "
import sys; sys.path.insert(0, 'bootstrap')
from coordinates import CoordinateStore
store = CoordinateStore()
print('Coordinates:', len(store.get_semantic_header().get('coordinates', [])), 'spaces')
print('Pins:', len(store.search_pins('', limit=5)), 'recent')
print('Threads:', len(store.get_recent_threads(limit=3)), 'recent')
print('✅ MCM database initialized')
"

# Test the MCP server
node ~/.opencode/mcp-server/index.js --help 2>&1 || echo "MCP server ready"

# Test session_start
python3 bootstrap/session_start.py --nbl

# Test kyudo health gate
python3 bootstrap/kyudo.py
```

## Step 7: Verify behavior_primitives.json

The config-driven behavior system requires `bootstrap/mcm_protocol/behavior_primitives.json`:

```bash
# Verify the config exists and is valid JSON
python3 -c "
import json
with open('bootstrap/mcm_protocol/behavior_primitives.json') as f:
    config = json.load(f)
print('Protocol version:', config.get('protocol_version'))
print('Layer:', config.get('layer'))
print('Workflow steps:', len(config.get('workflow', {}).get('prescriptive', {}).get('steps', [])))
print('Suggested next tools:', len(config.get('suggested_next', {}).get('descriptions', {})))
print('Auto-record events:', len(config.get('event_recording', {}).get('auto_record', {})))
print('✅ behavior_primitives.json valid')
"
```

## How It Works

### Session Start

1. OpenCode starts a session → `bootstrap.ts` Hook 1 fires
2. Plugin runs `session_start.py` → kyudo health gate → paired read-write
3. NBL state injected into agent context via `experimental.chat.system.transform`
4. Agent calls `get_session()` → decodes NBL into landmarks, coordinates, chain data
5. Agent calls `navigate(file)` → auto-recorded as `navigate` event (chain: toolpath→context)

### Auto-Recording

The plugin automatically records coordinate events for these tool calls:

| Agent Tool | Recorded As | Chain Transition |
|---|---|---|
| `navigate` / `bootstrap_navigate` | `navigate` | toolpath→context |
| `read` / `glob` / `grep` / `lsp_diagnostics` | `read` | context→context |
| `edit` / `write` | `file_edit` / `file_create` | context,toolpath→conduct |
| Bash verification commands | `test_run` | conduct→domain |

This ensures the pheromone trail is complete even when the agent uses native tools instead of MCP tools.

### Config-Driven Behavior

Both the plugin and MCP server read from `behavior_primitives.json`:

- **Plugin**: `loadBehaviorConfig()` reads chain transitions and event recording mappings
- **MCP Server**: `loadSuggestedNext()` reads suggested next-step descriptions for 8 tools
- **Fallback**: If JSON is missing, hardcoded defaults are used

### Prescriptive Workflow

The proven workflow (Session 4, Finding 1: 3 turns, 6,724 tokens, zero redundant calls):

1. **NAVIGATE**: Call `navigate(file)` BEFORE editing
2. **READ**: Call `read_file(file)` ONCE — do NOT re-read
3. **EDIT**: Call `edit_file(file, old_text, new_text)`
4. **VERIFY**: Call `run_command()` to verify
5. **RECORD**: Call `record_edit(file)` and `record_test(file, result)`
6. **COMPRESS**: When context feels heavy, call `mcm_compress()`
7. **RECALL**: After compress, call `mcm_recall(query)` to recover knowledge

### Context Compaction

1. Agent calls `mcm_compress()` → saves checkpoint to DB, returns ~100 token summary
2. DCP plugin prunes old tool outputs → context shrinks
3. When OpenCode compacts, Hook 7 fires:
   - Saves checkpoint to DB
   - Creates compaction PiN
   - Clears unverified edits
4. Agent calls `mcm_recall(query)` → searches PiNs, loads checkpoint, returns relevant context

### Cross-Session Resume

1. Session interrupted → chain data, pins, coordinates all persist in DB
2. New session starts → agent calls `get_session()` → sees landmarks, coordinates
3. Agent calls `mcm_recall("previous task")` → finds pins from last session
4. Agent calls `navigate(file)` → pheromone routes guide to correct location
5. Agent continues from where it left off

## Key Files

| File | Purpose |
|---|---|
| `bootstrap/coordinates.py` | Core DB: PiNs, coordinates, chain, landmarks, checkpoints (3232 lines) |
| `bootstrap/session_start.py` | NBL generation, session management, event recording |
| `bootstrap/pin.py` | PiN CLI: add, search, list, update, link |
| `bootstrap/kyudo.py` | Health gate: quorum sensing, decay, reorganization |
| `bootstrap/mcm_protocol/behavior_primitives.json` | Single source of truth: workflow, chain data, topology, suggested_next, event recording |
| `bootstrap/signals/` | Kyudo signal definitions (16 gate completion signals) |
| `.opencode/plugin/bootstrap.ts` | Plugin: 7 hooks, auto-recording, config-driven chain transitions (927 lines) |
| `.opencode/mcp-server/index.js` | MCP server: 15 tools + 2 resources + 1 prompt, config-driven suggested_next, JSON stdin for pin_add (586 lines) |
| `.opencode/dcp.jsonc` | DCP config: compression, turn protection, protected tools/files |
| `AGENT.md` | Agent instructions: prescriptive workflow, anti-re-read rules |
| `data/databases/coordinates.db` | SQLite database: all persistent state (16 tables) |

## MCP Tools Available

| Tool | Purpose | Suggested Next |
|---|---|---|
| `bootstrap_get_session` | Decode NBL state, get landmarks/coordinates/chain | "After: call navigate(file) before editing." |
| `bootstrap_navigate` | Navigate to file, record coordinate transition | "After: edit, verify, then record_test(file, 'pass')." |
| `bootstrap_record_edit` | Record file edit, update topology | "After: verify, then record_test(file, 'pass')." |
| `bootstrap_record_test` | Record test pass/fail, clear unverified edits | "After: pin_add(title, 'decision'), then mcm_compress()." |
| `bootstrap_record_create` | Record file creation, auto-creates PiN (file, rich) | — |
| `mcm_compress` | Save checkpoint, create navigational pin | "After: mcm_recall(query), then grep/sed — NOT re-read." |
| `mcm_recall` | Search PiNs + topology, fallback search | "After: edit_file(). Use grep/sed for specific lines." |
| `pin_add` | Create a PiN (knowledge node), supports content_format=rich for markdown | "After: mcm_compress() if done, else navigate(file)." |
| `pin_search` | Search PiNs by query | "After: navigate(file) before editing referenced files." |
| `pin_list` | List PiNs with filters | — |
| `pin_link` | Create typed edge between nodes | — |

## Troubleshooting

### Database locked errors
```bash
# Kill any stale Python processes
pkill -f session_start.py
# The DB uses WAL mode for concurrent access, but stale locks can happen
```

### NBL not injecting
- Check that `bootstrap/` directory exists in your project root
- Check that `bootstrap/session_start.py` is executable
- Check `bootstrap/debug.log` for errors

### DCP not pruning
- Verify `.opencode/dcp.jsonc` exists and `"enabled": true`
- Check that `@tarquinen/opencode-dcp` is in your `opencode.json` plugins
- DCP only prunes on context compaction events, not continuously

### MCP server not connecting
- Verify `node ~/.opencode/mcp-server/index.js` runs without errors
- Check `WORKSPACE_ROOT` in `opencode.json` points to your project
- Verify `bootstrap/coordinates.py` is importable from `WORKSPACE_ROOT`

### Events not being recorded
- Check that `bootstrap/mcm_protocol/behavior_primitives.json` exists and is valid JSON
- The plugin reads this file for auto-recording mappings
- If missing, falls back to hardcoded defaults (only file_edit and file_create)
- Verify the plugin is loaded: check `~/.opencode/plugin/bootstrap.ts` exists

### Model not using tools
- Verify the model supports tool/function calling
- Check that `AGENT.md` is in your project root (the agent reads it for workflow rules)
- Ensure the prescriptive workflow section is present in `AGENT.md`
- Check that `behavior_primitives.json` has `suggested_next` descriptions for 8 tools

### Suggested next not appearing
- Verify `loadSuggestedNext()` in `mcp-server/index.js` reads from `behavior_primitives.json`
- Check that the MCP server has access to the `WORKSPACE_ROOT` environment variable
- Falls back to `DEFAULT_SUGGESTED_NEXT` if JSON is missing

## Experiment Harness

The `bootstrap/experiment.py` file contains the full experiment harness used in our research:

```bash
# List available tasks
python3 bootstrap/experiment.py --list-tasks

# List available configs
python3 bootstrap/experiment.py --list-params

# Run a single experiment
python3 bootstrap/experiment.py --task A --config prescriptive

# Run A/B tests
python3 bootstrap/experiment.py --ab --ab-tasks S,T --ab-configs prescriptive

# Run cross-session resume experiment
python3 bootstrap/experiment.py --cross-session-resume --task W
```

## Research Data

Experiment results are stored in `data/experiments/`:
- `EXPERIMENT_ANALYSIS.md` — Full analysis of all experiments
- `SESSION_4_FINDINGS.md` — Key findings from Session 4 (prescriptive workflow, topology, PiNs)
- `SUMMARY.md` — Summary of all experiment sessions
- `*.json` — Individual experiment result files

## License

This project is part of the IRIS (Intelligent Recursive Improvement System) research. See the main repository for license information.