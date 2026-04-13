# MCM: Model Context Memory

## Summary

MCM is a memory system that gives agents self-awareness of their own context budget. The agent can compress its own memory on demand via `mcm_compress()`, saving dense state to a database and continuing with a clean context — never hitting token limits, never losing intent. Memory inflates when relevant and condenses when the agent chooses, not just when the platform forces compaction. The goal is **thinking with the DB**, not **asking the DB** — and **thinking indefinitely**, not **thinking until the context fills up**.

## The Key Innovation: Self-Compaction

Current agent architecture has a critical flaw: the context window fills up, the platform forces compaction, the agent loses everything, and it tries to recover from a summary it didn't choose. This is:
- **Expensive:** every token in the growing context is sent to the frontier model on every turn
- **Passive:** the agent has no awareness of its own context budget
- **Destructive:** compaction is imposed from outside, not chosen from inside
- **Unbounded:** the agent can't work on tasks longer than ~1 context window

MCM gives the agent a tool: `mcm_compress()`. The agent calls it when IT decides it has enough context to compress. This creates a self-awareness loop:

```
Agent works on task → accumulates ~4k tokens of context
Agent thinks: "I have enough understanding to compress"
Agent calls mcm_compress()
  → Dense state saved to DB (NBL, PiNs, landmarks, active warnings)
  → New PiN created: "Session checkpoint: [task summary]"
  → Agent receives compressed state (~200 tokens)
Agent continues with fresh, compact context
Agent calls mcm_recall() when it needs detail from previous work
  → Returns relevant PiNs, file topologies, pheromone routes
Agent never hits token limit
Agent can work INDEFINITELY
```

This is not hypothetical — it's implementable with current OpenCode tool/plugin APIs. And it transforms the cost model:

| Scenario | Tokens per turn (avg) | Turns before compaction | Total useful work |
|----------|----------------------|------------------------|-------------------|
| No MCM | ~8-12k growing | ~15-20 turns | Limited to ~1 context window |
| Platform compaction | ~8-12k, resets at ~100k | ~12-15 turns between compactions | More, but each reset loses intent |
| MCM self-compaction | ~4-6k stable | INFINITE — agent compresses every ~10 turns | **Unbounded** — never loses intent |

### Cost Implications

With self-compaction, the expensive frontier model only ever sees:
1. Compressed state (~200 tokens)
2. Current task context (~2-4k tokens)
3. Tool call results (~500-2k tokens)

Total per turn: ~3-6k tokens. Compare to the current model where turns 10-20 consume 20-50k tokens just from accumulating conversation history.

For auto-research specifically: the agent can run 100+ experiments overnight. Each experiment follows:
1. mcm_compress() after completing the previous experiment (~200 tokens)
2. Read the experiment setup (~1k tokens)
3. Make changes, run tests (~2k tokens)
4. Record results as PiNs (~500 tokens)
5. mcm_compress() again

Cost per experiment: ~5-8k tokens instead of 20-50k. An 8x reduction. With a cheap local model for tool calls and compression, the frontier model only sees the compressed state at decision points.

### Dual-Model Architecture

```
┌─────────────────────────────────────────────┐
│  FRONTIER MODEL (expensive, capable)         │
│  Only sees:                                  │
│  - Compressed state (NBL + warnings)         │
│  - Current task context                       │
│  - Decision points only                        │
│                                               │
│  Cost: ~4-6k tokens/turn instead of 20-50k    │
└────────────────────┬──────────────────────────┘
                     │ mcm_compress() / mcm_recall()
                     ▼
┌─────────────────────────────────────────────┐
│  CHEAP MODEL (local, fast)                    │
│  Handles:                                     │
│  - File reads, glob, grep                     │
│  - Running tests, recording results           │
│  - PiN searches, navigate calls               │
│  - Summarization for compression              │
│                                               │
│  Cost: ~$0 (local) or ~$0.01/task             │
└─────────────────────────────────────────────┘
```

