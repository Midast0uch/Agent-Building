"""Layer C: Session Reasoning Module.

Adds global prescriptive guidance to get_session() responses based on
system confidence, topology distribution, and decision history.
Dual-mode: minimal for simple tasks, adaptive for complex tasks.
"""

from typing import Optional
from .base import ReasoningModule, ReasoningContext


class SessionReasoning(ReasoningModule):
    """Session reasoning — global prescriptive guidance based on system state.

    Dual-mode:
    - simple: confidence rule + topology rule + strong completion gate
    - complex: confidence rule + topology rule + PiN context + history +
      anti-patterns + moderate completion gate
    """

    name = "session_reasoning"
    layer = "session"

    def build_reasoning(self, context: ReasoningContext) -> Optional[str]:
        """Build session reasoning based on system confidence and topology."""
        if not self.config:
            return None

        mode = context.task_complexity  # simple or complex

        if mode == "simple":
            return self._build_simple(context)
        else:
            return self._build_complex(context)

    def _build_simple(self, context: ReasoningContext) -> Optional[str]:
        """Minimal guidance for simple tasks. Confidence + topology + gate."""
        parts = []

        # Confidence rule
        conf_rules = self.config.get("rules_by_confidence", {})
        system_conf = context.confidence.get("system", 0.0)
        if system_conf >= 0.5:
            parts.append(conf_rules.get("high", ""))
        elif system_conf >= 0.3:
            parts.append(conf_rules.get("medium", ""))
        else:
            parts.append(conf_rules.get("low", ""))

        # Topology rule
        topo_rules = self.config.get("rules_by_topology", {})
        total = max(context.total_files, 1)
        core_pct = context.core_count / total
        exploration_pct = context.exploration_count / total

        if core_pct > 0.5:
            parts.append(topo_rules.get("core_dominant", ""))
        elif exploration_pct > 0.5:
            parts.append(topo_rules.get("exploration_dominant", ""))
        elif context.exploration_count == 0:
            parts.append(topo_rules.get("unknown_dominant", ""))

        # Completion gate (strong for simple tasks)
        parts.append("If task is complete, STOP. Do not make additional edits or verifications.")

        return "\n".join(p for p in parts if p) if parts else None

    def _build_complex(self, context: ReasoningContext) -> Optional[str]:
        """Adaptive guidance for complex tasks. Full context + anti-patterns."""
        parts = []

        # Confidence rule
        conf_rules = self.config.get("rules_by_confidence", {})
        system_conf = context.confidence.get("system", 0.0)
        if system_conf >= 0.5:
            parts.append(conf_rules.get("high", ""))
        elif system_conf >= 0.3:
            parts.append(conf_rules.get("medium", ""))
        else:
            parts.append(conf_rules.get("low", ""))

        # Topology rule
        topo_rules = self.config.get("rules_by_topology", {})
        total = max(context.total_files, 1)
        core_pct = context.core_count / total
        exploration_pct = context.exploration_count / total
        orbit_count = context.topology.get("orbit", 0)
        orbit_pct = orbit_count / total

        if core_pct > 0.5:
            parts.append(topo_rules.get("core_dominant", ""))
        elif exploration_pct > 0.5:
            parts.append(topo_rules.get("exploration_dominant", ""))
        elif orbit_pct > 0.5:
            parts.append(topo_rules.get("orbit_dominant", ""))
        elif context.exploration_count == 0:
            parts.append(topo_rules.get("unknown_dominant", ""))

        # PiN context
        pin_rules = self.config.get("rules_by_pins", {})
        if context.pin_decision_count >= 10:
            parts.append(pin_rules.get("many_decisions", ""))
        elif context.pin_decision_count < 5:
            parts.append(pin_rules.get("few_decisions", ""))

        # Active warnings
        if context.active_warnings:
            parts.append(pin_rules.get("recent_warnings", ""))

        # History context (chain data)
        history_config = self.config.get("history_context", {})
        chain_data = context.chain_data
        if chain_data:
            recent_entries = chain_data.get("recent_entries", [])
            if recent_entries:
                parts.append(f"Recent actions: {len(recent_entries)} entries in current thread.")

        # Anti-patterns
        anti_patterns = self.config.get("anti_patterns", [])
        if anti_patterns and system_conf < 0.5:
            # Only include anti-patterns when confidence is low
            parts.append("Anti-patterns to avoid:")
            for pattern in anti_patterns[:3]:  # Limit to 3 for token efficiency
                parts.append(f"  - {pattern}")

        # Completion gate (moderate for complex tasks)
        parts.append("If task is complete, record and stop. Avoid post-completion verification loops.")

        return "\n".join(p for p in parts if p) if parts else None

    def should_escalate(self, context: ReasoningContext) -> Optional[str]:
        """Session reasoning doesn't trigger escalation directly."""
        return None