# MCM Protocol — Rosetta Stone

## Model Context Memory: Three-Layer System

**IRIS / Torus Network · April 2026**

---

## 0. The Three Layers

The MCM Protocol operates at three distinct layers. They share the same conceptual foundation — coordinate spaces, pheromone trails, landmark crystallization — but serve fundamentally different contexts.

| | **Layer 1: Development Bootstrap** | **SDK Layer: Distribution API** | **Layer 2: Application Mycelium** |
|---|---|---|---|
| **Context** | CLI / IDE coding sessions | Any Python project or terminal | Runtime IRISVOICE agent |
| **Runs in** | OpenCode plugin (`bootstrap.ts`) — archived | OpenCode plugin (`mcm-plugin.js`) + `pip install mcm-sdk` | Tauri desktop app backend |
| **Database** | `data/databases/coordinates.db` (SQLite) | `./data/databases/coordinates.db` (project-local, symlinked) | `mycelium.db` (SQLCipher, encrypted) |
| **Entry point** | `bootstrap/session_start.py` → `iris.py` | `mcm-mcp` (MCP server) or `from mcm import MCMClient` | `MyceliumInterface` class |
| **Health gate** | `kyudo.py` (standalone script) | `Kyudo.run_gate()` + `HealthProtocol.check()` | `QuorumSensor` + `CellWall` (in-process) |
| **Distribution** | Source code in repo | `pip install -e .` from GitHub or PyPI wheels | Bundled with Tauri app |
| **Orchestrator** | `bootstrap.ts` hooks → Python subprocesses (archived) | `mcm-plugin.js` hooks → `mcm` CLI → `MCMClient` | `MCMOrchestrator` (JSON-driven workflows) |
| **Memory** | `CoordinateStore` (flat SQLite tables) | `CoordinateStore` + 7 protocol modules | `CoordinateStore` + `LandmarkIndex` + `EpisodeIndexer` + `ResonanceScorer` |
| **Swarm** | None (single-agent dev context) | None (single-agent, per-project) | `SwarmCoordinator` (compound multi-agent collaboration) |
| **Topology** | 5 primitives (CORE/ACQUISITION/EXPLORATION/EVOLUTION/ORBIT) | Same 5 primitives + organic folder tree | Same 5 primitives + `TopologyLayer` (session position tracking) |
| **NBL** | Numeric sequence output for agent context injection | `NBLProtocol.generate()` + `get_semantic_header()` | `PathEncoder` + `ProfileRenderer` (richer encoding) |
| **Transfer** | `coordinates.db` → `mycelium.db` on Tauri build | Same DB format — forward-compatible with Layer 2 | Receives bootstrap/SDK data, upgrades to encrypted |
| **PiNs** | `pin.py` CLI + `pins` table | `KnowledgeProtocol` + `pins` table + `folders` table | `mycelium_pins` table + `PinLink` graph |
| **Compression** | `mcm_compress()` → `compress()` (DCP tool) → `mcm_recall()` | `mcm_compress()` + `LifecycleProtocol.save_checkpoint()` | `MCMOrchestrator.post_turn()` (JSON workflow-driven) |

**Key principle**: Layer 1 is the scaffold. The SDK is the packaged scaffold — same logic, distributed. Layer 2 is the building. The bootstrap database schema is forward-compatible — when the Tauri app launches, `coordinates.db` transfers to `mycelium.db` and the full Mycelium system takes over. No migration needed.

---

## 0.5. The SDK Layer — Distribution & API

The MCM SDK is Layer 1 packaged for distribution. Same protocols, same database schema, same intelligence — but modular, compiled, and installable via `pip` or the included `install.sh` one-liner.

### Architecture

```
mcm-sdk/
├── mcm/
│   ├── client.py              # MCMClient — unified entry point
│   ├── store.py               # CoordinateStore — DB layer
│   ├── constants.py           # All protocol constants
│   ├── schema.py              # SQL schema + migrations
│   ├── helpers.py             # Deterministic ID generation
│   ├── models.py              # All Pydantic models
│   ├── license.py             # License validation with tier gating
│   ├── cli.py                 # mcm session start, mcm pin add, etc.
│   ├── kyudo.py               # Standalone Kyudo gate module
│   ├── protocols/
│   │   ├── nbl.py             # NBL state vector
│   │   ├── events.py          # Event recording + pheromone trails
│   │   ├── topology.py        # File classification
│   │   ├── knowledge.py       # PiNs + landmarks + search
│   │   ├── lifecycle.py       # Sessions + chain + work queue
│   │   ├── health.py          # Warnings + contracts + quorum
│   │   ├── reasoning.py       # 5-layer prescriptive guidance
│   │   └── folders.py         # Organic folder tree
│   └── actions/
│       ├── core.json          # Protocol version, compression
│       ├── workflow.json      # Prescriptive steps
│       ├── topology.json      # Classification thresholds
│       ├── events.json        # Scoring weights
│       ├── reasoning.json     # Mode definitions
│       ├── suggested.json     # Suggested next per tool
│       ├── license.json       # Tier feature gates
│       ├── search.json        # PiN search config
│       └── pin_creation.json  # Auto-pin triggers
├── mcm-plugin/                # MCM plugin for OpenCode (self-contained, no DCP)
└── tests/
    └── test_sdk.py            # 93 tests
```

### SDK Plugin Architecture (`mcm-plugin.js`)

The SDK provides its own OpenCode plugin (`mcm-plugin/mcm-plugin.js`) — independent from Layer 1's archived `bootstrap.ts`. It is a **thin JavaScript adapter** that calls the `mcm` CLI for all operations. All real logic lives in the compiled SDK Python package.

**6 Hooks:**

| Hook | Trigger | Action |
|---|---|---|
| `event` | `session.created` / `session.deleted` | Start/end MCM session via `mcm session start` + Kyudo health gate |
| `experimental.chat.system.transform` | System prompt assembly | Inject **compact NBL** (~50 tokens) + context-limit nudge |
| `chat.message` | First user message | Inject **rich NBL** + **AGENT.md** + workflow guidance (one-time per session) |
| `tool.execute.after` | Every tool call | Auto-record events via `mcm event record` + track unverified edits |
| `experimental.session.compacting` | Context compression | Save checkpoint via `mcm compress` |
| `experimental.chat.messages.transform` | Before LLM call | **Context pruning** + **unverified edits warning** |

**Key Design Decisions:**

- **NBL Split**: System prompt gets compact NBL (`--format string`, ~50 tokens). First message gets rich NBL (`--format rich`) + AGENT.md.
- **Dynamic Reasoning**: NBL `generate()` appends compact flags (`⚠3`, `mode:smart_events`) when state changes — agent sees warnings/escalation on every message without full text cost.
- **Action JSON Injection**: Plugin reads `suggested.json`, `workflow.json`, `events.json` and injects prescriptive guidance into system prompt.
- **Project AGENT.md**: Plugin looks for `AGENT.md` in project directory first, falls back to SDK generic. Ember/final-tower have project-specific protocols.
- **Context Pruning**: Built-in token-aware pruning. `read` outputs pruned after 4 turns, `navigate` after 2. Protection policy preserves critical tools.
- **DB Robustness**: Plugin passes `--db <path>` explicitly on every CLI call. Resolves via `MCM_DB_PATH` env var → `coordinates.db` symlink → default.
- **Crash-Proof**: Every hook wrapped in try/catch. Kill switch at `~/.opencode/plugin/mcm.disabled`.

### SDK MCP Server (`mcm-mcp`)

The SDK exposes an MCP server via the `mcm-mcp` CLI command (stdio transport). It wraps `MCMClient` directly — no Node.js subprocesses, no `index.js`.

**10 Tools:** `get_session`, `navigate`, `record_edit`, `record_create`, `record_test`, `pin_add`, `pin_search`, `pin_list`, `mcm_compress`, `mcm_recall`, `health_check`

**1 Resource:** `mcm://state` (JSON dump of current state)

**1 Prompt:** `mcm://workflow` (prescriptive 8-step workflow)

**Recent Fixes (April 2026):**

| Fix | Before | After |
|---|---|---|
| **MCP v1.27 compat** | `UserMessage` import failed | `"user"` string literal |
| **Rich get_session** | Flat JSON dump | `generate_rich_text()` + `inject_nbl_reasoning()` |
| **pin_search wildcard** | `*` escaped to `\*` → empty results | Detects `*`, `all`, `''` → returns all pins |
| **pin_list tool** | Not exposed | Added to MCP server |
| **Reasoning wired** | `ReasoningProtocol` implemented but never called | Injected into `get_session` and `navigate` responses |
| **NBL CLI format** | Only `string` and `dict` | Added `rich` format calling `generate_rich_text()` |
| **Plugin --db flag** | Relied on default `coordinates.db` | Explicit `--db` on every CLI call |
| **Built-in context pruning** | Required external DCP plugin | Native `messages.transform` hook with token estimation + protection policy |
| **One-liner install** | Manual `pip install -e .` + copy plugin | `install.sh` — auto-detects OS, handles PEP 668, copies plugin, generates MCP config, creates symlinks |
| **Cross-platform DB paths** | Hardcoded `coordinates.db` | Auto-generates per-platform DB path (Linux native, macOS ~/Library, Windows %LOCALAPPDATA%) |

### Source Protection

The SDK is distributed as **Cython-compiled wheels** on PyPI. The `.py` source stays in the private GitHub repo. Users get compiled `.so` / `.pyd` binaries. Action JSONs configure behavior without recompilation.

### License Tiers

| Tier | Price | Features |
|------|-------|----------|
| **Free** | $0 | 50 sessions, 100 PiNs, smart mode only |
| **Trial** | Free | 3 days, all features |
| **Early Supporter** | Free | 3 months free, all features |
| **Pro** | $29/mo | Unlimited, all features |
| **Yearly** | $290/yr | Unlimited + priority updates + Layer 2 (IRIS) sneak peek |

**DB ownership model**: Users own their SQLite file. The raw data is theirs. But the intelligence — topology classification, pheromone routing, NBL generation, reasoning injection — requires the compiled SDK. This creates a healthy dependency.

### Cross-Platform Support

| Terminal | Auto-Recording | How |
|----------|---------------|-----|
| **OpenCode** | ✅ Plugin hooks | Run `install.sh` or `curl ... | bash` — SDK + plugin + MCP config in one step |
| **Claude Code** | ❌ Manual | Import `MCMClient` or use CLI |
| **Cursor** | ❌ Manual | Same as Claude Code |
| **VS Code** | ⚠️ Extension | Build extension calling `mcm` CLI |
| **Any terminal** | ❌ Manual | `mcm session start`, `mcm event record` |

### Organic Folder Tree

The SDK auto-populates a `folders` table from `file_nodes` as agents work. No manual calls needed.

```python
mcm = MCMClient(db_path="coordinates.db")

# Get recursive folder tree
tree = mcm.folders.get_tree(root="bootstrap", depth=3)

# Get all pins in a folder tree
pins = mcm.folders.get_pins_in("bootstrap/protocols")

# Export as Mermaid diagram
print(mcm.folders.to_mermaid("bootstrap"))
# → graph TD; bootstrap["bootstrap (12 pins)"] --> protocols["protocols (8 pins)"]; ...
```

### Relationship to Layer 1 and 2

- **Layer 1** (`bootstrap/` in this repo) is the development scaffold — raw, monolithic, fast to iterate
- **SDK** (`mcm-sdk/`) is Layer 1 extracted, modularized, and packaged for distribution
- **Layer 2** (Tauri Mycelium) will consume the SDK's DB format directly

When Layer 2 launches, `coordinates.db` → `mycelium.db` migration works identically whether the DB was built by Layer 1 scripts or the SDK.

The same SDK powering this repo is what we use internally to build Layer 2 (the full Tauri Mycelium runtime). Every commit, test, and architectural decision is logged as a coordinate. When Layer 2 launches, the entire development history will migrate into the encrypted mycelium.db automatically.

---

## 1. Layer 1: Development Bootstrap — System Flow

```mermaid
flowchart TD
    AGENT["🤖 AGENT\nClaude Code · OpenCode · Cursor"]

    subgraph PLUGIN["PLUGIN LAYER (.opencode/plugin/bootstrap.ts)"]
        HOOK_CHAT["hook: chat.message\nfires on first user message"]
        HOOK_COMPACT["hook: experimental.session.compacting\nfires on context compression"]
        HOOK_PERM["hook: permission.ask\nauto-approves python3 bootstrap/*"]
        HOOK_EVENT["hook: event\nresets session flag on deletion"]
    end

    subgraph ENTRY["ENTRY POINT (bootstrap/session_start.py)"]
        IRIS_MAIN["session_start.py\nSingle entry point\nAll logic lives here"]
    end

    subgraph GATE["HEALTH GATE (bootstrap/kyudo.py)"]
        KYUDO_CHECK["Health Check\nDB exists · schema intact · write access"]
        QUORUM["Quorum Sensing\nwarning count · noise density · decay age"]
        REORG["Reorganization\ndecay → condense → stabilize"]
    end

    subgraph CORE["CORE OPERATIONS (paired — always together)"]
        READ["READ DB STATE\nThink with the DB\nExpansion phase"]
        WRITE["WRITE SESSION START\nPlot coordinates\nTrail phase"]
    end

    subgraph OUTPUT["OUTPUT"]
        CTX["Context Block\nKYUDO + MYCELIUM + NBL + STATE"]
        FALLBACK["Minimal Fallback\nSafe mode if gate fails"]
    end

    AGENT -->|"session starts"| HOOK_CHAT
    AGENT -->|"context compresses"| HOOK_COMPACT
    HOOK_CHAT -->|"python3 bootstrap/session_start.py"| IRIS_MAIN
    HOOK_COMPACT -->|"python3 bootstrap/session_start.py --compact"| IRIS_MAIN
    IRIS_MAIN --> KYUDO_CHECK
    KYUDO_CHECK --> QUORUM
    QUORUM -->|"threshold crossed"| REORG
    QUORUM -->|"stable"| READ
    REORG --> READ
    KYUDO_CHECK -->|"exit code 2 CRITICAL"| FALLBACK
    READ --> WRITE
    WRITE --> CTX
    CTX -->|"injected into agent context"| AGENT
    FALLBACK -->|"injected into agent context"| AGENT
```

---

## 2. Layer 2: Application Mycelium — System Flow

```mermaid
flowchart TD
    AGENT["🤖 IRIS Agent\nRuntime in Tauri app"]

    subgraph ORCH["MCMOrchestrator (JSON-driven)"]
        PRE["pre_call_flow\nEnriches messages before LLM call"]
        POST["post_turn_flow\nCompression + context update after response"]
        RECALL["recall_flow\nMulti-pass memory retrieval"]
    end

    subgraph MYCELIUM["MyceliumInterface (single public boundary)"]
        NAV["CoordinateNavigator\nPath traversal from task text"]
        ENC["PathEncoder\nCompact coordinate encoding"]
        SCORE["EdgeScorer + MapManager\nPheromone trail maintenance"]
        LANDMARK["LandmarkCondenser + LandmarkIndex\nCrystallization lifecycle"]
        RESONANCE["ResonanceScorer + EpisodeIndexer\nEpisodic memory retrieval"]
        TOPO["TopologyLayer\nSession position tracking"]
        KYUDO_APP["QuorumSensor + CellWall\nIn-process health + security"]
    end

    subgraph SWARM["SwarmCoordinator"]
        CREATE["create_collaboration\nOpen task for compound joining"]
        JOIN["join_task\nSelf-assign as helper, load shared context"]
        SIGNAL["post_signal\nHelper joined / finished early / done"]
    end

    subgraph DB["mycelium.db (SQLCipher encrypted)"]
        NODES["mycelium_nodes\n7 coordinate spaces"]
        EDGES["mycelium_edges\nPheromone trails"]
        LM["mycelium_landmarks\nCrystallized patterns"]
        PINS["mycelium_pins\nKnowledge artifacts"]
        TRAVERSALS["mycelium_traversals\nPath history"]
    end

    AGENT -->|"messages + task"| ORCH
    ORCH -->|"pre_call"| MYCELIUM
    ORCH -->|"post_turn"| MYCELIUM
    ORCH -->|"recall"| MYCELIUM
    MYCELIUM --> NAV
    MYCELIUM --> ENC
    MYCELIUM --> SCORE
    MYCELIUM --> LANDMARK
    MYCELIUM --> RESONANCE
    MYCELIUM --> TOPO
    MYCELIUM --> KYUDO_APP
    NAV --> DB
    ENC --> DB
    SCORE --> DB
    LANDMARK --> DB
    RESONANCE --> DB
    TOPO --> DB
    AGENT -->|"compound task"| SWARM
    SWARM -->|"context from pins + episodic"| AGENT
    SWARM --> DB
    MYCELIUM -->|"context path + profile"| AGENT
```