This is the autoresearch pattern adapted for MCM: the expensive model makes decisions, the cheap model does execution. But both share the same memory database. The cheap model creates PiNs that the expensive model reads. The expensive model compresses and the cheap model picks up from the compressed state.

## The Problem

Current architecture: **DB as a service behind tool calls.**

```
Agent reads AGENT.md → "I know enough" → Skips DB tools → Works blind
Agent reads system prompt → "Should call tools" → Forgets → Works blind
Agent calls get_session() → Gets everything at once → Never calls again → Works stale
Agent edits 5 files → Never calls record_edit → DB degrades → Next agent starts blind
```

Four failure modes, all from one root: **the DB is optional.** The agent can work without it, so it often does.

Every workaround — rules in AGENT.md, dependency chains, workflow prompts, auto-injection — treats a symptom. The fundamental problem is architectural: the DB and the agent's context window are separate systems connected by voluntary tool calls.

## The Insight: Compaction as a Model

When an agent's context window fills up, it **compacts** — the model summarizes its context into a shorter form and continues. This is not optional. It's triggered by a threshold. The agent doesn't choose to compact. It happens.

MCM uses this same principle for memory:

| Compaction | MCM |
|-----------|-----|
| Triggered by token threshold | Triggered by action intent |
| Automatic — agent doesn't choose | Automatic — agent doesn't choose |
| Condenses verbose context into summary | Condenses raw events into topology, then landmarks |
| Survives because the summary is dense | Survives because NBL + warnings are dense |
| Agent continues working with compressed state | Agent continues working with compressed state |

The agent doesn't "call a tool" to compact. It happens. MCM makes memory injection happen the same way — not because the agent chose to use a tool, but because a threshold was crossed.

## The Real Innovation: Memory as a Context Layer, Not a Service

The current split between plugin and MCP is an artifact of platform APIs. The plugin hooks into the conversation lifecycle. The MCP provides tools the agent can call. They share a database but serve different purposes.

**MCM unifies them into a single system with a single purpose: put the right information in the context window at the right moment.**

The mechanism exists. The OpenCode plugin API provides:

### 1. `experimental.session.compacting` — Compression Triggered by Context Pressure

Fires when the context window fills. The agent is about to compress. This is the KEY MOMENT — the context window is being redesigned. What we inject here is what survives.

Current behavior: injects verbose session state.
MCM behavior: injects NBL + active warnings + session summary PiN. ~200 tokens. Survives any compaction.

### 2. `session.compacted` — Post-Compression Injection Point

Fires AFTER compaction completes. The agent has just compressed its context. This is the RECOVERY MOMENT — the agent's context is thin. What we inject here defines what the agent knows.

**This hook doesn't exist in our plugin yet. It's available in the OpenCode event system.**

### 3. `tool.execute.before` — Pre-Action Injection Point

Fires BEFORE the agent executes a tool. We can detect write/edit intent and inject file context BEFORE the action happens. The agent sees the context as part of its own thinking, not as a separate tool result.

### 4. `chat.message` — First-Message Injection

Fires on the first user message. This is where we inject the NBL — opaque without get_session().

### 5. Custom Tools (via `tool` export)

The plugin API allows registering custom tools. MCM can register:

- `mcm_recall(query)` — search memory for relevant context
- `mcm_compress()` — manually trigger compression
- `mcm_anchor(title, type, content)` — create a PiN from conversation

These aren't the primary interface (that's automatic injection), but they give the agent explicit access when needed.

### 6. `session.prompt` with `noReply: true` — Silent Context Injection

The OpenCode SDK supports sending messages to a session WITHOUT triggering an AI response. This is how MCM injects context mid-conversation — not as a tool result the agent sees, but as a message part that the agent's next generation incorporates.

**This is the breakthrough mechanism.** It's not:
- A system prompt (static, ignored by session 3)
- A tool call (requires agent choice)
- A dependency chain (requires specific tool order)

It's **context that appears in the conversation stream at the moment it's needed.** The agent doesn't see it as "MCM injected this." It sees it as "I know this file has a gradient warning." The knowledge is simply present.

