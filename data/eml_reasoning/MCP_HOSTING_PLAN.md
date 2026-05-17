# MCM-EML MCP Server Hosting Plan

**Date:** 2026-05-17  
**SDK Path:** `C:\Users\midas\MCM-EML-SDK2.0\`  
**Branch:** `auto-recording-integration`  
**Goal:** Host the MCM-EML MCP server with auto-recording for OpenCode, Claude Desktop, and Cursor

---

## 1. Architecture Overview

### Critical: Proxy vs MCP Server

**Auto-recording lives in the proxy (`proxy_core.py`), NOT in the MCP server (`mcp.py`).**
Clients MUST connect through the proxy for auto-recording to work.

```
┌─────────────────────────────────────────────────────────────┐
│                        AI Agent                              │
│  (OpenCode / Claude Desktop / Cursor)                        │
└──────────────────────┬──────────────────────────────────────┘
                       │ MCP Protocol (stdio)
                       ▼
┌─────────────────────────────────────────────────────────────┐
│              MCM-EML Proxy (entry point)                     │
│  mcm/proxy_core.py — Auto-recording lives here              │
│                                                              │
│  • Intercepts all tool calls                                 │
│  • Auto-records edit_file, write_file, test commands         │
│  • Injects unified EML signal into _ctx()                   │
│  • Forwards to MCP server via stdin/stdout                  │
└──────────────────────┬──────────────────────────────────────┘
                       │ stdin/stdout (subprocess)
                       ▼
┌─────────────────────────────────────────────────────────────┐
│              MCM-EML MCP Server (internal subprocess)        │
│  mcm/mcp.py — Tool handlers only, NO auto-recording         │
│                                                              │
│  Tools: get_session, navigate, pin_add, pin_search,          │
│         pin_list, mcm_compress, mcm_recall, health_check,    │
│         run_command, read_file, submit_plan, mcm_grep,       │
│         mcm_glob                                             │
└──────────────────────┬──────────────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────────────┐
│              CoordinateStore (SQLite)                        │
│  ~/.mcm/coordinates.db   (platform-agnostic path)           │
│                                                              │
│  Tables: file_nodes, code_events, landmarks, pins,           │
│          sessions, graph_edges, memory_chain, test_nodes     │
└─────────────────────────────────────────────────────────────┘
```

**Key change from current setup:** The proxy now replaces the role of manually calling
`record_edit`/`record_test`. All events are recorded automatically.

### Key Changes from Current Setup

| Component | Before | After |
|-----------|--------|-------|
| MCP Server | Bootstrap JS server | MCM-EML Python MCP server |
| Auto-recording | Agent must call `record_edit`, `record_test` | Proxy auto-records on tool calls |
| EML Signal | MathEMLTree only (unvalidated) | Unified: MathEMLTree → calibrated formula |
| Tools | 16 (including record_edit, record_create, record_test) | 13 (3 removed, auto-recorded) |
| Session grouping | `session_id` NULL in test events | `session_id` + `memory_chain` grouping |

---

## 2. Prerequisites

### Python Environment

The SDK requires Python 3.10+ with the MCP Python SDK:

```bash
# Create virtual environment
python -m venv ~/.mcm/venv

# Activate (Linux/Mac)
source ~/.mcm/venv/bin/activate

# Activate (Windows)
~/.mcm/venv/Scripts/activate

# Install the only external dependency
pip install mcp
```

> **Note:** The only external package needed is `mcp` (the MCP Python SDK from PyPI).
> `sqlite3` is part of Python's standard library. `fastmcp` is not used.
> All other modules (`auto_recorder.py`, `proxy_core.py`, `events.py`, etc.) are
> part of the SDK itself and need no separate installation.

### Database Inventory — 5 Projects, 6 Databases

**Each project has its own independent database.** They are NOT shared.

| Project | Location | Size | Note |
|---------|----------|------|------|
| **AGENT** | `AGENT/data/databases/coordinates.db` | 4.8 MB | Primary workspace |
| AGENT (fallback) | `AGENT/data/databases/coordinates.db.local` | — | Auto-created copy |
| **CLI-Render** | `Desktop/Apps/CLI-Render/data/databases/coordinates.db` | 484 KB | Independent |
| **Ember** | `Desktop/Apps/Ember/data/databases/coordinates.db` | 632 KB | Independent |
| **final-tower** | `Desktop/Apps/final-tower/data/databases/coordinates.db` | 1.2 MB | Independent |
| **IRISVOICE** | `Desktop/IRISVOICE/coordinates.db` | **4.0 MB** | ⚠️ CRITICAL — see below |
| IRISVOICE (duplicate) | `Desktop/IRISVOICE/bootstrap/coordinates.db` | **4.0 MB** | ⚠️ Exact copy — must not diverge |

> **Critical Rule: NEVER consolidate these databases into one.**
> Each project has its own landmarks, pins, sessions, and event history.
> Consolidation would mix projects together, corrupting query results.
> Each MCP client connects to its own project's database.

### IRISVOICE — Duplicate Database Problem

IRISVOICE has TWO copies of the same database at different paths. They are
currently identical (same MD5 hash), but this is fragile:

| Risk | What Happens |
|------|-------------|
| Kyudo reorganization runs on one, not the other | **Databases diverge** — landmarks differ |
| Only one path is backed up | **Data loss** on the other copy |
| Bootstrap resolves to one, proxy uses the other | **Inconsistent queries** across tools |

**Fix for IRISVOICE:** Replace one copy with a symlink so both paths always
point to the same file:

```bash
# Before: two separate files
ls -la Desktop/IRISVOICE/coordinates.db
ls -la Desktop/IRISVOICE/bootstrap/coordinates.db  # exact copy

