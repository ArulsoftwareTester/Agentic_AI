"""
SessionPool 单元测试 - 验证 session 复用、Tab 管理、生命周期、并发安全
不依赖实际 Playwright 浏览器，仅测试数据结构和逻辑

NOTE: These tests target the legacy _make_session_key-based session pool.
The architecture has been refactored to use runGuid as the direct session key
(One-Case-One-Browser). The entire module is skipped to avoid false failures.
"""
import pytest

pytestmark = pytest.mark.skip(reason="Legacy session pool tests — architecture now uses runGuid as session key (One-Case-One-Browser)")

import sys
import os
import hashlib
import json
import base64
import asyncio
import time
import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from asyncio import Lock

# 添加项目路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src', 'playwright_server'))

# Mock AppConfig
class AppConfig:
    EXECUTABLE_PATH = ""
    HEADLESS = True
    BROWSER_CONFIG = {}
    DOWNLOAD_DIR = "./downloads"
    VIDEO_DIR = "./videos"

import src.playwright_server.playwright_manager as pm
pm.AppConfig = AppConfig
from src.playwright_server.playwright_manager import (
    AsyncPlaywrightController, SessionEntry
)


class TestSessionEntry:
    """SessionEntry 数据结构"""

    def test_defaults(self):
        s = SessionEntry()
        assert s.ref_count == 0
        assert s.pages == {}
        assert s.videos == {}
        assert s.browser is None
        assert s.context is None

    def test_with_args(self):
        mock_browser = MagicMock()
        mock_context = MagicMock()
        s = SessionEntry(browser=mock_browser, context=mock_context)
        s.ref_count = 3
        s.pages["run-001"] = MagicMock()
        s.videos["run-001"] = ["/tmp/v1.webm"]
        assert s.browser is mock_browser
        assert s.context is mock_context
        assert s.ref_count == 3
        assert len(s.pages) == 1
        assert len(s.videos["run-001"]) == 1


class TestSessionKey:
    """session_key 生成"""

    def test_same_config_same_key(self):
        config = {"url": "https://test.com", "name": "user1", "password": "pass1", "extensionSecret": "s1", "environmentId": 1, "projectId": 100}
        config_b64 = base64.b64encode(json.dumps(config).encode()).decode()
        ctrl = AsyncPlaywrightController()
        k1 = ctrl._make_session_key(config_b64)
        k2 = ctrl._make_session_key(config_b64)
        assert k1 == k2
        assert len(k1) == 16

    def test_different_url_different_key(self):
        c1 = {"url": "https://site-a.com", "name": "admin", "password": "pass", "extensionSecret": "s1", "environmentId": 1, "projectId": 100}
        c2 = {"url": "https://site-b.com", "name": "admin", "password": "pass", "extensionSecret": "s1", "environmentId": 1, "projectId": 100}
        ctrl = AsyncPlaywrightController()
        k1 = ctrl._make_session_key(base64.b64encode(json.dumps(c1).encode()).decode())
        k2 = ctrl._make_session_key(base64.b64encode(json.dumps(c2).encode()).decode())
        assert k1 != k2  # 不同 URL → 不同 session_key

    def test_different_user_different_key(self):
        c1 = {"url": "https://test.com", "name": "user1", "password": "p1", "extensionSecret": "s1", "environmentId": 1, "projectId": 100}
        c2 = {"url": "https://test.com", "name": "user2", "password": "p1", "extensionSecret": "s1", "environmentId": 1, "projectId": 100}
        ctrl = AsyncPlaywrightController()
        k1 = ctrl._make_session_key(base64.b64encode(json.dumps(c1).encode()).decode())
        k2 = ctrl._make_session_key(base64.b64encode(json.dumps(c2).encode()).decode())
        assert k1 != k2

    def test_different_env_different_key(self):
        c1 = {"url": "https://test.com", "name": "user1", "password": "p1", "extensionSecret": "s1", "environmentId": 1, "projectId": 100}
        c2 = {"url": "https://test.com", "name": "user1", "password": "p1", "extensionSecret": "s1", "environmentId": 2, "projectId": 100}
        ctrl = AsyncPlaywrightController()
        k1 = ctrl._make_session_key(base64.b64encode(json.dumps(c1).encode()).decode())
        k2 = ctrl._make_session_key(base64.b64encode(json.dumps(c2).encode()).decode())
        assert k1 != k2

    def test_different_project_different_key(self):
        """同一 URL + 同一凭证 + 不同 projectId → 不同 session_key"""
        c1 = {"url": "https://test.com", "name": "admin", "password": "pass", "extensionSecret": "s1", "environmentId": 1, "projectId": 100}
        c2 = {"url": "https://test.com", "name": "admin", "password": "pass", "extensionSecret": "s1", "environmentId": 1, "projectId": 200}
        ctrl = AsyncPlaywrightController()
        k1 = ctrl._make_session_key(base64.b64encode(json.dumps(c1).encode()).decode())
        k2 = ctrl._make_session_key(base64.b64encode(json.dumps(c2).encode()).decode())
        assert k1 != k2

    def test_same_admin_diff_website_diff_key(self):
        """用户场景：两个不同网站使用相同 admin 凭证 → session_key 不同"""
        c1 = {"url": "https://oneforma.com", "name": "admin", "password": "admin123", "extensionSecret": "s1", "environmentId": 1, "projectId": 100}
        c2 = {"url": "https://flow.microsoft.com", "name": "admin", "password": "admin123", "extensionSecret": "s1", "environmentId": 1, "projectId": 200}
        ctrl = AsyncPlaywrightController()
        k1 = ctrl._make_session_key(base64.b64encode(json.dumps(c1).encode()).decode())
        k2 = ctrl._make_session_key(base64.b64encode(json.dumps(c2).encode()).decode())
        assert k1 != k2  # url 不同 → session_key 不同 → 隔离


