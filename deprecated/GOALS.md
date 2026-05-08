# Agent Master Folder — Project Goals

## Objective: Build until fully autonomous — own interface, own backend, self-improving

This is the Agent master folder — the canonical source of truth for the IRIS Memory System.
All bootstrap scripts, plugins, and MCP servers originate here. Managed projects copy from here.

**CORE PHILOSOPHY (never compromise):**
- PHEROMONE ROUTES = reinforcement learning - follow what's been tested
- FILE TOPOLOGY = CORE/EVOLVING/ACQUIRING - read before editing
- GRADIENT WARNINGS = what already failed - don't repeat
- HIGH-SIGNAL FAILURES = future success candidates - read before touching
- Graph is authority, not my documentation
- I grow WITH the system, not above it
- This folder IS the master — changes propagate FROM here to managed projects

---

## Phase 1: Foundation & Setup

- [x] Bootstrap system initialized (master folder)
- [x] MCP server configured (global at ~/.opencode/mcp-server/)
- [x] Plugin configured (global at ~/.opencode/plugin/bootstrap.ts + oh-my-opencode-slim)
- [x] LM Studio provider configured with local models
- [x] Coordinates DB seeded (inherited from previous sessions)
- [x] Project-specific GOALS.md created
- [x] Verify session_start.py runs correctly in this workspace
- [x] Verify plugin hooks fire (look for "## BOOTSTRAP — SESSION START" header)
- [x] Verify MCP tools accessible (get_session, pin_add, pin_search, pin_list)
- [x] Restructured to Agent root (removed nested C:\Users\midas path)
- [x] Updated WORKSPACE_ROOT to /mnt/c/Users/midas/Agent

---

## Phase 2: MCM — Model Context Memory ✅ COMPLETE

**MCM** makes the memory system part of the agent's thinking, not a service it queries.
The agent thinks WITH the DB because context appears when relevant, not because it chose to call a tool.

### Phase 2a-f: All Implemented
- [x] Information asymmetry (NBL injection, suggested_next discovery)
- [x] Self-compaction (mcm_compress + mcm_recall)
- [x] Proactive injection (system prompt + chat message hooks)
- [x] Local model setup (LM Studio, MiniMax M2.5)
- [x] Autoresearch self-testing (experiments, compliance metrics)
- [x] **SDK v0.1.0 shipped** — 6 commits on main, PyPI-ready

### SDK Fixes (April 2026)
- [x] MCP v1.27 compat (`UserMessage` → `"user"`)
- [x] Rich get_session with reasoning injection
- [x] pin_search wildcard fix (`*` returns all pins)
- [x] pin_list MCP tool added
- [x] NBL split: compact in system prompt, rich in first message
- [x] Plugin `--db` robustness (env var → symlink → default)
- [x] mcm_compress instructs `compress()` then `mcm_recall()`

---

## Phase 3: Immortus (DEFERRED)

**Immortus** spec exists but deferred until Layer 2 architecture is stable. Will be implemented on top of SDK + Mycelium.

- [ ] Read and internalize the Immortus spec
- [ ] Design Immortus architecture using coordinate graph
- [ ] Implement Immortus based on the spec

---

## Phase 4: SDK Distribution (IN PROGRESS)

**Goal:** Package MCM as `pip install mcm-sdk` with compiled wheels.

### Phase 4a-c: ✅ COMPLETE
- [x] SDK extracted into `mcm-sdk/` with 7 protocols
- [x] Unified `mcm` CLI + `mcm-mcp` MCP server
- [x] Cross-platform support (OpenCode, Claude Desktop, Cursor)
- [x] `README.md` + `DEVELOPER.md` + `AUDIT.md`

### Phase 4d: Distribution (NEXT)
- [ ] Cython compilation + platform wheel builds
- [ ] Publish compiled wheels to PyPI (no source distribution)
- [ ] Set up license key server (offline signature validation)
- [ ] Landing page + Stripe payment processing
- [ ] Demo video: "Your AI agent remembers everything"

---

## Phase 5: Layer 2 Integration (CURRENT PRIORITY)

**Goal:** Integrate SDK into the Tauri/IRIS desktop app (Layer 2 / Application Mycelium).

- [ ] Install SDK in Layer 2 Python backend
- [ ] Replace `coordinates.db` reads with `MCMClient` API calls
- [ ] Migrate `MyceliumInterface` to use SDK protocols
- [ ] Test NBL generation from SDK in Layer 2 context
- [ ] Verify pheromone trail recording works end-to-end

---

