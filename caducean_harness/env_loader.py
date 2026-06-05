"""
env_loader.py
=============

Minimal .env loader for the Caducean harness. Reads `caducean_harness/.env`
and pushes values into os.environ (without overwriting existing values).

Why custom instead of python-dotenv?
- Zero new dependency
- The .env file lives in this folder, scoped to the harness
- Behavior is explicit and testable

Usage:
    from env_loader import load_env
    load_env()  # call once at top of any harness script
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable

_ENV_PATH = Path(__file__).parent / ".env"


def _parse_env_file(path: Path) -> dict[str, str]:
    """Parse KEY=VALUE lines, ignoring blanks and comments. No shell expansion."""
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        # Strip optional surrounding quotes
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        out[key] = value
    return out


def load_env(path: Path | None = None, *, overwrite: bool = False) -> list[str]:
    """Load .env into os.environ. Returns the list of keys that were set.

    Args:
        path: Override the default .env location.
        overwrite: If True, overwrite existing env vars. Default False (env wins).
    """
    src = path or _ENV_PATH
    parsed = _parse_env_file(src)
    set_keys: list[str] = []
    for key, value in parsed.items():
        if overwrite or key not in os.environ:
            os.environ[key] = value
            set_keys.append(key)
    return set_keys


def require_env(key: str) -> str:
    """Load .env, then return os.environ[key] or raise."""
    load_env()
    if key not in os.environ:
        raise RuntimeError(
            f"Missing required env var: {key}. "
            f"Add it to {_ENV_PATH} or export it before running."
        )
    return os.environ[key]


if __name__ == "__main__":
    # Smoke test: load and print which keys were set
    keys = load_env()
    print(f"Loaded {len(keys)} keys from {_ENV_PATH}: {keys}")
    for k in keys:
        v = os.environ.get(k, "")
        # Mask value to avoid leaking to logs
        masked = v[:4] + "..." + v[-4:] if len(v) > 12 else "***"
        print(f"  {k} = {masked}")
