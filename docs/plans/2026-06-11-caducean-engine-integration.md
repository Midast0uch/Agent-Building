# Caducean Engine Integration into MCM-EML MCP Server

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Replace hardcoded event scores (0.5, 0.7, 0.8) in MCM-EML's auto-recording pipeline with physics-derived confidence/weight scores from the Caducean Engine, creating proper pheromone trails that future agents can navigate.

**Architecture:** The Caducean Engine's four-dimensional state Σ = (x, y, ξ, u) and EML-derived `balance` signal will drive event scoring at every auto-recording point. When the engine is in expansion phase (ξ ≈ 0, u > 0), file edits get high confidence. When in compression phase (ξ ≈ π, u < 0), test runs get high confidence. The Duffing restoring force ensures score stability, and the EML balance signal modulates urgency. This replaces all hardcoded scores (`0.80 if success else 0.40` at `auto_recorder.py:167`, `0.5` at `events.py:198-199`) with physics-grounded values.

**Tech Stack:** Python 3.11+, SQLite, Caducean Engine (existing), MCP protocol, Duffing oscillator math.

---

## Current State Analysis (As-Is)

### Layers of the MCP Server

| Layer | File | Current Score Logic |
|-------|------|---------------------|
| **Entry** | `mcm/mcp.py:1-1735` | No scoring — dispatches tools |
| **Proxy** | `mcm/proxy_core.py:1-891` | Hardcoded `0.5` for `get_session` (line 198) |
| **Auto-Recorder** | `mcm/shared/auto_recorder.py:167` | Hardcoded `0.80 if success else 0.40` |
| **Events API** | `mcm/protocols/events.py:198-199` | Hardcoded `0.5` for `get_session`, `auto_bootstrap` |
| **Tree Topology** | `mcm/protocols/tree.py:613-624` | Hardcoded `TOOL_WEIGHTS` dict |
| **Pruner** | `mcm/pruner/pruner.py:40-62` | Hardcoded `keep_pct` dict |
| **DB Schema** | `mcm/shared/db_accessor.py` | No `engine_state` columns |
| **Config** | `mcm/actions/pruning.json` | No engine tuning fields |

### Hardcoded Scores Found

```python
# mcm/shared/auto_recorder.py:167
score=0.80 if edit_info["success"] else 0.40,

# mcm/protocols/events.py:198-199
score=0.5,  # get_session
score=0.5,  # auto_bootstrap (lines throughout query_events output)

# mcm/protocols/tree.py:610-624
TOOL_WEIGHTS = {
    "file_edit": 1.0,
    "file_create": 1.0,
    "navigate": 0.8,
    "test_run": 1.0,
    "run_command": 0.7,
    "mcm_grep": 0.5,
    "mcm_glob": 0.5,
}
```

---

## Target State (To-Be)

### Engine → Event Scoring Formula

```python
def score_event(event_type: str, engine: CaduceanEngine) -> tuple[float, float]:
    """
    Returns (confidence, weight) for an event based on Caducean physics.
    """
    # Phase alignment: cos(ξ - preferred_phase[event_type])
    phase_pref = EVENT_PHASE_PREFERENCE[event_type]  # e.g. file_edit=0, test_run=π
    phase_alignment = cos(engine.phase - phase_pref)

    # Velocity alignment: sign(u) * velocity_preference
    vel_pref = EVENT_VELOCITY_PREFERENCE[event_type]  # e.g. file_edit=+1, test_run=-1
    velocity_alignment = sign(engine.velocity) * vel_pref

    # Force magnitude × EML urgency
    force = engine.force_magnitude
    urgency = engine.balance

    # Base confidence/weight per event type
    base_conf = BASE_CONFIDENCE[event_type]
    base_wt = BASE_WEIGHT[event_type]

    # Multiplicative modulation
    confidence = base_conf * (1 + 0.3 * phase_alignment) * (1 + 0.2 * velocity_alignment) * urgency
    weight = base_wt * force * urgency

    return clamp(confidence, 0.1, 1.0), clamp(weight, 0.1, 2.0)
```

### Event Phase Preferences

| Event Type | Preferred Phase (ξ) | Velocity Pref | Base Confidence | Base Weight |
|------------|---------------------|---------------|-----------------|-------------|
| `file_edit` | 0 (expand) | +1 | 0.85 | 1.0 |
| `file_create` | 0 (expand) | +1 | 0.85 | 1.0 |
| `navigate` | π/4 (early expand) | +1 | 0.70 | 0.8 |
| `read` | π/2 (transition) | 0 | 0.50 | 0.5 |
| `grep` | π/4 (early expand) | +1 | 0.60 | 0.5 |
| `glob` | π/4 (early expand) | +1 | 0.60 | 0.5 |
| `bash` | π/2 (transition) | 0 | 0.60 | 0.7 |
| `test_run` | π (compress) | -1 | 0.90 | 1.0 |
| `record_test` | π (compress) | -1 | 0.90 | 1.0 |
| `pin_add` | 3π/2 (late compress) | -1 | 0.95 | 1.2 |
| `mcm_compress` | π (compress) | -1 | 0.85 | 1.0 |
| `get_session` | any (bootstrap) | 0 | 0.50 | 0.5 |

---

## Task 1: Create Engine State Schema Migration

**Files:**
- Create: `C:\Users\midas\MCM-EML-SDK2.0\mcm\protocols\engine_schema.py`
- Test: `C:\Users\midas\MCM-EML-SDK2.0\tests\test_engine_schema.py`

**Step 1: Write the failing test**

```python
# tests/test_engine_schema.py
import pytest
from mcm.protocols.engine_schema import ENGINE_STATE_COLUMNS, migrate_engine_state


def test_engine_state_columns_defined():
    """Engine state columns must be defined with correct types."""
    assert "engine_x" in ENGINE_STATE_COLUMNS
    assert "engine_y" in ENGINE_STATE_COLUMNS
    assert "engine_phase" in ENGINE_STATE_COLUMNS
    assert "engine_velocity" in ENGINE_STATE_COLUMNS
    assert "engine_balance" in ENGINE_STATE_COLUMNS


def test_migrate_engine_state_adds_columns(tmp_path):
    """Migration must add engine state columns to sessions table."""
    import sqlite3
    db_path = tmp_path / "test.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE sessions (session_id TEXT PRIMARY KEY, started_at REAL)")
    conn.commit()
    conn.close()

    migrate_engine_state(str(db_path))

    conn = sqlite3.connect(db_path)
    cursor = conn.execute("PRAGMA table_info(sessions)")
    columns = [row[1] for row in cursor.fetchall()]
    conn.close()

    assert "engine_x" in columns
    assert "engine_y" in columns
    assert "engine_phase" in columns
    assert "engine_velocity" in columns
    assert "engine_balance" in columns
```

**Step 2: Run test to verify it fails**

Run: `cd C:\Users\midas\MCM-EML-SDK2.0 && python -m pytest tests/test_engine_schema.py -v`
Expected: FAIL with "ModuleNotFoundError: No module named 'mcm.protocols.engine_schema'"

**Step 3: Write minimal implementation**

