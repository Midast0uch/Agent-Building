"""caducean-kernel: a physics-governed agent loop kernel.

A Duffing-oscillator-driven state machine that replaces
`while steps < max_steps` with a loop that exits endogenously, recovers
from perturbations, and persists phase state across sessions.

Public API (8 names):
    CaduceanEngine, CaduceanState, CaduceanConfig,  # engine
    Action, ExitReason,                            # enums
    EMLCalculator,                                  # EML
    LoopPolicy, CaduceanPolicy, CounterPolicy,      # policies
"""

from .engine import (
    Action,
    CaduceanConfig,
    CaduceanEngine,
    CaduceanState,
    ExitReason,
)
from .eml import EMLCalculator, EMLSource
from .policy import CaduceanPolicy, CounterPolicy, LoopPolicy

__version__ = "0.1.0"

__all__ = [
    # engine
    "CaduceanEngine",
    "CaduceanState",
    "CaduceanConfig",
    # enums
    "Action",
    "ExitReason",
    # EML
    "EMLCalculator",
    "EMLSource",
    # policies
    "LoopPolicy",
    "CaduceanPolicy",
    "CounterPolicy",
]
