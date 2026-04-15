# MCM System Knowledge Summary

## 1. bootstrap/session_start.py — Main Entry Point
**Purpose:** Main entry point for IRIS Paired Read-Write System with Integrated NBL.

**Key Functions:**
- `run_kyudo()` — Executes health gate subprocess, handles timeouts and permission errors
- Supports CLI modes: `--compact` (short output), `--gate` (health check only), `--nbl` (NBL sequence), `--objective` (set task)
- Uses CoordinateStore from coordinates module, database at `data/databases/coordinates.db`

---

## 2. bootstrap/pin.py — PiN CRUD Operations
**Purpose:** PiN CLI for managing Primordial Information Nodes — knowledge anchors in the memory graph.

**Operations:**
- `--add` — Create nodes with types: decision, doc, image, url, file, fragment
- `--search` / `--list` — Query and view nodes (by type or all)
- `--link` — Create graph edges between nodes
- `--bridge` — Cross-project landmark bridging

Each node can have content, file-refs, image-refs, url-refs, tags, and permanent flag.

---

## 3. bootstrap/kyudo.py — Health Gate Logic
**Purpose:** KYUDO Health Gate — Quorum Sensing & Reorganization for IRIS Memory System.

**Checks:**
- `check_database_exists()` — Verifies database file exists and is readable
- `check_database_integrity()` — Runs PRAGMA integrity_check
- `check_required_tables()` — Validates 13-table schema architecture

**Logs:** Writes health check results to `data/kyudo.log` with timestamps. Used as pre-flight check before agent sessions begin.