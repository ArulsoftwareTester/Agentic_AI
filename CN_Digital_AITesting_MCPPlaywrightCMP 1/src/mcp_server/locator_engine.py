"""
locator_engine.py — Generic element locator engine (config-driven).

Design:
    - Reads locator_profile YAML and executes strategies in order
    - Replaces hardcoded _locate_page_icon / _locate_page_button / _locate_page_link
    - Each strategy is a self-contained pass, first match wins
    - Strategies are composable & reorderable via YAML config

Usage:
    from src.mcp_server.locator_engine import LocatorEngine

    engine = LocatorEngine(page, project="default")
    icon = await engine.locate_icon("Labels display switch", target_text="switch")
    button = await engine.locate_button("Save Changes")
    link = await engine.locate_link("Dashboard")
"""
import logging
from typing import Optional, List, Any

from src.mcp_server.config_loader import get_locator_profile

logger = logging.getLogger(__name__)

# Stop words for keyword extraction
# P-Fix-CJKKeywords: 中英文双语
_STOP_WORDS = {
    "display", "the", "a", "an", "is", "are", "on", "in", "at", "to", "for", "of", "and", "or",
    # 助词/虚词
    "的", "是", "在", "上", "下", "里", "中", "与", "和", "或", "由", "从", "这", "那", "把", "将", "被",
    # 量词
    "个", "项", "条",
    # 通用显示词
    "显示", "展示", "显示中",
    # 通用元素词
    "按钮", "图标", "链接", "标签页", "菜单", "字段", "输入框",
    # 通用动作词
    "点击", "选择", "选取", "输入", "键入", "按下",
}


