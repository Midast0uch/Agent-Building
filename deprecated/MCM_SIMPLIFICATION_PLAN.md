i wou# MCM Protocol — Layer 1 API Product Plan

> **Goal:** Ship Layer 1 as a polished, distributable API. Protect source code. Generate revenue to fund Layer 2.

---

## 1. Product Definition

### What We're Shipping

**MCM SDK** — a Python package that gives any AI agent persistent memory across sessions.

Core value proposition: *Your agent remembers. Every session. Every file. Every decision.*

The SDK provides 7 protocol modules through a single `MCMClient`:

| Module | What It Does | Why Customers Pay |
|---|---|---|
| `nbl` | Encode/decode agent state into a 30-number vector | Agents know where they are without re-reading files |
| `events` | Record edits, tests, notes with confidence scoring + pheromone trails | Agents improve over time instead of repeating mistakes |
| `topology` | Classify files as CORE/ACQUISITION/EXPLORATION/EVOLUTION/ORBIT | Agents know which files are safe to change and which are risky |
| `knowledge` | PiNs (decisions, docs, patterns) + Landmarks (verified patterns) + Bridges (cross-project) | Agents preserve institutional knowledge and build trust |
| `lifecycle` | Sessions, chain, checkpoints, work queue | Agents pick up exactly where they left off |
| `health` | Quorum sensing — detect noise, decay, instability | Agents self-heal their memory graph before it degrades |
| `reasoning` | 5-layer prescriptive guidance (off/smart/smart_events/quality) | Agents get smarter instructions based on DB state, not just prompts |

### What We're NOT Shipping (Yet)

- Layer 2 (Mycelium runtime, Immortus routing, Swarm coordination)
- HTTP API service (comes after SDK is proven)
- Multi-tenant hosting
- TypeScript SDK (comes after Python SDK)

---

## 2. Monetization Model

### The Lock-In: DB Ownership Creates Dependency

Users own their SQLite database. But the database is just raw data without the SDK's intelligence — topology classification, pheromone scoring, NBL generation, reasoning injection. The DB is useless without the API into our system.

This is the core dependency: **your data, our intelligence.**

### Pricing Tiers

| Tier | Price | What You Get | Limitations |
|---|---|---|---|
| **Early Supporter** | Free (3 months) | Full Pro access | Limited quantity — builds social credit |
| **Trial** | Free (3 days) | Full Pro access | Auto-expires, then must subscribe |
| **Monthly** | $29/mo | All protocols, all reasoning modes, unlimited sessions | Standard update cadence |
| **Yearly** | $290/yr (2 months free) | Everything in Monthly + priority Layer 1 updates + sneak peeks at Layer 2 via IRIS app (no additional API cost) | First access to new features |

### Early Supporter Strategy

- Offer 6-month free API keys to early supporters (people already waiting)
- This builds social credit, testimonials, and real-world usage data
- Early supporters convert to paid at month 7 (monthly or yearly)
- Limited quantity creates urgency

### Yearly Subscriber Perks

- **Priority updates**: New Layer 1 features ship to yearly subscribers first
- **Layer 2 sneak peeks**: Access to IRIS app features before public launch (no additional API cost)
- **Direct support**: Priority issue resolution

### Revenue Flow

```
Early Supporters (6mo free) → Testimonials + Social Credit
         ↓
Trial Users (3 days free) → Conversion to Monthly/Yearly
         ↓
Monthly ($29/mo) → Steady Revenue
         ↓
Yearly ($290/yr) → Priority + Layer 2 Access → Funds Layer 2 Development
```

---

## 3. Current State — What Has Changed

### SDK Built at `/mnt/c/Users/midas/mcm-sdk/`

The extraction is **complete**. All core functionality is now in the SDK:

| Component | Status | Location |
|---|---|---|
| 7 protocol modules | ✅ Complete | `mcm/protocols/` |
| Unified CLI (`mcm`) | ✅ Complete | `mcm/cli.py` |
| MCP server (thin adapter) | ✅ Complete | `mcm/mcp.py` — works with Claude Desktop, Cursor, any MCP client |
| Cross-platform plugin strategy | ✅ Documented | `README.md` — MCP + shell hooks + git hooks + test plugins |
| Cython build pipeline | ✅ Documented | `DEVELOPER.md` |
| License validation | ✅ Complete | `mcm/license.py` + `actions/license.json` |
| 78 tests | ✅ All passing | `tests/test_sdk.py` |
| Verification audit | ✅ Complete | `AUDIT.md` — 96.4% coverage, 3 minor gaps |