---

## 3. Kyudo Health Gate — Layer 1 (Bootstrap)

```mermaid
flowchart TD
    START(["kyudo.py starts"])

    G1{"DB file exists\n& readable?"}
    G2{"SQLite integrity\ncheck passes?"}
    G3{"Required tables\npresent?"}
    G4{"Write access\nverified?"}
    G5{"Coordinate spaces\nseeded?"}
    G6{"Instance identity\nexists?"}

    REPAIR_SCHEMA["Repair: re-run\nCoordinateStore schema"]
    REPAIR_SPACES["Repair: seed missing\ncoordinate spaces"]
    REPAIR_IDENTITY["Repair: create\ninstance UUID"]

    METRICS["Collect metrics:\n• permanent_landmarks\n• active_warnings\n• total_events\n• file_nodes\n• noise_candidates\n• max_edge_weight"]

    QUORUM{"Quorum thresholds\ncrossed?"}

    Q1{"warnings ≥ 5?"}
    Q2{"noise > 20%\nof file_nodes?"}
    Q3{"decay overdue\n≥ 1 day?"}

    DECAY["run_decay_pass(days)\nReduce confidence on\nstale nodes + edges"]
    CONDENSE["Condense noise\nRemove file_nodes where:\n• confidence < 0.15\n• no landmark ownership\n• no events in 30 days"]
    STABILIZE["Expire stale warnings\nwhere decay_session ≤\ncurrent session count"]

    EXIT0(["exit 0: HEALTHY"])
    EXIT1(["exit 1: DEGRADED\noperational with warning"])
    EXIT2(["exit 2: CRITICAL\ndo not proceed"])

    START --> G1
    G1 -->|"NO"| EXIT2
    G1 -->|"YES"| G2
    G2 -->|"FAIL"| EXIT2
    G2 -->|"OK"| G3
    G3 -->|"missing"| REPAIR_SCHEMA
    REPAIR_SCHEMA --> G3
    G3 -->|"still missing"| EXIT1
    G3 -->|"present"| G4
    G4 -->|"NO"| EXIT2
    G4 -->|"YES"| G5
    G5 -->|"missing"| REPAIR_SPACES
    REPAIR_SPACES --> G6
    G5 -->|"present"| G6
    G6 -->|"missing"| REPAIR_IDENTITY
    REPAIR_IDENTITY --> METRICS
    G6 -->|"present"| METRICS
    METRICS --> Q1
    Q1 -->|"YES"| QUORUM
    Q2 -->|"YES"| QUORUM
    Q3 -->|"YES"| QUORUM
    Q1 -->|"NO"| Q2
    Q2 -->|"NO"| Q3
    Q3 -->|"NO"| EXIT0
    QUORUM --> DECAY
    DECAY --> CONDENSE
    CONDENSE --> STABILIZE
    STABILIZE --> EXIT0
```

---

## 4. Database Schema — Layer 1 (Bootstrap)

```mermaid
erDiagram
    LANDMARKS {
        TEXT landmark_id PK
        TEXT name
        TEXT description
        TEXT feature_path
        TEXT test_command
        INT  pass_count
        INT  is_permanent
        INT  session_number
        REAL created_at
        REAL last_verified
        TEXT origin_id
        TEXT project_id
    }

    GRADIENT_WARNINGS {
        TEXT warning_id PK
        TEXT space
        TEXT description
        TEXT approach
        TEXT correction
        INT  session_number
        REAL reinforced_at
        INT  decay_session
        REAL created_at
    }

    CONTRACTS {
        TEXT contract_id PK
        TEXT rule
        INT  evidence_count
        REAL confidence
        INT  is_active
        REAL created_at
        REAL last_fired
    }

    SESSIONS {
        TEXT session_id PK
        INT  session_number
        TEXT objective
        TEXT tasks_completed
        TEXT landmarks_added
        TEXT warnings_added
        TEXT graph_maturity
        REAL domain_confidence
        REAL toolpath_confidence
        REAL started_at
        REAL ended_at
    }

    COORDINATE_PATH {
        TEXT space PK
        TEXT coordinates
        REAL confidence
        REAL last_updated
    }

    WORK_ITEMS {
        TEXT item_id PK
        INT  gate
        TEXT step
        TEXT description
        TEXT spec_file
        TEXT test_command
        TEXT status
        TEXT claimed_by
        REAL claimed_at
        REAL heartbeat_at
        REAL completed_at
        TEXT result
        TEXT landmark_name
        TEXT warning_description
    }

    CODE_EVENTS {
        TEXT event_id PK
        INT  session_number
        TEXT agent_id
        TEXT event_type
        TEXT file_path
        TEXT description
        TEXT outcome
        REAL score
        TEXT detail
        TEXT landmark_id
        INT  gate
        REAL created_at
    }

    FILE_NODES {
        TEXT file_id PK
        TEXT file_path
        TEXT purpose
        TEXT language
        INT  edit_count
        INT  activation_count
        REAL confidence
        REAL z_trajectory
        REAL decay_rate
        TEXT last_agent
        REAL last_edited
        TEXT owning_landmark
        TEXT test_files
        TEXT thread_id
        INT  identifier_depth
        REAL created_at
    }

    TEST_NODES {
        TEXT test_id PK
        TEXT test_file
        TEXT test_name
        INT  total_runs
        INT  pass_count
        INT  fail_count
        REAL last_run
        TEXT last_outcome
        TEXT covers_files
        TEXT landmark_id
        REAL created_at
    }

    GRAPH_EDGES {
        TEXT edge_id PK
        TEXT source_type
        TEXT source_id
        TEXT target_type
        TEXT target_id
        TEXT relationship
        REAL weight
        INT  compound_count
        REAL decay_rate
        REAL last_scored
        TEXT shared_by
        REAL created_at
    }

    INSTANCE_REGISTRY {
        TEXT instance_id PK
        TEXT name
        TEXT owner
        REAL created_at
        REAL last_seen
        TEXT version
    }

    PROJECT_REGISTRY {
        TEXT project_id PK
        TEXT name
        TEXT path
        TEXT description
        TEXT tags
        REAL created_at
        REAL last_active
    }

    PINS {
        TEXT pin_id PK
        TEXT title
        TEXT pin_type
        TEXT content
        TEXT content_format
        TEXT tags
        TEXT file_refs
        TEXT image_refs
        TEXT url_refs
        TEXT project_id
        TEXT origin_id
        REAL created_at
        REAL updated_at
        INT  is_permanent
        TEXT ref_status
        REAL last_validated
    }

    PIN_LINKS {
        INT  link_id PK
        TEXT source_type
        TEXT source_id
        TEXT target_type
        TEXT target_id
        TEXT relationship
        REAL weight
        REAL created_at
    }

    MEMORY_CHAIN {
        TEXT entry_id PK
        TEXT prev_ref
        TEXT thread_id
        REAL session_ts
        TEXT coords_from
        TEXT coords_to
        TEXT nbl_outcome
        TEXT result
        TEXT insight
        TEXT landmark_id
        INT  overlap_count
        INT  distilled
        REAL created_at
    }

    CHECKPOINTS {
        TEXT session_id PK
        TEXT nbl
        TEXT active_task
        TEXT active_files
        TEXT unverified_edits
        TEXT warnings
        REAL created_at
        REAL updated_at
    }

    LANDMARK_BRIDGES {
        TEXT bridge_id PK
        TEXT local_landmark_id
        TEXT remote_project_id
        TEXT remote_instance_id
        TEXT remote_landmark_name
        TEXT remote_landmark_id
        REAL confidence
        TEXT bridge_type
        TEXT notes
        REAL created_at
    }

    LANDMARKS ||--o{ CODE_EVENTS : "landmark_id"
    LANDMARKS ||--o{ TEST_NODES : "landmark_id"
    LANDMARKS ||--o{ FILE_NODES : "owning_landmark"
    LANDMARKS ||--o{ LANDMARK_BRIDGES : "local_landmark_id"
    FILE_NODES ||--o{ GRAPH_EDGES : "source_id / target_id"
    TEST_NODES ||--o{ GRAPH_EDGES : "source_id"
    CODE_EVENTS }o--|| SESSIONS : "session_number"
    PINS ||--o{ PIN_LINKS : "source_id"
    PINS }o--|| PROJECT_REGISTRY : "project_id"
    PINS }o--|| INSTANCE_REGISTRY : "origin_id"
    LANDMARK_BRIDGES }o--|| PROJECT_REGISTRY : "remote_project_id"
    MEMORY_CHAIN }o--|| SESSIONS : "session_ts"
    CHECKPOINTS ||--|| SESSIONS : "session_id"
```

---

## 5. Database Schema — Layer 2 (Application Mycelium)

The application layer extends the bootstrap schema with additional tables for richer runtime memory:

```mermaid
erDiagram
    MYCELIUM_NODES {
        TEXT node_id PK
        TEXT space_id
        TEXT coordinates
        TEXT label
        REAL confidence
        INT  access_count
        REAL created_at
        REAL updated_at
    }

    MYCELIUM_EDGES {
        TEXT edge_id PK
        TEXT source_node_id
        TEXT target_node_id
        TEXT relationship
        REAL weight
        INT  compound_count
        REAL created_at
    }

    MYCELIUM_LANDMARKS {
        TEXT landmark_id PK
        TEXT task_class
        REAL cumulative_score
        INT  activation_count
        INT  is_permanent
        TEXT conversation_ref
        TEXT absorbed
        REAL created_at
    }

    MYCELIUM_PINS {
        TEXT pin_id PK
        TEXT title
        TEXT pin_type
        TEXT content
        TEXT tags
        TEXT file_refs
        TEXT project_id
        TEXT origin_id
        REAL created_at
        REAL updated_at
        INT  is_permanent
    }

    MYCELIUM_SPACES {
        TEXT space_id PK
        TEXT axes
        TEXT dtype
        TEXT value_range
        TEXT description
        INT  active
    }

    MYCELIUM_TRAVERSALS {
        TEXT traversal_id PK
        TEXT session_id
        TEXT path_node_ids
        REAL cumulative_score
        TEXT spaces_covered
        TEXT task_class
        REAL created_at
    }

    MYCELIUM_PLAN_STATS {
        TEXT stat_id PK
        TEXT session_id
        TEXT task_class
        TEXT strategy
        INT  total_steps
        INT  steps_completed
        INT  tokens_used
        REAL avg_step_duration_ms
        TEXT outcome
        INT  graph_mature
        REAL created_at
    }

    MYCELIUM_MCP_REGISTRY {
        TEXT server_id PK
        TEXT url
        TEXT content_hash
        REAL registered_at
    }

    SWARM_COLLABORATIONS {
        TEXT collab_id PK
        TEXT task_id
        TEXT primary_agent
        TEXT helper_agents
        INT  max_helpers
        TEXT status
        TEXT context_pin_id
        REAL created_at
        REAL updated_at
    }

    MYCELIUM_NODES ||--o{ MYCELIUM_EDGES : "source / target"
    MYCELIUM_NODES ||--o{ MYCELIUM_TRAVERSALS : "path_node_ids"
    MYCELIUM_LANDMARKS ||--o{ MYCELIUM_NODES : "absorbed landmark"
```

---

## 6. Event Recording — The Pheromone Trail (Layer 1)

Every agent action writes to the database. This is the trail that never breaks.

```mermaid
flowchart LR
    subgraph AGENT_ACTIONS["Agent Actions"]
        A1["file edit"]
        A2["file create"]
        A3["test run PASS"]
        A4["test run FAIL"]
        A5["note / decision"]
        A6["git commit"]
        A7["pin anchor"]
    end

    subgraph RECORD["record_code_event()"]
        SCORE["_compute_event_score()\ntest pass → 0.85\nfile edit → 0.70-0.80\nnote → 0.80\nfail informative → 0.20-0.65"]
        EVENT_ROW["INSERT code_events\n• event_id\n• session_number\n• agent_id\n• event_type\n• file_path\n• description\n• outcome\n• score\n• created_at"]
    end

    subgraph FILE_UPDATE["_upsert_file_node_inner()"]
        FN_CONF["confidence update\nnew = old × 0.80 + score × 0.20"]
        FN_Z["z_trajectory update\nz_delta = new_conf - old_conf\nnew_z = old_z × 0.70 + z_delta × 0.30"]
        FN_ACT["activation_count++\nedit_count++"]
        FN_PRIM["classify_topology_primitive()\nCORE · ACQUISITION · EXPLORATION\nEVOLUTION · ORBIT\n+ purpose field written"]
        FN_PURPOSE["purpose field\nnew nodes: EXPLORATION\nclassified from metrics\nvia _classify_from_metrics()"]
    end

    subgraph EDGE_UPDATE["record_test_run() — on test events"]
        EDGE_INS["INSERT graph_edges\nsource: test_node\ntarget: file_node\nrelationship: tests"]
        EDGE_PASS["PASS: weight × 1.10\ncompound_count++\n(pheromone reinforcement)"]
        EDGE_FAIL["FAIL: weight × 0.85\ncompound_count++\n(pheromone decay)"]
    end

    A1 & A2 & A5 & A6 --> RECORD
    A3 & A4 --> RECORD
    A7 -->|"add_pin()"| EVENT_ROW
    RECORD --> SCORE
    SCORE --> EVENT_ROW
    EVENT_ROW --> FILE_UPDATE
    FN_CONF --> FN_Z
    FN_Z --> FN_ACT
    FN_ACT --> FN_PRIM
    FN_PRIM --> FN_PURPOSE
    A3 & A4 --> EDGE_UPDATE
    EDGE_INS --> EDGE_PASS
    EDGE_INS --> EDGE_FAIL
```

---

## 7. Memory Compression Layers

This is how raw events become permanent truth. Cost flows down. Signal flows up.

```mermaid
flowchart BT
    subgraph L1["Layer 1 — Episodic (code_events / mycelium_traversals)"]
        EV["Raw events\nEvery file edit · test run · note · commit\nScore 0.0-1.0 per event\nDecays if not reinforced"]
    end

    subgraph L2["Layer 2 — Semantic (file_nodes / mycelium_nodes + graph_edges)"]
        FN["file_nodes / mycelium_nodes\nconfidence: running average of event scores\nz_trajectory: slope of confidence over time\nactivation_count: toward crystallization threshold\ntopology_primitive: CORE/ACQUISITION/EXPLORATION/EVOLUTION/ORBIT"]
        GE["graph_edges / mycelium_edges\nweight: compounds on test PASS (×1.10)\ndecays on test FAIL (×0.85)\ncompound_count: traversal strength\nshared_by: multiple threads = more stable"]
    end

    subgraph L3["Layer 3 — Landmark (landmarks / mycelium_landmarks)"]
        LM["Permanent Landmarks\npass_count ≥ 3 → is_permanent = 1\nNEVER decay\nOwn their file_nodes (slower decay rate)\nFoundation of the coordinate graph"]
    end

    subgraph L4["Layer 4 — Bridge (landmark_bridges + pins / mycelium_pins)"]
        BR["Cross-project Bridges\nequivalent · similar · inverse\nPatterns from project A bootstrap project B\nConfidence-weighted activation"]
        PN["PiNs\nAny knowledge artifact\nFile · Image · Doc · URL · Decision · Fragment\nPermanent flag: survives session clearing"]
    end

    subgraph L5["Layer 5 — Coordinate Path (coordinate_path / mycelium_spaces)"]
        CP["7 Coordinate Spaces\ndomain · conduct · style · chrono\ncontext · capability · toolpath\nFloating-point vectors\nNBL-encoded for agent consumption"]
    end

    EV -->|"score accumulates\ninto confidence"| FN
    EV -->|"test pass/fail\ncompounds edge weight"| GE
    FN -->|"activation_count ≥ 12\nconfidence rising\n3× test passes"| LM
    GE -->|"pheromone routes\nfeed routing decisions"| LM
    LM -->|"crystallized patterns\nbridge to other projects"| BR
    LM -->|"landmark reference\nin PiN links"| PN
    CP -->|"MYCELIUM header\n+ NBL sequence\n→ agent context"| L1
```

