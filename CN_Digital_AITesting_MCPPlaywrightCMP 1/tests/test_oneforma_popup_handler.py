"""OneForma 弹窗识别 / 表单操作 单元测试（1.1 续）。

测试目标：
  1. 噪音关键词匹配（OneForma 专属：on hold / KYC / cookie / survey 等）
  2. 强制关闭关键词识别（_FORCE_DISMISS_PATTERNS）
  3. 表单元素检测（_has_form_elements）— 业务弹框不被关闭
  4. KYC 弹窗识别（_is_kyc_dialog）
  5. 关闭按钮识别（_has_close_button）
  6. 域名匹配（DOMAIN_PATTERNS）
  7. 弹窗选择器配置（get_dialog_selectors）— 覆盖 Element UI 全套

设计要点：
  - 不启动浏览器，使用 Mock Locator 模拟 Playwright Locator 行为
  - 测试纯逻辑分支，保证可重复性
  - 覆盖 OneForma 特有弹窗：on hold job / KYC 身份验证 / 保存成功通知
"""
import asyncio
import os
import sys
import unittest
from typing import List
from unittest.mock import AsyncMock, MagicMock, patch

_PROJECT_ROOT = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..")
)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from src.playwright_server.project_handlers.oneforma_handler import (
    OneFormaSiteAdapter,
)


def _run_async(coro):
    """运行协程并返回结果，兼容 Python 3.10+（避免 get_event_loop 弃用警告）。
    每次新建 event loop 并关闭，避免跨用例状态泄漏。"""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


class MockLocator:
    """模拟 Playwright Locator，支持 inner_text / get_attribute / locator / count / is_visible。

    用法：
        loc = MockLocator(text="On Hold Job", class_attr="el-message-box",
                          form_selectors=[], buttons=[{"text": "OK", "visible": True}])
        # 在 is_noise_popup 中调用：
        # - await loc.inner_text() → "On Hold Job"
        # - await loc.get_attribute("class") → "el-message-box"
        # - await loc.locator(sel).count() → 0 (form_selectors 为空)
        # - await loc.locator("button, ...").all() → [MockBtn]
    """

    def __init__(
        self,
        text: str = "",
        class_attr: str = "",
        role_attr: str = "",
        form_selectors: List[str] = None,
        buttons: List[dict] = None,
        inner_kyc_count: int = 0,
    ):
        self._text = text
        self._class_attr = class_attr
        self._role_attr = role_attr
        self._form_selectors = set(form_selectors or [])
        self._buttons = buttons or []
        self._inner_kyc_count = inner_kyc_count

    async def inner_text(self) -> str:
        return self._text

    async def get_attribute(self, name: str) -> str:
        if name == "class":
            return self._class_attr
        if name == "role":
            return self._role_attr
        return ""

    def locator(self, selector: str):
        # 表单元素检测
        if selector in [
            "input:not([type='hidden'])",
            "select",
            "textarea",
            ".el-select",
            ".el-input",
            ".el-cascader",
        ]:
            if selector in self._form_selectors:
                return _CountLocator(1)
            return _CountLocator(0)

        # KYC class 检测
        if selector == ".kyc-expired-dialog":
            return _CountLocator(self._inner_kyc_count)

        # 关闭按钮 / 业务操作按钮检测（_has_close_button / _has_action_buttons）
        if selector in (
            "button, [role='button'], a, span[class*='close'], i[class*='close']",
            "button, [role='button'], a",
        ):
            return _ButtonsLocator(self._buttons)

        # KYC dismiss button
        if selector == ".kyc-expired-dialog__btn-try-later":
            return _ButtonLocator(next((b for b in self._buttons if "try later" in b.get("text", "").lower()), {"visible": False}))

        return _CountLocator(0)


class _CountLocator:
    """子 locator，仅支持 count()。"""
    def __init__(self, count: int):
        self._count = count

    async def count(self) -> int:
        return self._count


class _ButtonLocator:
    """单个按钮 locator，支持 is_visible(timeout)。"""
    def __init__(self, btn: dict):
        self._btn = btn

    def first(self):
        return self

    async def is_visible(self, timeout: int = 200) -> bool:
        return self._btn.get("visible", False)


class _ButtonsLocator:
    """按钮列表 locator，支持 all() 返回按钮 Mock。"""
    def __init__(self, buttons: List[dict]):
        self._buttons = buttons

    async def all(self) -> List["_BtnMock"]:
        return [_BtnMock(b) for b in self._buttons]