### Remaining Work (Before Shipping)

| Issue | Impact | Status |
|---|---|---|
| `coordinates.py` is 3,232 lines — monolith | Can't ship one module without shipping all | ✅ Extracted to 7 protocols |
| 4 separate CLI scripts with different interfaces | No unified entry point; fragile shell calls | ✅ Replaced by `mcm` CLI |
| No public API surface | Consumers reach into internals via shell calls | ✅ `MCMClient` facade |
| Suggested_next defined 3× (JSON, TS, JS) | Config drift, maintenance burden | ✅ Single source: action JSONs |
| Event recording defined 2× (JSON, TS) | Same | ✅ Single source: action JSONs |
| NBL encoding buried in session_start.py | Core protocol has no standalone module | ✅ `protocols/nbl.py` |
| No source code protection | Anyone can read, copy, redistribute | 🔄 Cython pipeline documented |
| Plugin (927 lines) + MCP server (811 lines) are thick | Too much logic in adapters | ✅ MCP server is ~150 lines |
| No installable package | Customers must copy files manually | 🔄 Ready for `pip install` |
| Behavior hardcoded in Python | Can't update behavior without recompilation | ✅ Action JSONs |
| PiN search degraded in SDK | Missing 4-stage coordinate-aware search | ✅ Fixed — full implementation restored |

### What We Have (7,500+ lines across 18+ files)

| Component | Lines | Role |
|---|---|---|
| `coordinates.py` | 3,232 | All DB operations — 16 tables |
| `session_start.py` | 534 | NBL, events, chain, gates, compact, reasoning |
| `pin.py` | 747 | PiN CRUD, search, link, bridge |
| `kyudo.py` | 241 | Health check, quorum, reorganization |
| `reasoning/` (6 files) | ~830 | 5 modules + engine + base |
| `mcm_protocol/` (7 configs) | ~400 | behavior_primitives + reasoning configs |
| `bootstrap.ts` (plugin) | 927 | 7 hooks, config-driven chains |
| `index.js` (MCP server) | 811 | 14 tools + 2 resources + 1 prompt |

---

## 4. Source Code Protection

### Strategy: Compiled Extensions + License Enforcement + Action JSONs

Python source is trivially readable. We protect at 4 layers:

#### Layer 1: Cython Compilation

Compile all `mcm/protocols/` and `mcm/store.py` to native shared libraries (`.so`/`.pyd`):

```
mcm/
├── __init__.py              # Plain Python — just imports
├── client.py                # Plain Python — thin facade
├── store.py                 # COMPILED — .so/.pyd
├── models.py                # Plain Python — Pydantic data (no logic to protect)
├── license.py               # COMPILED — license validation
│
├── protocols/               # ALL COMPILED — .so/.pyd files only
│   ├── nbl.so
│   ├── events.so
│   ├── topology.so
│   ├── knowledge.so
│   ├── lifecycle.so
│   ├── health.so
│   └── reasoning.so
│
├── actions/                 # Plain JSON — inert without compiled code
│   ├── core.json
│   ├── workflow.json
│   ├── topology.json
│   ├── events.json
│   ├── reasoning.json
│   ├── suggested.json
│   └── license.json
│
└── cli.py                   # Plain Python — thin CLI wrapper
```

**What gets compiled:** All protocol logic, store logic, reasoning engine, scoring algorithms, topology classification, pheromone computation, license validation.

**What stays plain:** Models (Pydantic — no logic), actions (JSON — inert without compiled code), CLI (thin wrapper), client (thin facade).

#### Layer 2: License Key Enforcement

```python
class MCMClient:
    def __init__(self, db_path: str, license_key: str | None = None, ...):
        self._license = self._validate_license(license_key)
        # License tier gates features:
        # - Free/Trial: reasoning=smart only, max 50 sessions, max 100 PiNs
        # - Pro/Yearly: all features, unlimited
```

License validation is in compiled code — can't patch around it.

#### Layer 3: Action JSONs — Configurable Without Recompilation

Behavior that customers might want to customize lives in JSON action modules. The compiled code reads these at runtime. This means:
- **Updating behavior = update JSON, not recompile**
- **Different tiers can ship with different JSON configs** (e.g., reasoning=quality only for yearly)
- **JSON is inert without compiled code** — you can read the config but can't run it

