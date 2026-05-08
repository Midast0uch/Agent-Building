#!/usr/bin/env python3
"""
IRIS Entry Point — Paired Read-Write System with Integrated NBL
Single entry point for all agent sessions.

Usage:
    python bootstrap/session_start.py
    python bootstrap/session_start.py --compact    # shorter output for post-condense
    python bootstrap/session_start.py --gate       # just run kyudo health check
    python bootstrap/session_start.py --nbl        # output only NBL numeric sequence
    python bootstrap/session_start.py --objective "Build X"
"""

import sys
import os
import json
import subprocess
from datetime import datetime
from typing import Dict, Any, Optional, List, Tuple

# Dynamically resolve path — bootstrap/ is the script dir
script_dir = os.path.dirname(os.path.abspath(__file__))
workspace_root = os.path.dirname(script_dir)
sys.path.insert(0, script_dir)
sys.path.insert(0, workspace_root)  # enable `import bootstrap.reasoning.*` for ReasoningEngine
from coordinates import CoordinateStore

# Reasoning engine — only imported when reasoning is enabled
_reasoning_engine = None

# Database lives at data/databases/coordinates.db relative to workspace root
# Primary: coordinates.db (WSL junction). Fallback: coordinates.db.local if junction unreachable.
_DB_PATH = os.path.join(script_dir, "..", "data", "databases", "coordinates.db")
_LOCAL_PATH = os.path.join(script_dir, "..", "data", "databases", "coordinates.db.local")
DATABASE_PATH = _DB_PATH
try:
    import sqlite3
    conn = sqlite3.connect(DATABASE_PATH, timeout=5)
    conn.close()
except (sqlite3.OperationalError, OSError):
    if os.path.exists(_LOCAL_PATH):
        DATABASE_PATH = _LOCAL_PATH
    else:
        print(f"""ERROR: Cannot connect to {_DB_PATH}. No local fallback exists ({_LOCAL_PATH}). Is WSL running?""")
        sys.exit(1)
os.makedirs(os.path.dirname(DATABASE_PATH), exist_ok=True)

SESSION_EDITS_CACHE = os.path.join(script_dir, "..", ".session_edits_cache.json")


def run_kyudo() -> Tuple[int, str]:
    """Run KYUDO health gate and return exit code and message"""
    try:
        result = subprocess.run(
            [sys.executable, os.path.join(script_dir, "kyudo.py")],
            capture_output=True,
            text=True,
            timeout=30,
        )
        return result.returncode, result.stdout.strip()
    except subprocess.TimeoutExpired as e:
        log(f"ERROR: KYUDO health check timed out after {e.timeout} seconds")
        return 2, f"KYUDO health check timed out after {e.timeout} seconds"
    except FileNotFoundError as e:
        log(f"ERROR: KYUDO script not found: {e}")
        return 2, f"KYUDO script not found at expected path: {e}"
    except PermissionError as e:
        log(f"ERROR: KYUDO script lacks execute permission: {e}")
        return 2, f"KYUDO script is not executable: {e}"
    except OSError as e:
        log(f"ERROR: OS error running KYUDO: {e}")
        return 2, f"OS error during KYUDO execution: {e}"
    except Exception as e:
        log(f"ERROR: Unexpected error running KYUDO: {type(e).__name__}: {e}")
        return 2, f"KYUDO execution failed: {str(e)}"


def record_session_start(store: CoordinateStore, objective: str = "") -> str:
    """Record session start in database, return session_id"""
    try:
        session_id = store.start_session(objective)
        if not session_id:
            log(
                f"Warning: start_session returned empty session_id, generating fallback"
            )
            session_id = f"session_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        return session_id
    except Exception as e:
        log(f"Error recording session start: {str(e)}")
        return f"session_fallback_{datetime.now().strftime('%Y%m%d_%H%M%S')}"


def record_code_event(
    store: CoordinateStore,
    event_type: str,
    description: str = "",
    score: float = 0.8,
    outcome: str = "pass",
    agent_id: str = "iris",
    file_path: str = None,
):
    """Record a code event (pheromone trail)"""
    store.record_code_event(
        agent_id=agent_id,
        event_type=event_type,
        description=description,
        file_path=file_path,
        outcome=outcome,
        score=score,
    )