## The MCM Lifecycle (with Self-Compaction)

```
SESSION START
│
├─ chat.message fires
│  └─ Inject: NBL (30 numbers, ~50 tokens)
│     Agent MUST call get_session() to decode
│     → get_session() returns state + suggested_next
│
├─ Agent reads AGENT.md
│  └─ AGENT.md says: "You have a memory system. Call get_session() to decode NBL.
│                      When context feels heavy, call mcm_compress() to free up space.
│                      You will not lose intent — your state is saved to the graph."
│     No workflow rules. No topology definitions. No NBL decode table.
│     The agent learns the system by using it.
│
├─ Agent works on task, accumulates ~4k tokens of context
│  │
│  ├─ [WANTS TO EDIT A FILE]
│  │  └─ tool.execute.before fires (or mcm_recall on same file)
│  │     └─ Injects: "session_start.py: CORE, conf 0.89, z +0.18
│  │                     Warning: edit_phases_rising
│  │                     Route: → coordinates.py (weight 4.2)"
│  │     Agent sees context BEFORE writing. Incorporates into thinking.
│  │
│  ├─ [EDITS FILE]
│  │  └─ tool.execute.after fires → records edit, tracks unverified
│  │
│  ├─ [CONTEXT FEELS HEAVY — AGENT DECIDES TO COMPRESS]
│  │  └─ Agent calls mcm_compress()
│  │     └─ Python backend:
│  │         1. Saves all uncommitted state to the DB
│  │         2. Creates PiN: "Session checkpoint: [task summary from last 4k tokens]"
│  │         3. Runs session_start.py --ultra-compact
│  │         4. Returns: NBL + active warnings + unverified edits + suggested_next
│  │     └─ Agent receives ~200 tokens of dense state
│  │     └─ Agent continues with clean context, full intent preserved
│  │
│  ├─ [NEEDS DETAIL FROM COMPRESSED CONTEXT]
│  │  └─ Agent calls mcm_recall("session_start.py") or mcm_recall("previous task")
│  │     └─ Returns: PiNs relevant to the query, file topology, pheromone routes
│  │     └─ ~500 tokens, scoped to what the agent asked for
│  │     └─ Agent has the detail it needs WITHOUT the full conversation history
│  │
│  └─ [REPEAT: work → compress → recall → work → compress → ...]
│     The agent works INDEFINITELY without ever hitting token limits.
│
├─ [PLATFORM TRIGGERS COMPACTION ANYWAY] (safety net)
│  └─ session.compacting fires
│     └─ MCM injects: NBL + active warnings + unverified edits (~200 tokens)
│     └─ session.compacted fires
│        └─ MCM injects: "Session recovered. 2 unverified edits remain."
│     └─ Agent recovers from platform compaction the same way
│
└─ Agent finishes work, session goes idle
   └─ session.idle fires
      └─ MCM creates: PiNs for key decisions, updates topologies and pheromone weights
```
SESSION START
│
├─ chat.message fires
│  └─ Inject: NBL (30 numbers, ~50 tokens)
│     Agent MUST call get_session() to decode
│     → get_session() returns state + suggested_next
│
├─ Agent reads AGENT.md
│  └─ AGENT.md says: "You have a memory system. Call get_session() to decode NBL."
│     No workflow rules. No topology definitions. No NBL decode table.
│     The agent learns the system by using it.
│
├─ Agent decides to edit a file
│  └─ tool.execute.before fires
│     └─ MCM runs: navigate(file) + pin_search(file)
│     └─ MCM injects: "session_start.py: CORE, conf 0.89, z +0.18
│                       Warning: edit_phases_rising
│                       Route: → coordinates.py (weight 4.2)"
│     Agent sees this BEFORE writing. Incorporates into thinking.
│
├─ Agent edits file
│  └─ tool.execute.after fires
│     └─ MCM records: file_edit event, unverified edit
│
├─ Context window fills
│  └─ session.compacting fires
│     └─ MCM injects: NBL + active warnings + unverified edits count
│     └─ MCM creates: session summary PiN
│     └─ Context compresses WITH dense memory state
│
├─ session.compacted fires
│  └─ MCM injects: "Session recovered. 2 unverified edits remain.
│                      Next: verify session_start.py, then record_test."
│     Agent continues with compressed but intact memory.
│
└─ Agent finishes work, session goes idle
   └─ session.idle fires
      └─ MCM creates: PiNs for key decisions made this session
      └─ MCM updates: file topologies, pheromone weights, coordinate paths