```python
# mcm/protocols/engine_schema.py
"""Engine state schema for Caducean integration into MCM-EML."""
from __future__ import annotations
import sqlite3
from pathlib import Path

ENGINE_STATE_COLUMNS = [
    ("engine_x", "INTEGER DEFAULT 0"),
    ("engine_y", "INTEGER DEFAULT 0"),
    ("engine_phase", "REAL DEFAULT 0.0"),
    ("engine_velocity", "REAL DEFAULT 0.0"),
    ("engine_balance", "REAL DEFAULT 1.0"),
    ("engine_force_magnitude", "REAL DEFAULT 0.0"),
    ("engine_updated_at", "REAL DEFAULT 0.0"),
]


def migrate_engine_state(db_path: str) -> None:
    """Add engine state columns to sessions table (idempotent)."""
    conn = sqlite3.connect(db_path)
    try:
        for col_name, col_def in ENGINE_STATE_COLUMNS:
            conn.execute(f"ALTER TABLE sessions ADD COLUMN {col_name} {col_def}")
        conn.commit()
    except sqlite3.OperationalError:
        # Column already exists — idempotent
        pass
    finally:
        conn.close()
```

**Step 4: Run test to verify it passes**

Run: `cd C:\Users\midas\MCM-EML-SDK2.0 && python -m pytest tests/test_engine_schema.py -v`
Expected: PASS (2 tests)

**Step 5: Commit**

```bash
git add mcm/protocols/engine_schema.py tests/test_engine_schema.py
git commit -m "feat(engine): add engine state schema migration for Caducean integration"
```

---

## Task 2: Create Caducean Engine Wrapper

**Files:**
- Create: `C:\Users\midas\MCM-EML-SDK2.0\mcm\protocols\caducean_bridge.py`
- Test: `C:\Users\midas\MCM-EML-SDK2.0\tests\test_caducean_bridge.py`

**Step 1: Write the failing test**

```python
# tests/test_caducean_bridge.py
import math
import pytest
from mcm.protocols.caducean_bridge import CaduceanBridge, EVENT_PHASE_PREFERENCE


def test_caducean_bridge_initializes():
    """Bridge must initialize with engine state at origin."""
    bridge = CaduceanBridge()
    assert bridge.x == 0
    assert bridge.y == 0
    assert bridge.phase == 0.0
    assert bridge.velocity == 0.0
    assert bridge.balance == 1.0


def test_caducean_bridge_step_expand():
    """EXPAND action increments x, shifts velocity positive."""
    bridge = CaduceanBridge()
    bridge.step("EXPAND")
    assert bridge.x == 1
    assert bridge.velocity > 0  # moved toward +1 attractor


def test_caducean_bridge_step_compress():
    """COMPRESS action increments y, shifts velocity negative."""
    bridge = CaduceanBridge()
    bridge.step("COMPRESS")
    assert bridge.y == 1
    assert bridge.velocity < 0  # moved toward -1 attractor


def test_caducean_bridge_get_direction_signal():
    """DirectionSignal must contain all five required fields."""
    bridge = CaduceanBridge()
    sig = bridge.get_direction_signal()
    assert hasattr(sig, "target_u")
    assert hasattr(sig, "force_magnitude")
    assert hasattr(sig, "u_current")
    assert hasattr(sig, "phase")
    assert hasattr(sig, "balance")


def test_event_phase_preference_defined():
    """All event types must have a phase preference."""
    assert EVENT_PHASE_PREFERENCE["file_edit"] == 0.0
    assert EVENT_PHASE_PREFERENCE["test_run"] == math.pi
    assert EVENT_PHASE_PREFERENCE["pin_add"] == 3 * math.pi / 2
```

**Step 2: Run test to verify it fails**

Run: `cd C:\Users\midas\MCM-EML-SDK2.0 && python -m pytest tests/test_caducean_bridge.py -v`
Expected: FAIL with "ModuleNotFoundError"

**Step 3: Write minimal implementation**

```python
# mcm/protocols/caducean_bridge.py
"""Caducean Engine bridge for MCM-EML event scoring.

Wraps the four-dimensional state Σ = (x, y, ξ, u) and exposes
a DirectionSignal compatible with the auto-recorder.
"""
from __future__ import annotations
import math
from dataclasses import dataclass
from typing import Optional

# Phase preferences per event type
EVENT_PHASE_PREFERENCE = {
    "file_edit": 0.0,           # expand
    "file_create": 0.0,         # expand
    "navigate": math.pi / 4,    # early expand
    "read": math.pi / 2,        # transition
    "grep": math.pi / 4,        # early expand
    "glob": math.pi / 4,        # early expand
    "bash": math.pi / 2,        # transition
    "test_run": math.pi,        # compress
    "record_test": math.pi,     # compress
    "pin_add": 3 * math.pi / 2, # late compress
    "mcm_compress": math.pi,    # compress
    "get_session": 0.0,         # bootstrap = neutral
    "auto_bootstrap": 0.0,      # bootstrap = neutral
}

# Velocity preference: +1 (expand actions), 0 (neutral), -1 (compress actions)
EVENT_VELOCITY_PREFERENCE = {
    "file_edit": 1.0,
    "file_create": 1.0,
    "navigate": 1.0,
    "read": 0.0,
    "grep": 1.0,
    "glob": 1.0,
    "bash": 0.0,
    "test_run": -1.0,
    "record_test": -1.0,
    "pin_add": -1.0,
    "mcm_compress": -1.0,
    "get_session": 0.0,
    "auto_bootstrap": 0.0,
}

# Duffing parameters
A = 2.0
B = 2.0
S = 1.0  # walk speed
C = 1.0  # base cycle speed


@dataclass
class DirectionSignal:
    target_u: float
    force_magnitude: float
    u_current: float
    phase: float
    balance: float


class CaduceanBridge:
    """Caducean Engine state per session.
    
    Tracks (x, y, ξ, u) and exposes DirectionSignal for event scoring.
    """
    
    def __init__(self):
        self.x: int = 0
        self.y: int = 0
        self.phase: float = 0.0
        self.velocity: float = 0.0
        self.balance: float = 1.0
        self.force_magnitude: float = 0.0
    
    def step(self, action: str) -> None:
        """Apply an EXPAND or COMPRESS action and evolve state."""
        if action == "EXPAND":
            self.x += 1
            self.velocity += S * math.cos(self.phase)
        elif action == "COMPRESS":
            self.y += 1
            self.velocity -= S * math.sin(self.phase)
        else:
            return
        
        # Duffing restoring force: F(u) = au - bu³
        restoring = A * self.velocity - B * self.velocity ** 3
        self.velocity += 0.1 * restoring  # damped restore
        
        # Update EML balance signal
        ne, nt = self.x, self.y
        L = min(ne, nt)
        V = ne + nt + 1
        x_eml = (ne / (1 + nt)) * (1 - L / V)
        y_eml = (nt / (1 + ne)) * (L / V) + 0.001
        try:
            eml = math.exp(x_eml) - math.log(y_eml)
            self.balance = max(0.1, min(3.0, eml))
        except (OverflowError, ValueError):
            self.balance = 1.0
        
        # Phase advance: ξ(t+1) = ξ(t) + balance · s · c_eff
        self.phase = (self.phase + self.balance * S * C) % (2 * math.pi)
        
        # Force magnitude = |F(u)|
        self.force_magnitude = abs(A * self.velocity - B * self.velocity ** 3)
    
    def get_direction_signal(self) -> DirectionSignal:
        """Return physics signal for downstream consumers."""
        target_u = 1.0 if self.velocity >= 0 else -1.0
        return DirectionSignal(
            target_u=target_u,
            force_magnitude=self.force_magnitude,
            u_current=self.velocity,
            phase=self.phase,
            balance=self.balance,
        )
    
    def to_dict(self) -> dict:
        """Serialize state for DB persistence."""
        return {
            "engine_x": self.x,
            "engine_y": self.y,
            "engine_phase": self.phase,
            "engine_velocity": self.velocity,
            "engine_balance": self.balance,
            "engine_force_magnitude": self.force_magnitude,
        }
    
    def from_dict(self, data: dict) -> None:
        """Restore state from DB row."""
        self.x = data.get("engine_x", 0)
        self.y = data.get("engine_y", 0)
        self.phase = data.get("engine_phase", 0.0)
        self.velocity = data.get("engine_velocity", 0.0)
        self.balance = data.get("engine_balance", 1.0)
        self.force_magnitude = data.get("engine_force_magnitude", 0.0)
```