class TestSessionLocks:
    """锁机制"""

    def test_same_key_same_lock(self):
        ctrl = AsyncPlaywrightController()
        l1 = ctrl._get_session_lock("key-a")
        l2 = ctrl._get_session_lock("key-a")
        assert l1 is l2
        # 验证线程安全：并发创建同一 key 的锁不会死锁或产生不同实例
        locks = [ctrl._get_session_lock("key-concurrent") for _ in range(50)]
        assert all(l is locks[0] for l in locks)

    def test_different_key_different_lock(self):
        ctrl = AsyncPlaywrightController()
        assert ctrl._get_session_lock("key-1") is not ctrl._get_session_lock("key-2")

    def test_page_lock_per_runGuid(self):
        ctrl = AsyncPlaywrightController()
        l1 = ctrl._get_page_lock("run-001")
        l2 = ctrl._get_page_lock("run-002")
        l3 = ctrl._get_page_lock("run-001")
        assert l1 is not l2
        assert l1 is l3
        # 验证线程安全：并发创建同一 key 的锁不会死锁
        locks = [ctrl._get_page_lock("run-concurrent") for _ in range(50)]
        assert all(l is locks[0] for l in locks)

    def test_concurrent_ref_count_protected(self):
        """并发释放 Tab 时 ref_count 递减受 session_lock 保护"""
        ctrl = AsyncPlaywrightController()
        mock_browser = MagicMock()
        mock_context = MagicMock()
        mock_page1 = AsyncMock()
        mock_page2 = AsyncMock()
        mock_page1.close = AsyncMock()
        mock_page2.close = AsyncMock()

        session = SessionEntry(browser=mock_browser, context=mock_context)
        session.pages["run-1"] = mock_page1
        session.pages["run-2"] = mock_page2
        session.ref_count = 2
        ctrl.session_pool["ref-key"] = session
        ctrl.runGuid_to_session["run-1"] = "ref-key"
        ctrl.runGuid_to_session["run-2"] = "ref-key"

        async def release_both():
            await asyncio.gather(
                ctrl._release_session_tab("run-1", 0),
                ctrl._release_session_tab("run-2", 0),
            )

        asyncio.run(release_both())
        assert session.ref_count == 0
        assert "run-1" not in ctrl.runGuid_to_session
        assert "run-2" not in ctrl.runGuid_to_session


