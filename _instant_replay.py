"""Add suggest_instant_replay to events.py (A6)"""
import json

path = r"C:\Users\midas\mcm-sdk-phase5\mcm\protocols\events.py"
with open(path, "r", encoding="utf-8") as f:
    c = f.read()

# Find the end of get_last_recorded_edit method
idx = c.find("def get_last_recorded_edit")
if idx < 0:
    print("FAIL: get_last_recorded_edit not found")
    exit(1)

# Find the next method after it
next_def = c.find("    def ", idx + 30)
end_of_file = len(c)

replay_method = '''    def suggest_instant_replay(self, task_name: str = "", file_path: str = "") -> dict | None:
        """A6: Check experiment_runs for previously completed matching tasks."""
        with self.store._conn() as conn:
            try:
                conn.execute("SELECT 1 FROM experiment_runs LIMIT 1")
            except Exception:
                return None
            query = "SELECT run_id, task_name, task_id, model, turns, input_tokens, tool_calls, eml_tree FROM experiment_runs WHERE completed = 1"
            params = []
            if task_name:
                query += " AND task_name = ?"
                params.append(task_name)
            query += " ORDER BY input_tokens ASC LIMIT 3"
            rows = conn.execute(query, params).fetchall()
            if not rows:
                return None
            results = []
            for row in rows:
                r = dict(row)
                try: r["tool_calls"] = json.loads(r.get("tool_calls", "[]"))
                except Exception: r["tool_calls"] = []
                try: r["eml_tree"] = json.loads(r.get("eml_tree", "{}"))
                except Exception: r["eml_tree"] = {}
                results.append(r)
            return {"available": True, "matches": results, "best": results[0]}

'''

# Insert before the next method
if next_def > 0:
    c = c[:next_def] + replay_method + c[next_def:]
else:
    c = c + "\n" + replay_method

with open(path, "w", encoding="utf-8", newline="") as f:
    f.write(c)
print("Added suggest_instant_replay to events.py")
