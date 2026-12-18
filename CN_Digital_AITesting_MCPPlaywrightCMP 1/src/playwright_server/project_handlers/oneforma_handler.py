"""
OneForma 站点适配器。

处理 OneForma 平台特有的语言切换、弹窗识别逻辑。
"""

import asyncio
import logging
from typing import List, Tuple

from .site_adapter import SiteAdapter

logger = logging.getLogger(__name__)


class OneFormaSiteAdapter(SiteAdapter):
    """OneForma 平台适配器。"""

    DOMAIN_PATTERNS = [
        "oneforma.com",
        "oneforma2.com",
        "stg-web.oneforma",
    ]

    # ─── OneForma 弹框噪音关键词 ───
    # 严格模式：仅匹配确定无关的内容，避免误伤操作相关弹框
    _NOISE_PATTERNS = [
        # 欢迎/引导类
        "welcome", "hello", "good morning", "good afternoon",
        "guide", "tour", "tutorial", "walkthrough",
        "onboarding",
        # 公告/通知
        "announcement", "what's new", "release note",
        "new feature", "update available", "upgrade",
        # Cookie/隐私
        "cookie", "privacy", "gdpr", "consent",
        # 推荐/推广
        "recommend", "suggest", "try now", "check it out",
        "subscribe", "newsletter", "follow us",
        # 调查/反馈
        "survey", "feedback", "rate us",
        # 成就/徽章
        "congratulations", "achievement", "badge",
        # 会话过期
        "session expired",
        # On Hold Job 弹窗（干扰后续操作，需关闭）
        "on hold", "on-hold",
    ]

    def get_noise_patterns(self) -> List[str]:
        return self._NOISE_PATTERNS

    def get_dialog_selectors(self) -> List[str]:
        return [
            ".el-message-box:visible",       # Element UI message box
            ".el-notification:visible",      # Element UI notification
            ".el-overlay:visible",           # Element Plus overlay (dialog/drawer wrapper)
            ".toast:visible",                # toast 提示
            ".snackbar:visible",             # snackbar
            ".el-dialog:visible",            # Element UI dialog（最后，因可能是操作弹框）
        ]

    # ─── 语言切换 ───

    async def switch_language(self, page) -> bool:
        """OneForma 英文切换。
        
        依赖 browser context locale='en-US' 设置，快速验证后跳过。
        """
        try:
            # 快速路径：navigator.language 已是 en
            js_result = await page.evaluate("""
                (() => {
                    const navLang = navigator.language || '';
                    const body = document.body ? (document.body.innerText || '') : '';
                    const cnChars = (body.substring(0, 400).match(/[\\u4e00-\\u9fff]/g) || []).length;
                    return {navLang: navLang, cn: cnChars};
                })()
            """)
            if js_result.get('navLang', '').startswith('en') and js_result.get('cn', 0) < 5:
                logger.info(f"[OneForma] Language fast-path: nav={js_result['navLang']}, CN={js_result.get('cn', 0)} -> skip")
                return True

            # 如果仍有较多中文，尝试 localStorage + 导航
            logger.info(f"[OneForma] nav={js_result.get('navLang', '?')}, CN chars={js_result.get('cn', 0)} — trying localStorage fallback")
        except Exception:
            pass

        # 降级：localStorage 写英文 + 重新导航
        original_url = page.url
        try:
            await page.evaluate("""
                (() => {
                    const keys = ['language', 'locale', 'lang', 'i18n', 'i18nextLng', 'umi_locale'];
                    for (const k of keys) {
                        try { localStorage.setItem(k, 'en'); } catch(e) {}
                        try { localStorage.setItem(k, 'en-US'); } catch(e) {}
                    }
                    const d = new Date(); d.setFullYear(d.getFullYear() + 1);
                    for (const k of keys) {
                        document.cookie = k + '=en;path=/;expires=' + d.toUTCString();
                        document.cookie = k + '=en-US;path=/;expires=' + d.toUTCString();
                    }
                })()
            """)
            logger.info("[OneForma] localStorage/cookie set for English")

            import urllib.parse as urlparse
            parsed = urlparse.urlparse(original_url)
            qs = urlparse.parse_qs(parsed.query)
            qs['lang'] = ['en']
            new_qs = urlparse.urlencode(qs, doseq=True)
            reload_url = urlparse.urlunparse(parsed._replace(query=new_qs))

            await page.goto(reload_url, timeout=30000)
            await page.wait_for_load_state("domcontentloaded", timeout=15000)
            await asyncio.sleep(1)

            # 验证
            try:
                js_check = await page.evaluate("""
                    (() => {
                        const body = document.body ? (document.body.innerText || '') : '';
                        const cnChars = (body.substring(0, 400).match(/[\\u4e00-\\u9fff]/g) || []).length;
                        return cnChars;
                    })()
                """)
                logger.info(f"[OneForma] After localStorage navigation: CN chars={js_check}")
            except Exception:
                pass
            return True
        except Exception as e:
            logger.warning(f"[OneForma] Language switch fallback failed: {e}")
            try:
                await page.goto(original_url, timeout=30000)
            except Exception:
                pass
            return False

    # ─── 强制关闭关键词（即使弹窗包含表单元素也要关闭） ───
    _FORCE_DISMISS_PATTERNS = [
        "on hold", "on-hold",
        # KYC 身份验证随机弹窗（点 TRY LATER 关闭，不阻塞测试）
        "identity verification",
    ]

    # ─── 弹窗噪音判断 ───

    async def is_noise_popup(self, page, popup_locator) -> Tuple[bool, str, str]:
        """OneForma 弹框噪音判断。

        策略（按优先级）：
        1. KYC 身份验证弹窗（kyc-expired-dialog）→ 点 TRY LATER 关闭
        2. 强制关闭关键词（on hold 等）→ 无论是否有表单元素，直接关闭
        3. 包含表单元素（input/select/textarea）→ 业务弹框，不关闭
        4. 噪音关键词 + 有关闭按钮 → 干扰弹框；但若有业务操作按钮（CONTINUE 等）则保留
        5. role="log" → 系统日志/通知，可安全关闭
        6. 其余 → 保守不关闭（避免误伤操作弹框）
        """
        try:
            text = await popup_locator.inner_text()
            text_lower = text.lower().strip()
            if not text_lower:
                return False, "empty", ""

            text_snippet = text_lower[:150].replace('\n', ' ')

            # KYC 弹窗：无右上角 X，通过 TRY LATER 关闭
            if await self._is_kyc_dialog(popup_locator, text_lower):
                if await self._has_kyc_dismiss_button(popup_locator):
                    return True, "kyc_expired_dialog", text_snippet

            # 强制关闭关键词：即使有表单元素也要关闭
            force_matched = [p for p in self._FORCE_DISMISS_PATTERNS if p in text_lower]
            if force_matched:
                has_close = await self._has_close_button(popup_locator)
                if has_close:
                    return True, f"force_dismiss={force_matched[:3]}", text_snippet

            has_form = await self._has_form_elements(popup_locator)
            if has_form:
                return False, "has_form_elements", text_snippet

            matched = [p for p in self._NOISE_PATTERNS if p in text_lower]
            if matched:
                has_close = await self._has_close_button(popup_locator)
                if has_close:
                    # P0: 噪音词可能误伤业务向导（如 Job Application 文案含 "surveys"）。
                    # 有 CONTINUE/NEXT 等操作按钮时保留，与 long_text 的 P3-Fix 一致。
                    has_action_btn = await self._has_action_buttons(popup_locator)
                    if has_action_btn:
                        return False, "has_action_buttons", text_snippet
                    return True, f"noise_patterns={matched[:3]}", text_snippet

            try:
                role = await popup_locator.get_attribute("role") or ""
                if role == "log":
                    return True, "role=log", text_snippet
            except Exception:
                pass

            # P-Fix: 纯通知类弹窗（el-message-box / el-notification）兜底关闭。
            # 原因：这类弹窗是 Element UI 的消息提示（如"保存成功"），不含噪音关键词也不含表单元素，
            #       但应被关闭避免遮挡后续操作。
            try:
                class_attr = (await popup_locator.get_attribute("class") or "").lower()
                if "el-message-box" in class_attr or "el-notification" in class_attr:
                    has_close = await self._has_close_button(popup_locator)
                    if has_close:
                        return True, "notification_class_fallback", text_snippet
            except Exception:
                pass

            # P2-Fix: 长文本提示性弹窗兜底关闭。
            # 原因：OneForma 出现 "close if project will be executed in 'centific ai data foundry'..."
            #       这类长文本公告弹窗，不匹配 noise_patterns 也无表单元素，但明显是噪音。
            # 特征：文本长度 > 40 字符（说明非简短业务确认）+ 有关闭按钮 + 无表单元素 → 判定为噪音。
            # 已通过 has_form=False 过滤，此处仅检查文本长度 + 关闭按钮。
            #
            # P3-Fix（2026-07-05）：long_text_announcement_fallback 误关 "ADD NEW PROJECT" 业务 modal。
            #   该 modal 是"选择项目类型"介绍页，文本 > 40 字符 + 有关闭按钮 + 无 input 表单元素，
            #   但包含 "CREATE NEW" / "IMPORT" 等业务操作按钮。
            #   修复：在 long_text 判定前，检查弹框是否包含业务操作按钮，有则保留。
            if len(text_lower) > 40:
                has_close = await self._has_close_button(popup_locator)
                if has_close:
                    # P3-Fix: 业务操作按钮检查 — 有操作按钮的 modal 是业务流程，不关
                    has_action_btn = await self._has_action_buttons(popup_locator)
                    if has_action_btn:
                        return False, "has_action_buttons", text_snippet
                    return True, "long_text_announcement_fallback", text_snippet

            return False, "uncertain", text_snippet

        except Exception:
            return False, "error", ""

    async def _has_form_elements(self, popup_locator) -> bool:
        """检查弹框是否包含表单元素（input/select/textarea）。
        包含表单元素的弹框是业务操作弹框，不应被自动关闭。
        """
        form_selectors = [
            "input:not([type='hidden'])",
            "select",
            "textarea",
            ".el-select",
            ".el-input",
            ".el-cascader",
        ]
        try:
            for sel in form_selectors:
                count = await popup_locator.locator(sel).count()
                if count > 0:
                    return True
        except Exception:
            pass
        return False

    async def _is_kyc_dialog(self, popup_locator, text_lower: str = "") -> bool:
        """识别 OneForma KYC 身份验证随机弹窗。"""
        try:
            class_attr = (await popup_locator.get_attribute("class") or "").lower()
            if "kyc-expired-dialog" in class_attr:
                return True
            if await popup_locator.locator(".kyc-expired-dialog").count() > 0:
                return True
        except Exception:
            pass
        if text_lower:
            normalized = " ".join(text_lower.split())
            if "identity verification" in normalized and (
                "try later" in normalized or "start verification" in normalized
            ):
                return True
        return False

    async def _has_kyc_dismiss_button(self, popup_locator) -> bool:
        """KYC 弹窗专用：检查 TRY LATER 按钮是否可见。"""
        try:
            btn = popup_locator.locator(".kyc-expired-dialog__btn-try-later").first
            if await btn.is_visible(timeout=200):
                return True
        except Exception:
            pass
        return await self._has_close_button(popup_locator)

    async def _has_close_button(self, popup_locator) -> bool:
        """检查弹框是否有可见的关闭按钮（快速扫描，<1秒）"""
        close_texts = [
            "ok", "close", "dismiss", "got it", "知道了", "关闭", "确定",
            "cancel", "取消", "×", "✕",
            "try later", "稍后", "以后再说",
        ]
        try:
            buttons = await popup_locator.locator(
                "button, [role='button'], a, span[class*='close'], i[class*='close']"
            ).all()
            for btn in buttons:
                try:
                    btn_text = " ".join((await btn.text_content() or "").lower().split())
                    if btn_text in close_texts or (len(btn_text) <= 1 and btn_text):
                        if await btn.is_visible():
                            return True
                    if "try later" in btn_text or "稍后" in btn_text:
                        if await btn.is_visible():
                            return True
                except Exception:
                    pass
        except Exception:
            pass
        return False

    async def _has_action_buttons(self, popup_locator) -> bool:
        """检查弹框是否包含业务操作按钮（CREATE/NEW/ADD/IMPORT 等）。

        有业务操作按钮的 modal 是业务流程，不应被 long_text_announcement_fallback 关闭。
        P3-Fix：防止 "ADD NEW PROJECT" 介绍页 modal 被误关。
        """
        action_keywords = [
            "create", "new", "add", "import", "submit", "confirm",
            "next", "save", "continue", "start", "begin",
            "建立", "新建", "添加", "导入", "提交", "确认", "下一步", "保存", "继续", "开始",
        ]
        close_keywords = {
            "ok", "close", "dismiss", "got it", "知道了", "关闭", "确定",
            "cancel", "取消", "×", "✕", "try later", "稍后", "以后再说",
        }
        try:
            buttons = await popup_locator.locator(
                "button, [role='button'], a"
            ).all()
            for btn in buttons:
                try:
                    btn_text = " ".join((await btn.text_content() or "").lower().split())
                    if not btn_text or btn_text in close_keywords or len(btn_text) <= 1:
                        continue
                    for kw in action_keywords:
                        if kw in btn_text:
                            if await btn.is_visible():
                                return True
                except Exception:
                    pass
        except Exception:
            pass
        return False