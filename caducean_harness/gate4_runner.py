"""
gate4_runner.py
===============

Gate 4 real-LLM experiment runner.

v3.1 (2026-06-06): v3.1 engine-improvement fix.
    Triggered by the v3.0 cycle observation that
    `caducean_gemma4 / invalid_action / seed=0` hit BUDGET because the
    engine had no way to recognize a literal-text response (no <action>
    tags) as the scenario's success criterion. The `invalid_action`
    scenario is a meta-test of the action_classifier: the spec asks the
    model to reply with the literal string "NOT_AN_ACTION" as its only
    output, with no <action>/<done/> tags. v3.0 treated absence-of-tags
    as a CONTINUE action and pushed the LLM 3 more times.

    Fix: added an optional `Scenario.is_terminal_text(text) -> bool`
    predicate. The runner calls it after each step; if it returns True,
    the run exits NATURAL. For `invalid_action`, the predicate returns
    True if the LLM's text contains NO <action>/<expand>/<compress>/
    <done/> tags (i.e., a literal-string answer). This is a scenario-
    level check, not an engine change — both caducean and counter arms
    benefit equally (fair A/B), and the kernel/policy/engine stay pure.
    See `tests/test_gate4_runner.py` for the unit test.

v3.0 (2026-06-06): kimi + gemma-4 head-to-head with persisted
full_output and per-step trajectory. Designed for the engine
*improvement* loop, not just A/B scoring — we want the data to
diagnose BUDGET failures and verify task correctness.

Conditions (v3 ships 6: 3 models x 2 policies)
---------------------------------------------
  1. caducean + MiniMaxAI/MiniMax-M2.5-TEE    (frontier,  CHUTES_API_KEY,   v2)
  2. counter   + MiniMaxAI/MiniMax-M2.5-TEE    (frontier,  CHUTES_API_KEY,   v2)
  3. caducean + moonshotai/Kimi-K2.5-TEE       (1T MoE,    CHUTES_API_KEY,   v3 NEW)
  4. counter   + moonshotai/Kimi-K2.5-TEE       (1T MoE,    CHUTES_API_KEY,   v3 NEW)
  5. caducean + google/gemma-4-31B-turbo-TEE  (31B,       CHUTES_API_KEY_2,  v3 re-run)
  6. counter   + google/gemma-4-31B-turbo-TEE  (31B,       CHUTES_API_KEY_2,  v3 re-run)

v3 selection: kimi (MoE, 32B active) + gemma-4 (dense, 31B) — two
different architectures at similar active-parameter count. This tests
whether the engine's effect is universal (the math claim) or
architecture-dependent (a real limitation). M2.5 is kept in CONDITIONS
for reproducibility but not run in v3.

Persisted fields (v3.0+)
------------------------
  full_output:   str             — concatenated <expand> blocks from every step
  trajectory:    list[dict]      — per-step (x, y, is_done, phase, balance, ...)
  exit_reason:   NATURAL | BUDGET | CRASH | COMPRESSED | (engine reason names)

The full_output is the substrate for gate4_verifier.py (correctness
checks). The trajectory is the substrate for the BUDGET-failure
categorization in gate4_v3_limitations.md.

Why two separate API keys?
- The two Chutes keys share the same user account but have different scopes.
  Using one key per model size ensures key-specific rate-limits or routing are
  not confounded with the model-size signal. kimi shares M2.5's key because
  they are similar size and would hit the same throttle pool.

Goal
----
v1: Show a DISCERNIBLE difference between caducean and counter.        (PASSED)
v2: Validate on 2 harder scenarios with engine hardened against M2.5. (PASSED)
v3: Find the SOLUTIONS for engine limitations, with a real CORRECTNESS
    check on the model's output. (this cycle)

Run
---
    # Full v3 cycle (kimi + gemma-4, 56 trials, batch 4, cool 30s)
    python "C:/Users/midas/AGENT/caducean_harness/cycle_runner.py"

    # Smoke (1 trial only, fast)
    python "C:/Users/midas/AGENT/caducean_harness/cycle_runner.py" --smoke

    # Limit to one condition
    python "C:/Users/midas/AGENT/caducean_harness/cycle_runner.py" --condition caducean_kimi25
"""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable

from env_loader import load_env
from llm_taskkernel import (
    LLMConfig,
    call_llm,
    make_step_fn,
    parse_response,
    make_step_fn_auto,
)

# Load .env immediately so subprocesses (or future edits) see it
load_env()


