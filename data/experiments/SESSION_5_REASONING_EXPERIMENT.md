# Session 5 — Reasoning Hooks Experiment Plan

## Hypothesis

Injecting prescriptive reasoning rules derived from DB state (topology, confidence, pheromone routes) into the agent's context will reduce redundant tool calls (re-reads, re-navigates) and improve decision quality compared to the current approach of just showing raw state data.

**Root cause**: Session 4 Finding 4 identified that topology dimensions can drive prescriptive guidance, but this was never implemented. The agent *sees* topology/confidence/routes but has no protocol for *reasoning with them*.

## Three Injection Layers

### Layer A: NBL Expansion (State Bits)
- Add 1 vector (3 values) to NBL: `reasoning_flags = (edit_trust, explore_guidance, confidence_level)`
- MCP server decodes these into prescriptive rules in `get_session()` response
- **When**: Session start, after compaction
- **Scope**: Global — applies to all decisions in the session

### Layer B: navigate() Response Enrichment
- Add `reasoning` field to `navigate()` response with file-specific rules
- Rules derived from file's topology purpose + pheromone routes + gradient warnings
- **When**: Every file navigation
- **Scope**: File-specific — applies to the current file being worked on

### Layer C: get_session() Reasoning Block
- Add `reasoning` field to `get_session()` response with global rules
- Rules derived from overall system state (confidence, topology distribution, PiN count)
- **When**: Session start, after compaction
- **Scope**: Global — applies to overall session strategy

## Experiment Design

### Task
Use existing experiment tasks (I, J, K) from `experiment.py` — small file edits that require navigation, reading, editing, and verification.

### Conditions (A/B Test)

| Condition | NBL Expansion | navigate() Reasoning | get_session() Reasoning |
|-----------|:---:|:---:|:---:|
| **Baseline** | ❌ | ❌ | ❌ |
| **A: NBL only** | ✅ | ❌ | ❌ |
| **B: Navigate only** | ❌ | ✅ | ❌ |
| **C: Session only** | ❌ | ❌ | ✅ |
| **D: All three** | ✅ | ✅ | ✅ |

### Metrics

| Metric | How to Measure | What It Proves |
|--------|---------------|----------------|
| **Re-reads** | Count `read_file` calls for already-read files | Reasoning hooks reduce redundant reads |
| **Re-navigates** | Count `navigate()` calls for already-navigated files | Reasoning hooks reduce redundant navigations |
| **Total turns** | Count agent turns to complete task | Reasoning hooks improve efficiency |
| **Total tokens** | Count input tokens | Reasoning hooks reduce token waste |
| **Decision quality** | Manual review: did the agent make good decisions? | Reasoning hooks improve decision-making |
| **PiN usage** | Count `pin_search` calls before decisions | Reasoning hooks increase PiN awareness |

### Expected Results

Based on Session 4 findings:
- **Layer A (NBL)**: Should help all models — prescriptive data in context is proven (Finding 1)
- **Layer B (navigate)**: Should help most — file-specific guidance at the point of action
- **Layer C (session)**: Should help smaller models — global guidance compensates for limited capacity
- **Layer D (All)**: Best result — layered approach covers all decision points

### Implementation Steps

1. **Add `reasoning` section to `behavior_primitives.json`** ✅ Done
2. **Expand NBL in `session_start.py`** — Add reasoning_flags vector to `generate_nbl()`
3. **Decode reasoning in MCP server** — `get_session()` reads NBL reasoning bits and injects rules
4. **Enrich navigate() response** — Add `reasoning` field based on file topology + routes
5. **Enrich get_session() response** — Add `reasoning` field based on overall state
6. **Add experiment flags** — `--reasoning=none|nbl|navigate|session|all` in `experiment.py`
7. **Run experiments** — A/B test across conditions, measure metrics
8. **Analyze results** — Compare with Session 4 baseline

### Success Criteria

- **Primary**: 20%+ reduction in re-reads/re-navigates compared to baseline
- **Secondary**: No increase in total turns (reasoning shouldn't add overhead)
- **Tertiary**: Improved decision quality (measured by PiN usage and manual review)

## Layer 2 Implications

At Layer 2, these reasoning hooks become **action JSON modules** — structured decision trees that the Mycelium agent follows programmatically. The same IF/THEN rules, but executed as code rather than injected as prompts.

The `reasoning` section in `behavior_primitives.json` is the Layer 1 prototype. When we validate it works, the same structure becomes the schema for Layer 2 action modules.