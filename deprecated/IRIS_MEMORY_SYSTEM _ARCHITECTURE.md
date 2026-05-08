# IRIS Memory System — Architecture Flowchart
## Plugin → Bootstrap → Database Interaction Map

**IRIS / Torus Network · March 2026**

---

## 1. Top-Level System Flow

```mermaid
flowchart TD
    AGENT["🤖 AGENT\nClaude Code · OpenCode · Cursor · IRIS"]

    subgraph PLUGIN["PLUGIN LAYER (.opencode/plugin/bootstrap.ts)"]
        HOOK_CHAT["hook: chat.message\nfires on first user message"]
        HOOK_COMPACT["hook: experimental.session.compacting\nfires on context compression"]
        HOOK_PERM["hook: permission.ask\nauto-approves python3 bootstrap/*"]
        HOOK_EVENT["hook: event\nresets session flag on deletion"]
    end

    subgraph ENTRY["ENTRY POINT (bootstrap/iris.py)"]
        IRIS_MAIN["iris.py\nSingle entry point\nAll logic lives here"]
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
    HOOK_CHAT -->|"python3 bootstrap/iris.py"| IRIS_MAIN
    HOOK_COMPACT -->|"python3 bootstrap/iris.py --compact"| IRIS_MAIN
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

## 2. Kyudo Health Gate — Detailed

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

## 3. Database Schema — Tables and Relationships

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
        TEXT tags
        TEXT file_refs
        TEXT image_refs
        TEXT url_refs
        TEXT project_id
        TEXT origin_id
        REAL created_at
        REAL updated_at
        INT  is_permanent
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
```

---

## 4. Event Recording — The Pheromone Trail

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
        FN_PRIM["classify_topology_primitive()\nCORE · ACQUISITION · EXPLORATION\nEVOLUTION · ORBIT"]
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
    A3 & A4 --> EDGE_UPDATE
    EDGE_INS --> EDGE_PASS
    EDGE_INS --> EDGE_FAIL
```

---

## 5. Memory Compression Layers

This is how raw events become permanent truth. Cost flows down. Signal flows up.

```mermaid
flowchart BT
    subgraph L1["Layer 1 — Episodic (code_events)"]
        EV["Raw events\nEvery file edit · test run · note · commit\nScore 0.0-1.0 per event\nDecays if not reinforced"]
    end

    subgraph L2["Layer 2 — Semantic (file_nodes + graph_edges)"]
        FN["file_nodes\nconfidence: running average of event scores\nz_trajectory: slope of confidence over time\nactivation_count: toward crystallization threshold\ntopology_primitive: CORE/ACQUISITION/EXPLORATION/EVOLUTION/ORBIT"]
        GE["graph_edges\nweight: compounds on test PASS (×1.10)\ndecays on test FAIL (×0.85)\ncompound_count: traversal strength\nshared_by: multiple threads = more stable"]
    end

    subgraph L3["Layer 3 — Landmark (landmarks)"]
        LM["Permanent Landmarks\npass_count ≥ 3 → is_permanent = 1\nNEVER decay\nOwn their file_nodes (slower decay rate)\nFoundation of the coordinate graph"]
    end

    subgraph L4["Layer 4 — Bridge (landmark_bridges + pins)"]
        BR["Cross-project Bridges\nequivalent · similar · inverse\nPatterns from project A bootstrap project B\nConfidence-weighted activation"]
        PN["PiNs\nAny knowledge artifact\nFile · Image · Doc · URL · Decision · Fragment\nPermanent flag: survives session clearing"]
    end

    subgraph L5["Layer 5 — Coordinate Path (coordinate_path)"]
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

## 6. Topology Classification — What Each File Is Right Now

```mermaid
flowchart TD
    FN["file_node\nconfidence C\nz_trajectory Z\nactivation_count A\navg_edge_weight W (normalized 0-1)"]

    Q1{"Z ≥ +0.08?"}
    Q2{"Z ≤ -0.06\nAND C > 0.40?"}
    Q3{"C ≥ 0.65\nAND W ≥ 0.30\nAND |Z| < 0.06?"}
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

## 7. Landmark Lifecycle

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

## 8. Session Lifecycle — Complete DB Interactions

```mermaid
sequenceDiagram
    participant P as Plugin (bootstrap.ts)
    participant I as iris.py
    participant K as kyudo.py
    participant S as CoordinateStore
    participant DB as coordinates.db

    Note over P,DB: SESSION START

    P->>I: python3 bootstrap/iris.py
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

    P->>I: python3 bootstrap/iris.py --compact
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

    Agent->>S: record_session() via update_coordinates.py
    S->>DB: INSERT INTO sessions (session_id, session_number, objective, tasks_completed, landmarks_added, warnings_added, graph_maturity, domain_confidence, toolpath_confidence, started_at, ended_at)
    S->>DB: UPDATE coordinate_path SET confidence WHERE space IN ('domain', 'toolpath')
