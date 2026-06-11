"""
Bootstrap Coordinate Store
File: bootstrap/coordinates.py

Lightweight Mycelium implementation for the bootstrap phase.
Runs without the full backend. SQLite only. No encryption yet.
The agent calls this directly from terminal via update_coordinates.py.

When Tauri build works and the app is autonomous, coordinates.db
transfers to data/memory.db and the full Mycelium system takes over.
The schema is compatible — no migration needed.
"""

import sqlite3
import json
import time
import uuid
import os
import hashlib
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any, Tuple


# ── Constants ──────────────────────────────────────────────────────────────

_db_path = os.path.join(
    os.path.dirname(__file__), "..", "data", "databases", "coordinates.db"
)
_LOCAL_DB = os.path.join(
    os.path.dirname(__file__), "..", "data", "databases", "coordinates.db.local"
)


def _resolve_coordinates_db():
    """Resolve the active coordinates database path. Platform-agnostic.

    Priority:
    1. Try default _db_path (data/databases/coordinates.db)
    2. Try _LOCAL_DB fallback (data/databases/coordinates.db.local)
    3. Walk up from cwd to find project root (AGENT.md or bootstrap/),
       then check standard locations: data/databases/, bootstrap/, .commandcode/
    4. If multiple DBs found, pick latest by mtime
    5. Auto-create at {project_root}/data/databases/coordinates.db
    """
    # 1. Try default path (handles WSL junctions gracefully)
    try:
        import sqlite3

        if os.path.exists(_db_path):
            conn = sqlite3.connect(_db_path, timeout=5)
            conn.close()
            return os.path.abspath(_db_path)
    except (sqlite3.OperationalError, OSError):
        pass

    # 2. Try local fallback
    if os.path.exists(_LOCAL_DB):
        return _LOCAL_DB

    # 3. Walk up from cwd to find project root
    cwd = os.getcwd()
    home = os.path.expanduser("~")
    project_root = cwd
    current = cwd
    for _ in range(10):
        if os.path.isfile(os.path.join(current, "AGENT.md")) or os.path.isdir(
            os.path.join(current, "bootstrap")
        ):
            project_root = current
            break
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
    else:
        for candidate in [os.path.join(home, "AGENT"), os.path.join(home, "agent")]:
            if os.path.isfile(os.path.join(candidate, "AGENT.md")) or os.path.isdir(
                os.path.join(candidate, "bootstrap")
            ):
                project_root = candidate
                break

    # 4. Search standard locations, pick latest by mtime
    candidates = []
    for root in [project_root, cwd]:
        for subpath in [
            os.path.join("data", "databases", "coordinates.db"),
            os.path.join("bootstrap", "coordinates.db"),
            os.path.join(".commandcode", "coordinates.db"),
        ]:
            candidate = os.path.abspath(os.path.join(root, subpath))
            if os.path.isfile(candidate):
                candidates.append((os.path.getmtime(candidate), candidate))
    if candidates:
        candidates.sort(reverse=True)
        return candidates[0][1]

    # 5. Auto-create at project root
    db_dir = os.path.join(project_root, "data", "databases")
    os.makedirs(db_dir, exist_ok=True)
    db_path = os.path.join(db_dir, "coordinates.db")
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE IF NOT EXISTS _mcm_init (created_at TEXT)")
    conn.execute("INSERT OR IGNORE INTO _mcm_init VALUES (datetime('now'))")
    conn.commit()
    conn.close()
    return db_path


COORDINATES_DB = _resolve_coordinates_db()

# Signals directory — sub-agents write completion events here; orchestrator polls
SIGNALS_DIR = os.path.join(os.path.dirname(__file__), "signals")

# Landmark crystallization threshold — how many passing tests before permanent
LANDMARK_THRESHOLD = 3

# Gradient warning decay — sessions before a warning fades if not reinforced
GRADIENT_DECAY_SESSIONS = 10

# Contract formation — how many correction events before a contract forms
CONTRACT_MIN_EVIDENCE = 2

# Node activation threshold — when a file_node reaches this count it is
# crystallization-ready (matches CHART_ACTIVATION_THRESHOLD in the Mycelium spec)
CHART_ACTIVATION_THRESHOLD = 12

# Edge weight bounds for pheromone-trail compounding
EDGE_WEIGHT_MAX = 5.0
EDGE_WEIGHT_MIN = 0.1
EDGE_SUCCESS_FACTOR = 1.10  # weight multiplier on successful traversal
EDGE_FAILURE_FACTOR = 0.85  # weight multiplier on failed traversal

# Minimum score for a failure to be treated as a future-success signal
HIGH_POTENTIAL_FAILURE_THRESHOLD = 0.50

# Decay rates per coordinate space (fraction lost per day without reinforcement)
# Matches the Mycelium spec v1.6 — schema is transfer-compatible with data/memory.db
NODE_DECAY_RATES = {
    "topology": 0.005,  # stable — file relationships grow over months
    "conduct": 0.008,  # working habits evolve
    "style": 0.005,  # communication preferences are stable
    "landmark": 0.010,  # verified files — moderate decay
    "context": 0.025,  # fastest — stale project context misleads
    "toolpath": 0.020,  # 4× faster than profile — habits shift quickly
    "memory": 0.020,  # temporal chain — session memory fades
}

# All 7 coordinate spaces (Phase 6 — topology/memory/landmark)
# Schema is intentionally transfer-compatible: when the Tauri build is complete,
# bootstrap/coordinates.db moves to data/memory.db — no migration needed.
BOOTSTRAP_SPACES = [
    "topology",  # Space 1: file relationships and structure (was: domain)
    "conduct",  # Space 2: how the agent works (autonomy, style, depth)
    "style",  # Space 3: communication preference (verbosity, directness)
    "landmark",  # Space 4: verified files and permanent landmarks (was: chrono)
    "context",  # Space 5: active project and environment
    "toolpath",  # Space 6: behavioral tool habits (freq, success_rate)
    "memory",  # Space 7: temporal chain and session history (was: capability)
]


# ── Schema ─────────────────────────────────────────────────────────────────

SCHEMA = """
-- Thread-level memory chain: binds session events, file edits, tests into a linked timeline
-- Used by session_start to inject continuity ("you already did X in this thread")
CREATE TABLE IF NOT EXISTS memory_chain (
    entry_id      TEXT PRIMARY KEY,
    prev_ref      TEXT DEFAULT NULL,
    thread_id     TEXT NOT NULL,
    session_id    TEXT DEFAULT NULL,       -- FK → sessions.session_id (weak link for now)
    session_ts    REAL NOT NULL,
    coords_from   TEXT DEFAULT NULL,
    coords_to     TEXT DEFAULT NULL,
    nbl_outcome   TEXT DEFAULT NULL,
    result        TEXT NOT NULL,
    insight       TEXT DEFAULT NULL,
    landmark_id   TEXT DEFAULT NULL,
    overlap_count INTEGER DEFAULT 0,
    distilled     INTEGER DEFAULT 0,
    created_at    REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS landmarks (
    landmark_id     TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    description     TEXT NOT NULL,
    feature_path    TEXT NOT NULL,     -- file or module that was built
    test_command    TEXT NOT NULL,     -- command that verifies it works
    pass_count      INTEGER DEFAULT 0, -- times this test has passed
    is_permanent    INTEGER DEFAULT 0, -- 1 when pass_count >= LANDMARK_THRESHOLD
    session_number  INTEGER NOT NULL,
    created_at      REAL NOT NULL,
    last_verified   REAL
);

CREATE TABLE IF NOT EXISTS gradient_warnings (
    warning_id      TEXT PRIMARY KEY,
    space           TEXT NOT NULL,     -- which coordinate space this affects
    description     TEXT NOT NULL,     -- what the failure was
    approach        TEXT NOT NULL,     -- what approach was tried
    correction      TEXT,              -- what worked instead (if known)
    session_number  INTEGER NOT NULL,
    reinforced_at   REAL,              -- last time this warning fired
    decay_session   INTEGER,           -- session when this expires
    created_at      REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS contracts (
    contract_id     TEXT PRIMARY KEY,
    rule            TEXT NOT NULL,     -- "when X do Y"
    evidence_count  INTEGER DEFAULT 0,
    confidence      REAL DEFAULT 0.0,
    is_active       INTEGER DEFAULT 1,
    created_at      REAL NOT NULL,
    last_fired      REAL
);

CREATE TABLE IF NOT EXISTS sessions (
    session_id      TEXT PRIMARY KEY,
    session_number  INTEGER NOT NULL,
    objective       TEXT NOT NULL,
    tasks_completed TEXT NOT NULL,     -- JSON array
    landmarks_added TEXT NOT NULL,     -- JSON array of landmark_ids
    warnings_added  TEXT NOT NULL,     -- JSON array of warning_ids
    graph_maturity  TEXT NOT NULL,     -- "immature" | "developing" | "mature"
    domain_confidence REAL DEFAULT 0.0,
    toolpath_confidence REAL DEFAULT 0.0,
    started_at      REAL NOT NULL,
    ended_at        REAL
);

CREATE TABLE IF NOT EXISTS coordinate_path (
    space           TEXT PRIMARY KEY,
    coordinates     TEXT NOT NULL,     -- JSON array of floats
    confidence      REAL DEFAULT 0.0,
    last_updated    REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS work_items (
    item_id         TEXT PRIMARY KEY,
    gate            INTEGER NOT NULL,  -- 1, 2, 3, 4
    step            TEXT NOT NULL,     -- "1.1", "1.2" etc.
    description     TEXT NOT NULL,
    spec_file       TEXT NOT NULL,
    test_command    TEXT NOT NULL,
    status          TEXT DEFAULT 'available', -- available | claimed | complete
    claimed_by      TEXT,
    claimed_at      REAL,
    heartbeat_at    REAL,
    completed_at    REAL,
    result          TEXT,              -- success | failure
    landmark_name   TEXT,
    warning_description TEXT
);

CREATE INDEX IF NOT EXISTS idx_landmarks_permanent
    ON landmarks(is_permanent);
CREATE INDEX IF NOT EXISTS idx_warnings_space
    ON gradient_warnings(space);
CREATE INDEX IF NOT EXISTS idx_sessions_number
    ON sessions(session_number);
CREATE INDEX IF NOT EXISTS idx_work_items_status
    ON work_items(status, gate);


-- Every file change, test run, note made by any agent
-- score: signal quality 0.0–1.0; a failure scoring >=0.5 is a future-success candidate
CREATE TABLE IF NOT EXISTS code_events (
    event_id        TEXT PRIMARY KEY,
    session_number  INTEGER NOT NULL,
    session_id      TEXT DEFAULT NULL,       -- FK → sessions.session_id
    thread_id       TEXT DEFAULT NULL,       -- FK → memory_chain.thread_id
    agent_id        TEXT NOT NULL,
    event_type      TEXT NOT NULL,  -- 'file_edit' | 'file_create' | 'test_run' | 'git_commit' | 'note'
    file_path       TEXT,
    description     TEXT NOT NULL,
    outcome         TEXT,           -- 'pass' | 'fail' | 'partial' | null
    score           REAL DEFAULT NULL, -- signal quality 0.0-1.0 (NULL = unscored)
    detail          TEXT,           -- JSON blob: test output summary, diff stats, etc.
    landmark_id     TEXT,
    gate            INTEGER,
    created_at      REAL NOT NULL
);

-- Per-file knowledge node
-- activation_count: how many times meaningfully touched (toward CHART_ACTIVATION_THRESHOLD=12)
-- confidence: grows with successful events, decays without reinforcement
-- z_trajectory: slope of confidence over recent events (+ = ACQUIRING, - = EVOLVING, ~0 = CORE/ORBIT)
--   This is the Z-axis from the Topology spec — direction of travel, not just position.
--   Combined with confidence (X-axis proxy) and edge weight to neighbors (Y-axis proxy),
--   this gives a 3D position in the codebase topology space.
CREATE TABLE IF NOT EXISTS file_nodes (
    file_id          TEXT PRIMARY KEY,
    file_path        TEXT UNIQUE NOT NULL,
    purpose          TEXT,
    language         TEXT,
    edit_count       INTEGER DEFAULT 0,
    activation_count INTEGER DEFAULT 0,   -- toward CHART_ACTIVATION_THRESHOLD
    confidence       REAL DEFAULT 0.10,   -- 0.0-1.0, decays without reinforcement
    z_trajectory     REAL DEFAULT 0.0,    -- trajectory: +converging / -diverging / ~0 stable
    decay_rate       REAL DEFAULT 0.005,  -- fraction lost per day (matches spec)
    last_agent       TEXT,
    last_edited      REAL,
    owning_landmark  TEXT,
    test_files       TEXT DEFAULT '[]',
    created_at       REAL NOT NULL
);

-- Per-test knowledge node
CREATE TABLE IF NOT EXISTS test_nodes (
    test_id         TEXT PRIMARY KEY,
    test_file       TEXT NOT NULL,
    test_name       TEXT,
    total_runs      INTEGER DEFAULT 0,
    pass_count      INTEGER DEFAULT 0,
    fail_count      INTEGER DEFAULT 0,
    last_run        REAL,
    last_outcome    TEXT,
    covers_files    TEXT DEFAULT '[]',
    landmark_id     TEXT,
    created_at      REAL NOT NULL
);

-- Graph edges between any node types
-- weight compounds on successful traversal (pheromone trail), decays on failure
-- compound_count: total times this edge has been scored (strength of the trail)
CREATE TABLE IF NOT EXISTS graph_edges (
    edge_id         TEXT PRIMARY KEY,
    source_type     TEXT NOT NULL,
    source_id       TEXT NOT NULL,
    target_type     TEXT NOT NULL,
    target_id       TEXT NOT NULL,
    relationship    TEXT NOT NULL,  -- 'tests'|'implements'|'caused_by'|'fixed_by'|'requires'
    weight          REAL DEFAULT 1.0,
    compound_count  INTEGER DEFAULT 0,  -- traversal count for pheromone strength
    decay_rate      REAL DEFAULT 0.020, -- fraction lost per day without reinforcement
    last_scored     REAL,               -- timestamp of last weight change
    created_at      REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_code_events_file ON code_events(file_path);
CREATE INDEX IF NOT EXISTS idx_code_events_agent ON code_events(agent_id);
CREATE INDEX IF NOT EXISTS idx_code_events_type ON code_events(event_type);
CREATE INDEX IF NOT EXISTS idx_file_nodes_path ON file_nodes(file_path);
CREATE INDEX IF NOT EXISTS idx_test_nodes_file ON test_nodes(test_file);
CREATE INDEX IF NOT EXISTS idx_graph_edges_source ON graph_edges(source_type, source_id);
CREATE INDEX IF NOT EXISTS idx_graph_edges_target ON graph_edges(target_type, target_id);

-- ── Federation & PiN layer ────────────────────────────────────────────────────
-- PiN = Primordial Information Node
-- Any meaningful unit of knowledge anchored to this project's memory:
-- files, folders, docs, images, designs, decisions, URLs, code fragments.
-- PiNs are the attachment points of memory across projects and instances.

-- Unique identity per installation (one row, auto-created on first init)
CREATE TABLE IF NOT EXISTS instance_registry (
    instance_id  TEXT PRIMARY KEY,   -- UUID v4
    name         TEXT,               -- e.g. "midas-desktop"
    owner        TEXT,
    created_at   REAL NOT NULL,
    last_seen    REAL NOT NULL,
    version      TEXT DEFAULT '1.0'
);

-- Multi-project tracking in one DB (each project gets a UUID)
CREATE TABLE IF NOT EXISTS project_registry (
    project_id   TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    path         TEXT,
    description  TEXT,
    tags         TEXT DEFAULT '[]',  -- JSON array
    created_at   REAL NOT NULL,
    last_active  REAL NOT NULL
);

-- PiN nodes: any knowledge artifact linked to this project's memory graph
-- pin_type hints at what kind of artifact this is (helps queries/rendering)
-- ref_status: 'alive' (all refs valid), 'degraded' (some refs missing), 'dead' (all refs missing)
-- last_validated: timestamp of last ref liveness check
CREATE TABLE IF NOT EXISTS pins (
    pin_id       TEXT PRIMARY KEY,
    title        TEXT NOT NULL,
    pin_type     TEXT DEFAULT 'note',  -- 'note'|'file'|'folder'|'image'|'doc'|'url'|'decision'|'fragment'
    content      TEXT,                 -- markdown body, description, or raw text
    content_format TEXT DEFAULT 'brief', -- 'brief' (one-liner) or 'rich' (structured markdown)
    tags         TEXT DEFAULT '[]',    -- JSON array
    file_refs    TEXT DEFAULT '[]',    -- JSON array of file/folder paths
    image_refs   TEXT DEFAULT '[]',    -- JSON array of image paths/URLs
    url_refs     TEXT DEFAULT '[]',    -- JSON array of external URLs
    project_id   TEXT,                 -- FK → project_registry (nullable = global)
    origin_id    TEXT,                 -- instance_id that created this PiN
    session_id   TEXT DEFAULT NULL,    -- FK → sessions.session_id
    thread_id    TEXT DEFAULT NULL,    -- FK → memory_chain.thread_id
    created_at   REAL NOT NULL,
    updated_at   REAL NOT NULL,
    is_permanent INTEGER DEFAULT 0,    -- 1 = never decays, survives across sessions
    ref_status   TEXT DEFAULT 'alive', -- 'alive'|'degraded'|'dead' — liveness of file_refs
    last_validated REAL               -- timestamp of last ref liveness check
);

-- Typed edges connecting PiNs to any graph node (file, landmark, other pin)
CREATE TABLE IF NOT EXISTS pin_links (
    link_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    source_type  TEXT NOT NULL,   -- 'pin' | 'file' | 'landmark'
    source_id    TEXT NOT NULL,
    target_type  TEXT NOT NULL,
    target_id    TEXT NOT NULL,
    relationship TEXT NOT NULL,   -- 'documents'|'references'|'implements'|'depends_on'|'contains'|'related_to'
    weight       REAL DEFAULT 1.0,
    created_at   REAL NOT NULL
);

-- Cross-project landmark bridging
-- Maps a local landmark to an equivalent landmark in another project/instance.
-- Allows to bootstrap faster on new projects by recognising familiar patterns.
CREATE TABLE IF NOT EXISTS landmark_bridges (
    bridge_id              TEXT PRIMARY KEY,
    local_landmark_id      TEXT NOT NULL,    -- FK → landmarks.landmark_id
    remote_project_id      TEXT,             -- FK → project_registry
    remote_instance_id     TEXT,             -- the origin instance
    remote_landmark_name   TEXT NOT NULL,    -- name/task_class in the remote project
    remote_landmark_id     TEXT,             -- optional direct ID if known
    confidence             REAL DEFAULT 1.0, -- how certain this equivalence is
    bridge_type            TEXT DEFAULT 'equivalent',  -- 'equivalent'|'similar'|'inverse'
    notes                  TEXT,
    created_at             REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_pins_project         ON pins(project_id);
CREATE INDEX IF NOT EXISTS idx_pins_origin          ON pins(origin_id);
CREATE INDEX IF NOT EXISTS idx_pins_type            ON pins(pin_type);
CREATE INDEX IF NOT EXISTS idx_pin_links_source     ON pin_links(source_type, source_id);
CREATE INDEX IF NOT EXISTS idx_pin_links_target     ON pin_links(target_type, target_id);
CREATE INDEX IF NOT EXISTS idx_bridges_local        ON landmark_bridges(local_landmark_id);
CREATE INDEX IF NOT EXISTS idx_bridges_remote_inst  ON landmark_bridges(remote_instance_id);

-- ── Folders ──────────────────────────────────────────────────────────────
-- Organic folder tree. Auto-populated when file_nodes are created.
-- Provides directory structure for pin search and project navigation.
CREATE TABLE IF NOT EXISTS folders (
    folder_id    TEXT PRIMARY KEY,
    path         TEXT UNIQUE NOT NULL,
    parent_id    TEXT,
    depth        INTEGER DEFAULT 0,
    file_count   INTEGER DEFAULT 0,
    pin_count    INTEGER DEFAULT 0,
    confidence   REAL DEFAULT 0.0,
    last_active  REAL NOT NULL,
    created_at   REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_folders_parent ON folders(parent_id);
CREATE INDEX IF NOT EXISTS idx_folders_path ON folders(path);

-- ── Checkpoints ──────────────────────────────────────────────────────────
-- mcm_compress v2: one checkpoint per session, overwrites previous.
-- No PiN spam — checkpoints are separate from the knowledge graph.
-- When OpenCode compacts context, the session.compacting hook loads
-- the checkpoint and injects it as dense state that survives compaction.
CREATE TABLE IF NOT EXISTS checkpoints (
    session_id      TEXT PRIMARY KEY,  -- one checkpoint per session
    nbl             TEXT NOT NULL,      -- NBL string (30 numbers)
    active_task     TEXT,               -- what the agent was working on
    active_files    TEXT DEFAULT '[]',  -- JSON array of file paths being edited
    unverified_edits TEXT DEFAULT '[]', -- JSON array of files with unverified edits
    warnings        TEXT DEFAULT '[]',  -- JSON array of active warning descriptions
    created_at      REAL NOT NULL,
    updated_at      REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_checkpoints_session ON checkpoints(session_id);

-- ── Experiment Tracking ───────────────────────────────────────────────────
-- Stores experiment runs for A/B testing and performance analysis
CREATE TABLE IF NOT EXISTS experiment_runs (
    run_id          TEXT PRIMARY KEY,
    task_id         TEXT NOT NULL,
    task_name       TEXT NOT NULL,
    config_name     TEXT NOT NULL,     -- 'prescriptive', 'eml', etc.
    model           TEXT NOT NULL,
    completed       INTEGER DEFAULT 0, -- 1 = completed
    turns           INTEGER DEFAULT 0,
    input_tokens    INTEGER DEFAULT 0,
    output_tokens   INTEGER DEFAULT 0,
    reasoning_tokens INTEGER DEFAULT 0,
    navigate_rate   REAL DEFAULT 0.0,
    verify_rate     REAL DEFAULT 0.0,
    tool_calls      TEXT DEFAULT '[]', -- JSON array of tool call history
    eml_tree        TEXT,              -- JSON EML tree representation
    error_message   TEXT,
    session_id      TEXT,
    created_at      REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_experiment_runs_task ON experiment_runs(task_id, config_name);
CREATE INDEX IF NOT EXISTS idx_experiment_runs_completed ON experiment_runs(completed, config_name);

-- ── Dynamic Leaf Types ────────────────────────────────────────────────────
-- Stores agent-invented and auto-recovery leaf node types for EML trees
CREATE TABLE IF NOT EXISTS leaf_types (
    name            TEXT PRIMARY KEY,
    required_fields TEXT NOT NULL,     -- JSON array
    category        TEXT NOT NULL,     -- 'think'|'act'|'reflect'|'recover'|'meta'
    description     TEXT NOT NULL,
    usage_count     INTEGER DEFAULT 0,
    success_rate    REAL DEFAULT 0.0,
    created_at      REAL NOT NULL,
    evolved_from    TEXT               -- description of what triggered creation
);
CREATE INDEX IF NOT EXISTS idx_leaf_types_category ON leaf_types(category);
CREATE INDEX IF NOT EXISTS idx_leaf_types_success ON leaf_types(success_rate DESC);
"""


