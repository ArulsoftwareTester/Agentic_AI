"""Appium driver session pool.

Manages Appium driver sessions for Android (UiAutomator2) and iOS (XCUITest),
parallel to how ``AsyncPlaywrightController`` (in
``src/playwright_server/playwright_manager.py``) manages Playwright browser
sessions.

Scope note: This manager ONLY handles native mobile platforms:
  * platform == 1  -> Android (UiAutomator2)
  * platform == 2  -> iOS (XCUITest)
Web automation (platform == 0) is intentionally NOT handled here — that stays
in PlaywrightManager. Passing platform == 0 to ``get_or_create_session`` raises
``ValueError``.

Note: Sessions are driven through ``AppiumRestClient`` (an async httpx-based
REST client), so calls never block the event loop. Runs on Windows
ProactorEventLoop — do NOT switch to WindowsSelectorEventLoopPolicy.
"""

from __future__ import annotations

import asyncio
import logging
import os
import random
import re
import time
from typing import Any, Optional

from .appium_rest_client import AppiumRestClient, AppiumRestError, AppiumSessionLost


async def _probe_cached_session(client: AppiumRestClient) -> bool:
    """Never mistake an unanswered health check for a deleted session."""
    try:
        return await client.is_alive()
    except AppiumRestError as exc:
        raise AppiumRestError(
            exc.status_code,
            f"Session {client.session_id} did not answer its health check. "
            "It may still own the device; refusing to create a second "
            f"Appium session. Original error: {exc.body}",
            exc.endpoint,
        ) from exc


class SlotLedger:
    """带序号的并发账本 — 裸 ``asyncio.Semaphore`` 的升级替代（设计文档 §5.3）。

    并发上限与等待语义与 ``asyncio.Semaphore(max_slots)`` 完全一致；差异仅在
    ``acquire()`` 额外返回本次占用的槽位序号（0..max_slots-1，FIFO 取最小空
    闲序号），供端口派生使用（systemPort=8200+slot / wdaPort=8300+slot）。
    """

    def __init__(self, max_slots: int) -> None:
        self._max_slots = max(1, int(max_slots))
        self._free: list[int] = list(range(self._max_slots))
        self._cond = asyncio.Condition()

    @property
    def max_slots(self) -> int:
        return self._max_slots

    async def acquire(self) -> int:
        """占用一个槽位并返回其序号；无空闲槽位时挂起等待（信号量语义）。"""
        async with self._cond:
            while not self._free:
                await self._cond.wait()
            return self._free.pop(0)

    async def release(self, slot_index: int) -> None:
        """归还槽位序号；重复归还幂等忽略（防槽位/端口账目错乱）。"""
        async with self._cond:
            if 0 <= slot_index < self._max_slots and slot_index not in self._free:
                self._free.append(slot_index)
                self._cond.notify(1)


_ANDROID_PACKAGE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$")


def _is_android_package(value: str) -> bool:
    """True for an installed-app package name (com.microsoft.office.outlook),
    False for an apk path/URL that belongs in the ``app`` capability."""
    return bool(_ANDROID_PACKAGE_RE.match(value)) and not value.lower().endswith(".apk")


def _idle_timeout_seconds() -> float:
    try:
        return float(os.environ.get("APPIUM_IDLE_TIMEOUT", "600"))
    except ValueError:
        return 600.0


def _merge_caps(base: dict, override: dict) -> dict:
    """caps 浅合并：``appium:options`` 做一层嵌套合并（override 内的 options
    子键覆盖注入值），其余顶层键整体覆盖（设计文档 §5.2 merge 优先级）。"""
    merged = dict(base)
    for key, value in override.items():
        if (
            key == "appium:options"
            and isinstance(value, dict)
            and isinstance(merged.get("appium:options"), dict)
        ):
            nested = dict(merged["appium:options"])
            nested.update(value)
            merged["appium:options"] = nested
        else:
            merged[key] = value
    return merged