class TestSessionLifecycle:
    """Session 生命周期"""

    def setup_method(self):
        self.ctrl = AsyncPlaywrightController()

    def test_register_and_cleanup(self):
        mock_browser = MagicMock()
        mock_context = MagicMock()
        mock_context.close = AsyncMock()
        session = SessionEntry(browser=mock_browser, context=mock_context)
        session_key = "test-key"
        self.ctrl.session_pool[session_key] = session
        assert session_key in self.ctrl.session_pool
        asyncio.run(self.ctrl._cleanup_session(session_key))
        assert session_key not in self.ctrl.session_pool

    def test_validate_valid(self):
        mock_browser = MagicMock()
        mock_context = MagicMock()
        mock_page = AsyncMock()
        mock_context.new_page = AsyncMock(return_value=mock_page)
        mock_page.close = AsyncMock()
        session = SessionEntry(browser=mock_browser, context=mock_context)
        self.ctrl.session_pool["valid-key"] = session
        assert asyncio.run(self.ctrl._validate_session("valid-key")) is True

    def test_validate_invalid(self):
        mock_browser = MagicMock()
        mock_context = MagicMock()
        mock_context.new_page = AsyncMock(side_effect=Exception("Context closed"))
        session = SessionEntry(browser=mock_browser, context=mock_context)
        self.ctrl.session_pool["bad-key"] = session
        assert asyncio.run(self.ctrl._validate_session("bad-key")) is False

    def test_validate_nonexistent(self):
        assert asyncio.run(self.ctrl._validate_session("nonexistent")) is False


class TestReleaseTab:
    """释放 Tab"""

    def setup_method(self):
        self.ctrl = AsyncPlaywrightController()

    def test_decrement_ref_count(self):
        mock_browser = MagicMock()
        mock_context = MagicMock()
        mock_page = AsyncMock()
        mock_page.close = AsyncMock()
        session = SessionEntry(browser=mock_browser, context=mock_context)
        session.pages["run-001"] = mock_page
        session.ref_count = 2
        self.ctrl.session_pool["release-key"] = session
        self.ctrl.runGuid_to_session["run-001"] = "release-key"
        asyncio.run(self.ctrl._release_session_tab("run-001", 0))
        assert session.ref_count == 1
        assert "run-001" not in self.ctrl.runGuid_to_session
        assert "run-001" not in session.pages

    def test_last_tab_not_immediately_cleaned(self):
        mock_browser = MagicMock()
        mock_context = MagicMock()
        mock_page = AsyncMock()
        mock_page.close = AsyncMock()
        session = SessionEntry(browser=mock_browser, context=mock_context)
        session.pages["run-001"] = mock_page
        session.ref_count = 1
        self.ctrl.session_pool["last-key"] = session
        self.ctrl.runGuid_to_session["run-001"] = "last-key"
        asyncio.run(self.ctrl._release_session_tab("run-001", 0))
        assert session.ref_count == 0
        assert "last-key" in self.ctrl.session_pool  # 不立即清理

    def test_nonexistent_tab_no_error(self):
        asyncio.run(self.ctrl._release_session_tab("no-such", 0))

    def test_page_lock_cleaned(self):
        mock_browser = MagicMock()
        mock_context = MagicMock()
        mock_page = AsyncMock()
        mock_page.close = AsyncMock()
        session = SessionEntry(browser=mock_browser, context=mock_context)
        session.pages["run-001"] = mock_page
        session.ref_count = 1
        self.ctrl.session_pool["lock-key"] = session
        self.ctrl.runGuid_to_session["run-001"] = "lock-key"
        self.ctrl._get_page_lock("run-001")
        assert "run-001" in self.ctrl._page_locks
        asyncio.run(self.ctrl._release_session_tab("run-001", 0))
        assert "run-001" not in self.ctrl._page_locks


class TestStaleCleanup:
    """过期 Session 清理"""

    def setup_method(self):
        self.ctrl = AsyncPlaywrightController()

    def test_cleanup_idle_timeout(self):
        mock_browser = MagicMock()
        mock_context = MagicMock()
        mock_context.close = AsyncMock()
        mock_browser.close = AsyncMock()
        session = SessionEntry(browser=mock_browser, context=mock_context)
        session.ref_count = 0
        session.last_access_time = time.time() - pm.SESSION_IDLE_TIMEOUT - 10
        self.ctrl.session_pool["stale-key"] = session
        self.ctrl._session_locks["stale-key"] = Lock()
        asyncio.run(self.ctrl._cleanup_stale_sessions())
        assert "stale-key" not in self.ctrl.session_pool

    def test_keep_recent_idle(self):
        mock_browser = MagicMock()
        mock_context = MagicMock()
        session = SessionEntry(browser=mock_browser, context=mock_context)
        session.ref_count = 0
        session.last_access_time = time.time()
        self.ctrl.session_pool["active-key"] = session
        asyncio.run(self.ctrl._cleanup_stale_sessions())
        assert "active-key" in self.ctrl.session_pool

    def test_keep_busy_session(self):
        mock_browser = MagicMock()
        mock_context = MagicMock()
        session = SessionEntry(browser=mock_browser, context=mock_context)
        session.ref_count = 3
        session.last_access_time = time.time() - 9999
        self.ctrl.session_pool["busy-key"] = session
        asyncio.run(self.ctrl._cleanup_stale_sessions())
        assert "busy-key" in self.ctrl.session_pool