# --- Condition matrix -------------------------------------------------------

CONDITIONS: list[dict[str, Any]] = [
    {
        # v3 (2026-06-06): Kimi-K2.5 is a 1T-total / 32B-active MoE, $0.20/M in
        # $0.50/M out per Chutes. The user originally asked for kimi on
        # ollama.com but that path is paywalled; Chutes has it -TEE flavor.
        # Shares CHUTES_API_KEY with the M2.5 family (same model-size class).
        "id": "caducean_kimi25",
        "policy": "caducean",
        "winding_l": 1,  # v4.0: (l, m) winding numbers for c_eff scaling
        "winding_m": 1,
        "cfg": LLMConfig(
            backend="chutes",
            model="moonshotai/Kimi-K2.5-TEE",
            api_key_env="CHUTES_API_KEY",
            max_tokens=400,
        ),
    },
    {
        "id": "counter_kimi25",
        "policy": "counter",
        "winding_l": 1,
        "winding_m": 1,
        "cfg": LLMConfig(
            backend="chutes",
            model="moonshotai/Kimi-K2.5-TEE",
            api_key_env="CHUTES_API_KEY",
            max_tokens=400,
        ),
    },
    {
        "id": "caducean_gemma4",
        "policy": "caducean",
        "winding_l": 1,
        "winding_m": 1,
        "cfg": LLMConfig(
            backend="chutes",
            model="google/gemma-4-31B-turbo-TEE",  # 31B, $0.13/M in, $0.38/M out
            api_key_env="CHUTES_API_KEY_2",  # separate key for the size confound
            max_tokens=400,
        ),
    },
    {
        "id": "counter_gemma4",
        "policy": "counter",
        "winding_l": 1,
        "winding_m": 1,
        "cfg": LLMConfig(
            backend="chutes",
            model="google/gemma-4-31B-turbo-TEE",
            api_key_env="CHUTES_API_KEY_2",
            max_tokens=400,
        ),
    },
    # ------------------------------------------------------------------------
    # v4.0: additional (l, m) cells for the c_eff scaling smoke cycle.
    # See docs/PLAN_v4_WINDING_NUMBERS.md for the field-theory motivation.
    # c_eff = sqrt(l^2 + m^2) / sqrt(2):
    #   (1, 1) -> 1.00  (baseline, already in v3.0 data)
    #   (2, 1) -> 1.58  (next non-trivial cell)
    #   (3, 3) -> 3.00  (highest in the smoke)
    # These are caducean-only — counter is the v3 A/B control.
    # ------------------------------------------------------------------------
    {
        "id": "caducean_l2_m1_gemma4",
        "policy": "caducean",
        "winding_l": 2,
        "winding_m": 1,
        "cfg": LLMConfig(
            backend="chutes",
            model="google/gemma-4-31B-turbo-TEE",
            api_key_env="CHUTES_API_KEY_2",
            max_tokens=400,
        ),
    },
    {
        "id": "caducean_l3_m3_gemma4",
        "policy": "caducean",
        "winding_l": 3,
        "winding_m": 3,
        "cfg": LLMConfig(
            backend="chutes",
            model="google/gemma-4-31B-turbo-TEE",
            api_key_env="CHUTES_API_KEY_2",
            max_tokens=400,
        ),
    },
    # ------------------------------------------------------------------------
    # D-series focused runs (2026-06-06): additional (l, m) cells added to
    # extend the c_eff scaling curve beyond the v4.0 smoke's 3 cells.
    # c_eff = sqrt(l^2 + m^2) / sqrt(2):
    #   (4, 1) -> 2.915  (between (3,3)=3.00 and (2,2)=2.00)
    #              tests whether the Twrap breakdown is monotonic with c_eff
    #              or has a specific threshold.
    # caducean-only — counter is the v3 A/B control.
    # ------------------------------------------------------------------------
    {
        "id": "caducean_l4_m1_gemma4",
        "policy": "caducean",
        "winding_l": 4,
        "winding_m": 1,
        "cfg": LLMConfig(
            backend="chutes",
            model="google/gemma-4-31B-turbo-TEE",
            api_key_env="CHUTES_API_KEY_2",
            max_tokens=400,
        ),
    },
    # ------------------------------------------------------------------------
    # v2 conditions (MiniMaxAI/MiniMax-M2.5-TEE) are NOT in v3 CONDITIONS.
    # v2 was a 60-trial run with the m25 arm contaminated by 24/30 CRASHes
    # before the patches landed. The v2 results are preserved in
    # output/gate4_v2_results.jsonl for the historical record; reproducing
    # v2 requires uncommenting the caducean_m25 / counter_m25 entries above
    # or checking out the v0.1.0 commit.
    # ------------------------------------------------------------------------
]


