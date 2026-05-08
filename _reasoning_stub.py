# Stub: reasoning replaced by tree._prescriptive_for_leaf() (GAP-8)
# All guidance flows from tree protocol now.

class ReasoningProtocol:
    def __init__(self, *args, **kwargs):
        pass
    def generate_reasoning(self, state: dict) -> str:
        return ""
    def get_layer_guidance(self, layer: str) -> str:
        return ""
    def analyze_anti_patterns(self, events: list) -> list:
        return []
    def get_escalation_level(self, state: dict) -> int:
        return 0
