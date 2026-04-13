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

## WORKFLOW — Complete Every Task

1. **Understand**: Read the task. What does "done" look like? Write it down.
2. **Navigate**: Call navigate(file) BEFORE editing any file. Read gradient warnings.
3. **Edit**: Make the change. Keep it minimal and focused.
4. **Verify**: Run the code (python3, node -e, etc.). Fix any errors.
5. **Record**: Call record_test(file, result) for every verification. Call record_edit(file) for every edit.
6. **Finish**: Call pin_add() with the result. Call mcm_compress() to free context.

A task is NOT done until steps 4-6 are complete. If you skip verification, the edit doesn't count.