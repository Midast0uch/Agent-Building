"""Layer B: Navigate Reasoning Module.

Adds prescriptive guidance to navigate() responses based on file topology,
PiN density, and pheromone routes. Dual-mode: minimal for simple tasks,
adaptive for complex tasks.
"""

from typing import Optional
from .base import ReasoningModule, ReasoningContext


class NavigateReasoning(ReasoningModule):
    """Navigate reasoning — file-specific prescriptive guidance.

    Dual-mode:
    - simple: topology rule + strong completion gate
    - complex: topology rule + decision surfacing + pheromone routes +
      gradient warnings + moderate completion gate
    """

    name = "navigate_reasoning"
    layer = "navigate"

    def build_reasoning(self, context: ReasoningContext) -> Optional[str]:
        """Build navigate reasoning based on file topology and context."""
        if not self.config:
            return None

        # Determine mode from task complexity (set by task_reasoning)
        mode = context.task_complexity  # simple or complex

        if mode == "simple":
            return self._build_simple(context)
        else:
            return self._build_complex(context)

    def _build_simple(self, context: ReasoningContext) -> Optional[str]:
        """Minimal guidance for simple tasks. Topology + completion gate."""
        parts = []

        # Topology rule
        rules = self.config.get("rules_by_topology", {})
        rule = rules.get(context.file_topology, "")
        if rule:
            parts.append(rule)

        # Completion gate (strong for simple tasks)
        parts.append("If task is complete, STOP. Do not make additional edits or verifications.")

        return "\n".join(parts) if parts else None

    def _build_complex(self, context: ReasoningContext) -> Optional[str]:
        """Adaptive guidance for complex tasks. Decision-surfacing + pheromone routes."""
        parts = []

        # Topology rule
        rules = self.config.get("rules_by_topology", {})
        rule = rules.get(context.file_topology, "")
        if rule:
            parts.append(rule)

        # Decision surfacing (only for complex tasks with enough history)
        dual_mode = self.config.get("dual_mode", {}).get("complex", {})
        if dual_mode.get("decision_surfacing", False):
            decision_pins = [p for p in context.recent_pins if p.get("pin_type") == "decision"]
            if len(decision_pins) >= 5:
                titles = [p.get("title", "") for p in decision_pins[:3]]
                parts.append(f"Past decisions: {', '.join(titles)}. Trust this knowledge.")

        # Pheromone routes
        pheromone_rules = self.config.get("rules_by_pheromone", {})
        if context.routes:
            strong_routes = [r for r in context.routes if r.get("weight", 0) > 1.0]
            if strong_routes:
                parts.append(pheromone_rules.get("strong_route", ""))
            else:
                moderate_routes = [r for r in context.routes if r.get("weight", 0) >= 0.5]
                if moderate_routes:
                    parts.append(pheromone_rules.get("weak_route", ""))
        else:
            parts.append(pheromone_rules.get("no_route", ""))

        # Gradient warnings
        if context.active_warnings:
            parts.append(self.config.get("gradient_warning_rule", ""))

        # Completion gate (moderate for complex tasks)
        parts.append("If task is complete, record and stop. Avoid post-completion verification loops.")

        return "\n".join(parts) if parts else None

    def should_escalate(self, context: ReasoningContext) -> Optional[str]:
        """Escalate to smart_events based on file-level failure signals.

        Four escalation triggers (in priority order):
        1. Failures on this file in current/recent session (strongest signal)
        2. Failures on pheromone-connected neighbor files (region failures)
        3. EVOLUTION topology (confidence falling = something is wrong)
        4. Active gradient warnings (known pitfalls from past sessions)
        """
        # Primary: failures on this file (current session only, avoid stale escalation)
        current_session = context.session_count
        current_fail_count = sum(
            1 for e in context.file_history
            if e.get("outcome") == "fail" and e.get("session_number", 0) >= current_session - 1
        )
        if current_fail_count > 0:
            return "smart_events"

        # Secondary: failures on pheromone-connected neighbor files
        if context.region_failures:
            return "smart_events"

        # Tertiary: EVOLUTION topology (confidence falling = something is wrong)
        if context.file_topology == "EVOLUTION":
            return "smart_events"

        # Quaternary: active gradient warnings (known pitfalls)
        if context.active_warnings:
            return "smart_events"

        return None