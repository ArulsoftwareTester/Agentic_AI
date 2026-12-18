"""dismiss 上下文评分 + 加分机制 单元测试（P1.3）。

验证场景：
1. 用户案例：步骤验证 "save success" → 弹窗显示 "save success" → 应保留（不关闭）
2. 反向案例：步骤无关 + 弹窗为通知类 → 应正常关闭（bonus=0）
3. 边界：step_context 为空 → 行为等价于原逻辑（bonus=0）
4. 验证意图加分 > 纯内容重叠加分
5. 提取 step_context：注释 + 字符串字面量
"""
import os
import sys
import unittest

# 让测试能在不启动 MCP 服务的情况下导入 playwright_manager
_PROJECT_ROOT = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..")
)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)


class DismissContextScoringTests(unittest.TestCase):
    """P1.3 评分机制的核心逻辑测试（不依赖浏览器）。"""

    def setUp(self):
        # 延迟导入，避免 playwright_manager 顶层副作用影响测试收集
        from src.playwright_server.playwright_manager import (
            AsyncPlaywrightController,
        )
        self.cls = AsyncPlaywrightController

    # ─── _extract_step_context ───

    def test_extract_step_context_from_comments_and_strings(self):
        """注释和字符串字面量都应被提取，结果小写化。"""
        script = (
            "# Step: verify save success notification\n"
            "expected = 'Save Success'\n"
            "assert 'save success' in page_text\n"
        )
        ctx = self.cls._extract_step_context(script)
        self.assertIn("step: verify save success notification", ctx)
        self.assertIn("save success", ctx)
        # 长度被截断到 800
        self.assertLessEqual(len(ctx), 800)

    def test_extract_step_context_empty_for_no_context(self):
        """无注释/字符串 → 返回空串（评分降级为 0）。"""
        ctx = self.cls._extract_step_context("x = 1 + 2\ny = x * 3")
        self.assertEqual(ctx, "")

    def test_extract_step_context_none_input(self):
        self.assertEqual(self.cls._extract_step_context(""), "")
        self.assertEqual(self.cls._extract_step_context(None), "")

    # ─── _compute_preserve_bonus ───

    def test_user_case_save_success_with_intent_should_preserve(self):
        """用户案例：步骤验证 save success → 弹窗显示 save success → bonus >= 阈值 → 保留。

        场景：步骤脚本 `# verify save success` + `assert 'save success' in text`
        弹窗文本：'Save Success — Your changes have been saved.'
        期望：bonus >= 50（threshold）→ 覆盖为保留
        """
        step_context = self.cls._extract_step_context(
            "# verify save success notification\n"
            "assert 'save success' in text\n"
        )
        popup_snippet = "save success — your changes have been saved"
        bonus = self.cls._compute_preserve_bonus(step_context, popup_snippet)

        self.assertGreaterEqual(
            bonus,
            self.cls._PRESERVE_BONUS_THRESHOLD,
            f"步骤意图明确验证 save success，bonus 应 ≥ 阈值，实际 {bonus}",
        )

    def test_no_intent_keywords_lower_bonus(self):
        """无验证意图关键词 → 仅内容重叠 → 加分较小，可能不到阈值。"""
        # step_context 只有 "save success" 字符串，无 verify/assert 等关键词
        step_context = "save success"
        popup_snippet = "save success — your changes have been saved"
        bonus = self.cls._compute_preserve_bonus(step_context, popup_snippet)

        # 内容重叠加分 = 8/token（save, success 两个 token = 16），低于阈值 50
        self.assertLess(bonus, self.cls._PRESERVE_BONUS_THRESHOLD)
        self.assertGreater(bonus, 0)

    def test_intent_bonus_greater_than_content_bonus(self):
        """相同重叠下，验证意图加分 > 纯内容加分。"""
        popup = "save success"
        ctx_with_intent = "verify save success"
        ctx_no_intent = "remember save success note"

        b1 = self.cls._compute_preserve_bonus(ctx_with_intent, popup)
        b2 = self.cls._compute_preserve_bonus(ctx_no_intent, popup)
        self.assertGreater(b1, b2, "验证意图加分应高于纯内容加分")

    def test_empty_step_context_returns_zero(self):
        """step_context 空 → bonus=0（行为等价原逻辑）。"""
        bonus = self.cls._compute_preserve_bonus("", "save success")
        self.assertEqual(bonus, 0)

    def test_empty_popup_snippet_returns_zero(self):
        """弹窗文本空 → bonus=0。"""
        bonus = self.cls._compute_preserve_bonus("verify save success", "")
        self.assertEqual(bonus, 0)

    def test_no_overlap_returns_zero(self):
        """步骤与弹窗无重叠 → bonus=0（正常关闭）。"""
        step_context = "verify user profile loaded"
        popup_snippet = "save success — your changes have been saved"
        bonus = self.cls._compute_preserve_bonus(step_context, popup_snippet)
        self.assertEqual(bonus, 0)

    def test_threshold_value_reasonable(self):
        """阈值校验：≥50 → 至少 2 个意图命中或 6+ 内容命中。"""
        self.assertEqual(self.cls._PRESERVE_BONUS_THRESHOLD, 50)
        self.assertEqual(self.cls._INTENT_BONUS_PER_HIT, 25)
        self.assertEqual(self.cls._CONTENT_BONUS_PER_HIT, 8)

    def test_intent_keywords_include_core_verbs(self):
        """验证意图关键词覆盖核心断言/验证动词。"""
        keywords = self.cls._STEP_INTENT_KEYWORDS
        for must_have in ("verify", "expect", "assert", "check", "validate", "confirm"):
            self.assertIn(must_have, keywords, f"意图关键词缺少 {must_have}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
