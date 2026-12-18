"""
auto_healer.py — Self-healing locator strategy generator.

Design:
    - When all locator strategies fail, AutoHealer kicks in
    - Scans audit_dom results for candidate elements
    - Generates a new strategy and writes it to project YAML
    - Next time the same icon is requested, the new strategy hits immediately

Usage:
    from src.mcp_server.auto_healer import AutoHealer

    healer = AutoHealer(project="flow")
    strategy = await healer.learn_from_failure(
        page=page,
        icon_name="Labels display switch",
        target_text="switch",
        audit_result=audit_dom_result,
    )
    # strategy is written to config/locator_profiles/flow.yaml
"""
import re
import logging
from pathlib import Path
from typing import Optional, Dict, Any, List
from src.config.app_config import AppConfig

import yaml

from src.mcp_server.config_loader import _get_config_base, detect_project

logger = logging.getLogger(__name__)


class AutoHealer:
    """Self-healing locator: learn from failures and auto-generate strategies.

    Workflow:
        1. locate_icon() fails → all strategies exhausted
        2. AutoHealer scans audit_dom results for candidate elements
        3. Generates a CSS selector that uniquely identifies the element
        4. Writes the new strategy to {project}.yaml
        5. Clears config cache → next run uses the new strategy
    """

    # Score weights for candidate ranking
    _SCORE_ARIA_LABEL = 50
    _SCORE_TITLE = 40
    _SCORE_TOOLTIP = 35
    _SCORE_CLASS_KEYWORD = 20
    _SCORE_TAG_BUTTON = 15
    _SCORE_CURSOR_POINTER = 10
    _SCORE_VISIBLE = 25

    def __init__(self, project: str = "default"):
        self.project = project

    async def learn_from_failure(
        self,
        page,
        icon_name: str,
        target_text: str = None,
        audit_result: Dict[str, Any] = None,
        target_kind: str = "icon",
        run_guid: str = None,
    ) -> Optional[dict]:
        """Learn from a failed location attempt and generate a strategy.

        Args:
            page: Playwright Page object
            icon_name: Icon name that failed to locate
            target_text: Target text used for matching
            audit_result: audit_dom result dict (optional, will scan if None)
            target_kind: "icon" | "button" | "link" — controls which strategy list
                         the new strategy is appended to.
            run_guid: 批次运行 ID（用于 AutoHeal 模式上报 CapabilityGap，可空）。

        Returns:
            Generated strategy dict, or None if no candidate found
        """
        text = target_text or icon_name
        if not text:
            return None

        if target_kind not in ("icon", "button", "link"):
            target_kind = "icon"
        self._target_kind = target_kind

        logger.info(
            f"AutoHealer: learning from failure for '{icon_name}' "
            f"(text='{text}', kind='{target_kind}')"
        )

        # Get audit result if not provided
        if audit_result is None:
            audit_result = await self._run_audit(page)

        # Find candidates from audit result
        candidates = self._find_candidates(audit_result, text)
        if not candidates:
            logger.warning(f"AutoHealer: no candidates found for '{icon_name}'")
            # P2.1-AutoHealLoop: 上报 GapType=0 记录，开发者可据此补 builder 模板
            _report_autoheal_pattern(
                project=self.project,
                context=target_kind,
                action=icon_name,
                target_text=text,
                error_pattern="no_candidate",
                run_guid=run_guid,
            )
            return None

        # Pick the best candidate
        best = candidates[0]
        logger.info(
            f"AutoHealer: best candidate for '{icon_name}': "
            f"tag={best.get('tag')}, class={best.get('class', '')[:50]}, "
            f"score={best.get('score')}"
        )

        # Generate strategy from candidate
        strategy = self._generate_strategy(best, icon_name, target_text)
        if not strategy:
            # P2.1-AutoHealLoop: 策略生成失败 → 上报
            _report_autoheal_pattern(
                project=self.project,
                context=target_kind,
                action=icon_name,
                target_text=text,
                error_pattern="strategy_generation_failed",
                run_guid=run_guid,
            )
            return None

        # Write to project YAML
        # P3: Move clear_cache to finally block so cache is cleared even if write fails.
        # Catch write exceptions so a disk/IO failure doesn't crash the caller
        # (test execution should continue even if auto-healing can't persist).
        write_ok = True
        try:
            self._write_strategy(strategy)
        except Exception as e:
            write_ok = False
            logger.error(
                f"AutoHealer: failed to write strategy '{strategy['name']}': {e}"
            )
        finally:
            # Clear config cache so new strategy is loaded next time
            from src.mcp_server.config_loader import clear_cache
            clear_cache()

        if write_ok:
            logger.info(
                f"AutoHealer: strategy '{strategy['name']}' written to "
                f"config/locator_profiles/{self.project}.yaml "
                f"(list={target_kind}_strategies)"
            )
            # P2.1-AutoHealLoop: 自愈成功 → 上报"已自愈"模式（仍需 builder 模板以根除）
            _report_autoheal_pattern(
                project=self.project,
                context=target_kind,
                action=icon_name,
                target_text=text,
                error_pattern="strategy_generated",
                run_guid=run_guid,
            )
            return strategy
        else:
            # Return the in-memory strategy even if write failed — caller can
            # still use it for the current run; it just won't persist to disk.
            logger.warning(
                f"AutoHealer: returning in-memory strategy '{strategy['name']}' "
                f"(write failed, will retry on next run)"
            )
            _report_autoheal_pattern(
                project=self.project,
                context=target_kind,
                action=icon_name,
                target_text=text,
                error_pattern="strategy_write_failed",
                run_guid=run_guid,
            )
            return strategy

    async def _run_audit(self, page) -> dict:
        """Run a quick audit_dom scan to find candidates."""
        try:
            # Use inline JS for quick scan (don't depend on scan_engine)
            js = """() => {
                const isVisible = (el) => {
                    if (!el) return false;
                    const s = window.getComputedStyle(el);
                    return s.display !== 'none' && s.visibility !== 'hidden'
                        && s.opacity !== '0' && el.offsetParent !== null;
                };
                const scanEl = (el) => {
                    if (!isVisible(el)) return null;
                    const cursor = window.getComputedStyle(el).cursor;
                    return {
                        tag: el.tagName.toLowerCase(),
                        text: (el.innerText || '').trim().substring(0, 80),
                        aria_label: (el.getAttribute('aria-label') || '').substring(0, 80),
                        title: (el.getAttribute('title') || '').substring(0, 80),
                        tooltip: (el.getAttribute('data-tooltip') || el.getAttribute('data-tip') || '').substring(0, 80),
                        // SVG elements have SVGAnimatedString for className, not a string.
                        // Use getAttribute('class') to get the actual class string.
                        class: (el.getAttribute('class') || (typeof el.className === 'string' ? el.className : '') || '').substring(0, 100),
                        cursor: cursor,
                        visible: true,
                        outer_html: el.outerHTML.substring(0, 200)
                    };
                };
                const result = { toolbar_icons: [], buttons: [], links: [] };
                const seen = new Set();

                // Scan toolbar icons / custom icons / svg / span[role=img]
                document.querySelectorAll(
                    "[class*='icon'],[class*='Icon'],i[class],svg[class]," +
                    "span[class*='btn'],div[class*='btn'],[aria-label],[title]," +
                    "[data-tooltip],[data-tip],.anticon,[role='img']"
                ).forEach((el, idx) => {
                    if (idx >= 50) return;
                    const info = scanEl(el);
                    if (!info) return;
                    const cursor = info.cursor;
                    const isClickable = el.onclick !== null || cursor === 'pointer'
                        || el.getAttribute('role') === 'button';
                    if (!isClickable) return;
                    if (seen.has(el)) return;
                    seen.add(el);
                    result.toolbar_icons.push(info);
                });

                // P4.6: Scan <button> elements explicitly (covers button_strategies)
                document.querySelectorAll("button, [role='button'], .ant-btn, .el-button").forEach((el, idx) => {
                    if (idx >= 50) return;
                    const info = scanEl(el);
                    if (!info) return;
                    if (seen.has(el)) return;
                    seen.add(el);
                    result.buttons.push(info);
                });

                // P4.6: Scan <a> elements and link-like controls (covers link_strategies)
                document.querySelectorAll("a, [role='link'], .ant-typography-link, .el-link").forEach((el, idx) => {
                    if (idx >= 50) return;
                    const info = scanEl(el);
                    if (!info) return;
                    if (seen.has(el)) return;
                    seen.add(el);
                    result.links.push(info);
                });

                return result;
            }"""
            return await page.evaluate(js)
        except Exception as e:
            logger.error(f"AutoHealer audit failed: {e}")
            return {}

    def _find_candidates(
        self, audit_result: dict, target_text: str
    ) -> List[dict]:
        """Find and rank candidate elements from audit result.

        Scans toolbar_icons / buttons / links depending on _target_kind.
        Scores each candidate based on how well it matches target_text.
        """
        candidates = []
        text_lower = target_text.lower()
        keywords = self._extract_keywords(target_text)

        # P4.6: Route scan based on target_kind (set in learn_from_failure)
        target_kind = getattr(self, "_target_kind", "icon")

        # Always scan toolbar_icons for icon — also scan buttons/links when target_kind
        # is button/link to broaden candidate pool.
        _scan_lists = ["toolbar_icons"]
        if target_kind == "button":
            _scan_lists = ["buttons", "toolbar_icons"]
        elif target_kind == "link":
            _scan_lists = ["links", "toolbar_icons"]

        for _list_key in _scan_lists:
            for el in audit_result.get(_list_key, []):
                score = self._score_candidate(el, text_lower, keywords)
                if score > 0:
                    el["score"] = score
                    el["_source_list"] = _list_key
                    candidates.append(el)

        # Sort by score descending
        candidates.sort(key=lambda c: c.get("score", 0), reverse=True)

        # Quality gate: reject candidates that have NO keyword match at all.
        # Base-only scores (tag+visible+cursor ≈ 50) mean the candidate was picked
        # just for being a visible svg/button — not because it actually relates to
        # the target icon. Writing such strategies pollutes the YAML with bogus
        # selectors like "svg.[object" and degrades future runs.
        _BASE_ONLY_THRESHOLD = self._SCORE_TAG_BUTTON + self._SCORE_VISIBLE + self._SCORE_CURSOR_POINTER
        candidates = [c for c in candidates if c.get("score", 0) > _BASE_ONLY_THRESHOLD]

        return candidates

    def _score_candidate(
        self, el: dict, text_lower: str, keywords: List[str]
    ) -> int:
        """Score a candidate element based on how well it matches target text.

        Higher score = better match.
        """
        score = 0

        aria_label = (el.get("aria_label") or "").lower()
        title = (el.get("title") or "").lower()
        tooltip = (el.get("tooltip") or "").lower()
        text = (el.get("text") or "").lower()
        class_name = (el.get("class") or "").lower()
        tag = (el.get("tag") or "").lower()
        cursor = (el.get("cursor") or "").lower()
        visible = el.get("visible", False)

        # Must be visible
        if not visible:
            return 0

        # Match in aria-label (highest priority)
        if aria_label and text_lower in aria_label:
            score += self._SCORE_ARIA_LABEL
        elif aria_label and any(kw in aria_label for kw in keywords):
            score += self._SCORE_ARIA_LABEL - 10

        # Match in title
        if title and text_lower in title:
            score += self._SCORE_TITLE
        elif title and any(kw in title for kw in keywords):
            score += self._SCORE_TITLE - 10

        # Match in tooltip
        if tooltip and text_lower in tooltip:
            score += self._SCORE_TOOLTIP
        elif tooltip and any(kw in tooltip for kw in keywords):
            score += self._SCORE_TOOLTIP - 5

        # Match in class name
        if class_name:
            for kw in keywords:
                if kw in class_name:
                    score += self._SCORE_CLASS_KEYWORD
                    break

        # Match in text
        if text and text_lower in text:
            score += 30

        # Bonus: button tag
        if tag in ("button", "a", "svg", "i"):
            score += self._SCORE_TAG_BUTTON

        # Bonus: cursor pointer
        if cursor == "pointer":
            score += self._SCORE_CURSOR_POINTER

        # Bonus: visible
        if visible:
            score += self._SCORE_VISIBLE

        return score

    def _extract_keywords(self, text: str) -> List[str]:
        """Extract keywords from text for matching.

        Filters out common words and short tokens.
        """
        if not text:
            return []
        stop_words = {
            "display", "the", "a", "an", "is", "are", "on", "in", "at",
            "to", "for", "of", "and", "or", "button", "icon",
        }
        words = text.lower().split()
        return [w for w in words if len(w) >= 3 and w not in stop_words]

    def _generate_strategy(
        self, candidate: dict, icon_name: str, target_text: str
    ) -> Optional[dict]:
        """Generate a locator strategy from a candidate element.

        Generates a CSS selector that uniquely identifies the element.
        """
        tag = candidate.get("tag", "")
        class_name = candidate.get("class", "")
        aria_label = candidate.get("aria_label", "")
        title = candidate.get("title", "")
        tooltip = candidate.get("tooltip", "")

        # Build selector: try class-based first (most stable)
        selectors = []

        # 1. Class-based selector (extract unique class)
        if class_name:
            unique_class = self._extract_unique_class(class_name, target_text)
            if unique_class:
                selectors.append(f"{tag}.{unique_class}" if tag else f".{unique_class}")

        # 2. aria-label selector
        if aria_label:
            selectors.append(f"[aria-label='{aria_label}']")

        # 3. title selector
        if title:
            selectors.append(f"[title='{title}']")

        # 4. data-tooltip selector
        if tooltip:
            selectors.append(f"[data-tooltip='{tooltip}']")

        if not selectors:
            return None

        # Generate strategy name
        # P4.6: Include target_kind in strategy name to prevent collisions
        # (e.g. same "Submit" text could be icon, button, or link)
        safe_name = re.sub(r"[^a-zA-Z0-9_]", "_", icon_name.lower())[:30]
        target_kind = getattr(self, "_target_kind", "icon")
        strategy_name = f"auto_learned_{target_kind}_{safe_name}"

        # Build condition — match on icon_name (not target_text, which is the row label)
        # Icon strategies should fire when the same icon_name appears again.
        # E.g. icon_name='ellipsis' should always match this strategy, regardless of target_text.
        # P4.6: For button/link, the condition uses target_text instead of icon_name
        # because _exec_button_strategy/_exec_link_strategy do NOT call _check_condition
        # — so the condition is documentation-only for button/link strategies.
        # We still set it for consistency and future use.
        icon_keywords = self._extract_keywords(icon_name)
        if icon_keywords:
            if target_kind == "icon":
                condition = f"icon_name and any(kw in (icon_name or '').lower() for kw in {icon_keywords})"
            else:
                # button/link: condition references target_text (which equals icon_name for these calls)
                condition = f"target_text and any(kw in (target_text or '').lower() for kw in {icon_keywords})"
        else:
            condition = "icon_name" if target_kind == "icon" else "target_text"

        strategy = {
            "name": strategy_name,
            "description": f"Auto-learned {target_kind} strategy for '{icon_name}' (generated by AutoHealer)",
            "condition": condition,
            "selectors": selectors,
            "require_visible": True,
            "timeout_ms": 1000,
            "auto_generated": True,
            "target_kind": target_kind,
        }

        return strategy

    def _extract_unique_class(
        self, class_name: str, target_text: str
    ) -> Optional[str]:
        """Extract a unique class from a class string.

        Prefers classes containing target keywords.
        """
        classes = class_name.split()
        if not classes:
            return None

        keywords = self._extract_keywords(target_text)

        # Prefer classes containing keywords
        for cls in classes:
            cls_lower = cls.lower()
            for kw in keywords:
                if kw in cls_lower and len(cls) > 3:
                    return cls

        # Prefer classes that look like custom (not framework classes)
        framework_prefixes = ("ant-", "el-", "pro-", "anticon-", "el-icon-")
        for cls in classes:
            if not any(cls.startswith(p) for p in framework_prefixes) and len(cls) > 5:
                return cls

        # Fallback: first class
        return classes[0] if classes else None

    def _write_strategy(self, strategy: dict) -> None:
        """Write a strategy to the project's locator profile YAML.

        P4.6: Appends to the list matching strategy['target_kind'] (default: icon_strategies).
        Creates file if not exists.
        """
        base_path = _get_config_base() / "locator_profiles"
        yaml_path = base_path / f"{self.project}.yaml"

        # P4.6: Determine which list to append to based on target_kind
        target_kind = strategy.get("target_kind", getattr(self, "_target_kind", "icon"))
        list_key = f"{target_kind}_strategies"
        if list_key not in ("icon_strategies", "button_strategies", "link_strategies"):
            list_key = "icon_strategies"

        # Load existing YAML
        existing = {}
        if yaml_path.exists():
            try:
                with open(yaml_path, "r", encoding="utf-8") as f:
                    existing = yaml.safe_load(f) or {}
            except Exception as e:
                logger.error(f"Failed to load {yaml_path}: {e}")
                existing = {}

        # Ensure target list exists
        if list_key not in existing:
            existing[list_key] = []

        # Check if strategy with same name already exists
        strategies = existing[list_key] or []
        for i, s in enumerate(strategies):
            if s.get("name") == strategy["name"]:
                # Update existing
                strategies[i] = strategy
                break
        else:
            # Append new
            strategies.append(strategy)

        existing[list_key] = strategies

        # Ensure required fields
        existing.setdefault("version", 1)
        existing.setdefault("profile_name", self.project)
        existing.setdefault("extends", "default")

        # Write back
        yaml_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(yaml_path, "w", encoding="utf-8") as f:
                # Write header comment
                f.write(self._generate_header_comment())
                yaml.dump(existing, f, default_flow_style=False, allow_unicode=True, sort_keys=False)
            logger.info(f"AutoHealer: strategy written to {yaml_path} (list={list_key})")
        except Exception as e:
            logger.error(f"Failed to write strategy to {yaml_path}: {e}")

    def _generate_header_comment(self) -> str:
        """Generate header comment for auto-generated YAML."""
        return f"""# ═══════════════════════════════════════════════════════════════════════
#  {self.project} 项目定位配置 ({self.project.title()} Locator Profile)
# ═══════════════════════════════════════════════════════════════════════
#  【注意】此文件包含 AutoHealer 自动生成的策略（标记为 auto_generated: true）
#  你可以手动编辑、删除或重新排序策略。
#  自动生成的策略会追加到列表末尾。
# ═══════════════════════════════════════════════════════════════════════

"""