class _BtnMock:
    """单个按钮 mock，支持 text_content() + is_visible()。"""
    def __init__(self, btn: dict):
        self._btn = btn

    async def text_content(self) -> str:
        return self._btn.get("text", "")

    async def is_visible(self) -> bool:
        return self._btn.get("visible", False)


class TestOneFormaDomainPatterns(unittest.TestCase):
    """域名匹配测试。"""

    def test_domain_patterns_include_oneforma_variants(self):
        """覆盖 OneForma 各环境域名变体。"""
        patterns = OneFormaSiteAdapter.DOMAIN_PATTERNS
        self.assertIn("oneforma.com", patterns)
        self.assertIn("oneforma2.com", patterns)
        self.assertIn("stg-web.oneforma", patterns)


class TestOneFormaNoisePatterns(unittest.TestCase):
    """噪音关键词匹配测试。"""

    def test_on_hold_in_noise_patterns(self):
        """on hold / on-hold 必须在噪音列表（OneForma 干扰弹窗）。"""
        patterns = OneFormaSiteAdapter().get_noise_patterns()
        self.assertIn("on hold", patterns)
        self.assertIn("on-hold", patterns)

    def test_cookie_privacy_in_noise_patterns(self):
        """cookie / privacy / gdpr 必须在噪音列表。"""
        patterns = OneFormaSiteAdapter().get_noise_patterns()
        self.assertIn("cookie", patterns)
        self.assertIn("privacy", patterns)
        self.assertIn("gdpr", patterns)

    def test_survey_feedback_in_noise_patterns(self):
        """survey / feedback 在噪音列表。"""
        patterns = OneFormaSiteAdapter().get_noise_patterns()
        self.assertIn("survey", patterns)
        self.assertIn("feedback", patterns)

    def test_force_dismiss_patterns(self):
        """强制关闭关键词（即使有表单也关闭）。"""
        patterns = OneFormaSiteAdapter._FORCE_DISMISS_PATTERNS
        self.assertIn("on hold", patterns)
        self.assertIn("on-hold", patterns)
        self.assertIn("identity verification", patterns)


class TestOneFormaDialogSelectors(unittest.TestCase):
    """弹窗选择器配置测试。"""

    def test_dialog_selectors_include_element_ui(self):
        """必须覆盖 Element UI 全套弹窗选择器。"""
        selectors = OneFormaSiteAdapter().get_dialog_selectors()
        # Element UI 弹窗
        self.assertIn(".el-message-box:visible", selectors)
        self.assertIn(".el-notification:visible", selectors)
        self.assertIn(".el-overlay:visible", selectors)
        self.assertIn(".el-dialog:visible", selectors)

    def test_dialog_selectors_include_toast_snackbar(self):
        """toast / snackbar 选择器存在。"""
        selectors = OneFormaSiteAdapter().get_dialog_selectors()
        self.assertIn(".toast:visible", selectors)
        self.assertIn(".snackbar:visible", selectors)


