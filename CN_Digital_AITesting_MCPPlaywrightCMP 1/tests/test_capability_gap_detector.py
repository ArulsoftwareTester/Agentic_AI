"""Test CapabilityGapDetector (P1-CapGap).

Test strategy:
1. Test detect_and_record_gap correctly aggregates counts in memory
2. Test get_capability_gaps / get_capability_gap_recent return expected data
3. Test reset_capability_gaps clears state
4. Test build_sample_code triggers gap detection when no builder registered
5. Test build_sample_code does NOT trigger gap when builder is registered
6. Test project detection from context string
7. Test HTTP backend reporting is fire-and-forget (non-blocking on failure)
"""
import json
import pytest
from unittest.mock import patch, MagicMock

from src.mcp_server.action_codegen import (
    detect_and_record_gap,
    get_capability_gaps,
    get_capability_gap_recent,
    reset_capability_gaps,
    build_sample_code,
    register_action_builder,
    get_action_builder,
    _detect_project,
    _report_gap_to_backend_async,
)


@pytest.fixture(autouse=True)
def _clean_state(request):
    """每个测试前清空缺口状态，确保测试隔离。

    默认 patch 掉 _report_gap_to_backend_async（避免真实 HTTP 连接超时 2s/次）。
    TestReportToBackendNonBlocking 需测试真实上报逻辑，已 mock httpx，故跳过 patch。

    同时保存/恢复 _ACTION_BUILDERS 注册表，避免测试中 pop 操作污染其他测试。
    """
    reset_capability_gaps()
    # Snapshot the action builder registry to restore after test
    from src.mcp_server.action_codegen import _ACTION_BUILDERS
    saved_builders = dict(_ACTION_BUILDERS)
    patcher = None
    if "TestReportToBackendNonBlocking" not in request.node.nodeid:
        patcher = patch("src.mcp_server.action_codegen._report_gap_to_backend_async")
        patcher.start()
    yield
    if patcher is not None:
        patcher.stop()
    # Restore the action builder registry (tests may pop entries in finally)
    _ACTION_BUILDERS.clear()
    _ACTION_BUILDERS.update(saved_builders)
    reset_capability_gaps()


# ============================================================
# 1. detect_and_record_gap 内存聚合
# ============================================================

class TestDetectAndRecordGap:
    """detect_and_record_gap 核心行为测试。"""

    def test_single_gap_recorded(self):
        """单次缺口：count=1，recent 中有一条记录。"""
        intent = {"action": "toggle", "target": {"type": "checkbox", "text": "row1"}}
        detect_and_record_gap("flow_table", "toggle", intent)

        gaps = get_capability_gaps()
        assert gaps == {"flow_table": {"toggle": 1}}

        recent = get_capability_gap_recent()
        assert len(recent) == 1
        assert recent[0]["context"] == "flow_table"
        assert recent[0]["action"] == "toggle"
        assert recent[0]["target_type"] == "checkbox"
        assert recent[0]["target_text"] == "row1"
        assert recent[0]["count"] == 1

    def test_multiple_same_gap_aggregates_count(self):
        """同一 (context, action) 多次触发 → count 累加。"""
        intent = {"action": "toggle", "target": {"type": "checkbox"}}
        detect_and_record_gap("flow_table", "toggle", intent)
        detect_and_record_gap("flow_table", "toggle", intent)
        detect_and_record_gap("flow_table", "toggle", intent)

        gaps = get_capability_gaps()
        assert gaps["flow_table"]["toggle"] == 3

        recent = get_capability_gap_recent()
        assert len(recent) == 3
        # 最后一条 count 应为 3
        assert recent[-1]["count"] == 3

    def test_different_contexts_separated(self):
        """不同 context 的缺口分开计数。"""
        intent = {"action": "toggle"}
        detect_and_record_gap("flow_table", "toggle", intent)
        detect_and_record_gap("oneforma_table", "toggle", intent)
        detect_and_record_gap("flow_table", "toggle", intent)

        gaps = get_capability_gaps()
        assert gaps["flow_table"]["toggle"] == 2
        assert gaps["oneforma_table"]["toggle"] == 1

    def test_different_actions_separated(self):
        """同一 context 不同 action 分开计数。"""
        intent = {"action": "toggle"}
        detect_and_record_gap("flow_table", "toggle", intent)
        detect_and_record_gap("flow_table", "upload", intent)

        gaps = get_capability_gaps()
        assert gaps["flow_table"]["toggle"] == 1
        assert gaps["flow_table"]["upload"] == 1

    def test_missing_target_fields_handled_gracefully(self):
        """intent 缺少 target 字段不抛异常。"""
        intent = {"action": "toggle"}  # 无 target
        detect_and_record_gap("flow_table", "toggle", intent)

        gaps = get_capability_gaps()
        assert gaps["flow_table"]["toggle"] == 1

        recent = get_capability_gap_recent()
        assert recent[0]["target_type"] == ""
        assert recent[0]["target_text"] == ""

    def test_target_label_fallback(self):
        """target.text 为空时回退到 target.label。"""
        intent = {"action": "toggle", "target": {"type": "checkbox", "label": "enable"}}
        detect_and_record_gap("flow_table", "toggle", intent)

        recent = get_capability_gap_recent()
        assert recent[0]["target_text"] == "enable"

    def test_run_guid_extracted_from_both_casing(self):
        """runGuid 和 run_guid 两种命名都能提取。"""
        intent_camel = {"action": "toggle", "runGuid": "abc-123"}
        detect_and_record_gap("flow_table", "toggle", intent_camel)
        assert get_capability_gap_recent()[0]["run_guid"] == "abc-123"

        reset_capability_gaps()

        intent_snake = {"action": "toggle", "run_guid": "def-456"}
        detect_and_record_gap("flow_table", "toggle", intent_snake)
        assert get_capability_gap_recent()[0]["run_guid"] == "def-456"

    def test_exception_swallows_non_blocking(self):
        """detect_and_record_gap 内部异常不抛出（非阻塞）。"""
        # 用 patch 让内部抛异常
        with patch("src.mcp_server.action_codegen._capability_gaps") as mock_gaps:
            mock_gaps.setdefault.side_effect = RuntimeError("forced")
            # 不应抛异常
            detect_and_record_gap("flow_table", "toggle", {"action": "toggle"})

    def test_long_target_text_truncated_to_128(self):
        """target_text 超过 128 字符被截断。"""
        long_text = "x" * 300
        intent = {"action": "toggle", "target": {"text": long_text}}
        detect_and_record_gap("flow_table", "toggle", intent)

        recent = get_capability_gap_recent()
        assert len(recent[0]["target_text"]) == 128


