"""
P3-fix 单元测试 - 验证 audit_dom 启发式 URL 反向检测能拦住误跳转

复现 case 7235394d 场景：
- step_action = "Click Group=>New group"
- current_url = "https://intune.microsoft.com/#view/Microsoft_Intune_DeviceSettings/DevicesWindowsMenu/~/policyAnalyticsReport"
- 期望：verify_result.ok=False, reason='url_action_mismatch'
"""
import sys
import os
import pytest

# 添加项目根路径，让 src.* 包能被 import
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

# 必须用 src.mcp_server.playwright_tools（包路径）才能解析 nl_tools_registry 的相对 import
from src.mcp_server.playwright_tools import _verify_audit_summary, _heuristic_url_action_check


def _import_verify():
    return _verify_audit_summary, _heuristic_url_action_check


def _make_exec_result(url: str, status: str = 'success'):
    """构造 audit_dom execute_script 返回结构。"""
    return {
        'status': status,
        'summary': {
            'page_info': {'url': url, 'title': 'test'},
            'selectors': {'input': 3, 'button': 2}  # 非空 DOM
        }
    }


class TestHeuristicUrlActionCheck:
    """_heuristic_url_action_check 单元测试"""

    def test_case_7235394d_exact_repro(self):
        """复现 case 7235394d：Click Group=>New group 跳到 policyAnalyticsReport。"""
        _, check = _import_verify()
        action = "Click Group=>New group"
        url = "https://intune.microsoft.com/#view/Microsoft_Intune_DeviceSettings/DevicesWindowsMenu/~/policyAnalyticsReport"
        reason = check(action, url)
        assert reason == 'url_action_mismatch', \
            f"Expected url_action_mismatch, got {reason}"

    def test_form_action_to_report_url_mismatch(self):
        """fill input 但 URL 跳到 report 页 → mismatch"""
        _, check = _import_verify()
        reason = check(
            "Enter Group Name User-user004-g",
            "https://example.com/policyAnalyticsReport"
        )
        assert reason == 'url_action_mismatch'

    def test_click_create_to_report_mismatch(self):
        """click create 但 URL 跳到 analytics 页 → mismatch"""
        _, check = _import_verify()
        reason = check(
            "Click Create to create group",
            "https://example.com/analytics/dashboard"
        )
        assert reason == 'url_action_mismatch'

    def test_form_action_to_form_url_ok(self):
        """click 在表单页 + URL 是表单页 → OK"""
        _, check = _import_verify()
        reason = check(
            "Click Group=>New group",
            "https://intune.microsoft.com/groups/new"
        )
        assert reason is None

    def test_report_viewing_verb_whitelist(self):
        """步骤明确说'check report' → 即使 URL 含 report 也放行"""
        _, check = _import_verify()
        reason = check(
            "Check whether all security policy assignments are successful",
            "https://intune.microsoft.com/policyAnalyticsReport"
        )
        assert reason is None, "Whitelist verb should bypass mismatch check"

    def test_export_report_action_to_report_url_ok(self):
        """Click Export report 应该跳到报告页 → OK"""
        _, check = _import_verify()
        reason = check(
            "Click Export report",
            "https://example.com/report/export"
        )
        assert reason is None

    def test_empty_action_skipped(self):
        """step_action 为空 → 不检测"""
        _, check = _import_verify()
        assert check("", "https://example.com/report") is None
        assert check(None, "https://example.com/report") is None

    def test_empty_url_skipped(self):
        """URL 为空 → 不检测"""
        _, check = _import_verify()
        assert check("Click Group", "") is None
        assert check("Click Group", None) is None

    def test_form_action_with_report_keyword_in_action(self):
        """action 含 'report' 关键词 → 不算误跳转（白名单优先）"""
        _, check = _import_verify()
        reason = check(
            "Click Create report button",
            "https://example.com/report/create"
        )
        assert reason is None

    def test_select_option_to_report_mismatch(self):
        """select option 但 URL 跳到 report → mismatch"""
        _, check = _import_verify()
        reason = check(
            "Select the Cloud PC Security Baseline",
            "https://example.com/securityReport"
        )
        assert reason == 'url_action_mismatch'