class TestOneFormaIsNoisePopup(unittest.TestCase):
    """is_noise_popup 核心判断逻辑测试。"""

    def setUp(self):
        self.adapter = OneFormaSiteAdapter()
        self.page = MagicMock()  # is_noise_popup 不直接用 page

    def _run(self, locator: MockLocator):
        return _run_async(self.adapter.is_noise_popup(self.page, locator))

    def test_on_hold_popup_force_dismissed_with_close_button(self):
        """on hold 弹窗 + 关闭按钮 → 强制关闭（即使无表单元素也关闭）。"""
        loc = MockLocator(
            text="Job On Hold\nPlease try later",
            class_attr="el-message-box",
            buttons=[{"text": "OK", "visible": True}],
        )
        is_noise, reason, snippet = self._run(loc)
        self.assertTrue(is_noise)
        self.assertIn("force_dismiss", reason)

    def test_on_hold_popup_with_form_still_dismissed(self):
        """on hold 弹窗 + 表单元素 → 仍强制关闭（_FORCE_DISMISS_PATTERNS 优先级最高）。"""
        loc = MockLocator(
            text="On Hold Job Notification",
            class_attr="el-dialog",
            form_selectors=["input:not([type='hidden'])"],  # 含表单
            buttons=[{"text": "Close", "visible": True}],
        )
        is_noise, reason, snippet = self._run(loc)
        self.assertTrue(is_noise, "on hold 即使含表单也应强制关闭")
        self.assertIn("force_dismiss", reason)

    def test_kyc_dialog_recognized(self):
        """KYC 身份验证弹窗 → 通过 class 识别。"""
        loc = MockLocator(
            text="Identity Verification",
            class_attr="kyc-expired-dialog",
            inner_kyc_count=1,
            buttons=[{"text": "Try Later", "visible": True}],
        )
        is_noise, reason, snippet = self._run(loc)
        self.assertTrue(is_noise)
        self.assertEqual("kyc_expired_dialog", reason)

    def test_kyc_dialog_via_text(self):
        """KYC 弹窗通过文本识别（identity verification + try later）。"""
        loc = MockLocator(
            text="Identity Verification Please try later or start verification",
            class_attr="el-dialog",
            buttons=[{"text": "Try Later", "visible": True}],
        )
        is_noise, reason, snippet = self._run(loc)
        self.assertTrue(is_noise)
        self.assertEqual("kyc_expired_dialog", reason)

    def test_business_popup_with_form_not_dismissed(self):
        """含表单元素的业务弹框 → 不关闭（避免误伤操作弹框）。"""
        loc = MockLocator(
            text="Create New Job\nEnter job name",
            class_attr="el-dialog",
            form_selectors=["input:not([type='hidden'])"],
            buttons=[{"text": "Submit", "visible": True}],
        )
        is_noise, reason, snippet = self._run(loc)
        self.assertFalse(is_noise)
        self.assertEqual("has_form_elements", reason)

    def test_cookie_popup_dismissed_with_close_button(self):
        """cookie 弹窗 + 关闭按钮 → 关闭。"""
        loc = MockLocator(
            text="This site uses cookies to improve your experience.",
            class_attr="el-notification",
            buttons=[{"text": "Got it", "visible": True}],
        )
        is_noise, reason, snippet = self._run(loc)
        self.assertTrue(is_noise)
        self.assertIn("noise_patterns", reason)
        self.assertIn("cookie", reason)

    def test_job_application_wizard_not_dismissed_despite_survey_word(self):
        """Job Application 向导文案含 surveys + CONTINUE → 保留（勿当噪音关掉）。"""
        loc = MockLocator(
            text=(
                "1 job application 2 surveys 3 certifications 4 recruiter review "
                "you're applying"
            ),
            class_attr="el-dialog",
            buttons=[
                {"text": "×", "visible": True},
                {"text": "CONTINUE", "visible": True},
            ],
        )
        is_noise, reason, snippet = self._run(loc)
        self.assertFalse(is_noise, "业务向导含 CONTINUE 不应因 surveys 被关")
        self.assertEqual("has_action_buttons", reason)

    def test_cookie_popup_without_close_button_not_dismissed(self):
        """cookie 弹窗无关闭按钮 → 不关闭（保守策略）。"""
        loc = MockLocator(
            text="We use cookies",
            class_attr="el-notification",
            buttons=[],  # 无按钮
        )
        is_noise, reason, snippet = self._run(loc)
        self.assertFalse(is_noise, "无关闭按钮时不应关闭")

    def test_role_log_popup_dismissed(self):
        """role=log 的弹窗 → 视为系统日志，关闭。"""
        loc = MockLocator(
            text="Some log message",
            class_attr="el-notification",
            role_attr="log",
            buttons=[{"text": "Close", "visible": True}],
        )
        is_noise, reason, snippet = self._run(loc)
        self.assertTrue(is_noise)
        self.assertEqual("role=log", reason)

    def test_notification_class_fallback_dismissed(self):
        """纯通知类弹窗（el-message-box / el-notification）兜底关闭。"""
        # 无噪音关键词、无表单元素、非 role=log
        loc = MockLocator(
            text="Save Success",
            class_attr="el-message-box",
            buttons=[{"text": "OK", "visible": True}],
        )
        is_noise, reason, snippet = self._run(loc)
        self.assertTrue(is_noise, "el-message-box 通知应兜底关闭")
        self.assertEqual("notification_class_fallback", reason)

    def test_el_notification_class_fallback_dismissed(self):
        """el-notification 通知类兜底关闭。"""
        loc = MockLocator(
            text="Operation completed",
            class_attr="el-notification",
            buttons=[{"text": "×", "visible": True}],
        )
        is_noise, reason, snippet = self._run(loc)
        self.assertTrue(is_noise)
        self.assertEqual("notification_class_fallback", reason)

    def test_uncertain_popup_not_dismissed(self):
        """无特征弹窗 → conservative 不关闭。"""
        loc = MockLocator(
            text="Some random content",
            class_attr="custom-dialog",
            buttons=[{"text": "Submit", "visible": True}],  # 非关闭按钮
        )
        is_noise, reason, snippet = self._run(loc)
        self.assertFalse(is_noise)
        self.assertEqual("uncertain", reason)

    def test_empty_text_popup_not_dismissed(self):
        """空文本弹窗 → 不关闭。"""
        loc = MockLocator(text="", class_attr="el-dialog")
        is_noise, reason, snippet = self._run(loc)
        self.assertFalse(is_noise)
        self.assertEqual("empty", reason)