```

## What Makes This Different From Everything Else

### vs Standard MCP Tools
MCP tools require the agent to CHOOSE to call them. MCM appears in context WITHOUT requiring a choice.

### vs System Prompts
System prompts are STATIC. Same at token 1 and token 100k. MCM is DYNAMIC — context changes based on what the agent is doing.

### vs RAG
RAG retrieves documents based on query similarity. MCM injects context based on ACTION INTENT. You're not searching for "error handling" — you're getting warned about a file's gradient before you edit it.

### vs Dependency Chains
Dependency chains enforce tool call order. The agent can still skip the first tool. MCM makes the first tool automatic — the information is already in context.

### vs Fine-Tuning
Fine-tuning modifies model weights permanently. MCM modifies CONTEXT temporarily. The base model is untouched.

### vs Karpathy's Autoresearch
Autoresearch is a meta-pattern: an agent that iterates on itself automatically. MCM uses a similar principle — the memory system observes its own effectiveness and condenses. Landmarks crystallize from repeated success. Gradient warnings form from repeated failure. The system learns which context is valuable and which is noise, the same way autoresearch learns which hyperparameters work.

**Potential integration:** Use autoresearch's experiment loop pattern to have agents test different MCM injection strategies and converge on what works. Run overnight. Wake up to improved weighting of what to inject when.

## The Implementation: Not a Plugin, Not an MCP, But Both

MCM is a single TypeScript module that runs as an OpenCode plugin AND exposes MCP tools. Same process, same state, same injection logic. The MCP server becomes the query interface for when the agent explicitly wants to search. The plugin is the automatic injection engine.

```
mcm.ts (unified module)
├── PLUGIN HOOKS (automatic, no agent choice)
│   ├── chat.message → NBL injection
│   ├── tool.execute.before → file context injection
│   ├── tool.execute.after → edit tracking + verification warnings
│   ├── session.compacting → NBL + active state
│   ├── session.compacted → recovery injection (NEW)
│   ├── messages.transform → topic-based PiN injection (once per topic)
│   ├── session.idle → PiN creation, topology updates
│   └── event → session state management
│
├── MCP/PLUGIN TOOLS
│   ├── get_session() → decode NBL, return state + suggested_next
│   ├── navigate(file) → file context + topology + warnings (also auto-injected)
│   ├── pin_search(query) → knowledge search
│   ├── pin_add(title, type, content) → create PiN
│   ├── pin_list() → list PiNs
│   ├── pin_link(source, target, relationship) → connect nodes
│   ├── record_test(file, result) → verify edit + record test
│   ├── complete_task(item_id, agent_id, status) → BLOCKS if unverified edits
│   ├── advance_gate(tasks) → BLOCKS if incomplete work
│   │
│   ├── ★ mcm_compress() → AGENT SELF-COMPACTION
│   │   Input: none (or optional: reason, focus_area)
│   │   Behavior:
│   │     1. Saves all uncommitted state to coordinate DB
│   │     2. Creates PiN: "Compression checkpoint: [auto-summary]"
│   │     3. Marks current file topologies as "active" in DB
│   │     4. Runs session_start.py --ultra-compact
│   │     5. Returns: NBL + active warnings + unverified edits + suggested_next
│   │        (~200 tokens — the agent can continue immediately)
│   │   Result: Agent has freed its context and preserved all intent
│   │
│   └── ★ mcm_recall(query) → TARGETED MEMORY RECALL
│       Input: query string (file name, topic, PiN keyword, "previous task")
│       Behavior:
│         1. Searches PiNs, file topologies, gradient warnings for query
│         2. Returns scoped results (~500 tokens)
│         3. Does NOT dump everything — only what's relevant to the query
│       Result: Agent recovers specific detail without loading full history
│
├── ATTENTION ENGINE (Python, called by plugin)
│   ├── Weights context injection by:
│   │   ├── Current action (edit? → inject file context)
│   │   ├── Recency (recent events > old)
│   │   ├── Topology (CORE > EXPLORING)
│   │   ├── Pheromone weight (higher → prioritize)
│   │   └── Pin freshness (new > stale)
│   │
│   └── Returns: what to inject, how much, and in what format
│
└── CONTEXT STATE (shared between plugin + MCP)
    ├── nbl_injected: boolean
    ├── decoded_state: boolean
    ├── navigated_files: Set<string>
    ├── pin_topics: Set<string>
    ├── unverified_edits: Map<session, Set<file>>
    └── warnings_seen: Set<string>
