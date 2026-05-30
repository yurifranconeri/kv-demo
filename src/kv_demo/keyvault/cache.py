"""TTL cache for Key Vault secret values — best-practice example.

Reading a secret on every request adds latency, hits Key Vault throttling
limits and inflates costs. The recommended pattern is **read once, cache in
memory, refresh on rotation or after a TTL**.

This module implements that pattern as a thin wrapper around
:func:`kv_demo.keyvault.secrets.get_secret` so the demo can show real
hit/miss counters and a "rotate then invalidate" flow.

Public API:
    cached_secret_value(name, ttl_s=300) -> str
    invalidate(name=None) -> int        # entries cleared
    stats() -> dict[str, int]           # hits, misses, evictions, size
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

from . import secrets as _secrets


@dataclass
class _Entry:
    value: str
    expires_at: float


@dataclass
class _Stats:
    hits: int = 0
    misses: int = 0
    evictions: int = 0
    invalidations: int = 0


_STORE: dict[str, _Entry] = {}
_LOCK = threading.Lock()
_STATS = _Stats()


def cached_secret_value(name: str, ttl_s: float = 300.0) -> str:
    """Return the secret value, fetching from Key Vault only on miss/expiry.

    The cached entry is a string (the secret value). Metadata is **not**
    cached — fetch via :func:`kv_demo.keyvault.secrets.get_secret` if needed.
    """
    now = time.monotonic()
    with _LOCK:
        entry = _STORE.get(name)
        if entry is not None and entry.expires_at > now:
            _STATS.hits += 1
            return entry.value
        if entry is not None:
            _STATS.evictions += 1
        _STATS.misses += 1

    # Fetch outside the lock so concurrent misses do not serialize.
    value = _secrets.get_secret(name, reveal=True)["value"]

    with _LOCK:
        _STORE[name] = _Entry(value=value, expires_at=time.monotonic() + ttl_s)
    return value


def invalidate(name: str | None = None) -> int:
    """Drop one entry (``name``) or **all** entries (``name=None``).

    Returns the number of entries removed.
    """
    with _LOCK:
        if name is None:
            removed = len(_STORE)
            _STORE.clear()
        else:
            removed = 1 if _STORE.pop(name, None) is not None else 0
        _STATS.invalidations += removed
    return removed


def stats() -> dict[str, int]:
    """Return a snapshot of cache counters (safe to read concurrently)."""
    with _LOCK:
        return {
            "hits": _STATS.hits,
            "misses": _STATS.misses,
            "evictions": _STATS.evictions,
            "invalidations": _STATS.invalidations,
            "size": len(_STORE),
        }


def reset() -> None:
    """Test helper: clear store and zero counters."""
    global _STATS  # noqa: PLW0603
    with _LOCK:
        _STORE.clear()
        _STATS = _Stats()