## Phase 6: Chrome DevTools MCP Server (NEXT)

**Goal:** Global MCP server for Chrome DevTools — debug any web app from any agent.

- [ ] Research Chrome DevTools Protocol (CDP) MCP implementations
- [ ] Install/configure CDP MCP server globally
- [ ] Test with final-tower (Three.js game)
- [ ] Verify DOM inspection, console logs, network capture

---

## Phase 7: API Service + Stripe Agent (NEXT)

**Goal:** Backend API server with Stripe integration for user accounts, billing, and SDK access.

- [ ] Design API schema (users, projects, sessions, billing)
- [ ] Set up FastAPI/Flask server with SDK integration
- [ ] Stripe agent: handle subscriptions, invoices, webhooks
- [ ] Each user gets isolated DB (SDK `MCMClient` per user)
- [ ] Auth: JWT or API keys tied to Stripe customer ID
- [ ] Deploy: Docker container with SDK + API

---

## Phase 8: Production Sync

- [ ] Sync proven SDK changes to managed projects (final-tower, Ember)
- [ ] Migrate managed projects from bootstrap.ts → mcm-plugin.ts
- [ ] Verify all projects work with SDK MCP server
- [ ] Archive Layer 1 bootstrap (keep for historical reference)

---

## Product Definition

**MCM SDK** — a Python package that gives any AI agent persistent memory across sessions.

Core value proposition: *Your agent remembers. Every session. Every file. Every decision.*

| Module | What It Does | Why It Matters |
|---|---|---|
| `nbl` | Encode agent state into 30-number vector | Agent knows where it is without re-reading files |
| `events` | Record edits/tests with confidence scoring + pheromone trails | Agent improves over time instead of repeating mistakes |
| `topology` | Classify files as CORE/ACQUISITION/EXPLORATION/EVOLUTION/ORBIT | Agent knows which files are safe to change |
| `knowledge` | PiNs (decisions) + Landmarks (verified patterns) + Bridges (cross-project) | Preserves institutional knowledge |
| `lifecycle` | Sessions, chain, checkpoints, work queue | Picks up exactly where it left off |
| `health` | Quorum sensing — detect noise, decay, instability | Self-heals memory graph before degradation |
| `reasoning` | 5-layer prescriptive guidance (off/smart/smart_events/quality) | Smarter instructions based on DB state, not just prompts |

---

## Monetization Model

**The Lock-In:** Users own their SQLite DB. But the DB is raw data without the SDK's intelligence — topology, pheromone scoring, NBL generation, reasoning. **Your data, our intelligence.**

| Tier | Price | What You Get | Limitations |
|---|---|---|---|
| **Early Supporter** | Free (3 months) | Full Pro access | Limited quantity — builds social credit |
| **Trial** | Free (3 days) | Full Pro access | Auto-expires |
| **Monthly** | $29/mo | All protocols, all reasoning modes, unlimited | Standard update cadence |
| **Yearly** | $290/yr (2 months free) | Everything + priority updates + Layer 2 sneak peeks | First access to new features |

**Revenue Flow:** Early Supporters (testimonials) → Trial Users → Monthly/Yearly → Funds Layer 2

---

## Source Code Protection

Protect at 4 layers:

1. **Cython Compilation**: `mcm/protocols/` + `store.py` + `license.py` → `.so`/`.pyd` binaries
2. **License Key Enforcement**: Tier gating in compiled code — can't patch around it
3. **Action JSONs**: Behavior configurable without recompilation (JSON is inert without compiled code)
4. **Legal**: Proprietary license, EULA prohibits reverse engineering

**What gets compiled:** All protocol logic, store logic, reasoning engine, scoring, topology, pheromone, license validation.
**What stays plain:** Models (Pydantic — no logic), actions (JSON — inert), CLI (thin wrapper), client (thin facade).

---

## Package Architecture

**Target: 19 files total** (down from 25+)

```
mcm/
├── __init__.py          # from mcm import MCMClient
├── client.py            # MCMClient — unified entry point (plain)
├── store.py             # CoordinateStore — DB connection (COMPILED)
├── models.py            # ALL Pydantic models (plain)
├── license.py           # License validation (COMPILED)
├── protocols/           # 7 modules — each owns its tables (ALL COMPILED)
│   ├── nbl.py
│   ├── events.py
│   ├── topology.py
│   ├── knowledge.py
│   ├── lifecycle.py
│   ├── health.py
│   └── reasoning.py
├── actions/             # JSON-driven behavior (plain — inert without compiled code)
│   ├── core.json
│   ├── workflow.json
│   ├── topology.json
│   ├── events.json
│   ├── reasoning.json
│   ├── suggested.json
│   └── license.json
└── cli.py               # Thin CLI: mcm session start, mcm pin add, etc.
```

