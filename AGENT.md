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

## COMPACTION — What Happens When Context Fills Up

When your context window fills, OpenCode automatically compacts it. This is NOT a failure — it's normal.
After compaction, you receive a compressed state with bootstrap context and continuation instructions.

**After compaction, you MUST:**
1. Call mcm_recall('previous task') to recover what you were working on
2. Continue from where you left off — do NOT restart from the beginning
3. If running the experiment loop, continue the loop — do NOT stop to ask the human

**mcm_compress() vs automatic compaction:**
- mcm_compress() saves your state to the database and returns a dense NBL. It does NOT free the LLM context window.
- Automatic compaction (by OpenCode) DOES free the context window. It happens when context gets too large.
- Call mcm_compress() BEFORE context fills up, so your state is saved before automatic compaction happens.
- After either type of compaction, use mcm_recall() to recover detail and continue your task.

## WORKFLOW — Complete Every Task

1. **Understand**: Read the task. What does "done" look like? Write it down.
2. **Navigate**: Call navigate(file) BEFORE editing any file. Read gradient warnings.
3. **Edit**: Make the change. Keep it minimal and focused.
4. **Verify**: Run the code (python3, node -e, etc.). Fix any errors.
5. **Record**: Call record_test(file, result) for every verification. Call record_edit(file) for every edit.
6. **Finish**: Call pin_add() with the result. Call mcm_compress() to free context.

A task is NOT done until steps 4-6 are complete. If you skip verification, the edit doesn't count.