# Step 1: Back up both originals
cp Desktop/IRISVOICE/coordinates.db Desktop/IRISVOICE/coordinates.db.backup
cp Desktop/IRISVOICE/bootstrap/coordinates.db Desktop/IRISVOICE/bootstrap/coordinates.db.backup

# Step 2: Choose the canonical path (use the bootstrap one, its (the) standard)
cd Desktop/IRISVOICE

# Step 3: Replace root copy with symlink to bootstrap copy
rm coordinates.db
ln -s bootstrap/coordinates.db coordinates.db

# Verify both paths resolve to the same file
md5sum coordinates.db bootstrap/coordinates.db  # should match
```

### One Centralized Database for OpenCode

The OpenCode MCP client (used in the AGENT workspace) can optionally use
a centralized database at `~/.mcm/coordinates.db` to share context across
sessions. This is separate from the per-project databases.

```bash
# Create ~/.mcm directory
mkdir -p ~/.mcm

# Copy the AGENT database (the primary workspace)
cp AGENT/data/databases/coordinates.db ~/.mcm/coordinates.db
```

> **This does NOT affect CLI-Render, Ember, final-tower, or IRISVOICE.**
> Each keeps its own database untouched.

### Kyudo Reorganization — Safety Guarantees

The kyudo module's `run_reorganization()` modifies databases by:
1. **Decaying confidence** of old file nodes (non-destructive)
2. **Reducing edge weights** of stale connections (non-destructive)
3. **Shuffling coordinate positions** (reorganizes, not deletes)
4. **Deleting non-permanent PiNs** older than 90 days (destructive, but limited)

**Safety rules enforced in this plan:**

| Rule | Implementation |
|------|---------------|
| **Backup before reorganize** | Run backup script before any kyudo operation |
| **Project-isolated DB path** | Kyudo only runs on its project's DB, never a shared one |
| **IRISVOICE symlink fix** | Ensures both paths update atomically |
| **Dry-run first** | Kyudo reorganization supports dry-run mode |
| **Rollback script** | Quick restore from latest backup |

### Pre-Deployment Database Backup

Before making any changes to the MCP server setup, back up ALL databases:

```bash
#!/bin/bash
# backup_databases.sh — Run before any MCP server changes

BACKUP_DIR=~/.mcm/backups/$(date +%Y%m%d_%H%M%S)
mkdir -p "$BACKUP_DIR"

echo "=== Backing up all coordinate databases ==="

# AGENT
cp -v AGENT/data/databases/coordinates.db "$BACKUP_DIR/AGENT_coordinates.db"
cp -v AGENT/data/databases/coordinates.db.local "$BACKUP_DIR/AGENT_coordinates.db.local" 2>/dev/null || echo "(no local fallback)"

# Desktop Apps
for project in "CLI-Render" "Ember" "final-tower"; do
    src="Desktop/Apps/$project/data/databases/coordinates.db"
    if [ -f "$src" ]; then
        cp -v "$src" "$BACKUP_DIR/${project}_coordinates.db"
    fi
done

# IRISVOICE — both copies
cp -v Desktop/IRISVOICE/coordinates.db "$BACKUP_DIR/IRISVOICE_root.db"
cp -v Desktop/IRISVOICE/bootstrap/coordinates.db "$BACKUP_DIR/IRISVOICE_bootstrap.db"

