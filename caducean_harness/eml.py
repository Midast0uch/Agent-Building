"""Harness-side EML utilities.

The kernel's EMLCalculator is the core. The harness adds:
  - normalize_eml_to_balance(): standard normalization for the balance signal
  - A cached/computed EML source convenience for the runner
"""

from caducean_kernel import EMLCalculator, CaduceanEngine

DEFAULT_EML_BASELINE = 2.67


def normalize_eml_to_balance(
    eml: float, baseline: float = DEFAULT_EML_BASELINE
) -> float:
    """Normalize EML into the [0.1, 3.0] 'balance' signal.

    balance = 1.0 at equilibrium (eml = baseline)
    balance > 1.0 -> over-exploring (fast phase advance, COMPRESS urgency)
    balance < 1.0 -> over-compressing (slow phase advance, EXPAND still needed)

    Asymmetric by design: see caducean_kernel.eml.EMLCalculator.normalize_to_balance
    for the rationale (10x range on over-compression side vs 3x on
    over-exploration side, because over-validation is more recoverable than
    over-exploration).
    """
    return max(0.1, min(3.0, eml / baseline))


def compute_eml_for_engine(engine: CaduceanEngine, session_id: str) -> float:
    """Read x, y from the engine and compute the EML scalar.

    Convenience for the runner: avoids the caller having to thread
    the EMLCalculator through every code path.
    """
    state = engine.get_state(session_id)
    eml, _, _ = EMLCalculator(baseline=engine.config.eml_baseline).compute(
        state.x, state.y
    )
    state.eml = eml
    return eml


__all__ = [
    "EMLCalculator",
    "CaduceanEngine",
    "DEFAULT_EML_BASELINE",
    "normalize_eml_to_balance",
    "compute_eml_for_engine",
]