```

### Key Design Decision: Custom Tools vs MCP Tools

OpenCode's plugin API supports `tool` exports — custom tools registered by the plugin that appear alongside built-in tools. These have a MAJOR advantage over MCP tools:

- **No subprocess spawn** — runs in the same process as the plugin
- **Access to plugin state** — can read the context_hash, see what's been injected
- **Faster** — no IPC latency
- **Can return structured data** — Zod schemas for type safety

MCP tools are still useful for external access (other agents, other platforms). But the primary interface should be custom tools.

## AGENT.md After MCM

Before (280 lines of instructions, decode tables, workflow rules):

```markdown
WORKFLOW — EVERY SESSION
1. CHECK session state — already injected, you do not need to call get_session()
2. SEARCH PiNs before any file search: call pin_search("keyword") via MCP
3. EDIT files — plugin auto-records every write/edit to the coordinate DB
4. PIN important decisions: call pin_add() with type "decision"
5. RECORD tests: call record_test(file, "pass"|"fail") after running tests
6. COMPLETE work: call complete_task() or advance_gate() when done

[... 250 more lines of NBL decode tables, topology definitions, etc ...]
```

After (~20 lines, the agent learns by using):

```markdown
# IRIS Memory System

You have a memory system. It injects context when relevant.

Session start: you receive NBL — 30 numbers encoding system state.
Call get_session() to decode it. Every response includes suggested_next.

