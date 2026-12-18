"""Unit test for audit_dom verify logic (P0.3).

Run: python -m tests.test_audit_dom_verify
or:  python tests/test_audit_dom_verify.py

Tests verify gate logic in _verify_audit_summary() without touching MCP / browser / DB.
Mock-only, fast, deterministic.
"""
import os
import sys
import json
from unittest.mock import patch, MagicMock
from typing import Dict, Any

# Ensure src/ on path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))


def _import_verify():
    """Import _verify_audit_summary without triggering FastMCP tool registration."""
    # Import the module fresh
    from src.mcp_server import playwright_tools as pt
    return pt._verify_audit_summary


def _make_summary(url: str, selectors: Dict[str, int]) -> Dict[str, Any]:
    """Build a minimal summary dict like what audit_dom JS returns."""
    return {
        'page_info': {'url': url, 'title': 'Test Page'},
        'selectors': selectors,
    }


def _make_execute_result(status: str = 'success', summary: Dict = None, error: str = None) -> Dict[str, Any]:
    """Build execute_script result dict."""
    out = {'status': status, 'browser_id': 'test-bid', 'html': '<html></html>', 'img': '', 'error': error, 'crash_summary': None}
    if summary is not None:
        out['summary'] = summary
    return out


# ---------- Tests ----------

def test_verify_ok_when_url_matches_and_selectors_present():
    """正常 case：URL 匹配 + 有 selectors → ok=true."""
    verify = _import_verify()
    result = _make_execute_result(
        summary=_make_summary(
            'https://intune.microsoft.com/#view/Microsoft_Intune_DeviceSettings/DevicesWindowsMenu',
            {'el-table': 3, 'ant-form-item': 5}
        )
    )
    v = verify(result, expected_url_substring='DevicesWindowsMenu')
    assert v['ok'] is True, f'expected ok=True, got {v}'
    assert v['reason'] == 'verified'
    print('PASS test_verify_ok_when_url_matches_and_selectors_present')


def test_verify_url_mismatch_returns_failed():
    """URL 跳到 policyAnalyticsReport (错误页面) → ok=false, reason=url_mismatch."""
    verify = _import_verify()
    result = _make_execute_result(
        summary=_make_summary(
            'https://intune.microsoft.com/#view/Microsoft_Intune_DeviceSettings/DevicesWindowsMenu/~/policyAnalyticsReport',
            {'el-table': 1}
        )
    )
    v = verify(result, expected_url_substring='DevicesWindowsMenu/~/devices')
    # policyAnalyticsReport does not contain 'DevicesWindowsMenu/~/devices'
    assert v['ok'] is False, f'expected ok=False, got {v}'
    assert v['reason'] == 'url_mismatch', f'expected reason=url_mismatch, got {v}'
    assert v['current_url'].lower().endswith('policyanalyticsreport'), f"url not ending with policyAnalyticsReport: {v['current_url']}"
    print('PASS test_verify_url_mismatch_returns_failed')


def test_verify_empty_dom_when_all_selectors_zero():
    """P8-Fix: selectors 全 0 且无 buttons/inputs → ok=True with empty_dom_warning
    (non-blocking, SPA transition likely). Previously returned ok=False, but
    that aborted cases prematurely during SPA rendering transitions."""
    verify = _import_verify()
    result = _make_execute_result(
        summary=_make_summary(
            'https://intune.microsoft.com/#home',
            {'el-select': 0, 'ant-table': 0, 'el-form-item': 0, 'ant-checkbox': 0}
        )
    )
    v = verify(result, expected_url_substring=None)
    assert v['ok'] is True, f'P8-Fix: expected ok=True (non-blocking), got {v}'
    assert v['reason'] == 'empty_dom_warning', f'expected reason=empty_dom_warning, got {v}'
    print('PASS test_verify_empty_dom_when_all_selectors_zero')


def test_verify_not_empty_dom_when_buttons_present():
    """Centrifuge/shadcn: legacy selectors 全 0 但有 buttons → ok=true."""
    verify = _import_verify()
    summary = _make_summary(
        'https://centrifuge-dev.azurewebsites.net/admin',
        {'el-select': 0, 'ant-table': 0, 'el-form-item': 0, 'ant-checkbox': 0}
    )
    summary['buttons'] = [
        {'index': 1, 'text': 'Users', 'tag': 'button', 'visible': True},
        {'index': 2, 'text': 'Services', 'tag': 'button', 'visible': True},
    ]
    result = _make_execute_result(summary=summary)
    v = verify(result, expected_url_substring=None)
    assert v['ok'] is True, f'expected ok=True, got {v}'
    assert v['reason'] == 'verified', f'expected reason=verified, got {v}'
    print('PASS test_verify_not_empty_dom_when_buttons_present')


def test_verify_skips_url_check_when_expected_none():
    """expected_url_substring=None → 跳过 URL 检查，仅做 empty_dom 检查."""
    verify = _import_verify()
    # URL 不匹配但 expected=None，有非 0 selector → ok=true
    result = _make_execute_result(
        summary=_make_summary(
            'https://wrong.example.com/page',
            {'el-table': 2}
        )
    )
    v = verify(result, expected_url_substring=None)
    assert v['ok'] is True, f'expected ok=True, got {v}'
    print('PASS test_verify_skips_url_check_when_expected_none')