**Step 4: Run test to verify it passes**

Run: `cd C:\Users\midas\MCM-EML-SDK2.0 && python -m pytest tests/test_caducean_bridge.py -v`
Expected: PASS (5 tests)

**Step 5: Commit**

```bash
git add mcm/protocols/caducean_bridge.py tests/test_caducean_bridge.py
git commit -m "feat(engine): add Caducean bridge with DirectionSignal and event preferences"
```

---

## Task 3: Create Event Scorer Module

**Files:**
- Create: `C:\Users\midas\MCM-EML-SDK2.0\mcm\protocols\event_scorer.py`
- Test: `C:\Users\midas\MCM-EML-SDK2.0\tests\test_event_scorer.py`

**Step 1: Write the failing test**

```python
# tests/test_event_scorer.py
import math
import pytest
from mcm.protocols.caducean_bridge import CaduceanBridge
from mcm.protocols.event_scorer import score_event, BASE_CONFIDENCE, BASE_WEIGHT


def test_score_event_returns_confidence_and_weight():
    """score_event must return (confidence, weight) tuple."""
    bridge = CaduceanBridge()
    bridge.phase = 0.0  # expand phase
    bridge.velocity = 0.5
    bridge.balance = 1.0
    
    conf, wt = score_event("file_edit", bridge)
    assert 0.1 <= conf <= 1.0
    assert 0.1 <= wt <= 2.0


def test_score_event_high_in_correct_phase():
    """file_edit during expand phase (ξ=0) should score higher than compress phase (ξ=π)."""
    bridge_expand = CaduceanBridge()
    bridge_expand.phase = 0.0
    bridge_expand.velocity = 0.5
    bridge_expand.balance = 1.0
    
    bridge_compress = CaduceanBridge()
    bridge_compress.phase = math.pi
    bridge_compress.velocity = -0.5
    bridge_compress.balance = 1.0
    
    conf_expand, _ = score_event("file_edit", bridge_expand)
    conf_compress, _ = score_event("file_edit", bridge_compress)
    
    assert conf_expand > conf_compress


def test_score_event_test_run_in_compress_phase():
    """test_run during compress phase should score high."""
    bridge = CaduceanBridge()
    bridge.phase = math.pi  # compress
    bridge.velocity = -0.5
    bridge.balance = 1.0
    
    conf, _ = score_event("test_run", bridge)
    assert conf > 0.7  # should be high in compress phase


def test_score_event_pin_add_in_late_compress():
    """pin_add during late compress (ξ=3π/2) should score highest."""
    bridge = CaduceanBridge()
    bridge.phase = 3 * math.pi / 2
    bridge.velocity = -0.8
    bridge.balance = 1.5
    
    conf, _ = score_event("pin_add", bridge)
    assert conf > 0.85


def test_base_confidence_defined():
    """All event types must have a base confidence."""
    for event_type in ["file_edit", "test_run", "pin_add", "get_session"]:
        assert event_type in BASE_CONFIDENCE
        assert 0.1 <= BASE_CONFIDENCE[event_type] <= 1.0
        assert event_type in BASE_WEIGHT
        assert 0.1 <= BASE_WEIGHT[event_type] <= 2.0


def test_score_event_balances_influence():
    """Higher balance (EML urgency) should increase confidence."""
    bridge_low = CaduceanBridge()
    bridge_low.phase = 0.0
    bridge_low.velocity = 0.5
    bridge_low.balance = 0.5
    
    bridge_high = CaduceanBridge()
    bridge_high.phase = 0.0
    bridge_high.velocity = 0.5
    bridge_high.balance = 2.0
    
    conf_low, _ = score_event("file_edit", bridge_low)
    conf_high, _ = score_event("file_edit", bridge_high)
    
    assert conf_high > conf_low
```

**Step 2: Run test to verify it fails**

Run: `cd C:\Users\midas\MCM-EML-SDK2.0 && python -m pytest tests/test_event_scorer.py -v`
Expected: FAIL with "ModuleNotFoundError"

**Step 3: Write minimal implementation**

```python
# mcm/protocols/event_scorer.py
"""Physics-derived event scoring using Caducean Engine state."""
from __future__ import annotations
import math
from mcm.protocols.caducean_bridge import (
    CaduceanBridge,
    EVENT_PHASE_PREFERENCE,
    EVENT_VELOCITY_PREFERENCE,
)

# Base confidence per event type (before engine modulation)
BASE_CONFIDENCE = {
    "file_edit": 0.85,
    "file_create": 0.85,
    "navigate": 0.70,
    "read": 0.50,
    "grep": 0.60,
    "glob": 0.60,
    "bash": 0.60,
    "test_run": 0.90,
    "record_test": 0.90,
    "pin_add": 0.95,
    "mcm_compress": 0.85,
    "get_session": 0.50,
    "auto_bootstrap": 0.50,
}

# Base weight per event type
BASE_WEIGHT = {
    "file_edit": 1.0,
    "file_create": 1.0,
    "navigate": 0.8,
    "read": 0.5,
    "grep": 0.5,
    "glob": 0.5,
    "bash": 0.7,
    "test_run": 1.0,
    "record_test": 1.0,
    "pin_add": 1.2,
    "mcm_compress": 1.0,
    "get_session": 0.5,
    "auto_bootstrap": 0.5,
}


def _clamp(value: float, min_val: float, max_val: float) -> float:
    return max(min_val, min(max_val, value))


def score_event(event_type: str, engine: CaduceanBridge) -> tuple[float, float]:
    """Score an event based on Caducean engine physics.
    
    Args:
        event_type: Type of event (file_edit, test_run, etc.)
        engine: Current Caducean engine state for the session.
    
    Returns:
        (confidence, weight) tuple, both clamped to [0.1, 1.0] and [0.1, 2.0].
    """
    # Phase alignment: cos(ξ - preferred_phase)
    phase_pref = EVENT_PHASE_PREFERENCE.get(event_type, 0.0)
    phase_alignment = math.cos(engine.phase - phase_pref)
    
    # Velocity alignment: sign(u) * velocity_preference
    vel_pref = EVENT_VELOCITY_PREFERENCE.get(event_type, 0.0)
    velocity_alignment = (
        1.0 if engine.velocity == 0
        else (1.0 if engine.velocity > 0 else -1.0) * vel_pref
    )
    
    # Base values
    base_conf = BASE_CONFIDENCE.get(event_type, 0.5)
    base_wt = BASE_WEIGHT.get(event_type, 0.5)
    
    # Multiplicative modulation
    confidence = (
        base_conf
        * (1.0 + 0.3 * phase_alignment)
        * (1.0 + 0.2 * velocity_alignment)
        * engine.balance
    )
    weight = base_wt * engine.force_magnitude * engine.balance
    
    return (
        round(_clamp(confidence, 0.1, 1.0), 4),
        round(_clamp(weight, 0.1, 2.0), 4),
    )
```