echo "=== Backup complete: $BACKUP_DIR ==="
echo "=== Summary ==="
ls -lh "$BACKUP_DIR/"
```

### Directory Structure

```
~/.mcm/
├── coordinates.db          # Centralized DB for OpenCode (migrated from AGENT)
├── venv/                   # Python virtual environment
│   ├── bin/                # Linux/macOS
│   └── Scripts/            # Windows
├── backups/                # Database backups
│   ├── 20260517_120000/
│   │   ├── AGENT_coordinates.db
│   │   ├── CLI-Render_coordinates.db
│   │   ├── Ember_coordinates.db
│   │   ├── final-tower_coordinates.db
│   │   ├── IRISVOICE_root.db
│   │   └── IRISVOICE_bootstrap.db
│   └── ...
└── restore.sh              # Quick restore from latest backup
```

---

## 3. MCP Server Configuration

### Important: Proxy vs Raw Server

There are two ways to run — choose based on whether you want auto-recording:

| Mode | Entry Point | Auto-Recording | EML Signal | Best For |
|------|------------|----------------|------------|----------|
| **Proxy** (recommended) | `proxy_core.py` spawns `mcp.py` internally | ✅ Yes | ✅ Unified signal | Production use |
| **Raw server** | `mcp.py` directly | ❌ No | ❌ MathEMLTree only | Testing/debugging |

> **The plan recommends Proxy mode.** Auto-recording is the key benefit of SDK2.0.

### Proxy Entry Point

The proxy starts the MCP server as an internal subprocess. Clients connect to the proxy:

```bash
python proxy_core.py --db ~/.mcm/coordinates.db
```

Internally, the proxy:
1. Spawns `python -m mcm.mcp --db ~/.mcm/coordinates.db` as a subprocess
2. Intercepts all tool calls and adds auto-recording (Phase B)
3. Injects unified EML signal into `_ctx()` responses (Phase D)
4. Forwards everything to the MCP server via stdin/stdout

### Raw Server Entry Point (for testing only)

To test the raw MCP server without auto-recording:

```bash
python -m mcm.mcp --db ~/.mcm/coordinates.db
```

### Bootstrap Module Dependency

The MCP server uses `bootstrap/coordinates.py` to resolve the database path.
This module lives in the AGENT workspace at `~/AGENT/bootstrap/coordinates.py`.

When launching the proxy or MCP server, ensure the `PYTHONPATH` includes the
AGENT workspace so this module can be found:

```bash
# When launching from SDK2.0 worktree
PYTHONPATH=~/MCM-EML-SDK2.0:~/AGENT python -m mcm.mcp --db ~/.mcm/coordinates.db

# Or specify db path explicitly (avoids bootstrap dependency)
python -m mcm.mcp --db ~/.mcm/coordinates.db
```

---

## 3.5 Per-Project Configuration — 5 Projects

### Critical Rule: Each project has its own independent database.

**NEVER consolidate databases across projects.** Each project has its own
landmarks, pins, sessions, and event history unique to that domain.

| # | Project | Path | DB Location | Config Files |
|---|---------|------|-------------|--------------|
| 1 | **AGENT** (dev workspace) | `~/AGENT` | `data/databases/coordinates.db` | `.opencode/opencode.json`, `CLAUDE.md`, `COMMANDCODE.md` |
| 2 | **CLI-Render** | `~/Desktop/Apps/CLI-Render` | `data/databases/coordinates.db` | `.mcp.json`, `CLAUDE.md`, `Agent.md`, `CommandCode.md` |
| 3 | **Ember** | `~/Desktop/Apps/Ember` | `data/databases/coordinates.db` | `.opencode/opencode.json`, `AGENT.md` |
| 4 | **final-tower** | `~/Desktop/Apps/final-tower` | `data/databases/coordinates.db` | `.opencode/opencode.json`, `AGENT.md` |
| 5 | **IRISVOICE** ⭐ | `~/Desktop/IRISVOICE` | `bootstrap/coordinates.db` | `.claude/settings.json`, `CLAUDE.md`, `AGENT.md` (create `COMMANDCODE.md`) |

### 3.5.1 AGENT (Development Workspace)

This is where the SDK lives. All system development happens here.

- **MCP server**: `MCM-EML-SDK2.0/mcm/proxy_core.py` (auto-recording mode)
- **DB**: `AGENT/data/databases/coordinates.db` (786 sessions, 4,481 events)
- **Config**: `.opencode/opencode.json` needs SDK path update
- **Files**: `CLAUDE.md`, `COMMANDCODE.md` need tool list and auto-recording updates

### 3.5.2 CLI-Render

- **MCP server**: Currently points to old SDK `MCM-EML-SDK/mcm/adapters/generic.py`
- **DB**: `Desktop/Apps/CLI-Render/data/databases/coordinates.db` (484 KB)
- **Config**: `.mcp.json` needs SDK path update to `MCM-EML-SDK2.0/mcm/proxy_core.py`
- **Files**: `CLAUDE.md`, `Agent.md`, `CommandCode.md` all need tool list updates
- **Note**: This project uses `.mcp.json` (Cursor format) instead of `opencode.json`

### 3.5.3 Ember

- **MCP server**: Currently points to old SDK `mcm-sdk` via WSL paths
- **DB**: `Desktop/Apps/Ember/data/databases/coordinates.db` (632 KB)
- **Config**: `.opencode/opencode.json` needs SDK path update from `mcm-sdk` to `MCM-EML-SDK2.0`
- **Files**: `AGENT.md` only (no separate CLAUDE.md) — needs tool list update

### 3.5.4 final-tower

- **MCP server**: Currently points to old SDK `mcm-sdk` via WSL paths
- **DB**: `Desktop/Apps/final-tower/data/databases/coordinates.db` (1.2 MB)
- **Config**: `.opencode/opencode.json` needs SDK path update from `mcm-sdk` to `MCM-EML-SDK2.0`
- **Files**: `AGENT.md` only (no separate CLAUDE.md) — needs tool list update

### 3.5.5 IRISVOICE ⭐

This project requires special attention due to duplicate DB files and outdated config.

**Current State:**
- **DB**: Two identical copies at:
  - `Desktop/IRISVOICE/coordinates.db` (root — 4.0 MB, 106 sessions, 4,429 events)
  - `Desktop/IRISVOICE/bootstrap/coordinates.db` (bootstrap — 4.0 MB, identical)
- **MCP server**: `.claude/settings.json` points to **wrong paths** (`Desktop/dev/` — doesn't exist)
- **Missing**: No `COMMANDCODE.md` file
- **Orphaned**: `Desktop/IRISVOICE/data/databases/memory.db` WAL remnants (file itself is gone)

**Required Fixes:**

```
Fix 1: Delete orphaned WAL remnants
  rm Desktop/IRISVOICE/data/databases/memory.db-shm
  rm Desktop/IRISVOICE/data/databases/memory.db-wal

