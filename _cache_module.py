"""MCM Protocol — Response Cache (Lever 2)

Transparent cache for deterministic tool responses.
73% of per-turn tokens are tool responses (264 experiments).
navigate(), partial_read(), search_pins() are deterministic until file changes.
Caching eliminates >36% of token I/O.

Entry lifetime: 300s (5 min). Invalidated by edit_file/write_file.
Cleared on mcm_compress()."""

import hashlib, json, time
from typing import Optional, Any, Dict, Tuple


class ResponseCache:
    def __init__(self, ttl: float = 300.0):
        self._cache: Dict[str, Tuple[float, Any]] = {}
        self._ttl = ttl
        self._hits = 0
        self._misses = 0

    def _key(self, tool: str, file_path: str, args: Optional[dict] = None) -> str:
        args_str = json.dumps(args or {}, sort_keys=True)
        raw = f"{tool}:{file_path}:{args_str}"
        return hashlib.sha256(raw.encode()).hexdigest()[:16]

    def get(self, tool: str, file_path: str, args: Optional[dict] = None) -> Optional[Any]:
        k = self._key(tool, file_path, args)
        entry = self._cache.get(k)
        if entry:
            ts, val = entry
            if time.time() - ts < self._ttl:
                self._hits += 1
                return val
            del self._cache[k]
        self._misses += 1
        return None

    def set(self, tool: str, file_path: str, value: Any, args: Optional[dict] = None):
        k = self._key(tool, file_path, args)
        self._cache[k] = (time.time(), value)

    def invalidate(self, file_path: str) -> int:
        removed = 0
        for k in list(self._cache.keys()):
            parts = k.split(":", 2)
            if len(parts) >= 2 and file_path in parts[2]:
                del self._cache[k]
                removed += 1
        return removed

    def clear(self) -> int:
        count = len(self._cache)
        self._cache.clear()
        return count

    @property
    def stats(self) -> dict:
        total = self._hits + self._misses
        return {
            "entries": len(self._cache),
            "hits": self._hits,
            "misses": self._misses,
            "hit_rate": round(self._hits / max(total, 1), 3),
            "ttl": self._ttl,
        }
