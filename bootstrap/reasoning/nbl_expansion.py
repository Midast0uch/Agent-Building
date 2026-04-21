"""Layer A: NBL Expansion Reasoning Module.

Adds reasoning flags to the NBL vector so the MCP server can decode them
into prescriptive rules. This is a thin wrapper — the actual NBL computation
already exists in session_start.py generate_nbl(). This module controls
whether the reasoning vector is included based on the active mode config.
"""

from typing import Optional
from .base import ReasoningModule, ReasoningContext


class NblExpansion(ReasoningModule):
    """Controls NBL reasoning vector inclusion based on active mode.

    The 3-value reasoning vector (edit_trust, explore_guidance, confidence_level)
    is already computed in session_start.py. This module decides whether to
    include it based on the mode config, and provides the encoding scale.
    """

    name = "nbl_expansion"
    layer = "nbl"

    def build_reasoning(self, context: ReasoningContext) -> Optional[str]:
        """Build NBL reasoning expansion text.

        Returns a prescriptive summary of the reasoning flags for injection
        into the session context. The actual numeric encoding is handled
        by session_start.py's generate_nbl() method.
        """
        if not self.config:
            return None

        encoding = self.config.get("encoding", {})
        if not encoding:
            return None

        parts = []

        # Edit trust: how much to trust existing edits
        total = max(context.total_files, 1)
        core_or_exploration = context.core_count + context.exploration_count
        edit_trust = core_or_exploration / total if total > 0 else 0.0

        if edit_trust >= 0.7:
            parts.append("High edit trust — most files are CORE/EXPLORATION. Trust your edits, don't re-read.")
        elif edit_trust >= 0.4:
            parts.append("Moderate edit trust — some files are familiar. Read once, then edit.")
        else:
            parts.append("Low edit trust — few familiar files. Navigate first, read carefully, then edit.")

        # Explore guidance: how much exploration is needed
        explore_guidance = 1.0 - (context.exploration_count / total) if total > 0 else 1.0

        if explore_guidance >= 0.7:
            parts.append("High explore guidance — most files unexplored. Navigate before editing.")
        elif explore_guidance >= 0.4:
            parts.append("Moderate explore guidance — some files explored. Don't re-explore known files.")
        else:
            parts.append("Low explore guidance — most files explored. Trust your knowledge.")

        # Confidence level
        system_conf = context.confidence.get("system", 0.0)

        if system_conf >= 0.5:
            parts.append("High confidence — proceed confidently. Trust your edits and decisions.")
        elif system_conf >= 0.3:
            parts.append("Medium confidence — cautious progress. Verify changes before recording.")
        else:
            parts.append("Low confidence — verify everything. Search PiNs for past decisions.")

        return "\n".join(parts) if parts else None

    def should_escalate(self, context: ReasoningContext) -> Optional[str]:
        """NBL expansion never triggers escalation on its own."""
        return None