class TestConcurrency:
    """并发安全"""

    def test_concurrent_session_lock(self):
        ctrl = AsyncPlaywrightController()
        lock = ctrl._get_session_lock("concurrent-key")

        async def acquire():
            async with lock:
                await asyncio.sleep(0.01)

        async def run_all():
            await asyncio.gather(*[acquire() for _ in range(10)])

        asyncio.run(run_all())

    def test_concurrent_page_lock(self):
        ctrl = AsyncPlaywrightController()
        lock = ctrl._get_page_lock("concurrent-run")

        async def acquire():
            async with lock:
                await asyncio.sleep(0.01)

        async def run_all():
            await asyncio.gather(*[acquire() for _ in range(10)])

        asyncio.run(run_all())


class TestFullFlow:
    """完整 SessionPool 生命周期模拟"""

    def test_full_lifecycle(self):
        async def simulate():
            ctrl = AsyncPlaywrightController()
            mock_browser = MagicMock()
            mock_context = MagicMock()
            mock_page1 = AsyncMock()
            mock_page2 = AsyncMock()
            mock_page1.close = AsyncMock()
            mock_page2.close = AsyncMock()
            mock_context.new_page = AsyncMock(side_effect=[mock_page1, mock_page2])
            mock_context.close = AsyncMock()
            mock_browser.close = AsyncMock()

            config = {"name": "userA", "password": "pwdA", "extensionSecret": "sA", "environmentId": 1}
            config_b64 = base64.b64encode(json.dumps(config).encode()).decode()
            session_key = ctrl._make_session_key(config_b64)

            # Step 1: 首次登录
            session = SessionEntry(browser=mock_browser, context=mock_context)
            session.pages["run-001"] = mock_page1
            session.ref_count = 1
            ctrl.session_pool[session_key] = session
            ctrl.runGuid_to_session["run-001"] = session_key
            assert session_key in ctrl.session_pool
            assert session.ref_count == 1
            print("[PASS] Step 1: Session 创建")

            # Step 2: 复用
            session.pages["run-002"] = mock_page2
            session.ref_count = 2
            ctrl.runGuid_to_session["run-002"] = session_key
            assert session.ref_count == 2
            assert "run-002" in session.pages
            print("[PASS] Step 2: 用例2复用 Session")

            # Step 3: 释放第一个 Tab
            await ctrl._release_session_tab("run-001", 0)
            assert session.ref_count == 1
            assert "run-001" not in session.pages
            assert "run-001" not in ctrl.runGuid_to_session
            print("[PASS] Step 3: 释放 Tab 1")

            # Step 4: 释放最后一个 Tab
            await ctrl._release_session_tab("run-002", 0)
            assert session.ref_count == 0
            assert "run-002" not in session.pages
            print("[PASS] Step 4: 释放 Tab 2, ref_count=0")

            # Step 5: 空闲超时清理
            session.last_access_time = time.time() - pm.SESSION_IDLE_TIMEOUT - 10
            await ctrl._cleanup_stale_sessions()
            assert session_key not in ctrl.session_pool
            print("[PASS] Step 5: 空闲超时清理")

            return True

        assert asyncio.run(simulate()) is True


