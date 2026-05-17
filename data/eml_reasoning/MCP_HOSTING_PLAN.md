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

### Database Location

Platform-agnostic paths (referenced as `~/.mcm/` throughout this plan):

| Platform | Path |
|----------|------|
| Linux | `/home/<user>/.mcm/coordinates.db` |
| macOS | `/Users/<user>/.mcm/coordinates.db` |
| Windows | `C:\Users\<user>\.mcm\coordinates.db` |
| WSL | `/home/<user>/.mcm/coordinates.db` |

The database is shared by both the proxy and the MCP server. It is created
automatically on first use.

### Directory Structure

```
~/.mcm/
├── coordinates.db          # Shared SQLite database (auto-created)
├── venv/                   # Python virtual environment
│   ├── bin/                # Linux/macOS
│   └── Scripts/            # Windows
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
