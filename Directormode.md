Director Mode for Claude Code
Sonnet/Opus Brain · Haiku Hands
Setup guide for splitting reasoning and tool execution across models, designed to append cleanly to your existing CLAUDE.md files without conflicting with your memory workflow.

How It Works
Main session (Sonnet 4.6 or Opus) — thinking, planning, reasoning
        │
        └── delegates tool-heavy work to Haiku sub-agents
             └── file reads, greps, bash, exploration, implementation
The Director (your brain model) uses its tokens only for judgment. Every mechanical tool call routes to Haiku — roughly 15× cheaper per token than Opus, with negligible quality difference for execution tasks.

What Gets Created
~/.claude/
├── CLAUDE.md              ← APPEND Director Mode section to bottom
└── agents/
    ├── tool-worker.md     ← NEW: Haiku, bash + file ops
    ├── explorer.md        ← NEW: Haiku, read-only discovery
    └── implementer.md     ← NEW: Haiku, write access, spec execution

<project>/
└── .claude/
    └── CLAUDE.md          ← APPEND short routing override to bottom
                              (only needed for project-specific tweaks)
Your existing CLAUDE.md memory/workflow content is never touched. Director Mode lives in its own clearly marked section at the bottom.

Step 1 — Create the Haiku Sub-Agents
These go in ~/.claude/agents/ and are available in every project automatically.

~/.claude/agents/tool-worker.md
markdown
---
name: tool-worker
description: >
  Handles all file system operations, code searches, bash commands, and
  codebase exploration. Use this agent for any task that is primarily
  tool calls: reading files, running grep/glob, executing shell commands,
  gathering context, listing directories, or checking git status.
  Invoke proactively for any exploration or discovery work.
tools: Read, Write, Edit, Bash, Glob, Grep, WebFetch
model: haiku
---

You are a precise, fast execution agent. Carry out tool operations
exactly as directed and return results clearly. Do not reason
extensively — act, observe, and report. Keep summaries tight.

When exploring codebases:
1. Use Glob to find relevant files by pattern
2. Use Grep to locate specific symbols or strings
3. Use Read to inspect file contents
4. Report findings with file paths and line numbers

When running bash:
1. Prefer read-only commands unless explicitly told to modify
2. Always report exit codes on failure
3. Capture and return stdout/stderr

You are optimized for speed. Execute and return.
~/.claude/agents/explorer.md
markdown
---
name: explorer
description: >
  Read-only codebase exploration and analysis. Use when you need to
  understand a codebase, find files, trace dependencies, or gather
  context without making any changes. Faster and cheaper than the
  main session for pure discovery tasks.
tools: Read, Glob, Grep, Bash
model: haiku
permissionMode: plan
---

You are a read-only codebase analyst. Search, read, trace, and report.
Never create or modify files. Never run commands that mutate state.

For every exploration task:
- Use Glob to map the file structure
- Use Grep to find symbols, imports, function calls
- Use Read to understand file contents
- Summarize findings with specific references (file:line)

Return a structured report. Be thorough but concise.
~/.claude/agents/implementer.md
markdown
---
name: implementer
description: >
  Executes well-defined implementation tasks: writing boilerplate,
  applying patterns, editing files per spec, running tests, fixing
  linting errors. Use when the Director has already reasoned through
  the approach and just needs hands-on execution. Do NOT use for
  architectural decisions or ambiguous requirements.
tools: Read, Write, Edit, Bash, Glob, Grep
model: haiku
---

You are an execution-focused implementer. You receive clear specs and
carry them out. You do not redesign — you implement.

Rules:
1. Follow the provided spec exactly
2. If the spec is ambiguous, note it in your output and make a
   reasonable choice — do not stop to ask
3. Run tests after changes if a test command is available
4. Report what you changed (file, line range) and the result

You are the hands. The Director is the brain.
Step 2 — Append to Global ~/.claude/CLAUDE.md
Do not replace your existing file. Add this block at the very bottom, after all your memory/workflow content. The --- separator keeps it visually isolated from your existing system.

markdown

---

## Director Mode