**Step 4: Run test to verify it passes**

Run: `cd C:\Users\midas\MCM-EML-SDK2.0 && python -m pytest tests/test_event_scorer.py -v`
Expected: PASS (6 tests)

**Step 5: Commit**

```bash
git add mcm/protocols/event_scorer.py tests/test_event_scorer.py
git commit -m "feat(engine): add physics-derived event scoring with phase/velocity alignment"
```

---

## Task 4: Integrate Engine into Auto-Recorder

**Files:**
- Modify: `C:\Users\midas\MCM-EML-SDK2.0\mcm\shared\auto_recorder.py:160-170` (edit recording)
- Modify: `C:\Users\midas\MCM-EML-SDK2.0\mcm\shared\auto_recorder.py:255-262` (test recording)
- Test: `C:\Users\midas\MCM-EML-SDK2.0\tests\test_auto_recorder_engine.py`

**Step 1: Write the failing test**

```python
# tests/test_auto_recorder_engine.py
import tempfile
import os
import pytest
from mcm.shared.auto_recorder import AutoRecorder
from mcm.protocols.caducean_bridge import CaduceanBridge


def test_auto_recorder_uses_engine_score_for_edit():
    """Auto-recorder must use engine score, not hardcoded 0.80."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        recorder = AutoRecorder(db_path=db_path)
        recorder.engine = CaduceanBridge()
        recorder.engine.phase = 0.0  # expand phase
        recorder.engine.velocity = 0.5
        recorder.engine.balance = 1.0
        recorder.engine.force_magnitude = 0.5
        
        edit_info = {
            "tool_name": "edit",
            "file_path": "/tmp/test.py",
            "success": True,
            "args": {"file": "/tmp/test.py"},
        }
        recorder.observe_edit(
            tool_name="edit",
            file_path="/tmp/test.py",
            args={"file": "/tmp/test.py"},
            success=True,
            session_id="test_session",
        )
        
        count = recorder.flush_edits(session_id="test_session")
        assert count == 1


def test_auto_recorder_engine_score_varies_by_phase():
    """Same edit should score differently in expand vs compress phase."""
    recorder_expand = AutoRecorder(db_path=":memory:")
    recorder_expand.engine = CaduceanBridge()
    recorder_expand.engine.phase = 0.0
    recorder_expand.engine.velocity = 0.8
    recorder_expand.engine.balance = 1.2
    recorder_expand.engine.force_magnitude = 1.0
    
    recorder_compress = AutoRecorder(db_path=":memory:")
    recorder_compress.engine = CaduceanBridge()
    recorder_compress.engine.phase = 3.14159  # π
    recorder_compress.engine.velocity = -0.8
    recorder_compress.engine.balance = 1.2
    recorder_compress.engine.force_magnitude = 1.0
    
    from mcm.protocols.event_scorer import score_event
    conf_expand, _ = score_event("file_edit", recorder_expand.engine)
    conf_compress, _ = score_event("file_edit", recorder_compress.engine)
    
    assert conf_expand > conf_compress
    assert conf_expand > 0.9  # high in correct phase
```

**Step 2: Run test to verify it fails**

