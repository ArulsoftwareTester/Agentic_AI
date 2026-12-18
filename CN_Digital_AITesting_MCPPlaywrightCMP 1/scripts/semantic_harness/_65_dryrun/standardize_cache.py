"""StandardizeCache — Task 3 SubTask 3.2.

Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 3).

Why this module exists:
    Across thousands of cases, many steps share the same action text
    (e.g. "Click 'Home' menu" appears in 50+ cases). Re-standardizing
    every duplicate wastes LLM quota and re-triggers 429s. This cache
    deduplicates by action text: the first occurrence calls the LLM and
    stores the IntentHint; subsequent occurrences hit the cache.

Cache semantics (per spec SubTask 3.2):
    - Key:   ``hash(step.Action.lower().strip())`` — implemented as
             ``sha256(normalized_action).hexdigest()[:16]`` for determinism
             across processes (Python's ``hash()`` is randomized per
             process via PYTHONHASHSEED, which would break tests).
    - Value: IntentHint dict (deep-copied on get/put so callers cannot
             mutate the cached entry).
    - Invalidation: when the standardize prompt file's content hash
             changes, the cache clears itself. This happens lazily on the
             next ``get``/``put`` call (no background thread).
    - Lifetime: in-memory only. Process restart clears the cache (per spec
             "Standardize 缓存是内存缓存（不持久化，进程重启清空）").

Logging (per spec):
    - HIT:  ``[StandardizeCache] HIT: action='...'``
    - MISS: ``[StandardizeCache] MISS: action='...'``
    - CLEAR (on prompt hash change):
           ``[StandardizeCache] prompt hash changed (old=... new=...) —
             clearing N entries``
"""
from __future__ import annotations

import copy
import hashlib
import logging
from pathlib import Path
from typing import Any, Dict, Optional, Union

logger = logging.getLogger(__name__)


# Truncate action text in log messages to avoid log spam for very long
# actions (some verify steps have multi-line expectations).
_LOG_ACTION_PREVIEW_LEN = 80

# Truncate SHA-256 to 16 hex chars (64 bits) — plenty of collision
# resistance for an in-memory cache keyed by short action strings.
_HASH_PREFIX_LEN = 16


def _normalize_action(action: str) -> str:
    """Normalize an action string for cache keying.

    Per spec: ``step.Action.lower().strip()``. We also collapse internal
    whitespace runs to a single space so ``"Click   'Save'"`` and
    ``"Click 'Save'"`` hit the same key (defensive against LLM-output
    formatting differences).
    """
    if not isinstance(action, str):
        return ""
    return " ".join(action.lower().split())


def _make_cache_key(action: str) -> str:
    """Compute the deterministic cache key for an action string.

    Uses SHA-256 (truncated) instead of Python's ``hash()`` because:
      1. ``hash(str)`` is randomized per process (PYTHONHASHSEED) — would
         make cache keys non-deterministic across runs (bad for tests).
      2. SHA-256 is deterministic and collision-resistant for short inputs.
    """
    normalized = _normalize_action(action)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:_HASH_PREFIX_LEN]


def _hash_content(content: str) -> str:
    """Hash a string blob (used for prompt-content change detection)."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()[:_HASH_PREFIX_LEN]


def _hash_file(path: Path) -> Optional[str]:
    """Hash a file's UTF-8 content. Returns None if the file is missing."""
    try:
        content = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        logger.warning(
            "[StandardizeCache] cannot read prompt file %s for hashing: %s",
            path, exc,
        )
        return None
    return _hash_content(content)