class TestVerifyAuditSummaryIntegration:
    """_verify_audit_summary 集成测试"""

    def test_case_7235394d_step1_verify_fails(self):
        """复现 7235394d Step1 的 verify，应该返回 ok=False"""
        verify, _ = _import_verify()
        result = verify(
            _make_exec_result(
                "https://intune.microsoft.com/#view/Microsoft_Intune_DeviceSettings/DevicesWindowsMenu/~/policyAnalyticsReport"
            ),
            expected_url_substring=None,
            step_action="Click Group=>New group"
        )
        assert result['ok'] is False, f"Should fail, got {result}"
        assert result['reason'] == 'url_action_mismatch'
        # current_url 被 _verify_audit_summary 转 lower 了
        assert 'policyanalyticsreport' in result['current_url'].lower()

    def test_no_step_action_falls_back_to_empty_dom_only(self):
        """没传 step_action → 只做 empty_dom 检查（向后兼容）"""
        verify, _ = _import_verify()
        result = verify(
            _make_exec_result("https://example.com/policyAnalyticsReport"),
            expected_url_substring=None,
            step_action=None
        )
        # 没有 step_action 时，即使 URL 含 report 也放行（向后兼容）
        assert result['ok'] is True
        assert result['reason'] == 'verified'

    def test_expected_url_substring_takes_priority(self):
        """expected_url_substring 优先级高于 step_action"""
        verify, _ = _import_verify()
        result = verify(
            _make_exec_result("https://example.com/somewhere"),
            expected_url_substring="expected-page",
            step_action="Click Group=>New group"
        )
        # expected_url_substring 不匹配先返回 url_mismatch
        assert result['ok'] is False
        assert result['reason'] == 'url_mismatch'

    def test_step_action_after_url_check_passes(self):
        """URL 匹配通过后再做 step_action 启发式检测"""
        verify, _ = _import_verify()
        result = verify(
            _make_exec_result("https://example.com/groups/new"),
            expected_url_substring="groups",
            step_action="Click Group=>New group"
        )
        # URL 含 'groups' 通过 url 检查，且 URL 不是 report → 通过
        assert result['ok'] is True
        assert result['reason'] == 'verified'

    def test_status_failed_returns_execute_failed(self):
        """execute_result.status != success → execute_failed"""
        verify, _ = _import_verify()
        result = verify(
            {'status': 'error', 'error': 'page crash'},
            expected_url_substring=None,
            step_action="Click something"
        )
        assert result['ok'] is False
        assert result['reason'].startswith('execute_failed')

    def test_empty_dom_still_detected(self):
        """P8-Fix: all selectors 0 → ok=True with empty_dom_warning (non-blocking).
        Previously returned ok=False, but that aborted cases prematurely during
        SPA rendering transitions. Now logs a warning and continues execution."""
        verify, _ = _import_verify()
        result = verify(
            {
                'status': 'success',
                'summary': {
                    'page_info': {'url': 'https://example.com/form'},
                    'selectors': {'input': 0, 'button': 0, 'table': 0}
                }
            },
            expected_url_substring=None,
            step_action="Click something"
        )
        assert result['ok'] is True
        assert result['reason'] == 'empty_dom_warning'

    def test_summary_missing_returns_error(self):
        """summary 缺失 → summary_missing"""
        verify, _ = _import_verify()
        result = verify(
            {'status': 'success'},  # 没 summary
            expected_url_substring=None,
            step_action=None
        )
        assert result['ok'] is False
        assert result['reason'] == 'summary_missing'


# 边界用例：复现之前 case 7235394d 各步骤
class TestCase7235394dRepro:
    """完整复现 case 7235394d 各步骤的 verify 行为。"""

    def test_step1_click_new_group_at_policy_analytics_report(self):
        """Step1: Click Group=>New group → URL=...policyAnalyticsReport → 应该 fail"""
        verify, _ = _import_verify()
        result = verify(
            _make_exec_result(
                "https://intune.microsoft.com/#view/Microsoft_Intune_DeviceSettings/DevicesWindowsMenu/~/policyAnalyticsReport"
            ),
            expected_url_substring=None,
            step_action="Click Group=>New group"
        )
        assert result['ok'] is False
        assert result['reason'] == 'url_action_mismatch'

    def test_step2_enter_group_name_at_policy_analytics_report(self):
        """Step2: Enter Group Name → URL=...policyAnalyticsReport → 应该 fail"""
        verify, _ = _import_verify()
        result = verify(
            _make_exec_result(
                "https://intune.microsoft.com/#view/Microsoft_Intune_DeviceSettings/DevicesWindowsMenu/~/policyAnalyticsReport"
            ),
            expected_url_substring=None,
            step_action='Enter Group Name "User-user004-g"'
        )
        assert result['ok'] is False
        assert result['reason'] == 'url_action_mismatch'

    def test_step3_click_no_members_at_policy_analytics_report(self):
        """Step3: Click No members → URL=...policyAnalyticsReport → 应该 fail"""
        verify, _ = _import_verify()
        result = verify(
            _make_exec_result(
                "https://intune.microsoft.com/#view/Microsoft_Intune_DeviceSettings/DevicesWindowsMenu/~/policyAnalyticsReport"
            ),
            expected_url_substring=None,
            step_action="Click No members selected，search content = crr-user03"
        )
        assert result['ok'] is False
        assert result['reason'] == 'url_action_mismatch'

    def test_step14_check_policy_assignments_at_report_url_ok(self):
        """Step14: Check whether all security policy assignments are successful
        → URL=...policyAnalyticsReport → OK（白名单 verb）"""
        verify, _ = _import_verify()
        result = verify(
            _make_exec_result(
                "https://intune.microsoft.com/#view/Microsoft_Intune_DeviceSettings/DevicesWindowsMenu/~/policyAnalyticsReport"
            ),
            expected_url_substring=None,
            step_action="Check whether all security policy assignments are successful:"
        )
        assert result['ok'] is True, f"Check report verb should be whitelisted, got {result}"

    def test_step18_check_policy_apply_to_device_at_report_url_ok(self):
        """Step18: Check all the security policy apply to Device → report URL → OK"""
        verify, _ = _import_verify()
        result = verify(
            _make_exec_result(
                "https://intune.microsoft.com/#view/Microsoft_Intune_DeviceSettings/DevicesWindowsMenu/~/policyAnalyticsReport"
            ),
            expected_url_substring=None,
            step_action="Check all the security policy apply to Device:"
        )
        assert result['ok'] is True
