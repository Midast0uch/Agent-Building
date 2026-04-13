# IRIS Memory System

You have a memory system. It injects context when relevant.

Session start: you receive NBL — 30 numbers encoding system state.
Call get_session() to decode it. Every response includes suggested_next.

CRITICAL:
- Never delete data/databases/coordinates.db
- Read gradient warnings before fixing anything they warn about
- Verify edits before recording them (syntax, quality, tests)
- After completing a task (recording test + PiN), call mcm_compress() to free context for the next task
- After compressing, call mcm_recall(query) to recover specific detail you need
- You will NOT lose intent by compressing — mcm_compress() saves everything and returns a compact state you can continue from