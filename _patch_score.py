"""Patch _score_pin in knowledge.py with coordinate-aware weighting."""
import sys

path = r"C:\Users\midas\mcm-sdk-phase5\mcm\protocols\knowledge.py"
with open(path, "r", encoding="utf-8") as f:
    content = f.read()

# Match on the method signature line
marker = "    def _score_pin(self, pin: Dict, query: str, context_files: List[str]) -> float:"
idx = content.find(marker)
if idx == -1:
    print("ERROR: _score_pin not found!")
    sys.exit(1)

# Find the start of the next method
end_marker = "\n    def _validate_pin_refs_batch"
end_idx = content.find(end_marker, idx)
if end_idx == -1:
    print("ERROR: _validate_pin_refs_batch not found!")
    sys.exit(1)

new_method = """    def _score_pin(self, pin: Dict, query: str, context_files: List[str]) -> float:
        \"\"\"Coordinate-aware PiN relevance scoring.

        Combines keyword match with coordinate metrics for ranking accuracy.

        Keyword weights: title=50, content=30, tags=20, file_refs=15, context=10
        Coordinate weights: recency=12, file_confidence=8, edit_frequency=5, permanent=3
        Total possible: 153
        \"\"\"
        score = 0.0
        title = (pin.get("title") or "").lower()
        content = (pin.get("content") or "").lower()
        tags = pin.get("tags", [])
        file_refs = pin.get("file_refs", [])
        now = time.time()

        # ── Keyword Scoring (125 max) ──

        # Title match (50 points)
        if query in title:
            score += 50
        elif any(word in title for word in query.split()):
            score += 25

        # Content match (30 points)
        if query in content:
            score += 30

        # Tag match (20 points)
        for tag in tags:
            if query in tag.lower():
                score += 20
                break

        # File ref match (15 points)
        for ref in file_refs:
            if query in ref.lower():
                score += 15
                break

        # Context overlap (10 points)
        for cf in context_files:
            if cf in file_refs:
                score += 10
                break

        # ── Coordinate-Aware Scoring (28 max) ──

        # Recency bonus — newer pins score higher (12 points, 30-day linear decay)
        updated = pin.get("updated_at")
        if updated:
            try:
                age_days = max(0, (now - float(updated)) / 86400)
                score += max(0, 12 - (age_days / 30) * 12)
            except (TypeError, ValueError):
                pass

        # File confidence bonus — pins referencing high-confidence files (8 points)
        if file_refs and hasattr(self, "store") and self.store:
            try:
                with self.store._conn() as conn:
                    for ref in file_refs[:3]:
                        row = conn.execute(
                            "SELECT confidence FROM file_nodes WHERE file_path = ?",
                            (ref,),
                        ).fetchone()
                        if row and row["confidence"]:
                            score += min(8, float(row["confidence"]) * 8)
                            break
            except Exception:
                pass

        # Edit frequency bonus — pins on frequently-edited files (5 points)
        if file_refs and hasattr(self, "store") and self.store:
            try:
                with self.store._conn() as conn:
                    for ref in file_refs[:3]:
                        row = conn.execute(
                            "SELECT edit_count FROM file_nodes WHERE file_path = ?",
                            (ref,),
                        ).fetchone()
                        if row and row["edit_count"]:
                            score += min(5, int(row["edit_count"]) * 0.5)
                            break
            except Exception:
                pass

        # Permanent pin bonus — permanent pins are more reliable (3 points)
        if pin.get("permanent"):
            score += 3

        return score

"""

content = content[:idx] + new_method + content[end_idx:]

# Also make search_memory clearly primary (add to docstring)
content = content.replace(
    "This connects the dots so the agent doesn't re-read files.",
    "This connects the dots so the agent doesn't re-read files.\n        This is the PRIMARY search method — all PiN and memory queries route through here."
)

with open(path, "w", encoding="utf-8") as f:
    f.write(content)
print("knowledge.py patched: _score_pin → coordinate-aware, search_memory → primary")
