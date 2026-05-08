#!/usr/bin/env python3
"""
KYUDO Health Gate — Quorum Sensing & Reorganization
Part of IRIS Memory System

This script is a thin wrapper around the MCM SDK's Kyudo implementation.
If the SDK is available, it delegates to the canonical implementation.
Otherwise, falls back to the local legacy implementation.
"""
import sys
import os

# ── Resolve database path ────────────────────────────────────────────────────
script_dir = os.path.dirname(os.path.abspath(__file__))
DATABASE_PATH = os.path.join(script_dir, "..", "data", "databases", "coordinates.db")
LOG_PATH = os.path.join(script_dir, "..", "data", "kyudo.log")

# ── Try SDK first ────────────────────────────────────────────────────────────
try:
    # Add SDK to path if available
    sdk_paths = [
        os.path.join(script_dir, "..", "venv", "lib", "python3.10", "site-packages"),
        os.path.join(script_dir, "..", ".venv", "lib", "python3.10", "site-packages"),
        os.path.expanduser("~/.local/lib/python3.10/site-packages"),
    ]
    for p in sdk_paths:
        if os.path.exists(p) and p not in sys.path:
            sys.path.insert(0, p)

    from mcm import MCMClient
    from mcm.kyudo import Kyudo

    def main() -> int:
        client = MCMClient(db_path=DATABASE_PATH)
        kyudo = Kyudo(client.store, log_dir=os.path.dirname(LOG_PATH))
        result = kyudo.run_gate()
        print(f"KYUDO: {result.status.upper()}")
        for name, (ok, msg) in result.checks.items():
            status = "PASS" if ok else "FAIL"
            print(f"  [{status}] {name}: {msg}")
        if result.reorganization_run:
            print(f"  [REORG] Actions: {', '.join(result.actions)}")
        return result.exit_code

    if __name__ == "__main__":
        sys.exit(main())

except ImportError:
    # ── Fallback to legacy implementation ────────────────────────────────────
    pass  # Continue below

# ── Legacy implementation (if SDK not available) ─────────────────────────────
from datetime import datetime, timedelta
from typing import Tuple, Dict, Any
import json

sys.path.insert(0, script_dir)
from coordinates import CoordinateStore


def log(message: str):
    """Log to file with timestamp"""
    timestamp = datetime.now().isoformat()
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    with open(LOG_PATH, "a") as f:
        f.write(f"[{timestamp}] {message}\n")


def check_database_exists(store: CoordinateStore) -> Tuple[bool, str]:
    """Check if database file exists and is readable"""
    if not os.path.exists(store.db_path):
        return False, "Database file not found"
    if not os.access(store.db_path, os.R_OK):
        return False, "Database not readable"
    return True, "Database exists"


def check_database_integrity(store: CoordinateStore) -> Tuple[bool, str]:
    """Run PRAGMA integrity_check"""
    try:
        conn = store.get_connection()
        cursor = conn.cursor()
        cursor.execute("PRAGMA integrity_check")
        result = cursor.fetchone()[0]
        conn.close()
        return result == "ok", "Integrity check passed" if result == "ok" else f"Integrity check failed: {result}"
    except Exception as e:
        return False, f"Integrity check error: {str(e)}"


def check_required_tables(store: CoordinateStore) -> Tuple[bool, str, list]:
    """Check all required tables exist"""
    required_tables = [
        "landmarks", "gradient_warnings", "contracts", "sessions",
        "coordinate_path", "work_items", "code_events", "file_nodes",
        "test_nodes", "graph_edges", "instance_registry", "project_registry",
        "pins", "pin_links", "landmark_bridges"
    ]

    try:
        conn = store.get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
        existing_tables = [row[0] for row in cursor.fetchall()]
        conn.close()

        missing = [t for t in required_tables if t not in existing_tables]
        if missing:
            return False, f"Missing tables: {', '.join(missing)}", missing
        return True, "All required tables present", []
    except Exception as e:
        return False, f"Table check error: {str(e)}", []


def check_write_access(store: CoordinateStore) -> Tuple[bool, str]:
    """Check we can write to database"""
    try:
        conn = store.get_connection()
        cursor = conn.cursor()
        cursor.execute("PRAGMA user_version")
        current_version = cursor.fetchone()[0]
        new_version = current_version + 1
        cursor.execute(f"PRAGMA user_version = {new_version}")
        conn.commit()
        cursor.execute(f"PRAGMA user_version = {current_version}")
        conn.commit()
        conn.close()
        return True, "Write access verified"
    except Exception as e:
        return False, f"Write access failed: {str(e)}"


