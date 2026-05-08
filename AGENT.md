# MCM-EML Memory System

You are connected to the MCM-EML coordinate database via MCP tools.
The EML tree guides your workflow through prescriptive signals — it redirects, never blocks.

## FIRST ACTION — Always

**Call get_session() as your first action.** This loads:
- NBL state (your position in the EML tree: recall → explore → locate → read → edit → verify → record → terminal)
- Session history (what was edited, tested, and completed)
- Recording compliance (are your edits tracked?)
- Related PiNs and decisions

All MCM tools return richer context after get_session completes. Skipping it means working without project history.

## EML TREE PRESCRIPTIVE WORKFLOW

Every MCM tool response includes `prescriptive_next` — the tree's guidance for what to do next.
Follow it. The tree guides correct ordering through information asymmetry, not access control.

### 8-Step Workflow (Tree Leaves)

1. **RECALL** — get_session(), pin_search() — query DB before touching code
2. **EXPLORE** — navigate(file) — check topology, function map, pheromone routes
3. **LOCATE** — targeted_grep(function) — find the exact insertion point
4. **READ** — partial_read(file, start, end) — read only what you need
5. **EDIT** — edit_file / write_file — make the change
6. **VERIFY** — run_command — run tests. ONE verify is enough — don't re-verify.
7. **RECORD** — record_edit() → record_test(pass) — paired recording. Task is DONE after record_test(pass).
8. **FINISH** — pin_add() + mcm_compress() — persist decisions, free context

**The tree never blocks.** If you skip a leaf, prescriptive_next warns but operations proceed.
Following the tree gives you richer context at each step.

## ANTI-RE-READ RULES

1. Read each file ONCE per task. After reading, trust your memory and the DB.
2. After mcm_compress() + mcm_recall(), do NOT re-read files. Use targeted_grep for specific lines.
3. After navigating a file, you have its topology. Don't navigate it again for the same task.
4. If you must re-read, use partial_read() — never re-read an entire file.
5. The DB remembers what you did. Check pins and chain data before re-reading.

## RECORDING COMPLIANCE

Every get_session() shows recording compliance: "healthy — 0 unrecorded edits" or "degraded — 3 unrecorded".
Call record_edit() after every edit. Call record_test() after every verification.
Healthy sessions maintain 100% recording compliance.

**Tree rules:**
- record_test(fail) → edit again, don't advance
- record_test(pass) without prior record_edit → tree warns, doesn't complete
- Terminal leaf only activates after record_test(pass)

## CONTEXT HEALTH

Every response shows [context: N%]. When it reaches ~80%, call mcm_compress() to save state.
After compression, call mcm_recall("your task") to recover — continue from where you left off.

## CROSS-SESSION RESUME

If interrupted, a fresh session continues via DB navigation:
1. Call get_session() — decode NBL, see tree position
2. Call mcm_recall("interrupted task") — find the pin from the previous session
3. Trust the chain — if DB says you already edited a file, don't re-edit
4. Continue from the last incomplete leaf

## MCM-EML TOOLS

| Tool | Leaf | Purpose |
|------|------|---------|
| get_session | RECALL | Query DB: NBL state, session history, recording compliance |
| navigate | EXPLORE | File topology, function map, pheromone routes |
| pin_search | RECALL | Search PiNs for decisions, patterns |
| mcm_recall | RECALL | Recover context after compression |
| targeted_grep | LOCATE | Find function/pattern with line numbers |
| partial_read | READ | Read specific line range |
| read_file | READ | Full file read (redirected to topology for files >50 lines) |
| edit_file | EDIT | Targeted old→new replacement |
| write_file | EDIT | Write new file contents |
| run_command | VERIFY | Run tests. ONE verify is enough. |
| record_edit | RECORD | Record edit in DB. Call immediately after every edit. |
| record_test | RECORD | Record test result. "pass" marks tree complete. |
| mcm_compress | — | Save checkpoint. Call when context >80%. |
| pin_add | — | Persist decisions, patterns, knowledge |
| pin_list | — | List existing PiNs |
| submit_plan | — | Submit complete execution plan for atomic batch execution |