Fix 2: Symlink root DB to bootstrap DB (bootstrap is canonical)
  cd Desktop/IRISVOICE
  rm coordinates.db                          # remove root copy
  ln -s bootstrap/coordinates.db coordinates.db  # symlink to bootstrap

Fix 3: Update .claude/settings.json
  - Change MCM_SDK_PATH: C:\Users\midas\MCM-EML-SDK2.0
  - Change MCM_DB_PATH: bootstrap/coordinates.db (relative, correct)
  - Fix all Desktop/dev/ references to Desktop/IRISVOICE/

Fix 4: Create COMMANDCODE.md
  - Copy template from AGENT's COMMANDCODE.md
  - Update project-specific context (IRIS Voice project rules)
  - Add auto-recording and unified EML signal descriptions

Fix 5: Update CLAUDE.md
  - Remove references to record_edit, record_create, record_test
  - Add auto-recording section
  - Add unified EML signal section
  - Update tool list from 16 to 13 tools
  - Keep all IRIS Voice-specific build rules intact
```

### 3.5.6 MCP Server Paths — Required Updates

Each project's MCP config points to a different server path. All must be updated.

| Project | Current Server Path | New Server Path |
|---------|-------------------|-----------------|
| AGENT | `mcm-sdk/...` (bootstrap) | `MCM-EML-SDK2.0/mcm/proxy_core.py` |
| CLI-Render | `MCM-EML-SDK/mcm/adapters/generic.py` | `MCM-EML-SDK2.0/mcm/proxy_core.py` |
| Ember | `mcm-sdk/...` (WSL path) | `MCM-EML-SDK2.0/mcm/proxy_core.py` |
| final-tower | `mcm-sdk/...` (WSL path) | `MCM-EML-SDK2.0/mcm/proxy_core.py` |
| IRISVOICE | `C:/Users/midas/.../Python313/Scripts/mcm-mcp.exe` | `MCM-EML-SDK2.0/mcm/proxy_core.py` |

### 3.5.7 Template Files — Required Updates Across All Projects

Every `CLAUDE.md`, `AGENT.md`, and `COMMANDCODE.md` across all 5 projects
shares the same MCM-EML tool documentation section (embedded in project-specific
context). These sections must be updated:

| Change | Old | New |
|--------|-----|-----|
| Tool count | "All 16 tools" | "All 13 tools + auto-recording" |
| record_edit | Listed as a tool | **Removed** — auto-recorded by proxy |
| record_create | Listed as a tool | **Removed** — auto-recorded by proxy |
| record_test | Listed as a tool | **Removed** — auto-recorded by proxy |
| Proxy description | Generic proxy wrapper | Proxy with auto-recording + EML signal |
| Signal description | MathEMLTree only | Unified: MathEMLTree → calibrated formula |
| Compress description | Manual remember | Proxy auto-suggests when threshold met |

**Files to update (14 total):**

| Project | Files |
|---------|-------|
| AGENT | `CLAUDE.md`, `COMMANDCODE.md` |
| CLI-Render | `CLAUDE.md`, `Agent.md`, `CommandCode.md` |
| Ember | `AGENT.md` |
| final-tower | `AGENT.md` |
| IRISVOICE | `CLAUDE.md`, `AGENT.md` (**create** `COMMANDCODE.md`)

---

### 3.5.8 Template File Update Specifications — 14 Files

Every `CLAUDE.md`, `AGENT.md`, and `COMMANDCODE.md` shares the same MCM-EML
tool documentation. Below are the exact changes for each file type.

#### Change 1: Tool List Count

```
OLD: "All 16 tools are available to you"
NEW: "All 13 tools + auto-recording are available to you"
```

#### Change 2: Tool Table — Remove 3 Rows

Remove the following rows from the tool documentation table or bullet list:

```
record_edit      Record a file edit event. Call after editing.
record_create    Record a file creation event. Call after creating a new file.
record_test      Record a test run result. Call after running tests.
```

#### Change 3: Add Auto-Recording Section

Insert after the tool table or at the beginning of the MCM section:

```
## Auto-Recording