class LocatorEngine:
    """Generic element locator engine — config-driven, no hardcoded passes.

    Reads locator_profile YAML and executes strategies in order.
    First match wins. Strategies are composable & reorderable.
    """

    def __init__(self, page, project: str = "default", run_guid: str = None):
        """Initialize locator engine.

        Args:
            page: Playwright Page object
            project: Project name for profile selection
            run_guid: 批次运行 ID（用于 AutoHeal 模式上报 CapabilityGap，可空）
        """
        self.page = page
        self.project = project
        self.run_guid = run_guid
        self.profile = get_locator_profile(project=project)
        # P5.2: probe 结果暴露口 — 调用方可读取 last_probe_result 获取 actual_label
        # 用于 Step 7 Adapt & Repeat 时覆盖 retryIntentHint.label
        # 数据结构: {"kind": "icon|button|link", "original_label": "...", "actual_label": "...", "confidence": 0.0} | None
        self.last_probe_result = None

    # === Public API ===

    async def locate_icon(
        self, icon_name: str, target_text: str = None
    ) -> Optional[Any]:
        """Execute icon_strategies in order, return first match.

        Args:
            icon_name: Icon name from step description (e.g. "Labels display switch")
            target_text: Target text for matching (may differ from icon_name)

        Returns:
            Playwright Locator or None
        """
        strategies = self.profile.get("icon_strategies", [])
        # 按 priority 降序排序（priority 高的先执行；无 priority 默认 0，保持原顺序）
        # 这样项目特有策略（如 flow.yaml 的 priority=60）能先于 default 的通用策略执行
        strategies = sorted(
            strategies,
            key=lambda s: s.get("priority", 0),
            reverse=True,
        )
        logger.info(
            f"[LocateIcon] enter, icon='{icon_name}', target='{target_text}', "
            f"strategies={len(strategies)}"
        )
        for strategy in strategies:
            if not self._check_condition(strategy, icon_name, target_text):
                logger.info(
                    f"[LocateIcon] strategy '{strategy['name']}' — condition not met, skip"
                )
                continue
            try:
                result = await self._execute_strategy(strategy, icon_name, target_text)
                if result:
                    logger.info(
                        f"[LocateIcon] FOUND via strategy '{strategy['name']}' "
                        f"(icon='{icon_name}')"
                    )
                    return result
                else:
                    logger.info(
                        f"[LocateIcon] strategy '{strategy['name']}' — no match"
                    )
            except Exception as e:
                logger.info(f"[LocateIcon] strategy '{strategy['name']}' failed: {e}")
                continue
        logger.warning(
            f"[LocateIcon] NOT FOUND by any strategy (icon='{icon_name}', "
            f"tried {len(strategies)} strategies) — triggering probe (P5.2)"
        )

        # P5.2: Probe 前移 — 所有策略失败后，先反向探测 actual_label
        # 如果 probe 发现 actual_label（与原 label 不同），用 actual_label 重试策略链
        # 这是 Step 3 LocatorEngine 内部的 probe，不依赖 Step 5 sample_code 执行
        # 数据流：probe 发现 actual_label → 用 actual_label 重试策略链 → 成功则返回
        # probe 也失败 → 才触发 AutoHealer
        # P5.2 Fixup F3: 加 3 秒总 timeout 兜底，避免 probe 遍历过多元素导致 60 秒延迟
        try:
            import asyncio
            from src.mcp_server.probes import _probe_actual_label
            try:
                _probe_result = await asyncio.wait_for(
                    _probe_actual_label(self.page, icon_name, expected_context="page"),
                    timeout=3.0
                )
            except asyncio.TimeoutError:
                _probe_result = {"actual_label": None, "strategy": "timeout", "confidence": 0.0, "trail": []}
                logger.warning(f"[LocateIcon-P5.2] probe timeout (3s), skip probe")
            _actual = _probe_result.get("actual_label")
            if _actual and _actual != icon_name:
                logger.info(
                    f"[LocateIcon-P5.2] probe found actual_label='{_actual}' "
                    f"(original='{icon_name}', confidence={_probe_result.get('confidence', 0.0)}), "
                    f"retrying strategies with actual_label"
                )
                self.last_probe_result = {
                    "kind": "icon",
                    "original_label": icon_name,
                    "actual_label": _actual,
                    "confidence": _probe_result.get("confidence", 0.0),
                }
                # 用 actual_label 重试策略链
                for strategy in strategies:
                    if not self._check_condition(strategy, _actual, target_text):
                        continue
                    try:
                        result = await self._execute_strategy(strategy, _actual, target_text)
                        if result:
                            logger.info(
                                f"[LocateIcon-P5.2] FOUND via retry with actual_label='{_actual}' "
                                f"(strategy='{strategy['name']}')"
                            )
                            return result
                    except Exception as e:
                        logger.debug(f"[LocateIcon-P5.2] retry strategy '{strategy['name']}' failed: {e}")
                        continue
                logger.info(f"[LocateIcon-P5.2] retry with actual_label='{_actual}' also failed, falling through to AutoHealer")
            else:
                logger.info(f"[LocateIcon-P5.2] probe found no actual_label (original='{icon_name}')")
        except Exception as e:
            logger.error(f"[LocateIcon-P5.2] probe failed: {e}")

        # AutoHealer: learn from failure and generate a new strategy
        try:
            from src.mcp_server.auto_healer import AutoHealer
            healer = AutoHealer(project=self.project)
            learned = await healer.learn_from_failure(
                page=self.page,
                icon_name=icon_name,
                target_text=target_text,
                run_guid=self.run_guid,
            )
            if learned:
                # Reload profile and try the new strategy
                from src.mcp_server.config_loader import get_locator_profile
                self.profile = get_locator_profile(project=self.project)
                result = await self._execute_strategy(learned, icon_name, target_text)
                if result:
                    logger.info(
                        f"AutoHealer: icon '{icon_name}' found via "
                        f"auto-learned strategy '{learned['name']}'"
                    )
                    return result
        except Exception as e:
            logger.error(f"AutoHealer failed: {e}")

        return None

    async def locate_button(self, button_text: str) -> Optional[Any]:
        """Execute button_strategies in order, return first match.

        P5.2: 所有策略失败后，先反向探测 actual_label（如 tooltip、aria-label），
        若发现与原 label 不同的 actual_label，则用 actual_label 重试策略链。
        probe 也失败后才触发 AutoHealer 学习新策略。
        """
        strategies = self.profile.get("button_strategies", [])
        for strategy in strategies:
            try:
                result = await self._exec_button_strategy(strategy, button_text)
                if result:
                    logger.debug(
                        f"Button '{button_text}' found via strategy '{strategy['name']}'"
                    )
                    return result
            except Exception as e:
                logger.debug(f"Button strategy '{strategy['name']}' failed: {e}")
                continue
        logger.warning(
            f"[LocateButton] NOT FOUND by any strategy (button='{button_text}', "
            f"tried {len(strategies)} strategies) — triggering probe (P5.2)"
        )

        # P5.2: Probe 前移 — 所有策略失败后，先反向探测 actual_label
        # 与 locate_icon 一致：probe 发现 actual_label 后用 actual_label 重试策略链
        # expected_context="page" 因为按钮通常分布在页面全局（含 toolbar、modal footer 等）
        # probe 也失败 → 才触发 AutoHealer
        # P5.2 Fixup F3: 加 3 秒总 timeout 兜底，避免 probe 遍历过多元素导致 60 秒延迟
        try:
            import asyncio
            from src.mcp_server.probes import _probe_actual_label
            try:
                _probe_result = await asyncio.wait_for(
                    _probe_actual_label(self.page, button_text, expected_context="page"),
                    timeout=3.0
                )
            except asyncio.TimeoutError:
                _probe_result = {"actual_label": None, "strategy": "timeout", "confidence": 0.0, "trail": []}
                logger.warning(f"[LocateButton-P5.2] probe timeout (3s), skip probe")
            _actual = _probe_result.get("actual_label")
            if _actual and _actual != button_text:
                logger.info(
                    f"[LocateButton-P5.2] probe found actual_label='{_actual}' "
                    f"(original='{button_text}', confidence={_probe_result.get('confidence', 0.0)}), "
                    f"retrying strategies with actual_label"
                )
                self.last_probe_result = {
                    "kind": "button",
                    "original_label": button_text,
                    "actual_label": _actual,
                    "confidence": _probe_result.get("confidence", 0.0),
                }
                # 用 actual_label 重试策略链
                for strategy in strategies:
                    try:
                        result = await self._exec_button_strategy(strategy, _actual)
                        if result:
                            logger.info(
                                f"[LocateButton-P5.2] FOUND via retry with actual_label='{_actual}' "
                                f"(strategy='{strategy['name']}')"
                            )
                            return result
                    except Exception as e:
                        logger.debug(f"[LocateButton-P5.2] retry strategy '{strategy['name']}' failed: {e}")
                        continue
                logger.info(f"[LocateButton-P5.2] retry with actual_label='{_actual}' also failed, falling through to AutoHealer")
            else:
                logger.info(f"[LocateButton-P5.2] probe found no actual_label (original='{button_text}')")
        except Exception as e:
            logger.error(f"[LocateButton-P5.2] probe failed: {e}")

        # P4.6: AutoHealer — learn from failure and generate a new button strategy
        try:
            from src.mcp_server.auto_healer import AutoHealer
            healer = AutoHealer(project=self.project)
            learned = await healer.learn_from_failure(
                page=self.page,
                icon_name=button_text,
                target_text=button_text,
                target_kind="button",
                run_guid=self.run_guid,
            )
            if learned:
                # Reload profile and try the new strategy
                from src.mcp_server.config_loader import get_locator_profile
                self.profile = get_locator_profile(project=self.project)
                result = await self._exec_button_strategy(learned, button_text)
                if result:
                    logger.info(
                        f"AutoHealer: button '{button_text}' found via "
                        f"auto-learned strategy '{learned['name']}'"
                    )
                    return result
        except Exception as e:
            logger.error(f"AutoHealer (button) failed: {e}")

        return None

    async def locate_link(self, link_text: str) -> Optional[Any]:
        """Execute link_strategies in order, return first match.

        P5.2: 所有策略失败后，先反向探测 actual_label（如 tooltip、aria-label），
        若发现与原 label 不同的 actual_label，则用 actual_label 重试策略链。
        probe 也失败后才触发 AutoHealer 学习新策略。
        """
        strategies = self.profile.get("link_strategies", [])
        for strategy in strategies:
            try:
                result = await self._exec_link_strategy(strategy, link_text)
                if result:
                    logger.debug(
                        f"Link '{link_text}' found via strategy '{strategy['name']}'"
                    )
                    return result
            except Exception as e:
                logger.debug(f"Link strategy '{strategy['name']}' failed: {e}")
                continue
        logger.warning(
            f"[LocateLink] NOT FOUND by any strategy (link='{link_text}', "
            f"tried {len(strategies)} strategies) — triggering probe (P5.2)"
        )

        # P5.2: Probe 前移 — 所有策略失败后，先反向探测 actual_label
        # 与 locate_icon/locate_button 一致：probe 发现 actual_label 后用 actual_label 重试策略链
        # expected_context="page" 因为链接通常分布在页面全局（nav、breadcrumb、菜单等）
        # probe 也失败 → 才触发 AutoHealer
        # P5.2 Fixup F3: 加 3 秒总 timeout 兜底，避免 probe 遍历过多元素导致 60 秒延迟
        try:
            import asyncio
            from src.mcp_server.probes import _probe_actual_label
            try:
                _probe_result = await asyncio.wait_for(
                    _probe_actual_label(self.page, link_text, expected_context="page"),
                    timeout=3.0
                )
            except asyncio.TimeoutError:
                _probe_result = {"actual_label": None, "strategy": "timeout", "confidence": 0.0, "trail": []}
                logger.warning(f"[LocateLink-P5.2] probe timeout (3s), skip probe")
            _actual = _probe_result.get("actual_label")
            if _actual and _actual != link_text:
                logger.info(
                    f"[LocateLink-P5.2] probe found actual_label='{_actual}' "
                    f"(original='{link_text}', confidence={_probe_result.get('confidence', 0.0)}), "
                    f"retrying strategies with actual_label"
                )
                self.last_probe_result = {
                    "kind": "link",
                    "original_label": link_text,
                    "actual_label": _actual,
                    "confidence": _probe_result.get("confidence", 0.0),
                }
                # 用 actual_label 重试策略链
                for strategy in strategies:
                    try:
                        result = await self._exec_link_strategy(strategy, _actual)
                        if result:
                            logger.info(
                                f"[LocateLink-P5.2] FOUND via retry with actual_label='{_actual}' "
                                f"(strategy='{strategy['name']}')"
                            )
                            return result
                    except Exception as e:
                        logger.debug(f"[LocateLink-P5.2] retry strategy '{strategy['name']}' failed: {e}")
                        continue
                logger.info(f"[LocateLink-P5.2] retry with actual_label='{_actual}' also failed, falling through to AutoHealer")
            else:
                logger.info(f"[LocateLink-P5.2] probe found no actual_label (original='{link_text}')")
        except Exception as e:
            logger.error(f"[LocateLink-P5.2] probe failed: {e}")

        # P4.6: AutoHealer — learn from failure and generate a new link strategy
        try:
            from src.mcp_server.auto_healer import AutoHealer
            healer = AutoHealer(project=self.project)
            learned = await healer.learn_from_failure(
                page=self.page,
                icon_name=link_text,
                target_text=link_text,
                target_kind="link",
                run_guid=self.run_guid,
            )
            if learned:
                # Reload profile and try the new strategy
                from src.mcp_server.config_loader import get_locator_profile
                self.profile = get_locator_profile(project=self.project)
                result = await self._exec_link_strategy(learned, link_text)
                if result:
                    logger.info(
                        f"AutoHealer: link '{link_text}' found via "
                        f"auto-learned strategy '{learned['name']}'"
                    )
                    return result
        except Exception as e:
            logger.error(f"AutoHealer (link) failed: {e}")

        return None

    # === Placeholder Rendering ===

    def _render_selector(
        self,
        selector_template: str,
        icon_name: str,
        target_text: str = None,
        keyword: str = None,
    ) -> str:
        """Render selector template by replacing placeholders.

        Supported placeholders:
            {icon}       → original icon_name
            {icon_lower} → lowercase icon_name
            {target_text}→ target_text parameter
            {text}       → target_text or icon_name (fallback)
            {keyword}    → extracted keyword for class-based matching
            {pass_lower} → lowercase of text (for tooltip matching)

        Order matters: longer placeholders first to avoid partial replacement.
        """
        result = selector_template
        text = target_text or icon_name or ""

        # Replace longer placeholders first
        result = result.replace("{icon_lower}", (icon_name or "").lower())
        result = result.replace("{icon}", icon_name or "")
        result = result.replace("{target_text}", target_text or "")
        result = result.replace("{pass_lower}", text.lower())
        result = result.replace("{text}", text)

        if keyword:
            result = result.replace("{keyword}", keyword.lower())

        return result

    def _extract_keywords(self, text: str) -> List[str]:
        """Extract keywords from text for class-based matching.

        Filters out common words and short tokens.
        """
        if not text:
            return []
        words = text.lower().split()
        keywords = [w for w in words if len(w) >= 4 and w not in _STOP_WORDS]
        return keywords

    # === Condition Check ===

    def _check_condition(
        self, strategy: dict, icon_name: str, target_text: str
    ) -> bool:
        """Check if strategy condition is met.

        Supports simple condition expressions:
            - "target_text is not None"
            - "icon_name"
            - "target_text"
            - "icon_name or target_text"
            - "icon_name in ('ellipsis', 'more', ...)"
            - "len(icon_name) > 8 or ' ' in icon_name"
            - "icon_name and any(kw in (icon_name or '').lower() for kw in [...])"
        """
        condition = strategy.get("condition")
        if not condition:
            return True

        try:
            # Safe eval with limited namespace
            # Fix: add any/all/str/bool so AutoHealer-generated conditions work
            # IMPORTANT: pass namespace as globals (not locals) so that generator
            # expressions (e.g. `any(kw in icon_name for kw in [...])`) can access
            # the variables. Generator expressions create a new scope that only
            # sees globals, not locals — passing as locals causes NameError.
            namespace = {
                "__builtins__": {},
                "icon_name": icon_name,
                "target_text": target_text,
                "len": len,
                "any": any,
                "all": all,
                "str": str,
                "bool": bool,
            }
            return bool(eval(condition, namespace))
        except Exception:
            # If condition eval fails, default to True (try the strategy)
            return True

    # === Strategy Execution ===

    async def _execute_strategy(
        self, strategy: dict, icon_name: str, target_text: str
    ) -> Optional[Any]:
        """Execute one locator strategy from config.

        Dispatches to specialized executors based on strategy type.
        """
        name = strategy["name"]

        # Dispatch by strategy_type field (new in v1.1)
        strategy_type = strategy.get("strategy_type")
        if strategy_type == "hover_scan":
            return await self._exec_hover_scan(strategy, icon_name, target_text)

        # Legacy dispatch by presence of special fields
        if strategy.get("keywords_from"):
            return await self._exec_class_based(strategy, icon_name, target_text)
        elif strategy.get("anchor_selector"):
            return await self._exec_sibling_scan(strategy, icon_name, target_text)
        elif strategy.get("scan_frames"):
            return await self._exec_iframe_search(strategy, icon_name, target_text)
        elif "ellipsis" in name or "fallback" in name:
            return await self._exec_ellipsis_fallback(strategy, icon_name, target_text)
        else:
            return await self._exec_selector_based(strategy, icon_name, target_text)

    async def _exec_hover_scan(
        self, strategy: dict, icon_name: str, target_text: str
    ) -> Optional[Any]:
        """Hover over candidate buttons, check tooltip text, return matching button.

        Strategy YAML format:
            strategy_type: hover_scan
            scan_selectors: ["button.ant-btn-icon-only", ".ant-btn-icon-only"]
            tooltip_selectors: [".ant-tooltip-inner", "[role='tooltip']"]
            hover_delay_ms: 800
            match_text: "{target_text}"
            case_insensitive: true
        """
        import asyncio

        scan_selectors = strategy.get(
            "scan_selectors", ["button.ant-btn-icon-only", ".ant-btn-icon-only"]
        )
        hover_delay_ms = strategy.get("hover_delay_ms", 800)
        match_text = strategy.get("match_text", "{target_text}")
        match_text = self._render_selector(match_text, icon_name, target_text)
        case_insensitive = strategy.get("case_insensitive", True)
        match_lower = match_text.lower() if case_insensitive else match_text

        for selector in scan_selectors:
            try:
                candidates = await self.page.locator(selector).all()
            except Exception:
                continue

            for el in candidates:
                try:
                    if not await el.is_visible(timeout=500):
                        continue

                    # Record visible tooltips before hover (to avoid matching stale ones)
                    tips_before = await self.page.evaluate("""
                        () => {
                            const set = new Set();
                            document.querySelectorAll('.ant-tooltip-inner, [role="tooltip"], .el-tooltip').forEach(t => {
                                const tipEl = t.closest('.ant-tooltip') || t.closest('.el-tooltip') || t;
                                const style = window.getComputedStyle(tipEl);
                                if (style.display !== 'none' && style.visibility !== 'hidden') {
                                    set.add((t.textContent || '').trim().toLowerCase());
                                }
                            });
                            return Array.from(set);
                        }
                    """)

                    await el.hover(timeout=2000)
                    await asyncio.sleep(hover_delay_ms / 1000)

                    # Check for NEW visible tooltip matching target text
                    matched = await self.page.evaluate("""
                        (args) => {
                            const matchLower = args.matchLower;
                            const tipsBefore = args.tipsBefore;
                            const tooltips = document.querySelectorAll('.ant-tooltip-inner, [role="tooltip"], .el-tooltip');
                            for (const tip of tooltips) {
                                const tipEl = tip.closest('.ant-tooltip') || tip.closest('.el-tooltip') || tip;
                                const style = window.getComputedStyle(tipEl);
                                if (style.display === 'none' || style.visibility === 'hidden') continue;
                                const tipText = (tip.textContent || '').trim().toLowerCase();
                                if (tipText === matchLower || tipText.includes(matchLower)) {
                                    if (!tipsBefore.includes(tipText)) {
                                        return true;
                                    }
                                }
                            }
                            return false;
                        }
                    """, {"matchLower": match_lower, "tipsBefore": list(tips_before)})

                    if matched:
                        # Move mouse away to close tooltip
                        try:
                            await self.page.mouse.move(0, 0)
                            await asyncio.sleep(0.2)
                        except Exception:
                            pass
                        logger.debug(
                            f"hover_scan: matched tooltip '{match_text}' on element"
                        )
                        return el
                except Exception:
                    continue

        return None

    async def _exec_selector_based(
        self, strategy: dict, icon_name: str, target_text: str
    ) -> Optional[Any]:
        """Execute standard selector-based strategy with placeholder rendering."""
        selectors = strategy.get("selectors", [])
        require_visible = strategy.get("require_visible", True)
        timeout_ms = strategy.get("timeout_ms", 1000)
        return_ancestor = strategy.get("return_ancestor")

        for selector_template in selectors:
            selector = self._render_selector(selector_template, icon_name, target_text)
            try:
                locator = self.page.locator(selector).first
                if await locator.count() > 0:
                    if require_visible:
                        try:
                            if await locator.is_visible(timeout=timeout_ms):
                                if return_ancestor:
                                    ancestor = locator.locator(
                                        f"xpath=ancestor::{return_ancestor}"
                                    )
                                    if await ancestor.first.is_visible(timeout=500):
                                        return ancestor.first
                                return locator
                        except Exception:
                            continue
                    else:
                        return locator
            except Exception:
                continue
        return None

    async def _exec_class_based(
        self, strategy: dict, icon_name: str, target_text: str
    ) -> Optional[Any]:
        """Class-based matching — extract keywords, match class attr."""
        text = target_text or icon_name
        if not text:
            return None

        keywords = self._extract_keywords(text)
        if not keywords:
            return None

        tag_priority = strategy.get(
            "tag_priority", ["button", "svg", "i", "span", "div", "a"]
        )
        require_cursor_pointer = strategy.get("require_cursor_pointer", True)
        require_visible = strategy.get("require_visible", True)
        max_candidates = strategy.get("max_candidates", 10)

        for kw in keywords:
            selector = f"//*[contains(translate(@class,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{kw}')]"
            try:
                candidates = self.page.locator(selector)
                count = await candidates.count()
                for i in range(min(count, max_candidates)):
                    el = candidates.nth(i)
                    if require_visible:
                        try:
                            if not await el.is_visible(timeout=500):
                                continue
                        except Exception:
                            continue
                    tag = await el.evaluate("el => el.tagName.toLowerCase()")
                    if tag in tag_priority:
                        if require_cursor_pointer:
                            cursor = await el.evaluate(
                                "el => window.getComputedStyle(el).cursor"
                            )
                            if cursor == "pointer":
                                return el
                        else:
                            return el
            except Exception:
                continue
        return None

    async def _exec_sibling_scan(
        self, strategy: dict, icon_name: str, target_text: str
    ) -> Optional[Any]:
        """Toolbar sibling scan — find anchor, scan siblings for matching icon."""
        anchor_selector = strategy.get("anchor_selector", "")
        if not anchor_selector:
            return None

        text = target_text or icon_name
        if not text:
            return None

        match_text = strategy.get("match_text", "{target_text}")
        match_text = self._render_selector(match_text, icon_name, target_text)
        case_insensitive = strategy.get("case_insensitive", True)
        match_fields = strategy.get(
            "match_fields", ["tooltip", "aria-label", "title", "text", "class"]
        )
        require_cursor_pointer = strategy.get("require_cursor_pointer", True)

        try:
            anchor = self.page.locator(anchor_selector).first
            if await anchor.count() == 0:
                return None

            parent = anchor.locator("xpath=..")
            siblings = parent.locator("> *")
            sib_count = await siblings.count()

            for i in range(sib_count):
                sib = siblings.nth(i)
                try:
                    attrs = await sib.evaluate(
                        """el => ({
                            tooltip: el.getAttribute('data-tooltip')||el.getAttribute('data-tip')||'',
                            'aria-label': el.getAttribute('aria-label')||'',
                            title: el.getAttribute('title')||'',
                            text: (el.innerText||'').trim().substring(0,50),
                            class: el.className||'',
                            cursor: window.getComputedStyle(el).cursor
                        })"""
                    )
                    all_attrs = " ".join(
                        [attrs.get(f, "") for f in match_fields]
                    )
                    if case_insensitive:
                        all_attrs = all_attrs.lower()
                        match_lower = match_text.lower()
                        if match_lower in all_attrs or match_lower.replace(
                            " ", ""
                        ) in all_attrs.replace(" ", ""):
                            if (
                                not require_cursor_pointer
                                or attrs.get("cursor") == "pointer"
                                or attrs.get("aria-label")
                                or attrs.get("tooltip")
                            ):
                                return sib
                    else:
                        if match_text in all_attrs:
                            return sib
                except Exception:
                    continue
        except Exception:
            pass
        return None

    async def _exec_iframe_search(
        self, strategy: dict, icon_name: str, target_text: str
    ) -> Optional[Any]:
        """Search inside iframes for matching elements."""
        text = target_text or icon_name
        if not text:
            return None

        match_fields = strategy.get("match_fields", ["aria-label", "title", "text"])
        case_insensitive = strategy.get("case_insensitive", True)
        search_lower = text.lower() if case_insensitive else text

        try:
            for frame in self.page.frames:
                if frame == self.page.main_frame:
                    continue
                # 1. aria-label/title match
                try:
                    aria_el = frame.locator(
                        f"//*[@aria-label and contains(translate(@aria-label,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{search_lower}')] | "
                        f"//*[@title and contains(translate(@title,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'{search_lower}')]"
                    ).first
                    if await aria_el.count() > 0:
                        try:
                            if await aria_el.is_visible(timeout=1000):
                                return aria_el
                        except Exception:
                            return aria_el
                except Exception:
                    pass

                # 2. Text match
                for sel in [
                    f"button:has-text('{text}')",
                    f"a:has-text('{text}')",
                    f"[role='button']:has-text('{text}')",
                    f"span:has-text('{text}')",
                    f"div:has-text('{text}')",
                    f"[class*='icon']:has-text('{text}')",
                ]:
                    try:
                        el = frame.locator(sel).first
                        if await el.count() > 0:
                            try:
                                await el.scroll_into_view_if_needed(timeout=2000)
                                if await el.is_visible(timeout=1000):
                                    return el
                            except Exception:
                                return el
                    except Exception:
                        continue
        except Exception:
            pass
        return None

    async def _exec_ellipsis_fallback(
        self, strategy: dict, icon_name: str, target_text: str
    ) -> Optional[Any]:
        """Execute ellipsis/three-dots fallback strategy."""
        selectors = strategy.get("selectors", [])
        require_visible = strategy.get("require_visible", True)
        timeout_ms = strategy.get("timeout_ms", 1000)

        for selector in selectors:
            try:
                locator = self.page.locator(selector).first
                if await locator.count() > 0:
                    if require_visible:
                        if await locator.is_visible(timeout=timeout_ms):
                            return locator
                    else:
                        return locator
            except Exception:
                continue
        return None

    async def _exec_button_strategy(
        self, strategy: dict, button_text: str
    ) -> Optional[Any]:
        """Execute button location strategy."""
        selectors = strategy.get("selectors", [])
        require_visible = strategy.get("require_visible", True)
        timeout_ms = strategy.get("timeout_ms", 5000)

        for selector_template in selectors:
            selector = self._render_selector(
                selector_template, button_text, button_text
            )
            try:
                locator = self.page.locator(selector).first
                if await locator.count() > 0:
                    if require_visible:
                        if await locator.is_visible(timeout=timeout_ms):
                            return locator
                    else:
                        return locator
            except Exception:
                continue
        return None

    async def _exec_link_strategy(
        self, strategy: dict, link_text: str
    ) -> Optional[Any]:
        """Execute link location strategy."""
        selectors = strategy.get("selectors", [])
        require_visible = strategy.get("require_visible", True)
        timeout_ms = strategy.get("timeout_ms", 5000)

        for selector_template in selectors:
            selector = self._render_selector(selector_template, link_text, link_text)
            try:
                locator = self.page.locator(selector).first
                if await locator.count() > 0:
                    if require_visible:
                        if await locator.is_visible(timeout=timeout_ms):
                            return locator
                    else:
                        return locator
            except Exception:
                continue
        return None
