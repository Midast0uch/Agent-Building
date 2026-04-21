"""Layer E: Event Reasoning Module.

Surfaces the actual decision trail from code_events for a file.
This is the "smart_events" layer — it shows the agent what happened
before so it can avoid repeating mistakes.

Activated by escalation from smart mode. Not active in smart mode by default.
"""

from typing import Optional
from .base import ReasoningModule, ReasoningContext


class EventReasoning(ReasoningModule):
    """Event reasoning — surfaces coordinate event trail for bug-fix/refactor.

    Shows the agent what happened on a file before (edits, tests, failures)
    so it can learn from past mistakes and avoid repeating them.

    Guidance rules are ADDITIVE (not exclusive elif chain).
    Multiple rules can fire simultaneously for richer guidance.
    """

    name = "event_reasoning"
    layer = "event"
    dependencies = ["navigate_reasoning", "task_reasoning"]

    def build_reasoning(self, context: ReasoningContext) -> Optional[str]:
        """Build event reasoning — decision trail for the file."""
        if not context.file_history:
            return None

        current_session = context.session_count
        parts = ["📂 DECISION TRAIL"]

        fail_count = 0
        edit_count = 0
        test_count = 0

        action_verbs = self.config.get("action_verbs", {
            "file_edit": "edited",
            "file_create": "created",
            "test_run": "tested",
            "note": "noted",
            "git_commit": "committed"
        })
        outcome_labels = self.config.get("outcome_labels", {
            "pass": "✅",
            "fail": "❌",
            "partial": "⚠️"
        })

        for event in context.file_history:
            action = action_verbs.get(event.get("event_type", ""), event.get("event_type", ""))
            outcome = outcome_labels.get(event.get("outcome", ""), "")

            # Thread-aware labeling: mark events from previous sessions
            # Handle session 0 edge case: if current_session is 0, no events
            # can be from a "previous" session
            session_label = ""
            event_session = event.get("session_number", 0)
            if current_session > 0 and event_session < current_session:
                session_label = " [previous session]"

            detail = event.get("description", "")
            parts.append(f"  - {action} {detail} {outcome}{session_label}")

            if event.get("outcome") == "fail":
                fail_count += 1
            if event.get("event_type") == "file_edit":
                edit_count += 1
            if event.get("event_type") == "test_run":
                test_count += 1

        # Guidance rules are ADDITIVE (not exclusive elif chain)
        # Multiple rules can fire simultaneously for richer guidance
        rules = self.config.get("guidance_rules", {})
        if fail_count > 0:
            parts.append(rules.get("fail_count_gt_0",
                "⚠️ Past failures detected on this file. Review the failure details before editing."))
        # Note: edit_count_gte_3_and_test_gte_1 fires even WITH failures
        # because deep edit history is useful context regardless of failures
        if edit_count >= 3 and test_count >= 1:
            parts.append(rules.get("edit_count_gte_3_and_test_gte_1",
                "You have extensive edit+test history on this file. Trust your knowledge — read once, edit, verify."))
        elif edit_count >= 2:
            parts.append(rules.get("edit_count_gte_2",
                "You've edited this file before. Read once, then edit. Don't re-read after editing."))

        # Stale context warning
        has_prev_session = any(
            e.get("session_number", 0) < current_session
            for e in context.file_history
        ) and current_session > 0  # Guard against session 0 edge case
        if has_prev_session:
            parts.append(rules.get("stale_context_warning",
                "Events from [previous session] may not reflect current file state. Verify with run_command before trusting."))

        return "\n".join(parts)

    def should_escalate(self, context: ReasoningContext) -> Optional[str]:
        """Event reasoning doesn't trigger escalation — it IS the escalated mode."""
        return None