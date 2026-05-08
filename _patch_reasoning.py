"""Patch reasoning.py stub — add mode attribute so NBL doesn't crash."""
SRC = r"C:\Users\midas\mcm-sdk-phase5\mcm\protocols\reasoning.py"
with open(SRC, "r", encoding="utf-8") as f:
    c = f.read()

new_reasoning = '''# Stub: reasoning replaced by tree._prescriptive_for_leaf() (GAP-8)
# All guidance flows from tree protocol now.

class ReasoningProtocol:
    def __init__(self, *args, **kwargs):
        self.mode = "smart"  # Required by nbl.py._build_fixed_vector()
    def generate_reasoning(self, state: dict) -> str:
        return ""
    def inject_nbl_reasoning(self) -> str:
        return ""
    def get_layer_guidance(self, layer: str) -> str:
        return ""
    def analyze_anti_patterns(self, events: list) -> list:
        return []
    def get_escalation_level(self, state: dict) -> int:
        return 0'''

c = c.replace(
    'class ReasoningProtocol:\n    def __init__(self, *args, **kwargs):\n        pass\n    def generate_reasoning(self, state: dict) -> str:\n        return ""\n    def get_layer_guidance(self, layer: str) -> str:\n        return ""\n    def analyze_anti_patterns(self, events: list) -> list:\n        return []\n    def get_escalation_level(self, state: dict) -> int:\n        return 0',
    new_reasoning
)

with open(SRC, "w", encoding="utf-8", newline="") as f:
    f.write(c)
print("reasoning.py patched")