**MCMClient — The Only Import:**
```python
from mcm import MCMClient
mcm = MCMClient(db_path="coordinates.db", license_key="mcm_pro_xxx")
state = mcm.nbl.generate()
mcm.events.record("file_edit", file="app.py")
topo = mcm.topology.classify("app.py")
mcm.knowledge.add_pin("Decision: Use FastAPI", "decision")
```

---

## What Stays, What Goes

### Stays (Core Product)
- NBL 30-number vector, chain protocol, file topology (5 primitives)
- PiN system (8 types), landmark lifecycle, gradient warnings + quorum
- Pheromone routes + edge scoring, reasoning module system (5 layers, 4 modes)
- Config-driven behavior (action JSONs), prescriptive chain data

### Goes (Replaced by Package)
- Monolithic `coordinates.py` (3,232 lines) → 7 modular protocol files
- 4 separate CLI scripts → unified `mcm` CLI
- Hardcoded defaults in TS/JS → action JSONs
- Shell subprocess calls → direct Python API
- Duplicate mappings → single source (action JSONs)
- 7 plugin hooks → 5, `session_start.py` → `mcm` CLI
- Readable Python source → Cython-compiled `.so`/`.pyd`
- 1 big `behavior_primitives.json` → 7 focused action JSONs

---

## Success Metrics

| Metric | Current | Target (Phase 4d) |
|---|---|---|
| Total Python lines | ~7,500 | ~4,000 (core) + ~500 (adapters) |
| Protocol files | 1 monolith (3,232 lines) | 7 focused modules |
| Shell subprocess calls per tool | 1-3 | 0 (direct API) or 1 (CLI) |
| Duplicate definitions | 3× suggested_next, 2× events | 1× (action JSONs) |
| Plugin hooks | 7 | 5 |
| MCP server lines | 811 (Node.js) | ~150 (Python thin adapter) |
| Public API surface | 0 (shell calls only) | 7 protocols via MCMClient |
| Source protection | None | Cython + license + action JSONs |
| Install method | Copy files manually | `pip install mcm-sdk` |
| Revenue | $0 | Early supporters → Trial → Monthly/Yearly |

---

## Managed Projects (synced FROM this master folder)

This folder is the master. All other projects copy FROM here.
- bootstrap/ project-agnostic files (session_start.py, coordinates.py, kyudo.py, pin.py) originate here
- The global plugin (~/.opencode/plugin/bootstrap.ts) and MCP server (~/.opencode/mcp-server/index.js) serve all projects
- Each project has its own .opencode/opencode.json with the correct WORKSPACE_ROOT

**Master folder:** /mnt/c/Users/midas/Agent

---

## Recent Changes

### 2026-04-13 (Session 36)
- [x] Restructured folder: moved all files from nested C:\Users\midas/ to Agent root
- [x] Fixed WORKSPACE_ROOT in opencode.json (was Bootstrap-v2 path, now /mnt/c/Users/midas/Agent)
- [x] Removed stale local bootstrap.ts and server.js (global versions are superior)
- [x] Cleaned up plugin hooks (removed unnecessary Hook 4, simplified Hook 7)
- [x] Updated AGENT.md and GOALS.md for master folder identity
- [x] Verified bootstrap system works at new path

### 2026-04-11 (Session 33)
- [x] Created bootstrap/ directory structure (plugin/MCP server can now find session_start.py)
- [x] coordinates.py rebuilt on architecture spec schema (13 tables, full Mycelium implementation)
- [x] kyudo.py schema synced — all 15 required tables verified on startup, quorum sensing active
- [x] session_start.py (iris.py) with full NBL encoding, --compact, --nbl, --gate modes
- [x] database path standardized: data/databases/coordinates.db (auto-created on first session)
- [x] pin.py updated for 13-table schema with correct import paths
- [x] AGENT.md updated with NBL vector table and system status
- [x] Direction.md Phase 1-3 complete (validation, schema sync, db path consistency)

### 2026-04-09 (Session 32)
- [x] Created Agent folder as master bootstrap system
- [x] Copied all project-agnostic bootstrap/ files
- [x] Copied coordinates.db from Agent (inherited history)
- [x] Created self-contained .opencode/opencode.json with plugin array + MCP + provider + permissions
- [x] Created project-specific GOALS.md for NBL/Immortus focus