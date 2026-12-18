"""P-Fix-SelectedExistence (R6) — verify dropdown selected 断言 existence 语义.

Background (batch 8b1c117c B-family ×3 — Edit TB-2/4 Step7):
    TSC action="验证标签Languages组合框内的内容不能被清除" → C# ResolveVerifyText
    归一 expectation="verify 'Languages' dropdown"（label 塞进引号）→
    Python _infer_assertion_from_expectation selected 默认分支
    expected = value or _extract_quoted(exp) = "Languages" == label →
    模板 selected 分支与页面 tags 严格比较，tags 空 →
    "No selected value in dropdown" 误判失败。

Fix:
    1. verify_intent.py selected 默认路由：保留类关键词 OR expected==label
       同名信号 → expected 置空 + existence_only=True。
    2. normalize 输出重建 assertion dict 时 passthrough existence_only。
    3. verify_runtime.py.tpl selected 分支：existence_only 时断言 tags 非空
       （空 → STATE_MISMATCH 诚实失败，非静默 pass）。
"""
import os
import sys

REPO_ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from src.mcp_server.verify_engine.verify_intent import normalize_verify_intent  # noqa: E402

# 引擎实际收到的 MCP Tool Args（DebugInfoEntity 证据，TC=969267119927599104 Step7）
B_FAMILY_INTENT = {
    "action": "verify",
    "expectation": "verify 'Languages' dropdown",
    "highlight": True,
    "expected": True,
    "target": {
        "type": "dropdown",
        "expected": True,
        "semantic_locator": {"context": "form", "label": "Languages"},
    },
    "step_action": "verify 'Languages' dropdown",
}


def _norm(intent):
    return normalize_verify_intent(intent)


def test_b_family_expected_is_label_to_existence():
    """expected==label 同名信号（C# 归一化指纹）→ existence，expected 置空."""
    sem = _norm(B_FAMILY_INTENT)
    a = sem["assertion"]
    assert a["type"] == "selected"
    assert a["expected"] == "", f"expected must be empty, got {a['expected']!r}"
    assert a.get("existence_only") is True


def test_keep_value_keyword_zh():
    """中文保留类关键词透传场景 → existence."""
    sem = _norm({
        "action": "verify",
        "expectation": "验证Languages下拉框已选内容不能被清除",
        "target": {"type": "dropdown",
                   "semantic_locator": {"context": "form", "label": "Languages"}},
    })
    a = sem["assertion"]
    assert a["type"] == "selected"
    assert a["expected"] == ""
    assert a.get("existence_only") is True


def test_real_expected_value_keeps_strict_compare():
    """期望值是真业务值（与 label 不同名）→ 保持严格比较，无 existence_only."""
    sem = _norm({
        "action": "verify",
        "expectation": "verify 'Status' dropdown",
        "target": {"type": "dropdown",
                   "semantic_locator": {"context": "form", "label": "Status"}},
        "value": "Active",
    })
    a = sem["assertion"]
    assert a["type"] == "selected"
    assert a["expected"] == "Active"
    assert a.get("existence_only") is None


def test_no_label_no_false_existence():
    """label 为空时同名信号不触发（避免空==空误判）——无引号无 value 时 expected 空
    本来就是 existence 形态，但不应带 existence_only 标记（保持 legacy 行为）."""
    sem = _norm({
        "action": "verify",
        "expectation": "verify dropdown selection",
        "target": {"type": "dropdown", "semantic_locator": {"context": "form"}},
    })
    a = sem["assertion"]
    assert a["type"] == "selected"
    # label 空 → _dd_expected_is_label False；exp 无保留关键词 → legacy 分支
    assert a.get("existence_only") is None


def test_lowercase_label_variant():
    """variant 2（label=languages 小写）同样命中同名信号."""
    sem = _norm({
        "action": "verify",
        "expectation": "verify 'languages' dropdown",
        "target": {"type": "dropdown",
                   "semantic_locator": {"context": "form", "label": "languages"}},
    })
    a = sem["assertion"]
    assert a["expected"] == ""
    assert a.get("existence_only") is True


def test_template_has_existence_branch():
    """verify_runtime.py.tpl selected 分支必须包含 existence_only 检查，
    且位于 _exp_tokens 空分支（elif）内，tags 空 → STATE_MISMATCH."""
    tpl = os.path.join(
        REPO_ROOT, "src", "mcp_server", "verify_engine", "templates",
        "verify_runtime.py.tpl")
    with open(tpl, encoding="utf-8") as f:
        content = f.read()
    assert "_assertion.get(\"existence_only\")" in content
    assert "No selected value in dropdown (existence check)" in content
    assert '"_root_cause": "STATE_MISMATCH"' in content
    # elif 顺序：existence 分支必须在严格比较分支之后
    assert content.index("if _exp_tokens:") < content.index("existence_only")