def flush_session_cache(store: CoordinateStore):
    """Flush the session edits cache to database"""
    if not os.path.exists(SESSION_EDITS_CACHE):
        return

    try:
        with open(SESSION_EDITS_CACHE, "r") as f:
            edits = json.load(f)
    except (json.JSONDecodeError, IOError) as e:
        log(f"Failed to read session cache: {str(e)}")
        # Remove corrupted cache so it doesn't block future attempts
        try:
            os.remove(SESSION_EDITS_CACHE)
        except OSError:
            pass
        return

    if not isinstance(edits, list):
        log(
            f"Session cache has invalid format: expected list, got {type(edits).__name__}"
        )
        try:
            os.remove(SESSION_EDITS_CACHE)
        except OSError:
            pass
        return

    success_count = 0
    for edit in edits:
        try:
            record_code_event(
                store=store,
                event_type="file_edit",
                description=f"Edited {edit.get('file_path')}",
                score=0.9,
                file_path=edit.get("file_path"),
                agent_id=edit.get("agent_id", "agent"),
            )
            success_count += 1
        except Exception as e:
            log(f"Failed to record edit {edit.get('file_path', 'unknown')}: {str(e)}")

    # Clear the cache only after successful processing
    try:
        os.remove(SESSION_EDITS_CACHE)
        log(f"Flushed {success_count}/{len(edits)} session edits to database")
    except OSError as e:
        log(f"Failed to remove session cache after flush: {str(e)}")


def generate_nbl(state: Dict[str, Any], include_reasoning: bool = False) -> str:
    """Encode system state into NBL numeric format (baked-in)

    Each vector spec is (section_key, [(field, scale), ...]).
    Scale is a multiplier applied before encoding (e.g., 100 for 0-1 floats).

    Error handling: gracefully handles None/missing state sections,
    non-numeric field values, and unexpected exceptions by falling back
    to zeros rather than crashing the NBL encoder.

    When include_reasoning=True, appends a reasoning_flags vector derived from
    topology and confidence state. This is controlled by the nbl_expansion
    feature flag in behavior_primitives.json.
    """
    # Declarative vector specification: (section, [(field, scale), ...])
    VECTOR_SPEC = [
        ("work_items", [("total", 1), ("completed", 1), ("active", 1)]),
        ("edges", [("max_weight", 100), ("avg_weight", 100), ("count", 1)]),
        ("warnings", [("active", 1), ("severity", 100), ("decay_overdue", 100)]),
        ("landmarks", [("permanent", 1), ("total", 1), ("confidence", 100)]),
        ("confidence", [("system", 100), ("domain", 100), ("toolpath", 100)]),
        ("topology", [("core", 1), ("acquisition", 1), ("exploration", 1)]),
        ("topology", [("evolution", 1), ("orbit", 1), ("_reserved", 1)]),
        ("pins", [("total", 1), ("permanent", 1), ("decision", 1)]),
        ("pins", [("debug", 1), ("testing", 1), ("_reserved", 1)]),
        ("projects", [("registered", 1), ("bridges", 1), ("cross_confidence", 100)]),
        # Chain vector: encodes recent thread activity for resume trust
        # chain_entries = number of recent chain entries (0-999)
        # chain_has_active_write = 1 if there's an in-progress write, 0 otherwise
        # chain_thread_hash = last 3 digits of thread_id hash for identification
        ("chain", [("entries", 1), ("has_active_write", 1), ("thread_hash", 1)]),
    ]

    # Layer A: Reasoning flags — derived from topology/confidence state
    # Controlled by nbl_expansion feature flag in behavior_primitives.json
    # When enabled, appends 3 values: edit_trust, explore_guidance, confidence_level
    REASONING_SPEC = [
        ("reasoning", [("edit_trust", 1000), ("explore_guidance", 1000), ("confidence_level", 1000)]),
    ]

    vectors = []
    for section, fields in VECTOR_SPEC:
        try:
            section_data = state.get(section, {})
            if section_data is None:
                section_data = {}
            values = []
            for field, scale in fields:
                if field == "_reserved":
                    values.append(0)
                else:
                    raw_val = section_data.get(field, 0)
                    # Handle None or non-numeric values gracefully
                    if raw_val is None:
                        raw_val = 0
                    try:
                        numeric_val = float(raw_val) * scale
                    except (ValueError, TypeError):
                        log(
                            f"NBL encoding: non-numeric value for {section}.{field}: {raw_val}, defaulting to 0"
                        )
                        numeric_val = 0
                    values.append(numeric_val)
            vectors.append(_encode_3digit(*values))
        except Exception as e:
            log(f"NBL encoding error in section '{section}': {e}, using zeros")
            vectors.append(_encode_3digit(0, 0, 0))

    # Layer A: Append reasoning flags if feature flag is enabled
    if include_reasoning:
        try:
            topo = state.get("topology", {})
            conf = state.get("confidence", {})
            total_files = max(sum(topo.values()), 1)  # avoid division by zero

            # edit_trust: how much to trust existing edits
            # 1.0 = all files are CORE/EXPLORATION, trust fully
            # 0.0 = all UNKNOWN, read carefully
            core_count = topo.get("core", 0)
            exploration_count = topo.get("exploration", 0)
            edit_trust = min(max((core_count + exploration_count) / total_files, 0.0), 1.0)

            # explore_guidance: how much exploration is needed
            # 1.0 = no files explored yet, explore first
            # 0.0 = all files explored, don't re-explore
            explore_guidance = min(max(1.0 - (exploration_count / total_files), 0.0), 1.0)

            # confidence_level: overall system confidence
            system_conf = conf.get("system", 0.1)
            confidence_level = min(max(system_conf, 0.0), 1.0)

            reasoning_state = {
                "reasoning": {
                    "edit_trust": edit_trust,
                    "explore_guidance": explore_guidance,
                    "confidence_level": confidence_level,
                }
            }

            for section, fields in REASONING_SPEC:
                try:
                    section_data = reasoning_state.get(section, {})
                    values = []
                    for field, scale in fields:
                        raw_val = section_data.get(field, 0)
                        if raw_val is None:
                            raw_val = 0
                        try:
                            numeric_val = float(raw_val) * scale
                        except (ValueError, TypeError):
                            numeric_val = 0
                        values.append(numeric_val)
                    vectors.append(_encode_3digit(*values))
                except Exception as e:
                    log(f"NBL reasoning encoding error: {e}, using zeros")
                    vectors.append(_encode_3digit(0, 0, 0))
        except Exception as e:
            log(f"NBL reasoning computation error: {e}, skipping reasoning vector")

    # Flatten all vectors into a single list
    flat = []
    for vec in vectors:
        flat.extend(vec)

    return " ".join(str(x) for x in flat)


