"""Appium connectivity precheck — Stage 7.5 app-platform branch.

Spec ``adapt-appium-to-harness`` Task 6 (design doc: 决策 4 + G6). The Web
precheck (``runtime_executability_precheck.py``) launches a real browser and
executes the first N steps of each case; the app platform has no browser, so
app cases get a CONNECTIVITY precheck instead. Connectivity is an
ENVIRONMENT-level property, not a per-case one, so the check runs once per
batch and every app case receives the same verdict:

  1. MANDATORY — server probe: ``GET /status`` against the resolved Appium
     server. Unreachable → every case ``precheck_result="skipped"``
     (environment issue, non-blocking — mirrors the Web precheck's
     browser-crash → "skipped" semantics; NOT RunStatus=Blocked).
  2. OPTIONAL — session smoke: one ``POST /session`` → ``DELETE /session``
     round-trip verifying the capabilities actually create a session.
     Opt-in via env ``APPIUM_PRECHECK_SESSION_SMOKE=1`` (or
     ``session_smoke=True``). Default OFF — on a real device session
     creation has side effects (app launch). Session creation failure →
     every case ``precheck_result="failed"`` → case_importer stamps
     ``RunStatus=Blocked`` (same Web-side rule, keyed by case_name).
  3. Both OK → every case ``precheck_result="passed"``.

No-device support: the precheck never cares whether the server is real or
fake — point ``FAKE_APPIUM_URL`` at
``tests/appium_server/fake_appium_server.FakeAppiumServer`` (or any W3C
stub) and it runs unchanged. Server URL resolution order (same as
``appium_census.resolve_appium_server_url``): explicit ``server_url`` >
``FAKE_APPIUM_URL`` > ``APPIUM_SERVER_URL`` > ``http://127.0.0.1:4723``.

Artifact: verdicts land in the SAME ``precheck_results.json`` as the Web
precheck (``notes/<project>/harness/``), isomorphic payload
(project/generated_at/depth/verify_template_fingerprint/total/summary/
results) with per-entry app-branch markers:

  - ``execution_engine: "appium"`` — engine marker (Web entries have none)
  - ``precheck_kind: "appium_connectivity"`` — a connectivity check, not a
    step-by-step browser run (Web entries are implicit ``"browser_steps"``)
  - ``verify_template_fingerprint: "appium_no_template"`` — constant, so
    the ``--from-stage`` P-Fix-PrecheckSameSource comparison stays
    well-defined (app cases have no Playwright verify template)
  - ``server_url`` / ``session_smoke`` — diagnostics

case_importer needs NO changes: it reads ``precheck_result`` /
``precheck_failed_step`` / ``precheck_failed_reason`` by case_name and
stamps ``RunStatus=Blocked`` for ``"failed"`` verdicts — app entries use
the exact same field names.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)

DEFAULT_APPIUM_SERVER_URL = "http://127.0.0.1:4723"
#: HTTP timeout for the /status probe and the session smoke round-trip.
PROBE_TIMEOUT_SEC = 10.0
#: Constant fingerprint for app cases (no Playwright verify template —
#: design doc 决策 4, keeps P-Fix-PrecheckSameSource comparisons stable).
APPIUM_NO_TEMPLATE_FINGERPRINT = "appium_no_template"
#: Env switch for the optional session smoke (design doc risk table: real
#: devices have side effects → opt-in only).
SESSION_SMOKE_ENV = "APPIUM_PRECHECK_SESSION_SMOKE"
#: Top-level depth value for app batches (connectivity precheck has no
#: per-case step depth — Web uses PRECHECK_DEPTH=4).
APPIUM_PRECHECK_DEPTH = 0

_TRUTHY = ("1", "true", "yes", "on")


def resolve_appium_server_url() -> str:
    """Resolve the Appium server URL: FAKE_APPIUM_URL > APPIUM_SERVER_URL > default.

    Same order as ``appium_census.resolve_appium_server_url`` (kept local so
    this module stays free of the census/playwright import chain). FAKE wins
    so no-device fake-server mode is reachable even when a real
    APPIUM_SERVER_URL is also configured.
    """
    return (
        os.environ.get("FAKE_APPIUM_URL", "").strip()
        or os.environ.get("APPIUM_SERVER_URL", "").strip()
        or DEFAULT_APPIUM_SERVER_URL
    )


def session_smoke_enabled() -> bool:
    """Read the APPIUM_PRECHECK_SESSION_SMOKE env switch (default OFF)."""
    return os.environ.get(SESSION_SMOKE_ENV, "").strip().lower() in _TRUTHY


def _case_role(case: Dict[str, Any]) -> str:
    """Extract a case's RoleId（与 ``stage_contracts._case_role`` 同键序）。

    ``case["role"]`` / ``case["RoleId"]`` / ``case["role_id"]``，trim 后精确
    匹配（与 LoginMutex 分组同语义，不归一大小写 — 设计文档 §10.1 Q1）。
    """
    for key in ("role", "RoleId", "role_id"):
        val = case.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def load_device_configs_from_db(role_ids: List[str]) -> Dict[str, Dict[str, Any]]:
    """TestCaseDeviceConfig 只读直查（设计文档 §8.1 — DB 直查而非经 C# API）。

    pymssql 优先 / pyodbc 兜底，连接与 conn-str 解析复用
    ``case_importer._get_connection``（不碰 HARNESS_DB_CONN_STR 既有解析）。
    任何失败（连接串未配置 / DB 不可达 / 表未建）→ 返回 ``{}``：全部 case
    走"无配置"缺省链口径，precheck 非阻塞语义不变。

    Returns:
        ``{role_id: {appium_server_url, device_udid, device_name,
        platform_version}}`` — 仅 IsActive=1 且未软删的行。
    """
    if not role_ids:
        return {}
    try:
        from semantic_harness._90_pipeline.case_importer import (
            DEFAULT_CONN_STR,
            _execute,
            _get_connection,
        )
    except ImportError as exc:
        logger.warning(
            "[AppiumPrecheck] case_importer unavailable (%s) — device "
            "routing check skipped", exc,
        )
        return {}
    if not DEFAULT_CONN_STR:
        logger.info(
            "[AppiumPrecheck] HARNESS_DB_CONN_STR empty — device routing "
            "check skipped"
        )
        return {}
    placeholders = ", ".join(["%s"] * len(role_ids))
    sql = (
        "SELECT RoleId, AppiumServerUrl, DeviceUdid, DeviceName, "
        "PlatformVersion FROM dbo.TestCaseDeviceConfig "
        f"WHERE IsActive = 1 AND BaseIsDelete = 0 AND RoleId IN ({placeholders})"
    )
    try:
        conn = _get_connection(DEFAULT_CONN_STR)
    except Exception as exc:  # noqa: BLE001 — DB 不可达 → 无配置口径
        logger.warning(
            "[AppiumPrecheck] DB connect failed (%s) — device routing "
            "check skipped", exc,
        )
        return {}
    configs: Dict[str, Dict[str, Any]] = {}
    try:
        cursor = conn.cursor()
        _execute(cursor, sql, tuple(role_ids), conn)
        for row in cursor.fetchall():
            role_id = str(row[0] or "").strip()
            if role_id:
                configs[role_id] = {
                    "appium_server_url": str(row[1] or "").strip(),
                    "device_udid": str(row[2] or "").strip(),
                    "device_name": str(row[3] or "").strip(),
                    "platform_version": str(row[4] or "").strip(),
                }
    except Exception as exc:  # noqa: BLE001 — 查询失败（如表未建）→ 无配置口径
        logger.warning(
            "[AppiumPrecheck] TestCaseDeviceConfig query failed (%s) — "
            "device routing check skipped", exc,
        )
        return {}
    finally:
        try:
            conn.close()
        except Exception:  # noqa: BLE001 — close best-effort
            pass
    return configs


def _default_capabilities(platform_num: int) -> Dict[str, Any]:
    """Default W3C capabilities, mirroring appium_manager._create_driver.

    platform_num: 1 = Android (uiautomator2 — lowercase per hard constraint),
    2 = iOS (XCUITest). Fake-server mode ignores capabilities entirely.
    """
    if platform_num == 2:
        return {"platformName": "iOS", "automationName": "XCUITest"}
    return {"platformName": "Android", "automationName": "uiautomator2"}


def make_appium_precheck_result(
    case: Dict[str, Any],
    verdict: str,
    reason: str = "",
    *,
    server_url: str = "",
    smoke: bool = False,
    role_id: Optional[str] = None,
    routed_server_url: Optional[str] = None,
    routed_udid: Optional[str] = None,
    udid_busy: Optional[bool] = None,
) -> Dict[str, Any]:
    """Build one result entry, isomorphic with the Web precheck's builders
    (``RuntimeExecutabilityPrecheck._make_{passed,failed,skipped}_result``)
    plus the app-branch markers. Field names consumed by case_importer
    (``precheck_result`` / ``precheck_failed_step`` / ``precheck_failed_reason``)
    match exactly, so the RunStatus=Blocked rule applies unchanged.

    路由诊断字段（设计文档 §8.2）：``role_id`` / ``routed_server_url`` /
    ``routed_udid`` / ``udid_busy`` 仅在 routed 组附加（默认组不出现这些键，
    无配置批输出与现状逐字节同构）；case_importer 按名取值，不认识的新字段
    自然忽略。
    """
    entry = {
        "case_name": case.get("case_name", "<unknown>"),
        "scenario_id": case.get("scenario_id", ""),
        "page_name": case.get("page_name", ""),
        "precheck_result": verdict,
        "precheck_failed_step": None,  # connectivity check has no step notion
        "precheck_failed_reason": reason or None,
        "side_effects": [],
        "steps_executed": 0,
        # ── app-branch markers (documented differences vs Web entries) ──
        "execution_engine": "appium",
        "precheck_kind": "appium_connectivity",
        "verify_template_fingerprint": APPIUM_NO_TEMPLATE_FINGERPRINT,
        "server_url": server_url,
        "session_smoke": smoke,
    }
    if role_id is not None:
        entry["role_id"] = role_id
    if routed_server_url is not None:
        entry["routed_server_url"] = routed_server_url
    if routed_udid is not None:
        entry["routed_udid"] = routed_udid
    if udid_busy is not None:
        entry["udid_busy"] = udid_busy
    return entry


class AppiumConnectivityPrecheck:
    """Connectivity precheck for app cases (design doc 决策 4 / G6).

    One batch-level verdict (server probe → optional session smoke) fanned
    out to every case. Concurrency is 1 by construction — session creation
    is inherently serial and there is no browser-pool concept.
    """

    def __init__(
        self,
        *,
        project: str = "",
        output_dir: Optional[Path] = None,
        server_url: str = "",
        platform_num: int = 1,
        capabilities: Optional[Dict[str, Any]] = None,
        session_smoke: Optional[bool] = None,
        timeout: float = PROBE_TIMEOUT_SEC,
        device_config_loader: Optional[Callable[[List[str]], Dict[str, Dict[str, Any]]]] = None,
    ) -> None:
        self.project = project
        self.output_dir = Path(output_dir) if output_dir else None
        self.server_url = (server_url or "").strip()
        self.platform_num = platform_num
        self.capabilities = dict(capabilities or {})
        # None → follow the env switch; explicit True/False overrides it.
        self.session_smoke = (
            session_smoke_enabled() if session_smoke is None else bool(session_smoke)
        )
        self.timeout = timeout
        # P-Role-DeviceRoute（设计文档 §8.1）：Role→设备路由配置 loader（依赖
        # 注入，纯函数核心可测）。流水线侧传 ``load_device_configs_from_db``；
        # None / loader 失败 → 全部 case 走"无配置"缺省链口径（现状行为）。
        self.device_config_loader = device_config_loader

    # ── Public API ──────────────────────────────────────────────────────

    async def run(self, cases: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Run the connectivity precheck; return one result entry per case.

        P-Role-DeviceRoute（设计文档 §8.2）：cases 按 RoleId 分组 — 命中
        device_config_loader 配置的 Role 独立成组（探测配置的 server/udid），
        其余归入 default 组沿用批级单 server 口径。verdict 闭集与既有口径
        （passed/failed/skipped）不变；无配置批输出与现状逐字节同构。
        """
        if not cases:
            logger.info("[AppiumPrecheck] 0 cases — nothing to precheck")
            return []

        configs = self._load_device_configs(cases)
        default_cases: List[Dict[str, Any]] = []
        routed_groups: Dict[str, tuple] = {}  # role_id → (config, group_cases)
        for case in cases:
            role_id = _case_role(case)
            config = configs.get(role_id) if role_id else None
            if config:
                routed_groups.setdefault(role_id, (config, []))[1].append(case)
            else:
                default_cases.append(case)

        results: List[Dict[str, Any]] = []
        if default_cases:
            resolved = self.server_url or resolve_appium_server_url()
            logger.info(
                "[AppiumPrecheck] %d case(s) — server=%s session_smoke=%s",
                len(default_cases), resolved, self.session_smoke,
            )
            results.extend(await self._run_default_group(default_cases, resolved))
        for role_id, (config, group_cases) in routed_groups.items():
            results.extend(
                await self._run_routed_group(role_id, config, group_cases)
            )
        return results

    # ── Group runners ───────────────────────────────────────────────────

    async def _run_default_group(
        self, cases: List[Dict[str, Any]], resolved: str,
    ) -> List[Dict[str, Any]]:
        """无配置缺省链：批级单 server 探测 + 可选 smoke，verdict 扇出（既有口径）。"""
        ok, detail = await self._probe_status(resolved)
        if not ok:
            # Environment issue, non-blocking — same semantics as the Web
            # precheck's browser-crash → "skipped" (NOT RunStatus=Blocked).
            logger.error(
                "[AppiumPrecheck] server unreachable at %s (%s) — %d case(s) "
                "marked skipped (set FAKE_APPIUM_URL for no-device runs)",
                resolved, detail, len(cases),
            )
            return [
                make_appium_precheck_result(
                    c, "skipped", f"appium_server_unreachable: {detail}",
                    server_url=resolved, smoke=self.session_smoke,
                )
                for c in cases
            ]

        if self.session_smoke:
            smoke_ok, smoke_detail = await self._session_smoke(resolved)
            if not smoke_ok:
                # Capabilities cannot create a session → hard precheck
                # failure: case_importer stamps RunStatus=Blocked (6).
                logger.error(
                    "[AppiumPrecheck] session smoke failed at %s (%s) — %d "
                    "case(s) marked failed (RunStatus=Blocked at import)",
                    resolved, smoke_detail, len(cases),
                )
                return [
                    make_appium_precheck_result(
                        c, "failed", f"session_create_failed: {smoke_detail}",
                        server_url=resolved, smoke=True,
                    )
                    for c in cases
                ]
            logger.info("[AppiumPrecheck] session smoke OK (create→delete)")

        logger.info(
            "[AppiumPrecheck] OK — %d case(s) passed (connectivity)",
            len(cases),
        )
        return [
            make_appium_precheck_result(
                c, "passed", "", server_url=resolved, smoke=self.session_smoke,
            )
            for c in cases
        ]

    async def _run_routed_group(
        self, role_id: str, config: Dict[str, Any],
        group_cases: List[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        """Routed 组：探测配置 server（/status）+ udid 占用（/sessions）。

        verdict 口径（§8.2）：server 不可达 → skipped（environment_unavailable，
        非阻塞）；udid 被占用 → passed + udid_busy 标注（警告不阻塞 — 同键
        串行队列 §7.1 已兜底）；其余 → passed。
        """
        routed_server = (
            str(config.get("appium_server_url") or "").strip()
            or resolve_appium_server_url()
        )
        routed_udid = str(config.get("device_udid") or "").strip() or "auto"
        diagnostics = dict(
            role_id=role_id, routed_server_url=routed_server,
            routed_udid=routed_udid,
        )
        logger.info(
            "[AppiumPrecheck] routed role=%r — server=%s udid=%s (%d case(s))",
            role_id, routed_server, routed_udid, len(group_cases),
        )

        ok, detail = await self._probe_status(routed_server)
        if not ok:
            logger.error(
                "[AppiumPrecheck] routed server unreachable at %s (%s) — "
                "role=%r %d case(s) marked skipped (non-blocking)",
                routed_server, detail, role_id, len(group_cases),
            )
            return [
                make_appium_precheck_result(
                    c, "skipped", f"environment_unavailable: {detail}",
                    server_url=routed_server, smoke=self.session_smoke,
                    **diagnostics,
                )
                for c in group_cases
            ]

        udid_busy = await self._probe_udid_busy(routed_server, routed_udid)
        if udid_busy:
            logger.warning(
                "[AppiumPrecheck] routed udid %r busy at %s (role=%r) — "
                "passed with udid_busy (per-key serial queue guards execution)",
                routed_udid, routed_server, role_id,
            )
        diagnostics["udid_busy"] = True if udid_busy else None

        if self.session_smoke:
            # 组内 caps（含 udid 族，不含 app 包 — smoke 不应启动 Role 的 app）。
            smoke_caps: Dict[str, Any] = {}
            if routed_udid != "auto":
                smoke_caps["udid"] = routed_udid
            if config.get("device_name"):
                smoke_caps["deviceName"] = config["device_name"]
            if config.get("platform_version"):
                smoke_caps["platformVersion"] = config["platform_version"]
            smoke_ok, smoke_detail = await self._session_smoke(
                routed_server, caps_override=smoke_caps,
            )
            if not smoke_ok:
                logger.error(
                    "[AppiumPrecheck] routed session smoke failed at %s (%s) "
                    "— role=%r %d case(s) marked failed (RunStatus=Blocked "
                    "at import)",
                    routed_server, smoke_detail, role_id, len(group_cases),
                )
                return [
                    make_appium_precheck_result(
                        c, "failed", f"session_create_failed: {smoke_detail}",
                        server_url=routed_server, smoke=True,
                        **diagnostics,
                    )
                    for c in group_cases
                ]
            logger.info("[AppiumPrecheck] routed session smoke OK (create→delete)")

        logger.info(
            "[AppiumPrecheck] routed OK — role=%r %d case(s) passed "
            "(connectivity)",
            role_id, len(group_cases),
        )
        return [
            make_appium_precheck_result(
                c, "passed", "", server_url=routed_server,
                smoke=self.session_smoke, **diagnostics,
            )
            for c in group_cases
        ]

    def _load_device_configs(
        self, cases: List[Dict[str, Any]],
    ) -> Dict[str, Dict[str, Any]]:
        """Resolve Role → device config via the injected loader（§8.1 依赖注入）。

        loader 缺省 None / 返回非 dict / 抛异常 → ``{}``（全部走"无配置"口径）。
        """
        if self.device_config_loader is None:
            return {}
        role_ids = sorted({r for r in (_case_role(c) for c in cases) if r})
        if not role_ids:
            return {}
        try:
            loaded = self.device_config_loader(role_ids)
        except Exception as exc:  # noqa: BLE001 — loader 失败降级为无配置
            logger.warning(
                "[AppiumPrecheck] device_config_loader failed (%s) — all "
                "case(s) fall back to the default chain", exc,
            )
            return {}
        if not isinstance(loaded, dict):
            logger.warning(
                "[AppiumPrecheck] device_config_loader returned %s — "
                "expected dict; treating as no-config",
                type(loaded).__name__,
            )
            return {}
        return {
            str(k): v for k, v in loaded.items() if isinstance(v, dict)
        }

    # ── Probes ──────────────────────────────────────────────────────────

    async def _probe_status(self, server_url: str) -> tuple:
        """GET /status → (ok, detail). Minimal HTTP probe — any 200 counts
        as alive; the precheck does not interpret the payload (fake or real
        server, both fine)."""
        import httpx

        url = f"{server_url.rstrip('/')}/status"
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as http:
                resp = await http.get(url)
        except Exception as exc:  # noqa: BLE001 — connect/timeout/whatever → unreachable
            return False, f"{type(exc).__name__}: {exc}"
        if resp.status_code == 200:
            return True, ""
        return False, f"HTTP {resp.status_code}: {resp.text[:200]}"

    async def _probe_udid_busy(self, server_url: str, udid: str) -> bool:
        """GET /sessions → 目标 udid 是否已被活动 session 占用（§8.2b）。

        /sessions 是"占用"探测而非严格"在线"探测（adb 级在线核验为开放问题
        §10.2 Q2）。端点不可用（404/非 200/解析失败 — fake 或旧版 server）
        → 视为不占用（警告不阻塞）；udid="auto"（配置缺 udid，server 自选）
        无从比对 → 直接 False。
        """
        if udid == "auto":
            return False
        import httpx

        url = f"{server_url.rstrip('/')}/sessions"
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as http:
                resp = await http.get(url)
        except Exception as exc:  # noqa: BLE001 — connect/timeout → 不阻塞
            logger.warning(
                "[AppiumPrecheck] /sessions probe failed at %s: %s",
                server_url, exc,
            )
            return False
        if resp.status_code != 200:
            logger.warning(
                "[AppiumPrecheck] /sessions probe HTTP %s at %s — "
                "treating as not busy", resp.status_code, server_url,
            )
            return False
        try:
            payload = resp.json()
        except ValueError:
            return False
        sessions = payload.get("value", []) if isinstance(payload, dict) else []
        for session in sessions if isinstance(sessions, list) else []:
            caps = (
                session.get("capabilities", {})
                if isinstance(session, dict) else {}
            )
            caps = caps or {}
            session_udid = caps.get("udid") or caps.get("appium:udid") or ""
            if str(session_udid).strip() == udid:
                return True
        return False

    async def _session_smoke(
        self, server_url: str, caps_override: Optional[Dict[str, Any]] = None,
    ) -> tuple:
        """POST /session → DELETE /session once, verifying the capabilities
        actually create a session. Uses AppiumRestClient (the execution
        chain's own client — same payload shape the executor will send).
        A failed DELETE does not fail the smoke: create success already
        proves the capabilities work.

        ``caps_override``：routed 组传入组内 caps（含 udid 族，§8.2）— 优先级
        高于构造器 self.capabilities；缺省 None 时行为与现状一致。"""
        try:
            from appium_server.appium_rest_client import AppiumRestClient
        except ImportError:
            import sys

            src_root = Path(__file__).resolve().parents[3] / "src"
            if str(src_root) not in sys.path:
                sys.path.insert(0, str(src_root))
            from appium_server.appium_rest_client import AppiumRestClient

        caps = {
            **_default_capabilities(self.platform_num),
            **self.capabilities,
            **(caps_override or {}),
        }
        try:
            client = await AppiumRestClient.create_session(
                server_url, caps, timeout=self.timeout,
            )
        except Exception as exc:  # noqa: BLE001 — AppiumRestError / connect errors
            return False, f"{type(exc).__name__}: {exc}"
        try:
            await client.delete_session()
        except Exception as exc:  # noqa: BLE001 — cleanup best-effort
            logger.warning("[AppiumPrecheck] delete_session failed: %s", exc)
        return True, ""

    # ── Output ──────────────────────────────────────────────────────────

    def write_results(self, results: List[Dict[str, Any]]) -> Optional[Path]:
        """Write precheck_results.json (isomorphic payload + app markers).

        Used directly for pure-app batches (no Web runner file to fold
        into); mixed batches go through ``fold_appium_results`` so the Web
        writer's top-level metadata is preserved.
        """
        if self.output_dir is None:
            logger.warning("[AppiumPrecheck] no output_dir — results not written")
            return None
        path = self.output_dir / "precheck_results.json"
        payload = _appium_payload(results, project=self.project)
        path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False, default=str),
            encoding="utf-8",
        )
        logger.info("[AppiumPrecheck] wrote %s (%d cases)", path, len(results))
        return path


