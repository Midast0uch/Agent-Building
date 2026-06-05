"""EML: the Exploration-Memory Load signal.

EML is a scalar derived from topology counts (Ne, Nt, L, V):
    x_eml = (Ne / (1 + Nt)) * (1 - L/V)
    y_eml = (Nt / (1 + Ne)) * (L/V) + eps
    EML   = e^(x_eml) - ln(y_eml)

In v1, the EMLCalculator uses a SYNTHETIC source that derives (Ne, Nt, L, V)
from the engine's own (x, y) state. This lets the kernel run without a
topology database. The EMLSource protocol exists so v2 can plug in a real
source that reads from the MCM-EML DB.

EML behavior:
    Rises with over-exploration  -> triggers COMPRESS (validation)
    Falls with over-validation   -> triggers EXPAND (creation)
    Stable at balance            -> phase advances only
"""

from __future__ import annotations

import math
from typing import Protocol, Tuple


# Epsilon to keep y_eml positive (ln requires > 0)
_EPS = 1e-5


class EMLSource(Protocol):
    """Interface for a real EML source (v2).

    v1 uses a synthetic source built into EMLCalculator. v2 implementations
    (e.g., reading from the MCM-EML topology database) implement this protocol.
    """

    def get_ne_nt_l_v(self, session_id: str) -> Tuple[float, float, float, float]:
        """Return (Ne, Nt, L, V) for the given session.

        All four values are floats (not ints) so the EML formula's
        float division works without casting.
        """
        ...


class EMLCalculator:
    """Computes EML = e^(x_eml) - ln(y_eml).

    v1: synthetic source — derives (Ne, Nt, L, V) from (x, y) directly.
        Ne = x, Nt = y, L = min(x, y), V = x + y + 1.

    The baseline parameter is the EML value at the equilibrium point
    (N_e ~ N_t, L/V ~ 0.5). Used by callers to normalize EML into a
    [0.1, 3.0] "balance" signal.
    """

    def __init__(self, baseline: float = 2.67) -> None:
        self.baseline = baseline

    def compute(self, x: float, y: float) -> Tuple[float, float, float]:
        """Compute (eml, x_eml, y_eml) from the engine's (x, y) state.

        Args:
            x: expansion accumulator (used as Ne in synthetic source)
            y: compression accumulator (used as Nt in synthetic source)

        Returns:
            (eml, x_eml, y_eml) tuple.
        """
        # Synthetic source mapping
        ne = float(x)
        nt = float(y)
        L = min(x, y)
        V = x + y + 1.0

        # Derived parameters
        x_eml = (ne / (1.0 + nt)) * (1.0 - L / V)
        y_eml = (nt / (1.0 + ne)) * (L / V) + _EPS

        # EML scalar
        eml = math.exp(x_eml) - math.log(y_eml)

        return eml, x_eml, y_eml

    def normalize_to_balance(self, eml: float) -> float:
        """Normalize EML into the [0.1, 3.0] 'balance' signal used by the engine.

        balance = 1.0 at equilibrium (eml = baseline)
        balance > 1.0 -> over-exploring (fast phase advance, COMPRESS urgency)
        balance < 1.0 -> over-compressing (slow phase advance, EXPAND still needed)

        Asymmetric by design: the lower clamp at 0.1 (10x below baseline) gives
        10x dynamic range on the over-compression side, while the upper cap at
        3.0 (3x above baseline) gives only 3x on the over-exploration side.
        This is intentional: over-validation is more recoverable than
        over-exploration, so the engine reacts quickly to over-expansion
        (urgent COMPRESS) and gently to over-compression (slow climb back
        to equilibrium).
        """
        return max(0.1, min(3.0, eml / self.baseline))