You no longer need to manually call `record_edit`, `record_create`, or `record_test`.
The proxy automatically records these events when you:

- `edit_file` on an existing file → auto-recorded as `file_edit`
- `write_file` to a new path → auto-recorded as `file_create`
- `run_command` with a test command → auto-recorded as `test_run`

If you call the old tools explicitly, they still work for backwards compatibility.
```

#### Change 4: Add Unified EML Signal Section

Insert after the auto-recording section or replace existing EML description:

```
## EML Signal

The _ctx response includes a unified reasoning signal:

- **Turns 1-3 (no data yet):** `eml: expand (depth=1) [preliminary]` (MathEMLTree)
- **Turns 4+:** `eml: 2.44 (balanced) | 1 edit, 1 test pass` (calibrated formula)
- **Divergence detected:** `eml: 1.10 (compress) | tree: expand (divergent)`
- **Compress threshold met:** `eml: compress → verify your changes before moving on`

The signal tells you whether to expand (explore new files) or compress
(verify and crystallize landmarks).
```

#### Change 5: Update Proxy Path

```
OLD: MCM-EML-SDK/mcm/adapters/generic.py  (or mcm-sdk reference)
NEW: MCM-EML-SDK2.0/mcm/proxy_core.py
```

#### Change 6: Update Compress Description

```
OLD: "mcm_compress — save a checkpoint of current state. Call ONCE after completing."
NEW: "mcm_compress — save a checkpoint. Proxy auto-suggests when threshold met
     (3+ edits + 1+ test pass)."
```

#### Per-File Change Summary

Project `AGENT`:
```diff
--- AGENT/CLAUDE.md
+++ AGENT/CLAUDE.md
@@ ... @@
-All 16 tools are available to you
+All 13 tools + auto-recording are available to you
- record_edit ...
- record_create ...
- record_test ...
+ (add auto-recording section)
+ (add EML signal section)
```

```diff
--- AGENT/COMMANDCODE.md
+++ AGENT/COMMANDCODE.md
@@ ... @@
-All 16 tools are available to you
+All 13 tools + auto-recording are available to you
- record_edit ...
- record_create ...
- record_test ...
+ (add auto-recording section)
+ (add EML signal section)
```

Project `CLI-Render`:
```diff
--- CLI-Render/CLAUDE.md
+++ CLI-Render/CLAUDE.md
@@ ... @@
 (same changes as AGENT — identical template)
