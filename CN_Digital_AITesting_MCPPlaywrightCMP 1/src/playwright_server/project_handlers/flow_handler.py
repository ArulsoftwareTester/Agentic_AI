"""
Flow (Power Automate) 站点适配器。

意图：
    当被测 URL 匹配 Flow/Power Automate 域名时，自动使用此适配器处理 Flow 平台特有的行为差异：
    - 语言切换：登录后确保页面为英文
    - 弹窗噪音识别：自动关闭与测试无关的干扰弹窗（Cookie、引导、公告等）
    - 弹框选择器：定位 Flow 页面中特有的弹框 CSS 选择器

使用方式：
    无需手动调用。project_handlers/__init__.py 中的 _REGISTRY 会根据 URL 自动匹配。
    只需确保 FlowSiteAdapter 已注册到 _REGISTRY 列表。

参考：
    同级目录 oneforma_handler.py 是最完整的实现范例，可对照补充。
"""

import asyncio
import logging
from typing import List, Tuple

from .site_adapter import SiteAdapter

logger = logging.getLogger(__name__)


class FlowSiteAdapter(SiteAdapter):
    """Flow (Power Automate) 平台适配器。"""

    # ============ TODO: 根据实际 Flow 站点域名补充 ============
    # 当被测 URL 的 hostname 包含以下任一字符串时，自动匹配此适配器
    DOMAIN_PATTERNS = [
        "flow.microsoft.com",
        "make.powerautomate.com",
        "powerautomate.microsoft.com",
        # Flow QA (Centific internal)
        "flow-qa.centific.com",
        "flow.centific.com",
    ]

    # ============ TODO: 根据实际 Flow 站点弹窗内容补充噪音关键词 ============
    # 这些关键词用于判断弹窗是否为与测试无关的干扰弹窗
    # 匹配到关键词 + 有关闭按钮 → 自动关闭该弹窗
    _NOISE_PATTERNS = [
        # 欢迎/引导类
        "welcome", "hello",
        # 引导/教程/新手引导
        "tour", "tutorial", "walkthrough", "onboarding",
        # Cookie/隐私
        "cookie", "privacy", "gdpr", "consent",
        # 公告/通知
        "announcement", "what's new", "release note",
        # 调查/反馈
        "survey", "feedback",
        # 推荐/推广
        "subscribe", "newsletter", "recommend", "suggest", "try now",
    ]

    def get_noise_patterns(self) -> List[str]:
        return self._NOISE_PATTERNS

    # ============ TODO: 根据实际 Flow 站点 UI 框架补充弹框选择器 ============
    # Flow 使用 Microsoft Fluent UI，可能需要补充对应选择器
    # 当前使用 Element UI 选择器作为兜底
    def get_dialog_selectors(self) -> List[str]:
        return [
            # Ant Design (Flow uses Ant Design Vue)
            ".ant-modal-wrap:visible",
            ".ant-modal:visible",
            ".ant-popover:visible",
            ".ant-message:visible",
            ".ant-notification:visible",
            ".ant-alert:visible",
            # Element UI (fallback)
            ".el-message-box:visible",
            ".el-notification:visible",
            ".el-dialog:visible",
            ".el-overlay:visible",
            # Generic dialog
            "[role='dialog']:visible",
        ]

    async def switch_language(self, page) -> bool:
        """Flow 英文切换。

        当前策略：依赖 browser context locale='en-US' 设置，快速验证后跳过。
        ============ TODO: 若 Flow 有独立语言切换入口，需在此实现 ============
        例如：点击页面右上角设置齿轮 → 语言 → English
        """
        try:
            js_result = await page.evaluate("""
                (() => {
                    const navLang = navigator.language || '';
                    const body = document.body ? (document.body.innerText || '') : '';
                    const cnChars = (body.substring(0, 400).match(/[\\u4e00-\\u9fff]/g) || []).length;
                    return {navLang: navLang, cn: cnChars};
                })()
            """)
            if js_result.get('navLang', '').startswith('en') and js_result.get('cn', 0) < 5:
                logger.info(f"[Flow] Language fast-path: nav={js_result['navLang']}, CN={js_result.get('cn', 0)} -> skip")
                return True
        except Exception:
            pass
        return False

    async def is_noise_popup(self, page, popup_locator) -> Tuple[bool, str, str]:
        """Flow 弹框噪音判断。

        策略（按优先级）：
        1. 包含表单元素（input/select/textarea）→ 业务弹框，不关闭
        2. 噪音关键词 + 有关闭按钮 → 干扰弹框，自动关闭
        3. 其余 → 保守不关闭（避免误伤操作弹框）

        ============ TODO: 若 Flow 有特殊弹窗判断逻辑，在此补充 ============
        """
        try:
            text = await popup_locator.inner_text()
            text_lower = text.lower().strip()
            if not text_lower:
                return False, "empty", ""

            text_snippet = text_lower[:150].replace('\n', ' ')

            has_form = await self._has_form_elements(popup_locator)
            if has_form:
                return False, "has_form_elements", text_snippet

            matched = [p for p in self._NOISE_PATTERNS if p in text_lower]
            if matched:
                has_close = await self._has_close_button(popup_locator)
                if has_close:
                    return True, f"noise_patterns={matched[:3]}", text_snippet

            return False, "uncertain", text_snippet
        except Exception:
            return False, "error", ""

    async def _has_form_elements(self, popup_locator) -> bool:
        """检查弹框是否包含表单元素。包含表单 → 业务弹框，不应被自动关闭。"""
        form_selectors = [
            # Standard form elements
            "input:not([type='hidden'])", "select", "textarea",
            # Ant Design form components
            ".ant-input", ".ant-select", ".ant-picker", ".ant-checkbox",
            ".ant-radio", ".ant-switch", ".ant-input-number",
            # Element UI form components
            ".el-select", ".el-input",
        ]
        try:
            for sel in form_selectors:
                if await popup_locator.locator(sel).count() > 0:
                    return True
        except Exception:
            pass
        return False

    async def _has_close_button(self, popup_locator) -> bool:
        """检查弹框是否有可见的关闭按钮。"""
        # ============ TODO: 若 Flow 弹框关闭按钮文本不同，补充到 close_texts ============
        close_texts = ["ok", "close", "dismiss", "got it", "cancel", "×"]
        try:
            buttons = await popup_locator.locator(
                "button, [role='button'], span[class*='close'], i[class*='close']"
            ).all()
            for btn in buttons:
                try:
                    btn_text = (await btn.text_content() or "").lower().strip()
                    if btn_text in close_texts or (len(btn_text) <= 1 and btn_text):
                        if await btn.is_visible():
                            return True
                except Exception:
                    pass
        except Exception:
            pass
        return False
