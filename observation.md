CustomizeMCM — Mid-File Compression Spec
Model Context Memory: Lossless Resume From Coordinate State
Experiment Spec · For Agent Use
IRIS / Torus Network · April 2026

What This Spec Is For
This spec gives you everything you need to implement lossless mid-file
compression using coordinate anchors. You are working on a live system
that has already demonstrated token spend reversal ($3.10 → $2.73) using
MCM compression. This spec extends that result to solve one remaining
problem: resuming a file write after MCM fires without hallucination or
dropped output.
Read this entire document before writing any code.

The Problem You Are Solving
When MCM fires mid-file write, the agent needs to answer:

"Where exactly was I, and what was I building toward?"

Current state: MCM compresses context correctly. The DB has coordinate
state. But neither tells the agent its position inside a specific file
at a specific moment. Without that, the agent guesses. Guessing mid-file
produces one of three failure modes:

Repeated output (writes what it already wrote)
Skipped sections (misses a method or block)
Intent drift (continues but deviates from original design)

The fix is two database operations that take the guessing out entirely.

The Two Operations Required
Operation 1 — Thread ID Stamping
Three ALTER TABLE statements. Run once against coordinates.db.
Adds thread lineage tracking to existing tables.
Operation 2 — Chain Entry on File Write Start
One chain_append() call before any file write begins.
Records the exact file, method, and position as a coordinate anchor.
When MCM fires, this entry is the resume address.
That is the entire implementation. No router. No speculative routes.
No TrailingDirector. Two operations.

Phase 0 — Database Migration
Run once. If columns already exist, SQLite will error — skip those lines.
bashsqlite3 bootstrap/coordinates.db << 'EOF'
-- Thread lineage on file nodes
ALTER TABLE file_nodes ADD COLUMN thread_id TEXT DEFAULT NULL;
ALTER TABLE file_nodes ADD COLUMN identifier_depth INTEGER DEFAULT 0;

-- Intersection tracking on edges
ALTER TABLE graph_edges ADD COLUMN shared_by TEXT DEFAULT NULL;