def _encode_3digit(val1: float, val2: float, val3: float) -> List[int]:
    """Encode three values into 3-digit numbers (000-999)"""
    return [
        min(999, max(0, int(val1))),
        min(999, max(0, int(val2))),
        min(999, max(0, int(val3))),
    ]


def log(message: str, level: str = "INFO"):
    """Log message with timestamp and log level, silently ignoring write failures.

    Args:
        message: The log message to record
        level: Log level — one of INFO, WARNING, ERROR (default: INFO)
    """
    try:
        level = level.upper()
        if level not in ("INFO", "WARNING", "ERROR"):
            level = "INFO"
        timestamp = datetime.now().isoformat()
        log_path = os.path.join(script_dir, "..", "data", "iris.log")
        log_dir = os.path.dirname(log_path)
        if log_dir:
            os.makedirs(log_dir, exist_ok=True)
        with open(log_path, "a") as f:
            f.write(f"[{timestamp}] [{level}] {message}\n")
    except (OSError, IOError):
        # Silently ignore log write failures — logging should never crash the system
        pass


def main() -> int:
    """Main entry point"""
    import argparse

    parser = argparse.ArgumentParser(description="IRIS Session Start")
    parser.add_argument(
        "--compact",
        action="store_true",
        help="Generate compact context for context compression",
    )
    parser.add_argument(
        "--gate", action="store_true", help="Run KYUDO only, don't generate context"
    )
    parser.add_argument(
        "--nbl", action="store_true", help="Output only NBL numeric representation"
    )
    parser.add_argument(
        "--reasoning", action="store_true", help="Include reasoning flags in NBL output (Layer A feature flag)"
    )
    parser.add_argument(
        "--reasoning-mode", type=str, default="",
        choices=["off", "smart", "smart_events", "quality"],
        help="Override reasoning mode from behavior_primitives.json",
    )
    parser.add_argument(
        "--objective", type=str, default="", help="Session objective for session_start"
    )
    parser.add_argument(
        "--mode",
        type=str,
        default="full",
        choices=["full", "compact", "gate", "nbl"],
        help="Operation mode",
    )
    parser.add_argument(
        "--event",
        type=str,
        default="",
        help="Record event type (file_edit, file_create, test_run, note)",
    )
    parser.add_argument(
        "--file", type=str, default="", help="File path for event recording"
    )
    parser.add_argument(
        "--result",
        type=str,
        default="pass",
        help="Result value: pass|fail for events, success|failure for --complete",
    )
    parser.add_argument("--desc", type=str, default="", help="Event description")
    parser.add_argument(
        "--agent-id",
        type=str,
        default="iris",
        help="Agent identifier for event recording (default: iris)",
    )
    parser.add_argument(
        "--claim",
        type=str,
        default="",
        help="Claim next available work item for this agent_id",
    )
    parser.add_argument(
        "--complete", type=str, default="", help="Complete a work item by item_id"
    )
    parser.add_argument(
        "--landmark", type=str, default="", help="Landmark name for --complete"
    )

    args = parser.parse_args()

    # Claim work mode: atomically claim next available work item
    if args.claim:
        store = CoordinateStore(DATABASE_PATH)
        item = store.claim_next_work_item(args.claim)
        if item:
            print(json.dumps({"ok": True, "claimed": item}))
        else:
            print(
                json.dumps(
                    {"ok": True, "claimed": None, "msg": "no available work items"}
                )
            )
        return 0

    # Complete work item mode
    if args.complete:
        store = CoordinateStore(DATABASE_PATH)
        ok = store.complete_work_item(
            item_id=args.complete,
            agent_id=args.agent_id,
            result=args.result,
            landmark_name=args.landmark or "",
        )
        print(
            json.dumps(
                {"ok": ok, "completed": args.complete, "agent_id": args.agent_id}
            )
        )
        return 0

    # Event recording mode: lightweight DB write, no Kyudo gate
    if args.event:
        store = CoordinateStore(DATABASE_PATH)
        outcome = args.result if args.event == "test_run" else "pass"
        store.record_code_event(
            agent_id=args.agent_id,
            event_type=args.event,
            description=args.desc or f"{args.event}: {args.file}",
            file_path=args.file or None,
            outcome=outcome,
            score=0.9,
        )
        print(json.dumps({"ok": True, "event": args.event, "agent_id": args.agent_id}))
        return 0

    # Gate-only mode: just run Kyudo and return
    if args.mode == "gate" or args.gate:
        log("Running KYUDO gate only")
        code, msg = run_kyudo()
        if code == 0:
            print("KYUDO_GATE: healthy")
        elif code == 1:
            print("KYUDO_GATE: degraded")
        else:
            print("KYUDO_GATE: critical")
        return code

    # Initialize CoordinateStore with consistent path
    store = CoordinateStore(DATABASE_PATH)

    # Initialize reasoning engine if enabled in behavior_primitives.json
    reasoning_enabled = False
    reasoning_mode = "smart"  # default
    try:
        bp_path = os.path.join(script_dir, "mcm_protocol", "behavior_primitives.json")
        if os.path.exists(bp_path):
            with open(bp_path, "r") as f:
                bp = json.load(f)
            reasoning_enabled = bp.get("reasoning", {}).get("enabled", False)
            reasoning_mode = bp.get("reasoning", {}).get("reasoning_mode", "smart")
    except Exception:
        pass  # Best-effort config loading

    # CLI override for reasoning mode
    if args.reasoning_mode:
        reasoning_mode = args.reasoning_mode
        reasoning_enabled = True  # Explicit mode request enables reasoning

    # Create reasoning engine if enabled
    _reasoning_engine = None
    if reasoning_enabled:
        try:
            from reasoning import ReasoningEngine
            _reasoning_engine = ReasoningEngine(store, mode=reasoning_mode)
        except Exception as e:
            log(f"Reasoning engine initialization failed: {e}")
            _reasoning_engine = None

    # Run KYUDO before any operation
    kyudo_code, kyudo_msg = run_kyudo()
    if kyudo_code == 2:  # CRITICAL
        log("KYUDO CRITICAL - FALLBACK MODE")
        print(
            json.dumps(
                {
                    "fallback": True,
                    "message": "System health critical. Cannot proceed.",
                    "kyudo_message": kyudo_msg,
                },
                indent=2,
            )
        )
        return 2

    # Flush session cache if exists (edits from plugin's tool.execute.after hook)
    flush_session_cache(store)

    # Record session start
    session_id = record_session_start(store, args.objective)
    log(f"Session started: {session_id}")

    # Record the session start event
    record_code_event(
        store=store,
        event_type="note",
        description="Session started via IRIS",
        score=0.8,
        agent_id="iris",
    )

    # Get full state dict (get_semantic_header is overridden in Bootstrap-v2 to return dict)
    state = store.get_semantic_header()
    state["session_id"] = session_id
    state["kyudo_status"] = "healthy" if kyudo_code == 0 else "degraded"
    state["kyudo_message"] = kyudo_msg

    # Thread chain: compute once, use in NBL and output
    # This closes the "write file gap" — agent can trust what it already did
    chain_data = {}
    try:
        recent_threads = store.get_recent_threads(limit=1)
        if recent_threads:
            thread_id = recent_threads[0]
            chain_entries = store.chain_walk(thread_id, limit=5)
            active_write = store.chain_get_active_write(thread_id)
            # Cross-reference: session pins and events for this thread
            session_pins = []
            session_events = []
            try:
                session_pins = [
                    {"pin_id": r["pin_id"], "title": r["title"], "type": r["pin_type"]}
                    for r in store.get_pins(limit=20)
                    if r.get("session_id") == session_id or r.get("thread_id") == thread_id
                ][:5]
            except Exception:
                pass
            try:
                with store._conn() as conn:
                    rows = conn.execute(
                        "SELECT event_id, event_type, description FROM code_events "
                        "WHERE session_id = ? OR thread_id = ? ORDER BY created_at DESC LIMIT 5",
                        (session_id, thread_id),
                    ).fetchall()
                    session_events = [{"event_id": r["event_id"], "type": r["event_type"], "desc": r["description"]} for r in rows]
            except Exception:
                pass
            chain_data = {
                "thread_id": thread_id,
                "recent_entries": [
                    {
                        "result": e.get("result", ""),
                        "insight": e.get("insight", ""),
                        "timestamp": e.get("session_ts", 0),
                    }
                    for e in chain_entries[:5]
                ],
                "active_write": active_write,
                "session_pins": session_pins,
                "session_events": session_events,
            }
            # Add chain summary to state for NBL encoding
            state["chain"] = {
                "entries": len(chain_entries),
                "has_active_write": 1 if active_write else 0,
                "thread_hash": abs(hash(thread_id)) % 1000,
            }
    except Exception:
        pass  # Chain data is best-effort, never block session start

    # Generate NBL output (Layer A: include reasoning flags if feature flag enabled)
    include_reasoning = args.reasoning
    # Check behavior_primitives.json for the feature flag, or use reasoning engine
    if not include_reasoning:
        if _reasoning_engine and _reasoning_engine.modules.get("nbl_expansion"):
            include_reasoning = True
        else:
            try:
                bp_path = os.path.join(script_dir, "mcm_protocol", "behavior_primitives.json")
                if os.path.exists(bp_path):
                    with open(bp_path, "r") as f:
                        bp = json.load(f)
                    include_reasoning = bp.get("reasoning", {}).get("injection_layers", {}).get("nbl_expansion", {}).get("enabled", False)
            except Exception:
                pass
    nbl_output = generate_nbl(state, include_reasoning=include_reasoning)

    # NBL-only mode
    if args.mode == "nbl" or args.nbl:
        print(nbl_output)
        return 0

    # Compact mode (used by plugin on context compression)
    if args.mode == "compact" or args.compact:
        all_landmarks = state.get("all_landmarks", [])
        permanent = [l for l in all_landmarks if l.get("is_permanent")]
        active_warnings = state.get("active_warnings", [])

        # Include recent PiNs so the agent can recall what it was working on
        recent_pins = []
        try:
            # Get recent decision and note pins — these are most relevant for resume
            all_pins = store.search_pins("", limit=10)
            # Filter to recent, relevant pins (decisions and notes about files)
            recent_pins = [
                {
                    "title": p.get("title", "")[:80],
                    "type": p.get("pin_type", ""),
                    "tags": p.get("tags", [])[:3],
                    "file_refs": p.get("file_refs", [])[:2],
                }
                for p in all_pins[:5]
                if p.get("pin_type", "") in ("decision", "note", "fragment")
            ]
        except Exception:
            pass  # Best-effort

        compact_state = {
            "landmarks": [
                {"name": l["name"], "description": l.get("description", "")[:60]}
                for l in permanent[:3]
            ],
            "warnings": [
                {
                    "space": w.get("space", ""),
                    "description": w.get("description", "")[:60],
                }
                for w in active_warnings[:2]
            ],
            "coordinates": state.get("coordinates", []),
            "session_id": session_id,
            "pins": recent_pins,
        }
        output = {
            "mode": "compact",
            "kyudo_status": "healthy" if kyudo_code == 0 else "degraded",
            "session_id": session_id,
            "state": compact_state,
            "nbl": generate_nbl(state, include_reasoning=include_reasoning),
            "mycelium": state.get("mycelium_header", ""),
            "chain": chain_data,
            "reasoning_mode": _reasoning_engine.active_mode if _reasoning_engine else reasoning_mode,
        }
        print(json.dumps(output, indent=2))
        return 0

    # Full mode — complete context block
    all_landmarks = state.get("all_landmarks", [])
    permanent = [l for l in all_landmarks if l.get("is_permanent")]
    active_warnings = state.get("active_warnings", [])

    # Compute reasoning data for Layer C (session enrichment)
    # This is always computed and included in the output; the MCP server
    # decides whether to inject it into the response based on the feature flag
    topo = state.get("topology", {})
    conf = state.get("confidence", {})
    total_files = max(sum(topo.values()), 1)
    core_count = topo.get("core", 0)
    exploration_count = topo.get("exploration", 0)
    system_conf = conf.get("system", 0.1)
    edit_trust = min(max((core_count + exploration_count) / total_files, 0.0), 1.0)
    explore_guidance = min(max(1.0 - (exploration_count / total_files), 0.0), 1.0)
    confidence_level = min(max(system_conf, 0.0), 1.0)

    reasoning_data = {
        "edit_trust": round(edit_trust, 3),
        "explore_guidance": round(explore_guidance, 3),
        "confidence_level": round(confidence_level, 3),
        "topology": topo,
        "confidence": conf,
        "total_files": total_files,
        "core_count": core_count,
        "exploration_count": exploration_count,
        "pin_decision_count": state.get("pins", {}).get("decision", 0),
        "active_warning_count": len(active_warnings),
    }

    # Inject reasoning text if engine is active
    reasoning_text = None
    reasoning_mode_active = reasoning_mode  # default from config
    if _reasoning_engine:
        # Check de-escalation first (between tasks)
        _reasoning_engine.check_de_escalation()
        # Check task-based escalation (from objective)
        if args.objective:
            task_context = _reasoning_engine._build_context(objective=args.objective)
            _reasoning_engine.check_escalation(task_context)
        # Inject session reasoning
        reasoning_text = _reasoning_engine.inject_session_reasoning()
        reasoning_mode_active = _reasoning_engine.active_mode

    output = {
        "mode": "full",
        "kyudo_status": "healthy" if kyudo_code == 0 else "degraded",
        "kyudo_message": kyudo_msg,
        "session_id": session_id,
        "mycelium": state.get("mycelium_header", ""),
        "nbl": nbl_output,
        "chain": chain_data,
        "reasoning": {
            "data": reasoning_data,
            "text": reasoning_text,
            "mode": reasoning_mode_active,
        },
        "state": {
            "session_count": state.get("session_count", 0),
            "permanent_landmarks": len(permanent),
            "active_warnings": len(active_warnings),
            "landmarks": [
                {
                    "name": l["name"],
                    "description": l.get("description", "")[:80],
                    "permanent": bool(l.get("is_permanent")),
                    "pass_count": l.get("pass_count", 0),
                }
                for l in all_landmarks[:10]
            ],
            "warnings": [
                {
                    "space": w.get("space", ""),
                    "description": w.get("description", "")[:80],
                    "correction": w.get("correction"),
                }
                for w in active_warnings[:5]
            ],
            "topology": state.get("topology", {}),
            "confidence": state.get("confidence", {}),
            "coordinates": state.get("coordinates", []),
            "pins": state.get("pins", {}),
            "projects": state.get("projects", {}),
        },
        "fallback": False,
    }

    print(json.dumps(output, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