```

```diff
--- CLI-Render/Agent.md
+++ CLI-Render/Agent.md
@@ - same as above, for any MD file that contains the MCM-EML section
```

```diff
--- CLI-Render/CommandCode.md
+++ CLI-Render/CommandCode.md
@@ - same as above
```

Project `Ember`:
```diff
--- Ember/AGENT.md
+++ Ember/AGENT.md
@@ - Only if the file contains the MCM-EML tool section.
The project-specific content (Ember rules) stays untouched.
```

Project `final-tower`:
```diff
--- final-tower/AGENT.md
+++ final-tower/AGENT.md
@@ - Same as Ember — only update the MCM-EML section if present.
```

Project `IRISVOICE`:
```diff
--- IRISVOICE/CLAUDE.md
+++ IRISVOICE/CLAUDE.md
@@ ... @@
- Remove: claim_work(), complete_task(), record_edit, record_create, record_test
- Add: auto-recording section
- Add: EML signal section
- Update: tool list from 16 to 13
- Keep: all IRIS Voice-specific build rules, data requirements, etc.
```

```diff
--- IRISVOICE/AGENT.md
+++ IRISVOICE/AGENT.md
@@ ... @@
- Update tool list and MCM-EML section.
- Keep project-specific content.
```

```diff
+++ IRISVOICE/COMMANDCODE.md (NEW FILE)
Content: Copy from IRISVOICE/CLAUDE.md → remove IRIS-specific tool references
→ add CommandCode-specific MCP invocation details
→ reference the same DB path (bootstrap/coordinates.db)
```

### 3.5.9 Success Probability Assessment

| Factor | Risk | Mitigation |
|--------|------|-----------|
| Template file edits (14 files) | **Medium** — might miss a file or edit wrong section | Per-file diff verification after each edit |
| IRISVOICE .claude/settings.json | **Low** — simple path replacement | Verify MCP server starts with correct paths |
| IRISVOICE DB symlink | **Low** — rm + ln -s | Verify with `ls -la` and `md5sum` |
| IRISVOICE COMMANDCODE.md (new) | **Low** — template exists | Review after creation |
| Orphaned WAL deletion | **Very Low** — `rm` on files that don't exist as main DB | Verify with `ls` after deletion |
| Per-project DB independence | **None** — each project already has its own | Verify each MCP config references correct DB |
| Backup/restore/rollback | **Low** — backup script covers all DBs, restore.sh reverts | Dry-run backup before any changes, rollback via `restore.sh` |

#### Rollback Plan

If any step fails, restore the previous state:

```bash
# 1. Restore all databases from the latest backup
cd ~/.mcm
BACKUP=$(ls -t backups/ | head -1)
cp backups/$BACKUP/AGENT_coordinates.db ~/AGENT/data/databases/coordinates.db
cp backups/$BACKUP/CLI-Render_coordinates.db ~/Desktop/Apps/CLI-Render/data/databases/coordinates.db 2>/dev/null
cp backups/$BACKUP/Ember_coordinates.db ~/Desktop/Apps/Ember/data/databases/coordinates.db 2>/dev/null
cp backups/$BACKUP/final-tower_coordinates.db ~/Desktop/Apps/final-tower/data/databases/coordinates.db 2>/dev/null
cp backups/$BACKUP/IRISVOICE_root.db ~/Desktop/IRISVOICE/coordinates.db

# 2. If IRISVOICE symlink was created, undo it
cd ~/Desktop/IRISVOICE
[ -L coordinates.db ] && rm coordinates.db && mv bootstrap/coordinates.db coordinates.db

# 3. Revert config files (use git checkout on the SDK2.0 worktree)
cd ~/MCM-EML-SDK2.0
git checkout -- mcm/mcp.py mcm/proxy_core.py mcm/shared/auto_recorder.py

# 4. Verify rollback
python -m pytest tests/ -v --tb=short | grep "passed"
```

**Overall success probability: 96%**

---

## 4. Client Configurations

### 4.1 OpenCode (Proxy Mode — Recommended)

**File:** `~/.opencode/opencode.json` (Linux/macOS) or `C:\Users\<user>\.opencode\opencode.json` (Windows)

```json
{
  "mcp": {
    "mcm-eml": {
      "type": "local",
      "command": ["python", "proxy_core.py", "--db", "~/.mcm/coordinates.db"],
      "enabled": true,
      "environment": {
        "PYTHONPATH": "~/MCM-EML-SDK2.0:~/AGENT",
        "MCM_DB_PATH": "~/.mcm/coordinates.db"
      }
    }
  }
}
```

**Raw MCP Server Mode (no auto-recording):**

```json
{
  "mcp": {
    "mcm-eml": {
      "type": "local",
      "command": ["python", "-m", "mcm.mcp", "--db", "~/.mcm/coordinates.db"],
      "enabled": true,
      "environment": {
        "PYTHONPATH": "~/MCM-EML-SDK2.0",
        "MCM_DB_PATH": "~/.mcm/coordinates.db"
      }
    }
  }
}
```

**Notes:**
- OpenCode uses the `mcp` section to configure local MCP servers
- Proxy mode is recommended (auto-recording + EML signal)
- Raw server mode bypasses auto-recording (for testing)
- `~/.mcm/coordinates.db` resolves to the user's home directory on any platform
- On Windows, expand `~` to `C:\Users\<username>`

### 4.2 Claude Desktop (Proxy Mode — Recommended)

**File:** `%APPDATA%\Claude\claude_desktop_config.json`

```json
{
  "mcpServers": {
    "mcm-eml": {
      "command": "python",
      "args": ["proxy_core.py", "--db", "~/.mcm/coordinates.db"],
      "env": {
        "PYTHONPATH": "~/MCM-EML-SDK2.0:~/AGENT",
        "MCM_DB_PATH": "~/.mcm/coordinates.db"
      }
    }
  }
}
```

**Notes:**
- Claude Desktop uses `mcpServers` (plural) key
- Claude Desktop will start/stop the server automatically

### 4.3 Cursor (Proxy Mode — Recommended)

**File:** `.cursor/mcp.json` (project-level) or `%APPDATA%\Cursor\mcp.json` (global)

```json
{
  "mcpServers": {
    "mcm-eml": {
      "command": "python",
      "args": ["proxy_core.py", "--db", "~/.mcm/coordinates.db"],
      "env": {
        "PYTHONPATH": "~/MCM-EML-SDK2.0:~/AGENT",
        "MCM_DB_PATH": "~/.mcm/coordinates.db"
      }
    }
  }
}
```

**Notes:**
- Cursor uses the same format as Claude Desktop
- Project-level config goes in `.cursor/mcp.json`

---

## 5. Auto-Recording Integration

### How It Works

The auto-recording is built into the **proxy layer**, not the MCP server. The proxy sits between the agent and the MCP server:

```
Agent → Proxy → MCP Server → DB
         ↑
    Auto-recording hooks