Critical:
- Never delete data/databases/coordinates.db
- Read gradient warnings before fixing anything they warn about
- Verify edits before recording them (syntax, quality, tests)
```

Everything else — topology definitions, NBL decode table, workflow steps — lives in tool responses. The agent discovers the system by using it.

## Context Degradation: The Real Solution

The fundamental problem: at 50k+ tokens into a conversation, agents degrade. They skip steps they followed perfectly at token 5000.

MCM solves this three ways:

### 1. NBL Survives Any Compaction

30 numbers = ~50 tokens. Even ultra-compact context has room. After compaction, the agent calls get_session() again and has full state.

### 2. Active Warnings Are Scoped to Current Work

Not all warnings — only for files currently being edited. ~20-50 tokens, not the full dump.

### 3. session.compacted Hook: Recovery Injection

**This is the new capability.** After compaction, MCM injects a recovery message:

```
Session recovered from compaction.
Unverified edits: 2 (session_start.py, coordinates.py)
Active warning: session_start.py has edit_phases_rising gradient
NBL: 3 3 0 121 117 22 0 0 0 1 1 25 25 15 10 0 0 1 0 6 0 3 2 2 1 0 0 0 0 0
Call get_session() to restore full context.
```

The agent never has to "remember" what happened before compaction. The system tells it.

### 4. Session Summary PiNs

Each idle session creates a PiN summarizing key decisions. After compaction, the agent can:

```
pin_search("session 36") → "Restructured folder, fixed WORKSPACE_ROOT, updated plugin hooks"
```

This is more powerful than re-injecting full state because it's scoped and searchable.

## Universality: MCM Without OpenCode

The current plugin is OpenCode-specific. But the core MCM concept is universal:

### For Claude Code
Use Claude Code hooks (`hooks` in `.claude/settings.local.json`) — pre/post tool hooks that inject context.

### For Cursor/Windsurf/Other IDEs
Use MCP tools — MCM's MCP server already works with any MCP-compatible agent.

### For API-based Agents
Inject MCM context in the system prompt and manage state server-side. The Python backend (session_start.py, coordinates.py, pin.py) is platform-agnostic.

### For Autonomous Agent Swarms (Autoresearch Pattern)
Each agent creates PiNs for its results. Next agent searches for previous results. MCM becomes the shared memory layer between autonomous agents running experiment loops.

## Open Research Questions

### 1. What triggers context injection?

**Current design:** action intent (write/edit → inject file context).
**Alternative:** token threshold (like compaction). When the agent's contextpasses certain token counts, inject fresh state.
**Research needed:** does the agent incorporate context better when it's action-triggered or threshold-triggered?

### 2. How much context to inject?

**Current design:** NBL (50 tokens) at start, file context (~200 tokens) before edits, warnings (~50 tokens) during work.
**Alternative:** inject more context upfront and let the agent self-select what to use.
**Research needed:** measure task completion rate with different injection sizes.

### 3. Can we use autoresearch to optimize MCM itself?

The autoresearch pattern: an agent runs experiments, measures results, keeps improvements, discards regressions. We could adapt this:

**MCM + Autoresearch = Self-Improving Memory System**

The experiment loop:
```
LOOP FOREVER:
1. mcm_compress() — free context, start clean
2. Pick an MCM parameter to test:
   - Injection timing (before edit vs after vs on first tool call)
   - Injection size (200 tokens vs 500 vs 1000)
   - NBL format (numbers vs JSON vs plain text)
   - suggested_next wording (imperative vs suggestive vs none)
   - Self-compaction threshold (4k vs 8k vs 16k)
3. Run a standard task (e.g., "add error handling to session_start.py")
4. Measure:
   - Did the agent call navigate() before editing?
   - Did the agent call record_test() after testing?
   - Did the agent call mcm_compress() before context filled?
   - How many tokens did the agent consume?
   - Did the agent complete the task successfully?