def check_coordinate_spaces(store: CoordinateStore) -> Tuple[bool, str]:
    """Check coordinate spaces are seeded"""
    try:
        conn = store.get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM coordinate_path")
        count = cursor.fetchone()[0]
        conn.close()
        if count < 7:
            return False, f"Coordinate spaces incomplete: {count}/7"
        return True, "Coordinate spaces seeded"
    except Exception as e:
        return False, f"Coordinate space check error: {str(e)}"


def check_instance_identity(store: CoordinateStore) -> Tuple[bool, str]:
    """Check instance identity exists"""
    try:
        conn = store.get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM instance_registry")
        count = cursor.fetchone()[0]
        conn.close()
        if count == 0:
            return False, "Instance identity not created"
        return True, "Instance identity exists"
    except Exception as e:
        return False, f"Instance identity check error: {str(e)}"


def check_coordinate_graph_integrity(store: CoordinateStore) -> Tuple[bool, str]:
    """Check coordinate graph edges exist"""
    try:
        conn = store.get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM coordinate_edges")
        count = cursor.fetchone()[0]
        conn.close()
        if count == 0:
            return False, "Graph integrity failed: no edges found"
        return True, f"Graph integrity OK: {count} edges"
    except Exception as e:
        return False, f"Graph integrity check error: {str(e)}"


def collect_metrics(store: CoordinateStore) -> Dict[str, Any]:
    """Collect system metrics"""
    return store.get_metrics()


def run_reorganization(store: CoordinateStore, metrics: Dict[str, Any]) -> bool:
    """Run reorganization pass if quorum fires"""
    last_session = metrics.get("last_session", 0)
    days_since_last = (datetime.now().timestamp() - last_session) / 86400 if last_session else 1.0

    quorum_fired = False
    actions = []
    warning_threshold = 5
    noise_threshold = 0.20
    decay_threshold = 1.0

    if metrics["active_warnings"] >= warning_threshold:
        quorum_fired = True
        actions.append("warnings")

    if metrics["noise_candidates"] / max(metrics["file_nodes"], 1) >= noise_threshold:
        quorum_fired = True
        actions.append("noise")

    if metrics.get("decay_overdue", False):
        quorum_fired = True
        actions.append("decay")

    if not quorum_fired:
        return False

    log(f"Quorum fired: {', '.join(actions)}. Running reorganization.")

    try:
        store.run_decay_pass(max(days_since_last, 1.0))
        log("Reorganization complete.")
        return True
    except Exception as e:
        log(f"Reorganization failed: {str(e)}")
        return False


def main() -> int:
    """Run KYUDO health gate"""
    log("=== KYUDO START ===")
    store = CoordinateStore(DATABASE_PATH)

    exists, msg = check_database_exists(store)
    if not exists:
        log(f"CRITICAL: {msg}")
        print("KYUDO CRITICAL: Database missing or not readable")
        return 2

    integrity, msg = check_database_integrity(store)
    if not integrity:
        log(f"CRITICAL: {msg}")
        print("KYUDO CRITICAL: Database integrity compromised")
        return 2

    tables_ok, msg, missing = check_required_tables(store)
    if not tables_ok:
        log(f"CRITICAL: {msg}")
        print("KYUDO CRITICAL: Required tables missing")
        return 2

    write_ok, msg = check_write_access(store)
    if not write_ok:
        log(f"CRITICAL: {msg}")
        print("KYUDO CRITICAL: No write access to database")
        return 2

    spaces_ok, msg = check_coordinate_spaces(store)
    if not spaces_ok:
        log(f"REPAIRING: {msg}")
        store.seed_coordinate_spaces()
        spaces_ok, msg = check_coordinate_spaces(store)
        if not spaces_ok:
            log(f"WARNING: {msg}")
            print("KYUDO WARNING: Coordinate spaces incomplete")

    identity_ok, msg = check_instance_identity(store)
    if not identity_ok:
        log(f"REPAIRING: {msg}")
        store.create_instance_identity()
        identity_ok, msg = check_instance_identity(store)
        if not identity_ok:
            log(f"WARNING: {msg}")
            print("KYUDO WARNING: Instance identity missing")

    metrics = collect_metrics(store)
    reorganization_run = run_reorganization(store, metrics)

    if reorganization_run:
        log("Reorganization completed successfully")
        print("KYUDO: Reorganization completed")
        return 0

    if metrics["active_warnings"] > 10:
        log(f"DEGRADED: High warning count: {metrics['active_warnings']}")
        print("KYUDO DEGRADED: High warning count")
        return 1

    if metrics["noise_candidates"] / max(metrics["file_nodes"], 1) > 0.3:
        log(f"DEGRADED: High noise density: {metrics['noise_candidates']}/{metrics['file_nodes']}")
        print("KYUDO DEGRADED: High noise density")
        return 1

    log("KYUDO HEALTHY")
    print("KYUDO: System healthy")
    return 0


if __name__ == "__main__":
    sys.exit(main())
