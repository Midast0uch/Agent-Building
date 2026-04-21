"""ReasoningModule base class and ReasoningContext dataclass.

This is the narrow interface between the ReasoningEngine and individual modules.
No module ever touches CoordinateStore directly — all data comes through ReasoningContext.
"""

from dataclasses import dataclass, field
from typing import Optional
import json
import os


@dataclass
class ReasoningContext:
    """Narrow interface between ReasoningEngine and modules.
    Populated once per injection point by the engine, then passed to modules.
    No module ever touches CoordinateStore directly."""

    # Session context (always available)
    session_count: int = 0
    current_session_id: str = ""

    # Topology (shared across navigate + session)
    topology: dict = field(default_factory=dict)  # {core: N, acquisition: N, ...}
    total_files: int = 0
    core_count: int = 0
    exploration_count: int = 0

    # Confidence (shared across navigate + session)
    confidence: dict = field(default_factory=dict)  # {system: F, domain: F, toolpath: F}

    # PiN context
    pin_decision_count: int = 0
    recent_pins: list = field(default_factory=list)

    # Warnings
    active_warnings: list = field(default_factory=list)

    # File-specific context (populated for navigate + event layers)
    file_path: str = ""
    file_topology: str = ""  # CORE|EXPLORATION|ACQUISITION|EVOLUTION|ORBIT|UNKNOWN
    file_history: list = field(default_factory=list)  # code_events for this file
    file_edit_count: int = 0
    file_fail_count: int = 0

    # Region failures (populated for navigate + event layers)
    # Failures on this file AND its pheromone-connected neighbors
    region_failures: list = field(default_factory=list)

    # Pheromone routes (populated for navigate layer)
    routes: list = field(default_factory=list)

    # Chain context (populated for session layer)
    chain_data: dict = field(default_factory=dict)

    # Task context (populated for task layer)
    objective: str = ""
    task_complexity: str = "simple"  # simple|complex|escalation

    # Mode context
    active_mode: str = "smart"  # smart|smart_events|quality|off


class ReasoningModule:
    """Base class for reasoning modules. Each module is a JSON config + Python class pair."""

    name: str = ""          # Module identifier (matches JSON filename)
    layer: str = ""         # Injection point: nbl | navigate | session | task | event
    enabled: bool = False   # Active/inactive (from JSON config)
    dependencies: list = []  # Other modules this one needs

    def __init__(self):
        self.config: dict = {}

    def load_config(self, config_path: str) -> dict:
        """Load JSON config for this module. Returns the config dict."""
        if not os.path.exists(config_path):
            self.enabled = False
            return {}
        try:
            with open(config_path, 'r') as f:
                self.config = json.load(f)
            self.enabled = self.config.get("enabled", True)
            return self.config
        except (json.JSONDecodeError, OSError) as e:
            self.enabled = False
            self.config = {}
            return {}

    def build_reasoning(self, context: ReasoningContext) -> Optional[str]:
        """Build reasoning text for injection. Returns None if no reasoning needed.

        Args:
            context: ReasoningContext dataclass with all needed data pre-computed.
                     No module ever touches CoordinateStore directly.
        """
        return None

    def should_escalate(self, context: ReasoningContext) -> Optional[str]:
        """Check if this module should escalate to a higher reasoning mode.
        Returns target mode name (e.g., 'smart_events') or None.
        """
        return None