---

## 8. Topology Classification — What Each File Is Right Now

```mermaid
flowchart TD
    FN["file_node\nconfidence C\nz_trajectory Z\nactivation_count A\navg_edge_weight W (normalized 0-1)"]

    Q1{"Z ≥ +0.08?"}
    Q2{"Z ≤ -0.06\nAND C > 0.40?"}
    Q3{"C ≥ 0.65\nAND W ≥ 0.20\nAND |Z| < 0.06?"}
    Q4{"A ≥ 3\nAND C < 0.60\nAND |Z| < 0.10?"}

    CORE["CORE\nStable · battle-tested\nDo not break without\nunderstanding deps\nRoute modifier: ×1.15"]
    ACQUISITION["ACQUISITION\nActively converging\nConfidence rising\nRoute modifier: ×1.10"]
    EXPLORATION["EXPLORATION\nActive edits\nMixed confidence\nRoute modifier: ×1.00"]
    EVOLUTION["EVOLUTION\nWas important\nNow declining\nAsk why before touching\nRoute modifier: ×0.95"]
    ORBIT["ORBIT\nSupporting role\nNear-zero Z\nDeficiency signal\nRoute modifier: ×0.85"]

    FN --> Q1
    Q1 -->|"YES"| ACQUISITION
    Q1 -->|"NO"| Q2
    Q2 -->|"YES"| EVOLUTION
    Q2 -->|"NO"| Q3
    Q3 -->|"YES"| CORE
    Q3 -->|"NO"| Q4
    Q4 -->|"YES"| EXPLORATION
    Q4 -->|"NO"| ORBIT
```

---

## 9. Landmark Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Developing: add_landmark()\npass_count = 0

    Developing --> Developing: test runs\npass_count < 3

    Developing --> Permanent: verify_landmark()\npass_count ≥ 3\nis_permanent = 1

    Permanent --> Permanent: used across sessions\nnever decays\npass_count keeps growing

    Permanent --> Bridged: add_landmark_bridge()\nlinks to equivalent landmark\nin another project/instance

    Bridged --> Bridged: bridge.confidence updates\nremote activations reinforce

    Developing --> Expired: not reinforced\ndecay_pass removes\nlow-confidence file_nodes
```

---

## 10. Session Lifecycle — Layer 1 (Bootstrap)

```mermaid
sequenceDiagram
    participant P as Plugin (bootstrap.ts)
    participant I as session_start.py
    participant K as kyudo.py
    participant S as CoordinateStore
    participant DB as coordinates.db

    Note over P,DB: SESSION START

    P->>I: python3 bootstrap/session_start.py
    I->>K: run_kyudo()

    K->>DB: PRAGMA integrity_check
    DB-->>K: "ok"

    K->>DB: SELECT name FROM sqlite_master WHERE type='table'
    DB-->>K: [table list]

    K->>DB: UPDATE instance_registry SET last_seen = now
    DB-->>K: ok

    K->>DB: SELECT COUNT(*) FROM gradient_warnings WHERE decay_session > N
    DB-->>K: warning_count

    K->>DB: SELECT COUNT(*) FROM file_nodes WHERE confidence < 0.15
    DB-->>K: noise_count

    alt Quorum fires
        K->>S: run_decay_pass(days_elapsed)
        S->>DB: UPDATE file_nodes SET confidence = confidence × (1 - decay_rate × days)
        S->>DB: UPDATE graph_edges SET weight = weight × (1 - decay_rate × days)
        S->>DB: UPDATE coordinate_path SET confidence = confidence × (1 - rate × days)

        K->>DB: DELETE FROM file_nodes WHERE confidence < 0.15 AND owning_landmark IS NULL AND last_edited < 30_days_ago

        K->>DB: DELETE FROM gradient_warnings WHERE decay_session <= session_count
    end

    K-->>I: exit_code, health_report

    Note over I,DB: PAIRED READ-WRITE

    I->>S: get_semantic_header()
    S->>DB: SELECT * FROM landmarks WHERE is_permanent=1
    S->>DB: SELECT * FROM gradient_warnings WHERE decay_session > N
    S->>DB: SELECT * FROM contracts WHERE is_active=1 AND evidence_count >= 2
    S->>DB: SELECT * FROM graph_edges ORDER BY weight DESC LIMIT 6
    S->>DB: SELECT file_path, confidence, z_trajectory FROM file_nodes ORDER BY activation_count DESC LIMIT 30
    S->>DB: SELECT * FROM coordinate_path
    DB-->>S: all state data
    S-->>I: MYCELIUM header + full state

    I->>S: record_code_event(type="note", desc="Session started")
    S->>DB: INSERT INTO code_events (event_id, session_number, agent_id, event_type, description, outcome, score, created_at)
    S->>DB: UPDATE file_nodes SET confidence, z_trajectory, activation_count WHERE file_path = session marker
    DB-->>S: ok

    I-->>P: context block (KYUDO + MYCELIUM + NBL + STATE)
    P-->>Agent: inject as additionalContext

    Note over P,DB: DURING SESSION

    Agent->>S: record_code_event() on every action
    S->>DB: INSERT INTO code_events
    S->>DB: UPDATE file_nodes (confidence, z_trajectory, activation_count)

    Agent->>S: record_test_run() on every test
    S->>DB: INSERT/UPDATE test_nodes
    S->>DB: INSERT/UPDATE graph_edges (weight compounds on PASS, decays on FAIL)
    S->>DB: INSERT INTO code_events

    Agent->>S: add_gradient_warning() on failure
    S->>DB: INSERT INTO gradient_warnings

    Agent->>S: verify_landmark() on success
    S->>DB: UPDATE landmarks SET pass_count = pass_count + 1
    S->>DB: UPDATE landmarks SET is_permanent = 1 WHERE pass_count >= 3

    Note over P,DB: CONTEXT COMPRESSION

    P->>I: python3 bootstrap/session_start.py --compact
    I->>K: run_kyudo(status_only=True)
    K->>DB: [minimal checks only]
    K-->>I: KYUDO status line
    I->>S: get_semantic_header() compact
    S->>DB: [key tables only]
    S-->>I: compact state
    I->>S: record_code_event(type="note", desc="Context compressed — coordinate state preserved")
    S->>DB: INSERT INTO code_events
    I-->>P: compact context block
    P-->>Agent: inject as context

    Note over P,DB: SESSION END

    Agent->>S: record_session() via session_start.py
    S->>DB: INSERT INTO sessions (session_id, session_number, objective, tasks_completed, landmarks_added, warnings_added, graph_maturity, domain_confidence, toolpath_confidence, started_at, ended_at)
    S->>DB: UPDATE coordinate_path SET confidence WHERE space IN ('domain', 'toolpath')
```

---

## 11. Session Lifecycle — Layer 2 (Application Mycelium)

```mermaid
sequenceDiagram
    participant A as IRIS Agent
    participant O as MCMOrchestrator
    participant M as MyceliumInterface
    participant S as CoordinateStore
    participant DB as mycelium.db (SQLCipher)

    Note over A,DB: PRE-CALL (before LLM)

    A->>O: pre_call(messages, task)
    O->>O: _maybe_reload() — hot-reload JSON if changed
    O->>O: run_workflow("pre_call_flow", ctx)

    loop For each workflow step
        O->>O: _load_action(step.action)
        O->>M: action.execute(ctx, params)
        M->>S: ingest_statement / ingest_context
        S->>DB: UPSERT mycelium_nodes
    end

    M->>S: get_context_path(task, session_id)
    S->>DB: SELECT nodes WHERE confidence ≥ 0.6
    S->>DB: SELECT edges ORDER BY weight DESC
    S-->>M: MemoryPath
    M->>M: PathEncoder.encode(path)
    M->>M: ProfileRenderer.get_profile_section()
    M-->>O: context_path + profile
    O-->>A: enriched messages

    Note over A,DB: POST-TURN (after LLM response)

    A->>O: post_turn(messages, response_text, tool_name)
    O->>O: run_workflow("post_turn_flow", ctx)

    alt Compression fired
        O->>M: mcm_check_compress action
        M->>M: QuorumSensor.check_threshold()
        M->>M: QuorumReorganization.fire() if threshold crossed
        O-->>A: compressed=True, messages updated
    else No compression needed
        O->>M: record_outcome(path, "hit", session_id)
        M->>S: navigator.record_path_outcome()
        S->>DB: UPDATE mycelium_edges (weight compounds)
        S->>DB: INSERT mycelium_traversals
    end

    Note over A,DB: RECALL (memory retrieval)

    A->>O: recall(query)
    O->>O: run_workflow("recall_flow", ctx)
    O->>M: mcm_recall action
    M->>S: ResonanceScorer.score(query)
    S->>DB: SELECT mycelium_nodes WHERE resonance > threshold
    M->>S: EpisodeIndexer.assemble_episodic_context()
    S->>DB: SELECT episodes WHERE relevance > threshold
    M-->>O: recall_results
    O-->>A: relevant memories

    Note over A,DB: SWARM (compound collaboration)

    A->>O: create_collaboration(task_id, summary)
    O->>M: SwarmCoordinator.create_collaboration()
    M->>DB: INSERT INTO swarm_collaborations
    A->>O: maybe_open(collab_id, progress_pct)
    M->>DB: UPDATE swarm_collaborations SET status='compound_open'
    A->>O: join_task(collab_id) — helper agent
    M->>DB: UPDATE swarm_collaborations SET helper_agents
    M->>S: load_pin(context_pin_id) + episodic context
    S-->>A: shared context for compound work
```

---

## 12. Quorum Sensing — Signal Accumulation

```mermaid
flowchart LR
    subgraph SIGNALS["Threat / Noise Signals"]
        S1["warning_count\n≥ 5 active warnings\nweight: threshold crossing"]
        S2["noise_density\n≥ 20% of file_nodes\nbelow confidence 0.15"]
        S3["decay_overdue\n≥ 1 day since\nlast session"]
    end

    subgraph ACCUMULATION["Signal Accumulation"]
        ACC["Any single signal\ncrosses threshold\n→ quorum fires\n\nAll signals below\n→ stable, no action"]
    end

    subgraph RESPONSE["Reorganization Response"]
        R1["1. Decay pass\nreduce confidence on\nstale nodes + edges\nbased on days elapsed"]
        R2["2. Condense noise\nremove file_nodes where:\n• confidence < 0.15\n• no landmark ownership\n• no events in 30 days"]
        R3["3. Stabilize warnings\nexpire gradient_warnings\nwhere decay_session ≤\ncurrent session_count"]
    end

    subgraph DB_WRITES["DB Writes"]
        W1["UPDATE file_nodes\nSET confidence = confidence\n× (1 - decay_rate × days)"]
        W2["UPDATE graph_edges\nSET weight = weight\n× (1 - decay_rate × days)"]
        W3["DELETE FROM file_nodes\nWHERE confidence < 0.15\nAND owning_landmark IS NULL\nAND last_edited < 30d"]
        W4["DELETE FROM gradient_warnings\nWHERE decay_session <= N"]
    end

    S1 & S2 & S3 --> ACC
    ACC -->|"quorum fires"| R1
    R1 --> R2
    R2 --> R3
    R1 --> W1 & W2
    R2 --> W3
    R3 --> W4
```

---

## 13. Cross-Project Landmark Bridges

```mermaid
flowchart TD
    subgraph PROJECT_A["Project A (e.g. IRIS)"]
        LM_A["Landmark: coordinate_store\npass_count: 12\nis_permanent: 1\norigin_id: midas-desktop-uuid"]
    end

    subgraph BRIDGE["landmark_bridges table"]
        BR["bridge_id: bridge_abc\nlocal_landmark_id: lm_coordinate_store\nremote_landmark_name: g1_api_healthy\nremote_project_id: ember-project-uuid\nremote_instance_id: midas-desktop-uuid\nconfidence: 0.95\nbridge_type: equivalent"]
    end

    subgraph PROJECT_B["Project B (e.g. Ember)"]
        LM_B["Landmark: g1_api_healthy\npass_count: 7\nis_permanent: 1"]
    end

    subgraph EFFECT["Bootstrap Effect"]
        FAST["New project session:\nread landmark_bridges\nActivate equivalent landmarks\nfrom prior projects\nAgent starts from session N\nnot session 1"]
    end

    LM_A -->|"pin.py --bridge"| BRIDGE
    BRIDGE -->|"points to"| LM_B
    BRIDGE -->|"on session start\nget_landmark_bridges()"| FAST
```

---

## 14. NBL Output — DB State as Numbers

```mermaid
flowchart LR
    subgraph DB_READS["Database Reads"]
        R1["work_items\ncurrent gate + completion ratio\n→ POSITION 000-999"]
        R2["graph_edges\nmax(weight) / 5.0\n→ RESOURCE 000-999"]
        R3["gradient_warnings\nactive count × 100\n→ HAZARD 000-999"]
        R4["landmarks\npermanent count + confidence blend\n→ LANDMARKS 000-999"]
        R5["coordinate_path\noverall confidence\n→ CONFIDENCE 000-999"]
    end

    subgraph NBL_OUT["NBL Output"]
        SEQ["412 387 042 603 750\nPOS RES HAZ LMK CNF"]
        DELTA["Delta mode:\nPOS+12→412 RES-45→342\nHAZ=042 LMK+3→603 CNF=750"]
        COMPACT["Compact line:\nNBL:412 387 042 603 750 | TOPO:C:3 A:2 | PINS:2★/8"]
    end

    subgraph PIN_OUT["PiN Addresses"]
        P1["p000[D★] Decision: API framework"]
        P2["p001[F ] bootstrap/coordinates.py"]
        P3["p002[C ] IRIS Architecture Spec"]
    end

    R1 --> SEQ
    R2 --> SEQ
    R3 --> SEQ
    R4 --> SEQ
    R5 --> SEQ
    SEQ --> DELTA
    SEQ --> COMPACT
    SEQ --> P1 & P2 & P3