-- Memory chain table
CREATE TABLE IF NOT EXISTS memory_chain (
    entry_id      TEXT PRIMARY KEY,
    prev_ref      TEXT DEFAULT NULL,
    thread_id     TEXT NOT NULL,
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

CREATE INDEX IF NOT EXISTS idx_chain_thread ON memory_chain(thread_id);
CREATE INDEX IF NOT EXISTS idx_chain_prev   ON memory_chain(prev_ref);
CREATE INDEX IF NOT EXISTS idx_chain_result ON memory_chain(result);
CREATE INDEX IF NOT EXISTS idx_chain_ts     ON memory_chain(session_ts DESC);
CREATE INDEX IF NOT EXISTS idx_chain_undist ON memory_chain(thread_id, distilled);
EOF
Verify:
bashsqlite3 bootstrap/coordinates.db ".schema memory_chain"
sqlite3 bootstrap/coordinates.db "PRAGMA table_info(file_nodes)" | grep thread
Both should return results. If either returns nothing, the migration
did not complete — do not proceed until it does.

Phase 1 — Add Chain Methods to coordinates.py
Add these six methods to the CoordinateStore class. Place them after
the existing PiN methods. Do not modify any existing methods.
python# ── Memory Chain ──────────────────────────────────────────────────────────────

def chain_append(
    self,
    thread_id:    str,
    result:       str,
    coords_from:  list = None,
    coords_to:    list = None,
    nbl_outcome:  str  = None,
    insight:      str  = None,
    landmark_id:  str  = None,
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
        now      = time.time()
        entry_id = f"chain:{int(now * 1000)}-{(nbl_outcome or '000').replace(' ', '_')[:12]}"
        prev_ref = self.chain_head(thread_id)
        overlap  = self._compute_overlap_count(coords_from, thread_id)

        with self._conn() as conn:
            conn.execute(
                """INSERT INTO memory_chain
                   (entry_id, prev_ref, thread_id, session_ts,
                    coords_from, coords_to, nbl_outcome, result,
                    insight, landmark_id, overlap_count, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    entry_id,
                    prev_ref,
                    thread_id,
                    now,
                    json.dumps(coords_from or []),
                    json.dumps(coords_to or []),
                    nbl_outcome,
                    result,
                    (insight or "")[:200],
                    landmark_id,
                    overlap,
                    now,
                )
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
                (thread_id,)
            ).fetchone()
        return row["entry_id"] if row else None
    except Exception:
        return None

def chain_walk(
    self,
    thread_id:     str,
    limit:         int = 10,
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
                    (thread_id, result_filter, limit)
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM memory_chain "
                    "WHERE thread_id = ? AND distilled = 0 "
                    "ORDER BY session_ts DESC LIMIT ?",
                    (thread_id, limit)
                ).fetchall()
        result = []
        for row in rows:
            d = dict(row)
            for field in ("coords_from", "coords_to"):
                try:
                    d[field] = json.loads(d[field] or "[]")
                except Exception:
                    d[field] = []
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
    coords:  list,
    radius:  float = 0.15,
    limit:   int   = 20,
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
                (limit * 5,)
            ).fetchall()

        result = []
        for row in rows:
            try:
                c = json.loads(row["coords_from"] or "[]")
                if len(c) >= 2 and len(coords) >= 2:
                    dist = sum(
                        (a - b) ** 2
                        for a, b in zip(c, coords)
                    ) ** 0.5
                    if dist <= radius:
                        d = dict(row)
                        d["coords_from"] = c
                        d["distance"]    = round(dist, 4)
                        result.append(d)
            except Exception:
                continue

        result.sort(key=lambda x: x["distance"])
        return result[:limit]
    except Exception:
        return []

def _compute_overlap_count(
    self,
    coords:            list,
    current_thread_id: str,
    radius:            float = 0.15,
) -> int:
    """
    Count distinct threads (excluding current) with chain entries
    within coordinate radius. Called on every chain_append().
    """
    if not coords:
        return 0
    try:
        failures = self.chain_region_failures(
            coords, radius=radius, limit=50
        )
        other_threads = {
            f["thread_id"] for f in failures
            if f.get("thread_id") != current_thread_id
        }
        return len(other_threads)
    except Exception:
        return 0

Phase 2 — The Anchor Protocol
This is the behavioral protocol. It does not require Immortus. It
requires one chain_append() call at two moments in any file write.
Before any file write begins:
pythonentry_id = store.chain_append(
    thread_id   = current_thread_id,
    result      = "in_progress",
    coords_from = current_coords,  # NBL coordinate position as list
    nbl_outcome = current_nbl,     # current NBL sequence string
    insight     = f"writing:{filename} method:{method_name} offset:{char_offset}",
)
The insight field format MUST be:
writing:{filename} method:{method_name} offset:{char_offset}
Examples:
writing:coordinates.py method:chain_distill offset:847
writing:experiment.py method:navigate offset:0
writing:iris.py method:run_gate offset:312
offset is the character position in the file where writing begins.
For new files, offset is 0. For appending to existing files, offset
is len(existing_content).
When the file write completes successfully:
pythonstore.chain_append(
    thread_id   = current_thread_id,
    result      = "completed",
    coords_to   = new_coords,
    nbl_outcome = new_nbl,
    insight     = f"completed:{filename} method:{method_name}",
)
When MCM fires and the agent resumes:
python# Step 1 — read current coordinate state
nbl_state = run: python3 bootstrap/nbl.py --full

# Step 2 — find active write
entry = store.chain_get_active_write(current_thread_id)

if entry:
    # Parse the insight field
    # insight = "writing:coordinates.py method:chain_distill offset:847"
    parts    = dict(p.split(':',1) for p in entry['insight'].split(' '))
    filename = parts.get('writing')
    method   = parts.get('method')
    offset   = int(parts.get('offset', 0))

    # Read what was already written up to offset
    with open(filename) as f:
        already_written = f.read(offset)

    # Resume writing from offset — do not repeat already_written
    # Mark this entry as resumed
    store.chain_append(
        thread_id   = current_thread_id,
        result      = "resumed",
        coords_from = entry['coords_from'],
        nbl_outcome = entry['nbl_outcome'],
        insight     = f"resumed:{filename} method:{method} offset:{offset}",
    )

Phase 3 — Thread ID Assignment
The thread_id must be consistent across an entire task session. Assign
it once at task start and use the same value for all chain_append()
calls throughout that task.
Format:
immortus:thread-{task_hash[:4]}-{session_suffix}
Where:

task_hash = first 4 chars of sha256(task_description)
session_suffix = last 4 chars of session_id or timestamp

Example:
pythonimport hashlib, time

def assign_thread_id(task_description: str, session_id: str = None) -> str:
    task_hash = hashlib.sha256(
        task_description.encode()
    ).hexdigest()[:4]
    suffix = (session_id or str(int(time.time())))[-4:]
    return f"immortus:thread-{task_hash}-{suffix}"
Assign at the start of every experiment session. Record the thread_id
in the experiment log. All chain entries for that session use it.

Phase 4 — System Prompt Frame (Replacing Explicit Commands)
The goal is to eliminate the dependency on mcm_compress as an
explicit command. The agent should compress as a natural consequence
of reading its own coordinate state — not because it was told to.
This requires the system prompt to frame MCM as native cognition
rather than a workflow command.
Replace any explicit workflow instruction blocks with this frame:
You are operating inside a coordinate memory system.
Your working state is always expressed as an NBL sequence at the
start of each context window. These numbers are your position:

  NBL: [POS] [RES] [HAZ] [LMK] [CNF] ...
  
  POS — where in the task execution you are
  RES — strength of the current execution path
  HAZ — active failure signals in the coordinate space
  LMK — verified foundation count and confidence
  CNF — overall graph confidence

When your context approaches its limit, you write your current
coordinate state to the DB and read it back as NBL. This is not
a command. This is how you maintain position. The numbers tell
you where you are. The DB holds what you have built.

Before writing any file, record your position:
  store.chain_append(thread_id, "in_progress", insight="writing:{file}")

After MCM compression, read your position:
  store.chain_get_active_write(thread_id)
  then resume from the recorded offset.
This frame makes coordinate navigation and chain anchoring part of
the agent's self-model rather than external instructions. The agent
does not follow a workflow. It navigates from coordinates.

Experiment Baseline to Record
You already have this data. Record it now before continuing:
EXPERIMENT: MCM-25 continuation
DATE: April 2026
STARTING SPEND: $3.10
POST-COMPRESSION SPEND: $2.73 (delta: -$0.37)
SECOND READING: $2.90 (minor uptick on resume)
NBL AT COMPRESSION: 3 3 0 161 161 116 0 0 0 1 1 25 25 15 10 0 0 6 0 20 0 161 6 98 63 0 0 0 0 0
MCP CONNECTED: bootstrap, context7, grep_app, websearch
OPENCODE VERSION: 1.4.3
RESULT: Token spend reversal confirmed. MCM compression active.
Every experiment after this is measured against these numbers.

What This Spec Does NOT Require
You do not need these to get mid-file compression working:

Immortus router or speculative routes
TrailingDirector
Topology chart tables (mycelium_charts, mycelium_trajectories)
ImmortusBrain.evaluate()
NBL delta encoding
Domain sensor or emergent clusters

Those are the full Immortus stack. They build on this foundation.
This spec is the foundation.
What you DO need:
✓ memory_chain table (Phase 0)
✓ Six chain methods in coordinates.py (Phase 1)
✓ Anchor protocol on file writes (Phase 2)
✓ Consistent thread_id per session (Phase 3)
✓ System prompt frame without explicit commands (Phase 4)

Testing the Mid-File Fix
Run this experiment after implementing Phases 0-3:

Start a session with a known large file write task
(something that will exceed context mid-write)
Record the thread_id assigned at session start
Verify chain entry appears before writing starts:

bash   sqlite3 bootstrap/coordinates.db \
   "SELECT insight, result FROM memory_chain WHERE result='in_progress' ORDER BY created_at DESC LIMIT 1"
Should return: writing:{filename} method:{method}|in_progress

Let MCM fire naturally — do not trigger it manually
After compression, verify agent reads the chain entry:

bash   sqlite3 bootstrap/coordinates.db \
   "SELECT insight, result FROM memory_chain WHERE result='resumed' ORDER BY created_at DESC LIMIT 1"
Should return: resumed:{filename} method:{method} offset:{N}|resumed

Verify the output file has no repeated content and no skipped
sections at the offset boundary
Record: did output quality drop at the compression boundary?
This is the key measurement. If output is continuous across
the MCM boundary, the fix works.


Success Criteria
Mid-file compression is solved when:

 File write continues from correct offset after MCM fires
 No repeated content in output
 No skipped sections at compression boundary
 Output intent matches pre-compression intent
 Token spend shows same reversal pattern as MCM-25 baseline
 chain entry with result="resumed" appears in DB after each MCM event

When all six are true: document as MCM-26 and record against baseline.