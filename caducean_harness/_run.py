"""Launcher for the Caducean harness.

Bypasses the need for an editable install by setting up sys.path inline.
Run from anywhere with:

    python "C:/Users/midas/AGENT/caducean_harness/_run.py" <subcommand> [args]
"""

from __future__ import annotations

import sys
from pathlib import Path

# Resolve paths
_HERE = Path(__file__).resolve().parent  # AGENT/caducean_harness/
_ROOT = _HERE.parent  # AGENT/
# Harness is NOT a src-layout package: AGENT/caducean_harness is the package itself,
# so AGENT (the parent) must be on sys.path.
_HARNESS_PARENT = _ROOT
# Kernel IS a src-layout package: caducean_kernel/src contains the package.
_KERNEL_SRC = _ROOT / "caducean_kernel" / "src"

for p in (str(_HARNESS_PARENT), str(_KERNEL_SRC)):
    if p not in sys.path:
        sys.path.insert(0, p)

from caducean_harness.harness import main

if __name__ == "__main__":
    raise SystemExit(main())