class TestOneFormaHasFormElements(unittest.TestCase):
    """_has_form_elements 表单元素检测测试。"""

    def setUp(self):
        self.adapter = OneFormaSiteAdapter()

    def _has_form(self, form_selectors: List[str]):
        loc = MockLocator(form_selectors=form_selectors)
        return _run_async(self.adapter._has_form_elements(loc))

    def test_input_visible_returns_true(self):
        self.assertTrue(self._has_form(["input:not([type='hidden'])"]))

    def test_select_visible_returns_true(self):
        self.assertTrue(self._has_form(["select"]))

    def test_textarea_visible_returns_true(self):
        self.assertTrue(self._has_form(["textarea"]))

    def test_el_select_visible_returns_true(self):
        self.assertTrue(self._has_form([".el-select"]))

    def test_el_input_visible_returns_true(self):
        self.assertTrue(self._has_form([".el-input"]))

    def test_no_form_returns_false(self):
        self.assertFalse(self._has_form([]))


class TestOneFormaKycDialog(unittest.TestCase):
    """_is_kyc_dialog KYC 弹窗识别测试。"""

    def setUp(self):
        self.adapter = OneFormaSiteAdapter()

    def _is_kyc(self, text: str = "", class_attr: str = "", inner_kyc_count: int = 0):
        loc = MockLocator(
            text=text,
            class_attr=class_attr,
            inner_kyc_count=inner_kyc_count,
        )
        text_lower = text.lower()
        return _run_async(self.adapter._is_kyc_dialog(loc, text_lower))

    def test_kyc_via_class_attr(self):
        self.assertTrue(self._is_kyc(class_attr="kyc-expired-dialog"))

    def test_kyc_via_inner_class(self):
        self.assertTrue(self._is_kyc(inner_kyc_count=1))

    def test_kyc_via_text_identity_verification_try_later(self):
        text = "Identity Verification Please try later"
        self.assertTrue(self._is_kyc(text=text))

    def test_kyc_via_text_identity_verification_start_verification(self):
        text = "Identity Verification Start verification"
        self.assertTrue(self._is_kyc(text=text))

    def test_non_kyc_dialog(self):
        self.assertFalse(self._is_kyc(text="Some other dialog", class_attr="el-dialog"))


class TestOneFormaHasCloseButton(unittest.TestCase):
    """_has_close_button 关闭按钮识别测试。"""

    def setUp(self):
        self.adapter = OneFormaSiteAdapter()

    def _has_close(self, buttons: List[dict]):
        loc = MockLocator(buttons=buttons)
        return _run_async(self.adapter._has_close_button(loc))

    def test_ok_button_recognized(self):
        self.assertTrue(self._has_close([{"text": "OK", "visible": True}]))

    def test_close_button_recognized(self):
        self.assertTrue(self._has_close([{"text": "Close", "visible": True}]))

    def test_got_it_button_recognized(self):
        self.assertTrue(self._has_close([{"text": "Got it", "visible": True}]))

    def test_chinese_close_buttons(self):
        self.assertTrue(self._has_close([{"text": "关闭", "visible": True}]))
        self.assertTrue(self._has_close([{"text": "确定", "visible": True}]))
        self.assertTrue(self._has_close([{"text": "取消", "visible": True}]))

    def test_x_symbol_button_recognized(self):
        self.assertTrue(self._has_close([{"text": "×", "visible": True}]))
        self.assertTrue(self._has_close([{"text": "✕", "visible": True}]))

    def test_try_later_button_recognized(self):
        self.assertTrue(self._has_close([{"text": "Try Later", "visible": True}]))

    def test_chinese_slightly_later_button_recognized(self):
        self.assertTrue(self._has_close([{"text": "稍后", "visible": True}]))

    def test_submit_button_not_recognized(self):
        """Submit / Save / Confirm 等业务按钮不算关闭按钮。"""
        self.assertFalse(self._has_close([{"text": "Submit", "visible": True}]))

    def test_invisible_close_button_not_recognized(self):
        """关闭按钮不可见 → 不算。"""
        self.assertFalse(self._has_close([{"text": "OK", "visible": False}]))

    def test_no_buttons(self):
        self.assertFalse(self._has_close([]))


if __name__ == "__main__":
    unittest.main()
