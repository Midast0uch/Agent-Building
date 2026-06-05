"""caducean-harness: research tooling for the Caducean Engine.

Internal-only. NOT distributed to other agent systems (that's caducean-kernel).

The harness supports:
  - Workload generators (synthetic action sequences)
  - A/B testing via LoopPolicy
  - Two-track progress tracking (headline + capability)
  - Tiered reporting (short / mid / long)
  - JSON traces + matplotlib plots

Usage:
    python -m caducean_harness.harness run-batch
    python -m caducean_harness.harness report
"""

__version__ = "0.1.0"