# ============================================================
# P2.1-AutoHealLoop: AutoHeal 模式上报（GapType=0）
# ============================================================
# 设计目标：
#   - 每次 AutoHeal 触发都 fire-and-forget 上报一条 CapabilityGap 记录
#   - 聚合 key = (Project, Context=target_kind, Action=icon_name, GapType=0, ErrorPattern)
#   - 同一 (target_kind, icon_name, error_pattern) 出现 >3 次 → 开发者据此补 builder 模板
#   - 不自动修复，仅记录缺口，由人工评估后转化为 builder 模板修正
#
# GapType 语义：
#   0 = AutoHealPattern（AutoHeal 反复触发，需 builder 模板根除）
#   1 = NoBuilder（LLM 请求的 action 无 builder 注册）
#   2 = BuilderFailure（builder 存在但执行失败）


def _report_autoheal_pattern(
    project: str,
    context: str,
    action: str,
    target_text: str,
    error_pattern: str,
    run_guid: str = None,
) -> None:
    """Fire-and-forget 上报 AutoHeal 触发模式到 CapabilityGap（GapType=0）。

    非阻塞：后端不可达只记 debug 日志，绝不抛异常影响测试主流程。

    P-Fix-AutoHealGate: Only report to DB when AUTOHEAL_REPORT_GAP=true.
    Default: false (don't pollute CapabilityGap table during normal runs).
    Set true only when actively collecting AutoHeal pattern data for analysis.
    Reference: Case 失败诊断 SOP感想 #1
    """
    try:
        import os
        import httpx

        # P-Fix-AutoHealGate: Gate AutoHeal pattern reporting by env var.
        # Avoids polluting CapabilityGap table with test/dev noise.
        if os.environ.get("AUTOHEAL_REPORT_GAP", "false").lower() not in ("true", "1", "yes"):
            logger.debug(
                f"[AutoHealGap] skipping report (AUTOHEAL_REPORT_GAP not set) "
                f"action={action} pattern={error_pattern}"
            )
            return

        url = f"{AppConfig.UPLOAD_SERVER_URL.rstrip('/')}/api/capabilitygap/record"

        payload = {
            "Project": project or "unknown",
            "Context": context or "autoheal",
            "Action": (action or "")[:64],
            "TargetType": "autoheal_pattern",
            "GapType": 0,  # AutoHealPattern
            "ErrorPattern": (error_pattern or "AutoHealTriggered")[:256],
            "RootCauseCode": "AUTOHEAL_PATTERN",
            "RunGuid": run_guid or "",
            "IntentSnippet": (target_text or "")[:256],
            "Status": "open",
        }

        try:
            with httpx.Client(timeout=2.0) as client:
                resp = client.post(url, json=payload)
                if resp.status_code >= 400:
                    logger.debug(
                        f"[AutoHealGap] backend report failed: HTTP {resp.status_code} "
                        f"action={action} pattern={error_pattern}"
                    )
                else:
                    logger.info(
                        f"[AutoHealGap] reported project={project} kind={context} "
                        f"action={action} pattern={error_pattern}"
                    )
        except Exception as http_err:
            logger.debug(f"[AutoHealGap] backend unreachable (non-blocking): {http_err}")
    except Exception as e:
        logger.debug(f"[AutoHealGap] report setup failed (non-blocking): {e}")
