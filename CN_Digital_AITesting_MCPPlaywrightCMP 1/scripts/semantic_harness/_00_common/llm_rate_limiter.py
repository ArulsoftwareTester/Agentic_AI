"""LLM RateLimiter — Task 3 SubTask 3.1.

Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 3).

Why this module exists:
    The harness standardize stage used to call the LLM once per step. For a
    project with 3000 cases x 5 steps = 15000 calls, this saturates the
    Azure OpenAI quota (default 10 RPM) within seconds and the rest of the
    run fails with HTTP 429. Task 3 introduces:

      1. BatchStandardizer (one LLM call per batch of 20 steps)
      2. StandardizeCache (same action text → reuse cached IntentHint)
      3. THIS MODULE — a RateLimiter that gates EVERY LLM call so the
         pipeline never exceeds LLM_RPM_QUOTA requests per 60s window.

Design:
    The rate limiter implements a 60-second sliding window: every successful
    ``acquire*()`` records a timestamp in a deque; timestamps older than
    60s are evicted. A new request is allowed only when the deque length
    is < LLM_RPM_QUOTA. Otherwise the caller waits.

    Two interfaces are provided:

      - ``acquire_sync(timeout)`` — blocks the calling thread (sync code,
        e.g. the existing AzureOpenAIClient.__call__ and BatchStandardizer).
      - ``acquire_async(timeout)`` — asyncio-aware, uses
        ``asyncio.Semaphore`` for non-blocking concurrency control (per
        spec "RateLimiter 用 asyncio.Semaphore（不阻塞主线程）"). This is
        the API used when the backend or future async harness stages call
        the LLM from an event loop.

    Both interfaces share the same sliding-window bookkeeping (guarded by
    a ``threading.Lock`` so the sync and async paths can coexist if a
    caller mixes them).

Rate limit behaviour:
    - On success: logs ``[RateLimiter] acquired (window=N/quota)``.
    - On wait: logs ``[RateLimiter] waiting for slot... (window=N/quota)``.
    - On timeout (default 60s): raises ``RateLimitExceeded`` (HTTP 429
      semantics). Callers MUST treat this as "skip this call" — never crash
      the pipeline (per spec §4 Principle 6: AI failure never breaks
      pipeline).

Configuration:
    - ``LLM_RPM_QUOTA`` (env: ``LLM_RPM_QUOTA``, default 30): max calls per
      60s sliding window.
    - ``LLM_RATE_WINDOW_SEC`` (env, default 60): window length in seconds.
    - ``LLM_RATE_WAIT_TIMEOUT_SEC`` (env, default 60): how long to wait for
      a slot before raising RateLimitExceeded.
    - ``LLM_RATE_COORDINATION_FILE`` (env, default ""): when set, ALL
      processes pointing at the same file share ONE sliding window via an
      OS file lock (P-Fix-GlobalLlmRateCoordinator, 2026-09-10). The
      in-process singleton only divides quota per process — the backend
      spawns each harness job as a separate python process, so N concurrent
      jobs meant N × quota requests/min against the same Azure deployment
      (the 429 storm behind the 2026-09-10 batch standardize). With the
      shared file, N concurrent jobs DIVIDE one quota. The backend sets
      this env var for every pipeline subprocess. If the file/lock becomes
      unavailable (permissions, AV interference), the limiter logs a
      warning and degrades to the in-process window — never crash.

Singleton:
    ``get_rate_limiter()`` returns a process-wide singleton so all callers
    (harness sync path + backend async path) share the same window state.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import threading
import time
from collections import deque
from typing import Optional

logger = logging.getLogger(__name__)


class _SharedWindow:
    """Cross-process sliding-window store: JSON file guarded by an OS lock.

    Contract (must hold under the lock): read → evict expired → admit or
    report wait-target → write. The ``.lock`` companion file serializes the
    read-modify-write; the JSON itself is only ever replaced atomically
    (``os.replace``) so a crashed writer can never leave a torn file.
    """

    def __init__(self, path: str) -> None:
        self._path = path
        self._lock_path = path + ".lock"

    @contextlib.contextmanager
    def _locked(self):
        """Acquire the cross-process lock (blocking, OS-level).

        Windows: msvcrt.locking on the first byte of the lock file
        (LK_LOCK retries ~10s then raises OSError). POSIX: flock LOCK_EX.
        """
        fd = os.open(self._lock_path, os.O_CREAT | os.O_RDWR, 0o666)
        try:
            if os.name == "nt":
                import msvcrt
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            try:
                if os.name == "nt":
                    import msvcrt
                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass  # best-effort unlock; fd close releases it anyway
            os.close(fd)

    def read_timestamps(self) -> list:
        try:
            with open(self._path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return []
        ts = data.get("timestamps") if isinstance(data, dict) else None
        if not isinstance(ts, list):
            return []
        out = []
        for t in ts:
            try:
                out.append(float(t))
            except (TypeError, ValueError):
                continue
        return out

    def write_timestamps(self, timestamps: list) -> None:
        tmp = self._path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"timestamps": list(timestamps)}, f)
        os.replace(tmp, self._path)


class RateLimitExceeded(Exception):
    """Raised when a rate-limited request cannot acquire a slot within the
    configured timeout.

    Callers should treat this as HTTP 429 — skip the call, log, and
    continue (never crash the pipeline).
    """


def _env_int(name: str, default: int) -> int:
    """Read an integer env var with a default (returns default on parse error)."""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        logger.warning(
            "[RateLimiter] env var %s=%r is not an integer — using default %d",
            name, raw, default,
        )
        return default


# Module-level configuration. Read once at import time so callers can
# monkey-patch the constants in tests (e.g. set LLM_RPM_QUOTA = 2 for
# fast timeout tests).
LLM_RPM_QUOTA: int = _env_int("LLM_RPM_QUOTA", 30)
LLM_RATE_WINDOW_SEC: int = _env_int("LLM_RATE_WINDOW_SEC", 60)
LLM_RATE_WAIT_TIMEOUT_SEC: int = _env_int("LLM_RATE_WAIT_TIMEOUT_SEC", 60)


class RateLimiter:
    """Sliding-window rate limiter for LLM calls.

    Thread-safe and asyncio-friendly. The sliding window is shared between
    the sync and async acquire paths so a mixed caller base cannot exceed
    the quota.

    Args:
        quota: Max number of calls allowed within ``window_sec``.
        window_sec: Sliding window length in seconds.
        wait_timeout_sec: Max seconds to wait for a slot before raising
            ``RateLimitExceeded``.
    """

    def __init__(
        self,
        *,
        quota: int = LLM_RPM_QUOTA,
        window_sec: int = LLM_RATE_WINDOW_SEC,
        wait_timeout_sec: int = LLM_RATE_WAIT_TIMEOUT_SEC,
    ) -> None:
        if quota <= 0:
            raise ValueError(f"quota must be > 0, got {quota}")
        if window_sec <= 0:
            raise ValueError(f"window_sec must be > 0, got {window_sec}")
        if wait_timeout_sec < 0:
            raise ValueError(
                f"wait_timeout_sec must be >= 0, got {wait_timeout_sec}"
            )

        self.quota = quota
        self.window_sec = window_sec
        self.wait_timeout_sec = wait_timeout_sec

        # Sliding window of timestamps (seconds since epoch) for calls that
        # have been admitted but not yet evicted by the window.
        self._timestamps: "deque[float]" = deque()
        # Lock guards _timestamps for both sync and async paths. The async
        # path holds the lock only briefly (no I/O inside), so it does not
        # stall the event loop.
        self._lock = threading.Lock()
        # asyncio.Semaphore caps concurrent in-flight LLM calls at `quota`.
        # Per spec: "RateLimiter 用 asyncio.Semaphore（不阻塞主线程）".
        # The semaphore is created lazily per-event-loop because asyncio
        # primitives are loop-bound.
        self._async_semaphores: "dict[int, asyncio.Semaphore]" = {}

        # Cross-process coordination (P-Fix-GlobalLlmRateCoordinator). When
        # LLM_RATE_COORDINATION_FILE is set, this limiter shares ONE sliding
        # window with every other process pointing at the same file — the
        # in-process deque is bypassed (double-booking would over-throttle).
        self._shared: Optional[_SharedWindow] = None
        coord_file = os.environ.get("LLM_RATE_COORDINATION_FILE", "").strip()
        if coord_file:
            try:
                os.makedirs(os.path.dirname(coord_file) or ".", exist_ok=True)
                self._shared = _SharedWindow(coord_file)
                logger.info(
                    "[RateLimiter] cross-process coordination enabled "
                    "(file=%s, quota=%d/%ds)",
                    coord_file, self.quota, self.window_sec,
                )
            except OSError as exc:
                logger.warning(
                    "[RateLimiter] coordination file %s unusable (%s) — "
                    "in-process window only", coord_file, exc,
                )

    # ── Sliding-window bookkeeping (shared by sync + async) ────────────────

    def _evict_expired(self, now: float) -> None:
        """Drop timestamps older than ``window_sec`` from the deque.

        MUST be called under ``self._lock``.
        """
        cutoff = now - self.window_sec
        while self._timestamps and self._timestamps[0] <= cutoff:
            self._timestamps.popleft()

    def _window_size_locked(self, now: float) -> int:
        """Return the current sliding-window occupancy.

        MUST be called under ``self._lock``.
        """
        self._evict_expired(now)
        return len(self._timestamps)

    def _try_admit(self, now: float) -> bool:
        """Try to record a new call in the sliding window.

        Returns True if admitted (window had room), False if the window is
        full. MUST be called under ``self._lock``.
        """
        self._evict_expired(now)
        if len(self._timestamps) >= self.quota:
            return False
        self._timestamps.append(now)
        return True

    # ── Sync interface (used by harness / AzureOpenAIClient) ───────────────

    def acquire_sync(self, timeout: Optional[float] = None) -> None:
        """Block until a slot is available in the sliding window.

        Args:
            timeout: Override the default wait timeout (seconds). None
                uses ``self.wait_timeout_sec``.

        Raises:
            RateLimitExceeded: If no slot becomes available within the
                timeout.
        """
        wait_timeout = self.wait_timeout_sec if timeout is None else timeout
        if self._shared is not None:
            self._acquire_shared(wait_timeout)
            return
        self._acquire_inprocess(wait_timeout)

    def _acquire_shared(self, wait_timeout: float) -> None:
        """Sliding-window admission against the cross-process shared file."""
        deadline = time.monotonic() + wait_timeout
        while True:
            now = time.time()
            try:
                with self._shared._locked():
                    ts = [t for t in self._shared.read_timestamps()
                          if t > now - self.window_sec]
                    if len(ts) < self.quota:
                        ts.append(now)
                        self._shared.write_timestamps(ts)
                        logger.info(
                            "[RateLimiter] acquired (shared window=%d/%d)",
                            len(ts), self.quota,
                        )
                        return
                    wait_until = ts[0] + self.window_sec
            except OSError as exc:
                # Lock/file unavailable (AV scan, permissions, dir removed) —
                # degrade to the in-process window rather than failing the
                # call. Shared mode is an optimization, never a hard dep.
                logger.warning(
                    "[RateLimiter] shared window unavailable (%s) — "
                    "degrading to in-process window", exc,
                )
                self._shared = None
                self._acquire_inprocess(wait_timeout)
                return

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                logger.warning(
                    "[RateLimiter] timeout after %.1fs — shared window=%d/%d "
                    "(raising RateLimitExceeded, caller should skip call)",
                    wait_timeout, len(ts), self.quota,
                )
                raise RateLimitExceeded(
                    f"LLM rate limit exceeded (shared): window={len(ts)}/"
                    f"{self.quota} after waiting {wait_timeout:.1f}s"
                )

            # Sleep toward the oldest timestamp's eviction when known, in
            # small slices so a contended window stays responsive.
            slice_sec = 0.2 if wait_until is None else max(
                0.05, min(0.2, wait_until - time.time()))
            logger.info(
                "[RateLimiter] waiting for shared slot... (window=%d/%d, "
                "remaining=%.1fs)",
                len(ts), self.quota, remaining,
            )
            time.sleep(min(slice_sec, remaining))

    def _acquire_inprocess(self, wait_timeout: float) -> None:
        """Original in-process sliding-window admission (sync path)."""
        deadline = time.monotonic() + wait_timeout

        while True:
            now = time.time()
            with self._lock:
                if self._try_admit(now):
                    logger.info(
                        "[RateLimiter] acquired (window=%d/%d)",
                        len(self._timestamps), self.quota,
                    )
                    return
                window_size = len(self._timestamps)

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                logger.warning(
                    "[RateLimiter] timeout after %.1fs — window=%d/%d "
                    "(raising RateLimitExceeded, caller should skip call)",
                    wait_timeout, window_size, self.quota,
                )
                raise RateLimitExceeded(
                    f"LLM rate limit exceeded: window={window_size}/{self.quota} "
                    f"after waiting {wait_timeout:.1f}s"
                )

            # Wait a short slice before re-checking. 100ms keeps the loop
            # responsive without burning CPU. We log "waiting" once per
            # acquire call (not per slice) to avoid log spam.
            logger.info(
                "[RateLimiter] waiting for slot... (window=%d/%d, "
                "remaining=%.1fs)",
                window_size, self.quota, remaining,
            )
            time.sleep(min(0.1, remaining))

    # ── Async interface (per spec — uses asyncio.Semaphore) ────────────────

    def _get_async_semaphore(self) -> asyncio.Semaphore:
        """Return the asyncio.Semaphore bound to the current event loop.

        asyncio primitives are loop-bound; caching per-loop avoids
        "attached to a different loop" errors when the harness runs under
        different loops (e.g. pytest-asyncio vs production).
        """
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            # No running loop — fall back to a shared semaphore. This path
            # is only hit if acquire_async is called without an event loop,
            # which should not happen in practice.
            loop = None

        key = id(loop) if loop is not None else 0
        sem = self._async_semaphores.get(key)
        if sem is None:
            sem = asyncio.Semaphore(self.quota)
            self._async_semaphores[key] = sem
        return sem

    async def acquire_async(self, timeout: Optional[float] = None) -> None:
        """Asynchronously wait for a slot (non-blocking for the event loop).

        Per spec: "RateLimiter 用 asyncio.Semaphore（不阻塞主线程）".
        This uses ``asyncio.Semaphore`` for concurrency control plus the
        shared sliding window for RPM enforcement.

        Args:
            timeout: Override the default wait timeout (seconds). None
                uses ``self.wait_timeout_sec``.

        Raises:
            RateLimitExceeded: If no slot becomes available within the
                timeout.
        """
        wait_timeout = self.wait_timeout_sec if timeout is None else timeout
        sem = self._get_async_semaphore()

        # Wait on the asyncio.Semaphore first (bounds concurrent in-flight
        # calls at `quota`). Then check the sliding window for RPM.
        try:
            await asyncio.wait_for(sem.acquire(), timeout=wait_timeout)
        except asyncio.TimeoutError:
            logger.warning(
                "[RateLimiter] async timeout after %.1fs (semaphore full) "
                "— raising RateLimitExceeded",
                wait_timeout,
            )
            raise RateLimitExceeded(
                f"LLM rate limit exceeded (async): semaphore did not free "
                f"within {wait_timeout:.1f}s"
            )

        try:
            deadline = time.monotonic() + wait_timeout
            while True:
                now = time.time()
                with self._lock:
                    if self._try_admit(now):
                        logger.info(
                            "[RateLimiter] acquired (async, window=%d/%d)",
                            len(self._timestamps), self.quota,
                        )
                        return
                    window_size = len(self._timestamps)

                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    logger.warning(
                        "[RateLimiter] async window timeout after %.1fs — "
                        "window=%d/%d",
                        wait_timeout, window_size, self.quota,
                    )
                    raise RateLimitExceeded(
                        f"LLM rate limit exceeded (async): window="
                        f"{window_size}/{self.quota} after {wait_timeout:.1f}s"
                    )

                logger.info(
                    "[RateLimiter] waiting for slot... (async, window=%d/%d, "
                    "remaining=%.1fs)",
                    window_size, self.quota, remaining,
                )
                await asyncio.sleep(min(0.1, remaining))
        except BaseException:
            # On any failure (timeout / cancellation), release the
            # semaphore so the next caller can try.
            sem.release()
            raise

    # ── Inspection (for tests + logging) ───────────────────────────────────

    def current_window_size(self) -> int:
        """Return the current sliding-window occupancy (thread-safe)."""
        with self._lock:
            return self._window_size_locked(time.time())

    def reset(self) -> None:
        """Clear all sliding-window state (for tests)."""
        with self._lock:
            self._timestamps.clear()
        # Release any held semaphores by clearing the cache. Existing
        # holders will still hold their permits until they release.
        self._async_semaphores.clear()


# ── Process-wide singleton ─────────────────────────────────────────────────

_SINGLETON_LOCK = threading.Lock()
_SINGLETON: Optional[RateLimiter] = None


def get_rate_limiter() -> RateLimiter:
    """Return the process-wide RateLimiter singleton.

    The singleton is created on first call using the current values of
    LLM_RPM_QUOTA / LLM_RATE_WINDOW_SEC / LLM_RATE_WAIT_TIMEOUT_SEC. To
    change the limits at runtime, call ``reset_rate_limiter()`` after
    updating the module-level constants (e.g. in tests).
    """
    global _SINGLETON
    if _SINGLETON is not None:
        return _SINGLETON
    with _SINGLETON_LOCK:
        if _SINGLETON is None:
            _SINGLETON = RateLimiter()
    return _SINGLETON


def reset_rate_limiter() -> None:
    """Drop the singleton so the next ``get_rate_limiter()`` call rebuilds it.

    Used by tests that change LLM_RPM_QUOTA / window / timeout at runtime.
    """
    global _SINGLETON
    with _SINGLETON_LOCK:
        _SINGLETON = None


__all__ = [
    "LLM_RPM_QUOTA",
    "LLM_RATE_WINDOW_SEC",
    "LLM_RATE_WAIT_TIMEOUT_SEC",
    "RateLimitExceeded",
    "RateLimiter",
    "get_rate_limiter",
    "reset_rate_limiter",
]
