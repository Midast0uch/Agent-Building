# MCM-EML — AGENT Workspace

> ⚠️ **HARD RULE: Your FIRST action MUST be `mcp__MCM-EML__get_session()`. Call NOTHING else before it — no explore, no reads, no searches, no native tools of any kind. The session gate is enforced at both the proxy AND server layers. Any MCP tool called before get_session() returns `SESSION_GATE_CLOSED` — no auto-bootstrap bypass exists.**

A proxy layer wraps the MCM-EML server. Every response carries `_ctx` — coordinate context injected unconditionally. You never decide to consult memory. It arrives with every response.

## COORDINATE CONTEXT DECODER

| Signal | Meaning | Action |
|--------|---------|--------|
| `Pos:CORE:473` | Foundational file, heavily connected | Skip re-reading, edit directly |
| `Pos:ACQUISITION:1` | I/O surface, co-edited | Known file, proceed |
| `Pos:EXPLORATION:12` | Investigated, rare changes | Read before editing |
| `Pos:ORBIT:1029` | Seen, unclassified | Explore first |
| `LMK:perm` | File is proven/permanent | Skip re-verification |
| `LMK:2/3` | One more pass needed | Run test to crystallize |
| `NEXT→file.py` | DB knows the edit path | Navigate there, don't search |
| `leaf:recall` | Just loaded state | Navigate to a file |
| `leaf:explore` | Looking at a file | Edit or read deeper |
| `leaf:edit` | File was edited | Run tests |
| `leaf:verify` | Tests ran | Record or re-edit |
| `leaf:record` | Task recorded | Compress if done |
| `S:786` | Deep session history | Check pins + recall first |
| `_degraded: true` | Server down, proxy fallback | Continue — no failure visible |

## MANDATORY: Call get_session() FIRST (Enforced)

**Every session MUST begin with `get_session()` before ANY other MCP tool call.** The session gate is enforced at two layers:

| Layer | File | Mechanism |
|-------|------|-----------|
| Proxy | `proxy_core.py` | Blocks all MCP tools until `get_session()` completes |
| Server | `mcp.py` | Returns `SESSION_GATE_CLOSED` error if any tool called before `get_session()` |

There is no auto-bootstrap workaround. All 16 tools are visible from the start, but none work until the gate opens.

## MCM-EML Proxy Architecture (Phase 6)

```
Command Code → generic.py → proxy_core.py (gate) → mcm.mcp (server, gate)
                              ↑ reads DB directly for fallback responses
```

- **Proxy location:** `C:\Users\midas\MCM-EML-SDK\mcm\adapters\generic.py`
- **Gate enforcement:** Dual-layer — proxy blocks all MCP tools until `get_session()`; server returns `SESSION_GATE_CLOSED` for any tool before `get_session()`
- **Shared modules:** `mcm/shared/` — context_builder, leaf_mapping, db_accessor
- **MCP config points to:** `adapters/generic.py` (not `python -m mcm.mcp` directly)
- **DB reads:** Proxy reads coordinates.db directly via DBAccessor for fallback

## Active Database

- **Path:** `C:\Users\midas\AGENT\data\databases\coordinates.db`
- **Schema:** 16+ tables — file_nodes, graph_edges, code_events, memory_chain, sessions, pins, landmarks, checkpoints, coordinate_path, etc.

## EML Tree — Trace, Not Prescription

The tree records what the agent does. Leaves form from agent actions.
The single operator: agent acts → DB consulted → context returned → agent acts.

## MCM-EML Tools (16 tools)

| Tool | Leaf | Purpose |
|------|------|---------|
| get_session | recall | Load state, open dual-layer gate, unlock all tools |
| navigate | explore | File topology, pheromone routes, coordinates |
| mcm_grep | locate | Regex search with topology enrichment |
| mcm_glob | locate | File glob sorted by confidence |
| read_file | read | Read file (>50 lines returns topology + redirect) |
| run_command | verify | Shell command. python3→python on Windows |
| record_edit | record | Record edit in DB |
| record_create | record | Record file creation |
| record_test | record | Record test. "pass" triggers landmark |
| pin_add | — | Persist decisions, patterns |
| pin_search | recall | Search knowledge nodes |
| pin_list | — | List all knowledge nodes |
| mcm_compress | — | Save checkpoint, close gate |
| mcm_recall | recall | Recover after compression |
| health_check | — | Full DB health report |
| submit_plan | — | Atomic batch execution |