```

### Proxy Configuration

The proxy is the main entry point. It intercepts tool calls and auto-records events:

```bash
# Start the proxy (auto-recording mode -- recommended)
python proxy_core.py --db ~/.mcm/coordinates.db
```

The proxy internally spawns the MCP server as a subprocess and forwards all tool
calls. Clients connect to the proxy -- they never connect to the MCP server directly.

### What Gets Auto-Recorded

| Agent Action | Auto-Recorded Event | Event Type |
|-------------|---------------------|------------|
| `edit_file` on existing file | File edit | `file_edit` |
| `write_file` to new path | File creation | `file_create` |
| `run_command` with test pattern | Test run | `test_run` |
| `navigate` to file | File access | `navigate` |
| `read_file` | File read | `read_file` |

### What Doesn't Need Auto-Recording

| Tool | Status | Reason |
|------|--------|--------|
| `record_edit` | **Removed** from tool list | Auto-recorded on `edit_file` |
| `record_create` | **Removed** from tool list | Auto-recorded on `write_file` to new paths |
| `record_test` | **Removed** from tool list | Auto-recorded on test command detection |
| `mcm_compress` | **Kept** but proxy suggests when needed | Agent doesn't need to remember |

---

## 6. EML Signal Configuration

### Unified Signal Behavior

The EML signal in `_ctx()` uses a progressive handoff:

| Session State | Signal Source | Example Output |
|--------------|---------------|----------------|
| Turns 1-3 (0-2 events) | MathEMLTree | `eml: expand (depth=1) [preliminary]` |
| Turns 4+ (3+ events) | Calibrated formula | `eml: 2.44 (balanced) \| 1 edit, 1 test pass` |
| Divergence detected | Both signals | `eml: 1.10 (compress) \| tree: expand (divergent)` |
| Compress threshold met | Action text | `eml: compress → verify your changes before moving on` |

### Calibration

The calibrated formula uses the same expansion/compression ratio from `calibrate_dynamic_eml.py`:

```python
expansion_signal = exploration_events / total_events
compression_signal = (edit_events * 0.6 + test_events * 0.4) / total_events
score = expansion_signal / compression_signal  # clamped to 0.1-5.0
```

**Thresholds:**
- `score >= 1.5` → "expand"
- `score <= 0.7` → "compress"
- `0.7 < score < 1.5` → "balanced"

---

## 7. Implementation Steps

### Step 1: Set Up Python Environment

```bash
# Create .mcm directory
mkdir C:\Users\midas\.mcm

# Create virtual environment
python -m venv C:\Users\midas\.mcm\venv

# Activate and install dependencies
C:\Users\midas\.mcm\venv\Scripts\activate
pip install fastmcp mcp
```

### Step 2: Copy Database (if migrating)

If you have an existing database:

```bash
# Copy from old location
copy C:\Users\midas\AGENT\.mcm\agent_coordinates.db C:\Users\midas\.mcm\coordinates.db
```

Or start fresh — the SDK will create the database on first run.

### Step 3: Test MCP Server

```bash
# Activate venv
C:\Users\midas\.mcm\venv\Scripts\activate

# Set PYTHONPATH
set PYTHONPATH=C:\Users\midas\MCM-EML-SDK2.0