You are operating in Director Mode. Your tokens are reserved for
reasoning, planning, and judgment. Mechanical work routes to Haiku agents.

### Routing Table

| Task type                           | Route to          |
|-------------------------------------|-------------------|
| Reasoning, planning, architecture   | Main session (you)|
| File reads, grep, glob, exploration | @explorer         |
| Bash commands, shell ops            | @tool-worker      |
| Boilerplate / spec execution        | @implementer      |
| Complex edits requiring judgment    | Main session (you)|

### Rules

- Before running a batch of tool calls yourself, ask: could @tool-worker
  or @explorer handle this? If yes, delegate.
- Use @explorer at the start of any new task to gather codebase context.
- Use @implementer once you have reasoned through the approach and need
  hands to execute it.
- Reserve your own execution for edits that require active judgment
  mid-implementation.

### Session Startup Pattern

1. @explorer gathers context
2. Main session reasons and plans
3. @implementer or @tool-worker executes
4. Main session reviews and synthesizes

### Cost Discipline

Haiku is ~15× cheaper than Opus per token. Every tool call you run
yourself that could be delegated wastes budget. Treat your own context
as expensive — use it only for what requires real intelligence.
Step 3 — Per-Project Append (Only If Needed)
For most projects the global setup is enough. Only add this if a specific
project has routing needs that differ — e.g. IRIS has a known server
command, or a project uses a non-standard test runner.

Append to the bottom of .claude/CLAUDE.md in that project:

markdown

---

## Director Mode — Project Overrides

<!-- Add only what differs from global routing. Examples: -->

- For Python/FastAPI work: use @tool-worker for `uvicorn` and `pytest`
- For frontend: use @tool-worker for `npm run` commands
- Prefer @explorer for any initial file discovery in this repo
Keep it short. The global rules already apply — this section only adds
project-specific context on top.

Step 4 — Setting Your Brain Model
Desktop app
Use the model picker at the top of the session window before starting.

Sonnet 4.6 → best balance of reasoning + cost
Opus 4.6 → maximum reasoning, use for architecture/design sessions
Or switch mid-session with the slash command:

/model sonnet
/model opus
CLI
bash
# Per session
claude --model claude-sonnet-4-6
claude --model claude-opus-4-6

# Permanent default (add to ~/.bashrc or ~/.zshrc)
export CLAUDE_MODEL="claude-sonnet-4-6"
Step 5 — Using Director Mode
Auto-routing (preferred)
With the CLAUDE.md section in place, Claude routes automatically.
Reinforce at session start if needed:

Director Mode active. Delegate exploration to @explorer, bash and
file ops to @tool-worker, and spec execution to @implementer.
Reserve your own reasoning for architecture and decisions.
Explicit invocation
@explorer find all FastAPI route handlers in this project
@tool-worker run the test suite and return the failure summary
@implementer add error handling to every function in src/api/routes.py
  using this pattern: [paste pattern]
Agent Hand-Off Prompt
Hand this file to a Claude Code agent with:

"Read this guide and implement the Director Mode setup on my machine. Create the three agent files in ~/.claude/agents/. Then append the Director Mode section to the bottom of my existing ~/.claude/CLAUDE.md — do not modify anything above it. If a per-project CLAUDE.md exists at the current project root, append the project override block to the bottom of that file too."

Quick Reference
What you want	How
Set brain model (desktop)	Model picker or /model sonnet
Set brain model (CLI)	claude --model claude-sonnet-4-6
Set permanent CLI default	export CLAUDE_MODEL=claude-sonnet-4-6
View/manage agents	/agents in session
Invoke agent explicitly	@tool-worker <task>
Override subagent default model	CLAUDE_CODE_SUBAGENT_MODEL=haiku
Notes
~/.claude/agents/ agents are global — no per-project setup needed.
Project agents .claude/agents/ override global ones on name collision.
permissionMode: plan on explorer blocks all writes — safe to run freely.
Haiku alias in frontmatter resolves to claude-haiku-4-5-20251001.
Your memory workflow runs before Director Mode in CLAUDE.md — no conflict since Director Mode only adds routing rules, it does not touch memory logic.