def _appium_payload(results: List[Dict[str, Any]], *, project: str) -> Dict[str, Any]:
    """precheck_results.json payload for app batches — same top-level keys
    as the Web writer, plus ``execution_engine: "appium"``, with the
    constant ``appium_no_template`` fingerprint (design doc 决策 4)."""
    summary = {"not_run": 0, "passed": 0, "failed": 0, "skipped": 0}
    for r in results:
        status = r.get("precheck_result", "not_run")
        summary[status if status in summary else "not_run"] += 1
    return {
        "project": project,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "depth": APPIUM_PRECHECK_DEPTH,
        "verify_template_fingerprint": APPIUM_NO_TEMPLATE_FINGERPRINT,
        "total": len(results),
        "summary": summary,
        "results": results,
        "execution_engine": "appium",
    }


def write_appium_precheck_results(
    results: List[Dict[str, Any]],
    *,
    project: str,
    output_dir: Path,
) -> Path:
    """Module-level writer for pure-app batches (stage helper)."""
    return AppiumConnectivityPrecheck(
        project=project, output_dir=output_dir,
    ).write_results(results)


def fold_appium_results(
    precheck_path: Path,
    app_results: List[Dict[str, Any]],
    *,
    project: str,
) -> Optional[Path]:
    """Fold app-branch verdicts into the shared precheck_results.json.

    Two modes:
      - Existing file with at least one (Web) entry → merge via
        ``merge_precheck_results`` (append app entries by case_name,
        recompute total/summary, keep the Web writer's top-level
        metadata — mixed batches keep the Web fingerprint at top level;
        each app entry carries its own ``appium_no_template`` marker).
      - Missing/empty/unreadable file (pure-app batch: the Web runner
        wrote an empty file, or never ran) → write the full app payload
        (``execution_engine: "appium"`` at top level).

    Returns the written path, or None on failure (non-fatal — the caller's
    in-memory results are unaffected).
    """
    precheck_path = Path(precheck_path)
    doc: Optional[Dict[str, Any]] = None
    if precheck_path.exists():
        try:
            loaded = json.loads(precheck_path.read_text(encoding="utf-8"))
            if (
                isinstance(loaded, dict)
                and isinstance(loaded.get("results"), list)
                and loaded["results"]
            ):
                doc = loaded
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning(
                "[AppiumPrecheck] could not read %s (%s) — rewriting as "
                "app-only results", precheck_path, exc,
            )

    try:
        if doc is not None:
            from semantic_harness._90_pipeline.precheck_failed_only import (
                merge_precheck_results,
            )

            merged = merge_precheck_results(doc, app_results)
            precheck_path.write_text(
                json.dumps(merged, indent=2, ensure_ascii=False, default=str),
                encoding="utf-8",
            )
        else:
            write_appium_precheck_results(
                app_results, project=project,
                output_dir=precheck_path.parent,
            )
        logger.info(
            "[AppiumPrecheck] folded %d app verdict(s) into %s",
            len(app_results), precheck_path,
        )
        return precheck_path
    except Exception as exc:  # noqa: BLE001 — non-fatal (Web behavior unchanged)
        logger.error(
            "[AppiumPrecheck] failed to fold results into %s: %s",
            precheck_path, exc,
        )
        return None


def run_appium_connectivity_precheck(
    cases: List[Dict[str, Any]],
    *,
    project: str = "",
    output_dir: Optional[Path] = None,
    **kwargs: Any,
) -> List[Dict[str, Any]]:
    """Sync wrapper for the stage runner (pipeline is sync at top level).

    Crashes are contained here: any unexpected exception marks every app
    case ``skipped`` (non-blocking) instead of failing the stage.
    """
    precheck = AppiumConnectivityPrecheck(
        project=project, output_dir=output_dir, **kwargs,
    )
    try:
        return asyncio.run(precheck.run(cases))
    except Exception as exc:  # noqa: BLE001 — precheck is non-blocking by contract
        logger.error(
            "[AppiumPrecheck] crashed: %s — %d case(s) marked skipped",
            exc, len(cases),
        )
        return [
            make_appium_precheck_result(
                c, "skipped", f"appium_precheck_crashed: {exc}",
            )
            for c in cases
        ]