5. Record results as PiNs: "MCM experiment: injection_timing=before_edit, compliance=0.85, tokens=12k"
6. mcm_compress() — save results, continue
```

The key insight from karpathy's autoresearch: `program.md` is the "research org code" that the agent iterates on. For MCM, the equivalent is the system prompt and AGENT.md — the instructions that drive agent behavior. The autoresearch agent modifies these, runs experiments, and measures compliance rates. The MCM database records the results just like results.tsv.

**MCM can test itself.** The memory system records which injection strategies produced the highest compliance. The next session reads those PiNs and adjusts. The system iterates on its own configuration overnight.

### 4. Should the attention engine be rule-based or learned?

**Current design:** rule-based (if action == edit → inject file context).
**Alternative:** train a small model that predicts what context the agent needs based on conversation history.
**Research needed:** the rule-based approach is simpler and more predictable. A learned model could adapt but might be wrong in surprising ways.

### 5. How does MCM work with multi-agent swarms?

If multiple agents work on the same project:
- Each agent creates PiNs for its decisions
- Each agent sees other agents' PiNs via pin_search
- The coordinate DB handles concurrent access (WAL mode, SQLite)
- Do agents need to see each other's unverified edits? Or just their own?

## Implementation Plan

### Phase 1: Information Asymmetry (Est. 2 hours)
- Modify chat.message hook: inject NBL only
- Strip AGENT.md: remove decode table, topology, workflow rules
- Add suggested_next to all MCP responses
- Test: agent MUST call get_session() to understand state

### Phase 2: Proactive Injection (Est. 4 hours)
- Restore tool.execute.before: detect write/edit → run navigate() + pin_search() → inject as message part
- Add once-per-topic PiN injection in messages.transform
- Implement context_hash state tracking (shared between plugin + MCP)
- Test: agent sees file context before editing without choosing to

### Phase 3: Self-Compaction — mcm_compress() (Est. 4 hours)
- Add `mcm_compress` custom tool via plugin `tool` export
- Behavior: save state to DB → create PiN → return NBL + warnings + suggested_next
- Add `mcm_recall` custom tool: search PiNs + topology for scoped recall
- Update AGENT.md: "When context feels heavy, call mcm_compress(). You will not lose intent."
- Test: agent can compress mid-task and continue with full intent

### Phase 4: Compaction Survival (Est. 2 hours)
- Modify session.compacting: inject NBL + active warnings only (~200 tokens)
- Add session.compacted event: inject recovery message after compaction
- Add session.idle: create session summary PiNs
- Test: after platform compaction, agent recovers full context with get_session()

### Phase 5: Dependency Chain (Est. 2 hours)
- Add navigate() prerequisite to record_edit() in MCP server
- Add unverified edit blocking to complete_task() and advance_gate()
- Add suggested_next to all tool responses
- Test: agent cannot skip verification steps

### Phase 6: Dual-Model Architecture (Est. 4 hours)
- Configure cheap local model (LM Studio) for tool execution and summarization
- Configure frontier model (GPT-4/Claude) for decision points only
- MCM routes: tool calls to cheap model, decisions to frontier model
- Test: total token consumption drops 5-8x for same task

### Phase 7: Autoresearch Self-Testing (Est. 6 hours)
- Set up experiment framework for testing MCM strategies
- Define metrics: workflow compliance rate, tool call rate, edit verification rate, token efficiency
- Implement program.md (like karpathy's autoresearch) that defines the experiment loop
- Run overnight experiments with different injection strategies
- MCM records results as PiNs → next session reads results and adjusts

## The Autoresearch Loop for MCM

Adapted from karpathy/autoresearch. The idea: give an agent the MCM system itself as the experiment target and let it iterate overnight.

```
LOOP FOREVER:
1. mcm_compress() — start clean, ~200 tokens
2. Read last experiment's PiN results (pin_search("mcm experiment"))
3. Choose a parameter to test based on lowest compliance score
4. Modify the parameter (injection timing, size, format, etc.)
5. Run a standard task with the new configuration
6. Measure compliance:
   - Did agent call navigate() before editing? (navigate compliance)
   - Did agent call record_test() after testing? (verification compliance)
   - Did agent call mcm_compress() before context filled? (self-compaction rate)
   - How many tokens consumed? (efficiency)
7. Record results as PiN: "MCM experiment: param=X, compliance=Y, tokens=Z"
8. git commit the change
9. If compliance improved: keep. If worse: revert.
10. mcm_compress() — save state, continue
```

The program.md for this loop would define:
- Standard tasks to test against (add error handling, refactor a function, fix a bug)
- Compliance metrics and how to measure them
- Which parameters are fair game (injection timing, size, NBL format)
- Which are fixed (coordinate DB schema, pheromone math)

This is the self-improving dimension: MCM tests its own configuration and converges on what works best for the specific model and task type being used.

## Sources

- OpenCode Plugin API: https://opencode.ai/docs/plugins/
- OpenCode SDK: https://opencode.ai/docs/sdk/
- MCP Specification: https://modelcontextprotocol.io/specification/latest
- Karpathy Autoresearch: https://github.com/karpathy/autoresearch
- IRIS Architecture: /mnt/c/Users/midas/Agent/IRIS_MEMORY_SYSTEM _ARCHITECTURE.md
- Current Plugin: /mnt/c/Users/midas/.opencode/plugin/bootstrap.ts
- Current MCP Server: /mnt/c/Users/midas/.opencode/mcp-server/index.js
- Current Session Start: /mnt/c/Users/midas/Agent/bootstrap/session_start.py
- Current Coordinates: /mnt/c/Users/midas/Agent/bootstrap/coordinates.py