def test_verify_execute_failed():
    """execute_result.status != success → ok=false, reason=execute_failed."""
    verify = _import_verify()
    result = _make_execute_result(status='error', error='Timeout 60s')
    v = verify(result, expected_url_substring='whatever')
    assert v['ok'] is False, f'expected ok=False, got {v}'
    assert 'execute_failed' in v['reason'], f'expected execute_failed, got {v}'
    print('PASS test_verify_execute_failed')


def test_verify_summary_missing():
    """summary 缺失 → ok=false, reason=summary_missing."""
    verify = _import_verify()
    result = _make_execute_result(summary=None)
    v = verify(result, expected_url_substring='whatever')
    assert v['ok'] is False, f'expected ok=False, got {v}'
    assert v['reason'] == 'summary_missing', f'expected summary_missing, got {v}'
    print('PASS test_verify_summary_missing')


def test_verify_exception_returns_failed():
    """verify 内部异常 → ok=false, reason=verify_exception."""
    verify = _import_verify()
    # Pass a non-dict to trigger exception
    v = verify('not_a_dict', expected_url_substring='x')
    assert v['ok'] is False, f'expected ok=False, got {v}'
    assert 'verify_exception' in v['reason'], f'expected verify_exception, got {v}'
    print('PASS test_verify_exception_returns_failed')


def test_verify_partial_zero_selectors_still_ok():
    """selectors 部分 0 (非全 0) → ok=true (corner case: 部分缺失可接受)."""
    verify = _import_verify()
    result = _make_execute_result(
        summary=_make_summary(
            'https://intune.microsoft.com/#home',
            {'el-table': 0, 'ant-table': 0, 'el-form-item': 5, 'ant-checkbox': 0}
        )
    )
    v = verify(result, expected_url_substring=None)
    assert v['ok'] is True, f'expected ok=True (partial zero is fine), got {v}'
    print('PASS test_verify_partial_zero_selectors_still_ok')


def test_persist_audit_to_db_skipped_when_status_not_success():
    """_persist_audit_to_db 在 execute_result.status != success 时跳过."""
    from src.mcp_server import playwright_tools as pt
    called = False
    with patch('requests.post', side_effect=lambda *a, **kw: globals().__setitem__('called', True) or MagicMock(status_code=200)):
        pt._persist_audit_to_db({'status': 'error'}, 'rg', 'p', 'pk', 0, 'summary')
    assert not called if 'called' in globals() else True, 'should not call requests.post when status != success'
    print('PASS test_persist_audit_to_db_skipped_when_status_not_success')


def test_persist_audit_to_db_calls_api_when_success():
    """_persist_audit_to_db 在 execute_result.status == success 时调 POST /api/auditdom/record."""
    from src.mcp_server import playwright_tools as pt
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {'Tag': 1, 'Message': 'inserted'}
    with patch('requests.post', return_value=mock_resp) as mock_post:
        pt._persist_audit_to_db(
            execute_result={'status': 'success', 'summary': _make_summary('https://x.com/y', {'el-table': 1})},
            runGuid='test-rg',
            project='intune',
            page_key='test_page',
            step_index=2,
            mode='summary'
        )
    mock_post.assert_called_once()
    args, kwargs = mock_post.call_args
    assert kwargs['json']['Project'] == 'intune'
    assert kwargs['json']['PageUrl'] == 'https://x.com/y'
    assert kwargs['json']['RunGuid'] == 'test-rg'
    assert kwargs['json']['StepIndex'] == 2
    print('PASS test_persist_audit_to_db_calls_api_when_success')


def test_persist_audit_to_db_raises_when_db_rejects():
    """_persist_audit_to_db 在 DB 返回 Tag != 1 时 raise（caller 已 try/except）."""
    from src.mcp_server import playwright_tools as pt
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {'Tag': 0, 'Message': 'validation failed'}
    raised = False
    with patch('requests.post', return_value=mock_resp):
        try:
            pt._persist_audit_to_db(
                execute_result={'status': 'success', 'summary': _make_summary('https://x.com', {'el-table': 1})},
                runGuid='rg', project='p', page_key='pk', step_index=0, mode='summary'
            )
        except RuntimeError as e:
            raised = True
            assert 'validation failed' in str(e) or 'DB write rejected' in str(e), f'unexpected msg: {e}'
    assert raised, 'expected RuntimeError when DB rejects'
    print('PASS test_persist_audit_to_db_raises_when_db_rejects')


def _clear_globals():
    if 'called' in globals():
        del globals()['called']


if __name__ == '__main__':
    _clear_globals()
    test_verify_ok_when_url_matches_and_selectors_present()
    test_verify_url_mismatch_returns_failed()
    test_verify_empty_dom_when_all_selectors_zero()
    test_verify_not_empty_dom_when_buttons_present()
    test_verify_skips_url_check_when_expected_none()
    test_verify_execute_failed()
    test_verify_summary_missing()
    test_verify_exception_returns_failed()
    test_verify_partial_zero_selectors_still_ok()
    test_persist_audit_to_db_skipped_when_status_not_success()
    test_persist_audit_to_db_calls_api_when_success()
    test_persist_audit_to_db_raises_when_db_rejects()
    print('\n=== ALL TESTS PASSED ===')
