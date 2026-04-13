#!/usr/bin/env python3
"""
KYUDO Health Gate — Quorum Sensing & Reorganization
Part of IRIS Memory System
"""
import sys
import os
from datetime import datetime, timedelta
from typing import Tuple, Dict, Any
import json

# Dynamically resolve path
script_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, script_dir)
from coordinates import CoordinateStore

DATABASE_PATH = os.path.join(script_dir, "..", "data", "databases", "coordinates.db")
LOG_PATH = os.path.join(script_dir, "..", "data", "kyudo.log")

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
    """Check all required tables exist (matches architecture spec 13-table schema)"""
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
    """Check coordinate spaces are seeded in coordinate_path table"""
    try:
        conn = store.get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM coordinate_path")
        count = cursor.fetchone()[0]
        conn.close()
        if count < 7:  # Should have 7 coordinate spaces
            return False, f"Coordinate spaces incomplete: {count}/7"
        return True, "Coordinate spaces seeded"
    except Exception as e:
        return False, f"Coordinate space check error: {str(e)}"

def check_instance_identity(store: CoordinateStore) -> Tuple[bool, str]:
    """Check instance identity exists in instance_registry"""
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

def collect_metrics(store: CoordinateStore) -> Dict[str, Any]:
    """Collect system metrics for quorum sensing"""
    return store.get_metrics()

def run_reorganization(store: CoordinateStore, metrics: Dict[str, Any]) -> bool:
    """Run reorganization pass if quorum fires"""
    last_session = metrics.get("last_session", 0)
    days_since_last = (datetime.now().timestamp() - last_session) / 86400 if last_session else 1.0

    # Determine if quorum fires
    quorum_fired = False
    actions = []

    # Quorum thresholds (from architecture spec)
    warning_threshold = 5
    noise_threshold = 0.20  # 20% of file_nodes
    decay_threshold = 1.0   # 1 day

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

    # Initialize store with consistent database path
    store = CoordinateStore(DATABASE_PATH)

    # Check 1: Database exists (CoordinateStore creates it on init, so this confirms it)
    exists, msg = check_database_exists(store)
    if not exists:
        log(f"CRITICAL: {msg}")
        print("KYUDO CRITICAL: Database missing or not readable")
        return 2

    # Check 2: Database integrity
    integrity, msg = check_database_integrity(store)
    if not integrity:
        log(f"CRITICAL: {msg}")
        print("KYUDO CRITICAL: Database integrity compromised")
        return 2

    # Check 3: Required tables (CoordinateStore.init_db creates them all)
    tables_ok, msg, missing = check_required_tables(store)
    if not tables_ok:
        log(f"CRITICAL: {msg}")
        print("KYUDO CRITICAL: Required tables missing")
        return 2

    # Check 4: Write access
    write_ok, msg = check_write_access(store)
    if not write_ok:
        log(f"CRITICAL: {msg}")
        print("KYUDO CRITICAL: No write access to database")
        return 2

    # Check 5: Coordinate spaces — repair if missing
    spaces_ok, msg = check_coordinate_spaces(store)
    if not spaces_ok:
        log(f"REPAIRING: {msg}")
        store.seed_coordinate_spaces()
        spaces_ok, msg = check_coordinate_spaces(store)
        if not spaces_ok:
            log(f"WARNING: {msg}")
            print("KYUDO WARNING: Coordinate spaces incomplete")

    # Check 6: Instance identity — repair if missing
    identity_ok, msg = check_instance_identity(store)
    if not identity_ok:
        log(f"REPAIRING: {msg}")
        store.create_instance_identity()
        identity_ok, msg = check_instance_identity(store)
        if not identity_ok:
            log(f"WARNING: {msg}")
            print("KYUDO WARNING: Instance identity missing")

    # Collect metrics for quorum sensing
    metrics = collect_metrics(store)

    # Run reorganization if quorum fires
    reorganization_run = run_reorganization(store, metrics)

    # Determine exit code
    if reorganization_run:
        log("Reorganization completed successfully")
        print("KYUDO: Reorganization completed")
        return 0

    # Check if any critical warnings remain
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
