"""Layer D: Task Reasoning Module.

Detects task complexity from the objective text and provides task-specific
guidance. This is the "smart" in smart mode — it decides simple vs complex
and can trigger escalation to smart_events for bug-fix/refactor tasks.
"""

import re
from typing import Optional
from .base import ReasoningModule, ReasoningContext


class TaskReasoning(ReasoningModule):
    """Task complexity detection and guidance.

    Detects whether a task is simple, complex, or escalation-worthy
    based on objective text keywords and DB state. Sets task_complexity
    on the context for other modules to use.
    """

    name = "task_reasoning"
    layer = "task"

    def detect_complexity(self, objective: str, context: ReasoningContext) -> str:
        """Detect task complexity from objective text + DB state.

        Returns: 'simple' | 'complex' | 'escalation'

        Priority: escalation > complex > simple.
        Overlapping keywords (e.g., "fix") trigger escalation, not just complex.
        Uses regex patterns for stemming: fix, fixing, fixed, fixes all match \\bfix\\w*\\b
        """
        obj_lower = objective.lower()
        config = self.config.get("complexity_detection", {})

        # Check escalation patterns first (highest priority)
        escalation_patterns = config.get("escalation_patterns", [
            r"\bfix\w*\b", r"\bbug\w*\b", r"\bfail\w*\b", r"\bdebug\w*\b",
            r"\bregress\w*\b", r"\bbroken\b", r"\brepair\w*\b"
        ])
        for pattern in escalation_patterns:
            if re.search(pattern, obj_lower):
                return "escalation"

        # Check complex patterns
        complex_patterns = config.get("complex_patterns", [
            r"\brefactor\w*\b", r"\brestructur\w*\b", r"\breorganiz\w*\b",
            r"\brename\b", r"\bmove\b", r"\bextract\b", r"\bcorrect\w*\b",
            r"\btest\w*\b"
        ])
        for pattern in complex_patterns:
            if re.search(pattern, obj_lower):
                return "complex"

        # Check DB state: many edits on target file → complex
        min_edit_count = config.get("min_edit_count_for_complex", 3)
        if context.file_edit_count >= min_edit_count:
            return "complex"

        # Check for active gradient warnings on target file
        if context.active_warnings:
            return "complex"

        # Default: simple
        return "simple"

    def get_mode_for_complexity(self, complexity: str) -> str:
        """Map complexity to reasoning mode."""
        mode_selection = self.config.get("mode_selection", {
            "simple": "smart",
            "complex": "smart",
            "escalation": "smart_events"
        })
        return mode_selection.get(complexity, "smart")

    def build_reasoning(self, context: ReasoningContext) -> Optional[str]:
        """Build task-specific guidance based on detected complexity."""
        if not context.objective:
            return None

        complexity = self.detect_complexity(context.objective, context)
        context.task_complexity = complexity  # Set for other modules to use

        if complexity == "simple":
            return None  # No extra guidance needed for simple tasks

        # Complex or escalation: provide guidance
        guidance_config = self.config.get("complex_task_guidance", {})
        parts = [f"Task complexity: {complexity}"]

        if guidance_config.get("decision_surfacing") and context.pin_decision_count >= 5:
            parts.append(f"Decision history: {context.pin_decision_count} past decisions. Search PiNs before deciding.")

        if guidance_config.get("gradient_warnings_prominent") and context.active_warnings:
            parts.append(f"⚠️ {len(context.active_warnings)} active warnings. Heed them — they mark known pitfalls.")

        gate = guidance_config.get("completion_gate_strength", "moderate")
        if gate == "strong":
            parts.append("If task is complete, STOP. No additional edits.")
        else:
            parts.append("If task is complete, record and stop. Avoid post-completion verification loops.")

        return "\n".join(parts)

    def should_escalate(self, context: ReasoningContext) -> Optional[str]:
        """Check if task complexity warrants escalation to smart_events."""
        if not context.objective:
            return None
        complexity = self.detect_complexity(context.objective, context)
        if complexity == "escalation":
            return "smart_events"
        return None