# ============================================================
# 2. recent 列表 FIFO 上限
# ============================================================

class TestRecentFifoLimit:
    """_capability_gap_recent FIFO 上限测试。"""

    def test_recent_capped_at_50(self):
        """recent 列表上限为 50 条。"""
        intent = {"action": "toggle", "target": {"text": "x"}}
        for i in range(60):
            detect_and_record_gap("flow_table", "toggle", intent)

        recent = get_capability_gap_recent()
        assert len(recent) == 50
        # 最早 10 条被弹出，保留后 50 条
        # 第 1 条应该是第 11 次记录（index 10）
        # 由于 count 累加，最后一条 count=60
        assert recent[-1]["count"] == 60


# ============================================================
# 2b. 新 runGuid 自动清空（batch run 隔离）
# ============================================================

class TestNewRunGuidAutoReset:
    """检测到新的非空 runGuid 时自动清空内存缺口记录。"""

    def test_new_run_guid_clears_previous_gaps(self):
        """runGuid 变化时，之前的 gap 被清空，新 run 从 0 开始计数。"""
        # batch run 1: 累积 3 个 gap
        intent1 = {"action": "toggle", "target": {"type": "checkbox"}, "runGuid": "run-001"}
        for _ in range(3):
            detect_and_record_gap("flow_table", "toggle", intent1)
        assert get_capability_gaps()["flow_table"]["toggle"] == 3

        # batch run 2: 新 runGuid → 自动清空，从 1 开始
        intent2 = {"action": "toggle", "target": {"type": "checkbox"}, "runGuid": "run-002"}
        detect_and_record_gap("flow_table", "toggle", intent2)

        gaps = get_capability_gaps()
        assert gaps["flow_table"]["toggle"] == 1  # 清空后重新计数
        recent = get_capability_gap_recent()
        assert len(recent) == 1  # recent 也被清空

    def test_same_run_guid_does_not_clear(self):
        """同一 runGuid 多次触发不清空，正常累加。"""
        intent = {"action": "toggle", "target": {"type": "checkbox"}, "runGuid": "run-001"}
        detect_and_record_gap("flow_table", "toggle", intent)
        detect_and_record_gap("flow_table", "toggle", intent)
        detect_and_record_gap("flow_table", "toggle", intent)

        gaps = get_capability_gaps()
        assert gaps["flow_table"]["toggle"] == 3
        assert len(get_capability_gap_recent()) == 3

    def test_empty_run_guid_does_not_clear(self):
        """runGuid 为空时不触发清空（避免无 runGuid 的场景误清空）。"""
        intent_with_guid = {"action": "toggle", "runGuid": "run-001"}
        detect_and_record_gap("flow_table", "toggle", intent_with_guid)
        assert get_capability_gaps()["flow_table"]["toggle"] == 1

        # 空 runGuid 不应清空
        intent_no_guid = {"action": "upload", "runGuid": ""}
        detect_and_record_gap("flow_table", "upload", intent_no_guid)

        gaps = get_capability_gaps()
        # 两个 action 都在（没被清空）
        assert "toggle" in gaps["flow_table"]
        assert "upload" in gaps["flow_table"]


