# MCM Session 4 — Organized Findings & Next Route

## What We Built

### System Changes (Code)
1. **Chain data surfaced to agent** — `get_session()` and `--compact` mode now include `thread_id`, `recent_entries`, and `active_write` from the memory chain. NBL expanded from 30 → 33 values (added chain vector: entries, has_active_write, thread_hash).
2. **PiNs in compact state** — `--compact` mode now includes recent decision/note PiNs so the agent can recall what it was working on after compaction.
3. **Prescriptive chain data in resume prompt** — Instead of "here's what happened," the resume prompt now says "ALREADY EDITED: file.py — do NOT edit again. NEXT: verify with run_command."
4. **edit_file tool** — Targeted edit tool (old_text → new_text) that the model uses naturally when available.
5. **trust_context and efficient system prompts** — trust_context encourages trust without constraining; efficient prompt was catastrophic (model can't recover from errors).
6. **Resume experiment harness** — `--resume` and `--compress-after` flags for two-phase experiments simulating context compaction.
7. **Rich navigate** — `--rich-navigate` flag includes first 30 lines of file in navigate() response.
8. **get_recent_threads()** — New CoordinateStore method for surfacing thread chain data.

### Experiment Infrastructure
- Tasks I/J/K (small file variants)
- System prompts: trust_context, efficient (catastrophic)
- CLI flags: --no-write-file, --rich-navigate, --resume, --compress-after
- A/B testing across qwopus3.5-9b-v3 (local) and MiniMax M2.5 (remote)

---

## Key Findings

### 1. Prescriptive Chain Data Closes the Trust Gap

| Chain Type | MiniMax P2 Turns | MiniMax P2 Input | Re-read? | Re-navigate? |
|------------|-----------------|-----------------|----------|--------------|
| Descriptive | 5 | 12,723 | Yes | Yes |
| Descriptive + PiNs | 6 | 15,605 | Yes | Yes |
| **Prescriptive** | **5** | **11,464** | **No** | **No** |
| **Prescriptive + topology_only** | **3** | **6,724** | **No** | **No** |

Descriptive chain data says "completed: edit_completed:file.py". The model re-reads to verify.
Prescriptive chain data says "ALREADY EDITED: file.py — do NOT edit again. NEXT: verify with run_command." The model trusts it.

### 2. Pheromone Routes Are Scaffolding for Smaller Models

| Model | topology_warnings_summary | topology_only |
|-------|------------------------|---------------|
| qwopus 9b | ✅ Works (4-8 turns) | ❌ CATASTROPHIC (10 turns, 33K tokens, FAILED) |
| MiniMax M2.5 | ✅ Works (5-6 turns) | ✅ Best result (3-4 turns) |

The 9B model needs pheromone routes to stay on track. Without them, it explores wildly (4 mcm_recall calls, get_session, spiraling). MiniMax doesn't need them — removing them saves tokens.

**This confirms: external memory (pheromone routes) compensates for smaller internal capacity.**

### 3. Rich PiNs in Compact State HURT the 9B Model

Adding PiNs to the compact state caused the 9B model to call mcm_recall 2x and get_session 1x before doing anything useful. It explored the PiN system instead of doing the task. MiniMax handled PiNs fine but didn't benefit from them.

### 4. topology Dimensions Are Available for Prescriptive Guidance

The NBL already encodes 5 topology primitives:
- **core** (0) — files the agent has edited multiple times (home base)
- **acquisition** (0) — files the agent is learning (confidence rising)
- **exploration** (4) — files the agent has touched (any interaction)
- **evolution** (0) — files being refactored (confidence falling)
- **orbit** (26) — files connected to the agent's core (edges)

Plus confidence dimensions:
- **system** (0.25) — overall system confidence
- **domain** (0.15) — domain knowledge confidence
- **toolpath** (0.10) — tool usage confidence

These are self-explanatory and can drive prescriptive guidance:
- `core > 0` → "You have core files. Trust your edits on them."
- `exploration > 0` → "You've explored files. Don't re-explore."
- `evolution > 0` → "Some files are being refactored. Be careful."
- `confidence.system < 0.5` → "System confidence is low. Verify changes."

### 5. First-Run vs Resume Are Different Problems

| Problem | Solution | Status |
|---------|----------|--------|
| First-run efficiency | trust_context prompt + edit_file + topology_only (MiniMax) | ✅ Proven |
| Resume after compaction | Prescriptive chain data in system prompt | ✅ Proven |
| 9B model stability | topology_warnings_summary (pheromone routes) | ✅ Proven |
| Context window compaction | User has a solution (MD incoming) | 🔜 Pending |

---

## Best Configs Per Model

### MiniMax M2.5 (larger model)
- **First-run**: trust_context + topology_only + edit_file
- **Resume**: trust_context + topology_only + prescriptive chain data
- **Result**: 3 turns, 6,724 input tokens, zero redundant calls

### qwopus3.5-9b-v3 (smaller model)
- **First-run**: trust_context + topology_warnings_summary + edit_file
- **Resume**: trust_context + topology_warnings_summary + prescriptive chain data
- **Result**: 5 turns, 13,609 input tokens, no re-navigate
- **NEVER use topology_only** — causes catastrophic failure

---

## Open Questions / Next Route

1. **Prescriptive guidance as system prompt** — User wants this baked into the input system prompt, not as a separate skill. The topology dimensions (core, acquisition, exploration, evolution, orbit) and confidence dimensions can drive this.

2. **Context window compaction** — User has a solution for doing this without triggering OpenCode's built-in compaction. MD incoming.

3. **Model-adaptive config** — The optimal config differs by model size. Need a way to detect model capability and adjust topology depth, prompt style, and chain data format accordingly.

4. **Active write resume** — Haven't tested resuming from an incomplete write (chain has active_write but no completed entry). This is the real MCM-26 use case.

---

## DCP Plugin Integration

### What Was Installed

- **DCP plugin** (`@tarquinen/opencode-dcp`) added to `.opencode/opencode.json`
- **DCP config** at `.opencode/dcp.jsonc` with MCM-protective settings

### DCP Configuration

| Setting | Value | Purpose |
|---------|-------|---------|
| `compress.permission` | `allow` | Agent can call compress on-demand |
| `compress.maxContextLimit` | `999999` | Never auto-trigger compression |
| `compress.minContextLimit` | `999999` | Never auto-trigger compression |
| `compress.nudgeFrequency` | `999` | Never nudge for compression |
| `compress.protectedTools` | 14 MCM tools | MCM tool outputs preserved in compression summaries |
| `compress.protectUserMessages` | `true` | User messages never pruned |
| `turnProtection.turns` | `6` | Last 6 turns of tool outputs protected from ALL pruning |
| `deduplication.enabled` | `true` | Automatic dedup of repeated tool calls |
| `deduplication.protectedTools` | 14 MCM tools | MCM tools never deduplicated |
| `purgeErrors.enabled` | `true` | Error outputs pruned after 4 turns |
| `purgeErrors.protectedTools` | 4 MCM tools | Navigation/state tools protected from error purge |
| `commands.protectedTools` | 11 MCM tools | MCM tools protected from `/dcp sweep` |

### How DCP and session.compacting Coexist

- **DCP**: Prunes stale tool outputs from context window (dedup, error purge, on-demand compress). Never auto-triggers compression.
- **session.compacting**: Fires when OpenCode compacts context. Injects NBL + prescriptive chain data + checkpoint.
- **No conflict**: DCP prunes old outputs, session.compacting injects fresh state. They operate at different layers.

### Prescriptive Chain Data in Bootstrap Plugin

The `session.compacting` hook in `bootstrap.ts` now parses chain data from the compact state and generates prescriptive guidance:

```
## Prescriptive Chain Guidance
Thread: immortus:thread-5efe-only
Chain entries: 5
✅ ALREADY EDITED: bootstrap/target_small.py — do NOT edit or re-read these files again
→ NEXT: Verify edits with run_command, then call record_edit and record_test

IMPORTANT: Trust the chain data above. Do NOT re-read or re-navigate files you already worked with.
```

This is injected alongside the MCM checkpoint and NBL when OpenCode compacts context.