class _PoolEntry:
    """双轨 B 池条目：client + 绑定槽位序号（端口分配依据）+ 空闲时间戳。"""

    __slots__ = ("client", "slot_index", "idle_since")

    def __init__(
        self, client: AppiumRestClient, slot_index: int, idle_since: float,
    ) -> None:
        self.client = client
        self.slot_index = slot_index
        self.idle_since = idle_since


class AppiumManager:
    """Pool of Appium driver sessions keyed by session_id.

    Mirrors the public surface of ``AsyncPlaywrightController``: ``start`` /
    ``stop`` / ``get_or_create_session`` / ``release_session`` / ``close_all``.
    Adds idle-timeout cleanup and a concurrency semaphore that the Playwright
    controller does not need (Appium sessions are heavier and device-bound).
    """

    # Class-level start guard for the ``get_appium_manager`` lazy initializer.
    _started: bool = False
    _start_lock: asyncio.Lock | None = None

    def __init__(self) -> None:
        # Appium server / device env vars (read-only, resolved per use).
        self.appium_server_url: str | None = os.environ.get("APPIUM_SERVER_URL")
        self.android_home: str | None = os.environ.get("ANDROID_HOME")
        self.ios_wda_port: str | None = os.environ.get("IOS_WDA_PORT")
        self.appium_apps_dir: str | None = os.environ.get("APPIUM_APPS_DIR")

        # Session pool keyed by session_id (mirrors PlaywrightManager.session_pool).
        self._sessions: dict[str, AppiumRestClient] = {}
        self._idle_times: dict[str, float] = {}
        # Active callers hold a lease from get_or_create_session() until
        # release_session(). Long-running Copilot/MCP loops can issue device
        # commands without re-entering this manager, so activity must not be
        # inferred solely from the last manager call.
        self._active_sessions: dict[str, int] = {}

        # 双轨 B（device_profile 路由池，设计文档 §5.3）：按 (server_url, udid,
        # platform) 维度建池；无 profile 的缺省链仍走上面两 dict（diff=0）。
        self._routed: dict[tuple, _PoolEntry] = {}
        self._aliases: dict[str, tuple] = {}  # session_id → 池键（release_session 反查）
        self._device_locks: dict[tuple, asyncio.Lock] = {}  # 同 (server,udid) 并发=1

        # Concurrency / synchronization.
        # SlotLedger 取代裸 Semaphore：并发上限/等待语义不变，额外暴露槽位
        # 序号（0..N-1）供 systemPort/wdaPort 派生（§5.3 端口槽位分配）。
        try:
            max_sessions = int(os.environ.get("APPIUM_MAX_SESSIONS", "4"))
        except ValueError:
            max_sessions = 4
        self._slots = SlotLedger(max_sessions if max_sessions > 0 else 4)
        self._sessions_lock = asyncio.Lock()

        self._logger = logging.getLogger(__name__)
        self._cleanup_task: asyncio.Task | None = None

    async def start(self) -> None:
        """Async-initialize the Appium driver pool.

        Schedules the idle-cleanup background loop. Does NOT launch a local
        Appium server (relies on an externally-managed Appium server reachable
        at ``APPIUM_SERVER_URL``).
        """
        if self._cleanup_task is None or self._cleanup_task.done():
            self._cleanup_task = asyncio.create_task(self._idle_cleanup_loop())
        self._logger.info("AppiumManager started")

    async def stop(self) -> None:
        """Stop the pool: cancel cleanup task, quit all drivers, clear state."""
        if self._cleanup_task is not None:
            self._cleanup_task.cancel()
            try:
                await self._cleanup_task
            except asyncio.CancelledError:
                pass
            except Exception:
                self._logger.exception("Cleanup task raised during stop")
            self._cleanup_task = None
        await self.close_all()
        self._logger.info("AppiumManager stopped")

    async def get_or_create_session(
        self,
        session_id: str,
        platform: int,
        capabilities: dict[str, Any] | None = None,
        device_profile: dict[str, Any] | None = None,
    ) -> AppiumRestClient:
        """Return the cached driver for ``session_id`` or create a new one.

        Args:
            session_id: Stable key (mirrors runGuid in PlaywrightManager).
            platform: 1 = Android (UiAutomator2), 2 = iOS (XCUITest).
                platform == 0 (Web/Playwright) is rejected here.
            capabilities: Raw Appium capabilities merged on top of defaults.
                For Android: app / appPackage / appActivity are honored if set.
                For iOS: app / bundleId are honored if set.
            device_profile: Role 级设备路由 profile（设计文档 §5，来自 intent
                的 ``device_profile`` 键，经 ``device_profile.parse_device_profile``
                白名单解析）。None → 双轨 A（缺省链）：池键/caps/端口与现状
                逐字节一致；非 None → 双轨 B：按 (server_url, udid, platform)
                建池 + per-key 串行（并发=1）+ 槽位端口注入 + server 覆盖。

        Concurrency: the slot ledger caps parallel session creation exactly
        like the former semaphore (a slot is held for the whole call on the
        default track; on the routed track the slot stays bound to the live
        session as its port allocation). ``_sessions_lock`` serializes dict
        mutations. ``AppiumRestClient.create_session`` is fully async. Every
        successful return also acquires an active-use lease; callers must pair
        it with ``release_session`` when the whole operation has finished.
        """
        if device_profile is None:
            # ── 双轨 A（缺省链）: 与现状完全一致 —— session_id 原样入池、
            # 不绑定槽位、不注入端口；仅像原 Semaphore 一样在本次调用期间
            # 占用一个槽位序号（等价等待语义，返回即归还）。
            slot = await self._slots.acquire()
            try:
                async with self._sessions_lock:
                    cached = self._sessions.get(session_id)
                    if cached is not None:
                        if await _probe_cached_session(cached):
                            self._idle_times[session_id] = time.monotonic()
                            self._active_sessions[session_id] = (
                                self._active_sessions.get(session_id, 0) + 1
                            )
                            return cached
                        self._logger.warning(
                            "Appium session %s expired on server — recreating",
                            cached.session_id,
                        )
                        self._sessions.pop(session_id, None)
                        self._idle_times.pop(session_id, None)
                        await cached.aclose()

                    if platform == 0:
                        raise ValueError(
                            "AppiumManager does not handle platform=0 "
                            "(Web/Playwright); use PlaywrightManager instead"
                        )

                    driver = await self._create_driver(platform, capabilities)
                    self._sessions[session_id] = driver
                    self._idle_times[session_id] = time.monotonic()
                    self._active_sessions[session_id] = (
                        self._active_sessions.get(session_id, 0) + 1
                    )
                    return driver
            finally:
                await self._slots.release(slot)

        # ── 双轨 B（Role 路由，设计文档 §5.3）─────────────────────────────
        if platform == 0:
            raise ValueError(
                "AppiumManager does not handle platform=0 "
                "(Web/Playwright); use PlaywrightManager instead"
            )
        pool_key = (
            device_profile["server_url"],
            device_profile.get("udid") or "auto",
            platform,
        )
        # 同 (server,udid) 串行队列（并发=1，§7.1 同设备双 session 硬冲突防线）。
        async with self._device_locks.setdefault(pool_key, asyncio.Lock()):
            stale: _PoolEntry | None = None
            async with self._sessions_lock:
                entry = self._routed.get(pool_key)
                if entry is not None:
                    if await _probe_cached_session(entry.client):
                        entry.idle_since = time.monotonic()
                        self._aliases[session_id] = pool_key
                        self._active_sessions[session_id] = (
                            self._active_sessions.get(session_id, 0) + 1
                        )
                        return entry.client
                    stale = self._routed.pop(pool_key)
            if stale is not None:
                self._logger.warning(
                    "Appium session %s for %s expired on server — recreating",
                    stale.client.session_id, pool_key,
                )
                await stale.client.aclose()
                await self._slots.release(stale.slot_index)

            slot = await self._slots.acquire()
            try:
                driver = await self._create_driver(
                    platform, capabilities,
                    device_profile=device_profile, slot_index=slot,
                )
            except BaseException:
                await self._slots.release(slot)
                raise
            async with self._sessions_lock:
                self._routed[pool_key] = _PoolEntry(
                    driver, slot, time.monotonic(),
                )
                self._aliases[session_id] = pool_key
                self._active_sessions[session_id] = (
                    self._active_sessions.get(session_id, 0) + 1
                )
            return driver

    async def invalidate_session(self, session_id: str) -> None:
        """Remove a broken driver only after Appium confirms its termination.

        A failed DELETE may leave the session owning the device. Keep the
        pool entry and port slot in that case so no replacement is started.
        """
        released_slot = None
        async with self._sessions_lock:
            default_client = self._sessions.get(session_id)
            pool_key = self._aliases.get(session_id)
            routed = self._routed.get(pool_key) if pool_key is not None else None
            client = default_client or (routed.client if routed is not None else None)
            if client is None:
                return
            try:
                await client.delete_session()
            except AppiumSessionLost as exc:
                if exc.status_code != 404:
                    raise
                await client.aclose()
            except AppiumRestError as exc:
                raise AppiumRestError(
                    exc.status_code,
                    f"Could not confirm deletion of session {client.session_id}; "
                    f"refusing to create a replacement. Original error: {exc.body}",
                    exc.endpoint,
                ) from exc
            if default_client is not None:
                self._sessions.pop(session_id, None)
                self._idle_times.pop(session_id, None)
            if routed is not None:
                self._routed.pop(pool_key, None)
                for alias, key in list(self._aliases.items()):
                    if key == pool_key:
                        self._aliases.pop(alias, None)
                released_slot = routed.slot_index
        if released_slot is not None:
            await self._slots.release(released_slot)
        self._logger.warning(
            "Terminated broken Appium session for %s; next call may recreate it",
            session_id,
        )

    async def release_session(self, session_id: str) -> None:
        """Release one active-use lease and refresh its idle timestamp.

        The driver remains protected from idle cleanup while any caller holds
        a lease. Once the final caller releases it, the idle timeout starts.

        双轨语义：缺省链命中 ``_sessions``（原样）；路由链经 ``_aliases`` 反查
        池键刷新 ``_routed`` 条目。两者都只刷新空闲时间戳 —— 会话与其槽位
        （端口分配）保持绑定，槽位只在会话真正退出（空闲回收 / close_all）
        时归还，避免同 server 上两个会话复用同一 systemPort/wdaPort。
        """
        async with self._sessions_lock:
            active = self._active_sessions.get(session_id, 0)
            if active > 1:
                self._active_sessions[session_id] = active - 1
            elif active == 1:
                self._active_sessions.pop(session_id, None)
            if session_id in self._sessions:
                self._idle_times[session_id] = time.monotonic()
                return
            pool_key = self._aliases.get(session_id)
            if pool_key is not None and pool_key in self._routed:
                self._routed[pool_key].idle_since = time.monotonic()

    async def close_all(self) -> None:
        """Quit every driver in the pool and clear bookkeeping dicts."""
        async with self._sessions_lock:
            drivers = list(self._sessions.items())
            self._sessions.clear()
            self._idle_times.clear()
            self._active_sessions.clear()
            routed = [
                (key, entry.client, entry.slot_index)
                for key, entry in self._routed.items()
            ]
            self._routed.clear()
            self._aliases.clear()
            self._device_locks.clear()
        for sid, driver in drivers:
            try:
                await driver.delete_session()
            except Exception:
                self._logger.exception(
                    "Failed to quit driver %s during close_all", sid
                )
        for key, client, slot in routed:
            await self._quit_routed_session(key, client, slot, "close_all")
        self._logger.info("All Appium sessions closed (%d quit)", len(drivers))

    async def _quit_routed_session(
        self, pool_key: tuple, client: AppiumRestClient,
        slot_index: int, reason: str,
    ) -> None:
        """Quit a routed session and release its slot/port（单点释放路径，
        空闲回收与 close_all 共用，防槽位泄漏 — 设计文档 §10.1）。"""
        try:
            await client.delete_session()
        except Exception:
            self._logger.exception(
                "Failed to quit routed session %s during %s", pool_key, reason,
            )
        finally:
            await self._slots.release(slot_index)

    async def _idle_cleanup_loop(self) -> None:
        """Background loop: periodically quit sessions idle beyond timeout."""
        timeout = _idle_timeout_seconds()
        while True:
            try:
                await asyncio.sleep(60)
                now = time.monotonic()
                to_quit: list[tuple[str, AppiumRestClient]] = []
                to_quit_routed: list[tuple[tuple, AppiumRestClient, int]] = []
                async with self._sessions_lock:
                    for sid in list(self._idle_times.keys()):
                        if self._active_sessions.get(sid, 0) > 0:
                            continue
                        idle_since = self._idle_times.get(sid, now)
                        if now - idle_since >= timeout:
                            driver = self._sessions.pop(sid, None)
                            self._idle_times.pop(sid, None)
                            if driver is not None:
                                to_quit.append((sid, driver))
                    # 双轨 B：空闲路由会话同样回收（退出即归还槽位/端口）。
                    for key, entry in list(self._routed.items()):
                        if any(
                            active > 0 and self._aliases.get(sid) == key
                            for sid, active in self._active_sessions.items()
                        ):
                            continue
                        if now - entry.idle_since >= timeout:
                            self._routed.pop(key, None)
                            for sid in [
                                s for s, k in self._aliases.items() if k == key
                            ]:
                                self._aliases.pop(sid, None)
                                self._active_sessions.pop(sid, None)
                            to_quit_routed.append(
                                (key, entry.client, entry.slot_index)
                            )
                for sid, driver in to_quit:
                    try:
                        await driver.delete_session()
                        self._logger.info(
                            "Idle-cleanup quit session %s (idle > %.0fs)",
                            sid, timeout,
                        )
                    except Exception:
                        self._logger.exception(
                            "Failed to quit idle driver %s", sid
                        )
                for key, client, slot in to_quit_routed:
                    self._logger.info(
                        "Idle-cleanup quit routed session %s (idle > %.0fs)",
                        key, timeout,
                    )
                    await self._quit_routed_session(
                        key, client, slot, "idle-cleanup"
                    )
            except asyncio.CancelledError:
                break
            except Exception:
                self._logger.exception("Idle cleanup loop error")

    async def _create_driver(
        self,
        platform: int,
        capabilities: Optional[dict] = None,
        device_profile: Optional[dict] = None,
        slot_index: Optional[int] = None,
    ) -> AppiumRestClient:
        """Build capabilities and create an async Appium REST session.

        caps 组装为设计文档 §5.2 的四层 merge（每键独立，高者胜）：
          第 1 层 现组装（下方逐行保留，diff=0 基线）；
          第 2 层 device_profile 的 udid 族 + app 包（覆盖 :210 硬编码）+
                  appium:options 槽位端口（systemPort=8200+slot / wdaPort=8300+slot，
                  仅 device_profile 路径注入）；
          第 3 层 extra_capabilities（Role 自由覆盖，appium:options 一层嵌套合并）；
          第 4 层 调用方 capabilities（case/步级 intent，整体最高）。
        server 覆盖序：device_profile.server_url > env APPIUM_SERVER_URL > 默认。

        Retries up to 3 times on ``AppiumRestError`` with exponential backoff
        (base=2s, doubling per retry, ±0.5s jitter) to absorb device cold-start
        and Appium server warm-up flakes. Non-``AppiumRestError`` exceptions
        propagate immediately so programming bugs (``ValueError`` / ``TypeError``
        etc.) are not masked by the retry loop.
        """
        apps_dir = os.getenv("APPIUM_APPS_DIR", ".")
        server_url = (
            (device_profile or {}).get("server_url")
            or os.getenv("APPIUM_SERVER_URL", "http://localhost:4723")
        )

        caps = {"platformName": "Android" if platform == 1 else "iOS"}
        # Appium 默认 60s 无命令即删会话，而池按 APPIUM_IDLE_TIMEOUT 保留 → 对齐，
        # 否则跨 run 复用到服务端已删除的会话（invalid session id）。
        caps["newCommandTimeout"] = int(_idle_timeout_seconds())
        if platform == 1:
            caps["automationName"] = "uiautomator2"
            default_apk = os.path.join(apps_dir, "android-debug.apk")
            if os.path.isfile(default_apk):
                caps["app"] = default_apk
        else:
            caps["automationName"] = "XCUITest"
            try:
                caps["wdaPort"] = int(os.getenv("IOS_WDA_PORT", "8100"))
            except ValueError:
                pass
            # 默认不自动 dismiss iOS 系统 alert，保留显式控制权给
            # AppAdapter.handle_alert / pre_step_hook 的 accept_alert /
            # dismiss_alert 字段。Capabilities 协议接受 JSON bool。
            caps["autoDismissAlerts"] = False

        if device_profile:
            # —— 第 2 层：Role 注入 ——
            if device_profile.get("udid"):
                caps["udid"] = device_profile["udid"]
            if device_profile.get("device_name"):
                caps["deviceName"] = device_profile["device_name"]
            if device_profile.get("platform_version"):
                caps["platformVersion"] = device_profile["platform_version"]
            app_package = str(device_profile.get("app_package") or "").strip()
            if app_package and platform == 1 and _is_android_package(app_package):
                # Installed app: launch by package (UiAutomator2 resolves the
                # launcher activity itself) and keep app data so a signed-in
                # account survives across sessions. extra_capabilities below
                # may still override appActivity / noReset.
                caps.pop("app", None)
                caps["appPackage"] = app_package
                caps["noReset"] = True
            elif app_package:
                caps["app"] = app_package
            # appium:options 嵌套（W3C 规范形态，Appium 2.x 权威入口）+ 槽位端口。
            caps["appium:options"] = {
                k: caps[k]
                for k in ("udid", "deviceName", "platformVersion")
                if k in caps
            }
            if platform == 1:
                caps["appium:options"]["systemPort"] = 8200 + slot_index
            else:
                caps["appium:options"]["wdaPort"] = 8300 + slot_index
                # 兼容上方既有无前缀 wdaPort：注入槽位值同步覆盖顶层键。
                caps["wdaPort"] = 8300 + slot_index
            # —— 第 3 层：Role 自由覆盖 ——
            extra = device_profile.get("extra_capabilities")
            if isinstance(extra, dict):
                caps = _merge_caps(caps, extra)

        # —— 第 4 层：case/步级（原样最高层）——
        if capabilities:
            caps.update(capabilities)

        max_attempts = 4  # initial try + 3 retries
        self._logger.info("Creating Appium REST session: platform=%s", platform)
        for attempt in range(max_attempts):
            try:
                client = await AppiumRestClient.create_session(server_url, caps)
                self._logger.info("Appium session created: %s", client.session_id)
                return client
            except AppiumRestError as e:
                if attempt == max_attempts - 1:
                    self._logger.error(
                        "Appium session create failed after %d attempts: %s",
                        max_attempts, e,
                    )
                    raise
                backoff = (2 ** (attempt + 1)) + random.uniform(-0.5, 0.5)
                self._logger.warning(
                    "Appium session create attempt %d failed: %s, retrying in %.1fs",
                    attempt + 1, e, backoff,
                )
                await asyncio.sleep(backoff)
        # Unreachable: the loop returns on success or raises on the final attempt.
        raise RuntimeError("unreachable")  # pragma: no cover


# Module-level singleton (mirrors PlaywrightManager's singleton usage pattern).
appium_manager = AppiumManager()


async def get_appium_manager() -> AppiumManager:
    """Lazy singleton accessor — calls ``start()`` exactly once.

    Uses double-checked locking so concurrent first-callers do not race into
    multiple ``start()`` invocations.
    """
    if AppiumManager._started:
        return appium_manager
    if AppiumManager._start_lock is None:
        AppiumManager._start_lock = asyncio.Lock()
    async with AppiumManager._start_lock:
        if AppiumManager._started:
            return appium_manager
        await appium_manager.start()
        AppiumManager._started = True
    return appium_manager
