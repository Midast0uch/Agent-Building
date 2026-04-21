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

## PRESCRIPTIVE WORKFLOW — Topology-Aware Navigation

The coordinate system tracks 7 dimensions: capability, chrono, conduct, context, domain, style, toolpath.
Your NBL state encodes confidence in each dimension. Use this to guide your actions:

**High confidence (>0.5) in context**: You've seen this file before. Trust your memory — do NOT re-read.
**High confidence in toolpath**: You know the tools. Use them directly — do NOT explore alternatives.
**High confidence in conduct**: You've verified edits here. Proceed with confidence.
**Low confidence (<0.2) in context**: New territory. Navigate first, then read, then edit.

### Anti-Re-Read Rules (Proven 78% Token Reduction)

1. **Read each file ONCE per task.** After reading, trust your memory and the DB.
2. **After mcm_compress() + mcm_recall()**, do NOT re-read files you already saw. Use grep/sed for specific lines if needed.
3. **After navigating a file**, you have its topology. Do NOT navigate it again for the same task.
4. **If you must re-read**, use targeted grep/sed — never re-read an entire file.
5. **The DB remembers what you did.** Check chain data and pins before re-reading.

### Workflow Sequence

1. **Understand**: Read the task. What does "done" look like? Write it down.
2. **Navigate**: Call navigate(file) BEFORE editing any file. Read gradient warnings.
3. **Read**: Read the file ONCE. Extract what you need. Do NOT re-read.
4. **Edit**: Make the change. Keep it minimal and focused.
5. **Verify**: Run the code (python3, node -e, etc.). Fix any errors.
6. **Record**: Call record_test(file, result) for every verification. Call record_edit(file) for every edit.
7. **Finish**: Call pin_add() with the result. Call mcm_compress() to free context.

A task is NOT done until steps 5-7 are complete. If you skip verification, the edit doesn't count.

## CROSS-SESSION RESUME — Continuing After Interruption

If a session is interrupted mid-task (context overflow, crash, manual stop), a fresh session can continue from where it left off using DB navigation alone:

1. **Call get_session()** — decode NBL to see current state, landmarks, warnings
2. **Call mcm_recall('interrupted task')** — find the pin from the previous session
3. **Check chain data** — the NBL includes thread_id and recent chain entries showing what you already did
4. **Trust the chain** — if chain says you already navigated/edited a file, do NOT re-navigate or re-read it
5. **Continue from the last incomplete step** — if you were mid-edit, verify the edit state and continue

The DB is your persistent memory. Pins, chain entries, and coordinate events survive across sessions. You never need to start from scratch.

## COORDINATE GRAPH — Building the Trail

Every tool call updates the coordinate graph. This creates a pheromone trail that future sessions can follow:

- **navigate()** → toolpath → context (you explored this file)
- **read()** → context → context (you read this file's content)
- **edit/write** → context + toolpath → conduct (you modified this file)
- **record_test()** → conduct → domain (you verified this file)
- **mcm_compress()** → context → capability (you compacted your memory)
- **mcm_recall()** → capability → context + toolpath (you recovered knowledge)

This trail enables pheromone routing — future sessions can follow the most-used paths through the codebase, just like ants following chemical trails to food sources.