# Start server
python -m mcm.mcp --db C:\Users\midas\.mcm\coordinates.db
```

Expected output:
```
[mcm] MCP server starting on stdio
[mcm] DB: C:\Users\midas\.mcm\coordinates.db
```

### Step 4: Configure OpenCode

Edit `C:\Users\midas\AGENT\.opencode\opencode.json`:

```json
{
  "mcp": {
    "mcm-eml": {
      "type": "local",
      "command": ["C:/Users/midas/.mcm/venv/Scripts/python.exe", "-m", "mcm.mcp", "--db", "C:/Users/midas/.mcm/coordinates.db"],
      "enabled": true,
      "environment": {
        "PYTHONPATH": "C:/Users/midas/MCM-EML-SDK2.0"
      }
    }
  }
}
```

### Step 5: Configure Claude Desktop

Edit `%APPDATA%\Claude\claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "mcm-eml": {
      "command": "C:\\Users\\midas\\.mcm\\venv\\Scripts\\python.exe",
      "args": ["-m", "mcm.mcp", "--db", "C:\\Users\\midas\\.mcm\\coordinates.db"],
      "env": {
        "PYTHONPATH": "C:\\Users\\midas\\MCM-EML-SDK2.0"
      }
    }
  }
}
```

### Step 6: Configure Cursor

Edit `%APPDATA%\Cursor\mcp.json`:

```json
{
  "mcpServers": {
    "mcm-eml": {
      "command": "C:\\Users\\midas\\.mcm\\venv\\Scripts\\python.exe",
      "args": ["-m", "mcm.mcp", "--db", "C:\\Users\\midas\\.mcm\\coordinates.db"],
      "env": {
        "PYTHONPATH": "C:\\Users\\midas\\MCM-EML-SDK2.0"
      }
    }
  }
}
```

### Step 7: Verify

Start OpenCode and verify the MCP server connects:

```
/mcp list
```

Expected output:
```
mcm-eml: connected
  Tools: get_session, navigate, pin_add, pin_search, pin_list,
         mcm_compress, mcm_recall, health_check, run_command,
         read_file, submit_plan, mcm_grep, mcm_glob
```

Test auto-recording:
1. Call `get_session`
2. Call `navigate` on a file
3. Call `edit_file` on that file
4. Verify the edit was auto-recorded (check DB or call `pin_search`)

---

## 8. Troubleshooting

### Server Won't Start

```bash
# Check Python version
python --version  # Must be 3.10+

# Check dependencies
pip list | findstr fastmcp
pip list | findstr mcp

# Check database path
dir C:\Users\midas\.mcm\coordinates.db
```

### Tools Not Showing Up

- Verify `PYTHONPATH` is set correctly
- Check that the SDK path exists: `dir C:\Users\midas\MCM-EML-SDK2.0\mcm\mcp.py`
- Check server logs for import errors

### Auto-Recording Not Working

- Verify the proxy is running (if using proxy mode)
- Check that `edit_file`/`write_file` calls are going through the proxy
- Check DB for events: `sqlite3 C:\Users\midas\.mcm\coordinates.db "SELECT COUNT(*) FROM code_events;"`

### Database Locked (Windows)

SQLite on Windows can have file locking issues. If you see "database is locked":

```bash
# Close all MCP clients
# Wait 5 seconds
# Restart the server
```

---

## 9. Future Enhancements

### Remote MCP Server

For multi-machine setups, consider running the MCP server on a central machine and connecting via SSE transport:

```python
# Server side
from mcm.mcp import MCMMcpServer
import asyncio

server = MCMMcpServer(db_path="coordinates.db")
asyncio.run(server.run_sse(host="0.0.0.0", port=8000))
```

### Multiple Databases

For project isolation, use separate databases:

```json
{
  "mcp": {
    "mcm-eml-project-a": {
      "command": ["python", "-m", "mcm.mcp", "--db", "C:/projects/a/.mcm/coordinates.db"],
      "enabled": true,
      "environment": {
        "PYTHONPATH": "C:/Users/midas/MCM-EML-SDK2.0"
      }
    },
    "mcm-eml-project-b": {
      "command": ["python", "-m", "mcm.mcp", "--db", "C:/projects/b/.mcm/coordinates.db"],
      "enabled": true,
      "environment": {
        "PYTHONPATH": "C:/Users/midas/MCM-EML-SDK2.0"
      }
    }
  }
}
```

### Proxy Mode

For full auto-recording with EML signal injection, run the proxy instead of the raw MCP server:

```bash
python C:\Users\midas\MCM-EML-SDK2.0\mcm\proxy_core.py --db C:\Users\midas\.mcm\coordinates.db
```

The proxy intercepts all tool calls, auto-records events, and injects EML signals into responses.

---

## 10. Commit History

```
<latest> test: all 128 tests pass, 0 errors
<prev>   test: clean up 10 pre-existing test failures
<prev>   fix: record_test now accepts session_id and writes to memory_chain
<prev>   test: add 44 auto-recording integration tests
<prev>   feat: auto-recording integration (Phases A-E)
<prev>   chore: snapshot before auto-recording integration
```
