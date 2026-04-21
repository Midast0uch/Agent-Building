Here's an updated **Markdown guide** that directly addresses your concern: since your agent already actively **thinks with**, **navigates**, and **updates** the coordinate graph DB in real time, you don't want pruning to redundantly store tool outputs back into the DB (which would create unnecessary duplicates or bloat).

The focus shifts to **non-redundant pruning** — simply removing or hiding stale tool call outputs from the live context window (via placeholders or ephemeral modifications) without any extra storage step to your graph. Your DB remains the authoritative, up-to-date source; the graph handles all navigation, updates, and relevance routing. Old tool outputs become transient and disposable once superseded.

# Dynamic Context Window with Coordinate Graph DB – Non-Redundant Pruning

## Overview

Your agent already maintains the coordinate graph DB as the single source of truth. It thinks with the DB, navigates coordinates, updates nodes/edges, and decodes relevant context into **NBL** on demand. 

In this refined setup:
- Tool call outputs are treated as **temporary artifacts** only.
- Pruning removes or replaces them in the context window **without** offloading/storing them again to the graph DB.
- This avoids duplicates entirely while keeping the context lean.
- Relevance and state live exclusively in your graph — no repeated payment for old tool results in the LLM prompt.
- Pruning stays **zero-cost** and **non-destructive** (original session history remains intact for reference; only the view sent to the LLM is cleaned).

Result: Tool outputs effectively "disappear" from ongoing context billing after they are no longer relevant, without touching your DB again.

## Core Principles for This Implementation

- **Pruning is Ephemeral and Context-Only**: Use hooks or plugins that modify the message list **just before** it is sent to the LLM. Changes do not alter the underlying session history.
- **No DB Write During Prune**: Skip any storage/offload step. The graph is already updated by the agent during normal operation — no need to re-store tool outputs.
- **Deduplication and Relevance-First**: Prioritize removing duplicates (e.g., repeated file reads after changes) or superseded outputs (e.g., old grep results after code edits).
- **Graph Remains Authoritative**: All task state, decisions, and navigation live in coordinates. Pruning simply trusts the graph to re-inject whatever is needed via your sophisticated routing.

## Recommended Approaches

### Option 1: Leverage DCP Plugin with Adjusted Strategies (Easiest)

The **Dynamic Context Pruning (DCP)** plugin excels at exactly this: it prunes obsolete tool outputs by replacing them with lightweight placeholders **without modifying the session history**. It supports strategies like:
- Deduplication (keeps only the most recent instance of repeated tool calls/arguments).
- Relevance-based cleanup (removes tools no longer needed for the current task).
- Superseding writes or edits automatically.

**How to Align with Your Graph DB**:
- Install/Enable DCP.
- Configure it to focus purely on tool output cleanup (enable deduplication and automatic strategies; disable or minimize any "compress" that involves summaries if you want zero LLM involvement).
- Protect key elements if needed (e.g., certain protected tools or patterns), but let most routine tool outputs get pruned once they are stale.
- Since your agent already updates the graph in real time, DCP's pruning won't create duplicates — it just clears the bloat from the prompt.
- Trigger via DCP commands/tools at logical points or let it run on idle/automatic.

This keeps sessions well under context limits (users report 50k+ token savings routinely, often staying below 50% usage) while your graph handles all intelligence.

### Option 2: Integrate Lightweight Pruning Logic into Your Existing Graph Plugin

Extend your current coordinate graph plugin to include a **context-only pruning layer** (using OpenCode's plugin hooks, particularly the "context" event or pre-LLM transforms).

**Key Adjustments to Avoid Duplicates**:
- In the pruning hook: Scan for tool result messages that are no longer relevant (based on recency, task focus, or simple rules — no heavy analysis needed).
- Replace bulky tool outputs with minimal placeholders (e.g., a short note like "[Tool output superseded – refer to graph coordinates for current state]").
- **Do not** store or offload the full output to the DB — your agent has already incorporated any useful info via its normal thinking/navigating/updating cycle.
- The hook operates on a deep copy of messages sent to the LLM, so the change is ephemeral and cache-friendly where possible.
- Optionally tie pruning decisions lightly to your graph (e.g., check if a coordinate already reflects the latest state for that tool's purpose).

This creates a unified plugin where the graph manages state and the pruning hook keeps the window dynamic — all without redundant DB writes.

## High-Level Workflow

1. **Agent Operation (Unchanged)**: Your agent thinks with/navigates/updates the coordinate graph DB as normal. Tool calls produce outputs that temporarily enter context.
2. **Trigger Pruning**: At breakpoints, on idle, or via hook before LLM requests (manual command, automatic strategy, or plugin event).
3. **Clean Context Only**: Identify stale/duplicate tool outputs → replace with tiny placeholders (or remove if fully superseded). **No write to DB**.
4. **Graph Routing Takes Over**: For any needed info, your existing sophisticated routing queries coordinates and injects decoded NBL chunks sparingly into the prompt.
5. **Monitor Savings**: Use built-in context stats or DCP reporting to confirm token reduction (tool outputs stop inflating every turn).

Old tool calls become effectively transient — paid for once when generated, then pruned from future context without duplication or extra cost.

## Advantages in Your Setup

- Eliminates duplicate storage risk entirely.
- Maximizes token savings from pruning (tool outputs often dominate context; removing them can free 20k–100k+ tokens per sweep depending on session activity).
- Keeps your graph clean and authoritative — no bloat from redundant tool artifacts.
- Maintains agent intelligence: the DB + routing provide better, more structured context than raw tool dumps ever could.
- Zero (or near-zero) usage spike for pruning itself when using rule-based/deduplication strategies.

## Configuration Tips

- In `opencode.json`: Disable or minimize auto full-compaction; rely on pruning strategies. Tune reserved buffer lower for more proactive cleanups.
- For DCP: Enable deduplication and supersede strategies; adjust protected tools if your graph already covers certain outputs.
- For custom integration: Use context hooks to apply pruning just-in-time before each LLM call.
- Combine with task-focused injection: Let your graph routing decide what (if anything) needs to appear alongside the pruned view.

## Potential Enhancements

- Add simple relevance rules in the pruner (e.g., prune anything older than N turns unless tied to active graph coordinates).
- Support for superseding logic (e.g., after a write/edit tool succeeds, automatically prune prior related reads).
- Logging of pruned items (for debugging) without affecting the DB.
- Branch-aware behavior so pruning respects session branches while the graph stays shared.

## Conclusion

Because your agent is already fully integrated with the coordinate graph (thinking, navigating, and updating in real time), pruning can be **purely reductive** on the context window side. Use DCP for battle-tested, zero-duplication tool output cleanup, or integrate a lightweight context hook into your existing plugin. Either way, tool calls stop persisting in the prompt, your DB remains the sole source of truth (decoding to NBL as needed), and you avoid paying for the same data repeatedly.

This keeps long sessions efficient, context lean, and your graph-centric architecture pure. Start with DCP's deduplication strategies for quick wins, then refine based on your observed token breakdowns. Monitor with context commands after pruning runs to validate the savings without any redundancy.