#### Layer 4: Legal

- Proprietary license (not MIT/Apache)
- EULA prohibits reverse engineering, redistribution, decompilation
- PyPI package includes license agreement prompt on first use

---

## 5. Package Architecture — Streamlined

### Target Structure (19 files total, down from 25+)

```
mcm/
├── __init__.py              # from mcm import MCMClient
├── client.py                # MCMClient — unified entry point (plain)
├── store.py                 # CoordinateStore — DB connection (compiled)
├── models.py                # ALL Pydantic models in one file (plain)
├── license.py               # License validation (compiled)
│
├── protocols/               # 7 modules — each owns its tables (compiled)
│   ├── __init__.py
│   ├── nbl.py               # NBL encode/decode/generate
│   ├── events.py            # Events + file nodes + pheromone scoring
│   ├── topology.py          # Topology classification + routes
│   ├── knowledge.py         # PiNs + landmarks + bridges (combined)
│   ├── lifecycle.py         # Sessions + chain + checkpoints + work queue (combined)
│   ├── health.py            # Kyudo health check + quorum + reorganize
│   └── reasoning.py         # ReasoningEngine + 5 injection points + mode system
│
├── actions/                 # JSON-driven action modules (plain — inert without compiled code)
│   ├── core.json             # Protocol version, compression config, quorum thresholds
│   ├── workflow.json         # Prescriptive workflow steps, chain data format
│   ├── topology.json         # Classification thresholds, route modifiers, warning rules
│   ├── events.json           # Event scoring, auto-record mappings, chain transitions
│   ├── reasoning.json        # All reasoning module configs + registry + escalation rules
│   ├── suggested.json         # Suggested next descriptions per tool
│   └── license.json          # Tier definitions, feature gates, rate limits
│
└── cli.py                   # Thin CLI: mcm session start, mcm pin add, etc.
```

### What We Combined

| Before (9 protocols + 8 models + 7 configs) | After (7 protocols + 1 model + 7 actions) | Why |
|---|---|---|
| `chain.py` + `sessions.py` | `lifecycle.py` | Both are session lifecycle — chain is part of session flow |
| `pins.py` + `landmarks.py` | `knowledge.py` | Both are knowledge artifacts — PiNs and landmarks are conceptually the same domain |
| 8 separate model files | `models.py` | Pydantic dataclasses are just data — no logic to protect, no reason to split |
| `behavior_primitives.json` (1 big file) | 7 action JSONs | Smaller, more focused, independently updatable |

### Why Action JSONs Instead of One Big Config

Layer 2 uses JSON-driven workflows (`mcm_protocol/workflows/*.json`). Layer 1 should follow the same pattern. Benefits:

1. **Focused updates**: Change event scoring without touching topology rules
2. **Tier gating**: `license.json` defines what each tier can access; compiled code reads it
3. **No recompilation**: Update behavior by editing JSON, not rebuilding `.so` files
4. **Layer 2 compatibility**: Same pattern, easy upgrade path
5. **Customer customization**: Pro/Enterprise customers can customize `topology.json` thresholds

### Action JSON Contents

**`core.json`** — Protocol identity and system thresholds:
```json
{
  "protocol_version": "1.0",
  "compression": { "budget_pct": 0.70, "recovery_target_tokens": 200 },
  "quorum": { "warning_threshold": 5, "noise_pct": 0.20, "decay_days": 1 },
  "confidence": { "decay_rate": 0.80, "score_weight": 0.20 }
}
```

**`workflow.json`** — Prescriptive workflow and chain data:
```json
{
  "steps": ["NAVIGATE", "READ", "EDIT", "VERIFY", "RECORD", "COMPRESS", "RECALL"],
  "chain_format": "prescriptive",
  "chain_template": "ALREADY EDITED: {file} — do NOT edit or re-read these files again"
}
```

**`topology.json`** — Classification rules and route modifiers:
```json
{
  "primitives": {
    "CORE": { "min_confidence": 0.65, "min_weight": 0.20, "max_z": 0.06, "route_modifier": 1.15 },
    "ACQUISITION": { "min_z": 0.08, "route_modifier": 1.10 },
    "EXPLORATION": { "min_activations": 3, "max_confidence": 0.60, "max_z": 0.10, "route_modifier": 1.00 },
    "EVOLUTION": { "max_z": -0.06, "min_confidence": 0.40, "route_modifier": 0.95 },
    "ORBIT": { "route_modifier": 0.85 }
  }
}
```

