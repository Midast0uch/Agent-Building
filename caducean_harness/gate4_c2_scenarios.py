"""
C2 Long-Tier Scenarios — Mid and Long tier workloads for Gate 1 verification.

Tier stratification (skill discipline):
- short:  budget 5-15   (single-edit tasks, micro-fixes) — C1 covered this
- mid:    budget 16-100 (typical coding session)
- long:   budget 100-200 (multi-file refactors, long runs)

Gate 1 criteria (all 3 tiers):
- task_completion_quality >= 0.70
- natural_exit_rate >= 0.70
- efficiency >= 1.10

C1 only tested SHORT tier. C2 tests MID and LONG tiers.
"""

from dataclasses import dataclass
from typing import Callable


@dataclass
class Scenario:
    name: str
    task: str
    budget: int
    expected: str
    is_terminal_text: Callable[[str], bool] = lambda _: False


def _never_terminal(text: str) -> bool:
    return False


# ============================================================
# MID TIER SCENARIOS (budget 16-100)
# ============================================================

MID_TIER_SCENARIOS = [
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
]

# ============================================================
# LONG TIER SCENARIOS (budget 100-200)
# ============================================================

LONG_TIER_SCENARIOS = [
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

# ============================================================
# ALL C2 SCENARIOS (for easy iteration)
# ============================================================

C2_SCENARIOS = {
    "short": [
        # Reuse existing short scenarios from gate4_runner
    ],
    "mid": MID_TIER_SCENARIOS,
    "long": LONG_TIER_SCENARIOS,
}

# Flattened list for launcher
ALL_C2_SCENARIOS = MID_TIER_SCENARIOS + LONG_TIER_SCENARIOS


if __name__ == "__main__":
    print("C2 Scenarios:")
    for tier, scens in C2_SCENARIOS.items():
        if scens:
            print(f"\n  {tier.upper()} TIER:")
            for s in scens:
                print(f"    {s.name:<30} budget={s.budget:<3}")
    print(f"\n  Total mid: {len(MID_TIER_SCENARIOS)}")
    print(f"  Total long: {len(LONG_TIER_SCENARIOS)}")
