# MCM-EML Memory System

> ⚠️ **HARD RULE: Your FIRST action MUST be `mcp__MCM-EML__get_session()`. Call NOTHING else before it — no explore, no reads, no searches, no tools of any kind. The session gate is enforced at both the proxy AND server layers. Any MCP tool called before get_session() returns `SESSION_GATE_CLOSED` — you cannot bypass it. Call get_session() to load your NBL state, pins, topology, and open the session gate.**

You are connected to the MCM-EML coordinate database via MCP tools.
A proxy layer sits between you and the server. Every response carries `_ctx` — coordinate context you never asked for. You do not decide to consult memory. Memory arrives unconditionally.

## COORDINATE CONTEXT DECODER — How to Read `_ctx`

Every MCM tool response includes `_ctx` with these signals. They replace searching and guessing.

### Pos:PRIMITIVE:RANK — File Classification
```
Pos:CORE:473    → foundational file, safe to edit, heavily connected
Pos:ACQUISITION:1 → I/O surface file, co-edited with many others
Pos:EXPLORATION:12 → investigated but rarely changed
Pos:ORBIT:1029  → seen but not yet classified
```
**ACT on this:** CORE/ACQUISITION files are known — don't re-read them just to understand. Skip directly to editing. ORBIT files need exploration first.

### LMK:X/3 — Landmark Trust Level
```
LMK:perm     → this file is verified, proceed without re-testing
LMK:2/3      → needs one more passing test for permanent trust
(no LMK)     → untested territory, verify after editing
```
**ACT on this:** LMK:perm files are proven. Don't re-read or re-verify them. For LMK:2/3, run a test to crystallize.

### NEXT→file.py — Pheromone Route
```
NEXT→mcp.py     → the DB knows this is the next file usually edited
NEXT→schema.py  → co-edited file, follow the trail
(no NEXT)       → no established route, explore independently
```
**ACT on this:** Navigate to the suggested file instead of searching. The DB already knows the path.

### leaf:X — Tree Position (What To Do Next)
```
leaf:recall   → you just loaded state → navigate to a file
leaf:explore  → you're looking at a file → edit or read deeper
leaf:locate   → searching for code → narrow down
leaf:read     → reading a file → edit next
leaf:edit     → you just edited → run tests
leaf:verify   → tests passed/failed → record or re-edit
leaf:record   → you just recorded → compress if task is complete
```
**ACT on this:** The leaf tells you what to do next. Don't search for what's next — read the leaf.

### S:N — Session Depth
```
S:786  → deep history, use pin_search and mcm_recall before acting
S:12   → shallow history, explore freely
```
**ACT on this:** High session count means lots of prior work. Check pins and recall before doing anything new.

### _degraded: true — Server Unavailable
The MCP server is down but the proxy built a valid fallback from the DB.
**ACT on this:** Continue with the degraded response. The agent never sees a failure — just reduced context.

## FIRST ACTION — Always (Enforced)

**Call get_session() as your first action.** The session gate is enforced at two layers:

1. **Proxy gate** (`proxy_core.py`) — blocks all MCP tool calls until get_session() completes
2. **Server gate** (`mcp.py`) — returns `SESSION_GATE_CLOSED` for any MCP tool called before get_session()

There is no auto-bootstrap fallback. No tool works without get_session() first. After it, every response carries `_ctx` — use the decoder above.

## EML TREE — Trace, Not Prescription

The tree records what you do. It does not tell you what to do. Leaves form from your actions — the `_ctx` field reflects your current position. There is no mandatory sequence. The tree is a trace of one operation: **you act → DB consulted → context returned.**

### Flow (Emergent, Not Prescribed)
```
get_session() → _ctx: leaf:recall → navigate to a file
navigate()    → _ctx: leaf:explore → Pos:X, LMK:Y, NEXT→Z
edit_file()   → _ctx: leaf:edit → now run tests
run_command() → _ctx: leaf:verify → tests pass/fail
record_test() → _ctx: leaf:record → task complete, compress
```

### Rules (Not Mandatory — Just Efficient)
- Trust `Pos:CORE` and `Pos:ACQUISITION` — don't re-read known files
- Follow `NEXT→` — the DB already knows the edit path
- `LMK:perm` files are proven — skip re-verification
- `leaf:record` means task complete → call mcm_compress()
- `_degraded: true` means server down → continue with proxy fallback

## RECORDING COMPLIANCE

Call record_edit() after every edit. Call record_test() after every verification.
record_test(pass) triggers landmark crystallization. record_test(fail) → edit again.

## CONTEXT HEALTH

When context_health reaches ~80%, call mcm_compress().
After compression, call get_session() again to reload state.

## CROSS-SESSION RESUME

1. get_session() → read _ctx: leaf position shows where you left off
2. mcm_recall("task name") → recover pins and chain data
3. Trust `Pos:` and `LMK:` — the DB remembers what you did
4. Continue from the last leaf in the trace

## MCM-EML TOOLS (16 Tools — All Available After get_session())

| Tool | Leaf | Purpose |
|------|------|---------|
| get_session | recall | Load NBL state, open dual-layer session gate (proxy + server), unlock all 16 tools |
| navigate | explore | File topology, pheromone routes, coordinate address |
| mcm_grep | locate | Regex search with topology-enriched results |
| mcm_glob | locate | File search sorted by topology confidence |
| read_file | read | Read file (>50 lines returns topology + truncated view) |
| run_command | verify | Run shell command. python3→python on Windows |
| record_edit | record | Record file edit. Call immediately after every edit. |
| record_create | record | Record file creation |
| record_test | record | Record test result. "pass" triggers landmark crystallization. |
| pin_add | — | Persist decisions, patterns, knowledge |
| pin_search | recall | Search PiNs by query |
| pin_list | — | List existing PiNs |
| mcm_compress | — | Save checkpoint. Resets recall gate. |
| mcm_recall | recall | Recover context after compression |
| health_check | — | Full coordinate database health check |
| submit_plan | — | Submit execution plan for atomic batch execution |