**`events.json`** — Scoring and auto-record mappings:
```json
{
  "scoring": { "test_pass": 0.85, "file_edit": 0.75, "note": 0.80, "test_fail": 0.40 },
  "auto_record": {
    "navigate": { "event_type": "navigate", "chain": "toolpath→context" },
    "read": { "event_type": "read", "chain": "context→context" },
    "edit": { "event_type": "file_edit", "chain": "context,toolpath→conduct" }
  }
}
```

**`reasoning.json`** — All reasoning configs in one file:
```json
{
  "modes": { "off": [], "smart": ["nbl", "navigate", "session", "task"], "smart_events": ["nbl", "navigate", "session", "task", "event"], "quality": ["all"] },
  "escalation": { "triggers": ["file_failures", "region_failures", "evolution_topology", "gradient_warnings"], "de_escalation_after": 3 },
  "modules": { "nbl_expansion": { ... }, "navigate_reasoning": { ... }, "session_reasoning": { ... }, "task_reasoning": { ... }, "event_reasoning": { ... } }
}
```

**`suggested.json`** — Suggested next per tool:
```json
{
  "get_session": "After: call navigate(file) before editing.",
  "navigate": "After: edit the file, then verify with a test command, then call record_test(file, 'pass').",
  "record_edit": "After: verify your edit, then call record_test(file, 'pass')."
}
```

**`license.json`** — Tier definitions and feature gates:
```json
{
  "tiers": {
    "free": { "max_sessions": 50, "max_pins": 100, "reasoning_modes": ["smart"], "label": "Free" },
    "trial": { "duration_days": 3, "reasoning_modes": ["smart", "smart_events", "quality"], "label": "Trial" },
    "early_supporter": { "duration_days": 180, "reasoning_modes": ["smart", "smart_events", "quality"], "label": "Early Supporter" },
    "pro": { "max_sessions": null, "max_pins": null, "reasoning_modes": ["smart", "smart_events", "quality"], "label": "Pro" },
    "yearly": { "max_sessions": null, "max_pins": null, "reasoning_modes": ["smart", "smart_events", "quality"], "priority_updates": true, "layer2_sneak_peek": true, "label": "Yearly" }
  }
}
```

### MCMClient — The Only Import Customers Need

```python
from mcm import MCMClient

mcm = MCMClient(db_path="coordinates.db", license_key="mcm_pro_xxx")

# All 7 protocols through one client
state = mcm.nbl.generate()                        # Agent state as 30-number vector
mcm.events.record("file_edit", file="app.py")      # Record what happened
topo = mcm.topology.classify("app.py")             # Is this file safe to change?
mcm.knowledge.add_pin("Decision: Use FastAPI", "decision")  # Anchor knowledge
mcm.health.check()                                  # Is the memory graph healthy?
```

### CLI — Single Entry Point

```bash
mcm session start                    # Initialize session
mcm session end --tasks "..."        # End session
mcm nbl generate                     # Generate NBL vector
mcm event record --type file_edit --file "app.py"
mcm navigate --file "app.py"         # File topology + pheromone routes
mcm pin add --title "Decision" --type decision
mcm pin search --query "auth"
mcm health check                     # Run kyudo
mcm compress --active-task "..."     # Save checkpoint
mcm recall --query "auth pattern"   # Search PiNs + state
```

---

## 6. Module Boundaries — Table Ownership

Each protocol module owns its DB tables. No module reads another module's tables directly.

| Module | Owns (Write) | Reads (Read-Only) |
|---|---|---|
| `nbl` | `coordinate_path` | `landmarks`, `gradient_warnings`, `contracts`, `graph_edges`, `file_nodes`, `sessions`, `pins`, `work_items` |
| `events` | `code_events`, `file_nodes`, `test_nodes`, `graph_edges` | — |
| `topology` | — | `file_nodes`, `graph_edges` |
| `knowledge` | `pins`, `pin_links`, `landmarks`, `landmark_bridges` | `file_nodes`, `test_nodes`, `code_events` |
| `lifecycle` | `sessions`, `checkpoints`, `work_items`, `project_registry`, `memory_chain` | — |
| `health` | `instance_registry`, `gradient_warnings`, `contracts`, `file_nodes`, `graph_edges` | All tables (read) |
| `reasoning` | — | All tables (via ReasoningContext) |