# ── Stable ID helpers ──────────────────────────────────────────────────────


def _file_id(file_path: str) -> str:
    """
    Deterministic file node ID from path.
    Uses SHA256 so the same path always produces the same ID across processes.
    Python's hash() is randomized per-process — never use it for stored IDs.
    """
    digest = hashlib.sha256(file_path.encode()).hexdigest()[:16]
    return f"fn_{digest}"


def _test_id(test_file: str, test_name: Optional[str] = None) -> str:
    """Deterministic test node ID."""
    key = test_file + (test_name or "")
    digest = hashlib.sha256(key.encode()).hexdigest()[:16]
    return f"tn_{digest}"


def _folder_id(path: str) -> str:
    """Deterministic folder ID from path."""
    digest = hashlib.sha256(path.encode()).hexdigest()[:16]
    return f"fd_{digest}"


def _edge_id(source_id: str, target_id: str) -> str:
    """Deterministic edge ID from source+target pair."""
    key = source_id + "|" + target_id
    digest = hashlib.sha256(key.encode()).hexdigest()[:16]
    return f"ge_{digest}"


# ── Core Store ─────────────────────────────────────────────────────────────


class CoordinateStore:
    """
    Bootstrap coordinate store. All the agent needs to track its
    own progress and crystallize knowledge across sessions.

    Usage:
        store = CoordinateStore()
        store.add_landmark("coordinate_store", "Built the coordinate store",
                          "bootstrap/coordinates.py",
                          "python bootstrap/coordinates.py --test")
        store.record_session(session_number=1, tasks=["build coordinate store"],
                            landmarks=["coordinate_store"])
        store.generate_system_prompt_state()
    """

    def __init__(self, db_path: str = COORDINATES_DB):
        self.db_path = db_path
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        self._init_db()

    def _init_db(self):
        conn = self._conn()
        try:
            # Fast path: if DB is already initialized, skip exclusive-lock PRAGMAs
            is_initialized = False
            try:
                conn.execute("SELECT 1 FROM landmarks LIMIT 1")
                is_initialized = True
            except sqlite3.OperationalError:
                pass  # Table missing — first init

            # Migrate existing databases — add new columns if they don't exist yet.
            # SQLite does not support IF NOT EXISTS for ALTER TABLE, so we use try/except.
            migrations = [
                "ALTER TABLE code_events ADD COLUMN score REAL DEFAULT NULL",
                "ALTER TABLE file_nodes ADD COLUMN activation_count INTEGER DEFAULT 0",
                "ALTER TABLE file_nodes ADD COLUMN confidence REAL DEFAULT 0.10",
                "ALTER TABLE file_nodes ADD COLUMN z_trajectory REAL DEFAULT 0.0",
                "ALTER TABLE file_nodes ADD COLUMN decay_rate REAL DEFAULT 0.005",
                "ALTER TABLE graph_edges ADD COLUMN compound_count INTEGER DEFAULT 0",
                "ALTER TABLE graph_edges ADD COLUMN decay_rate REAL DEFAULT 0.020",
                "ALTER TABLE graph_edges ADD COLUMN last_scored REAL",
                # Federation provenance columns — track which instance/project owns a node
                "ALTER TABLE file_nodes ADD COLUMN origin_id TEXT DEFAULT NULL",
                "ALTER TABLE file_nodes ADD COLUMN project_id TEXT DEFAULT NULL",
                "ALTER TABLE landmarks ADD COLUMN origin_id TEXT DEFAULT NULL",
                "ALTER TABLE landmarks ADD COLUMN project_id TEXT DEFAULT NULL",
                # PiN liveness validation — track whether file_refs still exist
                "ALTER TABLE pins ADD COLUMN ref_status TEXT DEFAULT 'alive'",
                "ALTER TABLE pins ADD COLUMN last_validated REAL",
                # PiN content format — brief (one-liner) vs rich (structured markdown)
                "ALTER TABLE pins ADD COLUMN content_format TEXT DEFAULT 'brief'",
                # Session/thread binding — strengthen memory_chain, code_events, pins cross-references
                "ALTER TABLE memory_chain ADD COLUMN session_id TEXT DEFAULT NULL",
                "ALTER TABLE code_events ADD COLUMN session_id TEXT DEFAULT NULL",
                "ALTER TABLE code_events ADD COLUMN thread_id TEXT DEFAULT NULL",
                "ALTER TABLE pins ADD COLUMN session_id TEXT DEFAULT NULL",
                "ALTER TABLE pins ADD COLUMN thread_id TEXT DEFAULT NULL",
                # Indexes for new FK columns (safe because migrations run after ALTER TABLE)
                "CREATE INDEX IF NOT EXISTS idx_memory_chain_thread ON memory_chain(thread_id, session_ts DESC)",
                "CREATE INDEX IF NOT EXISTS idx_memory_chain_session ON memory_chain(session_id)",
                "CREATE INDEX IF NOT EXISTS idx_code_events_session ON code_events(session_id)",
                "CREATE INDEX IF NOT EXISTS idx_code_events_thread ON code_events(thread_id)",
                "CREATE INDEX IF NOT EXISTS idx_pins_session ON pins(session_id)",
                "CREATE INDEX IF NOT EXISTS idx_pins_thread ON pins(thread_id)",
                # Experiment tracking and dynamic leaf types (EML harness v3)
                "CREATE TABLE IF NOT EXISTS experiment_runs (run_id TEXT PRIMARY KEY, task_id TEXT NOT NULL, task_name TEXT NOT NULL, config_name TEXT NOT NULL, model TEXT NOT NULL, completed INTEGER DEFAULT 0, turns INTEGER DEFAULT 0, input_tokens INTEGER DEFAULT 0, output_tokens INTEGER DEFAULT 0, reasoning_tokens INTEGER DEFAULT 0, navigate_rate REAL DEFAULT 0.0, verify_rate REAL DEFAULT 0.0, tool_calls TEXT DEFAULT '[]', eml_tree TEXT, error_message TEXT, session_id TEXT, created_at REAL NOT NULL)",
                "CREATE INDEX IF NOT EXISTS idx_experiment_runs_task ON experiment_runs(task_id, config_name)",
                "CREATE INDEX IF NOT EXISTS idx_experiment_runs_completed ON experiment_runs(completed, config_name)",
                "CREATE TABLE IF NOT EXISTS leaf_types (name TEXT PRIMARY KEY, required_fields TEXT NOT NULL, category TEXT NOT NULL, description TEXT NOT NULL, usage_count INTEGER DEFAULT 0, success_rate REAL DEFAULT 0.0, created_at REAL NOT NULL, evolved_from TEXT)",
                "CREATE INDEX IF NOT EXISTS idx_leaf_types_category ON leaf_types(category)",
                "CREATE INDEX IF NOT EXISTS idx_leaf_types_success ON leaf_types(success_rate DESC)",
                # Phase5 compatibility: content column for MCP server chain entries
                "ALTER TABLE memory_chain ADD COLUMN content TEXT DEFAULT NULL",
            ]

            if is_initialized:
                for stmt in migrations:
                    try:
                        conn.execute(stmt)
                    except Exception:
                        pass  # column/index already exists
                # Backfill: ensure insight is never NULL when content exists
                conn.execute(
                    "UPDATE memory_chain SET insight = content "
                    "WHERE insight IS NULL AND content IS NOT NULL"
                )
                # Triggers: auto-populate insight from content on direct table writes
                conn.executescript("""
                    CREATE TRIGGER IF NOT EXISTS trg_memchain_insight_insert
                    AFTER INSERT ON memory_chain
                    FOR EACH ROW
                    WHEN NEW.insight IS NULL AND NEW.content IS NOT NULL
                    BEGIN
                        UPDATE memory_chain SET insight = NEW.content WHERE entry_id = NEW.entry_id;
                    END;

                    CREATE TRIGGER IF NOT EXISTS trg_memchain_insight_update
                    AFTER UPDATE ON memory_chain
                    FOR EACH ROW
                    WHEN NEW.insight IS NULL AND NEW.content IS NOT NULL
                    BEGIN
                        UPDATE memory_chain SET insight = NEW.content WHERE entry_id = NEW.entry_id;
                    END;
                """)
                # Try switching journal mode if needed, but don't block on lock contention
                try:
                    current = conn.execute("PRAGMA journal_mode").fetchone()[0].lower()
                    if current != "delete":
                        conn.execute("PRAGMA journal_mode=DELETE")
                except sqlite3.OperationalError:
                    pass  # Another process has the DB open; will retry next init
                conn.commit()
                return

            # First-time initialization: set journal mode for WSL stability (WAL causes corruption on 9P filesystem)
            conn.execute("PRAGMA journal_mode=DELETE")
            conn.execute("PRAGMA synchronous=NORMAL")
            conn.executescript(SCHEMA)
            for stmt in migrations:
                try:
                    conn.execute(stmt)
                except Exception:
                    pass  # column already exists
            # Triggers: auto-populate insight from content on direct table writes
            conn.executescript("""
                CREATE TRIGGER IF NOT EXISTS trg_memchain_insight_insert
                AFTER INSERT ON memory_chain
                FOR EACH ROW
                WHEN NEW.insight IS NULL AND NEW.content IS NOT NULL
                BEGIN
                    UPDATE memory_chain SET insight = NEW.content WHERE entry_id = NEW.entry_id;
                END;

                CREATE TRIGGER IF NOT EXISTS trg_memchain_insight_update
                AFTER UPDATE ON memory_chain
                FOR EACH ROW
                WHEN NEW.insight IS NULL AND NEW.content IS NOT NULL
                BEGIN
                    UPDATE memory_chain SET insight = NEW.content WHERE entry_id = NEW.entry_id;
                END;
            """)
            # Auto-create instance identity on first init
            self._ensure_instance_identity(conn)
            # Phase 6 space migration for existing DBs
            SPACE_MIGRATION = {
                "domain": "topology",
                "chrono": "memory",
                "capability": "landmark",
            }
            for old_space, new_space in SPACE_MIGRATION.items():
                conn.execute(
                    "UPDATE coordinate_path SET space = ? WHERE space = ?",
                    (new_space, old_space),
                )
            # Seed all 7 coordinate spaces if not present
            for space in BOOTSTRAP_SPACES:
                conn.execute(
                    "INSERT OR IGNORE INTO coordinate_path "
                    "(space, coordinates, confidence, last_updated) "
                    "VALUES (?, ?, ?, ?)",
                    (space, json.dumps([0.1, 0.1, 0.1]), 0.1, time.time()),
                )
            conn.commit()
        finally:
            conn.close()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _ensure_instance_identity(self, conn: sqlite3.Connection):
        """Create the local instance identity row if it doesn't exist yet."""
        row = conn.execute(
            "SELECT instance_id FROM instance_registry LIMIT 1"
        ).fetchone()
        if not row:
            instance_id = str(uuid.uuid4())
            import socket

            hostname = socket.gethostname()
            conn.execute(
                "INSERT INTO instance_registry "
                "(instance_id, name, owner, created_at, last_seen, version) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (instance_id, hostname, None, time.time(), time.time(), "1.0"),
            )
        else:
            # Update last_seen on every init
            conn.execute("UPDATE instance_registry SET last_seen = ?", (time.time(),))

    def get_instance_id(self) -> str:
        """Return the local instance UUID (created on first init)."""
        with self._conn() as conn:
            row = conn.execute(
                "SELECT instance_id FROM instance_registry LIMIT 1"
            ).fetchone()
            return row["instance_id"] if row else ""

    # ── Project Registry ─────────────────────────────────────────────────

    def ensure_project(
        self, name: str, path: str = "", description: str = "", tags: list = None
    ) -> str:
        """
        Return project_id for a named project, creating it if absent.
        Idempotent — safe to call on every session start.
        """
        with self._conn() as conn:
            row = conn.execute(
                "SELECT project_id FROM project_registry WHERE name = ?", (name,)
            ).fetchone()
            if row:
                conn.execute(
                    "UPDATE project_registry SET last_active = ? WHERE name = ?",
                    (time.time(), name),
                )
                return row["project_id"]
            project_id = str(uuid.uuid4())
            conn.execute(
                "INSERT INTO project_registry "
                "(project_id, name, path, description, tags, created_at, last_active) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    project_id,
                    name,
                    path,
                    description,
                    json.dumps(tags or []),
                    time.time(),
                    time.time(),
                ),
            )
            return project_id

    def get_projects(self) -> list:
        """Return all registered projects."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM project_registry ORDER BY last_active DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    # ── PiNs (Primordial Information Nodes) ──────────────────────────────
    # Any knowledge artifact anchored to this project's memory graph:
    # files, folders, docs, images, designs, decisions, URLs, fragments.

    def add_pin(
        self,
        title: str,
        pin_type: str = "note",
        content: str = "",
        content_format: str = "brief",
        tags: list = None,
        file_refs: list = None,
        image_refs: list = None,
        url_refs: list = None,
        project_id: str = None,
        is_permanent: bool = False,
        thread_id: str = None,
        session_id: str = None,
    ) -> str:
        """
        Anchor a Primordial Information Node into the graph and return its pin_id.
        Automatically stamps origin_id from the local instance registry.

        pin_type: 'note'|'file'|'folder'|'image'|'doc'|'url'|'decision'|'fragment'
        content_format: 'brief' (one-liner, default) or 'rich' (structured markdown with sections)
        """
        pin_id = f"pin_{uuid.uuid4().hex[:12]}"
        origin_id = self.get_instance_id()
        now = time.time()
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO pins "
                "(pin_id, title, pin_type, content, content_format, tags, file_refs, image_refs, url_refs, "
                " project_id, origin_id, session_id, thread_id, created_at, updated_at, is_permanent) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    pin_id,
                    title,
                    pin_type,
                    content,
                    content_format,
                    json.dumps(tags or []),
                    json.dumps(file_refs or []),
                    json.dumps(image_refs or []),
                    json.dumps(url_refs or []),
                    project_id,
                    origin_id,
                    session_id,
                    thread_id,
                    now,
                    now,
                    1 if is_permanent else 0,
                ),
            )
        # Record in memory chain for thread/session continuity
        if thread_id:
            try:
                self.chain_append(
                    thread_id=thread_id,
                    result="pin_created",
                    insight=f"pin:{pin_id} {title}"[:200],
                    session_id=session_id,
                )
            except Exception:
                pass
        return pin_id

    def get_pins(
        self,
        project_id: str = None,
        pin_type: str = None,
        permanent_only: bool = False,
        limit: int = 50,
        validate: bool = True,
    ) -> list:
        """Return PiNs, optionally filtered by project, type, or permanence.

        When validate=True (default), auto-validates file_refs for existence
        and updates ref_status: 'alive' (all refs exist), 'degraded' (some missing),
        'dead' (all file refs missing). Only checks file_refs that haven't been
        validated in the last 24 hours.
        """
        with self._conn() as conn:
            clauses, params = [], []
            if project_id:
                clauses.append("project_id = ?")
                params.append(project_id)
            if pin_type:
                clauses.append("pin_type = ?")
                params.append(pin_type)
            if permanent_only:
                clauses.append("is_permanent = 1")
            where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
            rows = conn.execute(
                f"SELECT * FROM pins {where} ORDER BY updated_at DESC LIMIT ?",
                params + [limit],
            ).fetchall()
            result = []
            for r in rows:
                d = dict(r)
                for field in ("tags", "file_refs", "image_refs", "url_refs"):
                    try:
                        d[field] = json.loads(d[field] or "[]")
                    except Exception:
                        d[field] = []
                result.append(d)

        # Auto-validate file_refs liveness if requested
        if validate:
            self._validate_pin_refs_batch(result)

        return result

    def search_pins(self, query: str, limit: int = 20, validate: bool = True) -> list:
        """Coordinate-aware PiN search: stages 1-3 gather context that enhances stage 4.

        Progression:
          1. Gather recent activity files from code_events
          2. Gather file/topic context from memory chain insights
          3. Gather file_nodes matching the query
          4. Enhanced broad search using ALL gathered context as extra LIKE terms

        The agent's NBL trail (recent events, chain, file nodes) naturally enriches
        the search — if you've been working on bootstrap.ts, searching "fix" will
        also find PiNs referencing bootstrap.ts because stage 1-3 added it as context.

        When validate=True (default), auto-validates file_refs for existence.
        """
        # Escape SQL LIKE special chars in query
        safe_query = query.replace("%", "\\%").replace("_", "\\_")

        # ── Stages 1-3: Gather coordinate context ──
        context_files = set()  # File paths from coordinate data
        context_topics = set()  # Topic keywords from chain insights

        # Stage 1: Recent activity — files from recent code_events
        try:
            events = self.get_recent_events(limit=20)
            for ev in events:
                fp = ev.get("file_path")
                if fp:
                    context_files.add(fp)
        except Exception:
            pass

        # Stage 2: Memory chain — extract files and topics from chain insights
        try:
            threads = self.get_recent_threads(limit=3)
            for thread_id in threads:
                entries = self.chain_walk(thread_id, limit=10)
                for entry in entries:
                    insight = entry.get("insight", "")
                    if not insight:
                        continue
                    # Extract file paths from insights like "edit_completed:/path/to/file"
                    for part in insight.replace(":", " ").split():
                        if "/" in part and "." in part:
                            context_files.add(part.strip())
                        elif len(part.strip()) > 3:
                            context_topics.add(part.strip().lower())
        except Exception:
            pass

        # Stage 3: File-ref correlation — file_nodes matching the query
        try:
            with self._conn() as conn:
                q = f"%{safe_query}%"
                matching_files = conn.execute(
                    "SELECT file_path FROM file_nodes WHERE file_path LIKE ? ORDER BY edit_count DESC LIMIT 10",
                    (q,),
                ).fetchall()
                for row in matching_files:
                    context_files.add(row["file_path"])
        except Exception:
            pass

        # ── Stage 4: Enhanced broad search using gathered context ──
        # Build LIKE terms from: original query + context files + context topics
        # This is a single query, not N+1 — all context enriches one search.
        # Tokenize query into words for independent matching
        # "session gate fix" → ["session gate fix", "session", "gate", "fix"]
        # Full query keeps highest priority; words catch partial/formatted variants
        words = [w for w in safe_query.split() if len(w) > 1]
        search_terms = [safe_query] + words
        for fp in list(context_files)[:5]:  # Top 5 recent files
            # Use just the filename (not full path) as a search term
            basename = fp.rsplit("/", 1)[-1] if "/" in fp else fp
            if basename and len(basename) > 2:
                search_terms.append(basename.replace("%", "\\%").replace("_", "\\_"))
        for topic in list(context_topics)[:5]:  # Top 5 chain topics
            if topic and len(topic) > 2:
                search_terms.append(topic.replace("%", "\\%").replace("_", "\\_"))

        # Build WHERE clause: match query OR any context term
        # Each term is checked against title, content, tags, file_refs
        conditions = []
        params = []
        for term in search_terms:
            like = f"%{term}%"
            conditions.append(
                "(title LIKE ? ESCAPE '\\' OR content LIKE ? ESCAPE '\\' OR tags LIKE ? ESCAPE '\\' OR file_refs LIKE ? ESCAPE '\\')"
            )
            params.extend([like, like, like, like])

        where_clause = " OR ".join(conditions)

        with self._conn() as conn:
            rows = conn.execute(
                f"SELECT * FROM pins WHERE {where_clause} ORDER BY updated_at DESC",
                params,
            ).fetchall()

            result = []
            for r in rows:
                d = dict(r)
                for field in ("tags", "file_refs", "image_refs", "url_refs"):
                    try:
                        d[field] = json.loads(d[field] or "[]")
                    except Exception:
                        d[field] = []
                # Score: direct query match = highest, context match = lower
                d["_search_score"] = self._score_pin(d, safe_query, context_files)
                result.append(d)

        # Sort by score descending
        result.sort(key=lambda p: p.get("_search_score", 0), reverse=True)
        result = result[:limit]

        # Remove internal scoring field before returning
        for p in result:
            p.pop("_search_score", None)

        # Auto-validate file_refs liveness if requested
        if validate:
            self._validate_pin_refs_batch(result)

        return result

    def _score_pin(self, pin: dict, query: str, context_files: set) -> float:
        """Score a PiN result: direct query match is highest, context match is lower.

        Scoring:
          +50  title contains query
          +30  content contains query
          +20  tags contain query
          +15  file_refs contain query
          +10  file_refs overlap with context_files (recent activity)
          +5   title/content contains a context topic
        """
        score = 0.0
        q = query.lower()
        title = (pin.get("title") or "").lower()
        content = (pin.get("content") or "").lower()
        tags = [t.lower() for t in pin.get("tags", [])]
        file_refs = pin.get("file_refs", [])

        # Direct query match (highest priority)
        if q in title:
            score += 50
        if q in content:
            score += 30
        if any(q in t for t in tags):
            score += 20
        if any(q in fr.lower() for fr in file_refs):
            score += 15

        # Word-level match for multi-word queries
        # "session gate fix" → individual words catch "session-gate" tag, "Fix" in title
        query_words = [w.lower() for w in query.split() if len(w) > 1]
        if len(query_words) > 1:
            title_matches = sum(1 for w in query_words if w in title)
            if title_matches:
                score += 25 * (title_matches / len(query_words))
            content_matches = sum(1 for w in query_words if w in content)
            if content_matches:
                score += 15 * (content_matches / len(query_words))
            tag_matches = sum(1 for w in query_words if any(w in t for t in tags))
            if tag_matches:
                score += 10 * (tag_matches / len(query_words))

        # Context file overlap (coordinate relevance)
        for ref in file_refs:
            if ref in context_files:
                score += 10
                break  # Only score once for file overlap

        return score

    def search_pins_by_thread(
        self, thread_id: str, query: str = "", limit: int = 20, validate: bool = True
    ) -> list:
        """Search PiNs filtered by thread_id.

        If query is empty, returns all pins for that thread ordered by updated_at DESC.
        If query is provided, also matches against title/content/tags/file_refs.
        """
        with self._conn() as conn:
            if query:
                safe_query = query.replace("%", "\\%").replace("_", "\\_")
                like = f"%{safe_query}%"
                rows = conn.execute(
                    "SELECT * FROM pins WHERE thread_id = ? AND (title LIKE ? ESCAPE '\\' OR content LIKE ? ESCAPE '\\' OR tags LIKE ? ESCAPE '\\' OR file_refs LIKE ? ESCAPE '\\') ORDER BY updated_at DESC LIMIT ?",
                    (thread_id, like, like, like, like, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM pins WHERE thread_id = ? ORDER BY updated_at DESC LIMIT ?",
                    (thread_id, limit),
                ).fetchall()
            result = []
            for r in rows:
                d = dict(r)
                for field in ("tags", "file_refs", "image_refs", "url_refs"):
                    try:
                        d[field] = json.loads(d[field] or "[]")
                    except Exception:
                        d[field] = []
                result.append(d)

        if validate:
            self._validate_pin_refs_batch(result)
        return result

    def search_pins_by_session(
        self, session_id: str, query: str = "", limit: int = 20, validate: bool = True
    ) -> list:
        """Search PiNs filtered by session_id.

        If query is empty, returns all pins for that session ordered by updated_at DESC.
        If query is provided, also matches against title/content/tags/file_refs.
        """
        with self._conn() as conn:
            if query:
                safe_query = query.replace("%", "\\%").replace("_", "\\_")
                like = f"%{safe_query}%"
                rows = conn.execute(
                    "SELECT * FROM pins WHERE session_id = ? AND (title LIKE ? ESCAPE '\\' OR content LIKE ? ESCAPE '\\' OR tags LIKE ? ESCAPE '\\' OR file_refs LIKE ? ESCAPE '\\') ORDER BY updated_at DESC LIMIT ?",
                    (session_id, like, like, like, like, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM pins WHERE session_id = ? ORDER BY updated_at DESC LIMIT ?",
                    (session_id, limit),
                ).fetchall()
            result = []
            for r in rows:
                d = dict(r)
                for field in ("tags", "file_refs", "image_refs", "url_refs"):
                    try:
                        d[field] = json.loads(d[field] or "[]")
                    except Exception:
                        d[field] = []
                result.append(d)

        if validate:
            self._validate_pin_refs_batch(result)
        return result

    def get_thread_pins(
        self, thread_id: str, limit: int = 50, validate: bool = True
    ) -> list:
        """Get all pins linked to a thread, plus pins for files mentioned in chain entries.

        Returns pins ordered by updated_at DESC.
        """
        # Direct thread pins
        direct_pins = self.search_pins_by_thread(thread_id, limit=limit, validate=False)
        direct_ids = {p["pin_id"] for p in direct_pins}

        # Extract file paths from chain insights for this thread
        context_files = set()
        try:
            entries = self.chain_walk(thread_id, limit=50)
            for entry in entries:
                insight = entry.get("insight", "")
                if insight:
                    for part in insight.replace(":", " ").split():
                        if "/" in part and "." in part:
                            context_files.add(part.strip())
        except Exception:
            pass

        # Find pins whose file_refs overlap with context files
        related_pins = []
        if context_files:
            with self._conn() as conn:
                for fp in list(context_files)[:10]:
                    like = f"%{fp}%"
                    rows = conn.execute(
                        "SELECT * FROM pins WHERE file_refs LIKE ? LIMIT ?",
                        (like, limit),
                    ).fetchall()
                    for r in rows:
                        d = dict(r)
                        if d["pin_id"] in direct_ids:
                            continue
                        for field in ("tags", "file_refs", "image_refs", "url_refs"):
                            try:
                                d[field] = json.loads(d[field] or "[]")
                            except Exception:
                                d[field] = []
                        related_pins.append(d)

        # Merge, deduplicate, sort
        all_pins = direct_pins + related_pins
        seen = set()
        result = []
        for p in all_pins:
            if p["pin_id"] not in seen:
                seen.add(p["pin_id"])
                result.append(p)
        result.sort(key=lambda p: p.get("updated_at", 0), reverse=True)
        result = result[:limit]

        if validate:
            self._validate_pin_refs_batch(result)
        return result

    def get_session_pins(
        self, session_id: str, limit: int = 50, validate: bool = True
    ) -> list:
        """Get all pins linked to a session, plus pins for files from code_events in that session.

        Returns pins ordered by updated_at DESC.
        """
        # Direct session pins
        direct_pins = self.search_pins_by_session(
            session_id, limit=limit, validate=False
        )
        direct_ids = {p["pin_id"] for p in direct_pins}

        # Extract file paths from code_events for this session
        context_files = set()
        try:
            with self._conn() as conn:
                rows = conn.execute(
                    "SELECT file_path FROM code_events WHERE session_id = ? AND file_path IS NOT NULL LIMIT 50",
                    (session_id,),
                ).fetchall()
                for r in rows:
                    if r["file_path"]:
                        context_files.add(r["file_path"])
        except Exception:
            pass

        # Find pins whose file_refs overlap with context files
        related_pins = []
        if context_files:
            with self._conn() as conn:
                for fp in list(context_files)[:10]:
                    like = f"%{fp}%"
                    rows = conn.execute(
                        "SELECT * FROM pins WHERE file_refs LIKE ? LIMIT ?",
                        (like, limit),
                    ).fetchall()
                    for r in rows:
                        d = dict(r)
                        if d["pin_id"] in direct_ids:
                            continue
                        for field in ("tags", "file_refs", "image_refs", "url_refs"):
                            try:
                                d[field] = json.loads(d[field] or "[]")
                            except Exception:
                                d[field] = []
                        related_pins.append(d)

        # Merge, deduplicate, sort
        all_pins = direct_pins + related_pins
        seen = set()
        result = []
        for p in all_pins:
            if p["pin_id"] not in seen:
                seen.add(p["pin_id"])
                result.append(p)
        result.sort(key=lambda p: p.get("updated_at", 0), reverse=True)
        result = result[:limit]

        if validate:
            self._validate_pin_refs_batch(result)
        return result

    def _validate_pin_refs_batch(self, pins: list) -> None:
        """Validate file_refs for a batch of PiNs and update ref_status.

        Only re-validates PiNs that haven't been checked in the last 24 hours.
        Updates ref_status: 'alive' (all refs exist), 'degraded' (some missing),
        'dead' (all file refs missing). Does NOT delete PiNs — just flags them.
        """
        now = time.time()
        stale_threshold = now - 86400  # 24 hours

        for pin in pins:
            # Skip if validated recently
            last_val = pin.get("last_validated")
            if last_val and last_val > stale_threshold:
                continue

            file_refs = pin.get("file_refs", [])
            if not file_refs:
                # No file refs to validate — mark alive
                pin["ref_status"] = "alive"
                pin["last_validated"] = now
                self._update_pin_ref_status(pin["pin_id"], "alive", now)
                continue

            # Check each file ref for existence
            alive_count = 0
            for ref in file_refs:
                # Handle both absolute and relative paths
                ref_path = (
                    ref
                    if os.path.isabs(ref)
                    else os.path.join(os.path.dirname(self.db_path), "..", ref)
                )
                if os.path.exists(ref_path):
                    alive_count += 1

            total = len(file_refs)
            if alive_count == total:
                new_status = "alive"
            elif alive_count == 0:
                new_status = "dead"
            else:
                new_status = "degraded"

            pin["ref_status"] = new_status
            pin["last_validated"] = now
            self._update_pin_ref_status(pin["pin_id"], new_status, now)

    def _update_pin_ref_status(
        self, pin_id: str, ref_status: str, last_validated: float
    ) -> None:
        """Update ref_status and last_validated for a single PiN."""
        with self._conn() as conn:
            conn.execute(
                "UPDATE pins SET ref_status = ?, last_validated = ?, updated_at = ? "
                "WHERE pin_id = ?",
                (ref_status, last_validated, time.time(), pin_id),
            )

    def add_pin_link(
        self,
        source_type: str,
        source_id: str,
        target_type: str,
        target_id: str,
        relationship: str = "references",
        weight: float = 1.0,
    ) -> int:
        """Create a typed graph edge connecting any two node types via a PiN link."""
        with self._conn() as conn:
            cursor = conn.execute(
                "INSERT INTO pin_links "
                "(source_type, source_id, target_type, target_id, "
                " relationship, weight, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    source_type,
                    source_id,
                    target_type,
                    target_id,
                    relationship,
                    weight,
                    time.time(),
                ),
            )
            return cursor.lastrowid

    def update_pin(
        self,
        pin_id: str,
        content: str = None,
        content_format: str = None,
        tags: list = None,
        file_refs: list = None,
        image_refs: list = None,
        url_refs: list = None,
        is_permanent: bool = None,
    ):
        """Update mutable fields of an existing PiN."""
        with self._conn() as conn:
            sets, params = [], []
            if content is not None:
                sets.append("content = ?")
                params.append(content)
            if content_format is not None:
                sets.append("content_format = ?")
                params.append(content_format)
            if tags is not None:
                sets.append("tags = ?")
                params.append(json.dumps(tags))
            if file_refs is not None:
                sets.append("file_refs = ?")
                params.append(json.dumps(file_refs))
            if image_refs is not None:
                sets.append("image_refs = ?")
                params.append(json.dumps(image_refs))
            if url_refs is not None:
                sets.append("url_refs = ?")
                params.append(json.dumps(url_refs))
            if is_permanent is not None:
                sets.append("is_permanent = ?")
                params.append(1 if is_permanent else 0)
            if not sets:
                return
            sets.append("updated_at = ?")
            params.append(time.time())
            params.append(pin_id)
            conn.execute(f"UPDATE pins SET {', '.join(sets)} WHERE pin_id = ?", params)
            # Refresh folder pin counts if file references changed
            if file_refs is not None:
                self.update_folder_pin_counts()

    def get_pin(self, pin_id: str) -> dict | None:
        """Fetch a single PiN by ID with full content. Returns None if not found."""
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM pins WHERE pin_id = ?", (pin_id,)
            ).fetchone()
            if not row:
                return None
            d = dict(row)
            for field in ("tags", "file_refs", "image_refs", "url_refs"):
                try:
                    d[field] = json.loads(d[field] or "[]")
                except Exception:
                    d[field] = []
            return d

    def delete_pin(self, pin_id: str) -> bool:
        """Delete a PiN and all its links. Returns True if deleted."""
        with self._conn() as conn:
            # Delete links first (foreign key safety)
            conn.execute(
                "DELETE FROM pin_links WHERE source_type = 'pin' AND source_id = ?",
                (pin_id,),
            )
            conn.execute(
                "DELETE FROM pin_links WHERE target_type = 'pin' AND target_id = ?",
                (pin_id,),
            )
            cursor = conn.execute("DELETE FROM pins WHERE pin_id = ?", (pin_id,))
            return cursor.rowcount > 0

    # ── Cross-Project Landmark Bridges ────────────────────────────────────

    def add_landmark_bridge(
        self,
        local_landmark_id: str,
        remote_landmark_name: str,
        remote_project_id: str = None,
        remote_instance_id: str = None,
        remote_landmark_id: str = None,
        confidence: float = 1.0,
        bridge_type: str = "equivalent",
        notes: str = None,
    ) -> str:
        """
        Register that a local landmark is equivalent (or similar) to a landmark
        in another project or instance.

        bridge_type: 'equivalent' | 'similar' | 'inverse'
        """
        bridge_id = f"bridge_{uuid.uuid4().hex[:12]}"
        with self._conn() as conn:
            conn.execute(
                "INSERT INTO landmark_bridges "
                "(bridge_id, local_landmark_id, remote_project_id, remote_instance_id, "
                " remote_landmark_name, remote_landmark_id, confidence, bridge_type, "
                " notes, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    bridge_id,
                    local_landmark_id,
                    remote_project_id,
                    remote_instance_id,
                    remote_landmark_name,
                    remote_landmark_id,
                    confidence,
                    bridge_type,
                    notes,
                    time.time(),
                ),
            )
        return bridge_id

    def get_landmark_bridges(self, local_landmark_id: str = None) -> list:
        """
        Return all landmark bridges, optionally filtered to a specific local landmark.
        """
        with self._conn() as conn:
            if local_landmark_id:
                rows = conn.execute(
                    "SELECT * FROM landmark_bridges WHERE local_landmark_id = ? "
                    "ORDER BY confidence DESC",
                    (local_landmark_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM landmark_bridges ORDER BY confidence DESC"
                ).fetchall()
            return [dict(r) for r in rows]

    def find_bridge(
        self,
        remote_landmark_name: str,
        remote_instance_id: str = None,
    ) -> Optional[dict]:
        """
        Look up a bridge by the remote landmark name (and optionally instance).
        Returns the highest-confidence match, or None.
        """
        with self._conn() as conn:
            if remote_instance_id:
                row = conn.execute(
                    "SELECT * FROM landmark_bridges "
                    "WHERE remote_landmark_name = ? AND remote_instance_id = ? "
                    "ORDER BY confidence DESC LIMIT 1",
                    (remote_landmark_name, remote_instance_id),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM landmark_bridges "
                    "WHERE remote_landmark_name = ? "
                    "ORDER BY confidence DESC LIMIT 1",
                    (remote_landmark_name,),
                ).fetchone()
            return dict(row) if row else None

    # ── Folder Tree ──────────────────────────────────────────────────────
    # Organic folder structure. Auto-populated when file_nodes are created.

    def _ensure_folders_for_path(self, file_path: str, conn):
        """Lazily create folder entries for a file path.

        Option A: Project-root boundary — only creates folders within
        registered project paths. Strips absolute prefix so the tree
        is relative and portable.
        """
        normalized = file_path.replace("\\", "/")

        # ── Find matching project root ────────────────────────────────────
        project_rows = conn.execute(
            "SELECT path FROM project_registry WHERE path IS NOT NULL AND path != ''"
        ).fetchall()
        project_roots = [r["path"].replace("\\", "/") for r in project_rows]

        matched_root = None
        for root in project_roots:
            if normalized.startswith(root + "/") or normalized == root:
                matched_root = root
                break

        if matched_root:
            # Strip project root → relative path
            rel_path = (
                normalized[len(matched_root) + 1 :]
                if normalized.startswith(matched_root + "/")
                else ""
            )
        elif not normalized.startswith("/") and not (
            len(normalized) > 1 and normalized[1] == ":"
        ):
            # Relative path with no project match — allow as-is (already in project context)
            rel_path = normalized
        else:
            # Absolute path outside all projects — skip (prevents system path pollution)
            return False

        if not rel_path:
            return False

        # ── Create folder entries for relative path only ──────────────────
        parts = rel_path.split("/")
        current_path = ""
        parent_id = None
        for i, part in enumerate(parts[:-1]):  # Exclude filename
            if not part:
                continue
            current_path = (current_path + "/" + part) if current_path else part
            folder_id = _folder_id(current_path)
            exists = conn.execute(
                "SELECT folder_id FROM folders WHERE path = ?", (current_path,)
            ).fetchone()
            if not exists:
                conn.execute(
                    "INSERT INTO folders (folder_id, path, parent_id, depth, last_active, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (folder_id, current_path, parent_id, i, time.time(), time.time()),
                )
            parent_id = folder_id

        return True

    def get_folder_tree(self, root_path: str = "", depth: int = 3) -> List[Dict]:
        """Get recursive folder tree starting from root_path."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT folder_id, path, parent_id, depth, file_count, pin_count, confidence, last_active "
                "FROM folders WHERE path LIKE ? ORDER BY depth, path",
                (f"{root_path}%",),
            ).fetchall()

        nodes = {r["path"]: dict(r) for r in rows}
        for n in nodes.values():
            n["children"] = []

        roots = []
        for n in nodes.values():
            parent_path = n.get("parent_id")
            if parent_path and parent_path in nodes:
                nodes[parent_path]["children"].append(n)
            elif n["depth"] <= depth:
                roots.append(n)

        return roots

    def get_pins_in_folder(self, folder_path: str) -> List[Dict]:
        """Get all pins that reference files in a folder tree."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT path FROM folders WHERE path LIKE ?",
                (f"{folder_path}%",),
            ).fetchall()
            paths = [r["path"] for r in rows]
            paths.append(folder_path)

            pins = []
            seen = set()
            for p in paths:
                rows = conn.execute(
                    "SELECT * FROM pins WHERE file_refs LIKE ?",
                    (f"%{p}%",),
                ).fetchall()
                for r in rows:
                    pin = dict(r)
                    if pin["pin_id"] not in seen:
                        seen.add(pin["pin_id"])
                        pins.append(pin)
            return pins

    def get_files_in_folder(self, folder_path: str) -> List[Dict]:
        """Get tracked files in a folder tree."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM file_nodes WHERE file_path LIKE ?",
                (f"{folder_path}%",),
            ).fetchall()
            return [dict(r) for r in rows]

    def folder_to_mermaid(self, root_path: str = "") -> str:
        """Export folder tree as Mermaid diagram."""
        tree = self.get_folder_tree(root_path)
        lines = ["graph TD;"]
        seen = set()

        def walk(node, parent_label=None):
            label = node["path"].replace("/", "_").replace("-", "_")
            if label[0].isdigit():
                label = "f_" + label
            if label not in seen:
                seen.add(label)
                display = node["path"].split("/")[-1] or node["path"]
                lines.append(
                    f'    {label}["{display} ({node.get("pin_count", 0)} pins)"];'
                )
            if parent_label:
                lines.append(f"    {parent_label} --> {label};")
            for child in node.get("children", []):
                walk(child, label)

        for root in tree:
            walk(root)
        return "\n".join(lines)

    def update_folder_pin_counts(self) -> int:
        """Recalculate pin_count for all folders."""
        with self._conn() as conn:
            folders = conn.execute("SELECT folder_id, path FROM folders").fetchall()
            updated = 0
            for f in folders:
                count = conn.execute(
                    "SELECT COUNT(*) FROM pins WHERE file_refs LIKE ?",
                    (f"%{f['path']}%",),
                ).fetchone()[0]
                conn.execute(
                    "UPDATE folders SET pin_count = ? WHERE folder_id = ?",
                    (count, f["folder_id"]),
                )
                updated += 1
            return updated

    def get_top_folders(self, limit: int = 10) -> List[Dict]:
        """Get most active folders by pin_count."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM folders ORDER BY pin_count DESC, last_active DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    # ── Landmarks ────────────────────────────────────────────────────────

    def add_landmark(
        self,
        name: str,
        description: str,
        feature_path: str,
        test_command: str,
        session_number: int,
    ) -> str:
        """
        Add a new landmark. Starts with pass_count=0.
        Call verify_landmark() each time the test passes.
        Becomes permanent when pass_count reaches LANDMARK_THRESHOLD.
        """
        landmark_id = f"lm_{name.lower().replace(' ', '_')[:20]}"
        with self._conn() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO landmarks
                   (landmark_id, name, description, feature_path,
                    test_command, pass_count, is_permanent,
                    session_number, created_at)
                   VALUES (?, ?, ?, ?, ?, 0, 0, ?, ?)""",
                (
                    landmark_id,
                    name,
                    description,
                    feature_path,
                    test_command,
                    session_number,
                    time.time(),
                ),
            )
        return landmark_id

    def verify_landmark(self, landmark_id: str) -> bool:
        """
        Record a passing test for this landmark.
        Returns True if landmark just became permanent.
        """
        with self._conn() as conn:
            conn.execute(
                "UPDATE landmarks SET pass_count = pass_count + 1, "
                "last_verified = ? WHERE landmark_id = ?",
                (time.time(), landmark_id),
            )
            row = conn.execute(
                "SELECT pass_count FROM landmarks WHERE landmark_id = ?", (landmark_id,)
            ).fetchone()
            if row and row["pass_count"] >= LANDMARK_THRESHOLD:
                conn.execute(
                    "UPDATE landmarks SET is_permanent = 1 WHERE landmark_id = ?",
                    (landmark_id,),
                )
                return True
        return False

    def get_landmarks(self, permanent_only: bool = False) -> List[Dict]:
        with self._conn() as conn:
            if permanent_only:
                rows = conn.execute(
                    "SELECT * FROM landmarks WHERE is_permanent = 1 ORDER BY created_at"
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM landmarks ORDER BY created_at"
                ).fetchall()
        return [dict(r) for r in rows]

    # ── Gradient Warnings ────────────────────────────────────────────────

    def add_gradient_warning(
        self,
        space: str,
        description: str,
        approach: str,
        session_number: int,
        correction: Optional[str] = None,
    ) -> str:
        """
        Record a failure. This becomes a gradient warning — future sessions
        read this before working in this coordinate space.
        """
        warning_id = f"gw_{str(uuid.uuid4())[:8]}"
        decay_session = session_number + GRADIENT_DECAY_SESSIONS
        with self._conn() as conn:
            conn.execute(
                """INSERT INTO gradient_warnings
                   (warning_id, space, description, approach, correction,
                    session_number, decay_session, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    warning_id,
                    space,
                    description,
                    approach,
                    correction,
                    session_number,
                    decay_session,
                    time.time(),
                ),
            )
        return warning_id

    def resolve_gradient_warning(self, warning_id: str, correction: str) -> None:
        """Record what approach worked after a failure."""
        with self._conn() as conn:
            conn.execute(
                "UPDATE gradient_warnings SET correction = ?, "
                "reinforced_at = ? WHERE warning_id = ?",
                (correction, time.time(), warning_id),
            )

    def get_active_warnings(self, session_number: int) -> List[Dict]:
        """Get warnings that haven't decayed yet."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM gradient_warnings "
                "WHERE decay_session > ? OR decay_session IS NULL "
                "ORDER BY created_at DESC",
                (session_number,),
            ).fetchall()
        return [dict(r) for r in rows]

    # ── Contracts ────────────────────────────────────────────────────────

    def add_contract_evidence(self, rule: str) -> str:
        """
        Record a correction event that supports a behavioral contract.
        When evidence_count reaches CONTRACT_MIN_EVIDENCE, contract activates.
        """
        with self._conn() as conn:
            # Check if contract for this rule already exists
            row = conn.execute(
                "SELECT contract_id, evidence_count FROM contracts WHERE rule = ?",
                (rule,),
            ).fetchone()

            if row:
                new_count = row["evidence_count"] + 1
                confidence = min(new_count / 5.0, 1.0)
                conn.execute(
                    "UPDATE contracts SET evidence_count = ?, "
                    "confidence = ?, last_fired = ? WHERE contract_id = ?",
                    (new_count, confidence, time.time(), row["contract_id"]),
                )
                return row["contract_id"]
            else:
                contract_id = f"ct_{str(uuid.uuid4())[:8]}"
                conn.execute(
                    """INSERT INTO contracts
                       (contract_id, rule, evidence_count, confidence, created_at)
                       VALUES (?, ?, 1, 0.2, ?)""",
                    (contract_id, rule, time.time()),
                )
                return contract_id

    def get_active_contracts(self) -> List[Dict]:
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM contracts WHERE is_active = 1 "
                "AND evidence_count >= ? ORDER BY confidence DESC",
                (CONTRACT_MIN_EVIDENCE,),
            ).fetchall()
        return [dict(r) for r in rows]

    # ── Sessions ─────────────────────────────────────────────────────────

    def record_session(
        self,
        session_number: int,
        objective: str,
        tasks_completed: List[str],
        landmarks_added: List[str],
        warnings_added: List[str],
        start_only: bool = False,
    ) -> str:
        """Record what happened in this session.

        Args:
            start_only: If True, only create session entry (no ended_at).
                       Use this when starting a new session via session_start.py.
        """
        # Calculate confidence from landmark count
        permanent = len([l for l in self.get_landmarks(permanent_only=True)])
        domain_conf = min(0.1 + (permanent * 0.05), 1.0)
        toolpath_conf = min(0.1 + (len(landmarks_added) * 0.03), 1.0)

        # Determine maturity
        if permanent == 0:
            maturity = "immature"
        elif permanent < 5:
            maturity = "developing"
        else:
            maturity = "mature"

        session_id = f"s_{str(uuid.uuid4())[:8]}"
        now = time.time()

        with self._conn() as conn:
            conn.execute(
                """INSERT INTO sessions
                   (session_id, session_number, objective, tasks_completed,
                    landmarks_added, warnings_added, graph_maturity,
                    domain_confidence, toolpath_confidence, started_at, ended_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    session_id,
                    session_number,
                    objective,
                    json.dumps(tasks_completed),
                    json.dumps(landmarks_added),
                    json.dumps(warnings_added),
                    maturity,
                    domain_conf,
                    toolpath_conf,
                    now,
                    None
                    if start_only
                    else now,  # ended_at = None if starting, now if completing
                ),
            )
            # Update coordinate path confidence
            conn.execute(
                "UPDATE coordinate_path SET confidence = ?, last_updated = ? "
                "WHERE space = 'domain'",
                (domain_conf, now),
            )
            conn.execute(
                "UPDATE coordinate_path SET confidence = ?, last_updated = ? "
                "WHERE space = 'toolpath'",
                (toolpath_conf, now),
            )
        return session_id

    def get_session_count(self) -> int:
        with self._conn() as conn:
            row = conn.execute("SELECT COUNT(*) as c FROM sessions").fetchone()
        return row["c"] if row else 0

    def get_active_session(self) -> Optional[Dict]:
        """Get the currently active session (hasn't ended yet)."""
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM sessions WHERE ended_at IS NULL OR ended_at = 0 ORDER BY session_number DESC LIMIT 1"
            ).fetchone()
        return dict(row) if row else None

    def get_current_session_id(self) -> Optional[str]:
        """Return the session_id of the most recent active session, or None."""
        active = self.get_active_session()
        return active.get("session_id") if active else None

    def update_session(
        self,
        session_number: int,
        tasks_completed: List[str],
        landmarks_added: List[str],
        warnings_added: List[str],
    ) -> bool:
        """Update an existing session with what was accomplished."""
        permanent = len([l for l in self.get_landmarks(permanent_only=True)])
        domain_conf = min(0.1 + (permanent * 0.05), 1.0)
        toolpath_conf = min(0.1 + (len(landmarks_added) * 0.03), 1.0)

        if permanent == 0:
            maturity = "immature"
        elif permanent < 5:
            maturity = "developing"
        else:
            maturity = "mature"

        with self._conn() as conn:
            conn.execute(
                """UPDATE sessions SET 
                   tasks_completed = ?,
                   landmarks_added = ?,
                   warnings_added = ?,
                   graph_maturity = ?,
                   domain_confidence = ?,
                   toolpath_confidence = ?,
                   ended_at = ?
                   WHERE session_number = ?""",
                (
                    json.dumps(tasks_completed),
                    json.dumps(landmarks_added),
                    json.dumps(warnings_added),
                    maturity,
                    domain_conf,
                    toolpath_conf,
                    time.time(),
                    session_number,
                ),
            )
        return True

    # ── System Prompt Generation ─────────────────────────────────────────

    def generate_system_prompt_state(self) -> str:
        """
        Generate the COORDINATE STATE block for the LM Studio system prompt.
        Call this at the end of every session and paste into the system prompt.
        update_coordinates.py does this automatically.
        """
        session_count = self.get_session_count()
        landmarks = self.get_landmarks()
        permanent = [l for l in landmarks if l["is_permanent"]]
        warnings = self.get_active_warnings(session_count)
        contracts = self.get_active_contracts()

        # Maturity
        if len(permanent) == 0:
            maturity = "immature"
            confidence = 0.20
        elif len(permanent) < 5:
            maturity = "developing"
            confidence = 0.20 + (len(permanent) * 0.08)
        else:
            maturity = "mature"
            confidence = min(0.60 + (len(permanent) * 0.03), 0.95)

        # Compact semantic header — the mathematical representation (15 tokens)
        # This is what agents read in their native language, not prose
        try:
            semantic_header = self.get_semantic_header()
        except Exception:
            semantic_header = f"MYCELIUM: confidence:{confidence:.2f}"

        lines = [
            "## COORDINATE STATE",
            semantic_header,
            "",
            f"SESSIONS_COMPLETED: {session_count}",
            f"GRAPH_MATURITY: {maturity}",
            f"CONFIDENCE: {confidence:.2f}",
            "",
            "LANDMARKS:",
        ]

        if permanent:
            for lm in permanent:
                lines.append(f"  [+] {lm['name']}: {lm['description'][:60]}")
        else:
            lines.append("  none yet — first session crystallizes coordinate store")

        if len(landmarks) > len(permanent):
            developing = [l for l in landmarks if not l["is_permanent"]]
            lines.append("DEVELOPING (not yet permanent):")
            for lm in developing:
                lines.append(
                    f"  [~] {lm['name']} "
                    f"({lm['pass_count']}/{LANDMARK_THRESHOLD} passes)"
                )

        lines.append("")
        lines.append("GRADIENT_WARNINGS:")
        if warnings:
            for w in warnings[-5:]:  # last 5 warnings
                lines.append(f"  [{w['space']}] {w['description'][:80]}")
                if w["correction"]:
                    lines.append(f"    → resolved by: {w['correction'][:60]}")
        else:
            lines.append("  none yet")

        lines.append("")
        lines.append("ACTIVE_CONTRACTS:")
        if contracts:
            for c in contracts:
                lines.append(f"  [{c['confidence']:.2f}] {c['rule'][:80]}")
        else:
            lines.append("  none yet")

        # Topology
        lines.extend(
            [
                "",
                "TOPOLOGY:",
                f"  primitive: {'acquisition' if len(permanent) < 5 else 'core'}",
                f"  permanent_landmarks: {len(permanent)}",
                f"  total_sessions: {session_count}",
            ]
        )

        return "\n".join(lines)

    # ── Work Items ───────────────────────────────────────────────────────

    def seed_work_items(self, items: List[Dict]) -> int:
        """
        Seed the work_items table (INSERT OR IGNORE so re-runs are safe).
        Returns number of rows actually inserted.
        """
        inserted = 0
        with self._conn() as conn:
            for item in items:
                cur = conn.execute(
                    """INSERT OR IGNORE INTO work_items
                       (item_id, gate, step, description, spec_file, test_command)
                       VALUES (:item_id, :gate, :step, :description,
                               :spec_file, :test_command)""",
                    item,
                )
                inserted += cur.rowcount
        return inserted

    def get_available_work(self) -> List[Dict]:
        """Return unclaimed items for the current lowest incomplete gate."""
        with self._conn() as conn:
            # Find lowest gate that still has incomplete items
            row = conn.execute(
                "SELECT MIN(gate) as g FROM work_items WHERE status != 'complete'"
            ).fetchone()
            if not row or row["g"] is None:
                return []
            current_gate = row["g"]
            rows = conn.execute(
                "SELECT * FROM work_items "
                "WHERE gate = ? AND status = 'available' "
                "ORDER BY step",
                (current_gate,),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_claimed_work(self) -> List[Dict]:
        """Return all currently claimed (in-progress) work items."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM work_items WHERE status = 'claimed' ORDER BY claimed_at"
            ).fetchall()
        return [dict(r) for r in rows]

    def claim_next_work_item(self, agent_id: str) -> Optional[Dict]:
        """
        Atomically claim the next available work item for agent_id.
        Returns the claimed item dict, or None if nothing available.
        """
        with self._conn() as conn:
            conn.execute("BEGIN IMMEDIATE")
            # Find lowest gate with available items
            row = conn.execute(
                "SELECT MIN(gate) as g FROM work_items WHERE status = 'available'"
            ).fetchone()
            if not row or row["g"] is None:
                return None
            current_gate = row["g"]
            item_row = conn.execute(
                "SELECT * FROM work_items "
                "WHERE gate = ? AND status = 'available' "
                "ORDER BY step LIMIT 1",
                (current_gate,),
            ).fetchone()
            if not item_row:
                return None
            item = dict(item_row)
            now = time.time()
            conn.execute(
                "UPDATE work_items SET status='claimed', claimed_by=?, "
                "claimed_at=?, heartbeat_at=? WHERE item_id=?",
                (agent_id, now, now, item["item_id"]),
            )
            item["claimed_by"] = agent_id
            item["claimed_at"] = now
        return item

    def complete_work_item(
        self,
        item_id: str,
        agent_id: str,
        result: str,
        landmark_name: str = "",
        warning_description: str = "",
    ) -> bool:
        """Mark a work item complete and write a signal file."""
        now = time.time()
        with self._conn() as conn:
            cur = conn.execute(
                "UPDATE work_items SET status='complete', completed_at=?, "
                "result=?, landmark_name=?, warning_description=? "
                "WHERE item_id=? AND claimed_by=? AND status='claimed'",
                (now, result, landmark_name, warning_description, item_id, agent_id),
            )
            if cur.rowcount == 0:
                return False
        # Write signal file so orchestrator can poll
        os.makedirs(SIGNALS_DIR, exist_ok=True)
        signal_path = os.path.join(SIGNALS_DIR, f"complete_{item_id}_{int(now)}.json")
        import json as _json

        with open(signal_path, "w") as f:
            _json.dump(
                {
                    "item_id": item_id,
                    "agent_id": agent_id,
                    "result": result,
                    "landmark_name": landmark_name,
                    "warning": warning_description,
                    "completed_at": now,
                },
                f,
            )
        return True

    def heartbeat(self, agent_id: str) -> None:
        """Update heartbeat timestamp for all items claimed by agent_id."""
        with self._conn() as conn:
            conn.execute(
                "UPDATE work_items SET heartbeat_at=? "
                "WHERE claimed_by=? AND status='claimed'",
                (time.time(), agent_id),
            )

    def release_stale_claims(self, timeout_minutes: int = 10) -> int:
        """
        Release claimed items whose heartbeat is older than timeout.
        Call this from orchestrator so stale claims don't block progress.
        """
        cutoff = time.time() - (timeout_minutes * 60)
        with self._conn() as conn:
            cur = conn.execute(
                "UPDATE work_items SET status='available', claimed_by=NULL, "
                "claimed_at=NULL WHERE status='claimed' AND heartbeat_at < ?",
                (cutoff,),
            )
        return cur.rowcount

    # ── Code Events (Mycelium Trail) ─────────────────────────────────────────

    def record_code_event(
        self,
        agent_id: str,
        event_type: str,
        description: str,
        file_path: Optional[str] = None,
        outcome: Optional[str] = None,
        score: Optional[float] = None,
        detail: Optional[Dict] = None,
        landmark_id: Optional[str] = None,
        gate: Optional[int] = None,
        thread_id: Optional[str] = None,
        session_id: Optional[str] = None,
    ) -> str:
        """
        Record any code action: file edit, test run, git commit, note.
        This is the core mycelium trail — grows every session.

        score: override the computed signal quality (0.0–1.0).
               A failure with score >= HIGH_POTENTIAL_FAILURE_THRESHOLD is treated
               as a future-success candidate by the graph (not discarded as noise).
        """
        event_id = f"ev_{str(uuid.uuid4())[:12]}"
        session_number = self.get_session_count()
        computed_score = (
            score
            if score is not None
            else self._compute_event_score(event_type, outcome, description)
        )
        with self._conn() as conn:
            conn.execute(
                """INSERT INTO code_events
                   (event_id, session_number, session_id, thread_id, agent_id, event_type, file_path,
                    description, outcome, score, detail, landmark_id, gate, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    event_id,
                    session_number,
                    session_id,
                    thread_id,
                    agent_id,
                    event_type,
                    file_path,
                    description,
                    outcome,
                    computed_score,
                    json.dumps(detail) if detail else None,
                    landmark_id,
                    gate,
                    time.time(),
                ),
            )
            # Auto-upsert file node if file_path provided
            if file_path:
                file_id = self._upsert_file_node_inner(
                    conn, file_path, agent_id, event_score=computed_score
                )
                # Build pheromone edges: connect this file to other files
                # edited in the same session. This creates the co-edit graph
                # that forms the pheromone trail (Mycelium spec Part 4).
                self._build_session_edges(
                    conn, file_path, file_id, session_number, agent_id, computed_score
                )
        return event_id

    def _compute_event_score(
        self,
        event_type: str,
        outcome: Optional[str],
        description: str,
    ) -> float:
        """
        Heuristic signal score (0.0–1.0) for a code event.

        Scoring philosophy (Mycelium spec):
        - A failure with high score signals future success potential.
        - Success episodes with low scores get suppressed when coordinates cover them.
        - Failure warnings are NEVER suppressed — they carry the exception, the surprise.
        - Informative failures (import error, missing attribute, approach decision) score
          higher than blind crashes because they teach the next agent something specific.
        """
        desc_lower = (description or "").lower()

        if event_type == "test_run":
            if outcome == "pass":
                return 0.85
            elif outcome == "partial":
                return 0.55
            else:  # fail — score by informativeness
                score = 0.20
                informative_signals = [
                    "import",
                    "attribute",
                    "missing",
                    "expected",
                    "assert",
                    "raises",
                    "circular",
                    "timeout",
                    "connection",
                    "permission",
                    "approach",
                    "resolved",
                    "fixed",
                    "tried",
                    "instead",
                    "keyerror",
                    "typeerror",
                    "nameerror",
                    "valueerror",
                ]
                boost = sum(0.05 for kw in informative_signals if kw in desc_lower)
                return min(0.20 + boost, 0.65)

        if event_type == "file_create":
            return 0.75

        if event_type == "file_edit":
            fix_signals = [
                "fix",
                "resolve",
                "correct",
                "patch",
                "remove",
                "bug",
                "error",
                "broken",
            ]
            if any(kw in desc_lower for kw in fix_signals):
                return 0.80
            return 0.70

        if event_type == "note":
            # Architectural decisions are high-signal — they encode why, not just what
            return 0.80

        if event_type == "git_commit":
            return 0.85

        return 0.60

    def upsert_file_node(
        self,
        file_path: str,
        purpose: Optional[str] = None,
        language: Optional[str] = None,
        agent_id: Optional[str] = None,
        owning_landmark: Optional[str] = None,
    ) -> str:
        """Register or update a file in the knowledge graph."""
        with self._conn() as conn:
            return self._upsert_file_node_inner(
                conn, file_path, agent_id, purpose, language, owning_landmark
            )

    def _upsert_file_node_inner(
        self,
        conn,
        file_path: str,
        agent_id: Optional[str] = None,
        purpose: Optional[str] = None,
        language: Optional[str] = None,
        owning_landmark: Optional[str] = None,
        event_score: Optional[float] = None,
    ) -> str:
        file_id = _file_id(file_path)
        # Infer language from extension
        if not language:
            ext = file_path.rsplit(".", 1)[-1] if "." in file_path else ""
            language = {
                "py": "python",
                "ts": "typescript",
                "tsx": "typescript",
                "js": "javascript",
                "rs": "rust",
                "md": "markdown",
                "sql": "sql",
                "yaml": "yaml",
                "json": "json",
            }.get(ext, ext)
        now = time.time()
        existing = conn.execute(
            "SELECT file_id, edit_count, activation_count, confidence, z_trajectory "
            "FROM file_nodes WHERE file_path = ?",
            (file_path,),
        ).fetchone()
        if existing:
            existing = dict(existing)
            # activation_count grows every meaningful touch — toward CHART_ACTIVATION_THRESHOLD
            # confidence nudges toward the event score (running average, capped at 0.95)
            current_confidence = existing.get("confidence") or 0.10
            if event_score is not None:
                new_confidence = min(
                    current_confidence * 0.80 + event_score * 0.20, 0.95
                )
            else:
                new_confidence = current_confidence
            # Z-trajectory: slope of confidence change
            # Positive = converging (confidence rising) → ACQUIRING
            # Negative = diverging (confidence falling) → EVOLVING
            # Near zero = stable → CORE or ORBIT
            z_delta = new_confidence - current_confidence
            current_z = existing.get("z_trajectory") or 0.0
            # Blend: Z is a running slope, decays toward zero when stable
            new_z = current_z * 0.70 + z_delta * 0.30
            new_z = max(-1.0, min(1.0, new_z))
            # Compute topology classification from updated metrics
            # Must be done after confidence/z updates are known
            topo = self._classify_from_metrics(
                new_confidence,
                new_z,
                existing.get("activation_count", 0) + 1,
                file_path,
                conn,
            )
            updates = [
                "edit_count = edit_count + 1",
                "activation_count = activation_count + 1",
                "confidence = ?",
                "z_trajectory = ?",
                "purpose = ?",
                "last_edited = ?",
                "last_agent = ?",
            ]
            params: list = [new_confidence, new_z, topo, now, agent_id or "unknown"]
            if owning_landmark:
                updates.append("owning_landmark = ?")
                params.append(owning_landmark)
            params.append(file_path)
            conn.execute(
                f"UPDATE file_nodes SET {', '.join(updates)} WHERE file_path = ?",
                params,
            )
            self._ensure_folders_for_path(file_path, conn)
            return existing["file_id"]
        else:
            initial_confidence = (
                event_score * 0.20 + 0.10 if event_score is not None else 0.10
            )
            # New files start as EXPLORATION (low confidence, just touched)
            initial_purpose = purpose or "EXPLORATION"
            conn.execute(
                """INSERT OR IGNORE INTO file_nodes
                   (file_id, file_path, purpose, language, edit_count,
                    activation_count, confidence, decay_rate,
                    last_agent, last_edited, owning_landmark, created_at)
                   VALUES (?, ?, ?, ?, 1, 1, ?, 0.005, ?, ?, ?, ?)""",
                (
                    file_id,
                    file_path,
                    initial_purpose,
                    language,
                    initial_confidence,
                    agent_id or "unknown",
                    now,
                    owning_landmark,
                    now,
                ),
            )
            self._ensure_folders_for_path(file_path, conn)
            return file_id

    def _build_session_edges(
        self,
        conn,
        file_path: str,
        file_id: str,
        session_number: int,
        agent_id: str,
        event_score: float,
    ):
        """
        Build pheromone edges between this file and other files edited in the
        same session. This creates the co-edit graph that forms the pheromone
        trail (Mycelium spec Part 4: "After each successful task, tool call
        signals update pheromone edge weights").

        Edges compound on success (weight * EDGE_SUCCESS_FACTOR) and decay on
        failure (weight * EDGE_FAILURE_FACTOR). This is how the graph learns
        which files are connected through real work patterns.
        """
        now = time.time()
        # Find other files edited in the same session
        session_files = conn.execute(
            "SELECT DISTINCT file_path FROM code_events "
            "WHERE session_number = ? AND file_path IS NOT NULL "
            "AND file_path != ? AND event_type IN ('file_edit', 'file_create') "
            "ORDER BY created_at DESC LIMIT 10",
            (session_number, file_path),
        ).fetchall()

        for other_row in session_files:
            other_path = other_row["file_path"]
            other_id = _file_id(other_path)

            # Create edge: current file -> other file (co-edited relationship)
            edge_id = _edge_id(file_id, other_id)
            # Try to insert edge if it doesn't exist
            conn.execute(
                """INSERT OR IGNORE INTO graph_edges
                   (edge_id, source_type, source_id, target_type,
                    target_id, relationship, weight, compound_count,
                    decay_rate, last_scored, created_at)
                   VALUES (?, 'file', ?, 'file', ?, 'co_edited', 1.0, 0, 0.020, ?, ?)""",
                (edge_id, file_id, other_id, now, now),
            )
            # Compound the edge weight based on event score
            # High score (success) strengthens the trail, low score weakens it
            if event_score >= 0.70:
                conn.execute(
                    """UPDATE graph_edges SET
                       weight = MIN(weight * ?, ?),
                       compound_count = compound_count + 1,
                       last_scored = ?
                       WHERE edge_id = ?""",
                    (EDGE_SUCCESS_FACTOR, EDGE_WEIGHT_MAX, now, edge_id),
                )
            elif event_score < 0.50:
                conn.execute(
                    """UPDATE graph_edges SET
                       weight = MAX(weight * ?, ?),
                       compound_count = compound_count + 1,
                       last_scored = ?
                       WHERE edge_id = ?""",
                    (EDGE_FAILURE_FACTOR, EDGE_WEIGHT_MIN, now, edge_id),
                )
            else:
                # Neutral — just increment compound count
                conn.execute(
                    """UPDATE graph_edges SET
                       compound_count = compound_count + 1,
                       last_scored = ?
                       WHERE edge_id = ?""",
                    (now, edge_id),
                )

            # Also create the reverse edge (other -> current)
            rev_edge_id = _edge_id(other_id, file_id)
            conn.execute(
                """INSERT OR IGNORE INTO graph_edges
                   (edge_id, source_type, source_id, target_type,
                    target_id, relationship, weight, compound_count,
                    decay_rate, last_scored, created_at)
                   VALUES (?, 'file', ?, 'file', ?, 'co_edited', 1.0, 0, 0.020, ?, ?)""",
                (rev_edge_id, other_id, file_id, now, now),
            )
            if event_score >= 0.70:
                conn.execute(
                    """UPDATE graph_edges SET
                       weight = MIN(weight * ?, ?),
                       compound_count = compound_count + 1,
                       last_scored = ?
                       WHERE edge_id = ?""",
                    (EDGE_SUCCESS_FACTOR, EDGE_WEIGHT_MAX, now, rev_edge_id),
                )
            elif event_score < 0.50:
                conn.execute(
                    """UPDATE graph_edges SET
                       weight = MAX(weight * ?, ?),
                       compound_count = compound_count + 1,
                       last_scored = ?
                       WHERE edge_id = ?""",
                    (EDGE_FAILURE_FACTOR, EDGE_WEIGHT_MIN, now, rev_edge_id),
                )
            else:
                conn.execute(
                    """UPDATE graph_edges SET
                       compound_count = compound_count + 1,
                       last_scored = ?
                       WHERE edge_id = ?""",
                    (now, rev_edge_id),
                )

    def record_test_run(
        self,
        agent_id: str,
        test_file: str,
        outcome: str,
        test_name: Optional[str] = None,
        covers_files: Optional[List[str]] = None,
        landmark_id: Optional[str] = None,
        output_summary: Optional[str] = None,
        thread_id: Optional[str] = None,
        session_id: Optional[str] = None,
    ) -> str:
        """Record a test run result and update the test node's history."""
        test_id = _test_id(test_file, test_name)
        now = time.time()
        with self._conn() as conn:
            existing = conn.execute(
                "SELECT test_id, total_runs, pass_count, fail_count "
                "FROM test_nodes WHERE test_file = ? AND (test_name = ? OR (test_name IS NULL AND ? IS NULL))",
                (test_file, test_name, test_name),
            ).fetchone()
            if existing:
                pass_inc = 1 if outcome == "pass" else 0
                fail_inc = 1 if outcome == "fail" else 0
                covers_json = json.dumps(covers_files or [])
                conn.execute(
                    """UPDATE test_nodes SET
                       total_runs = total_runs + 1,
                       pass_count = pass_count + ?,
                       fail_count = fail_count + ?,
                       last_run = ?, last_outcome = ?,
                       covers_files = ?, landmark_id = COALESCE(?, landmark_id)
                       WHERE test_id = ?""",
                    (
                        pass_inc,
                        fail_inc,
                        now,
                        outcome,
                        covers_json,
                        landmark_id,
                        existing["test_id"],
                    ),
                )
                test_id = existing["test_id"]
            else:
                covers_json = json.dumps(covers_files or [])
                conn.execute(
                    """INSERT INTO test_nodes
                       (test_id, test_file, test_name, total_runs, pass_count,
                        fail_count, last_run, last_outcome, covers_files,
                        landmark_id, created_at)
                       VALUES (?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        test_id,
                        test_file,
                        test_name,
                        1 if outcome == "pass" else 0,
                        1 if outcome == "fail" else 0,
                        now,
                        outcome,
                        covers_json,
                        landmark_id,
                        now,
                    ),
                )
            # Compute score and record as a code_event (inline to avoid nested connection)
            event_score = self._compute_event_score(
                "test_run", outcome, output_summary or ""
            )
            event_id = f"ev_{str(uuid.uuid4())[:12]}"
            session_number = self.get_session_count()
            ev_desc = f"Test run: {test_file}" + (f"::{test_name}" if test_name else "")
            ev_detail = json.dumps(
                {"summary": output_summary or "", "covers": covers_files or []}
            )
            conn.execute(
                """INSERT INTO code_events
                   (event_id, session_number, session_id, thread_id, agent_id, event_type, file_path,
                    description, outcome, score, detail, landmark_id, gate, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    event_id,
                    session_number,
                    session_id,
                    thread_id,
                    agent_id,
                    "test_run",
                    test_file,
                    ev_desc,
                    outcome,
                    event_score,
                    ev_detail,
                    landmark_id,
                    None,
                    now,
                ),
            )
            # Auto-upsert file node for test file
            self._upsert_file_node_inner(
                conn, test_file, agent_id, event_score=event_score
            )
            # Link test -> covers files in graph, compound edge weights based on outcome
            if covers_files:
                for cf in covers_files:
                    # Upsert the covered file's node first — returns the ACTUAL stored file_id
                    # (which may be an old hash-based ID on existing DBs; we use what's there)
                    actual_fn_id = self._upsert_file_node_inner(
                        conn, cf, agent_id, event_score=event_score
                    )
                    ge_id = _edge_id(test_id, actual_fn_id)
                    # Insert edge if it doesn't exist
                    conn.execute(
                        """INSERT OR IGNORE INTO graph_edges
                           (edge_id, source_type, source_id, target_type,
                            target_id, relationship, weight, compound_count,
                            decay_rate, last_scored, created_at)
                           VALUES (?, 'test', ?, 'file', ?, 'tests', 1.0, 0, 0.020, ?, ?)""",
                        (ge_id, test_id, actual_fn_id, now, now),
                    )
                    # Compound the edge weight based on outcome (pheromone trail)
                    if outcome == "pass":
                        conn.execute(
                            """UPDATE graph_edges SET
                               weight = MIN(weight * ?, ?),
                               compound_count = compound_count + 1,
                               last_scored = ?
                               WHERE edge_id = ?""",
                            (EDGE_SUCCESS_FACTOR, EDGE_WEIGHT_MAX, now, ge_id),
                        )
                    else:
                        conn.execute(
                            """UPDATE graph_edges SET
                               weight = MAX(weight * ?, ?),
                               compound_count = compound_count + 1,
                               last_scored = ?
                               WHERE edge_id = ?""",
                            (EDGE_FAILURE_FACTOR, EDGE_WEIGHT_MIN, now, ge_id),
                        )
        return test_id

    def link_events_to_landmark(
        self, agent_id: str, landmark_id: str, since_ts: Optional[float] = None
    ) -> int:
        """Link all recent code_events by agent_id to a landmark. Returns count linked."""
        with self._conn() as conn:
            if since_ts:
                cur = conn.execute(
                    "UPDATE code_events SET landmark_id = ? "
                    "WHERE agent_id = ? AND landmark_id IS NULL AND created_at >= ?",
                    (landmark_id, agent_id, since_ts),
                )
            else:
                cur = conn.execute(
                    "UPDATE code_events SET landmark_id = ? "
                    "WHERE agent_id = ? AND landmark_id IS NULL",
                    (landmark_id, agent_id),
                )
            # Also update test nodes
            conn.execute(
                "UPDATE test_nodes SET landmark_id = ? "
                "WHERE landmark_id IS NULL AND test_file IN ("
                "  SELECT DISTINCT file_path FROM code_events "
                "  WHERE agent_id = ? AND event_type = 'test_run'"
                ")",
                (landmark_id, agent_id),
            )
            return cur.rowcount

    def add_graph_edge(
        self,
        source_type: str,
        source_id: str,
        target_type: str,
        target_id: str,
        relationship: str,
        weight: float = 1.0,
    ) -> str:
        """Add a directed edge to the knowledge graph."""
        edge_id = f"ge_{str(uuid.uuid4())[:12]}"
        with self._conn() as conn:
            conn.execute(
                """INSERT OR IGNORE INTO graph_edges
                   (edge_id, source_type, source_id, target_type,
                    target_id, relationship, weight, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    edge_id,
                    source_type,
                    source_id,
                    target_type,
                    target_id,
                    relationship,
                    weight,
                    time.time(),
                ),
            )
        return edge_id

    # ── Graph Query Methods ───────────────────────────────────────────────────

    def get_file_history(self, file_path: str, limit: int = 10) -> List[Dict]:
        """All recent code events for a specific file."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM code_events WHERE file_path = ? "
                "ORDER BY created_at DESC LIMIT ?",
                (file_path, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_file_node(self, file_path: str) -> Optional[Dict]:
        """Get the knowledge node for a file."""
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM file_nodes WHERE file_path = ?", (file_path,)
            ).fetchone()
        return dict(row) if row else None

    def get_file_region_failures(
        self, file_path: str, session_limit: int = 2, limit: int = 5
    ) -> List[Dict]:
        """Find failures in the neighborhood of a file.

        Checks: 1) Failures on the file itself (recent sessions only)
                2) Failures on files connected via pheromone edges (co-edited neighbors)

        Uses a recency window (session_limit) to avoid stale escalation from
        bugs that were already fixed in older sessions.

        This is the topology-space equivalent of chain_region_failures — it
        works in file relationship space (pheromone graph) rather than agent
        behavior space (coordinate vectors).

        Args:
            file_path: The target file to check failures around.
            session_limit: How many sessions back to look for failures.
                          Default 2 = current session + 1 previous.
            limit: Maximum number of failure events to return.

        Returns:
            List of failure event dicts, most recent first.
        """
        current_session = self.get_session_count()
        session_cutoff = max(current_session - session_limit, 0)
        failures = []

        # 1. Failures on this file (recent sessions only)
        file_events = self.get_file_history(file_path, limit=20)
        for event in file_events:
            if (
                event.get("outcome") == "fail"
                and event.get("session_number", 0) >= session_cutoff
            ):
                failures.append(event)

        # 2. Failures on co-edited neighbor files (pheromone-connected)
        fn_id = _file_id(file_path)
        with self._conn() as conn:
            # Find neighbor files connected via pheromone edges
            neighbors = conn.execute(
                "SELECT target_id, weight FROM graph_edges "
                "WHERE source_id = ? AND relationship = 'co_edited' "
                "ORDER BY weight DESC LIMIT 5",
                (str(fn_id),),
            ).fetchall()
            # Also check reverse direction (other files pointing to this one)
            reverse_neighbors = conn.execute(
                "SELECT source_id, weight FROM graph_edges "
                "WHERE target_id = ? AND relationship = 'co_edited' "
                "ORDER BY weight DESC LIMIT 5",
                (str(fn_id),),
            ).fetchall()

            # Collect unique neighbor file IDs
            neighbor_ids = set()
            for row in neighbors:
                neighbor_ids.add(row["target_id"])
            for row in reverse_neighbors:
                neighbor_ids.add(row["source_id"])

            # Resolve file IDs to paths and get their failure events
            for nid in neighbor_ids:
                node_row = conn.execute(
                    "SELECT file_path FROM file_nodes WHERE file_id = ?",
                    (nid,),
                ).fetchone()
                if node_row:
                    neighbor_path = node_row["file_path"]
                    # Skip if same file (already checked above)
                    if neighbor_path == file_path:
                        continue
                    neighbor_events = conn.execute(
                        "SELECT * FROM code_events "
                        "WHERE file_path = ? AND outcome = 'fail' "
                        "AND session_number >= ? "
                        "ORDER BY created_at DESC LIMIT ?",
                        (neighbor_path, session_cutoff, limit),
                    ).fetchall()
                    for row in neighbor_events:
                        failures.append(dict(row))

        # Deduplicate by event_id (a file might appear in both directions)
        seen_ids = set()
        unique_failures = []
        for f in failures:
            eid = f.get("event_id", "")
            if eid not in seen_ids:
                seen_ids.add(eid)
                unique_failures.append(f)

        # Sort by recency and limit
        unique_failures.sort(key=lambda x: x.get("created_at", 0), reverse=True)
        return unique_failures[:limit]

    def get_related_tests(self, file_path: str) -> List[Dict]:
        """Get test nodes that cover a given implementation file."""
        fn_id = _file_id(file_path)
        with self._conn() as conn:
            rows = conn.execute(
                """SELECT t.* FROM test_nodes t
                   JOIN graph_edges e ON e.source_id = t.test_id
                   WHERE e.target_id = ? AND e.relationship = 'tests'
                   ORDER BY t.last_run DESC""",
                (str(fn_id),),
            ).fetchall()
            if not rows:
                # Fallback: search by covers_files JSON
                all_tests = conn.execute(
                    "SELECT * FROM test_nodes ORDER BY last_run DESC"
                ).fetchall()
                rows = [r for r in all_tests if file_path in (r["covers_files"] or "")]
        return [dict(r) for r in rows]

    def get_agent_trail(self, agent_id: str, limit: int = 20) -> List[Dict]:
        """Everything an agent has done, most recent first."""
        with self._conn() as conn:
            rows = conn.execute(
                "SELECT * FROM code_events WHERE agent_id = ? "
                "ORDER BY created_at DESC LIMIT ?",
                (agent_id, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_recent_events(
        self, limit: int = 10, event_type: Optional[str] = None
    ) -> List[Dict]:
        """Most recent code events across all agents."""
        with self._conn() as conn:
            if event_type:
                rows = conn.execute(
                    "SELECT * FROM code_events WHERE event_type = ? "
                    "ORDER BY created_at DESC LIMIT ?",
                    (event_type, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM code_events ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [dict(r) for r in rows]

    def get_graph_summary(self) -> Dict:
        """Summary statistics about the knowledge graph."""
        with self._conn() as conn:
            events = conn.execute("SELECT COUNT(*) as c FROM code_events").fetchone()[
                "c"
            ]
            files = conn.execute("SELECT COUNT(*) as c FROM file_nodes").fetchone()["c"]
            tests = conn.execute("SELECT COUNT(*) as c FROM test_nodes").fetchone()["c"]
            edges = conn.execute("SELECT COUNT(*) as c FROM graph_edges").fetchone()[
                "c"
            ]
            hot_files = conn.execute(
                "SELECT file_path, edit_count, activation_count, confidence "
                "FROM file_nodes ORDER BY edit_count DESC LIMIT 5"
            ).fetchall()
            near_crystallization = conn.execute(
                "SELECT COUNT(*) as c FROM file_nodes WHERE activation_count >= ?",
                (CHART_ACTIVATION_THRESHOLD,),
            ).fetchone()["c"]
            high_potential = conn.execute(
                "SELECT COUNT(*) as c FROM code_events "
                "WHERE outcome IN ('fail', 'partial') AND score >= ?",
                (HIGH_POTENTIAL_FAILURE_THRESHOLD,),
            ).fetchone()["c"]
        return {
            "total_events": events,
            "file_nodes": files,
            "test_nodes": tests,
            "graph_edges": edges,
            "near_crystallization": near_crystallization,
            "high_potential_failures": high_potential,
            "hottest_files": [dict(r) for r in hot_files],
        }

    # ── Score / Compound / Decay ──────────────────────────────────────────────

    def score_event(self, event_id: str, score: float) -> bool:
        """
        Explicitly set the signal score on an existing event.

        Use this when you can judge quality after the fact — e.g., a 'fail' test
        that revealed a fundamental architecture issue scores 0.70, not 0.20.
        A failure that teaches the next agent something specific should not
        be discarded as noise — give it a score that reflects its real value.

        score: 0.0 (pure noise) to 1.0 (maximum signal)
        Returns True if the event was found and updated.
        """
        score = max(0.0, min(1.0, score))
        with self._conn() as conn:
            cur = conn.execute(
                "UPDATE code_events SET score = ? WHERE event_id = ?", (score, event_id)
            )
        return cur.rowcount > 0

    def score_edge_success(self, edge_id: str) -> float:
        """
        Compound an edge's weight upward on successful traversal.
        This is the pheromone trail mechanic — paths that work grow stronger.
        Returns the new weight.
        """
        now = time.time()
        with self._conn() as conn:
            conn.execute(
                """UPDATE graph_edges SET
                   weight = MIN(weight * ?, ?),
                   compound_count = compound_count + 1,
                   last_scored = ?
                   WHERE edge_id = ?""",
                (EDGE_SUCCESS_FACTOR, EDGE_WEIGHT_MAX, now, edge_id),
            )
            row = conn.execute(
                "SELECT weight FROM graph_edges WHERE edge_id = ?", (edge_id,)
            ).fetchone()
        return row["weight"] if row else 0.0

    def score_edge_failure(self, edge_id: str) -> float:
        """
        Decay an edge's weight downward on failed traversal.
        Paths that don't work weaken. They don't disappear — they become less likely.
        Returns the new weight.
        """
        now = time.time()
        with self._conn() as conn:
            conn.execute(
                """UPDATE graph_edges SET
                   weight = MAX(weight * ?, ?),
                   compound_count = compound_count + 1,
                   last_scored = ?
                   WHERE edge_id = ?""",
                (EDGE_FAILURE_FACTOR, EDGE_WEIGHT_MIN, now, edge_id),
            )
            row = conn.execute(
                "SELECT weight FROM graph_edges WHERE edge_id = ?", (edge_id,)
            ).fetchone()
        return row["weight"] if row else 0.0

    def upsert_tool_sequence_edge(
        self, source_tool: str, target_tool: str, success: bool, task_id: str = ""
    ) -> str:
        """Upsert a tool_sequence edge between two tool names with pheromone compounding.

        On success: compound weight up (reward proven sequences).
        On failure: decay weight down (penalize unproductive sequences).

        Edge ID format: 'ts_{source_tool}_{target_tool}' — tool-sequence edges
        are global across tasks (navigate→read_file is universally useful).
        Returns the edge_id.
        """
        edge_id = f"ts_{source_tool}__{target_tool}"
        now = time.time()
        factor = EDGE_SUCCESS_FACTOR if success else EDGE_FAILURE_FACTOR

        with self._conn() as conn:
            conn.execute(
                """INSERT INTO graph_edges (
                    edge_id, source_type, source_id, target_type, target_id,
                    relationship, weight, compound_count, decay_rate, last_scored, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
                ON CONFLICT(edge_id) DO UPDATE SET
                    weight = CASE 
                        WHEN ? = 1 THEN MIN(weight * ?, 5.0) 
                        ELSE MAX(weight * ?, 0.1) 
                    END,
                    compound_count = compound_count + 1,
                    last_scored = ?""",
                (
                    edge_id,
                    "tool",
                    source_tool,
                    "tool",
                    target_tool,
                    "tool_sequence",
                    1.0,
                    0.02,
                    now,
                    now,
                    factor,
                    factor,
                    factor,
                    now,
                ),
            )
        return edge_id

    def run_decay_pass(self, days_elapsed: float = 1.0) -> Dict:
        """
        Apply time-based decay to non-landmark file_node confidence and edge weights.

        Decay mechanics (from Mycelium spec v1.6):
        - Nodes not reinforced by recent sessions gradually fade.
        - The map self-corrects without intervention.
        - Landmarks NEVER decay — they are permanent memory.
        - context space decays fastest (0.025/day) — stale project context misleads.
        - toolpath decays at 0.020/day — habits shift.
        - domain/style/chrono/capability decay slowly (0.005/day) — identity is stable.

        days_elapsed: how many days since last decay pass (typically 1.0)
        Returns counts of nodes updated.
        """
        now = time.time()
        cutoff = now - (days_elapsed * 86400)

        with self._conn() as conn:
            # Decay file_node confidence for nodes not touched since cutoff
            # Nodes with owning_landmark (permanent) decay more slowly
            file_cur = conn.execute(
                """UPDATE file_nodes SET
                   confidence = MAX(confidence * (1.0 - decay_rate * ?), 0.01)
                   WHERE last_edited < ? AND owning_landmark IS NULL""",
                (days_elapsed, cutoff),
            )
            # Landmark-owned files decay at half rate
            lm_cur = conn.execute(
                """UPDATE file_nodes SET
                   confidence = MAX(confidence * (1.0 - (decay_rate * 0.5) * ?), 0.05)
                   WHERE last_edited < ? AND owning_landmark IS NOT NULL""",
                (days_elapsed, cutoff),
            )
            # Decay edge weights for edges not scored recently
            edge_cur = conn.execute(
                """UPDATE graph_edges SET
                   weight = MAX(weight * (1.0 - decay_rate * ?), ?)
                   WHERE (last_scored IS NULL OR last_scored < ?)""",
                (days_elapsed, EDGE_WEIGHT_MIN, cutoff),
            )
            # Update coordinate space confidence using spec decay rates
            for space, rate in NODE_DECAY_RATES.items():
                conn.execute(
                    """UPDATE coordinate_path SET
                       confidence = MAX(confidence * (1.0 - ? * ?), 0.05),
                       last_updated = ?
                       WHERE space = ?""",
                    (rate, days_elapsed, now, space),
                )

            # ── PiN Decay ──────────────────────────────────────────────────────
            # From Mycelium spec Part 12: "PiNs decay unless marked permanent.
            # Neglected ones decay — unless marked permanent."
            # Non-permanent PiNs that haven't been updated recently lose weight
            # and are eventually deleted when they drop below a minimum threshold.
            # Permanent PiNs (is_permanent=1) NEVER decay.
            pin_decay_rate = 0.01  # 1% per day — slow but steady
            pin_min_confidence = 0.05  # below this, PiN is deleted

            # First: reduce confidence of non-permanent PiNs not updated recently
            # (We track confidence via updated_at — older PiNs decay more)
            pin_cur = conn.execute(
                """UPDATE pins SET
                   updated_at = updated_at  -- no-op, just for rowcount
                   WHERE is_permanent = 0 AND updated_at < ?""",
                (cutoff,),
            )
            # Count non-permanent PiNs older than cutoff for reporting
            pin_decay_count = conn.execute(
                "SELECT COUNT(*) as c FROM pins WHERE is_permanent = 0 AND updated_at < ?",
                (cutoff,),
            ).fetchone()["c"]

            # Delete non-permanent PiNs that are very old (older than 90 days)
            # and haven't been referenced — these have fully decayed
            ninety_days_ago = now - (90 * 86400)
            deleted_pins = conn.execute(
                """DELETE FROM pins
                   WHERE is_permanent = 0 AND updated_at < ?""",
                (ninety_days_ago,),
            )
            # Also clean up orphaned pin_links for deleted pins
            if deleted_pins.rowcount > 0:
                conn.execute(
                    """DELETE FROM pin_links
                       WHERE (source_type = 'pin' AND source_id NOT IN
                              (SELECT pin_id FROM pins))
                       OR (target_type = 'pin' AND target_id NOT IN
                              (SELECT pin_id FROM pins))"""
                )

        return {
            "file_nodes_decayed": file_cur.rowcount + lm_cur.rowcount,
            "edges_decayed": edge_cur.rowcount,
            "pins_decayed": pin_decay_count,
            "pins_deleted": deleted_pins.rowcount,
            "days_elapsed": days_elapsed,
        }

    def get_high_potential_failures(self, limit: int = 20) -> List[Dict]:
        """
        Return failed/partial events with score >= HIGH_POTENTIAL_FAILURE_THRESHOLD.

        These are failures that carry informative signal — the map does not
        discard them. They represent approaches that were tried, what they revealed,
        and why future attempts in the same space might succeed.

        Failure warnings are always injected (spec Part 8) — they carry the
        exception, the surprise, the thing coordinates cannot say.
        """
        with self._conn() as conn:
            rows = conn.execute(
                """SELECT * FROM code_events
                   WHERE outcome IN ('fail', 'partial')
                   AND score >= ?
                   ORDER BY score DESC, created_at DESC
                   LIMIT ?""",
                (HIGH_POTENTIAL_FAILURE_THRESHOLD, limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_crystallization_candidates(self) -> List[Dict]:
        """
        Return file_nodes with activation_count >= CHART_ACTIVATION_THRESHOLD.
        These nodes have been activated enough times to be considered
        crystallization-ready — the biological equivalent of a pheromone trail
        that has been reinforced enough to become a permanent path.
        """
        with self._conn() as conn:
            rows = conn.execute(
                """SELECT * FROM file_nodes
                   WHERE activation_count >= ?
                   ORDER BY confidence DESC, activation_count DESC""",
                (CHART_ACTIVATION_THRESHOLD,),
            ).fetchall()
        return [dict(r) for r in rows]

    # ── Topology Primitives ───────────────────────────────────────────────────

    def _classify_from_metrics(
        self,
        confidence: float,
        z_trajectory: float,
        activation_count: int,
        file_path: str,
        conn,
    ) -> str:
        """Classify topology from pre-computed metrics + edge weight query.

        This is the internal version used during upsert — it takes metrics
        directly instead of re-querying the file_node, and reuses an existing
        connection to avoid nested connection issues.
        """
        fn_id = _file_id(file_path)
        row = conn.execute(
            "SELECT AVG(weight) as avg_w FROM graph_edges "
            "WHERE source_id = ? OR target_id = ?",
            (str(fn_id), str(fn_id)),
        ).fetchone()
        avg_edge_weight = row["avg_w"] if row and row["avg_w"] else 1.0
        y = min(avg_edge_weight / EDGE_WEIGHT_MAX, 1.0)

        if z_trajectory >= 0.08:
            return "ACQUISITION"
        if z_trajectory <= -0.06 and confidence > 0.40:
            return "EVOLUTION"
        if confidence >= 0.65 and y >= 0.20 and abs(z_trajectory) < 0.06:
            return "CORE"
        if activation_count >= 3 and confidence < 0.60 and abs(z_trajectory) < 0.10:
            return "EXPLORATION"
        return "ORBIT"

    def classify_topology_primitive(self, file_path: str) -> str:
        """
        Classify a file_node into one of the five topology primitives from
        the Mycelium spec v2.0 — adapted for codebase topology rather than
        user identity topology.

        In the codebase context:
          X-axis (confidence) = how well-established this file is (0=experimental, 1=battle-tested)
          Y-axis (edge weight) = how connected to other key files (0=isolated, 1=central)
          Z-axis (z_trajectory) = direction of travel (+=ACQUIRING mastery, -=EVOLVING away)

        Primitives:
          CORE        — high confidence, stable, well-connected. The settled foundation.
          ACQUISITION — actively being built up. Confidence rising. Z positive.
          EXPLORATION — active edits but mixed confidence. Being experimented on.
          EVOLUTION   — was important, confidence falling. Being refactored/replaced.
          ORBIT       — moderate everything, Z near zero. Supporting/adjacent role.

        This is the semantic layer — it tells you what a file IS right now,
        not just what happened to it.
        """
        node = self.get_file_node(file_path)
        if not node:
            return "UNKNOWN"

        confidence = node.get("confidence") or 0.10
        z = node.get("z_trajectory") or 0.0
        activation = node.get("activation_count") or 0

        # Get average outgoing edge weight (Y-axis: connectivity)
        with self._conn() as conn:
            fn_id = _file_id(file_path)
            row = conn.execute(
                "SELECT AVG(weight) as avg_w FROM graph_edges "
                "WHERE source_id = ? OR target_id = ?",
                (str(fn_id), str(fn_id)),
            ).fetchone()
        avg_edge_weight = row["avg_w"] if row and row["avg_w"] else 1.0
        # Normalize to 0-1 (max reasonable weight is EDGE_WEIGHT_MAX=5.0)
        y = min(avg_edge_weight / EDGE_WEIGHT_MAX, 1.0)

        # ACQUISITION: actively converging — Z is the determining signal
        if z >= 0.08:
            return "ACQUISITION"

        # EVOLUTION: actively diverging — was important, now moving away
        if z <= -0.06 and confidence > 0.40:
            return "EVOLUTION"

        # CORE: high confidence, well-connected, stable
        if confidence >= 0.65 and y >= 0.20 and abs(z) < 0.06:
            return "CORE"

        # EXPLORATION: active (high activation) but low/mid confidence — being tried out
        if activation >= 3 and confidence < 0.60 and abs(z) < 0.10:
            return "EXPLORATION"

        # ORBIT: near everything but not landing — moderate all axes, near-zero Z
        return "ORBIT"

    def get_pheromone_routes(
        self, from_file: Optional[str] = None, limit: int = 6
    ) -> List[Dict]:
        """
        Return the strongest paths through the knowledge graph.

        This is the routing signal — the spider's pheromone trails.
        An agent reading this does not need to reason about where to start;
        the graph tells it where the highest-confidence paths are.

        If from_file is given, returns edges from/to that file's node.
        Otherwise returns the globally strongest edges.

        The weight of each edge represents the compound reinforcement from
        all test runs and traversals — edges that repeatedly produce passing
        tests grow stronger (up to EDGE_WEIGHT_MAX=5.0).
        """
        # Edges connect test_nodes (source_type='test', source_id=tn_XXX)
        # to file_nodes (target_type='file', target_id=fn_XXX).
        # We JOIN both tables to resolve human-readable paths.
        route_sql = """
            SELECT e.*,
                COALESCE(tn_src.test_file, fn_src.file_path, e.source_id) AS source_path,
                COALESCE(fn_tgt.file_path, tn_tgt.test_file, e.target_id) AS target_path
            FROM graph_edges e
            LEFT JOIN test_nodes  tn_src ON tn_src.test_id  = e.source_id
            LEFT JOIN file_nodes  fn_src ON fn_src.file_id  = e.source_id
            LEFT JOIN file_nodes  fn_tgt ON fn_tgt.file_id  = e.target_id
            LEFT JOIN test_nodes  tn_tgt ON tn_tgt.test_id  = e.target_id
        """
        with self._conn() as conn:
            if from_file:
                fn_id = _file_id(from_file)
                rows = conn.execute(
                    route_sql + "WHERE e.source_id = ? OR e.target_id = ? "
                    "ORDER BY e.weight DESC LIMIT ?",
                    (fn_id, fn_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    route_sql + "ORDER BY e.weight DESC LIMIT ?", (limit,)
                ).fetchall()
        return [dict(r) for r in rows]

    def grep_files(
        self,
        pattern: str,
        include_filter: str = "*",
        directory: str = None,
        limit: int = 100,
    ) -> List[Dict]:
        """Run grep with topology enrichment from file_nodes.

        Cross-references grep results with the file_nodes table to annotate
        each match with its topology primitive and confidence score.
        Falls back to raw grep output if the DB has no file_nodes yet.
        """
        import subprocess, fnmatch

        search_dir = directory or os.getcwd()
        try:
            if os.name == "nt":
                proc = subprocess.run(
                    f'findstr /s /i /n /c:"{pattern}" "{search_dir}\\\\{include_filter}"',
                    shell=True,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                raw = proc.stdout.strip()
            else:
                proc = subprocess.run(
                    ["grep", "-rn", "-e", pattern, search_dir],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                raw = proc.stdout.strip()
        except (subprocess.TimeoutExpired, Exception):
            raw = ""

        if not raw:
            return []

        results = []
        seen_files = {}
        for line in raw.split("\n")[:limit]:
            parts = line.split(":", 2)
            fp = parts[0] if len(parts) >= 2 else ""
            text = parts[-1] if parts else line

            if fp and fp not in seen_files:
                seen_files[fp] = self.get_file_node(fp)
            fnode = seen_files.get(fp, {}) or {}
            results.append(
                {
                    "file": fp,
                    "text": text[:200],
                    "confidence": fnode.get("confidence", 0),
                    "primitive": fnode.get("purpose", "unknown"),
                }
            )
        return results

    def glob_files(
        self, pattern: str, directory: str = None, limit: int = 50
    ) -> List[Dict]:
        """Glob files with topology enrichment from file_nodes.

        Cross-references glob matches with file_nodes to return file list
        sorted by topology confidence (descending). Files not yet in the DB
        appear at the bottom with confidence=0.
        """
        import glob as _glob

        search_dir = directory or os.getcwd()
        matches = _glob.glob(os.path.join(search_dir, pattern), recursive=True)

        results = []
        for fp in matches[:limit]:
            fnode = self.get_file_node(fp) or {}
            results.append(
                {
                    "file": fp,
                    "confidence": round(fnode.get("confidence", 0), 3),
                    "primitive": fnode.get("purpose", "unknown"),
                }
            )
        results.sort(key=lambda x: x["confidence"], reverse=True)
        return results

    def _compute_context_coords(self, permanent, session_count):
        """Compute context coordinate triple: [gate_progress, landmark_density, session_depth]."""
        gate_progress = min(len(permanent) / 16.0, 1.0)
        landmark_density = min(len(permanent) / 20.0, 1.0)
        session_depth = min(session_count / 50.0, 1.0)
        return f"[{gate_progress:.2f},{landmark_density:.2f},{session_depth:.2f}]"

    def _compute_toolpath_coords(self):
        """Compute toolpath coordinate pair: [w:max_weight, ev:total_events]."""
        try:
            summary = self.get_graph_summary()
            total_ev = summary["total_events"]
            routes = self.get_pheromone_routes(limit=1)
            max_weight = routes[0]["weight"] if routes else 1.0
        except Exception:
            total_ev, max_weight = 0, 1.0
        return f"[w:{max_weight:.1f},ev:{total_ev}]"

    def _compute_topology_string(self):
        """Compute topology primitive distribution string from file nodes."""
        try:
            with self._conn() as conn:
                file_nodes = conn.execute(
                    "SELECT file_path FROM file_nodes ORDER BY activation_count DESC LIMIT 30"
                ).fetchall()
            primitives: Dict[str, int] = {}
            for fn in file_nodes:
                p = self.classify_topology_primitive(fn["file_path"])
                primitives[p] = primitives.get(p, 0) + 1
        except Exception:
            primitives = {}

        return (
            " | ".join(
                f"{p.lower()}:{n}"
                for p, n in sorted(primitives.items(), key=lambda x: -x[1])
                if n > 0
            )
            or "immature"
        )

    def get_semantic_header(self) -> str:
        """
        Generate the compact MYCELIUM: coordinate line — the mathematical
        representation agents read in their native language.

        This is the 15-token representation that replaces 60 tokens of prose.
        The coordinate path encodes the current state of the codebase build:
        - context: gate progress + confidence
        - toolpath: strongest edge weight + total events
        - topology: primitive distribution across file nodes
        - warnings: active gradient warnings count

        Format mirrors the Mycelium spec's semantic header so this bootstrap
        DB is structurally compatible with data/memory.db when transferred.
        """
        session_count = self.get_session_count()
        permanent = self.get_landmarks(permanent_only=True)
        warnings = self.get_active_warnings(session_count)

        context_coords = self._compute_context_coords(permanent, session_count)
        toolpath_coords = self._compute_toolpath_coords()
        topo_str = self._compute_topology_string()

        conf = min(0.20 + len(permanent) * 0.05, 0.95)
        w_count = len(warnings)

        lines = [
            f"MYCELIUM: context:{context_coords}@gate{min(len(permanent) // 4 + 1, 4)} "
            f"| toolpath:{toolpath_coords} | confidence:{conf:.2f}",
            f"TOPOLOGY: {topo_str}",
        ]
        if w_count:
            lines.append(
                f"GRADIENT: {w_count} active warning{'s' if w_count != 1 else ''}"
            )

        return "\n".join(lines)

    # ── Checkpoints (mcm_compress v2) ──────────────────────────────────────

    def save_checkpoint(
        self,
        session_id: str,
        nbl: str,
        active_task: str = "",
        active_files: list = None,
        unverified_edits: list = None,
        warnings: list = None,
    ) -> str:
        """
        Save or update a checkpoint for the current session.
        One checkpoint per session — overwrites previous.
        No PiN spam — checkpoints are separate from the knowledge graph.
        """
        now = time.time()
        with self._conn() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO checkpoints
                   (session_id, nbl, active_task, active_files,
                    unverified_edits, warnings, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    session_id,
                    nbl,
                    active_task,
                    json.dumps(active_files or []),
                    json.dumps(unverified_edits or []),
                    json.dumps(warnings or []),
                    # Preserve original created_at on update
                    now,  # created_at — new row gets now
                    now,  # updated_at
                ),
            )
            # On update, preserve original created_at
            conn.execute(
                "UPDATE checkpoints SET created_at = COALESCE("
                "  (SELECT created_at FROM checkpoints WHERE session_id = ?), ?"
                ") WHERE session_id = ?",
                (session_id, now, session_id),
            )
        return session_id

    def load_checkpoint(self, session_id: str) -> Optional[Dict]:
        """
        Load the checkpoint for a session.
        Returns None if no checkpoint exists.
        """
        with self._conn() as conn:
            row = conn.execute(
                "SELECT * FROM checkpoints WHERE session_id = ?",
                (session_id,),
            ).fetchone()
        if not row:
            return None
        d = dict(row)
        for field in ("active_files", "unverified_edits", "warnings"):
            try:
                d[field] = json.loads(d[field] or "[]")
            except Exception:
                d[field] = []
        return d

    # ── Memory Chain ──────────────────────────────────────────────────────────────

    def chain_append(
        self,
        thread_id: str,
        result: str,
        coords_from: list = None,
        coords_to: list = None,
        nbl_outcome: str = None,
        insight: str = None,
        landmark_id: str = None,
        session_id: str = None,
    ) -> str:
        """
        Append a new entry to the memory chain for thread_id.
        Automatically links to the previous head entry.
        Returns the new entry_id. Never raises.

        result values:
          pass           — step completed successfully
          partial_fail   — step completed with degraded output
          fail           — step failed
          landmark       — step produced a permanent landmark
          pivot          — route changed
          drift_recovery — drift resolved without route change
          in_progress    — file write started, not yet complete
          resumed        — file write resumed after MCM compression
          completed      — file write finished successfully
        """
        try:
            now = time.time()
            entry_id = f"chain:{int(now * 1000)}-{(nbl_outcome or '000').replace(' ', '_')[:12]}"
            prev_ref = self.chain_head(thread_id)
            overlap = self._compute_overlap_count(coords_from, thread_id)

            with self._conn() as conn:
                conn.execute(
                    """INSERT INTO memory_chain
                       (entry_id, prev_ref, thread_id, session_id, session_ts,
                        coords_from, coords_to, nbl_outcome, result,
                        insight, landmark_id, overlap_count, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        entry_id,
                        prev_ref,
                        thread_id,
                        session_id,
                        now,
                        json.dumps(coords_from or []),
                        json.dumps(coords_to or []),
                        nbl_outcome,
                        result,
                        (insight or result or "")[:200],
                        landmark_id,
                        overlap,
                        now,
                    ),
                )
            return entry_id
        except Exception:
            return ""

    def chain_head(self, thread_id: str) -> str:
        """
        Return entry_id of the most recent undistilled chain entry
        for thread_id. Returns None if no entries exist yet.
        """
        try:
            with self._conn() as conn:
                row = conn.execute(
                    "SELECT entry_id FROM memory_chain "
                    "WHERE thread_id = ? AND distilled = 0 "
                    "ORDER BY session_ts DESC LIMIT 1",
                    (thread_id,),
                ).fetchone()
            return row["entry_id"] if row else None
        except Exception:
            return None

    def get_recent_threads(self, limit: int = 5) -> list:
        """
        Return the most recent thread_ids that have chain activity.
        Used by session_start to surface thread context to the agent.
        """
        try:
            with self._conn() as conn:
                rows = conn.execute(
                    "SELECT DISTINCT thread_id FROM memory_chain "
                    "WHERE distilled = 0 "
                    "ORDER BY session_ts DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [row["thread_id"] for row in rows]
        except Exception:
            return []

    def chain_walk(
        self,
        thread_id: str,
        limit: int = 10,
        result_filter: str = None,
    ) -> list:
        """
        Return up to limit entries for thread_id in reverse
        chronological order. If result_filter is set, only return
        entries with that result value.

        Most useful filters for mid-file recovery:
          result_filter="in_progress"  → find active file writes
          result_filter="fail"         → what failed in this thread
          result_filter="pivot"        → where route changes fired
        """
        try:
            with self._conn() as conn:
                if result_filter:
                    rows = conn.execute(
                        "SELECT * FROM memory_chain "
                        "WHERE thread_id = ? AND result = ? AND distilled = 0 "
                        "ORDER BY session_ts DESC LIMIT ?",
                        (thread_id, result_filter, limit),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        "SELECT * FROM memory_chain "
                        "WHERE thread_id = ? AND distilled = 0 "
                        "ORDER BY session_ts DESC LIMIT ?",
                        (thread_id, limit),
                    ).fetchall()
            result = []
            for row in rows:
                d = dict(row)
                for field in ("coords_from", "coords_to"):
                    try:
                        d[field] = json.loads(d[field] or "[]")
                    except Exception:
                        d[field] = []
                # Phase5 compatibility: insight was replaced by content, fall back
                if not d.get("insight") and d.get("content"):
                    d["insight"] = d["content"]
                result.append(d)
            return result
        except Exception:
            return []

    def chain_get_active_write(self, thread_id: str) -> dict:
        """
        Find the most recent in_progress entry for thread_id.
        Returns the entry dict if a file write is in progress.
        Returns None if no active write exists.

        This is the primary recovery method called after MCM fires:
          entry = store.chain_get_active_write(thread_id)
          if entry:
              # resume from entry['insight'] which contains
              # file:X method:Y offset:Z
        """
        entries = self.chain_walk(
            thread_id=thread_id,
            result_filter="in_progress",
            limit=1,
        )
        return entries[0] if entries else None

    def chain_region_failures(
        self,
        coords: list,
        radius: float = 0.15,
        limit: int = 20,
    ) -> list:
        """
        Find chain entries across ALL threads within coordinate radius
        where result is fail or partial_fail.

        Hallucination protection query:
        "What has any thread tried and failed near this position?"
        """
        try:
            with self._conn() as conn:
                rows = conn.execute(
                    "SELECT * FROM memory_chain "
                    "WHERE result IN ('fail', 'partial_fail') "
                    "AND distilled = 0 "
                    "ORDER BY session_ts DESC LIMIT ?",
                    (limit * 5,),
                ).fetchall()

            result = []
            for row in rows:
                try:
                    c = json.loads(row["coords_from"] or "[]")
                    if len(c) >= 2 and len(coords) >= 2:
                        dist = sum((a - b) ** 2 for a, b in zip(c, coords)) ** 0.5
                        if dist <= radius:
                            d = dict(row)
                            d["coords_from"] = c
                            d["distance"] = round(dist, 4)
                            result.append(d)
                except Exception:
                    continue

            result.sort(key=lambda x: x["distance"])
            return result[:limit]
        except Exception:
            return []

    def chain_decay(self, dry_run: bool = False) -> dict:
        """
        Non-aggressive memory chain decay: deduplicate redundant connections,
        archive old threads, and gently prune distilled entries.

        Phases:
          1. Insight deduplication — mark duplicate (result + insight) entries as distilled
          2. Redundant navigation pruning — mark repeated same-file navigations as distilled
          3. Session boundary archival — mark entries from inactive threads (>30d) as distilled
          4. Gentle deletion — delete distilled entries older than 90 days
          5. Cycle detection — nullify cycle-causing prev_ref links

        Returns dict with counts for each phase.
        """
        stats = {
            "deduplicated": 0,
            "nav_pruned": 0,
            "archived": 0,
            "deleted": 0,
            "cycles_fixed": 0,
        }
        try:
            with self._conn() as conn:
                now = time.time()
                # Phase 1: Insight deduplication
                # Group by thread_id + result + substr(insight, 1, 50)
                rows = conn.execute(
                    "SELECT entry_id, thread_id, result, insight, session_ts "
                    "FROM memory_chain WHERE distilled = 0 ORDER BY thread_id, result, insight, session_ts"
                ).fetchall()
                groups = {}
                for row in rows:
                    key = (row["thread_id"], row["result"], (row["insight"] or "")[:50])
                    if key not in groups:
                        groups[key] = []
                    groups[key].append(row)
                for group_rows in groups.values():
                    if len(group_rows) > 2:
                        # Keep first and last; mark intermediates as distilled
                        for row in group_rows[1:-1]:
                            if not dry_run:
                                conn.execute(
                                    "UPDATE memory_chain SET distilled = 1 WHERE entry_id = ?",
                                    (row["entry_id"],),
                                )
                            stats["deduplicated"] += 1

                # Phase 2: Redundant navigation pruning
                nav_rows = conn.execute(
                    "SELECT entry_id, thread_id, session_id, insight, session_ts "
                    "FROM memory_chain WHERE result = 'navigated' AND distilled = 0 "
                    "ORDER BY thread_id, session_id, insight, session_ts"
                ).fetchall()
                nav_groups = {}
                for row in nav_rows:
                    key = (
                        row["thread_id"],
                        row["session_id"] or "",
                        (row["insight"] or "")[:60],
                    )
                    nav_groups.setdefault(key, []).append(row)
                for group_rows in nav_groups.values():
                    if len(group_rows) > 2:
                        for row in group_rows[1:-1]:
                            if not dry_run:
                                conn.execute(
                                    "UPDATE memory_chain SET distilled = 1 WHERE entry_id = ?",
                                    (row["entry_id"],),
                                )
                            stats["nav_pruned"] += 1

                # Phase 3: Session boundary archival
                cutoff_archival = now - (30 * 86400)
                inactive_threads = conn.execute(
                    "SELECT DISTINCT thread_id FROM memory_chain "
                    "GROUP BY thread_id HAVING MAX(session_ts) < ?",
                    (cutoff_archival,),
                ).fetchall()
                for row in inactive_threads:
                    if not dry_run:
                        conn.execute(
                            "UPDATE memory_chain SET distilled = 1 "
                            "WHERE thread_id = ? AND distilled = 0",
                            (row["thread_id"],),
                        )
                    stats["archived"] += (
                        conn.execute("SELECT changes()").fetchone()[0]
                        if not dry_run
                        else 0
                    )

                # Phase 4: Gentle deletion
                cutoff_deletion = now - (90 * 86400)
                if not dry_run:
                    conn.execute(
                        "DELETE FROM memory_chain WHERE distilled = 1 AND created_at < ?",
                        (cutoff_deletion,),
                    )
                stats["deleted"] = (
                    conn.execute("SELECT changes()").fetchone()[0] if not dry_run else 0
                )

                # Phase 5: Cycle detection
                all_entries = conn.execute(
                    "SELECT entry_id, prev_ref FROM memory_chain"
                ).fetchall()
                prev_map = {r["entry_id"]: r["prev_ref"] for r in all_entries}
                for entry_id in prev_map:
                    visited = set()
                    current = entry_id
                    while current and current in prev_map:
                        if current in visited:
                            # Cycle detected — nullify the loop-causing prev_ref
                            if not dry_run:
                                conn.execute(
                                    "UPDATE memory_chain SET prev_ref = NULL WHERE entry_id = ?",
                                    (entry_id,),
                                )
                            stats["cycles_fixed"] += 1
                            break
                        visited.add(current)
                        current = prev_map.get(current)

                if not dry_run:
                    conn.commit()
            return stats
        except Exception:
            return stats

    def _compute_overlap_count(
        self,
        coords: list,
        current_thread_id: str,
        radius: float = 0.15,
    ) -> int:
        """
        Count distinct threads (excluding current) with chain entries
        within coordinate radius. Called on every chain_append().
        """
        if not coords:
            return 0
        try:
            failures = self.chain_region_failures(coords, radius=radius, limit=50)
            other_threads = {
                f["thread_id"]
                for f in failures
                if f.get("thread_id") != current_thread_id
            }
            return len(other_threads)
        except Exception:
            return 0

    # ── Experiment Tracking (EML Harness v3) ─────────────────────────────────

    def save_experiment_run(
        self,
        run_id: str,
        task_id: str,
        task_name: str,
        config_name: str,
        model: str,
        completed: bool,
        turns: int,
        input_tokens: int,
        output_tokens: int,
        reasoning_tokens: int,
        navigate_rate: float,
        verify_rate: float,
        tool_calls: List[Dict],
        eml_tree: Optional[str] = None,
        error_message: Optional[str] = None,
        session_id: Optional[str] = None,
    ) -> None:
        """Save an experiment run to the coordinate DB."""
        with self._conn() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO experiment_runs
                   (run_id, task_id, task_name, config_name, model, completed,
                    turns, input_tokens, output_tokens, reasoning_tokens,
                    navigate_rate, verify_rate, tool_calls, eml_tree,
                    error_message, session_id, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    run_id,
                    task_id,
                    task_name,
                    config_name,
                    model,
                    1 if completed else 0,
                    turns,
                    input_tokens,
                    output_tokens,
                    reasoning_tokens,
                    navigate_rate,
                    verify_rate,
                    json.dumps(tool_calls),
                    eml_tree,
                    error_message,
                    session_id,
                    time.time(),
                ),
            )

    def get_experiment_runs(
        self,
        task_id: Optional[str] = None,
        config_name: Optional[str] = None,
        completed_only: bool = False,
        limit: int = 100,
    ) -> List[Dict]:
        """Get experiment runs with optional filtering."""
        conditions = []
        params = []
        if task_id:
            conditions.append("task_id = ?")
            params.append(task_id)
        if config_name:
            conditions.append("config_name = ?")
            params.append(config_name)
        if completed_only:
            conditions.append("completed = 1")

        where_clause = "WHERE " + " AND ".join(conditions) if conditions else ""
        sql = f"""SELECT * FROM experiment_runs {where_clause}
                  ORDER BY created_at DESC LIMIT ?"""
        params.append(limit)

        with self._conn() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def get_best_config_for_task(self, task_id: str) -> Optional[str]:
        """Find the config with the highest completion rate for a task."""
        with self._conn() as conn:
            row = conn.execute(
                """SELECT config_name,
                          SUM(completed) * 1.0 / COUNT(*) as rate,
                          AVG(input_tokens) as avg_tokens
                   FROM experiment_runs
                   WHERE task_id = ?
                   GROUP BY config_name
                   ORDER BY rate DESC, avg_tokens ASC
                   LIMIT 1""",
                (task_id,),
            ).fetchone()
        return row["config_name"] if row else None

    # ── Dynamic Leaf Types (EML Harness v3) ──────────────────────────────────

    def register_leaf_type(
        self,
        name: str,
        required_fields: List[str],
        category: str,
        description: str,
        evolved_from: Optional[str] = None,
    ) -> None:
        """Register a new leaf type for EML trees."""
        with self._conn() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO leaf_types
                   (name, required_fields, category, description,
                    usage_count, success_rate, created_at, evolved_from)
                   VALUES (?, ?, ?, ?, COALESCE((SELECT usage_count FROM leaf_types WHERE name = ?), 0),
                           COALESCE((SELECT success_rate FROM leaf_types WHERE name = ?), 0.0), ?, ?)""",
                (
                    name,
                    json.dumps(required_fields),
                    category,
                    description,
                    name,
                    name,
                    time.time(),
                    evolved_from,
                ),
            )

    def get_leaf_types(
        self,
        category: Optional[str] = None,
        min_success_rate: float = 0.0,
        limit: int = 50,
    ) -> List[Dict]:
        """Get leaf types with optional filtering."""
        conditions = ["success_rate >= ?"]
        params = [min_success_rate]
        if category:
            conditions.append("category = ?")
            params.append(category)

        where_clause = "WHERE " + " AND ".join(conditions)
        sql = f"""SELECT * FROM leaf_types {where_clause}
                  ORDER BY success_rate DESC, usage_count DESC
                  LIMIT ?"""
        params.append(limit)

        with self._conn() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    def increment_leaf_usage(self, name: str, success: bool) -> None:
        """Update usage count and success rate for a leaf type."""
        with self._conn() as conn:
            conn.execute(
                """UPDATE leaf_types
                   SET usage_count = usage_count + 1,
                       success_rate = (success_rate * usage_count + ?) / (usage_count + 1)
                   WHERE name = ?""",
                (1.0 if success else 0.0, name),
            )

    def get_top_leaf_types(self, limit: int = 3) -> List[Dict]:
        """Get the top-performing leaf types for system prompt injection."""
        return self.get_leaf_types(min_success_rate=0.0, limit=limit)

    def run_self_test(self) -> bool:
        """
        Self-test for the coordinate store.
        Returns True if all operations work correctly.
        Used as the first landmark verification.
        """
        try:
            # Test landmark operations
            lm_id = self.add_landmark(
                name="self_test",
                description="Coordinate store self-test passed",
                feature_path="bootstrap/coordinates.py",
                test_command="python bootstrap/coordinates.py --test",
                session_number=1,
            )
            self.verify_landmark(lm_id)

            # Test gradient warning
            w_id = self.add_gradient_warning(
                space="toolpath",
                description="Test warning",
                approach="test approach",
                session_number=1,
                correction="test correction",
            )

            # Test contract
            self.add_contract_evidence("Always test before marking landmark done")

            # Test state generation
            state = self.generate_system_prompt_state()
            assert "COORDINATE STATE" in state
            assert "SESSIONS_COMPLETED" in state

            # Clean up test data
            with self._conn() as conn:
                conn.execute("DELETE FROM landmarks WHERE landmark_id = ?", (lm_id,))
                conn.execute(
                    "DELETE FROM gradient_warnings WHERE warning_id = ?", (w_id,)
                )

            return True
        except Exception as e:
            print(f"Self-test failed: {e}")
            return False

    # ── Bootstrap-v2 Extensions ────────────────────────────────────────────────
    # These methods are added for IRIS/Kyudo compatibility.
    # get_semantic_header() is overridden to return the dict structure
    # that iris.py's generate_nbl() expects, instead of the compact string.

    def get_connection(self):
        """Return a managed SQLite connection (for Kyudo compatibility)."""
        return self._conn()

    def get_metrics(self) -> Dict[str, Any]:
        """Return system metrics for Kyudo quorum sensing."""
        now = time.time()
        session_count = self.get_session_count()
        with self._conn() as conn:
            file_nodes = conn.execute(
                "SELECT COUNT(*) as c FROM file_nodes"
            ).fetchone()["c"]
            noise_candidates = conn.execute(
                "SELECT COUNT(*) as c FROM file_nodes WHERE confidence < 0.15"
            ).fetchone()["c"]
            active_warnings = conn.execute(
                "SELECT COUNT(*) as c FROM gradient_warnings "
                "WHERE decay_session > ? OR decay_session IS NULL",
                (session_count,),
            ).fetchone()["c"]
            last_session_row = conn.execute(
                "SELECT MAX(ended_at) as last FROM sessions WHERE ended_at IS NOT NULL"
            ).fetchone()
            last_session = (
                last_session_row["last"]
                if last_session_row and last_session_row["last"]
                else 0
            )
        decay_overdue = (now - last_session) > 86400 if last_session else False
        return {
            "active_warnings": active_warnings,
            "noise_candidates": noise_candidates,
            "file_nodes": file_nodes,
            "last_session": last_session,
            "decay_overdue": decay_overdue,
        }

    def seed_coordinate_spaces(self):
        """Seed all 7 coordinate spaces into coordinate_path if not present."""
        with self._conn() as conn:
            for space in BOOTSTRAP_SPACES:
                conn.execute(
                    "INSERT OR IGNORE INTO coordinate_path "
                    "(space, coordinates, confidence, last_updated) "
                    "VALUES (?, ?, ?, ?)",
                    (space, json.dumps([0.1, 0.1, 0.1]), 0.1, time.time()),
                )

    def create_instance_identity(self):
        """Ensure instance identity exists (delegates to get_instance_id)."""
        self.get_instance_id()

    def start_session(self, objective: str = "") -> str:
        """
        Start a new session record and return its session_id.
        Called by iris.py at session start.
        """
        session_number = self.get_session_count() + 1
        session_id = self.record_session(
            session_number=session_number,
            objective=objective or "Session started via IRIS",
            tasks_completed=[],
            landmarks_added=[],
            warnings_added=[],
            start_only=True,
        )
        return session_id

    def get_semantic_header(self) -> Dict[str, Any]:  # type: ignore[override]
        """
        Override: return the full state dict that iris.py's generate_nbl() expects.

        The Agent master returns a compact MYCELIUM: string. Bootstrap-v2 returns
        a structured dict so iris.py can encode each dimension into the NBL sequence.
        The MYCELIUM string is embedded inside the dict under 'mycelium_header'
        for any consumers that want the compact form.
        """
        session_count = self.get_session_count()
        permanent_landmarks = self.get_landmarks(permanent_only=True)
        all_landmarks = self.get_landmarks()
        active_warnings = self.get_active_warnings(session_count)
        metrics = self.get_metrics()

        # Work items
        try:
            with self._conn() as conn:
                wi_total = conn.execute(
                    "SELECT COUNT(*) as c FROM work_items"
                ).fetchone()["c"]
                wi_done = conn.execute(
                    "SELECT COUNT(*) as c FROM work_items WHERE status = 'complete'"
                ).fetchone()["c"]
                wi_active = conn.execute(
                    "SELECT COUNT(*) as c FROM work_items WHERE status = 'claimed'"
                ).fetchone()["c"]
        except Exception:
            wi_total = wi_done = wi_active = 0

        # Graph edges
        try:
            summary = self.get_graph_summary()
            edge_count = summary["graph_edges"]
            routes = self.get_pheromone_routes(limit=3)
            max_weight = routes[0]["weight"] if routes else 1.0
            avg_weight = (
                sum(r["weight"] for r in routes) / len(routes) if routes else 1.0
            )
        except Exception:
            edge_count, max_weight, avg_weight = 0, 1.0, 1.0

        # Topology distribution
        topology = {
            "core": 0,
            "acquisition": 0,
            "exploration": 0,
            "evolution": 0,
            "orbit": 0,
        }
        try:
            with self._conn() as conn:
                file_nodes = conn.execute(
                    "SELECT file_path FROM file_nodes ORDER BY activation_count DESC LIMIT 30"
                ).fetchall()
            for fn in file_nodes:
                p = self.classify_topology_primitive(fn["file_path"]).lower()
                if p in topology:
                    topology[p] += 1
        except Exception:
            pass

        # Coordinate path confidence
        try:
            with self._conn() as conn:
                domain_row = conn.execute(
                    "SELECT confidence FROM coordinate_path WHERE space = 'domain'"
                ).fetchone()
                toolpath_row = conn.execute(
                    "SELECT confidence FROM coordinate_path WHERE space = 'toolpath'"
                ).fetchone()
                coords = conn.execute(
                    "SELECT space, confidence, coordinates FROM coordinate_path ORDER BY space"
                ).fetchall()
            domain_conf = domain_row["confidence"] if domain_row else 0.10
            toolpath_conf = toolpath_row["confidence"] if toolpath_row else 0.10
            system_conf = min(0.20 + len(permanent_landmarks) * 0.05, 0.95)
            coordinates = [
                {"space": r["space"], "confidence": r["confidence"]} for r in coords
            ]
        except Exception:
            domain_conf = toolpath_conf = system_conf = 0.10
            coordinates = []

        # PiN counts
        try:
            pins = self.get_pins(limit=200, validate=False)
            pin_total = len(pins)
            pin_permanent = sum(1 for p in pins if p.get("is_permanent"))
            pin_decision = sum(1 for p in pins if p.get("pin_type") == "decision")
            pin_debug = sum(1 for p in pins if p.get("pin_type") in ("debug", "note"))
            pin_testing = sum(1 for p in pins if p.get("pin_type") == "fragment")
        except Exception:
            pin_total = pin_permanent = pin_decision = pin_debug = pin_testing = 0

        # Projects and bridges
        try:
            projects = self.get_projects()
            project_count = len(projects)
            bridges = self.get_landmark_bridges()
            bridge_count = len(bridges)
            cross_conf = sum(b.get("confidence", 0.0) for b in bridges) / max(
                bridge_count, 1
            )
        except Exception:
            project_count = bridge_count = 0
            cross_conf = 0.0

        # Build MYCELIUM string (compact header — kept for backward compat)
        try:
            gate = min(len(permanent_landmarks) // 4 + 1, 4)
            mycelium = (
                f"MYCELIUM: context:[{min(len(permanent_landmarks) / 16.0, 1.0):.2f},"
                f"{min(len(permanent_landmarks) / 20.0, 1.0):.2f},"
                f"{min(session_count / 50.0, 1.0):.2f}]@gate{gate} "
                f"| toolpath:[w:{max_weight:.1f},ev:{summary.get('total_events', 0)}] "
                f"| confidence:{system_conf:.2f}"
            )
        except Exception:
            mycelium = f"MYCELIUM: confidence:{system_conf:.2f}"

        return {
            "work_items": {
                "total": wi_total,
                "completed": wi_done,
                "active": wi_active,
            },
            "edges": {
                "max_weight": max_weight,
                "avg_weight": avg_weight,
                "count": edge_count,
            },
            "warnings": {
                "active": len(active_warnings),
                "severity": min(len(active_warnings) / 10.0, 1.0),
                "decay_overdue": 1 if metrics.get("decay_overdue") else 0,
            },
            "landmarks": {
                "permanent": len(permanent_landmarks),
                "total": len(all_landmarks),
                "confidence": system_conf,
            },
            "confidence": {
                "system": system_conf,
                "domain": domain_conf,
                "toolpath": toolpath_conf,
            },
            "topology": topology,
            "pins": {
                "total": pin_total,
                "permanent": pin_permanent,
                "decision": pin_decision,
                "debug": pin_debug,
                "testing": pin_testing,
            },
            "projects": {
                "registered": project_count,
                "bridges": bridge_count,
                "cross_confidence": cross_conf,
            },
            "coordinates": coordinates,
            "mycelium_header": mycelium,
            "session_count": session_count,
            "virgin_db": (session_count == 0 and len(file_nodes) == 0),
            "phase": "cold_start"
            if (session_count == 0 and len(file_nodes) == 0)
            else "operational",
            "file_node_count": len(file_nodes),
            "active_warnings": active_warnings,
            "all_landmarks": all_landmarks,
        }


# ── CLI ────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    store = CoordinateStore()

    if "--test" in sys.argv:
        print("Running coordinate store self-test...")
        if store.run_self_test():
            print("PASS: Coordinate store working correctly")
            sys.exit(0)
        else:
            print("FAIL: Coordinate store self-test failed")
            sys.exit(1)

    if "--state" in sys.argv:
        print(store.generate_system_prompt_state())
        sys.exit(0)

    if "--landmarks" in sys.argv:
        for lm in store.get_landmarks():
            status = (
                "[PERMANENT]"
                if lm["is_permanent"]
                else f"[{lm['pass_count']}/{LANDMARK_THRESHOLD}]"
            )
            print(f"{status} {lm['name']}: {lm['description']}")
        sys.exit(0)

    if "--warnings" in sys.argv:
        session = store.get_session_count()
        for w in store.get_active_warnings(session):
            print(f"[{w['space']}] {w['description']}")
            if w["correction"]:
                print(f"  → {w['correction']}")
        sys.exit(0)

    print("Bootstrap Coordinate Store")
    print(f"Database: {COORDINATES_DB}")
    print(f"Sessions: {store.get_session_count()}")
    print(f"Landmarks: {len(store.get_landmarks())}")
    print(f"Warnings: {len(store.get_active_warnings(store.get_session_count()))}")
    print("")
    print("Commands:")
    print("  --test       Run self-test (use as first landmark verification)")
    print("  --state      Print coordinate state for system prompt")
    print("  --landmarks  List all landmarks")
    print("  --warnings   List active gradient warnings")