# ============================================================
# 3. reset_capability_gaps
# ============================================================

class TestResetCapabilityGaps:
    """reset_capability_gaps 清空行为。"""

    def test_reset_clears_all(self):
        intent = {"action": "toggle"}
        detect_and_record_gap("flow_table", "toggle", intent)
        detect_and_record_gap("oneforma_page", "upload", intent)
        assert len(get_capability_gaps()) > 0
        assert len(get_capability_gap_recent()) > 0

        reset_capability_gaps()

        assert get_capability_gaps() == {}
        assert get_capability_gap_recent() == []


# ============================================================
# 4. build_sample_code 触发缺口检测
# ============================================================

class TestBuildSampleCodeTriggersGap:
    """build_sample_code 在无 builder 时触发缺口检测。"""

    def test_no_builder_triggers_gap(self):
        """无注册 builder → 触发缺口检测 + fallback。"""
        intent = {"action": "toggle", "target": {"type": "checkbox"}}
        fallback_called = False

        def fallback(ij):
            nonlocal fallback_called
            fallback_called = True
            return "sample_code_from_fallback"

        result = build_sample_code("flow_table", json.dumps(intent), fallback)

        assert fallback_called is True
        assert result == "sample_code_from_fallback"
        # 缺口被记录
        gaps = get_capability_gaps()
        assert gaps.get("flow_table", {}).get("toggle") == 1

    def test_registered_builder_no_gap(self):
        """已注册 builder → 不触发缺口，使用注册的 builder。"""
        # Use a test-only context to avoid interference from FlowPageExecutor's
        # registered sub-action builders (e.g. flow_page:click:button).
        intent = {"action": "click", "target": {"type": "button"}}
        builder_called = False

        def my_builder(ij):
            nonlocal builder_called
            builder_called = True
            return "trimmed_code"

        register_action_builder("test_context", "click", my_builder)
        try:
            result = build_sample_code("test_context", json.dumps(intent), lambda ij: "fallback")

            assert builder_called is True
            assert result == "trimmed_code"
            # 无缺口
            gaps = get_capability_gaps()
            assert "test_context" not in gaps or "click" not in gaps.get("test_context", {})
        finally:
            # 清理注册
            from src.mcp_server.action_codegen import _ACTION_BUILDERS
            _ACTION_BUILDERS.pop("test_context:click", None)

    def test_sub_action_builder_preferred(self):
        """sub-action builder 优先于 base action builder。"""
        intent = {"action": "click", "target": {"type": "menu_item"}}
        sub_called = False
        base_called = False

        def sub_builder(ij):
            nonlocal sub_called
            sub_called = True
            return "sub_code"

        def base_builder(ij):
            nonlocal base_called
            base_called = True
            return "base_code"

        register_action_builder("flow_page", "click:menu_item", sub_builder)
        register_action_builder("flow_page", "click", base_builder)
        try:
            result = build_sample_code("flow_page", json.dumps(intent), lambda ij: "fallback")
            assert sub_called is True
            assert base_called is False
            assert result == "sub_code"
        finally:
            from src.mcp_server.action_codegen import _ACTION_BUILDERS
            _ACTION_BUILDERS.pop("flow_page:click:menu_item", None)
            _ACTION_BUILDERS.pop("flow_page:click", None)

    def test_invalid_json_falls_back_no_gap(self):
        """intent_json 解析失败 → fallback，不触发缺口检测。"""
        def fallback(ij):
            return "fallback_code"

        result = build_sample_code("flow_table", "not valid json{", fallback)

        assert result == "fallback_code"
        # 缺口不应被记录（因为 intent 解析失败，没走到 detect_and_record_gap）
        gaps = get_capability_gaps()
        assert gaps == {}


# ============================================================
# 5. _detect_project
# ============================================================

class TestDetectProject:
    """_detect_project 从 context 推断 project。"""

    @pytest.mark.parametrize("context,expected", [
        ("flow_table", "flow"),
        ("flow_page", "flow"),
        ("flow_form", "flow"),
        ("oneforma_page", "oneforma"),
        ("intune_form", "intune"),
        ("wcx_table", "wcx"),
        ("unknown_ctx", "unknown"),
        ("", "unknown"),
        # P-Fix-ProjectCoverage (2026-07-31): added testing_coworker/ups/centrifuge_pricing
        ("testing_coworker_page", "testing_coworker"),
        ("testing_coworker_table", "testing_coworker"),
        ("testing_coworker_form", "testing_coworker"),
        ("ups_page", "ups"),
        ("ups_modal", "ups"),
        ("centrifuge_pricing_page", "centrifuge_pricing"),
        ("centrifuge_pricing_flow_page", "centrifuge_pricing"),
        ("centrifuge_pricing_table", "centrifuge_pricing"),
    ])
    def test_detect_project(self, context, expected):
        assert _detect_project(context) == expected