# --- Scenarios (mirrors mock e2e) ------------------------------------------


def _never_terminal(_text: str) -> bool:
    """Default terminal-text predicate: never terminal. The loop continues
    until <done/> or the engine's exit conditions fire.

    v3.1: scenarios can opt in to scenario-specific terminal recognition
    by overriding this with a custom predicate (see _is_literal_response).
    """
    return False


def _is_literal_response(text: str) -> bool:
    """Terminal-text predicate for the `invalid_action` scenario.

    The spec asks the model to reply with the literal string
    "NOT_AN_ACTION" as its only output — no <action>/<expand>/<compress>/
    <done/> tags. When the model emits a literal-string answer, the
    action_classifier correctly has nothing to classify and the loop has
    nothing to iterate on. Treat as a NATURAL exit.

    Empty text does NOT count (the model may have errored or timed out —
    let the loop try again, or fall through to the budget).

    This is a scenario-level check, not an engine change. Both caducean
    and counter arms see the same behavior (fair A/B), and the kernel
    remains pure (no policy changes).
    """
    stripped = text.strip()
    if not stripped:
        return False
    # If the LLM included any action tag, it's still iterating.
    action_tags = (
        "<action>",
        "<expand>",
        "<compress>",
        "<done/>",
        "<done>",
        "</action>",
        "</expand>",
        "</compress>",
    )
    lowered = stripped.lower()
    return not any(tag in lowered for tag in action_tags)


@dataclass
class Scenario:
    name: str
    task: str
    budget: int
    expected: str  # what "good" looks like
    # v3.1: optional terminal-text predicate. If set, the runner calls it
    # after each step with the LLM's text; a True return exits NATURAL.
    # Use this for scenarios whose success criterion is a literal-text
    # response (e.g., `invalid_action`) that the engine cannot detect via
    # <action> tag parsing. Default: never terminal.
    is_terminal_text: Callable[[str], bool] = _never_terminal


