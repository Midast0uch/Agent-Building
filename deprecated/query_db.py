import sqlite3
import os

# Resolve the correct DB path — don't rely on cwd
DB_PATH = (
    os.environ.get("MCM_DB_PATH")
    or os.path.join(os.path.dirname(__file__), "data", "databases", "coordinates.db")
)

conn = sqlite3.connect(DB_PATH)
cursor = conn.cursor()

# Get recent checkpoints
cursor.execute("""
    SELECT session_id, active_task, created_at
    FROM checkpoints
    ORDER BY created_at DESC
    LIMIT 5
""")
print("=== Recent checkpoints ===")
for row in cursor.fetchall():
    print(
        f"Session: {row[0]} | Task: {row[1][:100] if row[1] else 'N/A'} | Time: {row[2]}"
    )
    print("---")

# Get recent code events related to plugin
cursor.execute("""
    SELECT event_type, file_path, description
    FROM code_events
    WHERE file_path LIKE '%mcm-plugin%' OR file_path LIKE '%plugin%' OR description LIKE '%messages.transform%'
    ORDER BY event_id DESC
    LIMIT 10
""")
print("\n=== Recent code events ===")
for row in cursor.fetchall():
    print(f"Event: {row[0]} | File: {row[1]}")
    print(f"Desc: {row[2][:300] if row[2] else 'N/A'}")
    print("---")

# Get recent work items
cursor.execute("""
    SELECT item_id, description, status
    FROM work_items
    ORDER BY item_id DESC
    LIMIT 5
""")
print("\n=== Recent work items ===")
for row in cursor.fetchall():
    print(f"Item: {row[0]} | Status: {row[2]}")
    print(f"Desc: {row[1][:300] if row[1] else 'N/A'}")
    print("---")

conn.close()