# ============================================================
# 6. _report_gap_to_backend_async 非阻塞
# ============================================================

class TestReportToBackendNonBlocking:
    """HTTP 上报 fire-and-forget 行为。"""

    def test_backend_unreachable_does_not_raise(self):
        """后端不可达不抛异常。"""
        # mock httpx.Client 抛连接异常（避免真实 2s 超时）
        with patch("httpx.Client", side_effect=ConnectionError("refused")):
            _report_gap_to_backend_async("flow_table", "toggle", "checkbox", "row1", "guid-1")

    def test_backend_http_error_does_not_raise(self):
        """后端返回 4xx/5xx 不抛异常。"""
        mock_resp = MagicMock()
        mock_resp.status_code = 500

        mock_client = MagicMock()
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        mock_client.post = MagicMock(return_value=mock_resp)

        with patch("httpx.Client", return_value=mock_client):
            _report_gap_to_backend_async("flow_table", "toggle", "checkbox", "row1", "guid-1")
            # 验证 post 被调用
            assert mock_client.post.called
            args, kwargs = mock_client.post.call_args
            assert "/api/capabilitygap/record" in args[0]
            assert kwargs["json"]["Context"] == "flow_table"
            assert kwargs["json"]["Action"] == "toggle"
            assert kwargs["json"]["Project"] == "flow"

    def test_http_exception_swallowed(self):
        """httpx 抛异常被吞掉。"""
        with patch("httpx.Client", side_effect=ConnectionError("refused")):
            _report_gap_to_backend_async("flow_table", "toggle", "checkbox", "row1", "guid-1")

    def test_payload_intent_snippet_truncated(self):
        """IntentSnippet 超过 256 字符被截断。"""
        mock_resp = MagicMock()
        mock_resp.status_code = 200

        mock_client = MagicMock()
        mock_client.__enter__ = MagicMock(return_value=mock_client)
        mock_client.__exit__ = MagicMock(return_value=False)
        mock_client.post = MagicMock(return_value=mock_resp)

        long_text = "y" * 500
        with patch("httpx.Client", return_value=mock_client):
            _report_gap_to_backend_async("flow_table", "toggle", "checkbox", long_text, "guid-1")
            args, kwargs = mock_client.post.call_args
            assert len(kwargs["json"]["IntentSnippet"]) == 256


# ============================================================
# 7. 集成：detect → build_sample_code → gaps
# ============================================================

class TestIntegrationBuildToGaps:
    """端到端：build_sample_code 无 builder → detect → gaps 累加。"""

    def test_multiple_builds_aggregate_same_gap(self):
        """多次 build 同一缺口 → count 累加。"""
        intent = {"action": "toggle", "target": {"type": "checkbox"}}
        fallback = lambda ij: "code"

        build_sample_code("flow_table", json.dumps(intent), fallback)
        build_sample_code("flow_table", json.dumps(intent), fallback)
        build_sample_code("flow_table", json.dumps(intent), fallback)

        gaps = get_capability_gaps()
        assert gaps["flow_table"]["toggle"] == 3

    def test_mixed_registered_and_unregistered(self):
        """混合：已注册 action 不计缺口，未注册 action 计缺口。"""
        # P-Fix-TestIsolation: use a unique context key to avoid collision with
        # other test files that may register/unregister builders under shared
        # contexts like "flow_page". Without this, gaps from prior tests leak
        # into _capability_gaps and break the exact-count assertion.
        # Also clear global gap state for clean baseline.
        from src.mcp_server.action_codegen import reset_capability_gaps
        reset_capability_gaps()
        _test_ctx = "test_mixed_ctx_2026"
        # 注册 click
        register_action_builder(_test_ctx, "click", lambda ij: "click_code")
        try:
            click_intent = {"action": "click", "target": {"type": "button"}}
            toggle_intent = {"action": "toggle", "target": {"type": "checkbox"}}
            fallback = lambda ij: "fallback"

            build_sample_code(_test_ctx, json.dumps(click_intent), fallback)
            build_sample_code(_test_ctx, json.dumps(toggle_intent), fallback)
            build_sample_code(_test_ctx, json.dumps(toggle_intent), fallback)

            gaps = get_capability_gaps()
            # click 无缺口（有 builder）
            assert "click" not in gaps.get(_test_ctx, {})
            # toggle 有缺口，count=2
            assert gaps[_test_ctx]["toggle"] == 2
        finally:
            from src.mcp_server.action_codegen import _ACTION_BUILDERS
            _ACTION_BUILDERS.pop(f"{_test_ctx}:click", None)