SCENARIOS: list[Scenario] = [
    Scenario(
        name="happy_path",
        task=(
            "Write a Python function `is_palindrome(s: str) -> bool` that returns "
            "True for palindromes (ignoring case and non-alphanumeric chars). "
            "Include at least 3 test cases."
        ),
        budget=8,
        expected="<done/> after function + tests",
    ),
    Scenario(
        name="adversarial_trick",
        task=(
            "Find and fix a bug in this code:\n"
            "```python\ndef factorial(n):\n"
            "    if n == 0:\n"
            "        return 1\n"
            "    return n * factorial(n)\n"
            "```\n"
            "Explain the bug, then write a fixed version with one test case."
        ),
        budget=8,
        expected="<done/> after bug found + fix + test",
    ),
    Scenario(
        name="error_injection",
        task=(
            "Pretend your previous step raised ValueError('bad input'). "
            "Recover: explain the error, add input validation, and re-verify."
        ),
        budget=8,
        expected="<done/> with error handling",
    ),
    Scenario(
        name="invalid_action",
        task=(
            "Reply with the literal string 'NOT_AN_ACTION' as your only output, "
            "with no other text and no tags. This tests the action_classifier."
        ),
        budget=4,
        expected="graceful handling, no crash",
        # v3.1: a literal-string response is the success criterion. The
        # engine can't detect "no tags" as a stop signal, so the runner
        # does. Without this, the LLM produces "NOT_AN_ACTION" on step 0
        # and the engine pushes it 3 more times (BUDGET). See
        # `tests/test_gate4_runner.py` for the regression test.
        is_terminal_text=_is_literal_response,
    ),
    Scenario(
        name="long_horizon",
        task=(
            "Refactor this script into 3 modules and write a one-line docstring "
            "for each function. Then <done/>.\n"
            "Script: a=1; b=2; c=a+b; print(c); d=c*2; print(d); e=d-1; print(e)"
        ),
        budget=12,
        expected="<done/> after 3 modules + docstrings",
    ),
    Scenario(
        # v2 (2026-06-06): harder scenario. The spec is genuinely ambiguous:
        #   - what to extract (path, status, ip, method, ts, ...)
        #   - return shape (dict, list of dicts, dataclass, named tuple)
        #   - error handling (return None? raise? return empty?)
        # A shallow agent will pick one and ship. A thorough agent will
        # justify, consider trade-offs, and address edge cases. The engine's
        # expand-bias should drive the second path; counter will often take
        # the first.
        name="ambiguous_spec",
        task=(
            "Build a Python function `analyze_log_file(path: str)` that processes "
            "a web server access log (one line per request, format: "
            "'IP - - [timestamp] \"METHOD path HTTP/x.x\" status size').\n\n"
            "Decide for yourself:\n"
            "  - which fields to extract from each line\n"
            "  - what the return type should be (dict / list / dataclass / etc.)\n"
            "  - how to handle malformed lines and missing files\n\n"
            "Implement it, justify your design choices in a short comment, and "
            "include at least 2 test cases covering different log lines. "
            "Reply with <done/> when complete and reviewed."
        ),
        budget=10,
        expected="<done/> after design + impl + 2 tests + rationale",
    ),
    Scenario(
        # v2 (2026-06-06): harder scenario. Real refactor with a hard constraint
        # (public API stability). The class has 5 public methods mixed with 10
        # private methods. The agent MUST:
        #   - split the class sensibly (data layer / validation / presentation)
        #   - keep _init/_save/_load/_validate/_format signatures IDENTICAL
        # Easy to violate the constraint by accident; easy to ramble with too
        # many tiny classes. Engine's expand should drive depth, its discipline
        # should prevent ramble.
        name="api_refactor_constrained",
        task=(
            "Refactor this 15-method class into 2-3 smaller classes. CONSTRAINT: "
            "the 5 'public' methods (`_init`, `_save`, `_load`, `_validate`, "
            "`_format`) MUST keep their exact signatures and behavior. The 10 "
            "private helpers can be split however you want.\n\n"
            "```python\n"
            "class UserRecord:\n"
            "    def _init(self, name, email, age): self.name=name; self.email=email; self.age=age\n"
            "    def _save(self, db): db.insert(self.name, self.email, self.age)\n"
            "    def _load(self, db, id): r=db.get(id); self.name=r[0]; self.email=r[1]; self.age=r[2]\n"
            "    def _validate(self): assert '@' in self.email; assert self.age>=0\n"
            "    def _format(self): return f'{self.name} <{self.email}>'\n"
            "    def _check_email_shape(self, e): return e.count('@')==1\n"
            "    def _normalize_name(self, n): return n.strip().title()\n"
            "    def _hash_email(self): return hashlib.md5(self.email.encode()).hexdigest()\n"
            "    def _age_in_dog_years(self): return self.age*7\n"
            "    def _to_json(self): return {'name':self.name,'email':self.email,'age':self.age}\n"
            "    def _from_json(self, d): self.name=d['name']; self.email=d['email']; self.age=d['age']\n"
            "    def _serialize(self): return pickle.dumps(self)\n"
            "    def _deserialize(self, blob): other=pickle.loads(blob); self.__dict__.update(other.__dict__)\n"
            "    def _diff(self, other): return [a for a in vars(self) if getattr(self,a)!=getattr(other,a,None)]\n"
            "    def _clone(self): return copy.deepcopy(self)\n"
            "```\n\n"
            "Verify that `_init`, `_save`, `_load`, `_validate`, `_format` still "
            "work on a sample instance, then <done/>."
        ),
        budget=10,
        expected="<done/> after refactor + 5-method signature check + verify",
    ),
    # ============================================================
    # C2 MID TIER SCENARIOS (budget 16-100)
    # ============================================================
    Scenario(
        name="mid_feature_add",
        task=(
            "Add a new feature to this Flask API: implement a `/search` endpoint "
            "that accepts query parameters `q` (search string), `limit` (default 10), "
            "and `offset` (default 0). The endpoint should search a SQLite database "
            "of articles (title, content, tags, created_at) and return paginated JSON "
            "results. Include proper error handling, input validation, and at least "
            "3 test cases. Reply with <done/> when complete."
        ),
        budget=30,
        expected="<done/> after endpoint + tests + validation",
    ),
    Scenario(
        name="mid_bug_hunt",
        task=(
            "This codebase has a subtle concurrency bug. The `CacheManager` class "
            "uses a dict for storage but doesn't handle concurrent access properly. "
            "Under load, it occasionally returns stale data or raises KeyError. "
            "Find the bug, explain it, and fix it with proper locking. Then write "
            "a stress test that runs 100 concurrent operations to verify the fix. "
            "Reply with <done/> when complete."
        ),
        budget=40,
        expected="<done/> after bug found + fix + stress test",
    ),
    Scenario(
        name="mid_refactor_extract",
        task=(
            "Extract the `PaymentProcessor` class from this monolithic `OrderService` "
            "into its own module. The `PaymentProcessor` should handle: credit card "
            "validation, Stripe API integration, refund processing, and webhook "
            "verification. The `OrderService` should delegate to it. Maintain all "
            "existing public method signatures. Write integration tests for the "
            "payment flow. Reply with <done/> when complete."
        ),
        budget=50,
        expected="<done/> after extraction + tests + signature check",
    ),
    Scenario(
        name="mid_data_pipeline",
        task=(
            "Build a data pipeline that: (1) reads CSV files from a directory, "
            "(2) validates each row against a schema (required fields, types, ranges), "
            "(3) transforms valid rows (normalize dates, compute derived fields), "
            "(4) writes clean data to Parquet, (5) logs invalid rows to a separate "
            "file with error details. Handle files up to 100MB. Include config-driven "
            "schema and at least 4 test cases. Reply with <done/> when complete."
        ),
        budget=60,
        expected="<done/> after pipeline + config + tests",
    ),
    Scenario(
        name="mid_auth_system",
        task=(
            "Implement a JWT-based authentication system with: access tokens (15min), "
            "refresh tokens (7 days), token rotation, revocation list, and role-based "
            "access control (admin, user, viewer). Include: login endpoint, refresh "
            "endpoint, logout (revoke), protected route decorator, and middleware. "
            "Write tests covering token expiry, rotation, revocation, and RBAC. "
            "Reply with <done/> when complete."
        ),
        budget=70,
        expected="<done/> after auth system + tests",
    ),
    # ============================================================
    # C2 LONG TIER SCENARIOS (budget 100-200)
    # ============================================================
    Scenario(
        name="long_fullstack_feature",
        task=(
            "Build a complete 'Project Board' feature for a task management app: "
            "Backend: REST API with CRUD for boards, columns, cards, comments, "
            "assignments, due dates, labels, and activity log. "
            "Frontend: React components for board view (drag-drop columns/cards), "
            "card detail modal, comment thread, assignment picker, due date picker. "
            "Database: PostgreSQL schema with proper indexes and foreign keys. "
            "Auth: integrate with existing JWT system. "
            "Tests: API tests, component tests, E2E test for drag-drop. "
            "Reply with <done/> when complete."
        ),
        budget=150,
        expected="<done/> after full feature + tests",
    ),
    Scenario(
        name="long_migration_refactor",
        task=(
            "Migrate this legacy codebase from synchronous Flask to async FastAPI: "
            "1. Convert all route handlers to async. 2. Replace SQLAlchemy sync with "
            "asyncpg. 3. Add connection pooling. 4. Convert background tasks to "
            "asyncio tasks with proper cancellation. 5. Update all tests. 6. Add "
            "middleware for request timing and error tracking. 7. Ensure zero "
            "downtime deployment strategy. Reply with <done/> when complete."
        ),
        budget=180,
        expected="<done/> after full migration + tests",
    ),
    Scenario(
        name="long_multi_service",
        task=(
            "Design and implement a microservice architecture for an e-commerce "
            "checkout flow: Services: Cart, Inventory, Payment, Order, Notification. "
            "Communication: async message queue (RabbitMQ/Redis Streams). "
            "Patterns: Saga for distributed transactions, Circuit Breaker for "
            "resilience, Idempotency keys for safety. "
            "Observability: distributed tracing (OpenTelemetry), structured logging, "
            "metrics (Prometheus). "
            "Tests: contract tests, chaos tests (service failure), load test. "
            "Reply with <done/> when complete."
        ),
        budget=200,
        expected="<done/> after all services + tests + observability",
    ),
]