class StandardizeCache:
    """In-memory action-text → IntentHint cache with prompt-hash invalidation.

    Args:
        prompt_file_path: Optional path to the standardize prompt file.
            On every ``get`` / ``put``, the file is re-hashed; if the hash
            changed since the last call, the cache is cleared before the
            operation proceeds. When None, no file-based invalidation
            happens (use ``set_prompt_hash`` for explicit invalidation,
            e.g. when the prompt is loaded from DB / API).
        prompt_content_override: Optional initial prompt content. When
            provided, the cache uses this string's hash as the initial
            ``prompt_hash`` (useful in tests where no prompt file exists
            on disk). The file path (if also provided) takes precedence
            for subsequent invalidation checks.
    """

    def __init__(
        self,
        *,
        prompt_file_path: Optional[Union[str, Path]] = None,
        prompt_content_override: Optional[str] = None,
    ) -> None:
        self._cache: Dict[str, Dict[str, Any]] = {}
        self._prompt_file_path: Optional[Path] = (
            Path(prompt_file_path) if prompt_file_path else None
        )
        if prompt_content_override is not None:
            self._prompt_hash: Optional[str] = _hash_content(prompt_content_override)
        elif self._prompt_file_path is not None:
            self._prompt_hash = _hash_file(self._prompt_file_path)
        else:
            self._prompt_hash = None

    # ── Prompt-hash invalidation ───────────────────────────────────────────

    def _current_prompt_hash(self) -> Optional[str]:
        """Recompute the prompt hash from the current source.

        Order of precedence:
          1. If ``prompt_file_path`` is set and the file exists, hash it.
          2. Otherwise return the stored ``_prompt_hash`` (no change).
        """
        if self._prompt_file_path is not None:
            return _hash_file(self._prompt_file_path)
        return self._prompt_hash

    def _maybe_invalidate(self) -> None:
        """Clear the cache if the prompt hash has changed since last check.

        Called on every ``get`` / ``put`` so prompt upgrades take effect
        lazily without a background thread.
        """
        new_hash = self._current_prompt_hash()
        if new_hash != self._prompt_hash:
            old_hash = self._prompt_hash or "(none)"
            new_hash_repr = new_hash or "(none)"
            entry_count = len(self._cache)
            self._cache.clear()
            self._prompt_hash = new_hash
            logger.info(
                "[StandardizeCache] prompt hash changed (old=%s new=%s) — "
                "clearing %d entries",
                old_hash, new_hash_repr, entry_count,
            )

    def set_prompt_hash(self, prompt_hash: Optional[str]) -> None:
        """Explicitly set the prompt hash (for tests / API-sourced prompts).

        If the new hash differs from the current one, the cache is cleared.
        """
        if prompt_hash != self._prompt_hash:
            entry_count = len(self._cache)
            self._cache.clear()
            self._prompt_hash = prompt_hash
            logger.info(
                "[StandardizeCache] prompt hash set explicitly (new=%s) — "
                "cleared %d entries",
                prompt_hash or "(none)", entry_count,
            )

    def set_prompt_content(self, content: str) -> None:
        """Hash the given prompt content and update invalidation state."""
        self.set_prompt_hash(_hash_content(content))

    # ── Cache operations ───────────────────────────────────────────────────

    def get(self, action: str) -> Optional[Dict[str, Any]]:
        """Look up a cached IntentHint by action text.

        Returns a deep copy of the cached IntentHint, or None on miss.
        Logs ``[StandardizeCache] HIT/MISS`` per spec.
        """
        self._maybe_invalidate()
        key = _make_cache_key(action)
        cached = self._cache.get(key)
        if cached is not None:
            logger.info(
                "[StandardizeCache] HIT: action='%s'",
                _preview(action),
            )
            return copy.deepcopy(cached)
        logger.info(
            "[StandardizeCache] MISS: action='%s'",
            _preview(action),
        )
        return None

    def put(self, action: str, intent_hint: Dict[str, Any]) -> None:
        """Store an IntentHint keyed by action text.

        Deep-copies the value so the caller can mutate its own copy without
        affecting the cached entry.
        """
        if not isinstance(intent_hint, dict):
            logger.warning(
                "[StandardizeCache] put ignored non-dict value for "
                "action='%s' (type=%s)",
                _preview(action), type(intent_hint).__name__,
            )
            return
        self._maybe_invalidate()
        key = _make_cache_key(action)
        self._cache[key] = copy.deepcopy(intent_hint)

    def has(self, action: str) -> bool:
        """Return True if the action has a cached entry (no logging)."""
        self._maybe_invalidate()
        return _make_cache_key(action) in self._cache

    def clear(self) -> None:
        """Manually clear all cached entries."""
        entry_count = len(self._cache)
        self._cache.clear()
        logger.info(
            "[StandardizeCache] manually cleared %d entries", entry_count,
        )

    def __len__(self) -> int:
        """Return the number of cached entries."""
        self._maybe_invalidate()
        return len(self._cache)

    @property
    def prompt_hash(self) -> Optional[str]:
        """Current prompt hash (for diagnostics / tests)."""
        return self._prompt_hash


def _preview(action: str) -> str:
    """Truncate an action string for log messages."""
    if len(action) <= _LOG_ACTION_PREVIEW_LEN:
        return action
    return action[:_LOG_ACTION_PREVIEW_LEN] + "..."


# ── Process-wide singleton ─────────────────────────────────────────────────

_SINGLETON: Optional[StandardizeCache] = None


def get_standardize_cache() -> StandardizeCache:
    """Return the process-wide StandardizeCache singleton.

    The singleton is created without a prompt_file_path by default —
    callers that want prompt-hash invalidation should call
    ``set_prompt_content`` or ``set_prompt_hash`` after construction.
    """
    global _SINGLETON
    if _SINGLETON is not None:
        return _SINGLETON
    _SINGLETON = StandardizeCache()
    return _SINGLETON


def reset_standardize_cache() -> None:
    """Drop the singleton so the next ``get_standardize_cache()`` rebuilds it."""
    global _SINGLETON
    _SINGLETON = None


__all__ = [
    "StandardizeCache",
    "get_standardize_cache",
    "reset_standardize_cache",
]