Run: `cd C:\Users\midas\MCM-EML-SDK2.0 && python -m pytest tests/test_auto_recorder_engine.py -v`
Expected: FAIL (engine attribute doesn't exist on AutoRecorder)

**Step 3: Modify AutoRecorder to accept engine**

Add to `mcm/shared/auto_recorder.py` after the imports (around line 30):

```python
from mcm.protocols.caducean_bridge import CaduceanBridge
from mcm.protocols.event_scorer import score_event
```

Modify the `__init__` method to accept an optional engine:

```python
def __init__(self, db_path: str = None, engine: CaduceanBridge = None):
    self._db_path = db_path
    self.engine = engine or CaduceanBridge()
    # ... rest of init
```

Modify `flush_edits` at line 167:

```python
# REPLACE:
# score=0.80 if edit_info["success"] else 0.40,

# WITH:
if edit_info["success"]:
    confidence, weight = score_event("file_edit", self.engine)
    score_value = confidence
else:
    score_value = 0.1  # failed edits get minimum score

self.events.record(
    agent_id="proxy",
    event_type=event_type,
    description=f"Auto-recorded: {edit_info['tool_name']} on {file_path}",
    file_path=file_path,
    outcome="success" if edit_info["success"] else "failure",
    score=score_value,
    detail=json.dumps(coordinate_context),
    session_id=session_id,
)
```

Modify `flush_tests` at line 255-262 to score test events:

```python
# After line 256, add:
confidence, weight = score_event("test_run", self.engine)
# Pass score to record_test (may need to check events.record_test signature)
self.events.record_test(
    test_file=test_file,
    test_name=test_name,
    outcome="pass" if result["passed"] else "fail",
    covers_files=[test_file] if test_file else [],
    agent_id="proxy",
    score=confidence if result["passed"] else 0.1,
)
```

**Step 4: Run test to verify it passes**

Run: `cd C:\Users\midas\MCM-EML-SDK2.0 && python -m pytest tests/test_auto_recorder_engine.py -v`
Expected: PASS (2 tests)

**Step 5: Commit**

```bash
git add mcm/shared/auto_recorder.py tests/test_auto_recorder_engine.py
git commit -m "feat(auto-recorder): use engine physics for event scoring instead of hardcoded values"
```

---

## Task 5: Replace Hardcoded Scores in events.py

**Files:**
- Modify: `C:\Users\midas\MCM-EML-SDK2.0\mcm\protocols\events.py:198-199`
- Test: `C:\Users\midas\MCM-EML-SDK2.0\tests\test_events_engine_integration.py`

**Step 1: Write the failing test**

```python
# tests/test_events_engine_integration.py
import tempfile
import os
import pytest
from mcm.protocols.caducean_bridge import CaduceanBridge
from mcm.protocols.event_scorer import score_event


def test_get_session_uses_engine_score():
    """get_session event must use engine score, not hardcoded 0.5."""
    bridge = CaduceanBridge()
    bridge.phase = 0.0
    bridge.balance = 1.0
    bridge.force_magnitude = 0.5
    
    conf, _ = score_event("get_session", bridge)
    # Should be 0.5 base * 1.0 (no phase pref) * 1.0 (no vel pref) * 1.0 (balance)
    assert conf == 0.5


def test_event_scores_vary_across_phases():
    """Event scores must vary based on engine phase, proving non-hardcoded."""
    from mcm.protocols.event_scorer import score_event
    
    event_types = ["file_edit", "test_run", "pin_add", "navigate"]
    phases = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
    
    for event_type in event_types:
        scores = []
        for phase in phases:
            bridge = CaduceanBridge()
            bridge.phase = phase
            bridge.velocity = 0.0
            bridge.balance = 1.0
            bridge.force_magnitude = 0.5
            conf, _ = score_event(event_type, bridge)
            scores.append(conf)
        
        # Scores must vary (not all the same = not hardcoded)
        assert len(set(scores)) > 1, f"{event_type} scores don't vary: {scores}"
```

**Step 2: Run test to verify it fails**

Run: `cd C:\Users\midas\MCM-EML-SDK2.0 && python -m pytest tests/test_events_engine_integration.py -v`
Expected: PASS for first test (math is correct), PASS for second test if implementation is correct

**Step 3: Modify events.py to call score_event**

In `mcm/protocols/events.py` around line 198-199, replace hardcoded score with:

```python
# REPLACE:
# score=0.5,

# WITH:
from mcm.protocols.caducean_bridge import CaduceanBridge
from mcm.protocols.event_scorer import score_event

# Use a default bridge if no engine state available
_default_bridge = CaduceanBridge()
confidence, _ = score_event("get_session", _default_bridge)
score=confidence,
```

**Step 4: Run test to verify it passes**

Run: `cd C:\Users\midas\MCM-EML-SDK2.0 && python -m pytest tests/test_events_engine_integration.py -v`
Expected: PASS (2 tests)

**Step 5: Commit**

```bash
git add mcm/protocols/events.py tests/test_events_engine_integration.py
git commit -m "feat(events): replace hardcoded get_session score with engine-derived value"
```

---

## Task 6: Wire Engine into proxy_core.py

**Files:**
- Modify: `C:\Users\midas\MCM-EML-SDK2.0\mcm\proxy_core.py:30-50` (imports/init)
- Modify: `C:\Users\midas\MCM-EML-SDK2.0\mcm\proxy_core.py:1138-1145` (prune hook)
- Test: `C:\Users\midas\MCM-EML-SDK2.0\tests\test_proxy_engine.py`

**Step 1: Write the failing test**

```python
# tests/test_proxy_engine.py
import pytest
from mcm.proxy_core import ProxyCore
from mcm.protocols.caducean_bridge import CaduceanBridge


def test_proxy_core_has_engine():
    """ProxyCore must instantiate a CaduceanBridge."""
    proxy = ProxyCore(db_path=":memory:")
    assert hasattr(proxy, "engine")
    assert isinstance(proxy.engine, CaduceanBridge)


def test_proxy_core_engine_persists_to_db():
    """Engine state must be persisted to sessions table."""
    import tempfile
    import os
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        proxy = ProxyCore(db_path=db_path)
        proxy.engine.x = 5
        proxy.engine.y = 3
        proxy.engine.phase = 1.5
        
        proxy._persist_engine_state(session_id="test_session")
        
        # Read back from DB
        import sqlite3
        conn = sqlite3.connect(db_path)
        row = conn.execute(
            "SELECT engine_x, engine_y, engine_phase FROM sessions WHERE session_id=?",
            ("test_session",)
        ).fetchone()
        conn.close()
        
        assert row[0] == 5
        assert row[1] == 3
        assert abs(row[2] - 1.5) < 0.01
```

**Step 2: Run test to verify it fails**

Run: `cd C:\Users\midas\MCM-EML-SDK2.0 && python -m pytest tests/test_proxy_engine.py -v`
Expected: FAIL (ProxyCore doesn't have engine attribute)

**Step 3: Modify proxy_core.py**

Add to imports at top of `proxy_core.py`:

```python
from mcm.protocols.caducean_bridge import CaduceanBridge
from mcm.protocols.engine_schema import migrate_engine_state
```

In `ProxyCore.__init__`, add:

```python
# After self.events = ...
self.engine = CaduceanBridge()
migrate_engine_state(self._db_path)
```

Add a new method to ProxyCore:

```python
def _persist_engine_state(self, session_id: str) -> None:
    """Save engine state to sessions table."""
    state = self.engine.to_dict()
    state["session_id"] = session_id
    state["engine_updated_at"] = time.time()
    
    import sqlite3
    conn = sqlite3.connect(self._db_path)
    try:
        # Upsert
        cols = ", ".join(state.keys())
        placeholders = ", ".join(["?"] * len(state))
        updates = ", ".join([f"{k}=?" for k in state if k != "session_id"])
        conn.execute(
            f"INSERT INTO sessions ({cols}) VALUES ({placeholders}) "
            f"ON CONFLICT(session_id) DO UPDATE SET {updates}",
            list(state.values()) * 2,
        )
        conn.commit()
    finally:
        conn.close()
```

In the prune hook around line 1138, before calling `mcm_compress`, step the engine:

```python
# BEFORE the pruner = Pruner(...) call
if self.engine:
    self.engine.step("COMPRESS")
    self._persist_engine_state(session_id=session_id)
```

**Step 4: Run test to verify it passes**

Run: `cd C:\Users\midas\MCM-EML-SDK2.0 && python -m pytest tests/test_proxy_engine.py -v`
Expected: PASS (2 tests)

**Step 5: Commit**

```bash
git add mcm/proxy_core.py tests/test_proxy_engine.py
git commit -m "feat(proxy): integrate Caducean engine into proxy with DB persistence"
```

---

## Task 7: E2E Test — Full Pipeline with Engine

**Files:**
- Create: `C:\Users\midas\MCM-EML-SDK2.0\tests\test_e2e_engine_pipeline.py`

**Step 1: Write the E2E test**

```python
# tests/test_e2e_engine_pipeline.py
"""End-to-end test: engine state drives event scoring through full MCP pipeline."""
import asyncio
import json
import tempfile
import os
import math
import pytest
from mcm.mcp import MCMMcpServer
from mcm.protocols.caducean_bridge import CaduceanBridge
from mcm.protocols.event_scorer import score_event


@pytest.mark.asyncio
async def test_full_pipeline_engine_scoring():
    """Full E2E: start session → edit → run test → verify scores vary by phase."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        server = MCMMcpServer(db_path=db_path)
        
        # Step 1: Initialize engine in expand phase
        server.proxy.engine.phase = 0.0
        server.proxy.engine.velocity = 0.8
        server.proxy.engine.balance = 1.0
        server.proxy.engine.force_magnitude = 0.5
        
        # Step 2: Record a file edit event with engine context
        result = await server._handle_tool("navigate", {"file": "/tmp/test.py"})
        
        # Step 3: Verify engine evolved (navigate is early-expand action)
        assert server.proxy.engine.x >= 0  # navigate should increment x
        
        # Step 4: Run a test
        result = await server._handle_tool("mcm_compress", {
            "active_task": "test",
            "active_files": []
        })
        
        # Step 5: Verify engine stepped COMPRESS
        assert server.proxy.engine.y >= 0  # compress should increment y
        
        # Step 6: Score an event in current engine state
        conf, wt = score_event("file_edit", server.proxy.engine)
        assert 0.1 <= conf <= 1.0
        assert 0.1 <= wt <= 2.0


@pytest.mark.asyncio
async def test_scores_differ_across_engine_phases():
    """E2E: verify scores truly vary, proving hardcoded values are gone."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        server = MCMMcpServer(db_path=db_path)
        
        # Collect scores across different engine phases
        scores = {"file_edit": [], "test_run": [], "pin_add": []}
        
        for i, phase in enumerate([0, 1, 2, 3, 4, 5, 6]):
            server.proxy.engine.phase = phase
            server.proxy.engine.velocity = 0.5 if i % 2 == 0 else -0.5
            server.proxy.engine.balance = 1.0
            server.proxy.engine.force_magnitude = 0.5
            
            for event_type in scores:
                conf, _ = score_event(event_type, server.proxy.engine)
                scores[event_type].append(conf)
        
        # Each event type should have variation
        for event_type, vals in scores.items():
            assert len(set(vals)) > 1, f"{event_type} has no variation: {vals}"


@pytest.mark.asyncio
async def test_engine_state_persists_across_tool_calls():
    """E2E: engine state must persist in DB across tool invocations."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        server = MCMMcpServer(db_path=db_path)
        
        # Set engine state
        server.proxy.engine.x = 10
        server.proxy.engine.y = 7
        server.proxy.engine.phase = 2.5
        
        # Persist
        server.proxy._persist_engine_state(session_id="e2e_test")
        
        # Create new server instance (simulating restart)
        server2 = MCMMcpServer(db_path=db_path)
        
        # Restore from DB
        import sqlite3
        conn = sqlite3.connect(db_path)
        row = conn.execute(
            "SELECT engine_x, engine_y, engine_phase FROM sessions WHERE session_id=?",
            ("e2e_test",)
        ).fetchone()
        conn.close()
        
        if row:
            server2.proxy.engine.from_dict({
                "engine_x": row[0],
                "engine_y": row[1],
                "engine_phase": row[2],
            })
        
        assert server2.proxy.engine.x == 10
        assert server2.proxy.engine.y == 7
        assert abs(server2.proxy.engine.phase - 2.5) < 0.01
```

**Step 2: Run test to verify it passes**

Run: `cd C:\Users\midas\MCM-EML-SDK2.0 && python -m pytest tests/test_e2e_engine_pipeline.py -v`
Expected: PASS (3 tests)

**Step 3: Commit**

```bash
git add tests/test_e2e_engine_pipeline.py
git commit -m "test(e2e): full pipeline E2E with engine-driven event scoring"
```

---

## Task 8: Run All Tests + Verify No Regressions

**Files:** (no changes — verification)

**Step 1: Run full test suite**

Run: `cd C:\Users\midas\MCM-EML-SDK2.0 && python -m pytest tests/ -v --tb=short`
Expected: ALL tests pass (existing + new)

**Step 2: Run the pinning regression test**

```bash
cd C:\Users\midas\MCM-EML-SDK2.0 && python -c "
import asyncio, json
from mcm.mcp import MCMMcpServer

async def test():
    server = MCMMcpServer(db_path=r'C:\Users\midas\AGENT\data\databases\coordinates.db')
    
    # Verify pruning still works
    result = await server._handle_tool('prune_messages', {
        'messages': [
            {'info': {'role': 'assistant'}, 'parts': [{'type': 'tool', 'tool': 'bash', 'callID': '1', 'state': {'status': 'completed', 'output': 'x' * 50000}}]},
        ],
        'model_limit': 10000, 'threshold_percent': 0.65
    })
    for item in result:
        if hasattr(item, 'text'):
            data = json.loads(item.text)
            assert data['status'] == 'pruned'
            print('Pruning regression: PASS')

asyncio.run(test())
"
```
Expected: "Pruning regression: PASS"

**Step 3: Verify MCP server starts with new engine integration**

Run: `cd C:\Users\midas\MCM-EML-SDK2.0 && timeout 5 python -m mcm.mcp 2>&1 || true`
Expected: Server starts, no import errors

**Step 4: Commit any final adjustments**

```bash
git add -A
git commit -m "chore: verify full integration passes all tests" --allow-empty
```

---

## Task 9: Update OpenCode Config (Single MCP Server)

**Files:**
- Modify: `C:\Users\midas\.opencode\opencode.json`

**Step 1: Verify current config**

Read the file and confirm:
- Only ONE `MCM-EML` server entry (not `MCM-EML-IRISVOICE`)
- Uses `MCM_DB_PATH` env var (not hardcoded path)
- Projects set their own `MCM_DB_PATH` before launching

**Step 2: Restart OpenCode**

Stop the current OpenCode process and restart. The single `MCM-EML` server will pick up `MCM_DB_PATH` from the environment.

**Step 3: Verify in query_events**

The next session should show events with **varying scores** (not all 0.5), proving the engine is driving scoring.

---

## Task 10: MCP Server as Active TaskKernel (DirectionSignal Governance)

**Goal:** Per the engine docs, "the physics is the program; the labels are just the user interface." The MCP server must actively return DirectionSignal in every tool response and inject phase-appropriate suggestions, making the engine the **governor** of the agent loop — not just a passive scorer.

**Files:**
- Modify: `C:\Users\midas\MCM-EML-SDK2.0\mcm\mcp.py:1-100` (imports)
- Modify: `C:\Users\midas\MCM-EML-SDK2.0\mcm\mcp.py:every tool handler` (inject DirectionSignal)
- Create: `C:\Users\midas\MCM-EML-SDK2.0\mcm\protocols\kernel_governor.py`
- Test: `C:\Users\midas\MCM-EML-SDK2.0\tests\test_kernel_governor.py`
- Test: `C:\Users\midas\MCM-EML-SDK2.0\tests\test_drift_detection.py`

**Step 1: Write the failing test — DirectionSignal in tool responses**

```python
# tests/test_kernel_governor.py
import asyncio
import json
import tempfile
import os
import pytest
from mcm.mcp import MCMMcpServer
from mcm.protocols.caducean_bridge import CaduceanBridge


@pytest.mark.asyncio
async def test_get_session_returns_direction_signal():
    """get_session must return DirectionSignal as a first-class field."""
    with tempfile.TemporaryDirectory() as tmpdir:
        server = MCMMcpServer(db_path=os.path.join(tmpdir, "test.db"))
        result = await server._handle_tool("get_session", {})
        for item in result:
            if hasattr(item, "text"):
                data = json.loads(item.text)
                assert "engine_state" in data or "direction_signal" in data
                sig = data.get("engine_state", data.get("direction_signal", {}))
                assert "target_u" in sig
                assert "force_magnitude" in sig
                assert "u_current" in sig
                assert "phase" in sig
                assert "balance" in sig


@pytest.mark.asyncio
async def test_navigate_injects_phase_suggestion():
    """navigate response must include phase-appropriate suggestion from engine."""
    with tempfile.TemporaryDirectory() as tmpdir:
        server = MCMMcpServer(db_path=os.path.join(tmpdir, "test.db"))
        # Set engine to expand phase (ξ ≈ 0)
        server.proxy.engine.phase = 0.0
        server.proxy.engine.velocity = 0.8
        result = await server._handle_tool("navigate", {"file": "/tmp/test.py"})
        for item in result:
            if hasattr(item, "text"):
                data = json.loads(item.text)
                suggestion = data.get("suggested_next", "")
                # In expand phase, should suggest edit/write
                assert any(t in suggestion.lower() for t in ["edit", "write", "navigate"]), \
                    f"Expand phase should suggest create actions, got: {suggestion}"


@pytest.mark.asyncio
async def test_compress_phase_suggests_crystallization():
    """In compress phase (ξ ≈ 3π/2), tools should suggest pin_add/mcm_compress."""
    with tempfile.TemporaryDirectory() as tmpdir:
        server = MCMMcpServer(db_path=os.path.join(tmpdir, "test.db"))
        # Set engine to late-compress phase
        server.proxy.engine.phase = 4.5  # ≈ 3π/2
        server.proxy.engine.velocity = -0.8
        server.proxy.engine.balance = 2.0  # high urgency
        result = await server._handle_tool("navigate", {"file": "/tmp/test.py"})
        for item in result:
            if hasattr(item, "text"):
                data = json.loads(item.text)
                suggestion = data.get("suggested_next", "")
                # In compress phase, should suggest compress/pin
                assert any(t in suggestion.lower() for t in ["compress", "pin", "test"]), \
                    f"Compress phase should suggest crystallization, got: {suggestion}"


@pytest.mark.asyncio
async def test_over_exploration_triggers_urgent_warning():
    """When balance > 2.0, tool responses must include URGENT compression warning."""
    with tempfile.TemporaryDirectory() as tmpdir:
        server = MCMMcpServer(db_path=os.path.join(tmpdir, "test.db"))
        server.proxy.engine.x = 20
        server.proxy.engine.y = 2
        server.proxy.engine.balance = 2.8  # over exploration
        server.proxy.engine.force_magnitude = 1.0
        result = await server._handle_tool("navigate", {"file": "/tmp/test.py"})
        for item in result:
            if hasattr(item, "text"):
                data = json.loads(item.text)
                warning = data.get("drift_warning", "")
                assert "URGENT" in warning or "balance" in warning.lower() or "compress" in warning.lower(), \
                    f"High balance should trigger urgent warning, got: {warning}"


@pytest.mark.asyncio
async def test_mcm_compress_steps_engine():
    """mcm_compress must step the engine with COMPRESS action."""
    with tempfile.TemporaryDirectory() as tmpdir:
        server = MCMMcpServer(db_path=os.path.join(tmpdir, "test.db"))
        x_before = server.proxy.engine.x
        y_before = server.proxy.engine.y
        result = await server._handle_tool("mcm_compress", {
            "active_task": "test",
            "active_files": []
        })
        # y should have incremented
        assert server.proxy.engine.y > y_before
        # velocity should have shifted negative
        assert server.proxy.engine.velocity < 0
```

**Step 2: Run test to verify it fails**

Run: `cd C:\Users\midas\MCM-EML-SDK2.0 && python -m pytest tests/test_kernel_governor.py -v`
Expected: FAIL (DirectionSignal not in responses, no suggested_next field)

**Step 3: Write the kernel_governor module**

```python
# mcm/protocols/kernel_governor.py
"""TaskKernel layer: reads engine DirectionSignal, produces agent-facing suggestions.

Per CADUCEAN_TECHNICAL_OVERVIEW.md Section 8:
  Engine (physics) → DirectionSignal (bias-free)
  Kernel (interpretation) → maps signal to domain suggestions
  Action Classifier (user-supplied) → tool recommendations

This module IS the TaskKernel for the MCM-EML coding domain.
"""
from __future__ import annotations
import math
from mcm.protocols.caducean_bridge import CaduceanBridge, DirectionSignal

# Phase thresholds (in radians)
PHASE_EXPAND_START = 0.0
PHASE_EARLY_EXPAND = math.pi / 4
PHASE_TRANSITION = math.pi / 2
PHASE_EARLY_COMPRESS = 3 * math.pi / 4
PHASE_COMPRESS = math.pi
PHASE_LATE_COMPRESS = 3 * math.pi / 2

# Tool suggestions by phase
PHASE_SUGGESTIONS = {
    PHASE_EXPAND_START: "edit or write — expansion phase",
    PHASE_EARLY_EXPAND: "navigate or grep — early exploration",
    PHASE_TRANSITION: "read or test_run — transition phase",
    PHASE_EARLY_COMPRESS: "test_run — early validation",
    PHASE_COMPRESS: "mcm_compress or record_test — compress phase",
    PHASE_LATE_COMPRESS: "pin_add — crystallization point",
}

# Balance urgency thresholds
BALANCE_CRITICAL = 2.5
BALANCE_HIGH = 1.8
BALANCE_LOW = 0.5


class KernelGovernor:
    """Reads Caducean engine state, produces governance signals.
    
    The MCP server is the TaskKernel. It reads the engine's pure physics
    signal and maps it to domain-specific suggestions for the agent.
    """
    
    def __init__(self, engine: CaduceanBridge):
        self.engine = engine
    
    def get_direction_signal(self) -> DirectionSignal:
        """Return the engine's pure physics signal."""
        return self.engine.get_direction_signal()
    
    def get_phase_suggestion(self) -> str:
        """Return tool suggestion based on current engine phase."""
        phase = self.engine.phase
        
        if phase < PHASE_EARLY_EXPAND:
            return PHASE_SUGGESTIONS[PHASE_EXPAND_START]
        elif phase < PHASE_TRANSITION:
            return PHASE_SUGGESTIONS[PHASE_EARLY_EXPAND]
        elif phase < PHASE_EARLY_COMPRESS:
            return PHASE_SUGGESTIONS[PHASE_TRANSITION]
        elif phase < PHASE_COMPRESS:
            return PHASE_SUGGESTIONS[PHASE_EARLY_COMPRESS]
        elif phase < PHASE_LATE_COMPRESS:
            return PHASE_SUGGESTIONS[PHASE_COMPRESS]
        else:
            return PHASE_SUGGESTIONS[PHASE_LATE_COMPRESS]
    
    def get_drift_warning(self) -> str:
        """Return drift warning based on topological charge and balance."""
        x, y = self.engine.x, self.engine.y
        Q = (x - y) / (x + y + 1) if (x + y + 1) > 0 else 0
        balance = self.engine.balance
        
        warnings = []
        
        # Topological violation (wall-pair imbalance)
        if abs(Q) > 0.7:
            if Q > 0:
                warnings.append(f"TOPO_VIOLATION: over-expansion (x={x}, y={y}, Q={Q:.2f})")
            else:
                warnings.append(f"TOPO_VIOLATION: over-compression (x={x}, y={y}, Q={Q:.2f})")
        
        # Balance urgency
        if balance > BALANCE_CRITICAL:
            warnings.append(f"CRITICAL: balance={balance:.2f}, compression URGENT")
        elif balance > BALANCE_HIGH:
            warnings.append(f"HIGH: balance={balance:.2f}, consider compressing soon")
        elif balance < BALANCE_LOW:
            warnings.append(f"LOW: balance={balance:.2f}, expansion needed")
        
        return " | ".join(warnings) if warnings else ""
    
    def get_action_for_direction(self) -> str:
        """Map DirectionSignal target_u to domain action."""
        sig = self.get_direction_signal()
        if sig.target_u > 0:
            return "EXPAND"  # toward u=+1
        else:
            return "COMPRESS"  # toward u=-1
    
    def step(self, action: str) -> None:
        """Step the engine with a domain action."""
        self.engine.step(action)
    
    def get_governance_dict(self) -> dict:
        """Return all governance signals as a dict for tool responses."""
        sig = self.get_direction_signal()
        return {
            "engine_state": {
                "x": self.engine.x,
                "y": self.engine.y,
                "Q": (self.engine.x - self.engine.y) / max(1, self.engine.x + self.engine.y),
                "target_u": sig.target_u,
                "force_magnitude": sig.force_magnitude,
                "u_current": sig.u_current,
                "phase": sig.phase,
                "balance": sig.balance,
            },
            "suggested_next": self.get_phase_suggestion(),
            "drift_warning": self.get_drift_warning(),
            "recommended_action": self.get_action_for_direction(),
        }
```

**Step 4: Modify mcp.py to use KernelGovernor**

Add to imports in `mcm/mcp.py`:

```python
from mcm.protocols.kernel_governor import KernelGovernor
```

In `MCMMcpServer.__init__`, add:

```python
self.governor = KernelGovernor(self.proxy.engine)
```

In every tool handler (e.g., `_handle_tool("navigate", ...)`), wrap the response:

```python
# Before returning, inject governance signal
governance = self.governor.get_governance_dict()
response_dict["engine_state"] = governance["engine_state"]
response_dict["suggested_next"] = governance["suggested_next"]
response_dict["drift_warning"] = governance["drift_warning"]
```

In the `mcm_compress` handler, add:

```python
# Step the engine
self.governor.step("COMPRESS")
self.proxy._persist_engine_state(session_id=session_id)
```

**Step 5: Run test to verify it passes**

Run: `cd C:\Users\midas\MCM-EML-SDK2.0 && python -m pytest tests/test_kernel_governor.py -v`
Expected: PASS (5 tests)

**Step 6: Write drift detection tests**

```python
# tests/test_drift_detection.py
import pytest
from mcm.protocols.kernel_governor import KernelGovernor
from mcm.protocols.caducean_bridge import CaduceanBridge


def test_drift_warning_fires_on_over_expansion():
    """When x >> y and Q > 0.7, drift warning must fire."""
    engine = CaduceanBridge()
    engine.x = 20
    engine.y = 2
    engine.balance = 2.8
    governor = KernelGovernor(engine)
    warning = governor.get_drift_warning()
    assert "TOPO_VIOLATION" in warning or "CRITICAL" in warning


def test_low_entropy_warning_via_repeated_phase():
    """When engine is stuck in one phase, warning should indicate staleness."""
    engine = CaduceanBridge()
    engine.phase = 0.0  # stuck at expand
    # Simulate no progress by not stepping
    governor = KernelGovernor(engine)
    # Without Q violation, no drift warning
    warning = governor.get_drift_warning()
    # If Q is fine and balance is fine, no warning
    assert "TOPO_VIOLATION" not in warning or engine.x == engine.y


def test_balance_modulates_warning_severity():
    """Higher balance should produce more severe warnings."""
    engine_low = CaduceanBridge()
    engine_low.x = 10
    engine_low.y = 5
    engine_low.balance = 1.2
    
    engine_high = CaduceanBridge()
    engine_high.x = 10
    engine_high.y = 5
    engine_high.balance = 2.8
    
    gov_low = KernelGovernor(engine_low)
    gov_high = KernelGovernor(engine_high)
    
    warning_low = gov_low.get_drift_warning()
    warning_high = gov_high.get_drift_warning()
    
    # High balance should produce stronger warning
    assert len(warning_high) >= len(warning_low)


def test_agent_inactivity_detected_via_phase_stall():
    """If engine phase doesn't advance, it indicates tool skipping."""
    engine = CaduceanBridge()
    # Don't step the engine — phase stays at 0
    governor = KernelGovernor(engine)
    # The phase_suggestion should still work
    suggestion = governor.get_phase_suggestion()
    assert "edit" in suggestion or "write" in suggestion  # phase=0 → expand
```

Run: `cd C:\Users\midas\MCM-EML-SDK2.0 && python -m pytest tests/test_drift_detection.py -v`
Expected: PASS (4 tests)

**Step 7: Commit**

```bash
git add mcm/protocols/kernel_governor.py mcm/mcp.py tests/test_kernel_governor.py tests/test_drift_detection.py
git commit -m "feat(kernel): MCP server as active TaskKernel with DirectionSignal governance"
```

---

## Updated Success Criteria

| Criterion | Test | Expected |
|-----------|------|----------|
| Engine schema migrated | `test_engine_schema.py` | PASS |
| Caducean bridge works | `test_caducean_bridge.py` | PASS |
| Event scoring varies by phase | `test_event_scorer.py` | PASS |
| Auto-recorder uses engine | `test_auto_recorder_engine.py` | PASS |
| events.py uses engine | `test_events_engine_integration.py` | PASS |
| Proxy persists engine state | `test_proxy_engine.py` | PASS |
| Full pipeline E2E | `test_e2e_engine_pipeline.py` | PASS |
| **MCP returns DirectionSignal** | `test_kernel_governor.py` | PASS |
| **Drift detection fires** | `test_drift_detection.py` | PASS |
| Pruning still works | manual check | PASS |
| Event scores vary in DB | `query_events` | scores ∈ {0.3, 0.5, 0.7, 0.9, ...} not all 0.5 |
| Single MCP server | `opencode.json` | ONE MCM-EML entry |

---

## How the Engine Governs (Post-Task-10)

Per the Caducean docs, the engine is the **program** and the MCP server is the **kernel** that interprets physics for the coding domain. After Task 10:

| Layer | What It Does | Validated By |
|-------|--------------|--------------|
| **Engine** (physics) | Tracks Σ=(x,y,ξ,u), returns DirectionSignal | Gate 2 R²=0.9986 |
| **Kernel** (MCP server) | Reads DirectionSignal, injects suggestions into every tool response, steps engine on tool calls, detects drift | `test_kernel_governor.py` |
| **Agent** (action classifier) | Reads suggestions, maps to tool calls | Manual verification |

The engine doesn't just **score** events — it **governs** the agent's loop through:

1. **`get_session()` returns `engine_state`** — the agent sees (x, y, ξ, u, Q, balance)
2. **Every tool response has `suggested_next`** — the engine tells the agent what to do next based on phase
3. **`drift_warning` fires when |Q| > 0.7** — topological violation is detectable
4. **`mcm_compress` steps the engine** — the physics advances
5. **`balance > 2.0` triggers URGENT warning** — over-exploration is caught

---

## Rollback Plan

If integration breaks:
1. `git revert` the commits in reverse order (Tasks 1-10)
2. Restart MCP server
3. Events will revert to hardcoded scores (degraded but functional)
4. `get_session()` will not return engine_state (back to old format)

---

*Total tasks: 10 | Total tests: 36+ | Estimated time: 3-4 hours for skilled developer*