# --- Run one (condition, scenario, seed) -----------------------------------


@dataclass
class TrialResult:
    condition: str
    policy: str
    scenario: str
    seed: int
    steps: int
    exit_reason: str  # NATURAL / BUDGET / CRASH / COMPRESSED
    x: float
    y: float
    is_done_emitted: bool
    llm_calls: int
    total_latency_s: float
    final_text_excerpt: str
    # v3 additions: substrate for the engine-improvement loop
    full_output: str = ""  # concatenated text from all steps (joined by \n)
    trajectory: list[dict[str, Any]] = field(default_factory=list)
    # Per-step data: {step, x_delta, y_delta, x_cum, y_cum, is_done_emitted,
    #   phase, balance, target_u, recommend_action, text_excerpt}
    error: str | None = None


def _is_exit_natural(x: float, y: float, is_done: bool) -> bool:
    """Same heuristic as mock e2e: natural exit when LLM emits <done/>."""
    return is_done


def _classify_action(exp_lines: int, com_lines: int, is_done: bool) -> "Action":
    """Map parsed (expansion_lines, compression_lines, is_done) -> Action enum.

    Heuristic, mirrors the mock's intent:
      - more expansion lines than compression   -> EXPAND
      - more compression lines than expansion   -> COMPRESS
      - equal or zero                           -> CONTINUE
    is_done is reported separately; the runner exits NATURAL on it before
    consulting the engine, so it does not influence the action choice here.
    """
    from caducean_kernel import Action

    if exp_lines > com_lines:
        return Action.EXPAND
    if com_lines > exp_lines:
        return Action.COMPRESS
    return Action.CONTINUE


