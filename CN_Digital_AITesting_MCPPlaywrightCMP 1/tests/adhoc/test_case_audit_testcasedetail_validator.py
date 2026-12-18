"""Source-contract tests for TestCaseController.ValidateTestCaseDetail.

Spec source: case-generation-pipeline-end-to-end-audit Rule 5 (Task 7).
  - Rule 5: TestCaseController — TestCaseDetail Structural Validator (NEW)

Convention (SOP B7/B9/B10/B11): these tests do NOT run C# code. They read the
TestCaseController.cs source file and assert that the ValidateTestCaseDetail
method and its call site are present with the required conditional-branch
detection contracts (regex patterns, IgnoreCase for English, Tag=0 on fail).
"""
from pathlib import Path

SOURCE_PATH = Path(
    r"d:\EDGE\AI\codenew\cn_digital_aitesting_mcpplaywright\YiSha.Web"
    r"\YiSha.Admin.WebApi\Controllers\TestCaseController.cs"
)
SOURCE = SOURCE_PATH.read_text(encoding="utf-8")


def test_validate_testcasedetail_method_exists():
    """Rule 5: a private ValidateTestCaseDetail method must exist."""
    assert "private string ValidateTestCaseDetail" in SOURCE


def test_method_detects_retry_if_pattern():
    """Rule 5: must detect 'Retry \\w+ if' conditional-branch pattern."""
    assert r"Retry\s+\w+\s+if" in SOURCE


def test_method_detects_if_then_pattern():
    """Rule 5: must detect 'if \\w+ then' conditional-branch pattern."""
    assert r"if\s+\w+\s+then" in SOURCE


def test_method_detects_while_do_pattern():
    """Rule 5: must detect 'while \\w+ do' conditional-branch pattern."""
    assert r"while\s+\w+\s+do" in SOURCE


def test_method_detects_unless_pattern():
    """Rule 5: must detect 'unless' as a word-boundary conditional-branch pattern."""
    assert r"\bunless\b" in SOURCE


def test_method_detects_depending_on_pattern():
    """Rule 5: must detect 'depending on' literal conditional-branch pattern."""
    assert "depending on" in SOURCE


def test_method_detects_chinese_ruguo_pattern():
    """Rule 5: must detect Chinese '如果...就' conditional-branch pattern."""
    assert "如果.{0,30}就" in SOURCE


def test_method_detects_chinese_chongshi_pattern():
    """Rule 5: must detect Chinese '重试' conditional-branch pattern."""
    assert "重试" in SOURCE


def test_method_detects_chinese_dang_shi_pattern():
    """Rule 5: must detect Chinese '当...时' conditional-branch pattern."""
    assert "当.{0,30}时" in SOURCE


def test_method_does_NOT_detect_when_keyword_as_conditional():
    """Rule 5: 'when'/'until'/'wait' must NOT be in the forbidden regex patterns block."""
    block = _extract_conditional_branch_patterns_block()
    assert block, "conditionalBranchPatterns block not found"
    block_lower = block.lower()
    assert "when" not in block_lower
    assert "until" not in block_lower
    assert "wait" not in block_lower


def test_method_uses_RegexOptions_IgnoreCase_for_english():
    """Rule 5: English conditional-branch detection must use RegexOptions.IgnoreCase."""
    assert "RegexOptions.IgnoreCase" in SOURCE


def test_method_returns_null_on_pass():
    """Rule 5: validation pass path must return null."""
    assert "return null" in SOURCE


def test_method_returns_error_message_on_fail():
    """Rule 5: validation fail path must return a 'TestCaseDetail contains conditional-branch' message."""
    assert 'return "TestCaseDetail contains conditional-branch' in SOURCE


def test_method_called_from_CreateTestCaseRunBatch():
    """Rule 5: ValidateTestCaseDetail must be called from CreateTestCaseRunBatch."""
    assert "ValidateTestCaseDetail(tc.TestCaseDetail)" in SOURCE


def test_method_returns_TData_with_Tag_0_on_fail():
    """Rule 5: controller must return TData<RunResultVO> { Tag = 0 } instead of BadRequest on validation fail."""
    assert "Tag = 0" in SOURCE


def _extract_conditional_branch_patterns_block():
    """Return the source slice spanning the conditionalBranchPatterns array."""
    start_marker = "conditionalBranchPatterns = new[]"
    end_marker = "foreach (var p in conditionalBranchPatterns)"
    start = SOURCE.find(start_marker)
    end = SOURCE.find(end_marker)
    if start == -1 or end == -1 or end <= start:
        return ""
    return SOURCE[start:end]
