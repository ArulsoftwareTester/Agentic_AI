"""
Intune 站点适配器。

意图：
    当被测 URL 匹配 Intune 域名时，自动使用此适配器处理 Intune 平台特有的行为差异：
    - 语言切换：登录后确保页面为英文
    - 弹窗噪音识别：自动关闭与测试无关的干扰弹窗（Cookie、引导、公告等）
    - 弹框选择器：定位 Intune 页面中特有的弹框 CSS 选择器

使用方式：
    无需手动调用。project_handlers/__init__.py 中的 _REGISTRY 会根据 URL 自动匹配。
    只需确保 IntuneSiteAdapter 已注册到 _REGISTRY 列表。

参考：
    同级目录 oneforma_handler.py 是最完整的实现范例，可对照补充。
"""

import asyncio
import logging
from typing import List, Tuple

from .site_adapter import SiteAdapter

logger = logging.getLogger(__name__)


class IntuneSiteAdapter(SiteAdapter):
    """Intune 平台适配器。"""

    # ============ TODO: 根据实际 Intune 站点域名补充 ============
    # 当被测 URL 的 hostname 包含以下任一字符串时，自动匹配此适配器
    DOMAIN_PATTERNS = [
        "intune.microsoft.com",
        "endpoint.microsoft.com",
    ]

    _NOISE_PATTERNS = [
        "welcome", "hello",
        "tour", "tutorial", "walkthrough",
        "cookie", "privacy", "gdpr", "consent",
        "announcement", "what's new", "release note",
        "survey", "feedback",
        "get started", "try now", "learn more",
        "new features", "recently added",
        "tips", "did you know",
    ]

    def get_noise_patterns(self) -> List[str]:
        return self._NOISE_PATTERNS

    def get_dialog_selectors(self) -> List[str]:
        return [
            ".ms-Dialog:visible",
            ".ms-Modal:visible",
            ".fxs-popup:visible",
            "[role='dialog']:visible",
            ".ms-Callout:visible",
            ".ms-ContextualMenu-Callout:visible",
            ".el-message-box:visible",
            ".el-notification:visible",
            ".el-dialog:visible",
        ]

    async def switch_language(self, page) -> bool:
        """Intune 英文切换。

        当前策略：依赖 browser context locale='en-US' 设置，快速验证后跳过。
        ============ TODO: 若 Intune 有独立语言切换入口，需在此实现 ============
        例如：点击页面右上角设置 → 语言 → English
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
                logger.info(f"[Intune] Language fast-path: nav={js_result['navLang']}, CN={js_result.get('cn', 0)} -> skip")
                return True
        except Exception:
            pass
        return False

    async def is_noise_popup(self, page, popup_locator) -> Tuple[bool, str, str]:
        """Intune 弹框噪音判断。

        策略（按优先级）：
        1. 包含表单元素（input/select/textarea）→ 业务弹框，不关闭
        2. 噪音关键词 + 有关闭按钮 → 干扰弹框，自动关闭
        3. 其余 → 保守不关闭（避免误伤操作弹框）

        ============ TODO: 若 Intune 有特殊弹窗判断逻辑，在此补充 ============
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
        form_selectors = [
            "input:not([type='hidden'])", "select", "textarea",
            ".ms-TextField", ".ms-Dropdown", ".ms-SearchBox",
            ".ms-Toggle", ".ms-ChoiceGroup", ".ms-DatePicker",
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
        close_texts = ["ok", "close", "dismiss", "got it", "cancel", "×",
                        "no thanks", "not now", "maybe later", "skip", "hide"]
        try:
            buttons = await popup_locator.locator(
                "button, [role='button'], span[class*='close'], i[class*='close'], "
                "button.ms-Button--icon, button[aria-label='Close']"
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