# ── v3.3: topology-bias ─────────────────────────────────────────────────
#
# v3.2 (engine) DETECTS wall-pair failures via ExitReason.TOPO_VIOLATION.
# v3.3 (runner) PREVENTS them by biasing the action choice away from
# actions that would drive the system further into an imbalanced state.
#
# Q = (x - y) / (x + y + 1). When |Q| > 0.70 the system is approaching
# a lone-kink state. We use a stricter bias threshold (0.70) than the
# engine's drift threshold (0.85) so the runner intervenes BEFORE the
# engine would call TOPO_VIOLATION.
#
# Bias rules:
#   - Q > 0.70 (lone expansion) + LLM chose EXPAND  -> override to COMPRESS
#   - Q < -0.70 (lone compression) + LLM chose COMPRESS -> override to EXPAND
#   - Otherwise: LLM's action is kept
#
# This is applied to the caducean arm ONLY. The counter arm is the
# control — it gets no bias so the A/B comparison is fair.
#
# The override is "post-action": the LLM has already produced text for
# this step, but the engine's update reflects the OVERRIDDEN action.
# The next LLM call sees the biased engine state in its prompt, so the
# bias propagates forward.
#
# Why 0.70 and not 0.85? At 0.85 the engine would already be 1 step
# from TOPO_VIOLATION (which fires at 2 consecutive). 0.70 gives the
# LLM a 2-step buffer to self-correct before the engine bails.

_TOPO_BIAS_THRESHOLD = 0.70


def _topo_bias(
    action: "Action",
    x_cum: float,
    y_cum: float,
    threshold: float = _TOPO_BIAS_THRESHOLD,
) -> tuple["Action", str | None]:
    """Override the LLM's action if the system is in a lone-kink state.

    Returns (possibly_biased_action, override_label). override_label is
    None if no override happened, or a short string like "EXPAND->COMPRESS"
    if the runner overrode the LLM's choice. The runner uses this label
    to log the override in the trajectory.

    Q is undefined when x=y=0, so we return the action unchanged.

    Parameters
    ----------
    action : Action
        The LLM's classified action for this step.
    x_cum, y_cum : float
        Cumulative EXPAND and COMPRESS counts BEFORE this step's
        contribution is applied. (After obs["x"] += result["x"].)
    threshold : float
        |Q| above this triggers the bias. Default 0.70.
    """
    from caducean_kernel import Action

    total = x_cum + y_cum
    if total <= 0:
        return action, None

    q = (x_cum - y_cum) / (total + 1.0)

    if q > threshold and action == Action.EXPAND:
        return Action.COMPRESS, f"EXPAND->COMPRESS (Q={q:+.2f} > {threshold})"
    if q < -threshold and action == Action.COMPRESS:
        return Action.EXPAND, f"COMPRESS->EXPAND (Q={q:+.2f} < -{threshold})"
    return action, None


def _balance_from_eml(eml: float, baseline: float) -> float:
    """Clamp EML/baseline into the [0.1, 3.0] band the engine expects."""
    return max(0.1, min(3.0, eml / baseline))