# ============================================================
# 综合场景测试矩阵：5 角色 × 4 网站 × 10 场景
# ============================================================
class TestIntegrationMatrix:
    """穷举测试矩阵：覆盖用户提出的 4 网站 + 5 角色 + 全部场景"""

    # 4 个网站
    W1_NO_LOGIN = {"url": "https://public-site.com", "name": "", "password": "", "extensionSecret": "", "environmentId": 1, "projectId": 100}
    W2_ONEFORMA = {"url": "https://oneforma.com", "name": "admin", "password": "admin123", "extensionSecret": "s1", "environmentId": 1, "projectId": 100}
    W3_FLOW = {"url": "https://flow.microsoft.com", "name": "admin", "password": "admin123", "extensionSecret": "s1", "environmentId": 1, "projectId": 200}
    W4_INTUNE = {"url": "https://intune.microsoft.com", "name": "intune_admin", "password": "pass456", "extensionSecret": "s2", "environmentId": 1, "projectId": 300}

    # 5 个角色（tester）
    ROLES = ["R1", "R2", "R3", "R4", "R5"]

    def _b64(self, config: dict) -> str:
        return base64.b64encode(json.dumps(config).encode()).decode()

    def _nk(self, env_id: int, role_id: str) -> str:
        """生成 no-login session key"""
        return hashlib.sha256(json.dumps({
            "environmentId": env_id,
            "roleId": role_id
        }, sort_keys=True).encode()).hexdigest()[:16]

    # ---------- 场景 S1: 不同 URL 同凭证 → 不同 session_key ----------
    def test_s1_diff_url_same_credential_different_key(self):
        """W2 和 W3 使用相同 admin/admin123，但 URL 不同 → session_key 不同"""
        ctrl = AsyncPlaywrightController()
        k2 = ctrl._make_session_key(self._b64(self.W2_ONEFORMA))
        k3 = ctrl._make_session_key(self._b64(self.W3_FLOW))
        assert k2 != k3, "S1 FAIL: 同一凭证不同URL应产生不同session_key"

    # ---------- 场景 S2: 不同 projectId 同凭证 → 不同 session_key ----------
    def test_s2_diff_project_same_credential_different_key(self):
        """同一URL+同一凭证，但 projectId 不同 → session_key 不同"""
        c1 = {**self.W2_ONEFORMA, "projectId": 100}
        c2 = {**self.W2_ONEFORMA, "projectId": 200}
        ctrl = AsyncPlaywrightController()
        k1 = ctrl._make_session_key(self._b64(c1))
        k2 = ctrl._make_session_key(self._b64(c2))
        assert k1 != k2, "S2 FAIL: 不同projectId应产生不同session_key"

    # ---------- 场景 S3: 不同 environmentId 同凭证 → 不同 session_key ----------
    def test_s3_diff_env_same_credential_different_key(self):
        """同一URL+同一凭证，但 environmentId 不同 → session_key 不同"""
        c1 = {**self.W2_ONEFORMA, "environmentId": 1}
        c2 = {**self.W2_ONEFORMA, "environmentId": 2}
        ctrl = AsyncPlaywrightController()
        k1 = ctrl._make_session_key(self._b64(c1))
        k2 = ctrl._make_session_key(self._b64(c2))
        assert k1 != k2, "S3 FAIL: 不同environmentId应产生不同session_key"

    # ---------- 场景 S4: 完全相同的配置 → 相同 session_key（复用） ----------
    def test_s4_same_config_same_key(self):
        """同一配置多次调用 → session_key 相同，支持 session 复用"""
        ctrl = AsyncPlaywrightController()
        k1 = ctrl._make_session_key(self._b64(self.W2_ONEFORMA))
        k2 = ctrl._make_session_key(self._b64(self.W2_ONEFORMA))
        assert k1 == k2, "S4 FAIL: 同一配置应产生相同session_key以支持复用"

    # ---------- 场景 S5: 4 个网站全部不同 session_key ----------
    def test_s5_all_four_websites_different_keys(self):
        """W1(no-login) + W2(OneForma) + W3(Flow) + W4(Intune) → 4 个不同 key"""
        ctrl = AsyncPlaywrightController()
        # W1 no-login key
        k1 = ctrl._make_no_login_session_key(1, "R1")
        # W2-W4 login keys
        k2 = ctrl._make_session_key(self._b64(self.W2_ONEFORMA))
        k3 = ctrl._make_session_key(self._b64(self.W3_FLOW))
        k4 = ctrl._make_session_key(self._b64(self.W4_INTUNE))
        keys = {k1, k2, k3, k4}
        assert len(keys) == 4, f"S5 FAIL: 4个网站应产生4个不同session_key, 实际 {len(keys)}"

    # ---------- 场景 S6: 5 角色测试同一网站 → 相同 session_key（复用） ----------
    def test_s6_five_roles_same_website_same_key(self):
        """5 个角色测试同一网站 → 所有角色共享同一 session_key"""
        ctrl = AsyncPlaywrightController()
        keys = set()
        for role in self.ROLES:
            # 即使 roleId 不同，login 场景下 session_key 由凭证决定，不依赖 roleId
            config = self._b64(self.W2_ONEFORMA)
            keys.add(ctrl._make_session_key(config))
        assert len(keys) == 1, "S6 FAIL: 5角色测试同一网站应共享同一session_key"

    # ---------- 场景 S7: 5 角色测试不同网站 → 各自不同 session_key ----------
    def test_s7_five_roles_four_websites_keys(self):
        """5 角色 × 4 网站 → 每个网站有唯一 session_key，共 4 个"""
        ctrl = AsyncPlaywrightController()
        websites = [self.W1_NO_LOGIN, self.W2_ONEFORMA, self.W3_FLOW, self.W4_INTUNE]
        all_keys = set()
        for w in websites:
            if w["name"] == "":
                for role in self.ROLES:
                    all_keys.add(ctrl._make_no_login_session_key(1, role))
            else:
                config = self._b64(w)
                all_keys.add(ctrl._make_session_key(config))
        assert len(all_keys) == 3 + 5, f"S7 FAIL: 3个login网站+5个no-login角色应产生8个key, 实际 {len(all_keys)}"

    # ---------- 场景 S8: Lock 隔离（不同 session_key 使用不同锁） ----------
    def test_s8_different_sessions_different_locks(self):
        """不同 session_key 应使用不同的锁对象"""
        ctrl = AsyncPlaywrightController()
        key1 = ctrl._make_session_key(self._b64(self.W2_ONEFORMA))
        key2 = ctrl._make_session_key(self._b64(self.W3_FLOW))
        lock1 = ctrl._get_session_lock(key1)
        lock2 = ctrl._get_session_lock(key2)
        assert lock1 is not lock2, "S8 FAIL: 不同session应使用不同锁"

    # ---------- 场景 S9: Lock 复用（相同 session_key 使用相同锁） ----------
    def test_s9_same_session_same_lock(self):
        """相同 session_key 应使用相同的锁对象"""
        ctrl = AsyncPlaywrightController()
        key1 = ctrl._make_session_key(self._b64(self.W2_ONEFORMA))
        key2 = ctrl._make_session_key(self._b64(self.W2_ONEFORMA))
        lock1 = ctrl._get_session_lock(key1)
        lock2 = ctrl._get_session_lock(key2)
        assert lock1 is lock2, "S9 FAIL: 相同session应复用锁"

    # ---------- 场景 S10: 混合 login/no-login 并发（5 角色 × 4 网站） ----------
    @pytest.mark.asyncio
    async def test_s10_mixed_login_no_login_concurrent(self):
        """5 角色同时测试 4 网站（1 no-login + 3 login）→ 不交叉污染"""
        ctrl = AsyncPlaywrightController()
        mock_browser = MagicMock()
        mock_context = MagicMock()
        mock_page = AsyncMock()
        mock_page.close = AsyncMock()
        mock_context.new_page = AsyncMock(return_value=mock_page)
        mock_context.close = AsyncMock()

        # 模拟 W1 no-login: 5 角色
        for role in self.ROLES:
            no_login_key = ctrl._make_no_login_session_key(1, role)
            assert no_login_key is not None, f"No-login key for {role} should not be None"

        # 模拟 W2-W4 login: 各一个 session
        login_keys = set()
        for w in [self.W2_ONEFORMA, self.W3_FLOW, self.W4_INTUNE]:
            config = self._b64(w)
            key = ctrl._make_session_key(config)
            login_keys.add(key)

        # 验证 W2 和 W3（相同 admin 凭证）key 不同
        k2 = ctrl._make_session_key(self._b64(self.W2_ONEFORMA))
        k3 = ctrl._make_session_key(self._b64(self.W3_FLOW))
        assert k2 != k3, "S10 FAIL: W2和W3相同admin凭证但URL不同，key应不同"

        # 验证所有 login keys 不重复
        assert len(login_keys) == 3, f"S10 FAIL: 3个login网站应有3个不同key, 实际 {len(login_keys)}"


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v", "-s"])