```

---

## 15. Layer 1 File Map — Bootstrap Scripts

| File | Role | DB Tables Touched | Called By |
|---|---|---|---|
| `coordinates.py` | Core store — all DB operations (3232 lines) | ALL | Everything |
| `session_start.py` | Single entry point — paired read-write + reasoning engine (650 lines) | ALL (read) · `code_events`, `instance_registry` (write) | Plugin · manual |
| `pin.py` | PiN CLI — anchor knowledge artifacts (747 lines). Supports `--json-stdin` for MCP server to avoid shell escaping. | `pins`, `pin_links`, `landmark_bridges`, `project_registry` | MCP server · manual |
| `kyudo.py` | Health check + quorum + reorganization (241 lines) | ALL (read) · `file_nodes`, `graph_edges`, `gradient_warnings`, `instance_registry` (write) | `session_start.py` |
| `mcm_protocol/behavior_primitives.json` | Single source of truth — prescriptive workflow, chain data, topology, suggested_next, event recording, pin_creation, model-adaptive configs, reasoning enable/mode (202 lines) | None (config only) | Plugin · MCP server |
| `reasoning/__init__.py` | ReasoningEngine — module loader, escalation/de-escalation, 5 injection points (327 lines) | None (reads via CoordinateStore) | `session_start.py` |
| `reasoning/base.py` | ReasoningContext dataclass + ReasoningModule base class (103 lines) | None | `reasoning/__init__.py` |
| `reasoning/nbl_expansion.py` | Layer A: NBL reasoning flags — edit_trust, explore_guidance, confidence_level | None | `ReasoningEngine.inject_nbl_reasoning()` |
| `reasoning/navigate_reasoning.py` | Layer B: File-specific prescriptive guidance by topology + pheromone routes + escalation triggers | None | `ReasoningEngine.inject_navigate_reasoning()` |
| `reasoning/session_reasoning.py` | Layer C: Global session guidance by confidence + topology + PiN density | None | `ReasoningEngine.inject_session_reasoning()` |
| `reasoning/task_reasoning.py` | Layer D: Task complexity detection (simple/complex/escalation) with regex stemming | None | `ReasoningEngine.inject_task_reasoning()` |
| `reasoning/event_reasoning.py` | Layer E: Coordinate event trail for bug-fix/refactor tasks (smart_events mode only) | None | `ReasoningEngine.inject_event_reasoning()` |
| `mcm_protocol/reasoning_modules/registry.json` | Mode registry: off, smart, smart_events, quality (60 lines) | None (config only) | `ReasoningEngine._load_modules()` |
| `mcm_protocol/reasoning_modules/*.json` | Per-module JSON configs (5 files) | None (config only) | Individual modules |

### Absorbed Scripts (no longer separate files)

These functions were consolidated into existing files during simplification:

| Former Script | Absorbed Into | What It Did |
|---|---|---|
| `record_event.py` | `session_start.py` | Event recording via `--event` flag |
| `agent_context.py` | `coordinates.py` | Work queue claim/complete |
| `query_graph.py` | `coordinates.py` | Graph queries, routes, topology |
| `update_coordinates.py` | `session_start.py` | Session end recording |
| `mid_session_snapshot.py` | MCP `mcm_compress` tool | Mid-session state save |
| `nbl.py` | `session_start.py` | NBL generation via `--nbl` flag |

---

## 16. Layer 2 File Map — Application Mycelium

| Module | Role | DB Tables Touched | Called By |
|---|---|---|---|
| `mycelium/interface.py` | Single public boundary for all Mycelium operations | ALL | `MCMOrchestrator`, `MemoryInterface` |
| `mycelium/store.py` | Core store — node/edge CRUD | `mycelium_nodes`, `mycelium_edges`, `mycelium_spaces` | `MyceliumInterface` |
| `mycelium/navigator.py` | Path traversal from task text | `mycelium_nodes`, `mycelium_edges`, `mycelium_traversals` | `MyceliumInterface` |
| `mycelium/encoder.py` | Compact coordinate path encoding | None (pure computation) | `MyceliumInterface` |
| `mycelium/scorer.py` | Edge scoring + decay | `mycelium_edges` | `MyceliumInterface` |
| `mycelium/landmark.py` | Landmark condensation + index | `mycelium_landmarks` | `MyceliumInterface` |
| `mycelium/profile.py` | Human-readable profile rendering | `mycelium_nodes`, `mycelium_landmarks` | `MyceliumInterface` |
| `mycelium/resonance.py` | Episode scoring + retrieval | `mycelium_nodes`, `mycelium_edges` | `MyceliumInterface` |
| `mycelium/extractor.py` | Coordinate extraction from text/hardware/sessions | `mycelium_nodes` | `MyceliumInterface` |
| `mycelium/topology.py` | Session position tracking + topology context | `mycelium_nodes`, `mycelium_edges` | `MyceliumInterface` |
| `mycelium/kyudo.py` | Quorum sensing + cell wall security + task classification | `mycelium_nodes`, `mycelium_edges` | `MyceliumInterface` |
| `mcm_protocol/orchestrator.py` | JSON-driven context lifecycle manager | None (delegates to actions) | `agent_kernel.py` |
| `mcm_protocol/schemas.py` | Pydantic v2 models for all JSON structures | None (validation only) | `orchestrator.py` |
| `mcm_protocol/actions/` | Action modules (dcp_prune, mcm_recall, etc.) | Various | `orchestrator.py` |
| `swarm/coordinator.py` | Compound multi-agent collaboration | `swarm_collaborations`, `mycelium_pins` | `MCMOrchestrator` |
| `swarm/signals.py` | Signal posting for swarm coordination | `swarm_collaborations` | `coordinator.py` |
| `swarm/context_control.py` | Context window management for helpers | None (computation) | `coordinator.py` |

---

## 17. The Throughput Principles Applied

```mermaid
flowchart TD
    subgraph EXPANSION["EXPANSION\nDB state → agent context"]
        E1["Layer 1: session_start.py reads full DB state\nLandmarks · Warnings · Contracts\nPheromone routes · Topology\nCoordinate path · PiNs · Work queue\n\nLayer 2: MyceliumInterface.get_context_path()\nNavigates graph from task text\nEncodes path + renders profile\nReturns zone headers + coordinate path"]
        E2["Output: KYUDO + MYCELIUM + NBL\n~50 tokens of dense signal\nReplaces 2000+ tokens of re-reading files"]
    end

    subgraph CONDENSATION["CONDENSATION\nraw events → permanent truth"]
        C1["Layer 1: code_events → file_node confidence\nfile_node confidence → pheromone edges\nedge weight → navigation routes\n3× test passes → permanent landmark\nlandmark + bridge → cross-project pattern\n\nLayer 2: traversals → node confidence\nnode confidence → edge weight compounds\ncumulative_score → landmark crystallization\nlandmark → profile section rendering\nprofile → context path for next call"]
        C2["Cost per session: decreases\nSignal per token: increases\nContext window: never fills with history\nbecause history is already compressed"]
    end

    subgraph REORGANIZATION["REORGANIZATION\nnoise → stability"]
        R1["Layer 1: kyudo.py quorum\nwarnings accumulate\nnoise density rises\ndecay is overdue\n\nLayer 2: QuorumSensor\nthreat_level crosses threshold\nanomaly signals accumulate\nmaintenance overdue"]
        R2["Layer 1: decay stale nodes\ncondense noise\nexpire old warnings\n\nLayer 2: QuorumReorganization.fire()\ndecay edges (EdgeScorer.apply_decay)\ncondense nodes (MapManager.run_condense)\nexpand nodes (MapManager.run_expand)\ndecay landmark edges\nrender dirty profile sections\nrun topology maintenance"]
    end

    EXPANSION -->|"agent acts\nevents recorded"| CONDENSATION
    CONDENSATION -->|"noise accumulates\nquorum threshold crossed"| REORGANIZATION
    REORGANIZATION -->|"graph stable\nnext session cheaper"| EXPANSION
```

---

## 18. MCMOrchestrator — JSON-Driven Workflows (Layer 2)

The application layer uses JSON configuration files to define context lifecycle workflows, making the protocol hot-reloadable without code changes.

```mermaid
flowchart TD
    subgraph JSON["JSON Protocol Files"]
        CORE["mcm_core.json\nprotocol_version · compression config\nDCP config · enabled flag"]
        NBL["nbl_schema.json\nNBL format · MITO tag config\nfallback strategy"]
        RECALL["recall_rules.json\nfallback ladder passes\nmin_similarity · max_results"]
        COLLAB["collaboration_rules.json\ncompound mode config\njoin policy · context control codes"]
        WF["workflows/*.json\npre_call_flow · post_turn_flow\nrecall_flow · swarm_flow"]
    end

    subgraph ORCH["MCMOrchestrator"]
        LOAD["_load_protocol()\nBatch-load all JSON\nValidate with Pydantic v2\nSnapshot mtimes"]
        RELOAD["_maybe_reload()\nCompare mtimes\nHot-reload on change"]
        RUN["run_workflow(name, ctx)\nLook up workflow by name\nExecute steps in order\nHonour on_error: continue | abort"]
        ACTION["_load_action(name)\nImport lazily from\nmcm_protocol/actions/\nCache for reuse"]
    end

    subgraph ACTIONS["Action Modules"]
        A1["dcp_prune\nPrune context by DCP rules"]
        A2["mcm_recall\nMulti-pass memory retrieval"]
        A3["mcm_check_compress\nCheck if compression needed"]
        A4["output_parse\nParse LLM output for signals"]
        A5["mito_inject\nInject MITO context tags"]
        A6["pacman_recall\nPAC-MAN episodic recall"]
        A7["pacman_fragment\nFragment context for recall"]
        A8["swarm_check\nCheck swarm collaboration status"]
    end

    JSON --> LOAD
    LOAD --> ORCH
    ORCH --> RELOAD
    ORCH --> RUN
    RUN --> ACTION
    ACTION --> ACTIONS
```

---

## 19. SwarmCoordinator — Compound Collaboration (Layer 2)

```mermaid
flowchart TD
    subgraph PRIMARY["Primary Agent"]
        P1["create_collaboration()\nRegister task in DB"]
        P2["maybe_open()\nOpen for compound when\nprogress ≥ 75%"]
        P3["signal_finished_early()\nBroadcast availability\nfor compound joining"]
    end

    subgraph HELPER["Helper Agent"]
        H1["find_joinable_tasks()\nPoll DB for compound_open tasks"]
        H2["join_task()\nSelf-assign as helper\nLoad shared context"]
        H3["complete_helper()\nSignal contribution done"]
    end

    subgraph DB["swarm_collaborations table"]
        D1["collab_id · task_id\nprimary_agent · helper_agents\nstatus · context_pin_id\nmax_helpers · timestamps"]
    end

    subgraph CONTEXT["Context Loading"]
        C1["mycelium_pins\nShared context artifact\nPinned by primary"]
        C2["episodic memory\nPAC-MAN recall\nTask-relevant episodes"]
    end

    P1 --> D1
    P2 --> D1
    P3 --> D1
    H1 --> D1
    H2 --> D1
    H2 --> CONTEXT
    CONTEXT --> C1
    CONTEXT --> C2
    H3 --> D1
```

---

## 20. Data Transfer — Layer 1 → Layer 2

When the Tauri app launches, the bootstrap database transfers to the application:

```mermaid
flowchart LR
    subgraph BOOTSTRAP["Layer 1: Development"]
        B1["coordinates.db\nSQLite, unencrypted\n13 tables"]
        B2["bootstrap/signals/\nGate completion events"]
        B3["data/kyudo.log\nHealth check logs"]
    end

    subgraph TRANSFER["Transfer Protocol"]
        T1["1. Tauri app detects coordinates.db"]
        T2["2. Schema compatibility check\n(bootstrap schema ⊆ mycelium schema)"]
        T3["3. Migrate data:\nlandmarks → mycelium_landmarks\nfile_nodes → mycelium_nodes\ngraph_edges → mycelium_edges\npins → mycelium_pins\ncoordinate_path → mycelium_spaces"]
        T4["4. Encrypt with SQLCipher"]
        T5["5. Bootstrap DB archived\nmycelium.db becomes source of truth"]
    end

    subgraph APPLICATION["Layer 2: Application"]
        A1["mycelium.db\nSQLCipher, encrypted\n20+ tables"]
        A2["MyceliumInterface\nFull runtime memory"]
        A3["MCMOrchestrator\nJSON-driven workflows"]
    end

    B1 --> T1
    B2 --> T1
    T1 --> T2
    T2 --> T3
    T3 --> T4
    T4 --> T5
    T5 --> A1
    A1 --> A2
    A2 --> A3
```

---

---

## 21. Plugin System — Layer 1 (Archived) vs SDK (Current)

> **ARCHIVED**: `bootstrap.ts` (Layer 1) is archived. All active projects use `mcm-plugin.js` (SDK). Layer 1 documentation is preserved for historical reference only.

There are **two distinct OpenCode plugins** in the codebase. They are independent. `bootstrap.ts` was the original development scaffold; `mcm-plugin.js` is the packaged SDK plugin used by all current projects.

| | **bootstrap.ts** (Layer 1) | **mcm-plugin.js** (SDK) |
|---|---|---|
| **File** | `~/.opencode/plugin/bootstrap.ts` | `~/.opencode/plugin/mcm-plugin.js` |
| **Purpose** | Development scaffold — this repo | Packaged SDK — any project |
| **Calls** | `python3 bootstrap/session_start.py` | `mcm <cmd>` (CLI) |
| **Config** | `behavior_primitives.json` | Hardcoded defaults + `mcm/actions/*.json` |
| **Hooks** | 7 hooks (incl. permission.ask, messages.transform) | 5 hooks ( leaner, no permission hook) |
| **NBL Injection** | Compact only (system prompt) | **Split**: compact in system prompt, rich in first message |
| **DB Path** | Fixed: `data/databases/coordinates.db` | Resolved: env → symlink → default |
| **Auto-Record** | Yes, via `session_start.py --event` | Yes, via `mcm event record --type` |
| **MCP Server** | `~/.opencode/mcp-server/index.js` (Node.js) | `mcm-mcp` (Python, stdio) |

### Layer 1 Plugin — bootstrap.ts

The Layer 1 plugin is the bridge between the coding agent and the MCM bootstrap layer. It runs 7 hooks that intercept agent lifecycle events. All behavior is config-driven via `behavior_primitives.json`.

```mermaid
flowchart TD
    subgraph OPENCODE["OpenCode Runtime"]
        AGENT["🤖 Agent (Claude / OpenCode)"]
    end

    subgraph CONFIG["Config Layer (behavior_primitives.json)"]
        CFG["Single source of truth\n• Prescriptive workflow steps\n• Chain data format\n• Topology warnings vs topology_only\n• Suggested next descriptions\n• Event recording mappings\n• Model-adaptive configs"]
    end

    subgraph PLUGIN["bootstrap.ts — 7 Hooks"]
        H1["event\nsession.created → start session\nsession.idle → end session\nsession.deleted → clear state"]
        H2["experimental.chat.system.transform\nInject MCM workflow system prompt\nNBL decoding instructions\nCompression protocol"]
        H3["chat.message\nFirst message → run session_start.py\nDetect file edits/creates\nDetect git commits\nAuto-record navigate/read/glob/grep/lsp/bash\nRecord all as code_events"]
        H4["permission.ask\nAuto-approve python3 bootstrap/*\nAuto-approve node mcp-server calls"]
        H5["experimental.chat.messages.transform\nInject unverified edit reminders\nTrack edit→test verification"]
        H6["experimental.session.compacting\nSave checkpoint to DB\nCreate compaction PiN\nClear unverified edits"]
        H7["Config-driven chain transitions\nRead behavior_primitives.json\nLookup chain data format\nLookup event recording mappings"]
    end

    subgraph SCRIPTS["Bootstrap Python Scripts"]
        S1["session_start.py\n--nbl · --compact · --event\n--claim · --complete"]
        S2["kyudo.py\nHealth gate + quorum"]
        S3["pin.py\n--add · --search · --list\n--link · --bridge"]
        S4["coordinates.py\nCore DB operations"]
    end

    subgraph DB["coordinates.db"]
        TABLES["16 tables\nlandmarks · events · nodes\nedges · pins · sessions\nwarnings · contracts\ncheckpoints · chain · etc."]
    end

    AGENT -->|"lifecycle events"| PLUGIN
    CONFIG -->|"loadBehaviorConfig()"| PLUGIN
    H1 --> S1
    H2 -->|"inject system prompt"| AGENT
    H3 --> S1
    H4 -->|"auto-approve"| AGENT
    H5 -->|"inject reminders"| AGENT
    H6 --> S1
    H6 --> S3
    H7 -->|"chain transitions"| S1
    S1 --> S4
    S3 --> S4
    S4 --> DB
```

### Hook Details

| Hook | Trigger | Action |
|---|---|---|
| `event` | `session.created` | Run `session_start.py` to initialize session, record session start event |
| `event` | `session.idle` | Calculate session duration, record session end event |
| `event` | `session.deleted` | Clear session state maps (bootstrappedSessions, idleSessions) |
| `experimental.chat.system.transform` | System prompt assembly | Inject MCM workflow instructions: decode NBL, navigate before edit, record edits, compress when heavy |
| `chat.message` | First user message | Run `session_start.py --compact` to get KYUDO + MYCELIUM + NBL state |
| `chat.message` | File edit detected | Run `session_start.py --event file_edit --file <path>` |
| `chat.message` | File create detected | Run `session_start.py --event file_create --file <path>` |
| `chat.message` | Git commit detected | Run `session_start.py --event note --desc "Git commit: ..."` |
| `chat.message` | `navigate`/`bootstrap_navigate` called | Auto-record as `navigate` event (chain: toolpath→context) |
| `chat.message` | `read`/`glob`/`grep`/`lsp_diagnostics` called | Auto-record as `read` event (chain: context→context) |
| `chat.message` | Bash verification command detected | Auto-record as `test_run` event (chain: conduct→domain) |
| `permission.ask` | `python3 bootstrap/*` | Auto-approve (status: allow) |
| `experimental.chat.messages.transform` | Unverified edits exist | Inject reminder: "These files have unverified edits: [list]. Call record_test() to verify." |
| `experimental.session.compacting` | Context compression | Save checkpoint to DB, create compaction PiN, clear unverified edits |

### Auto-Recording

The plugin automatically records coordinate events for tool calls that the agent makes without needing explicit MCP tool calls. This ensures the pheromone trail is complete even when the agent uses native tools instead of bootstrap MCP tools.

| Agent Tool | Recorded As | Chain Transition | Source |
|---|---|---|---|
| `navigate` / `bootstrap_navigate` | `navigate` | toolpath→context | behavior_primitives.json |
| `read` / `glob` / `grep` / `lsp_diagnostics` | `read` | context→context | behavior_primitives.json |
| Bash verification commands | `test_run` | conduct→domain | behavior_primitives.json |
| `edit` / `write` | `file_edit` / `file_create` | context,toolpath→conduct | behavior_primitives.json |

### Config-Driven Chain Transitions

Chain transitions are no longer hardcoded in the plugin. Instead, `loadBehaviorConfig()` reads `behavior_primitives.json` and looks up the chain transition for each event type. This means changing the chain format from descriptive to prescriptive (or vice versa) requires only a JSON edit, not a code change.

```
Old: if (eventType === 'file_edit') chain = 'context,toolpath→conduct'
New: const chain = config.event_recording.auto_record[eventType]?.chain || 'context→context'
```

---

## 22. MCP Servers — Two Implementations

There are **two MCP server implementations**. They expose the same conceptual tools but use different transports and architectures.

| | **Layer 1 MCP** (bootstrap) | **SDK MCP** (mcm-mcp) |
|---|---|---|
| **File** | `~/.opencode/mcp-server/index.js` | `mcm/mcp.py` (in SDK package) |
| **Language** | Node.js / ESM | Python 3.12+ |
| **Transport** | stdio (MCP SDK v2) | stdio (MCP SDK v1.27+) |
| **Tools** | 15 tools | 11 tools ( leaner) |
| **Delegate to** | `python3 bootstrap/*.py` via `execFile` + `spawn` | `MCMClient` methods directly |
| **JSON stdin** | `runScriptStdin()` with `spawn` + manual stdin write | N/A (direct Python calls) |
| **Suggested next** | From `behavior_primitives.json` | Hardcoded in `mcp.py` |
| **Reasoning** | Via `session_start.py --mode navigate` | Direct `ReasoningProtocol` injection |

### Layer 1 MCP Server — 15 Tools + 2 Resources + 1 Prompt [ARCHIVED]

> **ARCHIVED**: The Node.js MCP server (`~/.opencode/mcp-server/index.js`) is part of the archived Layer 1 bootstrap. The SDK uses `mcm-mcp` (Python, ~150 lines) which calls `MCMClient` directly.

**Historical reference** — The bootstrap MCP server exposed the bootstrap layer as Model Context Protocol tools. It read `behavior_primitives.json` for suggested next-step descriptions.

**Critical Fix (April 2026):** `runScriptStdin()` was broken because `execAsync` does not support the `input` option. Fixed by using `child_process.spawn` with manual `child.stdin.write()` and `child.stdin.end()`. This affects `pin_add`, `record_create`, and any tool passing JSON via stdin.

```mermaid
flowchart TD
    subgraph CONFIG["Config Layer (behavior_primitives.json)"]
        CFG["Suggested next descriptions\nfor 8 key tools\nFallback to DEFAULT_SUGGESTED_NEXT"]
    end

    subgraph MCP["MCP Server v2.0 (Node.js/ESM)"]
        direction TB
        subgraph TOOLS["15 Tools"]
            T1["get_session\nDecode NBL state\nGet session context\n→ After: navigate(file)"]
            T2["navigate\nFile topology + pheromone routes\n+ gradient warnings\n→ After: edit, verify, record_test"]
            T3["record_edit\nTrack file edit in DB\n→ After: verify, record_test"]
            T4["record_create\nTrack file creation in DB\nAuto-creates PiN (file, rich)"]
            T5["record_test\nTrack test pass/fail\nClear unverified edits\n→ After: pin_add, mcm_compress"]
            T6["claim_work\nClaim next work item"]
            T7["complete_task\nMark work item done"]
            T8["advance_gate\nRecord gate advancement"]
            T9["mcm_compress\nSave checkpoint to DB\n~100 token response\n→ After: compress() to prune context"]
            T10["mcm_recall\nSearch PiNs + state\n+ checkpoint recovery\n→ After: edit_file (not re-read)"]
            T11["pin_add\nAnchor knowledge node\nJSON stdin for rich content\n→ After: mcm_compress"]
            T12["pin_search\nSearch PiNs by query\n→ After: navigate(file)"]
            T13["pin_list\nList PiNs with filters"]
            T14["pin_link\nLink two nodes"]
        end

        subgraph RESOURCES["2 Resources"]
            R1["bootstrap://state\nCurrent session state"]
            R2["bootstrap://goals\nProject goals from GOALS.md"]
        end

        subgraph PROMPTS["1 Prompt"]
            P1["start_session\nInitialize MCM session\nDecode NBL + orient"]
        end
    end

    subgraph SCRIPTS["Python Scripts"]
        S1["session_start.py"]
        S2["pin.py"]
        S3["kyudo.py"]
    end

    CONFIG -->|"loadSuggestedNext()"| MCP
    T1 --> S1
    T2 --> S3
    T2 --> S1
    T3 --> S1
    T4 --> S1
    T5 --> S1
    T6 --> S1
    T7 --> S1
    T8 --> S1
    T9 --> S1
    T10 --> S2
    T10 --> S1
    T11 --> S2
    T12 --> S2
    T13 --> S2
    T14 --> S2
    R1 --> S1
    R2 -->|"read GOALS.md"| R2
```

### Suggested Next — Config-Driven Workflow Guidance

Each tool response includes a `suggested_next` field that guides the agent through the prescriptive workflow. In the SDK, these descriptions are loaded from `mcm/actions/suggested.json` via `loadActionConfig()`, falling back to hardcoded `DEFAULT_CONFIG.suggested_next` if the config is missing.

| Tool | Suggested Next (from `mcm/actions/suggested.json`) |
|---|---|
| `get_session` | "After: call navigate(file) before editing." |
| `navigate` | "After: edit the file, then verify with a test command, then call record_test(file, 'pass')." |
| `record_edit` | "After: verify your edit (syntax, quality, tests), then call record_test(file, 'pass')." |
| `record_test` | "After: if task is done, call pin_add(title, 'decision', tags=['mcm']) to save what you learned, then mcm_compress() to free context." |
| `mcm_compress` | "After: call compress() to prune context, then mcm_recall(query) to recover knowledge — do NOT re-read entire files, use grep/sed for specific lines." |
| `mcm_recall` | "After: proceed to edit_file() to make the change. If you need specific code, use run_command with grep/sed — do NOT re-read the entire file." |
| `pin_add` | "After: if task is complete, call mcm_compress() to free context. Otherwise continue with navigate(file)." |
| `pin_search` | "After: use the PiN context to make informed decisions, call navigate(file) before editing referenced files." |

### Tool → Script Mapping

| MCP Tool | Script Called | Arguments |
|---|---|---|
| `get_session` | `session_start.py` | `[--compact]` |
| `navigate` | `pin.py --search` + `session_start.py --event` + inline Python for topology | `file` |
| `record_edit` | `session_start.py --event file_edit --file` | `file`, `description` |
| `record_create` | `session_start.py --event file_create --file` + `pin.py --json-stdin` | `file`, `description` → auto-PiN (type=file, format=rich) |
| `record_test` | `session_start.py --event test_run --file --result` | `file`, `result`, `covers`, `description` |
| `claim_work` | `session_start.py --claim` | `agent_id` |
| `complete_task` | `session_start.py --complete` | `item_id`, `agent_id`, `result`, `landmark` |
| `advance_gate` | `session_start.py --event note --desc` | `tasks` |
| `mcm_compress` | `session_start.py --nbl` + `session_start.py --compact` + inline Python for checkpoint | `active_task`, `active_files` |
| `mcm_recall` | `pin.py --search` + `session_start.py --compact` + inline Python for checkpoint | `query` |
| `pin_add` | `pin.py --json-stdin` | `title`, `type`, `content`, `content_format`, `tags`, `file_refs`, `url_refs`, `image_refs`, `permanent` |
| `pin_search` | `pin.py --search` | `query`, `limit` |
| `pin_list` | `pin.py --list` | `pin_type`, `permanent`, `limit` |
| `pin_link` | `pin.py --link` | `source`, `target`, `relationship` |

---

## 23. DCP — Dynamic Context Pruning [DEPRECATED]

> **DEPRECATED**: DCP (`@tarquinen/opencode-dcp`) has been replaced by native token-based context pruning built directly into `mcm-plugin.js` (SDK v0.4+). The plugin now handles turn protection, deduplication, error purge, and read elision without an external dependency. See the SDK plugin's `ContextPruner` class and `mcm/actions/pruning.json` for the current implementation.

**Historical reference** — DCP was the context management layer that sat above the MCM bootstrap. It controlled what gets compressed, what gets protected, and when compression happens.

```mermaid
flowchart TD
    subgraph DCP["DCP Configuration (dcp.jsonc)"]
        direction TB
        COMPRESS["compress\nenabled: true\nmode: range\nprotectUserMessages: true\nsummaryBuffer: true"]
        TURN["turnProtection\nenabled: true\nturns: 6\nProtects last 6 turns from pruning"]
        DEDUP["strategies.deduplication\nenabled: true\nRemoves duplicate tool calls"]
        PURGE["strategies.purgeErrors\nenabled: true\nturns: 4\nRemoves errors older than 4 turns"]
        PROTECT["protectedTools\nnavigate · get_session · mcm_compress\nmcm_recall · pin_add · pin_search\npin_list · pin_link · record_edit\nrecord_test · record_create\nbootstrap_get_session · bootstrap_navigate\nbootstrap_record_edit · bootstrap_record_test"]
        FILES["protectedFilePatterns\nbootstrap/coordinates.py\nbootstrap/session_start.py\nbootstrap/pin.py\ndata/coordinates.db"]
    end

    subgraph FLOW["DCP Flow"]
        F1["Agent makes tool call"]
        F2["DCP intercepts"]
        F3{"Is tool protected?"}
        F4["YES: Never prune\nPreserve in context"]
        F5["NO: Subject to\ncompression rules"]
        F6{"Is file protected?"}
        F7["YES: Never prune\nfile content"]
        F8["NO: Subject to\ncompression rules"]
    end

    subgraph MCM["MCM Integration"]
        M1["mcm_compress()\nSaves checkpoint to DB\n~100 token response\nDoes NOT free context\n→ Agent must call compress() next"]
        M2["compress() (DCP tool)\nAgent calls after mcm_compress()\nPrunes context ranges\nReplaces with summaries"]
        M3["session.compacting hook\nOpenCode auto-compacts\nMCM saves PiN checkpoint\nMCM injects state on resume"]
    end

    F1 --> F2
    F2 --> F3
    F3 -->|"YES"| F4
    F3 -->|"NO"| F5
    F2 --> F6
    F6 -->|"YES"| F7
    F6 -->|"NO"| F8
    M1 -->|"checkpoint saved"| M2
    M2 -->|"context pruned"| M3
    M3 -->|"auto-compact"| M1
```

### DCP + MCM Interaction

| Phase | DCP Action | MCM Action |
|---|---|---|
| **Normal operation** | Protects last 6 turns, deduplicates, purges old errors | Records events, navigates files, manages PiNs |
| **Context getting heavy** | Agent calls `mcm_compress()` | Saves checkpoint to DB, returns ~100 token summary |
| **Prune context** | Agent calls `compress()` (DCP tool) | DCP replaces old ranges with summaries, frees context |
| **Auto-compaction** | OpenCode auto-compacts when threshold reached | `session.compacting` hook fires, injects checkpoint |
| **Recovery** | Agent calls `mcm_recall()` to restore detail | Searches PiNs, loads checkpoint, returns relevant context |

### Protected Tools (Never Pruned by DCP)

These tools are always preserved in context because they contain critical state:

- **Navigation**: `navigate`, `get_session`, `bootstrap_get_session`, `bootstrap_navigate`
- **Memory**: `mcm_compress`, `mcm_recall`, `pin_add`, `pin_search`, `pin_list`, `pin_link`
- **Recording**: `record_edit`, `record_test`, `record_create`, `bootstrap_record_edit`, `bootstrap_record_test`

### Protected Files (Never Pruned by DCP)

- `bootstrap/coordinates.py` — Core DB operations
- `bootstrap/session_start.py` — Entry point
- `bootstrap/pin.py` — PiN management
- `data/coordinates.db` — The database itself

---

## 24. behavior_primitives.json → mcm/actions/*.json [REPLACED]

> **REPLACED**: The monolithic `behavior_primitives.json` has been split into 8 focused action JSONs in the SDK (`mcm/actions/*.json`). Each JSON controls a specific protocol: `core.json`, `workflow.json`, `topology.json`, `events.json`, `reasoning.json`, `suggested.json`, `search.json`, `pin_creation.json`, `license.json`, `pruning.json`. The plugin reads these at startup via `loadActionConfig()`. Falls back to hardcoded `DEFAULT_CONFIG` if the JSONs are missing.

**Historical reference** — `bootstrap/mcm_protocol/behavior_primitives.json` was the single source of truth for Layer 1 agent behavior. Both the archived OpenCode plugin (`bootstrap.ts`) and the MCP server (`mcp-server/index.js`) read from this file.

```mermaid
flowchart TD
    subgraph JSON["behavior_primitives.json"]
        WF["workflow.prescriptive\n7-step workflow\nNAVIGATE → READ → EDIT →\nVERIFY → RECORD → COMPRESS → RECALL"]
        CD["chain_data\nPrescriptive format\n'ALREADY EDITED: file — do NOT re-read'\nvs descriptive (proven worse)"]
        TP["topology\nwarnings_summary vs topology_only\nModel-adaptive: larger models\nuse topology_only, smaller need routes"]
        SN["suggested_next\n8 tool-specific next-step descriptions\nProven to guide agent workflow"]
        MA["model_adaptive\nLarger model config vs smaller model config\nDifferent topology, chain format"]
        ER["event_recording\nAuto-record mappings\nnavigate→toolpath→context\nread→context→context\nedit→conduct\nbash_verify→domain"]
    end

    subgraph PLUGIN["bootstrap.ts"]
        P1["loadBehaviorConfig()\nReads JSON at startup\nLooks up chain transitions\nLooks up event recording mappings"]
    end

    subgraph MCP["mcp-server/index.js"]
        M1["loadSuggestedNext()\nReads JSON at startup\nLooks up suggested_next\nFalls back to DEFAULT_SUGGESTED_NEXT"]
    end

    subgraph FALLBACK["Fallback Behavior"]
        F1["If JSON missing:\nPlugin uses hardcoded chain transitions\nMCP server uses DEFAULT_SUGGESTED_NEXT\nSystem still works, just not config-driven"]
    end

    JSON -->|"loadBehaviorConfig()"| PLUGIN
    JSON -->|"loadSuggestedNext()"| MCP
    JSON -->|"missing"| FALLBACK
```

### behavior_primitives.json Structure

```json
{
  "protocol_version": "1.0",
  "layer": 1,
  "description": "Layer 1 behavior primitives — proven by MCM experiments (Sessions 1-5)",
  "proven_by": "SESSION_4_FINDINGS.md",

  "workflow": {
    "prescriptive": {
      "steps": [
        "NAVIGATE: Call navigate(file) BEFORE editing.",
        "READ: Call read_file(file) ONCE. Do NOT re-read.",
        "EDIT: Call edit_file(file, old_text, new_text).",
        "VERIFY: Call run_command() to verify.",
        "RECORD: Call record_edit(file) and record_test(file, result).",
        "COMPRESS: When context feels heavy, call mcm_compress().",
        "RECALL: After compress, call mcm_recall(query) to recover."
      ],
      "critical_rules": [
        "Read each file ONCE. After compress, use grep/sed — NOT read_file.",
        "After mcm_compress() + mcm_recall(), proceed directly to edit_file().",
        "After record_edit() and record_test(), the task is complete.",
        "Trust prescriptive chain data. If chain says ALREADY EDITED, verify — do NOT re-read."
      ]
    }
  },

  "chain_data": {
    "format": "prescriptive",
    "template": "ALREADY EDITED: {file} — do NOT edit or re-read these files again\n→ NEXT: {next_action}"
  },

  "topology": {
    "warnings_summary": "Pheromone routes + gradient warnings. Essential for smaller models.",
    "topology_only": "Topology dimensions only. CATASTROPHIC for 9B model."
  },

  "suggested_next": {
    "descriptions": {
      "get_session": "After: call navigate(file) before editing.",
      "navigate": "After: edit the file, then verify with a test command, then call record_test(file, 'pass').",
      "record_edit": "After: verify your edit, then call record_test(file, 'pass').",
      "record_test": "After: if task is done, call pin_add(title, 'decision', tags=['mcm']), then mcm_compress().",
      "mcm_compress": "After: call compress() to prune context, then mcm_recall(query) to recover knowledge — do NOT re-read entire files, use grep/sed for specific lines.",
      "mcm_recall": "After: proceed to edit_file(). Use grep/sed for specific lines.",
      "pin_add": "After: if task is complete, call mcm_compress(). Otherwise continue with navigate(file).",
      "pin_search": "After: use PiN context, call navigate(file) before editing referenced files."
    }
  },

  "event_recording": {
    "auto_record": {
      "navigate": { "event_type": "navigate", "chain": "toolpath→context" },
      "read": { "event_type": "read", "chain": "context→context" },
      "glob": { "event_type": "read", "chain": "context→context" },
      "grep": { "event_type": "read", "chain": "context→context" },
      "lsp_diagnostics": { "event_type": "read", "chain": "context→context" },
      "edit": { "event_type": "file_edit", "chain": "context,toolpath→conduct" },
      "write": { "event_type": "file_create", "chain": "context,toolpath→conduct" },
      "bash_verify": { "event_type": "test_run", "chain": "conduct→domain" }
    },
    "mcp_tools": {
      "record_edit": { "chain": "conduct→domain" },
      "record_test": { "chain": "conduct→domain" },
      "record_create": { "chain": "conduct→domain" },
      "mcm_compress": { "chain": "context→capability" },
      "mcm_recall": { "chain": "capability→context,toolpath" },
      "pin_search": { "chain": "capability→context,toolpath" }
    }
  }
}
```

### Experiment Provenance

| Finding | Source | Result |
|---|---|---|
| Prescriptive workflow | Session 4, Finding 1 | 3 turns, 6,724 tokens, zero redundant calls |
| Prescriptive chain data | Session 4, Finding 1 | Eliminates re-reads. Descriptive causes re-reads. |
| Topology warnings essential for smaller models | Session 4, Finding 2 | Without routes, 9B model spirals (10 turns, 33K tokens, FAILED) |
| Topology_only catastrophic for 9B | Session 4, Finding 2 | 9B model: 10 turns, 33K tokens, FAILED |
| Rich PiNs in compact hurt 9B | Session 4, Finding 3 | 9B explored PiN system instead of doing the task |
| Suggested next guides workflow | Session 4, tool descriptions | Specific descriptions guide agent without system prompt overhead |

---

## 25. Complete System Stack — Layer 1

```mermaid
flowchart TB
    subgraph AGENT["Agent Layer"]
        A1["Claude / OpenCode / Cursor"]
    end

    subgraph DCP_LAYER["DCP Layer (@tarquinen/opencode-dcp)"]
        D1["Context compression\nTurn protection (6 turns)\nDeduplication\nError purging (4 turns)\nProtected tools & files"]
    end

    subgraph CONFIG_LAYER["Config Layer (behavior_primitives.json)"]
        C1["Single source of truth\nPrescriptive workflow steps\nChain data format\nTopology settings\nSuggested next descriptions\nEvent recording mappings\nModel-adaptive configs"]
    end

    subgraph PLUGIN_LAYER["Plugin Layer (bootstrap.ts)"]
        P1["7 hooks\nsession lifecycle\nsystem prompt injection\nfile edit detection\nauto-record navigate/read/bash\npermission auto-approve\ncompaction checkpoint\nconfig-driven chain transitions"]
    end

    subgraph MCP_LAYER["MCP Layer (mcp-server/index.js)"]
        M1["15 tools\n2 resources\n1 prompt\nConfig-driven suggested_next\nAll delegate to Python scripts"]
    end

    subgraph PYTHON_LAYER["Python Layer (bootstrap/)"]
        PY1["session_start.py\nEntry point + event recorder\n534 lines"]
        PY2["kyudo.py\nHealth gate + quorum\n241 lines"]
        PY3["pin.py\nPiN management\n747 lines"]
        PY4["coordinates.py\nCore DB operations\n3232 lines"]
    end

    subgraph DB_LAYER["Database Layer"]
        DB1["coordinates.db (SQLite)\n13 tables\n519 sessions\n57 file nodes\n200 edges\n226 PiNs"]
    end

    A1 -->|"calls tools"| DCP_LAYER
    DCP_LAYER -->|"protected calls pass through"| MCP_LAYER
    A1 -->|"lifecycle events"| PLUGIN_LAYER
    CONFIG_LAYER -->|"loadBehaviorConfig()"| PLUGIN_LAYER
    CONFIG_LAYER -->|"loadSuggestedNext()"| MCP_LAYER
    PLUGIN_LAYER -->|"python3 bootstrap/*"| PYTHON_LAYER
    MCP_LAYER -->|"python3 bootstrap/*"| PYTHON_LAYER
    PYTHON_LAYER -->|"SQLite operations"| DB_LAYER
```

---

## 26. Immortus — 4D Thread Routing (Layer 2 Only)

Immortus is the Layer 2 execution routing system. It replaces the simple linear DER (Depth-First Execution with Retry) loop with speculative multi-route execution through Mycelium coordinate space. Immortus activates only for deep tasks (dependency depth ≥ 3).

```mermaid
flowchart TD
    subgraph ACTIVATION["Immortus Activation Gate"]
        PLAN["Plan with steps"]
        DEPTH{"dependency_depth\n≥ 3?"}
        PASS["Pass through\nStandard DER loop"]
        ACTIVATE["ImmortusBrain.evaluate()\nCreate ImmortusSession"]
    end

    subgraph ROUTING["SpeculativeRouter — 3 Route Strategies"]
        MATURE["Mature Graph\nPheromone walk\nFollow high-weight edges\nthrough mycelium_nodes"]
        COLD1["Cold Start: SYNTHETIC_TRAILS\nclarity > 0.70\nBuild route from plan step order"]
        COLD2["Cold Start: SHALLOW_INFERENCE\nnovelty < 0.50, clarity > 0.40\nSingle lightweight model call"]
        COLD3["Cold Start: USER_CONSULT\nlow clarity, high novelty\nRequest clarification"]
    end

    subgraph SESSION["ImmortusSession"]
        COMMITTED["committed_route\nCurrently executing path"]
        LATENT["latent_routes\nAlternative paths\navailable for pivot"]
        TEMPORAL["TemporalCoordinate\nmomentum · drift · velocity\nidentifier_depth"]
        ANCHOR["stable_anchor\nStep with highest\nstability_score"]
    end

    subgraph PIVOT["Route Pivot Decision"]
        CHECK{"projected_score\n< best_latent\n- threshold?"}
        CONTINUE["CONTINUE\nStay on committed route"]
        PIVOT_DECISION["PIVOT\nSwap to latent route\nfrom stable_anchor"]
        MAX_PIVOT{"pivot_count\n< max_pivots (2)?"}
    end

    subgraph TEMPORAL_4D["TemporalCoordinate — 4D State"]
        MOMENTUM["momentum: 0.0-1.0\nExecution energy\nDecays per step (-0.05)\nBoosted on success (+0.05)"]
        DRIFT["drift: 0.0-1.0\nDeviation from route\nIncreases on failure (+0.10)\nResets toward 0 on success (-0.05)"]
        VELOCITY["velocity: 0.0-1.0\nEMA of step completion\nSmoothed at 0.30 weight"]
        IDEPTH["identifier_depth: int\nCumulative depth\n+1 per completed step"]
    end

    PLAN --> DEPTH
    DEPTH -->|"NO"| PASS
    DEPTH -->|"YES"| ACTIVATE
    ACTIVATE -->|"graph mature"| MATURE
    ACTIVATE -->|"clarity > 0.70"| COLD1
    ACTIVATE -->|"novelty < 0.50"| COLD2
    ACTIVATE -->|"low clarity"| COLD3
    MATURE --> COMMITTED
    COLD1 --> COMMITTED
    COLD2 --> COMMITTED
    COMMITTED --> CHECK
    LATENT --> CHECK
    TEMPORAL --> CHECK
    CHECK -->|"NO"| CONTINUE
    CHECK -->|"YES"| MAX_PIVOT
    MAX_PIVOT -->|"YES"| PIVOT_DECISION
    MAX_PIVOT -->|"NO"| CONTINUE
    PIVOT_DECISION --> LATENT
    TEMPORAL_4D --> TEMPORAL
```

### Immortus Components

| File | Role | Key Constants |
|---|---|---|
| `immortus/brain.py` | Activation gate + routing orchestrator | `DEPTH_THRESHOLD=3`, `CLARITY_THRESHOLD=0.70`, `NOVELTY_THRESHOLD=0.50` |
| `immortus/router.py` | Speculative route generation (pheromone walk, synthetic, inference) | `DEPTH_LOG_WEIGHT=0.10`, `INTERSECTION_BOOST=0.15` |
| `immortus/route.py` | `CoordinateRoute` dataclass — candidate execution path | `route_id`, `steps`, `score`, `pheromone_weight` |
| `immortus/session.py` | `ImmortusSession` — active routing session with pivot support | `committed_route`, `latent_routes`, `pivot_count`, `stable_anchor` |
| `immortus/temporal.py` | `TemporalCoordinate` — 4D temporal state tracking | `momentum`, `drift`, `velocity`, `identifier_depth` |
| `immortus/decisions.py` | `ColdStartStrategy` enum + `RouteDecision` + `PIVOT` helper | `SYNTHETIC_TRAILS`, `SHALLOW_INFERENCE`, `USER_CONSULT` |
| `immortus/constants.py` | All tuned constants for Immortus routing | See table below |

### Immortus Constants

| Constant | Value | Purpose |
|---|---|---|
| `IMMORTUS_DEPTH_THRESHOLD` | 3 | Min dependency depth to activate Immortus |
| `IMMORTUS_CLARITY_THRESHOLD` | 0.70 | Min task clarity for SYNTHETIC_TRAILS cold start |
| `IMMORTUS_NOVELTY_THRESHOLD` | 0.50 | Novelty above this → USER_CONSULT |
| `IMMORTUS_DRIFT_CRITICAL` | 0.40 | Drift above this triggers pivot check |
| `IMMORTUS_DRIFT_WARNING` | 0.25 | Soft drift warning level |
| `IMMORTUS_ROUTE_PIVOT_THRESHOLD` | 0.20 | Score gap to trigger pivot |
| `IMMORTUS_ROUTE_MAX_PIVOTS` | 2 | Max pivots per session |
| `IMMORTUS_ROUTE_CHECK_MIN_STEPS` | 3 | Min completed steps before route check |
| `IMMORTUS_DEPTH_LOG_WEIGHT` | 0.10 | log(depth+1) factor in route scoring |
| `IMMORTUS_INTERSECTION_BOOST` | 0.15 | Pheromone boost when 2+ threads share edge |
| `IMMORTUS_CONDENSE_DEPTH_THRESHOLD` | 10 | identifier_depth ≥ this → condense candidate |
| `IMMORTUS_CONDENSE_CONFIDENCE_THRESHOLD` | 0.65 | confidence ≥ this → condense candidate |
| `IMMORTUS_MOMENTUM_DECAY` | 0.05 | Per-step momentum decay |
| `IMMORTUS_VELOCITY_SMOOTHING` | 0.30 | EMA weight for velocity updates |

### Immortus vs Standard DER

| | Standard DER | Immortus |
|---|---|---|
| **Activation** | Always | Only when depth ≥ 3 |
| **Route** | Single linear path | Committed route + latent alternatives |
| **Pivot** | No pivot support | Up to 2 pivots per session |
| **Cold start** | N/A | 3 strategies based on clarity/novelty |
| **Temporal tracking** | None | 4D: momentum, drift, velocity, identifier_depth |
| **Graph integration** | None | Pheromone walks through Mycelium |
| **Thread management** | None | Thread IDs in memory_chain |

---

## 27. Layer 2 DCP — Dynamic Context Pruning (Application) [DEFERRED]

> **DEFERRED**: Layer 2 architecture (MCMOrchestrator, mycelium backend, application DCP) is not yet implemented. See `GOALS.md` Phase 5. The current application uses the SDK's native `ContextPruner` (built into `mcm-plugin.js`) for all context management.

**Aspirational reference** — The application layer was planned to have its own DCP implementation (`backend/agent/dcp.py`) running inside the MCMOrchestrator's `pre_call_flow` workflow. This would be distinct from the SDK plugin's pruning — it would prune the IRIS agent's message history before each LLM call.

```mermaid
flowchart TD
    subgraph TRIGGER["pre_call_flow Workflow"]
        T1["Step 1: dcp_prune\nPrune message history"]
        T2["Step 2: mito_inject\nInject MCM_MITO context tag"]
        T3["Step 3: pacman_recall\nAdd episodic memory"]
    end

    subgraph DCP["DCP — 3-Pass Pruning"]
        P1["Pass 1: Turn Protection\nLast 6 turns frozen\nNo pruning in protected zone"]
        P2["Pass 2: Deduplication\nHash tool_name + args\nKeep only last occurrence\nProtected tools bypass"]
        P3["Pass 3: Error Purge\nRemove _dcp_error=True\nmessages older than 4 turns"]
    end

    subgraph PROTECTED["Protected Tools (never pruned)"]
        PT1["mcm_compress · mcm_recall\nget_session · navigate"]
        PT2["pin_search · pin_list\npin_add · pin_link"]
        PT3["record_edit · record_test\nrecord_create"]
        PT4["claim_work · complete_task\nadvance_gate"]
        PT5["pacman_retrieve · pacman_fragment\nswarm_broadcast"]
    end

    subgraph CONFIG["DCP Config (mcm_core.json)"]
        C1["turn_protection: 6"]
        C2["error_age_turns: 4"]
        C3["protected_tools: [17 tools]"]
    end

    T1 --> DCP
    DCP --> P1
    P1 --> P2
    P2 --> P3
    T2 --> T3
    CONFIG --> DCP
```

### Layer 1 DCP vs Layer 2 DCP

| | Layer 1 (opencode) | Layer 2 (Application) |
|---|---|---|
| **Implementation** | `@tarquinen/opencode-dcp` (npm plugin) | `backend/agent/dcp.py` (Python module) |
| **Context** | CLI/IDE agent messages | IRIS agent messages |
| **Trigger** | OpenCode context management | `pre_call_flow` workflow step |
| **Config** | `.opencode/dcp.jsonc` | `mcm_core.json` → `protocol.core.dcp` |
| **Turn protection** | 6 turns | 6 turns (configurable) |
| **Error purge** | 4 turns | 4 turns (configurable) |
| **Deduplication** | Yes | Yes (hash-based) |
| **Protected tools** | 14 bootstrap tools | 17 tools (includes pacman, swarm) |
| **Protected files** | `bootstrap/coordinates.py`, `session_start.py`, `pin.py`, `coordinates.db` | N/A (different protection model) |
| **Compression** | `mcm_compress()` → checkpoint to DB | `mcm_check_compress` → `compress_flow` |
| **MITO tag** | Injected by `session.compacting` hook | Injected by `mito_inject` action |

---

## 28. MCM Protocol JSON Configuration (Layer 2)

The application layer's MCM behavior is driven by JSON configuration files, hot-reloadable at runtime.

### Core Config (`mcm_core.json`)

```json
{
  "protocol_version": "0.2",
  "compression": {
    "budget_pct": 0.70,
    "recovery_target_tokens": 200,
    "nbl_max_tokens": 40,
    "active_files_max": 5,
    "unverified_edits_max": 3,
    "warnings_max": 2
  },
  "dcp": {
    "turn_protection": 6,
    "error_age_turns": 4,
    "protected_tools": [
      "mcm_compress", "mcm_recall", "get_session", "navigate",
      "pin_search", "pin_list", "pin_add", "pin_link",
      "record_edit", "record_test", "record_create",
      "claim_work", "complete_task", "advance_gate",
      "pacman_retrieve", "pacman_fragment", "swarm_broadcast"
    ]
  }
}
```

### NBL Schema (`nbl_schema.json`)

```json
{
  "nbl_format": {
    "primary_line": "MYCELIUM: context:[gate_prog,landmark_density,session_depth]@gate<N> | toolpath:[t1,t2,t3] | confidence:<float>",
    "optional_lines": ["TOPOLOGY: <space>", "CHAIN: entries:<N> landmarks:<N>", "GRADIENT: <warning>"],
    "max_tokens": 40
  },
  "mito_tag": {
    "format": "short",
    "max_tokens": 300,
    "inject_position": 1,
    "template": "<MCM_MITO>v{version} | Task:{task_id} | WF:{workflow} | Collab:{collab_mode}\nNBL: {nbl_line}\nPins: {pin_count} active | Compress at {compress_pct_int}% budget\nRule: Trust NBL for spatial reasoning | Compress naturally at limit</MCM_MITO>"
  }
}
```

### Collaboration Rules (`collaboration_rules.json`)

| Field | Value | Purpose |
|---|---|---|
| `compound_mode.enabled` | true | Enable compound collaboration |
| `compound_mode.max_helpers_per_task` | 2 | Max helpers per compound task |
| `compound_mode.open_after_pct` | 0.75 | Open for joining at 75% progress |
| `compound_mode.min_task_tokens` | 500 | Minimum task size for compound |
| `compound_mode.join_window_seconds` | 120 | Time window for joining |
| `compound_mode.context_load_strategy` | "pacman_recall" | How helpers load context |
| `context_control_codes` | MCM:999-996 | In-band signaling for DCP, pins, compress, coordinates |
| `join_policy.allow_self_join` | true | Agents can join their own tasks |
| `join_policy.max_pivot_after_join` | 1 | Max pivots after joining |
| `signals.finished_early_threshold_pct` | 0.80 | Signal finished_early at 80% |
| `signals.poll_interval_seconds` | 10 | DB poll interval |

### Context Control Codes

| Code | Action | Description |
|---|---|---|
| `MCM:999` | `dcp_prune_tools` | Prune tool-call history, keep reasoning + coordinates |
| `MCM:998` | `pin_artifact` | Pin artifact to mycelium_pins (permanent) |
| `MCM:997` | `condense_and_recall` | Condense to NBL + trigger compress + recall |
| `MCM:996` | `broadcast_coordinate` | Update coordinate + broadcast to collective brain |

### Workflows

| Workflow | Steps | Trigger |
|---|---|---|
| `pre_call_flow` | dcp_prune → mito_inject → pacman_recall | Before every LLM call |
| `post_turn_flow` | pacman_fragment → mcm_check_compress | After every LLM response |
| `recall_flow` | mcm_recall | On explicit recall request |
| `compress_flow` | mcm_check_compress (force=true) | On forced compression |
| `swarm_flow` | swarm_check | After each DER step (when swarm enabled) |

---

## 29. Complete Layer 2 File Map — Application Mycelium

### Agent Core

| File | Role | Lines |
|---|---|---|
| `backend/agent/agent_kernel.py` | Main agent loop — DER + Immortus routing | ~500 |
| `backend/agent/mcm.py` | MCM integration bridge | ~200 |
| `backend/agent/mode_detector.py` | Detect agent mode (chat, task, etc.) | ~150 |
| `backend/agent/model_router.py` | Route to appropriate LLM | ~200 |
| `backend/agent/model_wrapper.py` | LLM API wrapper | ~300 |
| `backend/agent/model_conversation.py` | Conversation management | ~250 |
| `backend/agent/personality.py` | Agent personality system | ~150 |
| `backend/agent/skill_registry.py` | Skill loading and dispatch | ~200 |
| `backend/agent/spec_engine.py` | Specification-driven execution | ~300 |
| `backend/agent/trailing_director.py` | Trailing director for DER loop | ~400 |
| `backend/agent/dcp.py` | Dynamic Context Pruner (3-pass) | 163 |
| `backend/agent/der_loop.py` | DER loop implementation | ~300 |
| `backend/agent/der_constants.py` | DER constants | ~50 |

### Immortus (4D Thread Routing)

| File | Role | Lines |
|---|---|---|
| `backend/agent/immortus/__init__.py` | Package init | ~10 |
| `backend/agent/immortus/brain.py` | Activation gate + routing orchestrator | 222 |
| `backend/agent/immortus/router.py` | Speculative route generation | 178 |
| `backend/agent/immortus/route.py` | CoordinateRoute dataclass | 59 |
| `backend/agent/immortus/session.py` | ImmortusSession with pivot support | 53 |
| `backend/agent/immortus/temporal.py` | TemporalCoordinate (4D state) | 75 |
| `backend/agent/immortus/decisions.py` | ColdStartStrategy + RouteDecision + PIVOT | 51 |
| `backend/agent/immortus/constants.py` | All tuned constants | 28 |

### MCM Protocol

| File | Role | Lines |
|---|---|---|
| `backend/agent/mcm_protocol/__init__.py` | Package init | ~10 |
| `backend/agent/mcm_protocol/orchestrator.py` | JSON-driven context lifecycle manager | 223 |
| `backend/agent/mcm_protocol/schemas.py` | Pydantic v2 models for all JSON structures | 152 |
| `backend/agent/mcm_protocol/actions/__init__.py` | Actions package init | ~10 |
| `backend/agent/mcm_protocol/actions/dcp_prune.py` | Prune messages via DCP | 36 |
| `backend/agent/mcm_protocol/actions/mcm_check_compress.py` | Check compression budget | ~50 |
| `backend/agent/mcm_protocol/actions/mcm_recall.py` | Multi-pass memory recall | ~80 |
| `backend/agent/mcm_protocol/actions/mito_inject.py` | Inject MCM_MITO context tag | ~60 |
| `backend/agent/mcm_protocol/actions/output_parse.py` | Parse LLM output for signals | ~50 |
| `backend/agent/mcm_protocol/actions/pacman_fragment.py` | Fragment context for storage | ~60 |
| `backend/agent/mcm_protocol/actions/pacman_recall.py` | PAC-MAN episodic recall | ~80 |
| `backend/agent/mcm_protocol/actions/swarm_check.py` | Check swarm collaboration status | ~50 |

### MCM Protocol JSON Configs

| File | Role |
|---|---|
| `backend/agent/mcm_protocol/core/mcm_core.json` | Protocol version, compression config, DCP config |
| `backend/agent/mcm_protocol/core/nbl_schema.json` | NBL format spec, MITO tag template |
| `backend/agent/mcm_protocol/core/recall_rules.json` | Recall pass ladder, similarity thresholds |
| `backend/agent/mcm_protocol/core/collaboration_rules.json` | Swarm compound mode, context control codes, join policy |
| `backend/agent/mcm_protocol/workflows/pre_call_flow.json` | dcp_prune → mito_inject → pacman_recall |
| `backend/agent/mcm_protocol/workflows/post_turn_flow.json` | pacman_fragment → mcm_check_compress |
| `backend/agent/mcm_protocol/workflows/recall_flow.json` | mcm_recall |
| `backend/agent/mcm_protocol/workflows/compress_flow.json` | mcm_check_compress (force=true) |
| `backend/agent/mcm_protocol/workflows/swarm_flow.json` | swarm_check |

### Swarm System

| File | Role | Lines |
|---|---|---|
| `backend/agent/swarm/__init__.py` | Package init | 453 |
| `backend/agent/swarm/coordinator.py` | Compound task collaboration via Mycelium DB | 214 |
| `backend/agent/swarm/constants.py` | Swarm constants (thresholds, signals) | ~30 |
| `backend/agent/swarm/context_control.py` | Context window management for helpers | ~100 |
| `backend/agent/swarm/signals.py` | Signal posting for swarm coordination | ~80 |

### Mycelium (Application Memory)

| File | Role | Lines |
|---|---|---|
| `backend/memory/mycelium/__init__.py` | Package init | ~10 |
| `backend/memory/mycelium/interface.py` | Single public boundary — all external access | 885 |
| `backend/memory/mycelium/store.py` | CoordinateStore — node/edge CRUD | ~400 |
| `backend/memory/mycelium/navigator.py` | Path traversal from task text | ~300 |
| `backend/memory/mycelium/encoder.py` | Compact coordinate path encoding | ~200 |
| `backend/memory/mycelium/scorer.py` | Edge scoring + decay | ~250 |
| `backend/memory/mycelium/landmark.py` | Landmark condensation + index | ~300 |
| `backend/memory/mycelium/profile.py` | Human-readable profile rendering | ~250 |
| `backend/memory/mycelium/resonance.py` | Episode scoring + retrieval | ~200 |
| `backend/memory/mycelium/extractor.py` | Coordinate extraction from text/hardware | ~300 |
| `backend/memory/mycelium/topology.py` | Session position tracking + topology context | ~200 |
| `backend/memory/mycelium/kyudo.py` | QuorumSensor + CellWall + TaskClassifier + PredictiveLoader | ~400 |
| `backend/memory/mycelium/spaces.py` | 7 coordinate space definitions | ~100 |

---

## 30. Layer 1 Complete File Map — Bootstrap Scripts

### Core Scripts

| File | Role | DB Tables Touched | Called By |
|---|---|---|---|
| `bootstrap/coordinates.py` | Core store — all DB operations (3232 lines) | ALL | Everything |
| `bootstrap/session_start.py` | Single entry point — NBL, compact, events, claims, gates (534 lines) | ALL (read) · `code_events`, `instance_registry` (write) | Plugin · manual |
| `bootstrap/kyudo.py` | Health check + quorum + reorganization (241 lines) | ALL (read) · `file_nodes`, `graph_edges`, `gradient_warnings`, `instance_registry` (write) | `session_start.py` |
| `bootstrap/pin.py` | PiN CLI — anchor knowledge artifacts, JSON stdin for rich content (747 lines) | `pins`, `pin_links`, `landmark_bridges`, `project_registry` | Manual · MCP server |

### Reasoning Modules

| File | Role | DB Tables Touched | Called By |
|---|---|---|---|
| `bootstrap/reasoning/__init__.py` | ReasoningEngine — module loader, escalation, de-escalation, injection points | ALL (read, via ReasoningContext) | session_start.py |
| `bootstrap/reasoning/base.py` | ReasoningContext dataclass + ReasoningModule base class | None (dataclass only) | ReasoningEngine |
| `bootstrap/reasoning/nbl_expansion.py` | Layer A: NBL reasoning flags (edit_trust, explore_guidance, confidence_level) | None (reads from context) | ReasoningEngine |
| `bootstrap/reasoning/navigate_reasoning.py` | Layer B: File-specific prescriptive guidance by topology + pheromone routes | None (reads from context) | ReasoningEngine |
| `bootstrap/reasoning/session_reasoning.py` | Layer C: Global session guidance by confidence + topology + PiN density | None (reads from context) | ReasoningEngine |
| `bootstrap/reasoning/task_reasoning.py` | Layer D: Task complexity detection (simple/complex/escalation) | None (reads from context) | ReasoningEngine |
| `bootstrap/reasoning/event_reasoning.py` | Layer E: Coordinate event trail for bug-fix/refactor tasks | None (reads from context) | ReasoningEngine |

### Utility Scripts

| File | Role | DB Tables Touched | Called By |
|---|---|---|---|
| `bootstrap/experiment.py` | Experimental features and testing | Various | Manual |
| `bootstrap/target_small.py` | Small target for benchmarking | N/A | Manual |
| `bootstrap/target_medium.py` | Medium target for benchmarking | N/A | Manual |
| `bootstrap/target_large.py` | Large target for benchmarking | N/A | Manual |
| `bootstrap/test_find_by_name.py` | Test for find_by_name functionality | N/A | Manual |

### Signal Files

| Directory | Role |
|---|---|
| `bootstrap/signals/` | Gate completion signal JSON files (16 files) |

### Database

| File | Role | Size |
|---|---|---|
| `data/databases/coordinates.db` | SQLite database — 13 tables, 519 sessions, 57 file_nodes, 200 edges, 226 PiNs | ~900KB |

### Configuration

| File | Role |
|---|---|
| `.opencode/opencode.json` | OpenCode config — 3 plugins, MCP server, LM Studio providers |
| `.opencode/dcp.jsonc` | DCP config — compression, turn protection, protected tools/files |
| `.opencode/package.json` | Node.js dependencies for opencode plugins |
| `bootstrap/mcm_protocol/behavior_primitives.json` | Single source of truth — prescriptive workflow, chain data, topology, suggested_next, event recording, model-adaptive configs, reasoning system |
| `bootstrap/mcm_protocol/reasoning_modules/registry.json` | Reasoning module registry — 4 modes (off, smart, smart_events, quality), escalation/de-escalation rules |
| `~/.opencode/plugin/bootstrap.ts` | Layer 1 plugin — 7 hooks, config-driven chain transitions, auto-recording (927 lines) |
| `~/.opencode/plugin/mcm-plugin.js` | SDK plugin — 5 hooks, `--db` robustness, NBL split compact/rich (332 lines) |
| `~/.opencode/mcp-server/index.js` | Layer 1 MCP server — 14 tools + 2 resources + 1 prompt, config-driven suggested_next, reasoning injection, JSON stdin for pin_add (811 lines) |
| `mcm-sdk/mcm/mcp.py` | SDK MCP server — 11 tools + 1 resource + 1 prompt, direct `MCMClient` calls, reasoning injection (352 lines) |

---

## 31. Complete System Comparison — Layer 1 vs Layer 2

| Aspect | Layer 1: Development Bootstrap | Layer 2: Application Mycelium |
|---|---|---|
| **Context** | CLI / IDE coding sessions | Runtime IRIS agent in Tauri app |
| **Database** | `coordinates.db` (SQLite, unencrypted) | `mycelium.db` (SQLCipher, encrypted) |
| **DB Tables** | 16 (including checkpoints, memory_chain) | 20+ (mycelium_nodes, mycelium_edges, mycelium_landmarks, mycelium_pins, mycelium_spaces, mycelium_traversals, mycelium_plan_stats, mycelium_mcp_registry, swarm_collaborations) |
| **Entry Point** | `session_start.py` (Python script) | `MyceliumInterface` (Python class) |
| **Health Gate** | `kyudo.py` (standalone script) | `QuorumSensor` + `CellWall` (in-process) |
| **Orchestrator** | `bootstrap.ts` hooks → Python subprocesses | `MCMOrchestrator` (JSON-driven workflows) |
| **Memory Store** | `CoordinateStore` (flat SQLite) | `CoordinateStore` + `LandmarkIndex` + `EpisodeIndexer` + `ResonanceScorer` |
| **Execution Routing** | Standard DER loop | Immortus (4D thread routing with pivot support) |
| **Context Pruning** | `@tarquinen/opencode-dcp` (npm plugin) | `dcp.py` (Python module, 3-pass pruning) |
| **Compression** | `mcm_compress()` → checkpoint to DB | `mcm_check_compress` → `compress_flow` workflow |
| **MITO Tag** | Injected by `session.compacting` hook | Injected by `mito_inject` action |
| **Swarm** | None (single-agent dev context) | `SwarmCoordinator` (compound multi-agent collaboration) |
| **Topology** | 5 primitives (CORE/ACQUISITION/EXPLORATION/EVOLUTION/ORBIT) | Same 5 + `TopologyLayer` (session position tracking) |
| **NBL** | Numeric sequence output for agent context injection | `PathEncoder` + `ProfileRenderer` (richer encoding) |
| **Transfer** | `coordinates.db` → `mycelium.db` on Tauri build | Receives bootstrap data, upgrades to encrypted |
| **PiNs** | `pin.py` CLI + `pins` table | `mycelium_pins` table + `PinLink` graph |
| **Context Control** | None (single agent) | `MCM:999-996` in-band signaling codes |
| **Cold Start** | N/A (bootstrap always has data) | 3 strategies: SYNTHETIC_TRAILS, SHALLOW_INFERENCE, USER_CONSULT |
| **Temporal Tracking** | None | `TemporalCoordinate` (momentum, drift, velocity, identifier_depth) |
| **Route Pivoting** | None | Up to 2 pivots per Immortus session |
| **MCP Tools** | 15 tools + 2 resources + 1 prompt | N/A (internal Python API) |
| **Plugin Hooks** | 6 hooks (event, system.transform, chat.message, permission.ask, messages.transform, session.compacting) | N/A (runs inside agent process) |
| **Config Format** | `.opencode/dcp.jsonc` (JSONC) | `mcm_protocol/core/*.json` (JSON, hot-reloadable) |
| **Workflow Definition** | Hardcoded in `bootstrap.ts` | JSON workflow files (5 workflows) |
| **Action Modules** | N/A (all in `session_start.py`) | 8 action modules in `mcm_protocol/actions/` |

---

## 32. SDK vs Bootstrap — When to Use Which

The SDK and the Layer 1 bootstrap are **independent**. They share the same DB schema and protocols, but they are installed and configured separately.

| Decision | Use Bootstrap (Layer 1) | Use SDK |
|---|---|---|
| **You are developing MCM itself** | ✅ This repo | ❌ No — use bootstrap for core dev |
| **You want `pip install` distribution** | ❌ No | ✅ `pip install mcm-sdk` |
| **You need the reasoning module system** | ✅ Full 5-layer reasoning in `bootstrap/reasoning/` | ✅ `ReasoningProtocol` in `mcm/protocols/reasoning.py` |
| **You want compiled/Cython wheels** | ❌ Source only | ✅ `.so` / `.pyd` binaries |
| **You need OpenCode auto-recording** | ✅ `bootstrap.ts` plugin | ✅ `mcm-plugin.js` plugin |
| **You want MCP server in Python** | ❌ Node.js `index.js` | ✅ `mcm-mcp` Python CLI |
| **You need license tier gating** | ❌ No license system | ✅ `license.py` with tier checks |
| **You want organic folder trees** | ❌ Not implemented | ✅ `folders.py` auto-populates from `file_nodes` |
| **You need cross-platform CLI** | ⚠️ Linux/macOS only (Python scripts) | ✅ `mcm` CLI works anywhere Python runs |
| **You want JSON-driven workflows** | ❌ Hardcoded in `bootstrap.ts` | ✅ Action JSONs configure behavior |

### Migration Path: Bootstrap → SDK

If you started with Layer 1 and want to switch to the SDK:

1. **Keep your DB**: `coordinates.db` is forward-compatible — just point the SDK at it
2. **Install SDK**: `pip install mcm-sdk` (or `pip install -e .` from repo)
3. **Update `.opencode/opencode.json`**:
   - Change `plugin` from `bootstrap.ts` to `mcm-plugin.js`
   - Change `mcp` from `index.js` to `mcm-mcp` CLI
   - Update `db` path (use native Linux path, not `/mnt/c/` on WSL)
4. **Remove old bootstrap files**: `bootstrap.ts` can be deleted (DB stays)
5. **Restart OpenCode**: New plugin loads, MCP server connects

### Key Differences in Daily Use

| Action | Bootstrap | SDK |
|---|---|---|
| **Start session** | Plugin calls `python3 bootstrap/session_start.py` | Plugin calls `mcm session start` |
| **Get NBL** | `python3 bootstrap/session_start.py --nbl` | `mcm nbl generate --format rich` |
| **Record edit** | `python3 bootstrap/session_start.py --event file_edit --file X` | `mcm event record --type file_edit --file X` |
| **Add PiN** | `python3 bootstrap/pin.py --json-stdin` | `mcm pin add --title "X"` |
| **Compress** | `mcm_compress()` → checkpoint only | `mcm_compress()` → checkpoint, then `compress()` to prune |
| **MCP get_session** | Returns flat JSON | Returns rich text + reasoning |

---

## 32. Smart Event Reasoning — Layer 1 Module System

The reasoning system adds prescriptive, DB-state-driven guidance to agent context injection. It is **inert by default** (`reasoning.enabled: false`) and has **zero impact** on production behavior when disabled. When enabled, it provides dual-mode reasoning: minimal for simple tasks, adaptive for complex tasks, with automatic escalation to event-trail mode for bug-fix/refactor tasks.

**Implementation Status:** All 5 modules implemented (Phases 1-3 complete). Production wiring in `session_start.py` complete (Phase 4). `reasoning.enabled: false` by default — set to `true` to activate.

### Architecture: Module Registry Pattern

Each reasoning module is a JSON config + Python class pair. The `ReasoningEngine` loads modules based on the active mode (smart/smart_events/quality/off) from `registry.json`.

```mermaid
flowchart TD
    subgraph CONFIG["Config Layer"]
        BP["behavior_primitives.json\nreasoning.enabled: false (default)\nreasoning_mode: smart\nmodules_path: bootstrap/mcm_protocol/reasoning_modules/"]
        REG["registry.json\n4 modes: off, smart, smart_events, quality\nModule enable/disable per mode\nEscalation + de-escalation rules"]
        MOD["Module JSON configs\nnbl_expansion.json\nnavigate_reasoning.json\nsession_reasoning.json\ntask_reasoning.json\nevent_reasoning.json"]
    end

    subgraph ENGINE["ReasoningEngine (bootstrap/reasoning/__init__.py)"]
        LOAD["_load_modules()\nLoad from registry based on active mode\nGraceful fallback on module failure"]
        CTX["_build_context()\nPre-compute ReasoningContext from CoordinateStore\nCalled once per injection point"]
        ESC["check_escalation()\nsmart → smart_events on bug-fix/refactor triggers"]
        DESC["check_de_escalation()\nsmart_events → smart after 3 completed chain entries"]
        INJ["5 injection points:\ninject_nbl_reasoning()\ninject_navigate_reasoning()\ninject_session_reasoning()\ninject_task_reasoning()\ninject_event_reasoning()"]
    end

    subgraph MODULES["Reasoning Modules (bootstrap/reasoning/)"]
        BASE["base.py\nReasoningContext dataclass\nReasoningModule base class"]
        A["nbl_expansion.py\nLayer A: NBL reasoning flags"]
        B["navigate_reasoning.py\nLayer B: File-specific guidance"]
        C["session_reasoning.py\nLayer C: Global session guidance"]
        D["task_reasoning.py\nLayer D: Task complexity detection"]
        E["event_reasoning.py\nLayer E: Event trail for bug-fix"]
    end

    subgraph CONTEXT["ReasoningContext (dataclass)"]
        F1["session_count, current_session_id"]
        F2["topology, total_files, core_count, exploration_count"]
        F3["confidence (system, domain, toolpath)"]
        F4["pin_decision_count, recent_pins"]
        F5["active_warnings"]
        F6["file_path, file_topology, file_history, file_edit_count, file_fail_count"]
        F7["region_failures (pheromone-neighbor failures)"]
        F8["routes (pheromone routes)"]
        F9["chain_data (thread_id, recent_entries, active_write)"]
        F10["objective, task_complexity, active_mode"]
    end

    BP -->|"enabled: true"| LOAD
    REG --> LOAD
    MOD --> LOAD
    LOAD --> CTX
    CTX --> INJ
    ESC -->|"mode switch"| LOAD
    DESC -->|"mode switch"| LOAD
    INJ --> A & B & C & D & E
    BASE --> A & B & C & D & E
    CTX --> F1 & F2 & F3 & F4 & F5 & F6 & F7 & F8 & F9 & F10
```

### ReasoningContext Dataclass

The narrow interface between `ReasoningEngine` and modules. No module ever touches `CoordinateStore` directly — all data comes through this dataclass, making unit testing trivial (no mock store needed).

| Field | Type | Populated By | Purpose |
|---|---|---|---|
| `session_count` | int | Engine (always) | Current session number |
| `current_session_id` | str | Engine (always) | Active session ID |
| `topology` | dict | Engine (always) | `{core: N, acquisition: N, ...}` |
| `total_files` | int | Engine (always) | Total file count |
| `core_count` | int | Engine (always) | CORE topology count |
| `exploration_count` | int | Engine (always) | EXPLORATION topology count |
| `confidence` | dict | Engine (always) | `{system: F, domain: F, toolpath: F}` |
| `pin_decision_count` | int | Engine (always) | Decision PiN count |
| `recent_pins` | list | Engine (always) | Last 10 PiNs |
| `active_warnings` | list | Engine (always) | Active gradient warnings |
| `file_path` | str | Engine (navigate/event) | Target file |
| `file_topology` | str | Engine (navigate/event) | CORE/EXPLORATION/etc. |
| `file_history` | list | Engine (navigate/event) | Recent code_events for file |
| `file_edit_count` | int | Engine (navigate/event) | Edit count for file |
| `file_fail_count` | int | Engine (navigate/event) | Fail count for file |
| `region_failures` | list | Engine (navigate/event) | Failures on file + pheromone neighbors |
| `routes` | list | Engine (navigate) | Pheromone routes from file |
| `chain_data` | dict | Engine (session) | Thread + chain context |
| `objective` | str | Engine (task) | Task objective text |
| `task_complexity` | str | Engine (task) | simple/complex/escalation |
| `active_mode` | str | Engine (always) | smart/smart_events/quality/off |

### Mode System

| Mode | Description | Modules Enabled | Source |
|---|---|---|---|
| `off` | No reasoning injection. Raw data only. | None | — |
| `smart` | Dual-mode: minimal for simple, adaptive for complex. Best efficiency. | nbl_expansion, navigate_reasoning, session_reasoning, task_reasoning | Session 6: avg 11.8 turns, 44K tokens |
| `smart_events` | Smart + coordinate event trail. Best correctness for bug-fix/refactor. | All above + event_reasoning | Session 6: 100% functional correctness |
| `quality` | Smart_events + complex task guidance. Highest quality, most tokens. | All modules with complex_guidance | Session 6: lowest variance (std 1.2 turns) |

### Escalation Flow

```mermaid
flowchart LR
    SMART["smart mode\nMinimal guidance\nBest efficiency"]
    SMART_EVENTS["smart_events mode\n+ event trail\nBest correctness"]
    
    ESC1["Task keywords:\nfix, bug, fail, debug,\nregress, broken, repair"]
    ESC2["File failures:\nfail_count > 0\n(current session)"]
    ESC3["Region failures:\npheromone neighbors\nwith failures"]
    ESC4["EVOLUTION topology:\nconfidence falling"]
    ESC5["Gradient warnings:\nknown pitfalls"]
    DESC["3 completed chain entries\nNo failures\n→ de-escalate back"]
    
    SMART -->|"escalation triggers"| ESC1 & ESC2 & ESC3 & ESC4 & ESC5
    ESC1 & ESC2 & ESC3 & ESC4 & ESC5 --> SMART_EVENTS
    SMART_EVENTS -->|"de-escalation"| DESC
    DESC --> SMART
```

### Escalation Triggers (Priority Order)

1. **File failures** (current session): `file_fail_count > 0` — strongest signal
2. **Region failures** (pheromone neighbors): `region_failures` present — catches connected file failures
3. **EVOLUTION topology**: `file_topology == "EVOLUTION"` — confidence falling
4. **Gradient warnings**: `active_warnings` present — known pitfalls from past sessions

### Zero-Impact Guarantee

When `reasoning.enabled: false` in `behavior_primitives.json`:

1. **ReasoningEngine is never instantiated** — `session_start.py` checks the flag before creating the engine
2. **No reasoning text in output** — The `reasoning` key contains only existing numeric data
3. **No NBL expansion** — `generate_nbl()` behaves exactly as before
4. **No module imports** — The `bootstrap/reasoning/` package is never imported
5. **No DB queries added** — All new queries are inside ReasoningEngine methods, never invoked
6. **No performance impact** — Zero additional DB reads, zero additional computation

### Reasoning Module Files

| File | Role | Layer |
|---|---|---|
| `bootstrap/reasoning/__init__.py` | ReasoningEngine + module loader + escalation/de-escalation | Engine |
| `bootstrap/reasoning/base.py` | ReasoningContext dataclass + ReasoningModule base class | Base |
| `bootstrap/reasoning/nbl_expansion.py` | Layer A: NBL reasoning flags (edit_trust, explore_guidance, confidence_level) | A |
| `bootstrap/reasoning/navigate_reasoning.py` | Layer B: File-specific prescriptive guidance by topology + pheromone routes | B |
| `bootstrap/reasoning/session_reasoning.py` | Layer C: Global session guidance by confidence + topology + PiN density | C |
| `bootstrap/reasoning/task_reasoning.py` | Layer D: Task complexity detection (simple/complex/escalation) | D |
| `bootstrap/reasoning/event_reasoning.py` | Layer E: Coordinate event trail for bug-fix/refactor tasks | E |
| `bootstrap/mcm_protocol/reasoning_modules/registry.json` | Mode registry: off, smart, smart_events, quality | Config |
| `bootstrap/mcm_protocol/reasoning_modules/nbl_expansion.json` | Layer A config | Config |
| `bootstrap/mcm_protocol/reasoning_modules/navigate_reasoning.json` | Layer B config | Config |
| `bootstrap/mcm_protocol/reasoning_modules/session_reasoning.json` | Layer C config | Config |
| `bootstrap/mcm_protocol/reasoning_modules/task_reasoning.json` | Layer D config | Config |
| `bootstrap/mcm_protocol/reasoning_modules/event_reasoning.json` | Layer E config | Config |

### Integration Points in session_start.py

| Mode | Integration Point | What Happens |
|---|---|---|
| Full (`--mode full`) | After computing `reasoning_data` | `ReasoningEngine(store, mode)` → `check_de_escalation()` → `check_escalation(context)` → `inject_session_reasoning()` |
| Navigate (`--mode navigate --file X`) | After file topology lookup | `ReasoningEngine(store, mode)` → `check_escalation(context)` → `inject_navigate_reasoning(file_path)` |
| NBL (`--nbl`) | During `generate_nbl()` | `ReasoningEngine.inject_nbl_reasoning()` adds 3-value reasoning vector |
| Compact (`--compact`) | After checkpoint save | Preserve `reasoning_mode` in compact state for recall recovery |
| Task (`--objective`) | At session start | `ReasoningEngine.inject_task_reasoning(objective)` detects complexity |

---

*MCM Protocol Architecture · April 2026 · IRIS / Torus Network · Confidential*