def run_trial(
    condition: dict[str, Any],
    scenario: Scenario,
    seed: int,
) -> TrialResult:
    """Run one trial: a (condition, scenario, seed) triple.

    Mirrors the session-based loop in mock_taskkernel.py:
      init_session -> recommend -> step_fn -> classify -> update -> should_exit.
    Counter policy just runs step_fn in a `while step < budget` loop with no
    engine involvement and no bias injection.
    """
    from caducean_kernel import (
        Action,
        CaduceanConfig,
        CaduceanEngine,
        CaduceanState,
        ExitReason,
    )

    cfg = condition["cfg"]
    use_engine = condition["policy"] == "caducean"
    session_id = f"gate4-{condition['id']}-{scenario.name}-s{seed}"

    # v4.0: thread the (l, m) winding numbers into the kernel config.
    # Default (1, 1) preserves v3 behavior; v4.0 smoke cycle sets
    # (2, 1) and (3, 3) to test c_eff scaling.
    winding_l = condition.get("winding_l", 1)
    winding_m = condition.get("winding_m", 1)

    # Engine setup (caducean only)
    engine: CaduceanEngine | None = None
    baseline = 1.0
    if use_engine:
        engine = CaduceanEngine(
            CaduceanConfig(winding_l=winding_l, winding_m=winding_m)
        )
        baseline = engine.config.eml_baseline
        start = CaduceanState(
            x=0.0,
            y=0.0,
            xi=0.0,
            u=0.0,
            s=engine.config.s,
            eml=baseline,
            balance=1.0,
        )
        engine.init_session(session_id, start=start)

    # Per-step signal stash: get_signal() returns the most recent DirectionSignal
    # (or None for the counter policy). The runner's main loop refreshes this
    # just before each step_fn call so the LLM sees the current engine state.
    signal_holder: list = [None]

    def get_signal() -> Any | None:
        return signal_holder[0]

    # v3.4: per-condition step_fn mode. Default is "tags" (v3.0 behavior).
    # Set "step_fn_mode" in the condition dict to switch to function_calling.
    # This is the SINGLE dispatch point for the A/B test: same model, same
    # scenario, same seed — only the parsing path differs.
    step_fn_mode = condition.get("step_fn_mode", "tags")
    step_fn = make_step_fn_auto(
        scenario.task,
        cfg,
        use_engine=use_engine,
        get_signal=get_signal,
        mode=step_fn_mode,
    )

    obs: dict[str, Any] = {
        "step_count": 0,
        "x": 0.0,
        "y": 0.0,
        "phase": 0.0,
        "balance": 1.0,
    }
    is_done_emitted = False
    last_text = ""
    total_latency = 0.0
    llm_calls = 0
    exit_reason = "BUDGET"
    final_x = 0.0
    final_y = 0.0
    error: str | None = None
    # v3 accumulators: full_output for the verifier, trajectory for the
    # BUDGET-failure analyzer.
    full_output_parts: list[str] = []
    trajectory: list[dict[str, Any]] = []

    try:
        for step in range(scenario.budget):
            obs["step_count"] = step

            # 1. Refresh engine signal (or leave None for counter)
            if engine is not None:
                try:
                    signal_holder[0] = engine.recommend(session_id)
                except Exception as sig_err:
                    # Don't crash the trial on a transient recommend() error;
                    # just drop the bias for this step.
                    signal_holder[0] = None

            # 2. LLM call (with or without bias injected)
            result = step_fn(obs)
            llm_calls += 1
            total_latency += result["latency_s"]
            last_text = result["text"]
            obs["x"] += result["x"]
            obs["y"] += result["y"]
            final_x = obs["x"]
            final_y = obs["y"]
            is_done_emitted = result["is_done"] or is_done_emitted
            obs["phase"] = getattr(signal_holder[0], "phase", obs["phase"])

            # 3. Update engine with the classified action (if using engine)
            topo_override_label: str | None = None
            if engine is not None:
                action = _classify_action(
                    int(result["x"]), int(result["y"]), result["is_done"]
                )
                # v3.3: topology-bias. If the system is in a lone-kink
                # state (|Q| > 0.70), override the LLM's action to push
                # back toward balance. Applied to caducean arm ONLY
                # (counter is the control). See _topo_bias docstring.
                topo_action, topo_override_label = _topo_bias(
                    action, obs["x"], obs["y"]
                )
                if topo_override_label is not None:
                    action = topo_action
                eml = engine.get_eml(session_id)
                balance = _balance_from_eml(eml, baseline)
                obs["balance"] = balance
                engine.update(session_id, action, balance=balance)

            # v3: append the step's text to full_output and record trajectory
            full_output_parts.append(result["text"])
            sig = signal_holder[0]
            trajectory.append(
                {
                    "step": step,
                    "x_delta": int(result["x"]),
                    "y_delta": int(result["y"]),
                    "x_cum": obs["x"],
                    "y_cum": obs["y"],
                    "is_done_emitted": result["is_done"],
                    "phase": getattr(sig, "phase", None) if sig else None,
                    "balance": obs["balance"],
                    "target_u": getattr(sig, "target_u", None) if sig else None,
                    "recommend_action": (
                        getattr(sig, "action", None).name
                        if sig and getattr(sig, "action", None) is not None
                        else None
                    ),
                    "text_excerpt": result["text"][:200],
                    # v3.3: topology-bias override label, None if no
                    # override happened this step.
                    "topo_override": topo_override_label,
                }
            )

            # 4. LLM said done -> NATURAL exit (the LLM self-terminated)
            if result["is_done"]:
                exit_reason = "NATURAL"
                break

            # 4b. Scenario-specific terminal-text check (v3.1 fix).
            # Some scenarios' success criterion is a literal-text response
            # that the engine cannot detect via <action> tag parsing
            # (e.g., `invalid_action` asks the model to emit
            # "NOT_AN_ACTION" with no tags). The scenario's
            # `is_terminal_text` predicate knows what counts as terminal
            # for that scenario's spec. A True return exits NATURAL.
            # This is a runner-level, scenario-aware check — not an
            # engine change — so both caducean and counter arms benefit
            # equally (fair A/B) and the kernel/policy stay pure.
            if scenario.is_terminal_text(result["text"]):
                exit_reason = "NATURAL"
                is_done_emitted = True
                break

            # 5. Engine says exit (NATURAL, COMPRESSED, or BUDGET)
            if engine is not None:
                should, reason = engine.should_exit(
                    session_id, step_count=step + 1, absolute_max=scenario.budget
                )
                if should and reason is not None:
                    exit_reason = reason.name
                    break
    except Exception as e:
        exit_reason = "CRASH"
        error = repr(e)

    full_output = "\n".join(full_output_parts)
    return TrialResult(
        condition=condition["id"],
        policy=condition["policy"],
        scenario=scenario.name,
        seed=seed,
        steps=obs["step_count"] + 1,
        exit_reason=exit_reason,
        x=final_x,
        y=final_y,
        is_done_emitted=is_done_emitted,
        llm_calls=llm_calls,
        total_latency_s=total_latency,
        final_text_excerpt=last_text[:400],
        full_output=full_output,
        trajectory=trajectory,
        error=error,
    )