```

---

## 9. Quorum Sensing — Signal Accumulation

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

## 10. Cross-Project Landmark Bridges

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

## 11. NBL Output — DB State as Numbers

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

## 12. File Map — What Each Script Does

| File | Role | DB Tables Touched | Called By |
|---|---|---|---|
| `kyudo.py` | Health check + quorum + reorganization | ALL (read) · `file_nodes`, `graph_edges`, `gradient_warnings`, `instance_registry` (write) | `iris.py` |
| `iris.py` | Single entry point — paired read-write | ALL (read) · `code_events`, `instance_registry` (write) | Plugin · AGENTS.md · manual |
| `coordinates.py` | Core store — all DB operations | ALL | Everything |
| `pin.py` | PiN CLI — anchor knowledge artifacts | `pins`, `pin_links`, `landmark_bridges`, `project_registry` | Manual · `record_event.py` |
| `session_start.py` | Session context (legacy — use `iris.py`) | `landmarks`, `gradient_warnings`, `contracts`, `coordinate_path`, `graph_edges`, `file_nodes` (read) · `code_events` (write) | Plugin (old) · manual |
| `record_event.py` | Manual event recording | `code_events`, `file_nodes`, `graph_edges`, `test_nodes` | Manual · hooks |
| `agent_context.py` | Work queue — claim/complete items | `work_items` | Agent · orchestrator |
| `query_graph.py` | Graph queries — routes, failures, topology | `graph_edges`, `file_nodes`, `test_nodes`, `code_events` (read only) | Manual · agent |
| `update_coordinates.py` | Session end — record session + landmarks | `sessions`, `landmarks`, `gradient_warnings`, `coordinate_path` | Manual · Stop hook |
| `mid_session_snapshot.py` | Mid-session state save | `code_events`, `gradient_warnings` | Manual · before context condense |
| `nbl.py` | NBL decoder — DB state as numbers | `work_items`, `graph_edges`, `gradient_warnings`, `landmarks`, `coordinate_path`, `pins`, `file_nodes` (read only) | `iris.py` · manual |
| `immortus/brain.py` | Deep task routing — thread assignment | `file_nodes` (thread_id, identifier_depth) · `graph_edges` (shared_by) | `iris.py` (future) |
| `bootstrap.ts` | Plugin — calls `iris.py` only | None (calls Python) | OpenCode automatically |

---

## 13. The Throughput Principles Applied

```mermaid
flowchart TD
    subgraph EXPANSION["EXPANSION\nDB state → agent context"]
        E1["iris.py reads full DB state\nLandmarks · Warnings · Contracts\nPheromone routes · Topology\nCoordinate path · PiNs · Work queue"]
        E2["Output: KYUDO + MYCELIUM + NBL\n~50 tokens of dense signal\nReplaces 2000+ tokens of re-reading files"]
    end

    subgraph CONDENSATION["CONDENSATION\nraw events → permanent truth"]
        C1["code_events → file_node confidence\nfile_node confidence → pheromone edges\nedge weight → navigation routes\n3× test passes → permanent landmark\nlandmark + bridge → cross-project pattern"]
        C2["Cost per session: decreases\nSignal per token: increases\nContext window: never fills with history\nbecause history is already compressed"]
    end

    subgraph REORGANIZATION["REORGANIZATION\nnoise → stability"]
        R1["Quorum fires when:\nwarnings accumulate\nnoise density rises\ndecay is overdue"]
        R2["Response:\ndecay stale nodes\ncondense noise\nexpire old warnings\nGraph stabilizes\nbefore agent reads it"]
    end

    EXPANSION -->|"agent acts\nevents recorded"| CONDENSATION
    CONDENSATION -->|"noise accumulates\nquorum threshold crossed"| REORGANIZATION
    REORGANIZATION -->|"graph stable\nnext session cheaper"| EXPANSION
```

---

*IRIS Memory System Architecture · March 2026 · IRIS / Torus Network · Confidential*
