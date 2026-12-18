"""L1Verify 重构 - 模块 2: 判定引擎

双轴判定：StepIntent × SideEffect → Verdict

设计原则：
- 证据驱动：基于步骤描述文本分类意图 + 基于实际副作用判定
- LLM 的 wait_navigation 降级为弱提示，不作权威判断
- 规则矩阵可扩展，每加一个场景加一行规则
- 区分 failed / warning / passed，避免过度报错
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Optional

from .side_effect_detector import SideEffect

logger = logging.getLogger(__name__)


# ── 步骤意图类型 ──
class StepIntent:
    NAVIGATE = "navigate"           # 导航跳转（菜单/链接/面包屑）
    MODAL_TRIGGER = "modal_trigger" # 打开 modal（Create/New/Edit/Delete + button）
    WIZARD_STEP = "wizard_step"     # wizard 内部切换（Next/Previous/Back）
    TAB_SWITCH = "tab_switch"       # tab 切换
    FORM_SUBMIT = "form_submit"     # 表单提交（Save/Submit/Confirm）
    DATA_REFRESH = "data_refresh"   # 数据刷新（Search/Filter/Refresh）
    UI_INTERACT = "ui_interact"     # toggle/checkbox/switch
    TEXT_INPUT = "text_input"       # 输入文本
    VERIFY = "verify"               # 验证类（由 verify executor 自判）
    SELECT_DROPDOWN = "select_dropdown"  # 下拉选择
    UNKNOWN = "unknown"


# ── 判定结果 ──
@dataclass
class Verdict:
    """L1Verify 判定结果"""
    status: str = "passed"          # passed / warning / failed
    root_cause: Optional[str] = None  # 失败根因码，None 表示通过
    intent: str = StepIntent.UNKNOWN
    reason: str = ""                # 人类可读原因

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "root_cause": self.root_cause,
            "intent": self.intent,
            "reason": self.reason,
        }


# ── Task 2: STRICT mode NO_REFRESH exemption (SPA refresh button) ──
# SPA in-page Refresh/Reload buttons do not change URL by design, so
# NO_REFRESH is expected behavior. When STRICT mode (LLM fallback scripts)
# escalates warning → failed, refresh buttons are exempted.
# Label matches /refresh|reload/i (case-insensitive); target_type must be button.
# Mirrors C# OrchestratorStepExecutor.IsStrictRefreshExempt.
# P24-B (2026-08-19): Expanded to include Search/Filter/Query button labels.
# These SPA data-refresh buttons reload table data via AJAX without changing
# the URL. When dom_delta=0 (data already filtered, or search returns same
# results), STRICT mode should not escalate NO_REFRESH to failed — the click
# objectively happened, and a subsequent verify step will catch real data
# issues. Cross-project: applies to any SPA with AJAX search/filter.
# Evidence: V9 batch 2 cases failed with "NO_REFRESH (warning escalated to
# failed for LLM fallback script)" on "Search" button clicks where the table
# already showed the expected data.
STRICT_REFRESH_EXEMPT_LABEL_RE = re.compile(
    r"refresh|reload|search|filter|query|find|lookup|"
    r"搜索|查询|筛选|查找|刷新|重新加载",
    re.IGNORECASE,
)


def is_strict_refresh_exempt(label: Optional[str], target_type: Optional[str]) -> bool:
    """Return True when a NO_REFRESH warning should NOT be escalated to failed
    in STRICT mode (SPA in-page refresh button).

    Condition: target_type == 'button' AND label matches /refresh|reload/i.
    """
    if not label or not target_type:
        return False
    if target_type.lower() != "button":
        return False
    return bool(STRICT_REFRESH_EXEMPT_LABEL_RE.search(label))


class StepIntentClassifier:
    """基于步骤描述文本分类意图（不依赖 LLM intent）"""

    # 导航关键词
    NAVIGATE_KEYWORDS = [
        "导航栏", "菜单", "go to", "navigate", "jump to", "visit",
        "进入", "跳转", "面包屑", "breadcrumb", "sidebar", "侧边栏"
    ]

    # modal 触发按钮关键词（button 文本）
    MODAL_TRIGGER_BUTTONS = [
        "create", "new", "add", "edit", "delete", "remove",
        "import", "export", "upload", "download",
        "新建", "新增", "添加", "编辑", "修改", "删除", "导入", "导出"
    ]

    # wizard 切换按钮
    WIZARD_STEP_BUTTONS = ["next", "previous", "back", "prev", "step"]

    # 表单提交按钮
    FORM_SUBMIT_BUTTONS = [
        "save", "submit", "confirm", "apply", "ok", "done",
        "保存", "提交", "确认", "完成"
    ]

    # 数据刷新按钮
    DATA_REFRESH_BUTTONS = [
        "search", "filter", "refresh", "reload", "query",
        "搜索", "查询", "刷新", "筛选"
    ]

    # UI 交互关键词
    UI_INTERACT_KEYWORDS = [
        "toggle", "checkbox", "switch", "勾选", "取消勾选",
        "选中", "取消选中", "开关"
    ]

    # tab 切换关键词
    # P-Fix-TableNotTab: "tab" substring matches "table" → misclassifies table-cell
    # button clicks as TAB_SWITCH → _judge_tab_switch sees no tab change →
    # TAB_NOT_SWITCHED failure. Use word-boundary matching in classify() for
    # ASCII keywords to prevent false positives like "table", "tabular", "tablist".
    # Evidence: runGuid=ebc3857c Step5 — "Click the 'Decline' button in the
    # 'Action' column of the table's first row" was misclassified as TAB_SWITCH
    # because "table" contains "tab" substring. Chinese case (按钮在"表格"中)
    # passed because "表格" doesn't contain ASCII "tab".
    # "tabs" added to handle plural form ("switch between tabs").
    TAB_KEYWORDS = ["tab", "tabs", "标签页", "切换到"]

    # P-Fix-PaginationClassification: Pagination buttons ("Next page", "Page 2", etc.)
    # were previously misclassified as NAVIGATE (due to "go to"/"navigate" keywords in
    # step text like "Go to page 2") or WIZARD_STEP (due to "next" keyword matching
    # WIZARD_STEP_BUTTONS). Pagination is semantically DATA_REFRESH — it refreshes
    # table data without URL change. Classifying as DATA_REFRESH gives the correct
    # warning fallback (NO_REFRESH) instead of hard failure (NAV_NOT_TRIGGERED).
    PAGINATION_KEYWORDS = [
        "next page", "previous page", "prev page", "last page", "first page",
        "page 1", "page 2", "page 3", "page 4", "page 5", "page 6",
        "page 7", "page 8", "page 9",
        "pagination", "分页", "下一页", "上一页", "首页", "末页",
        "go to page", "跳转到第",
    ]

    # verify 关键词
    VERIFY_KEYWORDS = ["验证", "verify", "check", "assert", "应显示", "应存在", "不应"]

    # select 关键词
    # P-Fix-DropDownHyphen: include "drop-down" (hyphenated) alongside "dropdown".
    # centrifuge_pricing uses "drop-down list" in step actions (see runGuid=95f0afa2
    # Step8), which is the standard English spelling. Without this, only "Select"
    # keyword saves classification — fragile if action text says "Choose ... drop-down".
    SELECT_KEYWORDS = ["下拉", "选择", "select", "dropdown", "drop-down"]

    # fill/input 关键词
    # P-Fix-TypeSubstringFalsePositive: "type" as a verb ("Type 'hello' into...")
    # must not match "type" as a noun in field labels like "Adjustor Type",
    # "Multiplier Type", "Device Type". Using "type '" (with quote+space prefix
    # or quote suffix) restricts the match to the verb form, where "type" is
    # immediately followed by a quoted value.
    # Evidence: runGuid=95f0afa2 Step8 — "Select 'Multiplier' In the \"Adjustor
    # Type\" drop-down list" was misclassified as TEXT_INPUT because "type"
    # substring-matched "Adjustor Type". Then _judge_text_input saw
    # input_value_changed=False (script did select_option, not text fill) →
    # INPUT_REJECTED → case failed despite script returning status=passed.
    INPUT_KEYWORDS = ["输入", "填写", "enter", "input", "fill", "type '", 'type "']

    def classify(self, step_action: str, llm_action: str = "", has_modal_open: bool = False) -> str:
        """分类步骤意图

        Args:
            step_action: 步骤描述文本（中文/英文）
            llm_action: LLM 解析的 action 字段（click/fill/select/verify 等）
            has_modal_open: B7-Fix — 当前页面是否已有 modal 打开。
                当 modal 已打开时，"Create"/"New"/"Add" 等按钮是 modal 内的表单提交
                （点击后 modal 应关闭），而非打开新 modal 的 modal_trigger。
                这避免了把 modal 内的 Create 提交按钮误判为 MODAL_TRIGGER。

        Returns:
            StepIntent 类型字符串
        """
        if not step_action:
            return StepIntent.UNKNOWN

        text = step_action.lower().strip()
        llm_act = (llm_action or "").lower().strip()

        # 1. verify 类（优先级最高）
        if any(kw in text for kw in self.VERIFY_KEYWORDS) or llm_act == "verify":
            return StepIntent.VERIFY

        # 2. select dropdown
        # P-Fix-SelectBeforeInput: SELECT_DROPDOWN must be checked BEFORE
        # TEXT_INPUT. Reason: dropdown actions often include field labels
        # like "Adjustor Type" / "Multiplier Type" / "Device Type" where
        # "type" appears as a NOUN (not a verb). Previously, "type" substring
        # in INPUT_KEYWORDS matched "Adjustor Type" first → misclassified as
        # TEXT_INPUT → _judge_text_input saw no DOM change → INPUT_REJECTED.
        # Evidence: runGuid=95f0afa2 Step8 — "Select 'Multiplier' In the
        # \"Adjustor Type\" drop-down list" was misrouted to TEXT_INPUT.
        # Checking SELECT first ensures "select"/"dropdown" verbs win over
        # any incidental "type" noun in the field label.
        if any(kw in text for kw in self.SELECT_KEYWORDS) or llm_act == "select":
            return StepIntent.SELECT_DROPDOWN

        # 3. text input
        # P-Fix-ClickBeforeInput: CLICK 操作必须优先于 TEXT_INPUT 检查。
        # 原因：步骤如 "点击页面空白处以取消输入框焦点" 包含 "输入" 关键词（在 "输入框" 名词中），
        # 被 INPUT_KEYWORDS 误匹配为 TEXT_INPUT → _judge_text_input 检测 input_value_changed=false
        # → INPUT_REJECTED → case 误判失败。
        # 修复：如果 LLM 明确路由为 click，说明是 CLICK 操作，跳过 TEXT_INPUT 分类。
        # 仅依赖 llm_act == "click" 而非 text.startswith("点击")，避免 "点击输入框输入xxx" 误判。
        # Evidence: runGuid=dd0fa761 Step6。
        # P-Fix-KeyboardNavigation: 键盘导航键（ArrowDown/ArrowUp/Tab/Enter/Escape 等）
        # 不应分类为 TEXT_INPUT。步骤如 "模拟键盘输入'ArrowDown' 5次" 含"输入"关键词，
        # 被 INPUT_KEYWORDS 误匹配为 TEXT_INPUT → _judge_text_input 检测
        # input_value_changed=false（ArrowDown 不改变 input value）
        # → INPUT_REJECTED → case 误判失败。
        # 修复：检测键盘导航键名，跳过 TEXT_INPUT 分类，让它走 UI_INTERACT/CLICK fallback。
        # Evidence: runGuid=9dd1f5e8 Step9 "模拟键盘输入'ArrowDown' 5次" → INPUT_REJECTED。
        _KEYBOARD_NAV_KEYS = (
            "arrowdown", "arrowup", "arrowleft", "arrowright",
            "tab", "enter", "escape", "space", "home", "end",
            "pageup", "pagedown", "backspace", "delete",
        )
        _is_keyboard_nav = (
            "键盘" in text or "keyboard" in text
        ) and any(k in text for k in _KEYBOARD_NAV_KEYS)
        if _is_keyboard_nav:
            # 键盘导航键不是文本输入，走 UI_INTERACT 判定（检查 dom_delta 等）
            return StepIntent.UI_INTERACT
        if llm_act != "click" and (any(kw in text for kw in self.INPUT_KEYWORDS) or llm_act == "fill"):
            return StepIntent.TEXT_INPUT

        # 4. UI 交互（toggle/checkbox）
        if any(kw in text for kw in self.UI_INTERACT_KEYWORDS):
            return StepIntent.UI_INTERACT

        # 4.5. 分页（pagination — 语义上是 data_refresh，URL 不变）
        # Must check BEFORE tab_switch because "table" contains "tab" substring
        # (TAB_KEYWORDS uses substring matching, "tab" matches "table").
        # Must check BEFORE navigate because "Go to page 2" contains "go to" keyword.
        # Must check BEFORE click-action because "Next page" button text startswith
        # "next" would match WIZARD_STEP_BUTTONS.
        if any(kw in text for kw in self.PAGINATION_KEYWORDS):
            return StepIntent.DATA_REFRESH

        # 5. tab 切换
        # P-Fix-TableNotTab: use word-boundary matching for ASCII keywords to
        # prevent "tab" substring from matching "table", "tabular", "tablist",
        # "tabindex", etc. Chinese keywords ("标签页", "切换到") keep substring
        # matching since CJK has no word boundaries.
        if any(
            re.search(r'\b' + re.escape(kw) + r'\b', text) if kw.isascii() else kw in text
            for kw in self.TAB_KEYWORDS
        ):
            return StepIntent.TAB_SWITCH

        # 6. 导航（菜单/链接）
        if any(kw in text for kw in self.NAVIGATE_KEYWORDS):
            return StepIntent.NAVIGATE

        # 7. click 动作分类（基于 button 文本）
        if llm_act == "click" or "点击" in text or "click" in text:
            # 提取 button 文本（中文引号或英文引号）
            btn_text = self._extract_button_text(text)
            if btn_text:
                btn_lower = btn_text.lower()
                # wizard 切换
                if any(btn_lower.startswith(w) or btn_lower == w for w in self.WIZARD_STEP_BUTTONS):
                    return StepIntent.WIZARD_STEP
                # 表单提交
                if any(btn_lower.startswith(w) or btn_lower == w for w in self.FORM_SUBMIT_BUTTONS):
                    # 区分 modal_trigger 和 form_submit
                    # Create/New/Add/Edit/Delete 通常是 modal trigger
                    # Save/Submit/Confirm/Apply 通常是 form submit
                    if any(btn_lower.startswith(w) or btn_lower == w for w in self.MODAL_TRIGGER_BUTTONS):
                        # B7-Fix: 如果 modal 已打开，Create/New/Add 等按钮是
                        # modal 内的表单提交（点击后 modal 应关闭），而非打开新 modal。
                        # 典型场景：modal 内的 "Create" 提交按钮、modal 内的 "Delete"
                        # 确认按钮。这类按钮应该走 form_submit 判定逻辑（_judge_form_submit
                        # 会检查 modal_disappeared 作为 pass 条件）。
                        if has_modal_open:
                            return StepIntent.FORM_SUBMIT
                        return StepIntent.MODAL_TRIGGER
                    return StepIntent.FORM_SUBMIT
                # 数据刷新
                if any(btn_lower.startswith(w) or btn_lower == w for w in self.DATA_REFRESH_BUTTONS):
                    return StepIntent.DATA_REFRESH
                # modal trigger（Create/New/Add/Edit/Delete 等）
                if any(btn_lower.startswith(w) or btn_lower == w for w in self.MODAL_TRIGGER_BUTTONS):
                    # B7-Fix: 同上 — modal 已打开时，Create/New/Add 不算 modal_trigger
                    if has_modal_open:
                        return StepIntent.FORM_SUBMIT
                    return StepIntent.MODAL_TRIGGER

        # 8. 默认
        return StepIntent.UNKNOWN

    def _extract_button_text(self, text: str) -> str:
        """从步骤描述中提取 button 文本

        支持：
        - 点击'Create Translation Task'按钮
        - 点击"Next"按钮
        - 点击‘Save’按钮
        - Click 'Submit' button
        """
        # 优先匹配引号内的文本
        patterns = [
            r"['\"]([^'\"]+)['\"]",       # 'Create' or "Create"
            r"['\"]([^'\"]+)['\"]",       # ‘Create’ or "Create"
            r"button[:\s]+['\"]?([^'\"\s]+)",  # button: Create
        ]
        for p in patterns:
            m = re.search(p, text)
            if m:
                return m.group(1).strip()
        return ""


class VerdictEngine:
    """判定引擎：基于 intent × effect 规则矩阵"""

    def judge(
        self,
        intent: str,
        effect: SideEffect,
        llm_wait_navigation: bool = False,
        script_action_ok: bool = False,
        strict: bool = False,
        label: Optional[str] = None,
        target_type: Optional[str] = None,
    ) -> Verdict:
        """Judge the L1Verify result.

        Args:
            intent: StepIntent type.
            effect: SideEffect observed.
            llm_wait_navigation: LLM-set wait_navigation (weak hint).
            script_action_ok: Whether the script reported action success (clicked/filled).
            strict: STRICT mode (LLM fallback scripts). When True, a warning verdict
                is escalated to failed — except the SPA refresh-button NO_REFRESH
                exemption (Task 2). Mirrors C# OrchestratorStepExecutor STRICT block.
            label: Target element label text (used for the STRICT refresh exemption).
            target_type: Target element type (button/link/..., used for the STRICT
                refresh exemption).

        Returns:
            Verdict result.
        """
        # ── Universal rule: error toast takes priority ──
        if effect.error_toast:
            return Verdict(
                status="failed",
                root_cause="ERROR_TOAST",
                intent=intent,
                reason="Error toast appeared after action",
            )

        # ── Judge by intent classification ──
        if intent == StepIntent.NAVIGATE:
            verdict = self._judge_navigate(effect, script_action_ok)
        elif intent == StepIntent.MODAL_TRIGGER:
            verdict = self._judge_modal_trigger(effect, script_action_ok)
        elif intent == StepIntent.WIZARD_STEP:
            verdict = self._judge_wizard_step(effect)
        elif intent == StepIntent.TAB_SWITCH:
            verdict = self._judge_tab_switch(effect, script_action_ok)
        elif intent == StepIntent.FORM_SUBMIT:
            verdict = self._judge_form_submit(effect)
        elif intent == StepIntent.DATA_REFRESH:
            verdict = self._judge_data_refresh(effect)
        elif intent == StepIntent.UI_INTERACT:
            verdict = self._judge_ui_interact(effect, script_action_ok)
        elif intent == StepIntent.TEXT_INPUT:
            verdict = self._judge_text_input(effect, script_action_ok)
        elif intent == StepIntent.SELECT_DROPDOWN:
            verdict = self._judge_select_dropdown(effect)
        elif intent == StepIntent.VERIFY:
            # Verify steps are judged by verify_runtime (universal_verify_executor).
            # L1 verify is a no-op for VERIFY intent — it trusts verify_runtime's
            # verdict because:
            #   1. verify_runtime already returns status=passed/failed based on
            #      actual DOM assertions (text/value/visibility/color/checkbox etc.)
            #   2. Backend OrchestratorStepExecutor L4756 only enters L1 verify
            #      block when resultStatus=success/warning. verify_runtime failure
            #      (status=failed) skips L1 verify entirely and goes to L3520
            #      failure path directly.
            #   3. Adding a second-layer judgment here would be redundant with
            #      verify_runtime and cause double-judgment complexity.
            verdict = Verdict(status="passed", intent=intent, reason="verify handled by executor")
        else:  # UNKNOWN
            verdict = self._judge_unknown(effect, llm_wait_navigation, script_action_ok)

        # ── Task 2: STRICT mode escalation (warning → failed) + SPA refresh-button exemption ──
        # STRICT mode (LLM fallback scripts) escalates warning to failed because
        # LLM scripts are less trustworthy — a warning (ambiguous side effect) often
        # means the script clicked the wrong element or missed the target. But SPA
        # in-page Refresh/Reload buttons do not change URL by design, so NO_REFRESH
        # must not be escalated for refresh buttons.
        # Mirrors C# OrchestratorStepExecutor STRICT block (IsStrictRefreshExempt).
        if strict and verdict.status == "warning" and verdict.root_cause:
            if verdict.root_cause == "NO_REFRESH" and is_strict_refresh_exempt(label, target_type):
                logger.info(
                    "STRICT refresh exemption: NO_REFRESH not escalated "
                    "(label=%r, target_type=%r)", label, target_type,
                )
            # P-Fix-SubmitNoFeedbackStrictExempt: AJAX form submissions that
            # produce SOME DOM change (dom_delta > 0) but below the 1000
            # threshold should not be escalated to failed in STRICT mode.
            # Evidence: V9 batch 3 cases failed with "SUBMIT_NO_FEEDBACK
            # (warning escalated to failed for LLM fallback script)" on
            # forms that submitted via AJAX without modal/URL change but
            # DID produce small DOM deltas (form reset, field clear, etc.).
            # Escalating these to failed causes false failures on any AJAX
            # form that doesn't produce a toast/redirect/large DOM change.
            # Generic fix: applies to ALL projects, not just testing_coworker.
            # Only escalate when dom_delta == 0 (absolutely no change —
            # submit likely didn't work at all).
            elif verdict.root_cause == "SUBMIT_NO_FEEDBACK" and effect.dom_delta > 0:
                logger.info(
                    "STRICT submit exemption: SUBMIT_NO_FEEDBACK not escalated "
                    "(dom_delta=%d > 0, AJAX form likely succeeded without "
                    "modal/URL change)", effect.dom_delta,
                )
            # P-Fix-NoRefreshDomDeltaExempt (L14-C, 2026-08-19):
            # Cross-project fix for SPA data-refresh buttons (Search/Filter/
            # Reload/etc.) when invoked via LLM fallback scripts. Such buttons
            # reload table data via AJAX without changing the URL, producing
            # small but non-zero DOM deltas (table re-render). Previously
            # NO_REFRESH was only exempted for "refresh/reload" label matches;
            # any other label (e.g. "Search", "Filter", "查询", "搜索") was
            # escalated to failed in STRICT mode, causing false failures on
            # any SPA where data refresh doesn't bump the URL.
            # Evidence: V9 batch TC=1009962363870384128 Step8 — LLM fallback
            # script clicked "Search" button, dom_delta>0 (table reloaded),
            # but L1Verify returned NO_REFRESH warning → STRICT escalated to
            # failed → case aborted even though the click objectively worked.
            # Generic fix: applies to ALL projects with AJAX data refresh.
            # Only escalate NO_REFRESH when dom_delta == 0 (truly nothing
            # happened — click likely missed target or page didn't respond).
            elif verdict.root_cause == "NO_REFRESH" and effect.dom_delta > 0:
                logger.info(
                    "STRICT no-refresh exemption: NO_REFRESH not escalated "
                    "(dom_delta=%d > 0, AJAX data refresh likely succeeded "
                    "without URL change)", effect.dom_delta,
                )
            else:
                verdict = Verdict(
                    status="failed",
                    root_cause=verdict.root_cause,
                    intent=verdict.intent,
                    reason=f"[STRICT] warning escalated to failed: {verdict.root_cause}",
                )
        return verdict

    # ── 各意图的判定规则 ──

    def _judge_navigate(self, effect: SideEffect, script_action_ok: bool = False) -> Verdict:
        # 导航：URL 变化 = 成功
        if effect.url_changed or effect.page_count_changed:
            return Verdict(status="passed", intent=StepIntent.NAVIGATE,
                          reason="Navigation succeeded: URL changed")
        # SPA 内部导航：title 变化或 DOM 大幅变化（>2000）
        if effect.title_changed or effect.dom_delta >= 2000:
            return Verdict(status="passed", intent=StepIntent.NAVIGATE,
                          reason="SPA navigation: title/DOM changed significantly")
        # Task 1 (fix-l1verify-batch-run-stability): Navigation click with zero
        # side effect -> warning (NOT passed). When the script reported click
        # success but no_effect=True AND dom_delta=0 AND url_changed=False
        # (url_changed/page_count_changed guaranteed False by the earlier branch),
        # the click objectively did not navigate. This is NOT an "idempotent
        # action" -- navigation is never idempotent: if URL doesn't change AND
        # DOM doesn't change AND no side effect at all, the click missed its
        # target (likely disabled, covered by overlay, or React component not
        # yet rendered). Emit NAV_CLICK_NO_EFFECT (warning) so:
        #   1. Case continues (warning -> _l1_root_cause=None -> backend skips
        #      L1 failure path, consistent with SPA_INPAGE_NO_URL_CHANGE handling).
        #   2. Downstream step fails VISIBLY (e.g., "New Test Suite button not
        #      found") instead of silent false-pass cascading to confusing errors.
        # Evidence: batch run case 23 Step2 -- side menu click produced
        # no_effect=True, dom_delta=0, url_changed=False, but verdict was passed
        # -> Step3 "New Test Suite button not found" (confusing error; real cause
        # was Step2 navigation click had no effect).
        # Scope: this branch ONLY fires for no_effect=True AND dom_delta=0. The
        # existing SPA_INPAGE_NO_URL_CHANGE branch below handles cases where
        # script_action_ok=True but some side effect exists (no_effect=False) --
        # those are legitimate SPA in-page operations (tab/pagination/accordion)
        # misclassified as NAVIGATE.
        if script_action_ok and effect.no_effect and effect.dom_delta == 0:
            return Verdict(
                status="warning",
                root_cause="NAV_CLICK_NO_EFFECT",
                intent=StepIntent.NAVIGATE,
                reason=f"Navigation click reported success but zero side effect (dom_delta=0, no_effect=True, url_changed=False); click likely missed target or page did not respond",
            )
        # P-Fix-SPANavigateTolerant: SPA in-page operations (tab switch, pagination,
        # accordion expand) are often misclassified as NAVIGATE because step text
        # contains "go to"/"navigate" keywords. In SPA, these operations don't change
        # the URL. If the script reported click success, the action objectively worked —
        # the missing URL change means intent classification was wrong, not that the
        # click failed. Return warning (not failed) so backend treats it as passed
        # (warning status → _l1_root_cause=None → backend skips L1 failure path).
        # Evidence: user report "SPA 应用中页面内操作（如 tab 切换、分页）URL 不变，
        # L1Verify 误判为导航失败". Also consistent with MODAL_NOT_OPENED_BUT_CLICKED
        # pattern in _judge_modal_trigger.
        if script_action_ok:
            return Verdict(
                status="warning",
                root_cause="SPA_INPAGE_NO_URL_CHANGE",
                intent=StepIntent.NAVIGATE,
                reason=f"SPA in-page operation likely: URL unchanged but script reported click success (dom_delta={effect.dom_delta}, title_changed={effect.title_changed}); intent may be misclassified as navigate",
            )
        # 真无副作用（脚本也没报告成功）
        return Verdict(
            status="failed",
            root_cause="NAV_NOT_TRIGGERED",
            intent=StepIntent.NAVIGATE,
            reason="Navigation expected but no URL/title/DOM change detected and script did not report click success",
        )

    def _judge_modal_trigger(self, effect: SideEffect, script_action_ok: bool = False) -> Verdict:
        # modal 出现 = 成功
        if effect.modal_appeared:
            return Verdict(status="passed", intent=StepIntent.MODAL_TRIGGER,
                          reason="Modal appeared after click")
        # B7-Fix (Option 1, defensive fallback): modal 消失也判 pass。
        # 防御性兜底：当 classify() 误把 modal 内的 "Create"/"Delete" 提交按钮分类为
        # MODAL_TRIGGER 时（Option 2 已从源头修复，但防止 intent 推断错误时仍能过），
        # 如果点击后 modal 消失，说明这是一个表单提交按钮（form_submit 语义），
        # 应该判 pass 而非 fail。典型场景：modal 内的 "Create" 提交按钮被误判为 modal_trigger。
        if effect.modal_disappeared:
            return Verdict(status="passed", intent=StepIntent.MODAL_TRIGGER,
                          reason="Modal closed after click (likely form submit inside modal)")
        # dropdown 出现（某些"New"按钮触发 dropdown 而非 modal）
        if effect.dropdown_toggled:
            return Verdict(status="passed", intent=StepIntent.MODAL_TRIGGER,
                          reason="Dropdown toggled (alternative to modal)")
        # P-Fix-ModalTriggerFalsePositive: Tighten DOM-delta fallback threshold.
        # Previously: dom_delta >= 2000 alone was enough to pass modal_trigger intent.
        # This caused false positives when row deletion / table refresh / form submit
        # produced large DOM delta without an actual modal. Evidence: runGuid=c325510b
        # Step11 "Click 'Delete' button" intent=modal_trigger, modal_count_delta=0
        # (no modal in DOM before OR after), but dom_delta=2758 (row deletion caused
        # table re-render) → falsely judged "passed" → Step12 expected modal context
        # but none existed → MODAL_NOT_OPENED failure.
        # Fix: Raise threshold from 2000 to 5000. Row-deletion-style DOM changes
        # typically produce delta 1000-3000; non-standard modals that bypass modal
        # detector usually produce delta > 5000 (full modal DOM structure added).
        if effect.dom_delta >= 5000:
            return Verdict(
                status="passed",
                intent=StepIntent.MODAL_TRIGGER,
                reason=f"DOM changed significantly with no modal detected (dom_delta={effect.dom_delta}, modal detector may have missed non-standard modal)",
            )
        # P-Fix-ModalTriggerZeroEffect: When the script reported a successful click
        # but there was absolutely no side effect (no_effect=True AND dom_delta=0),
        # the click objectively did not achieve its purpose. Evidence: runGuid=
        # 597af1e2-dc66-4557-ba21-dc2a4446ad7f Step25 "Click 'Add Existing Locale'
        # button" — script returned clicked=True (clicked on lucide-plus icon
        # inside the button), but:
        #   - modal_appeared=False (no modal opened)
        #   - modal_disappeared=False
        #   - dropdown_toggled=False
        #   - dom_delta=0 (absolutely no DOM change)
        #   - no_effect=True (every dimension unchanged)
        # Previously this case returned warning (MODAL_NOT_OPENED_BUT_CLICKED) →
        # backend treated as passed → case continued → Step26 tried to fill "TXN %"
        # input of a non-existent row → failed (Input not found). This is a silent
        # false pass that cascades to downstream failures.
        # Fix: when script_action_ok=True but no_effect=True and dom_delta=0,
        # return failed. This is different from _judge_ui_interact / _judge_unknown
        # which treat "script_action_ok + no_effect" as idempotent pass — those
        # intents cover toggle/checkbox/idempotent actions where "no change" means
        # "already in desired state". modal_trigger NEVER makes sense as idempotent:
        # if no modal appears and DOM doesn't change at all, the click did not
        # achieve its semantic goal (button likely disabled, covered by overlay,
        # or click landed on icon without event bubbling to the button).
        if script_action_ok and effect.no_effect and effect.dom_delta == 0:
            return Verdict(
                status="failed",
                root_cause="MODAL_NOT_OPENED_ZERO_EFFECT",
                intent=StepIntent.MODAL_TRIGGER,
                reason=f"Script reported click success but zero side effect (modal_count_delta={effect.modal_count_delta}, dom_delta=0, no_effect=True); click likely hit disabled/covered element or icon without event bubbling",
            )
        # P-Fix-ModalTriggerScriptActionOk: When the script explicitly reported a
        # successful click (clicked=True) but no modal appeared, downgrade to warning
        # instead of failing. Evidence: runGuid=c325510b Step12 "Click 'Delete' button"
        # — centrifuge table row deletion does NOT open a modal; the Delete button
        # directly removes the row. The script returned {"status":"passed","clicked":"Delete"}
        # confirming the click succeeded, but L1Verify returned root_cause=MODAL_NOT_OPENED
        # → step marked failed → case aborted.
        # Rationale: the script action objectively succeeded (DOM-level click worked).
        # The missing modal means our intent classification (modal_trigger) was wrong
        # for this direct-action button, NOT that the click failed. A warning lets the
        # pipeline continue without forcing a retry that would also succeed and produce
        # the same non-modal side effect. This is consistent with how _judge_form_submit
        # returns a warning (SUBMIT_NO_FEEDBACK) rather than failed when there is no
        # clear feedback.
        # NOTE: only enters this branch when there IS some side effect (dom_delta>0
        # or no_effect=False). The zero-effect case is handled above as failed.
        if script_action_ok:
            return Verdict(
                status="warning",
                root_cause="MODAL_NOT_OPENED_BUT_CLICKED",
                intent=StepIntent.MODAL_TRIGGER,
                reason=f"Script reported click success but no modal appeared (modal_count_delta={effect.modal_count_delta}, dom_delta={effect.dom_delta}); intent classification may be wrong for direct-action buttons",
            )
        # 真无副作用 / DOM 变化不足以推断 modal 出现
        return Verdict(
            status="failed",
            root_cause="MODAL_NOT_OPENED",
            intent=StepIntent.MODAL_TRIGGER,
            reason=f"Modal trigger expected but no modal appeared (modal_count_delta={effect.modal_count_delta}, dom_delta={effect.dom_delta})",
        )

    def _judge_wizard_step(self, effect: SideEffect) -> Verdict:
        # wizard step 文本变化 = 成功
        if effect.wizard_step_changed:
            return Verdict(status="passed", intent=StepIntent.WIZARD_STEP,
                          reason=f"Wizard step changed: '{effect.wizard_step_before}' → '{effect.wizard_step_after}'")
        # modal 消失（wizard 完成最后一步）
        if effect.modal_disappeared:
            return Verdict(status="passed", intent=StepIntent.WIZARD_STEP,
                          reason="Modal closed (wizard completed)")
        # URL 变化（某些 wizard 完成后会跳转）
        if effect.url_changed:
            return Verdict(status="passed", intent=StepIntent.WIZARD_STEP,
                          reason="URL changed after wizard step")
        # DOM 大幅变化（>1000，wizard 内容切换）
        if effect.dom_delta >= 1000:
            return Verdict(status="passed", intent=StepIntent.WIZARD_STEP,
                          reason="DOM changed significantly (wizard step likely advanced)")
        # 真无副作用
        return Verdict(
            status="failed",
            root_cause="WIZARD_STUCK",
            intent=StepIntent.WIZARD_STEP,
            reason="Wizard step expected but no step/modal/DOM change detected",
        )

    def _judge_tab_switch(self, effect: SideEffect, script_action_ok: bool = False) -> Verdict:
        # tab 文本变化 = 成功
        if effect.tab_changed:
            return Verdict(status="passed", intent=StepIntent.TAB_SWITCH,
                          reason=f"Tab switched: '{effect.tab_before}' → '{effect.tab_after}'")
        # DOM 变化（tab 内容刷新）
        if effect.dom_delta >= 1000:
            return Verdict(status="passed", intent=StepIntent.TAB_SWITCH,
                          reason="DOM changed (tab content refreshed)")
        # P-Fix-TabSwitchFalseFail: When the script reported click success but no
        # tab change was detected, downgrade to warning instead of failing.
        # Evidence: custom SPA tabs that don't use standard framework classes
        # (ant-design .ant-tabs-tab-active, Element UI .el-tabs__item.is-active,
        # ARIA [role="tab"][aria-selected="true"]) leave active_tab empty in both
        # snapshots → tab_changed=False. Idempotent tab clicks (tab already
        # active) also produce identical active_tab → tab_changed=False. Both
        # cases previously returned failed (TAB_NOT_SWITCHED) → false fail →
        # case aborted. The script action objectively succeeded (DOM-level click
        # worked); the missing tab change means either the active-tab detector
        # missed a non-standard implementation or the click was idempotent —
        # neither warrants a hard failure. Mirrors MODAL_NOT_OPENED_BUT_CLICKED
        # in _judge_modal_trigger and SPA_INPAGE_NO_URL_CHANGE in _judge_navigate.
        if script_action_ok:
            return Verdict(
                status="warning",
                root_cause="TAB_NOT_SWITCHED",
                intent=StepIntent.TAB_SWITCH,
                reason=f"Script reported click success but no tab change detected (tab_changed=False, dom_delta={effect.dom_delta}); custom SPA tabs or idempotent clicks may evade the active-tab detector",
            )
        # 真无副作用（脚本也没报告成功）
        return Verdict(
            status="failed",
            root_cause="TAB_NOT_SWITCHED",
            intent=StepIntent.TAB_SWITCH,
            reason="Tab switch expected but no tab/DOM change detected and script did not report click success",
        )

    def _judge_form_submit(self, effect: SideEffect) -> Verdict:
        # modal 消失（提交后关闭）= 成功
        if effect.modal_disappeared:
            return Verdict(status="passed", intent=StepIntent.FORM_SUBMIT,
                          reason="Modal closed after submit")
        # URL 变化（提交后跳转）= 成功
        if effect.url_changed:
            return Verdict(status="passed", intent=StepIntent.FORM_SUBMIT,
                          reason="URL changed after submit")
        # 成功 toast（如果有 success toast 检测）
        # 留作扩展点
        # 无反馈但 DOM 变化（可能是表单重置）
        if effect.dom_delta >= 1000:
            return Verdict(status="passed", intent=StepIntent.FORM_SUBMIT,
                          reason="DOM changed (form likely submitted)")
        # 无反馈，warning 而非 failed（避免过度报错）
        return Verdict(
            status="warning",
            root_cause="SUBMIT_NO_FEEDBACK",
            intent=StepIntent.FORM_SUBMIT,
            reason="Form submitted but no clear feedback (modal/URL unchanged)",
        )

    def _judge_data_refresh(self, effect: SideEffect) -> Verdict:
        # spinner 出现（数据加载中）= 成功
        if effect.spinner_appeared:
            return Verdict(status="passed", intent=StepIntent.DATA_REFRESH,
                          reason="Spinner appeared (data loading)")
        # DOM 变化（数据刷新）
        if effect.dom_delta >= 500:
            return Verdict(status="passed", intent=StepIntent.DATA_REFRESH,
                          reason="DOM changed (data refreshed)")
        # URL 变化（搜索 URL 参数变化）
        if effect.url_changed:
            return Verdict(status="passed", intent=StepIntent.DATA_REFRESH,
                          reason="URL changed (query params updated)")
        # 无反馈
        return Verdict(
            status="warning",
            root_cause="NO_REFRESH",
            intent=StepIntent.DATA_REFRESH,
            reason="Data refresh expected but no spinner/DOM/URL change detected",
        )

    def _judge_ui_interact(self, effect: SideEffect, script_action_ok: bool) -> Verdict:
        # 脚本报告动作成功 + 无副作用 = 幂等操作（已选中/已展开）
        if script_action_ok and effect.no_effect:
            return Verdict(status="passed", intent=StepIntent.UI_INTERACT,
                          reason="Idempotent action (script reported success, target already in desired state)")
        # DOM 变化 = 成功
        if effect.dom_delta >= 100:
            return Verdict(status="passed", intent=StepIntent.UI_INTERACT,
                          reason="DOM changed (UI toggled)")
        # tab 变化（某些 toggle 切换 tab）
        if effect.tab_changed:
            return Verdict(status="passed", intent=StepIntent.UI_INTERACT,
                          reason="Tab changed")
        # 无副作用 + 脚本未报告成功
        return Verdict(
            status="warning",
            root_cause="UI_NO_EFFECT",
            intent=StepIntent.UI_INTERACT,
            reason="UI interaction expected but no DOM/tab change detected",
        )

    def _judge_text_input(self, effect: SideEffect, script_action_ok: bool = False) -> Verdict:
        # P-Fix-TinyMCE-L1: MCP executor already verified fill (incl. tinymce iframe).
        # SideEffect only tracks visible input/textarea.value — tinymce content lives
        # in iframe and does not bump input_values_len → false INPUT_REJECTED.
        if script_action_ok:
            return Verdict(status="passed", intent=StepIntent.TEXT_INPUT,
                          reason="Script reported fill success (executor verified)")
        # input value property 变化 = 成功（Vue/React fill 的核心信号）
        if effect.input_value_changed:
            return Verdict(status="passed", intent=StepIntent.TEXT_INPUT,
                          reason="Input value changed (input accepted)")
        # P-Fix-LargeDomNoInput: input_value 没变但 DOM 大幅变化（>=2000），
        # 说明是副作用（如日期面板弹出、下拉展开），不是填值成功 → failed。
        # Evidence: runGuid=d6c01636 Step5 — fill 'Due Date' 但值没进去，
        # dom_delta=21824 是日期选择器面板弹出，input_value_changed=false。
        if effect.dom_delta >= 2000:
            return Verdict(
                status="failed",
                root_cause="INPUT_REJECTED",
                intent=StepIntent.TEXT_INPUT,
                reason=f"Input value unchanged but DOM changed significantly (dom_delta={effect.dom_delta}), likely side-effect not fill",
            )
        # DOM 变化（input value 变化）= 成功（小变化可能是 React 状态未同步到 property）
        # TinyMCE / RTE iframe content changed
        if getattr(effect, "rte_content_changed", False):
            return Verdict(status="passed", intent=StepIntent.TEXT_INPUT,
                          reason="Rich text editor content changed")
        # DOM 变化（input value 变化）= 成功
        if effect.dom_delta >= 10:  # input 变化通常很小
            return Verdict(status="passed", intent=StepIntent.TEXT_INPUT,
                          reason="DOM changed (input accepted)")
        # 真无副作用
        return Verdict(
            status="failed",
            root_cause="INPUT_REJECTED",
            intent=StepIntent.TEXT_INPUT,
            reason="Text input expected but no DOM change detected",
        )

    def _judge_select_dropdown(self, effect: SideEffect) -> Verdict:
        # P-Fix-SelectUrlChanged: navigational selects (project navigator /
        # menu_item selects) navigate the page — URL change IS the intended
        # effect and must be judged as success. Previously this judge only
        # checked dropdown_toggled/dom_delta, so a select that navigated
        # (url_changed=True) still returned SELECT_NO_EFFECT warning →
        # STRICT escalation (LLM fallback scripts) aborted the case even
        # though the select objectively worked.
        # Evidence: runGuid=9cffe008 Step1 "select 'Testing Coworker'
        # menu_item" (2026-08-31 06:49) — url /home → / (project switch
        # navigated), verdict SELECT_NO_EFFECT → case aborted, steps 2-7
        # all skipped.
        if effect.url_changed or effect.page_count_changed:
            return Verdict(status="passed", intent=StepIntent.SELECT_DROPDOWN,
                          reason="URL changed (navigational select)")
        # dropdown 状态变化 = 成功
        if effect.dropdown_toggled:
            return Verdict(status="passed", intent=StepIntent.SELECT_DROPDOWN,
                          reason="Dropdown toggled")
        # DOM 变化（选中后下拉关闭，值显示）
        if effect.dom_delta >= 100:
            return Verdict(status="passed", intent=StepIntent.SELECT_DROPDOWN,
                          reason="DOM changed (option selected)")
        # 无副作用
        return Verdict(
            status="warning",
            root_cause="SELECT_NO_EFFECT",
            intent=StepIntent.SELECT_DROPDOWN,
            reason="Dropdown select expected but no DOM change detected",
        )

    def _judge_unknown(self, effect: SideEffect, llm_wait_nav: bool, script_action_ok: bool) -> Verdict:
        # 保守方案：llm_wait_nav 降级为纯日志辅助，不参与判定。
        # 原因：wait_navigation 是 LLM 前置声明，与 StepIntent 事后验证重复且可能冲突，
        #       LLM 误判（如把打开 Drawer 当成导航）会导致 case 被错误中断。
        #       L1Verify 完全依赖 StepIntent × SideEffect 双轴判定，证据驱动。
        # 有明确副作用 = 成功
        if effect.url_changed or effect.page_count_changed:
            return Verdict(status="passed", intent=StepIntent.UNKNOWN,
                          reason="URL changed (navigation detected)")
        if effect.modal_appeared:
            return Verdict(status="passed", intent=StepIntent.UNKNOWN,
                          reason="Modal appeared")
        if effect.wizard_step_changed:
            return Verdict(status="passed", intent=StepIntent.UNKNOWN,
                          reason="Wizard step changed")
        if effect.tab_changed:
            return Verdict(status="passed", intent=StepIntent.UNKNOWN,
                          reason="Tab changed")
        # DOM 大幅变化（>2000）
        if effect.dom_delta >= 2000:
            return Verdict(status="passed", intent=StepIntent.UNKNOWN,
                          reason="DOM changed significantly")
        # 脚本报告成功 + 无副作用 = 幂等操作
        if script_action_ok and effect.no_effect:
            return Verdict(status="passed", intent=StepIntent.UNKNOWN,
                          reason="Idempotent action (script reported success)")
        # 真无副作用 → warning（不中断 case），忽略 llm_wait_nav 信号
        if effect.no_effect:
            return Verdict(
                status="warning",
                root_cause="NO_SIDE_EFFECT",
                intent=StepIntent.UNKNOWN,
                reason="No side effect detected after action",
            )
        # 有微弱副作用（DOM < 2000）
        return Verdict(status="passed", intent=StepIntent.UNKNOWN,
                      reason=f"Minor side effect detected (dom_delta={effect.dom_delta})")