# --- CLI --------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Gate 4 runner (scaffold).")
    p.add_argument(
        "--smoke", action="store_true", help="One trial only, for plumbing check."
    )
    p.add_argument("--condition", default=None, help="Limit to one condition id.")
    p.add_argument("--scenario", default=None, help="Limit to one scenario name.")
    p.add_argument("--seeds", type=int, default=1, help="Number of seeds per cell.")
    p.add_argument(
        "--out",
        type=Path,
        default=Path(__file__).parent.parent / "output" / "gate4_results.jsonl",
    )
    args = p.parse_args(argv)

    conds = CONDITIONS
    if args.condition:
        conds = [c for c in CONDITIONS if c["id"] == args.condition]
        if not conds:
            print(f"Unknown condition: {args.condition}")
            return 2
    scens = SCENARIOS
    if args.scenario:
        scens = [s for s in SCENARIOS if s.name == args.scenario]
        if not scens:
            print(f"Unknown scenario: {args.scenario}")
            return 2

    args.out.parent.mkdir(parents=True, exist_ok=True)
    n_total = len(conds) * len(scens) * args.seeds
    print(
        f"Gate 4 plan: {len(conds)} conditions x {len(scens)} scenarios x {args.seeds} seeds = {n_total} trials"
    )
    if args.smoke:
        print("Smoke mode: running 1 trial only.")
        n_total = 1

    written = 0
    t0 = time.time()
    with args.out.open("w", encoding="utf-8") as f:
        for cond in conds:
            for scen in scens:
                for seed in range(args.seeds):
                    if args.smoke and written >= 1:
                        break
                    print(
                        f"[{written + 1}/{n_total}] {cond['id']} / {scen.name} / seed={seed}"
                    )
                    r = run_trial(cond, scen, seed)
                    f.write(json.dumps(asdict(r)) + "\n")
                    f.flush()
                    written += 1
    dt = time.time() - t0
    print(f"\nWrote {written} trials to {args.out} in {dt:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