---

## 7. Adapter Simplification

### MCP Server: 811 → ~150 lines

Thin adapter that calls `mcm` CLI. All logic lives in the compiled package.

### Plugin: 927 → ~300 lines

Thin event handler that reads config and calls `mcm` CLI. All logic lives in the compiled package.

### Hook Reduction: 7 → 5

| # | Hook | Action | Status |
|---|---|---|---|
| 1 | `event` | Session lifecycle | Keep |
| 2 | `experimental.chat.system.transform` | Workflow injection | Keep |
| 3 | `chat.message` | NBL injection + auto-record | Keep |
| 4 | `tool.execute.after` | Event recording + unverified edit warnings | Keep (merged from #6) |
| 5 | `experimental.session.compacting` | Checkpoint injection | Keep |
| ~~6~~ | ~~`permission.ask`~~ | ~~Auto-approve bootstrap scripts~~ | **Merge into #1** |
| ~~7~~ | ~~`experimental.chat.messages.transform`~~ | ~~Unverified edit warnings~~ | **Merge into #4** |

---

## 8. Implementation Roadmap

### Phase 1: Extract & Modularize (Week 1-2)

**Goal:** Break `coordinates.py` monolith into 7 protocol modules. Zero behavior change.

- [ ] Create `mcm/` package structure
- [ ] Extract NBL → `mcm/protocols/nbl.py`
- [ ] Extract events + file nodes + pheromone → `mcm/protocols/events.py`
- [ ] Extract topology + routes → `mcm/protocols/topology.py`
- [ ] Extract PiNs + landmarks + bridges → `mcm/protocols/knowledge.py`
- [ ] Extract sessions + chain + checkpoints → `mcm/protocols/lifecycle.py`
- [ ] Extract health + quorum → `mcm/protocols/health.py`
- [ ] Extract reasoning → `mcm/protocols/reasoning.py`
- [ ] Create `mcm/models.py` (all Pydantic models in one file)
- [ ] Create `MCMClient` facade
- [ ] Create `mcm/cli.py` thin CLI
- [ ] **Verify: all existing behavior preserved, zero regressions**

### Phase 2: Action JSONs + Config Extraction (Week 2-3)

**Goal:** Move hardcoded behavior into JSON action modules. Make the system configurable without recompilation.

- [ ] Create `mcm/actions/core.json` — extract quorum thresholds, confidence rates, compression config
- [ ] Create `mcm/actions/workflow.json` — extract prescriptive workflow steps, chain data format
- [ ] Create `mcm/actions/topology.json` — extract classification thresholds, route modifiers
- [ ] Create `mcm/actions/events.json` — extract event scoring, auto-record mappings, chain transitions
- [ ] Create `mcm/actions/reasoning.json` — extract all reasoning configs + registry + escalation rules
- [ ] Create `mcm/actions/suggested.json` — extract suggested next descriptions
- [ ] Create `mcm/actions/license.json` — define tier definitions, feature gates
- [ ] Remove all hardcoded values from compiled code — read from action JSONs
- [ ] **Verify: all existing behavior preserved, zero regressions**

### Phase 3: Adapter Cleanup (Week 3)

**Goal:** MCP server and plugin become thin adapters.

- [ ] Rewrite MCP server as thin adapter (~150 lines)
- [ ] Rewrite plugin as thin adapter (~300 lines)
- [ ] Remove all hardcoded defaults — everything from action JSONs
- [ ] Remove duplicate suggested_next (3× → 1×)
- [ ] Remove duplicate event recording (2× → 1×)
- [ ] Reduce plugin hooks 7 → 5
- [ ] **Verify: all existing behavior preserved, zero regressions**

### Phase 4: Source Protection + Packaging (Week 3-4)

**Goal:** Ship installable, protected package.

- [ ] Set up Cython build pipeline (`setup.py` with `ext_modules`)
- [ ] Compile all `protocols/` + `store.py` + `license.py` to `.so`/`.pyd`
- [ ] Implement license validation with tier gating
- [ ] Create `pyproject.toml` with entry points
- [ ] Build platform wheels (Linux x86_64, macOS arm64, Windows x86_64)
- [ ] Write API documentation
- [ ] Write getting-started guide: "Add MCM to any Python project in 5 minutes"
- [ ] **Test: `pip install mcm` → `from mcm import MCMClient` → works**

### Phase 5: Distribution + Revenue (Week 4-6)

**Goal:** Publish and start generating revenue.

- [ ] Publish to PyPI (compiled wheels only, no source)
- [ ] Set up license key server (offline signature validation)
- [ ] Generate early supporter keys (6-month free, limited quantity)
- [ ] Set up 3-day trial flow
- [ ] Create landing page with pricing tiers
- [ ] Create demo video: "Your AI agent remembers everything"
- [ ] Set up payment processing (Stripe)
- [ ] Write TypeScript client SDK (calls `mcm` CLI)
- [ ] Publish TS SDK to npm
- [ ] **Launch: MCM SDK available for purchase**

### Phase 6: HTTP API Service (Future — After Revenue)

- [ ] Build `mcm-server` FastAPI service wrapping `MCMClient`
- [ ] REST endpoints for all 7 protocols
- [ ] WebSocket for real-time chain updates
- [ ] Authentication + API keys + rate limiting
- [ ] Multi-tenant support

---

## 9. What Stays, What Goes

### Stays (Core Protocol — This Is the Product)
- NBL 30-number vector
- Chain with coords_from → coords_to
- File topology (5 primitives + classification rules)
- PiN system (8 types, search, link)
- Landmark lifecycle (developing → permanent → bridged)
- Gradient warnings + quorum sensing
- Pheromone routes + edge scoring
- Reasoning module system (5 layers, 4 modes)
- Config-driven behavior (now in action JSONs)
- Prescriptive chain data for compaction

### Goes (Implementation Details — Replaced by Package)
- Monolithic `coordinates.py` (3,232 lines) → 7 modular protocol files
- 4 separate CLI scripts → unified `mcm` CLI
- Hardcoded defaults in TS/JS → action JSONs
- Shell subprocess calls → direct Python API
- Duplicate mappings → single source of truth (action JSONs)
- 7 plugin hooks → 5
- `session_start.py` as entry point → `mcm` CLI
- Readable Python source → Cython-compiled `.so`/`.pyd`
- 1 big `behavior_primitives.json` → 7 focused action JSONs
- 9 protocol files → 7 (combined chain+sessions, pins+landmarks)
- 8 model files → 1 `models.py`

### New (Product Infrastructure)
- `MCMClient` unified entry point
- 7 compiled protocol modules
- 7 action JSON modules (configurable without recompilation)
- `models.py` — all Pydantic models in one file
- `license.py` — license key validation with tier gating
- `mcm.cli` — single CLI replacing 4 scripts
- Cython build pipeline
- Platform wheel builds (Linux, macOS, Windows)
- PyPI package (compiled wheels only)
- License tiers (Free/Trial/Early Supporter/Pro/Yearly)

---

## 10. Success Metrics

| Metric | Current | Target (Phase 5) |
|---|---|---|
| Total Python lines | ~7,500 | ~4,000 (core) + ~500 (adapters) |
| Protocol files | 1 monolith (3,232 lines) | 7 focused modules |
| Model files | 0 (inline) | 1 `models.py` |
| Config files | 1 big JSON + 6 reasoning | 7 focused action JSONs |
| Shell subprocess calls per tool | 1-3 | 0 (direct API) or 1 (CLI) |
| Duplicate definitions | 3× suggested_next, 2× events | 1× (action JSONs) |
| Plugin hooks | 7 | 5 |
| MCP tools | 14 | 14 (same surface, thinner implementation) |
| Public API surface | 0 (shell calls only) | 7 protocol modules via MCMClient |
| Source code protection | None | Cython + license enforcement + action JSONs |
| Install method | Copy files manually | `pip install mcm` |
| Revenue | $0 | Early supporters → Trial → Monthly/Yearly |

---

## 11. Layer 2 — Brief Note

Layer 2 (Mycelium runtime, Immortus routing, Swarm coordination) is the long-term product. It will be funded by Layer 1 SDK revenue.

The Layer 1 package architecture is designed so Layer 2 can consume it:
- `MCMClient` API is the same interface Layer 2's `MyceliumInterface` will call
- DB schema is forward-compatible (Layer 1 tables are a clean subset of Layer 2)
- Action JSON pattern matches Layer 2's workflow-driven architecture

**No Layer 2 work is planned until Layer 1 SDK is shipping and generating revenue.**