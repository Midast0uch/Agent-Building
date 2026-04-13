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

## Phase 2: MCM — Model Context Memory (CURRENT PRIORITY)

**MCM** makes the memory system part of the agent's thinking, not a service it queries.
The agent thinks WITH the DB because context appears when relevant, not because it chose to call a tool.

### Phase 2a: Information Asymmetry (IMPLEMENTED)
- [x] Modified chat.message hook to inject NBL only (30 numbers, opaque without get_session())
- [x] Stripped AGENT.md to minimum (forces agent to learn workflow by using tools)
- [x] Added suggested_next to all MCP tool responses (agent discovers workflow, not instructed)
- [x] Renamed MCP server from "bootstrap" to "mcm" (v2.0.0)

### Phase 2b: Self-Compaction (IMPLEMENTED)
- [x] Added mcm_compress() tool — agent compresses its own memory on demand
- [x] Added mcm_recall() tool — targeted memory recall after compression
- [x] Plugin system prompt updated to mention mcm_compress()
- [x] Research doc created: research/2026-04-13-mcm-model-context-memory.md
- [x] Autoresearch program created: program.md

### Phase 2c: Proactive Injection (IMPLEMENTED)
- [x] Removed verbose injection from chat.message (now NBL only)
- [x] Simplified system.transform to 6-line minimal prompt
- [x] Keeping unverified edit warnings in messages.transform

### Phase 2d: Local Model Setup
- [x] Added qwopus3.5-9b-v3 to LM Studio provider in opencode.json
- [x] Verify local model can make MCP tool calls
- [x] Run baseline compliance test (3 experiments with current settings)
- [x] Measure: navigate_rate, verify_rate, compress_rate, token_efficiency
- [x] Added MiniMax M2.5 as opencode-go provider for better tool execution
- [x] Run compliance tests with MiniMax M2.5 (better task completion expected)

### Phase 2e: Autoresearch Self-Testing
- [x] Set up experiment framework (bootstrap/experiment.py created)
- [x] Define standard tasks for compliance measurement (Tasks A-D)
- [x] Run baseline experiments with local model (3 experiments)
- [x] Run experiments with MiniMax M2.5 (3 experiments: Task A, B, C)
- [x] Record results as PiNs
- [x] Exp 7: Task-completion workflow in AGENT.md (completion improved)
- [x] Exp 8: Compression nudge in messages.transform hook
- [x] Exp 9: Context-specific suggested_next in MCP responses
- [x] Exp 10: Gradient warning correction_rate test (correction_rate=1.0)
- [ ] Continue iterating: test compress_rate with nudge in live session

---

## Phase 3: Immortus

**Immortus** is a spec the user already has. Implementation starts AFTER NBL is stable.

- [ ] Read and internalize the Immortus spec
- [ ] Design Immortus architecture using coordinate graph
- [ ] Implement Immortus based on the spec (details TBD)
- [ ] Test Immortus with real session data
- [ ] Verify Immortus works across multiple projects

---

## Phase 4: Production Sync

Once NBL and Immortus are proven in this master folder:

- [ ] Sync proven NBL changes to managed project folders
- [ ] Sync proven Immortus changes to managed project folders
- [ ] Propagate to final-tower and Ember
- [ ] Verify all projects work with upgraded bootstrap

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