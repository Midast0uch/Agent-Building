# MCM-EML Rosetta Update Log

## Changes Required (Priority Order)

### 1. Database Schema (Section 4) — CRITICAL
**Status: OUT OF DATE**

**Missing Tables (5):**
- `checkpoints` — Session state snapshots
- `experiment_runs` — Experiment tracking  
- `folders` — File tree management
- `leaf_types` — EML tree leaf type definitions
- `memory_chain` — Session history (has `stale` column we added)

**Column Discrepancies:**
- `file_nodes`: Missing `origin_id`, `project_id`, `thread_id`, `identifier_depth`, `topology_primitive`, `primitive_rank`
- `code_events`: Missing `gate`, `session_id`, `thread_id`, `sequence`
- `landmarks`: Missing `origin_id`, `project_id`
- `pins`: Missing `project_id`, `origin_id`, `ref_status`, `last_validated`, `content_format`, `session_id`, `thread_id`
- `sessions`: Missing `cold_start_branch`, `cold_start_step`, `cold_start_project_type`, `cold_start_completed`

### 2. NBL Section (Section 14) — CRITICAL
**Status: WRONG — Describes 18-int vector, actual code uses NBLState object**

**Actual NBLState Model:**
```python
NBLState(
    mode="smart",                    # reasoning mode
    kyudo_status="healthy",          # gate status
    session_id=786,                  # current session
    mycelium={                       # topology state
        "core": 54,
        "acquisition": 2,
        "exploration": 38,
        "evolution": 0,
        "orbit": 147
    },
    nbl={                            # coordinate state
        "position": "CORE:473",
        "resource": 0.87,
        "hazard": 0.12,
        "landmarks": 5,
        "confidence": 0.94
    },
    chain={                          # memory chain state
        "depth": 3416,
        "distilled": 3318,
        "active": 98,
        "threads": 83
    },
    reasoning={                      # reasoning context
        "mode": "smart",
        "injection_points": 5,
        "escalation": False
    },
    fallback={                       # degraded state
        "degraded": False,
        "warnings": []
    }
)
```

### 3. Missing Protocols — HIGH
**Not mentioned in Rosetta:**

| Protocol | File | Lines | Purpose |
|----------|------|-------|---------|
| Cache | `mcm/protocols/cache.py` | 80 | Memoized topology queries with TTL |
| Tree | `mcm/protocols/tree.py` | 500+ | EML tree building, spec parsing, work items |
| Models | `mcm/models.py` | 324 | Pydantic models for all data types |
| Schema | `mcm/schema.py` | 400+ | SQL schema definitions |
| Helpers | `mcm/helpers.py` | 80 | Deterministic ID generation (SHA256) |

### 4. Proxy Core — HIGH
**Status: MISSING — Should be separate section**

**Location:** `mcm/proxy_core.py` (200+ lines)
**Purpose:** Tool interception, session gate, context injection, NBL encoding
**Key Features:**
- Session gate (blocks tools before get_session)
- Tool interception and routing
- NBL context injection into responses
- Proxy-server communication

### 5. EML Tree — HIGH
**Status: MISSING — Critical to MCP**

**Location:** `mcm/protocols/tree.py` (500+ lines)
**Purpose:** Spec-based tree building, work item generation, leaf mapping
**Key Features:**
- Parse spec files into EML trees
- Generate work items from tree nodes
- Leaf type definitions (required_fields, category, success_rate)
- Tree validation and completion checking

### 6. License Tiers — DONE
**Status: Updated to "Pending API Pipeline"**

### 7. MCMClient — MEDIUM
**Status: INCOMPLETE**

### 8. Auto-Recording — VERIFIED
**Status: DONE (2026-05-18)**

Smoke test passed all 6 checks against running proxy:
- `get_session()`: normal NBL, no degradation
- `navigate()`: EML signal + coordinate context
- `edit_file`/`write_file`: auto-recorded via proxy hooks
- `run_command`: test_run auto-recorded (confirmed via mcm_recall)
- Tools: 13 present, no `record_edit`/`record_create`/`record_test`
- `mcm_compress`/`mcm_recall`: save/restore working

Auto-recorder integration:
- `proxy_core.py`: hooks at JSON-RPC level, auto-records file_edit, file_create, test_run
- `auto_recorder.py`: 15 methods, fire-and-forget, exceptions swallowed
- 3 tools removed from `mcp.py` (record_edit, record_create, record_test)
- ~300 tokens saved per edit-test cycle
- Pin: `pin_40113e5bb23f`

**Actual Methods:**
- `get_session(compact=False)` — Returns session with NBL context
- `get_metrics()` — Returns system metrics
- `get_instance_id()` — Returns instance UUID
- `ensure_project(name, path)` — Creates/returns project
- `get_projects()` — Returns all projects
- `get_license_tier()` — Returns current tier
- `set_license_tier(tier)` — Sets tier (free/trial/early_supporter/pro/yearly)
- `has_feature(feature)` — Checks feature availability

## Implementation Plan

1. Update Database Schema section with correct tables/columns
2. Rewrite NBL section to match actual NBLState model
3. Add new sections for Cache, Tree, Models, Schema, Helpers protocols
4. Add Proxy Core section
5. Add EML Tree section
6. Update MCMClient section
7. Apply same changes to both Rosetta files
