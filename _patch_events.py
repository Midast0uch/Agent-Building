"""Patch events.py: missing-args recovery for record() and record_test()."""
import sys

path = r"C:\Users\midas\mcm-sdk-phase5\mcm\protocols\events.py"
with open(path, "r", encoding="utf-8") as f:
    content = f.read()

# ── Patch 1: Add file_hash detail recovery to record() ──
marker1 = "        computed_score = score if score is not None else self._compute_score(event_type, outcome, description)"
if marker1 not in content:
    print("ERROR: marker1 not found")
    sys.exit(1)

recovery1 = """        computed_score = score if score is not None else self._compute_score(event_type, outcome, description)

        # ── Missing-args recovery: auto-store file hash for integrity tracking ──
        if event_type in ("file_edit", "file_create") and file_path and not detail:
            try:
                import hashlib, os
                if os.path.isfile(file_path):
                    with open(file_path, "rb") as fh:
                        file_hash = hashlib.sha256(fh.read()).hexdigest()[:16]
                    detail = json.dumps({"file_hash": file_hash, "description": description})
            except Exception:
                pass"""

content = content.replace(marker1, recovery1)

# ── Patch 2: Add missing-args recovery to record_test() ──
marker2 = "        tid = test_id(test_file, test_name)"
if marker2 not in content:
    print("ERROR: marker2 not found")
    sys.exit(1)

recovery2 = """        tid = test_id(test_file, test_name)

        # ── Missing-args recovery: infer covers_files from active session ──
        if not covers_files:
            try:
                with self.store._conn() as conn:
                    rows = conn.execute(
                        "SELECT file_path FROM code_events "
                        "WHERE file_path IS NOT NULL AND file_path != ? "
                        "ORDER BY created_at DESC LIMIT 5",
                        (test_file,),
                    ).fetchall()
                    if rows:
                        covers_files = list({r["file_path"] for r in rows})
            except Exception:
                pass"""

content = content.replace(marker2, recovery2)

with open(path, "w", encoding="utf-8") as f:
    f.write(content)
print("events.py patched: missing-args recovery for record() and record_test()")
