"""VerifyIntent normalization — structured intent / NL expectation → universal verify schema."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Optional

from ...log import logger


_SUPPORTED_ASSERTION_TYPES = frozenset({
    # text / value
    "text", "value", "placeholder", "attribute",
    # P3 (v6 Spec): composite aliases — text_equals (text+equals),
    # value_contains (value+contains). normalize_verify_intent rewrites
    # them to the decomposed form before execution so verify_runtime.py.tpl
    # sees only canonical types. Kept in this set so is_supported_verify_intent
    # accepts them at the boundary.
    "text_equals", "value_contains",
    # control state
    "checked", "unchecked", "disabled", "enabled", "readonly", "required",
    "visible", "hidden",
    # P-BatchSwitch: 批量验证容器内所有开关/复选框状态
    "all_checked", "all_unchecked",
    # color
    "color", "background_color", "color_distinct",
    # table
    "table_cell", "table_header", "row_count", "row_filter_match", "empty", "count", "sort_order",
    # dropdown
    "options", "selected",
    # form / popup
    "form_error", "field_error", "modal_text", "toast", "notification",
    # page-level
    "url", "title",
    # datetime
    "datetime_range",
    # wait_until: poll-based state change assertion (e.g., wait for table cell text
    # to change from "In Progress" to "Completed"). Uses page.wait_for_function
    # internally with configurable timeout_seconds (default 30s).
    "wait_until",
    # hover tooltip
    "tooltip",
    # highlighted state (background color distinct from siblings)
    "highlighted",
    # download event
    "download",
    # clickable state (cursor:pointer or anchor tag)
    "clickable",
    # cursor state (cursor:not-allowed = disabled)
    "cursor",
    # cross-step state change: compares before[attr] != after[attr] from a
    # prior step's element snapshot (StepVariables[step_N_snapshot]).
    # Requires target.ref_step (int) and assertion.attribute (one of:
    # checked|value|text|color|visible) to identify which snapshot attribute
    # to compare. verify_runtime.py.tpl resolves the snapshot and performs
    # the before/after comparison.
    "state_changed",
})

# Operators honored by the runtime executor (see _compare / _compare_numeric).
# Compound operators (at_least/at_most/between/all_of/any_of/contains_all/
# contains_any) cover common compound verify scenarios natively, avoiding
# LLM fallback for these structured assertions.
# Spec: llm-fallback-classifier-rule-resync (Task 2).
_SUPPORTED_OPERATORS = frozenset({
    "equals", "not_equals", "contains", "not_contains",
    "starts_with", "ends_with", "regex", "equals_ignore_case",
    "contains_all", "contains_any", "any_of", "all_of",
    "at_least", "at_most",
    "gt", "gte", "lt", "lte", "between",
})

_NAMED_COLORS = (
    "red", "green", "blue", "yellow", "orange", "purple", "pink", "brown", "black", "white",
    "gray", "grey", "cyan", "magenta", "lime", "navy", "teal", "silver", "gold", "maroon",
    "olive", "aqua", "fuchsia", "violet", "indigo", "crimson", "coral", "salmon", "khaki",
    "beige", "tan", "ivory", "azure", "mint", "turquoise",
    "红色", "绿色", "蓝色", "黄色", "橙色", "紫色", "粉色", "棕色", "黑色", "白色", "灰色",
)
_NAMED_COLOR_SET = frozenset(c.lower() for c in _NAMED_COLORS)

_HEX_COLOR_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b")
_RGB_COLOR_RE = re.compile(r"rgba?\([^)]+\)", re.IGNORECASE)
_HSL_COLOR_RE = re.compile(r"hsla?\([^)]+\)", re.IGNORECASE)
_PAREN_COLOR_RE = re.compile(r"\(\s*(\w+)\s+colou?r\s*\)", re.IGNORECASE)
_COLOR_WORD_RE = re.compile(
    r"\b(" + "|".join(re.escape(c) for c in _NAMED_COLORS if c.isascii()) + r")\s+colou?r\b",
    re.IGNORECASE,
)
_COLOR_IS_RE = re.compile(r"colou?r\s*(?:is|:|=)\s*['\"]?([^'\"(),]+)['\"]?", re.IGNORECASE)


def _norm(s: Any) -> str:
    return (str(s) if s is not None else "").strip()


def _lower(s: Any) -> str:
    return _norm(s).lower()


def _parse_bool(val: Any, default: bool = True) -> bool:
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    s = _lower(val)
    if s in ("true", "1", "yes", "on", "checked"):
        return True
    if s in ("false", "0", "no", "off", "unchecked"):
        return False
    return default


def _extract_quoted(text: str) -> Optional[str]:
    # P-Fix-PossessiveQuote: skip possessive/contraction apostrophes — in
    # "the row's 'Value' field" the apostrophe in "row's" is NOT a quote
    # delimiter; the naive pattern grabbed 's ' as the label (P2 triage
    # evidence 2026-09-12). The lookbehind only excludes ASCII letters/
    # digits so Chinese quotes (验证表格'X'列) still match.
    m = re.search(r"(?<![a-zA-Z0-9])['\"]([^'\"]+)['\"]", text or "")
    return m.group(1) if m else None


def _extract_all_quoted(text: str) -> list:
    return re.findall(r"(?<![a-zA-Z0-9])['\"]([^'\"]+)['\"]", text or "")


def _extract_table_column_from_expectation(exp: str) -> Optional[str]:
    """Extract table column name from NL — supports quoted/bare Chinese and English patterns."""
    exp = _norm(exp)
    if not exp:
        return None
    m = re.search(
        r"(?:首行|第一行|first row)\s+['\"]?([^'\"\n]+?)['\"]?\s*列",
        exp,
        re.IGNORECASE,
    )
    if m:
        return m.group(1).strip()
    m = re.search(r"['\"]([^'\"]+)['\"]\s*列", exp)
    if m:
        return m.group(1).strip()
    m = re.search(
        r"\bcolumn\s+['\"]?([^'\"\s,]+(?:\s+[^'\"\s,]+)*)['\"]?",
        exp,
        re.IGNORECASE,
    )
    if m:
        _candidate = m.group(1).strip()
        # P-Fix-ColumnBeforeKeyword: 确保提取的不是 "of the table..." 等介词短语。
        # 英文步骤常为 "'Action' column of the table"，列名在 column 前面，
        # 上面的正则会错误匹配 column 后面的 "of the table..."。
        # 如果候选值包含介词/冠词开头，说明是误匹配，跳过。
        if not re.match(r"^(of|the|a|an|in|on|at|for|with|from|to|by)\b", _candidate, re.IGNORECASE):
            return _candidate
    # P-Fix-QuotedBeforeColumn: 匹配 "'Action' column" 模式（引号内容在 column 前面）。
    # Evidence: runGuid=523eac63 Step4 "Verify the 'Action' column of the table
    # displays the text 'Accept' and 'Decline'" → 原正则匹配 "of the table..."
    # → 应匹配 'Action'。
    # P-Fix-PossessiveField (2026-09-12): also match "'X' field" — P2 triage
    # evidence "the row's 'Value' field" (table row edit) never matched the
    # column-only pattern → column="" → verify targeted the wrong cell.
    # "row's 'X' column" is safe here regardless: re.search slides past the
    # possessive "'s '" pair to the quoted name followed by "column".
    m = re.search(r"['\"]([^'\"]+)['\"]\s*(?:column|field)\b", exp, re.IGNORECASE)
    if m:
        return m.group(1).strip()
    # P-Fix-BareColumnName: Match bare (unquoted) English column names between "表格" and "列".
    # Evidence: runGuid=7a5b3e42 Step9 "验证表格Target Language列文本没有highlighted"
    # → "Target Language" is not quoted, patterns 1-3 don't match → column="" →
    # highlighted assertion fails with "Highlight target not found: ".
    m = re.search(r"表格([A-Za-z][A-Za-z\s]*?)\s*列", exp, re.IGNORECASE)
    if m:
        return m.group(1).strip()
    return None


def _is_table_row_reference(exp_l: str) -> bool:
    return any(k in exp_l for k in ("row", "first row", "第一行", "首行", "第1行"))


def _is_named_color(token: str) -> bool:
    return _lower(token) in _NAMED_COLOR_SET


def _extract_color_from_expectation(exp: str) -> Optional[str]:
    """Extract color token from NL — supports names, hex, rgb/rgba, hsl, (green color), etc."""
    exp = _norm(exp)
    if not exp:
        return None

    m = _HEX_COLOR_RE.search(exp)
    if m:
        return m.group(0)

    m = _RGB_COLOR_RE.search(exp)
    if m:
        return m.group(0)

    m = _HSL_COLOR_RE.search(exp)
    if m:
        return m.group(0)

    m = _PAREN_COLOR_RE.search(exp)
    if m:
        return m.group(1).lower()

    m = _COLOR_WORD_RE.search(exp)
    if m:
        return m.group(1).lower()

    m = _COLOR_IS_RE.search(exp)
    if m:
        token = _norm(m.group(1)).strip("'\"")
        if token:
            return token.lower()

    exp_l = exp.lower()
    for name in sorted(_NAMED_COLORS, key=len, reverse=True):
        nl = name.lower()
        if re.search(r"\b" + re.escape(nl) + r"\b", exp_l):
            return nl
    return None


def _is_badge_or_status_context(exp_l: str) -> bool:
    return any(k in exp_l for k in ("badge", "tag", "status", "徽章", "标签", "状态"))


def _is_color_verification(exp: str, exp_l: str) -> bool:
    if _extract_color_from_expectation(exp):
        return True
    return any(k in exp_l for k in (
        "background color", "background-color", "bgcolor", "背景色", "背景颜色",
        "text color", "font color", "字体颜色", "颜色为", "颜色是",
        "colour is", "color is",
    ))


def _label_from_quotes_excluding_colors(exp: str) -> Optional[str]:
    for q in _extract_all_quoted(exp):
        ql = q.lower()
        if _is_named_color(q) or q.startswith("#") or "rgb" in ql or "hsl" in ql:
            continue
        return q
    return None


def _implies_all_matching_badges(exp_l: str) -> bool:
    # P-Fix-CJKKeywords: 中英文双语 — 服务/徽章/标签/所有/每个/全部/多条
    if any(k in exp_l for k in ("服务", "徽章", "标签", "所有", "每个", "全部", "多条")):
        return True
    return bool(re.search(
        r"\bservices\b|\bbadges\b|\btags\b|\ball\b|\beach\b|\bevery\b|\bmultiple\b",
        exp_l,
    ))


def _infer_distinct_badge_labels(exp: str, exp_l: str) -> str:
    quotes = _extract_all_quoted(exp)
    if len(quotes) >= 2:
        return ", ".join(quotes[:2])
    labels = []
    for word in ("Active", "Inactive"):
        if word.lower() in exp_l:
            labels.append(word)
    if len(labels) >= 2:
        return ", ".join(labels)
    return "Active, Inactive"


def _is_dialog_context(exp_l: str) -> bool:
    return any(k in exp_l for k in (" dialog", "dialog ", " modal", "modal ", "弹窗", "对话框"))


def _extract_button_labels_from_expectation(exp: str) -> list:
    """Extract quoted button labels; supports 'Cancel' or 'Deactivate' patterns."""
    quotes = _extract_all_quoted(exp)
    if len(quotes) >= 2 and re.search(r"\bor\b", exp, re.IGNORECASE):
        return quotes
    if len(quotes) == 1 and re.search(r"\bor\b", exp, re.IGNORECASE):
        m = re.search(
            r"['\"]([^'\"]+)['\"]\s+or\s+['\"]([^'\"]+)['\"]",
            exp,
            re.IGNORECASE,
        )
        if m:
            return [m.group(1).strip(), m.group(2).strip()]
    return quotes


def _is_present_check(exp_l: str) -> bool:
    return any(k in exp_l for k in (
        " is present", " present", "present ", " displayed", " is displayed",
        " is shown", " is visible", " exists", " appears", "appears",
        "存在", "显示", "可见", "出现",
    ))


def _is_multiple_entries_check(exp_l: str) -> bool:
    if re.search(r"\bmultiple\b", exp_l) and any(
        k in exp_l for k in ("entries", "rows", "records", "items", "listed", "行", "记录")
    ):
        return True
    return any(k in exp_l for k in (
        "entries are listed", "entries listed", "rows are listed", "are listed in the table",
    )) and "table" in exp_l


def _is_filtered_results_check(exp_l: str) -> bool:
    """Detect 'table filters to show entries matching criteria' style expectations.

    These verify that a table shows filtered results — every visible row should
    match the previously entered search term and/or filter criteria.

    Examples:
      - "table filters to show only log entries matching both the search and filter criteria"
      - "table shows filtered results"
      - "table displays matching records"
      - "表格过滤后只显示匹配条件的记录"
    """
    has_table = "table" in exp_l or "表格" in exp_l
    has_results = any(k in exp_l for k in (
        "entries", "rows", "records", "results", "log entries",
        "条目", "记录", "数据行",
    ))
    has_action = any(k in exp_l for k in (
        "filter", "show", "display", "shows", "displays",
        "过滤", "显示", "展示",
    ))
    return has_table and has_results and has_action


def _extract_filter_tokens(exp: str, exp_l: str) -> list:
    """Extract quoted tokens from a filtered-results expectation.

    These are the search terms / section names that every row should match.
    e.g. "matching both the search 'tianying' and filter 'Buy Rates' criteria"
    → ['tianying', 'Buy Rates']
    """
    quotes = re.findall(r"['\"]([^'\"]+)['\"]", exp)
    return [q for q in quotes if q.strip()]


def _infer_filter_scope(exp_l: str) -> str:
    """Determine what kind of filter match is expected.

    Returns one of:
      - 'search_and_filter' — row must match BOTH search term and filter section
      - 'search'            — row must contain the search term
      - 'filter'            — row must match the filter section
      - 'any'               — row must match any of the provided tokens
    """
    has_both = "both" in exp_l or "和" in exp_l or "与" in exp_l or "以及" in exp_l
    has_search = any(k in exp_l for k in ("search", "搜索", "查找"))
    has_filter = any(k in exp_l for k in ("filter", "section", "筛选", "分区", "部分"))
    if has_both and (has_search or has_filter):
        return "search_and_filter"
    if has_search:
        return "search"
    if has_filter:
        return "filter"
    return "any"


def _is_negative(text: str) -> bool:
    t = _lower(text)
    patterns = (
        r"\bnot\b", r"\bdoes not\b", r"\bdoesn't\b", r"\bshould not\b",
        r"\binvisible\b", r"\bhidden\b", r"\bnot visible\b", r"\bnot displayed\b",
        r"\bnot shown\b", r"\bnot present\b", r"\bno longer\b",
        r"不可见", r"未显示", r"不存在", r"不应", r"没有", r"隐藏",
    )
    return any(re.search(p, t) for p in patterns)


def _infer_operator(exp_l: str, default: str = "contains") -> str:
    """Infer comparison operator from NL expectation (lowercased)."""
    if any(k in exp_l for k in ("starts with", "以...开头", "以", "前缀", "prefix")):
        if "starts with" in exp_l or "前缀" in exp_l or "以" in exp_l:
            return "starts_with"
    if any(k in exp_l for k in ("ends with", "以...结尾", "后缀", "suffix")):
        if "ends with" in exp_l or "后缀" in exp_l:
            return "ends_with"
    if any(k in exp_l for k in ("regex", "正则", "pattern match", "matches pattern")):
        return "regex"
    if any(k in exp_l for k in ("case insensitive", "case-insensitive", "ignore case", "ignoring case", "忽略大小写", "不区分大小写")):
        return "equals_ignore_case"
    if any(k in exp_l for k in ("exactly", "exact match", "完全一致", "精确", "严格相等")):
        return "equals"
    if any(k in exp_l for k in ("does not contain", "不包含", "不含")):
        return "not_contains"
    if any(k in exp_l for k in ("does not equal", "不等于", "不是", "不为")):
        return "not_equals"
    if any(k in exp_l for k in ("greater than", "超过", "多于")):
        return "gt"
    if any(k in exp_l for k in ("at least", "不少于", "最少")):
        return "gte"
    if any(k in exp_l for k in ("less than", "少于", "不超过")):
        return "lt"
    if any(k in exp_l for k in ("at most", "最多")):
        return "lte"
    if any(k in exp_l for k in ("between", "range", "介于", "范围")):
        return "between"
    if any(k in exp_l for k in ("contains all", "包含全部", "都包含")):
        return "contains_all"
    if any(k in exp_l for k in ("contains any", "包含任一", "任一包含")):
        return "contains_any"
    if "contain" in exp_l or "包含" in exp_l:
        return "contains"
    if "equal" in exp_l or "等于" in exp_l or "为" in exp_l:
        return "equals"
    return default


def _infer_assertion_from_expectation(
    expectation: str,
    target_type: str = "",
    label: str = "",
    value: str = "",
) -> Dict[str, Any]:
    """Heuristic: map NL expectation to assertion block."""
    exp = _norm(expectation)
    exp_l = exp.lower()
    tt = _lower(target_type)
    negative = _is_negative(exp)

    # P10-TargetTypePriority: When target_type is ITSELF a supported
    # assertion_type (e.g., "table_cell", "table_header", "row_count",
    # "toast", "url", "title", "count", "sort_order"), use it directly
    # instead of inferring from NL text. The harness/LLM emitted an
    # explicit target.type — that's a stronger signal than NL keywords
    # which can be ambiguous (e.g., "field of the new row equals X"
    # contains "row" but means table_cell, not row_count).
    # Evidence: V9 runGuid=381fe3cb Step verify
    #   target.type="table_cell" + expectation "Verify the 'Test Case ID'
    #   field of the new row equals 'AutoTest-1787135714'" →
    #   _infer_assertion_from_expectation matched \brows?\b on "new row"
    #   → returned row_count + extracted digits "1787135714" from
    #   "AutoTest-1787135714" as expected → "Row count mismatch" at
    #   runtime (21 rows != 1787135714). The correct routing is
    #   table_cell (verify cell text equals value).
    # Cross-project: any LLM that emits target.type=table_cell (or any
    # supported assertion type) without an assertion block is covered —
    # not specific to testing_coworker.
    if tt and tt in _SUPPORTED_ASSERTION_TYPES:
        _p10_property = _default_property(tt)
        _p10_expected = value or _extract_quoted(exp) or label or ""
        _p10_op = _infer_operator(exp_l, "equals" if _p10_expected else "contains")
        return {
            "type": tt,
            "property": _p10_property,
            "operator": _p10_op,
            "expected": _p10_expected,
        }

    # ── P-VarMemory: note/remember 前缀剥离 ──
    # "Note the current total log count" → "the current total log count" → count assertion
    # note 步骤的意图是"读取并记住当前值"，不关心具体数值，只需通过并捕获 captured_value
    _note_prefixes = (
        "note ", "remember ", "record ", "extract ", "capture ", "memorize ",
        "note that ", "remember that ",
        "记录", "记住", "留意", "提取", "捕获",
    )
    _is_note_step = False
    _note_original_exp = ""  # P-VarMemory: keep original for label extraction
    for _p in _note_prefixes:
        if exp_l.startswith(_p):
            _note_original_exp = exp
            exp = exp[len(_p):].strip()
            exp_l = exp.lower()
            _is_note_step = True
            break

    # P-VarMemory: note step — infer target label AND assertion type from text.
    # Handles ALL value types (count, text, value, color, visible, selected, url, title, etc.)
    # in both English and Chinese. Makes cross-step value capture work for any website
    # and any component, not just "total count" scenarios.
    if _is_note_step and not label:
        import re as _re_note

        # ── Pattern table: (regex, label_group, assertion_type) ──
        # Order matters: more specific patterns first.
        _note_patterns = [
            # count patterns (English)
            (r'(\w+(?:\s+\w+){0,3})\s+count\b', 1, "count"),
            (r'\bcount\s+(?:of|for)\s+(.+)', 1, "count"),
            # count patterns (Chinese)
            (r'(.+?)的?(?:总数|数量|个数|条数)', 1, "count"),
            (r'(?:总数|数量|个数|条数)', 0, "count"),
            # row count
            (r'(\w+(?:\s+\w+){0,3})\s+(?:row\s+)?count\b', 1, "row_count"),
            (r'(.+?)的?行数', 1, "row_count"),
            # text / value patterns
            (r'(?:text|value|值|文本|内容)\s+(?:of|for|是|=)?\s*["\']?([^"\']+)["\']?', 1, "text"),
            (r'(.+?)的?(?:文本|值|内容|文字)', 1, "text"),
            # color patterns
            (r'(?:color|colour|颜色)\s+(?:of|for|是)?\s*["\']?([^"\']+)["\']?', 1, "color"),
            (r'(.+?)的?颜色', 1, "color"),
            # selected value
            (r'(?:selected|selected value|选中|已选)\s+(?:value|值)?\s*(?:of|for|是|=)?\s*["\']?([^"\']+)["\']?', 1, "selected"),
            (r'(.+?)的?(?:选中值|已选值|选择值)', 1, "selected"),
            # url
            (r'(?:url|link|链接|地址)', 0, "url"),
            # title
            (r'(?:title|标题|页面标题)', 0, "title"),
            # placeholder
            (r'(?:placeholder|占位符|提示文字)\s+(?:of|for)?\s*["\']?([^"\']+)["\']?', 1, "placeholder"),
            # attribute
            (r'(\w+)\s+attribute\s+(?:of|for)?\s*["\']?([^"\']+)["\']?', 2, "attribute"),
        ]

        _note_inferred_assertion = "text"  # default
        for _pat, _grp, _asn_type in _note_patterns:
            _m = _re_note.search(_pat, exp_l)
            if _m:
                if _grp > 0 and _m.group(_grp):
                    label = _m.group(_grp).strip()
                    # Clean common English prefixes
                    label = _re_note.sub(r'^(the|a|an|current|total|all|page|displayed|on|shown|of)\s+', '', label).strip() or label
                _note_inferred_assertion = _asn_type
                break
        else:
            # Fallback: if note step mentions "count" anywhere, use count assertion
            if "count" in exp_l or "总数" in exp_l or "数量" in exp_l or "条数" in exp_l:
                _note_inferred_assertion = "count"

    # ── Page-level: URL / title ──
    # IMPORTANT: Keep URL detection specific. A broad \burl\b regex would
    # steal expectations like "Verify the URL column shows 'Name'" away from
    # text/table assertions — those would then have no element to highlight.
    # L13-UrlLabelFallback: When expectation uses "navigates to '<label>'"
    # phrasing but the quoted value is NOT a URL fragment (no '/', no 'http'
    # prefix, no domain-like pattern), the previous code blindly used the
    # label as URL expected value, causing "URL mismatch":
    #   expectation: "Verify the page navigates to the 'View all' section"
    #   old: expected="View all" → URL contains "View all" → FAIL
    #        (actual URL is /home, not /view-all)
    #   new: expected="View all" looks like a label, not a URL → fall through
    #        to text fallback → verify page contains "View all" text → PASS
    # Evidence: V9 RunGuid=a04cccaa Step4 expected="View all"
    #   actual="http://localhost:5173/home?refresh=..." → URL mismatch.
    #   RunGuid=a6cd47cf Step4 expected="All Test Cases"
    #   actual="http://localhost:5173/library" → URL mismatch.
    # Cross-project: any project with "navigates to '<page label>'" verify
    # steps is affected — the label is never a URL fragment. Not specific
    # to testing_coworker.
    _url_nav_keywords = (
        "url is", "url should", "url contains", "url equals",
        "url matches", "address bar", "地址栏", "路由为", "路由是",
        "navigates to", "navigated to", "redirected to", "jumps to",
        "跳转到", "重定向到", "导航到",
    )
    if any(k in exp_l for k in _url_nav_keywords):
        _url_expected = _extract_quoted(exp) or value or ""
        # L13-UrlLabelFallback: Check if _url_expected looks like a URL
        # fragment. URL fragments contain '/', start with 'http', or look
        # like domains (e.g. "example.com"). Pure labels like "View all"
        # or "All Test Cases" are NOT URL fragments and would always fail
        # URL contains check.
        _looks_like_url = bool(_url_expected) and (
            "/" in _url_expected
            or _url_expected.lower().startswith(("http://", "https://", "//"))
            or re.match(r"^[a-z0-9-]+\.[a-z]{2,}", _url_expected.lower()) is not None
        )
        if _looks_like_url:
            return {
                "type": "url",
                "property": "url",
                "operator": _infer_operator(exp_l, "contains"),
                "expected": _url_expected,
            }
        # L13-UrlLabelFallback: expected value is a label, not a URL
        # fragment. Fall through to the text fallback at the end of this
        # function — it will verify the page contains the label text,
        # which is the correct semantic for "navigates to '<page>'".
    if any(k in exp_l for k in ("page title", "browser title", "tab title", "页面标题", "浏览器标题", "document title")):
        return {
            "type": "title",
            "property": "title",
            "operator": _infer_operator(exp_l, "contains"),
            "expected": _extract_quoted(exp) or value or label or "",
        }

    # ── Form / field validation error message ──
    # NOTE: Must come BEFORE the required-field check — error messages often
    # contain "is required" (e.g. 'Form error: "Email is required"'), and we
    # want them classified as form_error, not as a required-attribute check.
    # P-Fix: also detect browser native validation messages ("please fill out this field",
    # "please enter an email address") and "prompt pops up" patterns as form_error
    if any(k in exp_l for k in (
        "error message", "validation error", "field error", "form error",
        "error tip", "error hint", "校验提示", "校验错误", "错误提示", "错误信息",
        "shows error", "display error", "提示错误",
        "please fill out", "please enter", "prompt pops up", "pops up:",
        "fill out this field", "enter an email",
    )):
        _ctx = "form" if any(k in exp_l for k in ("form error", "表单")) else "field"
        return {
            "type": "form_error" if _ctx == "form" else "field_error",
            "property": "textContent",
            "operator": _infer_operator(exp_l, "contains"),
            "expected": _extract_quoted(exp) or value or "",
        }

    # ── Required field (red asterisk / aria-required / required attr) ──
    # Matches: "is required", "be required", "should not be required",
    # "not required", "mandatory", "marked as required", Chinese 必填 variants.
    if any(k in exp_l for k in (
        "required field", "is required", "be required", "not required",
        "marked as required", "marked required", "required (*)",
        "mandatory", "必填", "必填项", "必须填写", "标记为必填",
    )) or re.search(r"\b(should|is|be|marked)\b.*\brequired\b", exp_l):
        return {
            "type": "required",
            "property": "required",
            "operator": "equals",
            "expected": not negative,
        }

    # ── Readonly / read-only state ──
    if any(k in exp_l for k in ("read-only", "readonly", "只读", "不可编辑", "cannot be edited", "not editable")):
        return {
            "type": "readonly",
            "property": "readOnly",
            "operator": "equals",
            "expected": not negative,
        }

    # ── Tooltip / hover tip text (hover trigger + tooltip text match) ──
    # Matches: "tooltip displays", "hover tip shows", "悬浮提示显示", "鼠标提示"
    # P-BatchSwitch: 排除 "all switches in the tooltip" 场景（应走 all_checked 批量开关验证）
    if any(k in exp_l for k in (
        "tooltip", "hover tip", "hover text", "hover message",
        "悬浮提示", "鼠标提示", "提示框显示", "气泡提示", "悬停提示",
    )) and not any(k in exp_l for k in (
        "all switches", "all toggles", "all checkboxes",
        "every switch", "every toggle", "each switch",
        "所有开关", "所有滑块", "所有复选框",
        "每个开关", "每个滑块", "全部开关", "全部滑块",
    )):
        return {
            "type": "tooltip",
            "property": "tooltip",
            "operator": _infer_operator(exp_l, "contains"),
            "expected": _extract_quoted(exp) or value or "",
        }

    # ── Download event (file download triggered by click) ──
    # Matches: "download starts", "file is downloaded", "下载文件", "触发下载"
    if any(k in exp_l for k in (
        "download", "file download", "starts downloading", "下载", "触发下载", "下载文件",
    )):
        return {
            "type": "download",
            "property": "download",
            "operator": "equals",
            "expected": not negative,
        }

    # ── Pre-filled / pre-populated field value ──
    # "Verify the adjustor name field is pre-filled with the current name"
    # → value assertion, expected="" (non-empty check), operator=contains
    # P-Fix-CJKKeywords: 中英文双语 — 预填/预填入/预填充/预先填写
    if any(k in exp_l for k in ("pre-filled", "pre filled", "pre-populated", "pre populated", "prefilled", "prepopulated", "预填", "预填入", "预填充", "预先填写")):
        return {
            "type": "value",
            "property": "value",
            "operator": "contains",
            "expected": "",
        }

    # ── Generic DOM attribute / property assertion ──
    if tt == "attribute" or any(k in exp_l for k in ("attribute", "属性为", "property is", "属性是")):
        _attr_name = _extract_quoted(exp) or value or "value"
        return {
            "type": "attribute",
            "property": _attr_name,
            "operator": _infer_operator(exp_l, "equals"),
            "expected": value or _extract_all_quoted(exp)[-1] if _extract_all_quoted(exp) else "",
        }

    # ── Modal / dialog appears / is visible ──
    # "a confirmation dialog appears" → visible assertion with modal context
    if _is_dialog_context(exp_l) and _is_present_check(exp_l):
        return {
            "type": "visible",
            "property": "visible",
            "operator": "equals",
            "expected": not negative,
            "context": "modal",
        }

    # ── Modal / dialog text ──
    if _is_dialog_context(exp_l) and any(k in exp_l for k in (
        "text", "message", "content", "displays", "shows", "文案", "内容", "提示",
    )):
        return {
            "type": "modal_text",
            "property": "textContent",
            "operator": _infer_operator(exp_l, "contains"),
            "expected": _extract_quoted(exp) or value or "",
        }

    # ── Toast / notification message ──
    # Include "pop up message" / "pop-up message" (step wording often has a space/hyphen)
    if any(k in exp_l for k in (
        "toast", "notification", "snackbar", "popup message", "pop up message",
        "pop-up message", "notice", "提示信息", "通知", "弹出提示", "消息提示",
    )):
        return {
            "type": "toast",
            "property": "textContent",
            "operator": _infer_operator(exp_l, "contains"),
            "expected": _extract_quoted(exp) or value or "",
        }

    # ── Generic element count (non-table) ──
    if re.search(r"\bcount\b", exp_l) and not _is_multiple_entries_check(exp_l) and "table" not in exp_l:
        _m = re.search(r"\b(\d+)\b", exp)
        # P-VarMemory: note 步骤无具体数字 → operator=gte, expected=0（始终通过，捕获实际值）
        if _is_note_step and not _m:
            return {
                "type": "count",
                "property": "count",
                "operator": "gte",
                "expected": 0,
            }
        return {
            "type": "count",
            "property": "count",
            "operator": _infer_operator(exp_l, "equals"),
            "expected": int(_m.group(1)) if _m else 0,
        }

    # Compare two badge/status colors (e.g. Active vs Inactive visually distinct)
    if any(k in exp_l for k in ("visually distinct", "different color", "distinct from each other", "颜色不同", "视觉区分")):
        return {
            "type": "color_distinct",
            "property": "color",
            "operator": "distinct",
            "expected": _infer_distinct_badge_labels(exp, exp_l),
        }

    # ── Highlighted state (background color distinct from sibling rows/cells) ──
    # Matches: "highlighted", "高亮显示", "被高亮", "突出显示"
    # NOTE: This is a real assertion type — verifies target's background color
    # is distinct from its sibling rows/cells (relative comparison).
    # Distinct from the debug-only _highlight_element overlay used for screenshots.
    if any(k in exp_l for k in (
        "highlighted", "高亮显示", "高亮", "被高亮", "突出显示", "is highlighted", "are highlighted",
        "没有highlighted", "未高亮", "不高亮",
    )):
        return {
            "type": "highlighted",
            "property": "backgroundColor",
            "operator": "distinct",
            "expected": not negative,
        }

    # Color / background — names, hex, rgb/rgba, hsl, (green color), badge status colors
    color_val = _extract_color_from_expectation(exp)
    if color_val or _is_color_verification(exp, exp_l):
        use_bg = (
            _is_badge_or_status_context(exp_l)
            or any(k in exp_l for k in ("background", "背景", "bgcolor", "background-color"))
        )
        if not color_val:
            color_val = _extract_quoted(exp) or "red"
        operator = "color_match_all" if _implies_all_matching_badges(exp_l) else "color_match"
        return {
            "type": "background_color" if use_bg else "color",
            "property": "backgroundColor" if use_bg else "color",
            "operator": operator,
            "expected": color_val,
        }

    # P-BatchSwitch: 批量验证容器内所有开关/复选框状态。
    # 必须在单个 checkbox/switch 分支之前，否则 "all switches" 会被 "开关" 关键词截获走单元素断言。
    # 识别："all switches ... open/checked" / "所有开关...打开/勾选" / "every switch" 等。
    if any(k in exp_l for k in (
        "all switches", "all toggles", "all checkboxes",
        "every switch", "every toggle", "each switch",
        "所有开关", "所有滑块", "所有复选框",
        "每个开关", "每个滑块", "全部开关", "全部滑块",
    )):
        _batch_want_checked = not negative
        if any(k in exp_l for k in ("unchecked", "not checked", "closed", "未选中", "未勾选", "关闭状态", "都是关闭")):
            _batch_want_checked = False
        elif any(k in exp_l for k in ("checked", "open", "选中", "勾选", "打开状态", "默认打开", "都是打开", "都是开启")):
            _batch_want_checked = True
        return {
            "type": "all_checked" if _batch_want_checked else "all_unchecked",
            "property": "checked",
            "operator": "all",
            "expected": _batch_want_checked,
        }

    # Checkbox / switch / radio
    if tt in ("checkbox", "radio", "switch", "card") or any(
        k in exp_l for k in ("checkbox", "checked", "unchecked", "勾选", "选中", "未选中", "开关")
    ):
        expected_checked = not negative
        if any(k in exp_l for k in ("unchecked", "not checked", "未选中", "未勾选")):
            expected_checked = False
        elif any(k in exp_l for k in ("checked", "选中", "勾选")):
            expected_checked = True
        return {
            "type": "checked" if expected_checked else "unchecked",
            "property": "checked",
            "operator": "equals",
            "expected": expected_checked,
        }

    # Table — columns list (must be before generic "column" substring match)
    if re.search(r"\bcolumns?\b", exp_l) and (
        "displays columns" in exp_l or "display columns" in exp_l or "columns:" in exp_l or "列" in exp_l
    ):
        quotes = _extract_all_quoted(exp)
        if quotes:
            return {
                "type": "table_header",
                "property": "textContent",
                "operator": "contains_all",
                "expected": ", ".join(quotes),
            }

    if _is_multiple_entries_check(exp_l):
        min_rows = 2 if re.search(r"\bmultiple\b", exp_l) else 1
        return {
            "type": "row_count",
            "property": "count",
            "operator": "gte",
            "expected": min_rows,
        }

    # "table filters to show entries matching criteria" → row_filter_match
    # Verifies that every visible row in the table matches the previously
    # entered search term / filter section. Highlights all matching rows.
    # Without this, such expectations fall through to text assertion with the
    # entire sentence as expected text — no element matches, no highlight appears.
    if _is_filtered_results_check(exp_l):
        _tokens = _extract_filter_tokens(exp, exp_l)
        _scope = _infer_filter_scope(exp_l)
        return {
            "type": "row_filter_match",
            "property": "textContent",
            "operator": "contains_all" if _scope == "search_and_filter" else "contains_any",
            "expected": _tokens if _tokens else [],
            "filter_scope": _scope,
        }

    # P-Fix: "rows not matching X are not present" → row_filter_match
    # If non-matching rows are absent, all visible rows must match X.
    # Without this, it falls through to visibility negation which checks text on page.
    # P-Fix-CJKKeywords: 中英文双语 — 不匹配/不存在/不可见/不显示
    if ("not matching" in exp_l or "不匹配" in exp_l) and ("not present" in exp_l or "not visible" in exp_l or "not displayed" in exp_l or "不存在" in exp_l or "不可见" in exp_l or "不显示" in exp_l):
        _tokens = _extract_filter_tokens(exp, exp_l)
        if not _tokens:
            _tokens = [q for q in _extract_all_quoted(exp) if q.strip()]
        return {
            "type": "row_filter_match",
            "property": "textContent",
            "operator": "contains_all",
            "expected": _tokens if _tokens else [],
            "filter_scope": "search",
        }

    # P-Fix: "all rows are displayed again" / "all rows are displayed" → row_count
    # After clearing a filter, verifying all rows are shown is a row count check, not visibility.
    # P-Fix: also match "items", "entries", "records" (not just "rows")
    # P-Fix-CJKKeywords: 中英文双语 — 所有/行/项/条目/记录/显示/可见/列出/重新
    if ("all" in exp_l and ("rows" in exp_l or "items" in exp_l or "entries" in exp_l or "records" in exp_l or "adjustors" in exp_l) and ("displayed" in exp_l or "shown" in exp_l or "visible" in exp_l or "listed" in exp_l or "again" in exp_l)) or "all rows are displayed again" in exp_l or "all items are displayed again" in exp_l or "all entries are displayed again" in exp_l or ("所有" in exp_l and ("行" in exp_l or "项" in exp_l or "条目" in exp_l or "记录" in exp_l) and ("显示" in exp_l or "可见" in exp_l or "列出" in exp_l or "重新" in exp_l or "再次" in exp_l)):
        return {
            "type": "row_count",
            "property": "count",
            "operator": "gte",
            "expected": 1,
        }

    # P-Fix: "dialog is closed and a success message" → toast assertion
    # Compound assertion: dialog close is implicit, success message is the toast.
    # P-Fix-CJKKeywords: 中英文双语 — 关闭/成功/消息/通知/提示
    if ("closed" in exp_l or "关闭" in exp_l) and ("success" in exp_l or "message" in exp_l or "notification" in exp_l or "toast" in exp_l or "成功" in exp_l or "消息" in exp_l or "通知" in exp_l or "提示" in exp_l):
        return {
            "type": "toast",
            "property": "textContent",
            "operator": "contains",
            "expected": _extract_quoted(exp) or "",
        }

    # ── Sort order verification ──
    # "sorted by Service in ascending order (A to Z)" → sort_order assertion
    # Verifies that a table column's data is sorted, not that "ascending" text exists on page.
    # P-Fix: also detect "subsequent entries have earlier timestamps" / "most recent first" patterns
    _sort_keywords = (
        "sorted", "sort order", "in ascending", "in descending",
        "a to z", "z to a", "升序", "降序", "排序",
    )
    _chronological_desc_kws = (
        "subsequent entries", "most recent", "earlier timestamp", "earlier date",
        "chronological", "newest first", "latest first", "most recent first",
        "最近", "最新", "时间倒序", "时间降序",
    )
    if any(k in exp_l for k in _sort_keywords) or any(k in exp_l for k in _chronological_desc_kws):
        _sort_col = _extract_quoted(exp) or ""
        if not _sort_col:
            # P-Fix: negative lookahead (?!in\b) prevents capturing "in" as part of column name
            _m = re.search(r"\bby\s+(\w+(?:\s+(?!in\b|order\b)\w+)*)\s+(?:in\s+)?(?:ascending|descending)", exp_l)
            if _m:
                _sort_col = _m.group(1).strip()
        # P-Fix: detect column from "Date & Time" / "timestamp" context
        # P-Fix-CJKKeywords: 中英文双语 — 时间戳/日期时间
        if not _sort_col and any(k in exp_l for k in ("timestamp", "date & time", "date and time", "date/time", "时间戳", "日期时间")):
            _sort_col = "Date & Time"
        _is_desc = any(k in exp_l for k in ("descending", "z to a", "降序")) or any(k in exp_l for k in _chronological_desc_kws)
        return {
            "type": "sort_order",
            "property": "sort_order",
            "operator": "equals",
            "expected": "descending" if _is_desc else "ascending",
            "column": _sort_col,
        }

    # Dropdown / select — presence (before selected-value check)
    if re.search(r"\bdropdown\b", exp_l) and _is_present_check(exp_l):
        return {
            "type": "visible",
            "property": "visible",
            "operator": "equals",
            "expected": True,
        }

    # Table cell (specific row/column) — before generic column-only rules
    if tt == "cell" or (
        ("列" in exp_l or (re.search(r"\bcolumn\b", exp_l) and not re.search(r"\bcolumns\b", exp_l)))
        and _is_table_row_reference(exp_l)
    ):
        expected = value or _extract_quoted(exp) or ""
        return {
            "type": "table_cell",
            "property": "textContent",
            "operator": _infer_operator(exp_l, "equals"),
            "expected": expected,
        }

    if tt == "column" or (re.search(r"\bcolumn\b", exp_l) and not re.search(r"\bcolumns\b", exp_l)) or "列" in exp_l:
        expected = value or _extract_quoted(exp) or ""
        if "," in expected or "，" in expected:
            return {
                "type": "table_cell",
                "property": "column_text",
                "operator": "contains_all",
                "expected": expected,
            }

    if "header" in exp_l or "列头" in exp_l or re.search(r"\bcolumns\b", exp_l):
        quotes = _extract_all_quoted(exp)
        expected = ", ".join(quotes) if quotes else (value or _extract_quoted(exp) or "")
        if expected:
            return {
                "type": "table_header",
                "property": "textContent",
                "operator": "contains_all",
                "expected": expected,
            }

    # P-Fix-RowTargetRouting: target_type="row" + concrete value → row_filter_match.
    # A "row" target with a specific value (e.g., "verify the row contains
    # 'AutoTest-2026'") means at least one table row should contain that value.
    # Without this routing, \brows?\b below matches the word "row" in the
    # expectation and extracts digits from the VALUE as the row count →
    # "Row count mismatch" at runtime.
    # Evidence: A3 Text-mismatch failure — target.type="row", expectation
    # references a record id → row_count expected=<record-id digits>,
    # actual rows=21 → mismatch. Correct routing is row_filter_match.
    if tt == "row":
        _row_val = value or _extract_quoted(exp) or ""
        if _row_val:
            return {
                "type": "row_filter_match",
                "property": "textContent",
                "operator": "contains_any",
                "expected": [_row_val],
                "filter_scope": "any",
            }

    # P-Fix: skip row_count for visibility/presence/filter expectations — let them reach visible/hidden/row_filter_match branches
    _row_count_visibility_kws = (
        "displayed", "visible", "invisible", "shown", "present", "appear",
        "only matching", "only the", "are displayed", "is invisible", "is visible",
        "显示", "可见", "不可见", "存在",
    )
    if ("row count" in exp_l or re.search(r"\brows?\b", exp_l) or "行数" in exp_l) and not any(
        k in exp_l for k in _row_count_visibility_kws
    ):
        m = re.search(r"\b(\d+)\b", exp)
        # P-Fix: no digit found → use gte with 1 (at least one row expected) instead of equals 0
        if not m:
            return {
                "type": "row_count",
                "property": "count",
                "operator": "gte",
                "expected": 1,
            }
        return {
            "type": "row_count",
            "property": "count",
            "operator": _infer_operator(exp_l, "equals"),
            "expected": int(m.group(1)),
        }

    if any(k in exp_l for k in ("no data", "empty", "无数据", "empty state", "no rows")):
        return {
            "type": "empty",
            "property": "empty",
            "operator": "equals",
            "expected": True,
        }

    # Placeholder / watermark
    if any(k in exp_l for k in ("placeholder", "watermark", "水印", "hint text", "占位")):
        expected_ph = value or _extract_quoted(exp) or label
        return {
            "type": "placeholder",
            "property": "placeholder",
            "operator": _infer_operator(exp_l, "contains"),
            "expected": expected_ph,
        }

    # Input value
    if tt in ("input", "textarea", "textbox") or any(
        k in exp_l for k in ("value is", "值为", "field value", "input value", "输入框")
    ):
        _inp_expected = value or _extract_quoted(exp) or ""
        # P-Fix-InputPresenceVsValue (2026-09-14): a presence-check sentence on
        # an input ("Verify the 'X' input field is displayed") is an EXISTENCE
        # assertion, not a value comparison. The unconditional value routing
        # below read the (still empty) input value and compared it against the
        # quoted FIELD LABEL. Evidence: dealforce P59 NewDeal Step2 —
        # {"error": "Value mismatch", "operator": "equals",
        #  "expected": "Estimated ACV ($)", "actual": ""} (field not yet
        # filled at that step). The generic visible branch (further below)
        # can't catch it: P-Fix-DisplaysWithQuotes skips visible routing when
        # the sentence contains quoted text — and a field label IS quoted.
        # Escape: no explicit fill value + presence keywords → visible/hidden.
        # Value sentences keep the value routing (they carry a fill value or
        # no presence keyword, e.g. "input value is 'X'").
        if (
            not value
            and _inp_expected
            and _is_present_check(exp_l)
        ):
            negative = _is_negative(exp)
            return {
                "type": "hidden" if negative else "visible",
                "property": "visible",
                "operator": "equals",
                "expected": not negative,
            }
        expected = _inp_expected
        return {
            "type": "value",
            "property": "value",
            "operator": _infer_operator(exp_l, "equals"),
            "expected": expected,
        }

    # Dropdown / select — selected value (not mere presence)
    if tt in ("select", "dropdown", "combobox") or re.search(r"\bdropdown\b", exp_l) or "下拉" in exp_l:
        # P-Fix-DropdownOptionState: "验证 Select Target Language下拉表中zh-CN选项为禁用状态"
        # → expectation contains "选项" so default route is options (lists all options).
        # But "禁用状态/启用" indicates state verification on a SPECIFIC option, not options list.
        # Without this guard, "zh-CN 选项为禁用状态" routes to options assertion (which only
        # lists option texts) and passes without actually verifying disabled state.
        # Evidence: runGuid=c0e80752 Step10 "验证 Select Target Language下拉表中zh-CN选项为禁用状态"
        # → routed to options assertion, verified.options listed all 7 options, status=passed
        # but no element highlighted (options assertion has no _verified_els).
        _dd_has_disabled = any(k in exp_l for k in (
            "disabled", "禁用", "为禁用状态", "是禁用", "不可用",
            "not disabled", "未禁用", "启用", "enabled",
        ))
        if _dd_has_disabled:
            # P-Fix-DropdownOptionState: target_value 优先从 value 字段取，为空时从 expectation
            # 文本中提取（如 "验证 Select Target Language下拉表中zh-CN选项为禁用状态" → "zh-CN"）。
            # Evidence: runGuid=df064927 Step10 value="" 但 expectation 含 "zh-CN选项为禁用状态"。
            _dd_target_value = value or ""
            if not _dd_target_value:
                # 从 expectation 中提取选项值：匹配 "下拉表中XXX选项" 或 "下拉框中XXX选项" 模式
                _dd_m = re.search(r"下拉[表框]中\s*([^\s,，。]+?)\s*选项", exp)
                if _dd_m:
                    _dd_target_value = _dd_m.group(1).strip()
                else:
                    # fallback: 提取引号内容
                    _dd_target_value = _extract_quoted(exp) or ""
            if _dd_target_value:
                _dd_want_disabled = not any(k in exp_l for k in ("启用", "enabled", "not disabled", "未禁用"))
                return {
                    "type": "disabled" if _dd_want_disabled else "enabled",
                    "property": "disabled",
                    "operator": "equals",
                    "expected": _dd_want_disabled,
                    "target_value": _dd_target_value,  # 用于定位具体选项（如 "zh-CN"）
                }
        if "option" in exp_l or "选项" in exp_l:
            return {
                "type": "options",
                "property": "options",
                "operator": "contains_all",
                "expected": value or _extract_quoted(exp) or "",
            }
        # P-Fix-DropdownNegativeOptions: "验证'Select Role'下拉列表中没有"Vendor PM""
        # → 不含 "option"/"选项" 关键词，默认会路由到 selected 断言（检查已选值）。
        # 但步骤意图是验证下拉选项列表中不包含某个值，应路由到 options 断言。
        # 检测条件：dropdown 上下文 + 否定关键词（没有/不含/不包含/not contain/does not contain）
        # Evidence: runGuid=0180b8b5 Step4 "验证'Select Role'下拉列表中没有"Vendor PM""
        # → 默认路由 selected → "No selected value in dropdown" → 误判失败
        # → 应路由 options + not_contains 检查选项列表中不含 "Vendor PM"
        _dd_has_negative = any(k in exp_l for k in (
            "没有", "不含", "不包含", "不存在", "无",
            "not contain", "not include", "does not contain",
            "doesn't contain", "doesn't include",
        ))
        if _dd_has_negative:
            return {
                "type": "options",
                "property": "options",
                "operator": "not_contains",
                "expected": value or _extract_quoted(exp) or "",
            }
        if _is_present_check(exp_l):
            return {
                "type": "visible",
                "property": "visible",
                "operator": "equals",
                "expected": True,
            }
        # P-Fix-SelectedExistence (R6): "已选内容不能被清除/不可删除" 类 verify
        # dropdown 步骤的意图是断言"有选中值"（existence），不是"选中值等于
        # 某文本"。两个触发信号：
        #   1. expectation 含保留类关键词（中文原文透传场景）。
        #   2. derived expected 与 label 同名（C# ResolveVerifyText 归一化把
        #      label 塞进引号 "verify 'Languages' dropdown" 的指纹——引号内容
        #      是定位标签却被误当期望选中值，页面 tags 与 label 比较必然
        #      mismatch）。
        # Evidence: batch 8b1c117c B-family ×3（Edit TB-2/4 Step7）：
        #   TSC action="验证标签Languages组合框内的内容不能被清除" →
        #   C# 归一 expectation="verify 'Languages' dropdown" →
        #   _extract_quoted 提取 "Languages" == label →
        #   页面 tags 空 → "No selected value in dropdown" 误判失败。
        _dd_expected_val = (value or _extract_quoted(exp) or "").strip()
        _dd_expected_is_label = bool(
            (label or "").strip()
            and _dd_expected_val.lower() == str(label).strip().lower()
        )
        _dd_keep_value = _dd_expected_is_label or any(k in exp_l for k in (
            "不能被清除", "不可被清除", "不能被清空", "不可删除", "不能被删除",
            "不会被清除", "cannot be cleared", "cannot be removed",
            "cannot be deleted",
        ))
        if _dd_keep_value:
            return {
                "type": "selected",
                "property": "selected",
                "operator": "contains",
                "expected": "",           # existence — 模板断言 tags 非空
                "existence_only": True,
            }
        return {
            "type": "selected",
            "property": "selected",
            "operator": "contains",
            "expected": value or _extract_quoted(exp) or "",
        }

    # Button / element state
    # P-Fix-CJKKeywords: 中英文双语 — 外层 guard 补充 禁用/启用/按钮，让纯中文 expectation 也能进入此分支
    if tt in ("button", "link") or "disabled" in exp_l or "enabled" in exp_l or "禁用" in exp_l or "启用" in exp_l or "按钮" in exp_l:
        if "disabled" in exp_l or "禁用" in exp_l:
            return {"type": "disabled", "property": "disabled", "operator": "equals", "expected": not negative}
        if "enabled" in exp_l or "启用" in exp_l:
            return {"type": "enabled", "property": "disabled", "operator": "equals", "expected": False}
        if _is_present_check(exp_l):
            _labels = _extract_button_labels_from_expectation(exp)
            return {
                "type": "visible",
                "property": "visible",
                "operator": "any_of" if len(_labels) > 1 else "equals",
                "expected": _labels if len(_labels) > 1 else (_labels[0] if _labels else label),
            }

    # ── Clickable state (cursor:pointer or anchor tag) ──
    # Matches: "clickable", "可点击", "可点", "is clickable", "可点击的"
    # Distinct from disabled (disabled = attr disabled=true; clickable = cursor style).
    if any(k in exp_l for k in (
        "clickable", "可点击", "可点", "is clickable", "are clickable", "可以点击",
        "不可点击", "无法点击", "not clickable", "不可点",
    )):
        _neg_click = any(k in exp_l for k in ("不可点击", "无法点击", "not clickable", "不可点"))
        return {
            "type": "clickable",
            "property": "clickable",
            "operator": "equals",
            "expected": not _neg_click,
        }

    # ── Cursor state (cursor:not-allowed indicates disabled-by-css) ──
    # Matches: "cursor is not-allowed", "鼠标样式为禁止", "光标为不可用"
    if any(k in exp_l for k in (
        "cursor is", "cursor style", "鼠标样式", "光标", "cursor not-allowed",
        "cursor: not-allowed", "禁止图标", "not-allowed",
    )):
        _want_not_allowed = "not-allowed" in exp_l or "禁止" in exp_l or "不可用" in exp_l
        return {
            "type": "cursor",
            "property": "cursor",
            "operator": "equals",
            "expected": "not-allowed" if _want_not_allowed else (value or _extract_quoted(exp) or ""),
        }

    # Button presence in dialog/modal — quoted labels with optional OR
    if _is_present_check(exp_l) and ("button" in exp_l or tt == "button"):
        _labels = _extract_button_labels_from_expectation(exp)
        if _labels:
            return {
                "type": "visible",
                "property": "visible",
                "operator": "any_of" if len(_labels) > 1 else "equals",
                "expected": _labels if len(_labels) > 1 else _labels[0],
            }

    # P-Fix: dialog open/close state — "dialog does NOT close" → visible, "dialog closes" → hidden
    # P-Fix-CJKKeywords: 中英文双语 — 不关闭/保持打开/仍然可见/对话框关闭/弹窗关闭/对话框消失
    if any(k in exp_l for k in ("does not close", "doesn't close", "not close", "remains open", "stays open", "still open", "still visible", "dialog closes", "dialog is closed", "dialog disappears", "不关闭", "保持打开", "仍然可见", "仍然显示", "对话框关闭", "弹窗关闭", "对话框消失", "弹窗消失")):
        _should_be_visible = any(k in exp_l for k in ("does not close", "doesn't close", "not close", "remains open", "stays open", "still open", "still visible", "不关闭", "保持打开", "仍然可见", "仍然显示"))
        return {
            "type": "visible" if _should_be_visible else "hidden",
            "property": "visible",
            "operator": "equals",
            "expected": _should_be_visible,
            "context": "modal",
        }

    # Visibility (default for many verify steps)
    # P-Fix-DisplaysWithQuotes: "验证页面显示'XXX'" / "Verify page displays 'XXX'"
    # 中"显示"/"displays"关键词会误判为 visible 断言，但实际是验证文本内容。
    # 修复：当步骤描述中有引号包裹的文本时，跳过 visible 断言，让后续 text 断言处理。
    # Evidence: runGuid=3b7eb91c Step8 "验证页面显示'Term, TM, Edited, Lock, QA...'"
    #           被误判为 visible → Visibility mismatch failed。
    _has_quoted_text = bool(_extract_quoted(exp))
    if (_is_present_check(exp_l) or any(k in exp_l for k in ("visible", "displayed", "shown", "可见", "显示", "存在"))) and not _has_quoted_text:
        return {
            "type": "hidden" if negative else "visible",
            "property": "visible",
            "operator": "equals",
            "expected": not negative,
        }

    # Default: text content
    expected_text = value or label or _extract_quoted(exp) or ""
    if not expected_text and exp:
        # P-Fix20: When the step description has no value/label/quotes, it's a pure
        # intent description (e.g., "Verify the existence of the newly updated data"),
        # NOT page text. Converting it to a text-contains assertion would search the
        # page for the intent sentence, which always fails.
        # Fix: return a visible/exist assertion instead of text-contains.
        if negative:
            return {
                "type": "hidden",
                "property": "visible",
                "operator": "equals",
                "expected": True,
            }
        return {
            "type": "visible",
            "property": "visible",
            "operator": "equals",
            "expected": True,
        }

    return {
        "type": "text",
        "property": "textContent",
        "operator": _infer_operator(exp_l, "not_contains" if negative else "contains"),
        "expected": expected_text,
    }


def _merge_verify_text(raw: Dict[str, Any], expectation: str = "") -> str:
    """Merge Edit View action + expectation; action column often holds full verify sentence."""
    action = _norm(raw.get("step_action") or "")
    if not action:
        act = _norm(raw.get("action") or "")
        if act and act.lower() != "verify":
            action = act
    exp = _norm(expectation or raw.get("expectation") or "")
    if not action:
        return exp
    if not exp:
        return action
    if action.lower() == exp.lower():
        return action
    # P-Guard-GenericNoun (2026-09-06): resolution order — when the intent hint
    # carries NO target identity (no label/value at any level), any noun the
    # verify engine could act on can only come from free text. Prefer parsing
    # the EXPECTATION text over the ACTION text in that case (the expectation
    # is the canonical verify sentence). Exception: when the action text
    # contains a quoted string (e.g. 'Opportunity Name *'), the quote is a
    # concrete-target signal — keep the legacy action-first behavior so
    # quoted-label extraction (thousands of existing cases depend on it) is
    # unaffected. If the expectation ALSO yields only a generic placeholder
    # noun, the runtime guard in verify_runtime.py.tpl (text branch,
    # P-Guard-GenericNounSearchText) degrades the step to a page-state
    # soft-pass instead of a false ELEMENT_NOT_FOUND.
    _pgg_target = raw.get("target") or {}
    _pgg_has_target = bool(
        raw.get("label") or _pgg_target.get("label")
        or raw.get("value") or _pgg_target.get("value")
    )
    if not _pgg_has_target and not _extract_quoted(action):
        return exp
    if exp.lower() in action.lower():
        return action
    if action.lower() in exp.lower():
        return exp
    action_is_verify = bool(re.match(
        r"^(verify|check|validate|assert|confirm|should|expect|ensure|验证|检查|确认)\b",
        action, re.IGNORECASE,
    ))
    exp_is_verify = bool(re.search(
        r"\b(verify|check|validate|assert|confirm|should|expect|ensure|验证|检查|确认)\b",
        exp, re.IGNORECASE,
    ))
    if action_is_verify and not exp_is_verify:
        return action
    if exp_is_verify and not action_is_verify:
        return exp
    return f"{action} {exp}".strip()


def normalize_verify_intent(raw: Dict[str, Any], expectation: str = "") -> Dict[str, Any]:
    """Normalize StructuredIntent or VerifyIntent dict to universal schema."""
    if not isinstance(raw, dict):
        raise ValueError("intent must be a dict")

    target = raw.get("target") or {}
    sem = target.get("semantic_locator") or {}
    if not sem and raw.get("context"):
        sem = {"context": raw.get("context")}

    # P-Fix-ContainerAnchorPassthrough: container_anchor may live at the top
    # level of a flattened IntentHint (e.g., {"context":"table","action":"verify",
    # "container_anchor":{"heading":"Service Details"}}) OR inside
    # target.semantic_locator.container_anchor (nested form). Extract from
    # both so _locate_table in verify_runtime.py.tpl can disambiguate multi-table
    # pages (e.g., centrifuge has Adjustors + Service Details tables).
    # Evidence: runGuid=16360203 Step7 — intent_hint had container_anchor.heading
    # ="Service Details" but normalize_verify_intent dropped it, causing
    # _locate_table to return the first table (Adjustors, 11 rows).
    _container_anchor = (
        target.get("container_anchor")
        or sem.get("container_anchor")
        or raw.get("container_anchor")
        or {}
    )
    # P-Fix-AnchorStrNull (R6): C# IntentHintParser serializes a JSON-null
    # container_anchor to the literal TEXT "null" (JValue(null).ToString(
    # Formatting.None) → "null"), and VerifyIntentBuilder's JObject.Parse("null")
    # throws → catch stores the raw string → the intent carries
    # container_anchor="null" (a bare string). verify_runtime.py.tpl then does
    # _container_anchor.get("heading") on the string → AttributeError:
    # 'str' object has no attribute 'get'.
    # Evidence: runGuid=d70243e3 Step5 ([TMS] Search style guide-4, batch
    # 8b1c117c case 1023355131489427461) — DebugInfoEntity Id=1023496913497890818
    # MCP Tool Args show semantic_locator.container_anchor="null".
    # A bare string is never a valid anchor shape (recorder/EAD always emit the
    # object form {heading, container_type, first_column}) → drop it.
    if isinstance(_container_anchor, str):
        _container_anchor = None
    # P-Fix-AnchorCase: container_anchor sub-fields may be PascalCase
    # (Heading/Container_type) when sourced from TestCaseEntity (Run Standard
    # mode). Normalize to camelCase so verify_runtime.py.tpl can read
    # _container_anchor.get("heading") without checking both cases.
    # Evidence: runGuid=68853db4 Step7 — C# IntentHintParser forwarded
    # container_anchor={"Heading":"Service Details","Container_type":"container"}
    # but verify_runtime read .get("heading") → empty → _locate_table
    # fell back to first table (Adjustors, 11 rows) instead of Service Details.
    if _container_anchor and isinstance(_container_anchor, dict):
        _ca = _container_anchor
        _container_anchor = {
            k.lower(): v for k, v in _ca.items()
        }

    label = _norm(sem.get("label") or raw.get("label") or target.get("label"))
    value = _norm(target.get("value") or raw.get("value") or sem.get("text"))
    target_type = _lower(target.get("type") or raw.get("target_type") or "")
    context = _lower(sem.get("context") or raw.get("context") or "page")
    column = _norm(sem.get("column") or raw.get("column") or target.get("column"))
    row = _norm(sem.get("row") or raw.get("row") or target.get("row") or "first")

    # P-StateChanged: cross-step element state reference.
    # ref_step (int) references a prior step whose snapshot (captured before/after
    # that step's action) is used in place of re-locating the element by label/text.
    # The verify executor reads StepVariables[step_N_snapshot] = {before: {...}, after: {...}}
    # and compares before[attr] != after[attr] (see assertion.attribute below).
    # None/absent = traditional label-based location.
    ref_step = target.get("ref_step")
    if ref_step is not None:
        try:
            ref_step = int(ref_step)
        except (TypeError, ValueError):
            ref_step = None

    merged_verify_text = _merge_verify_text(raw, expectation)

    # Schema: table column names belong in semantic_locator.column (VerifyEngine ignores label for cells).
    _is_table_ctx = (
        context == "table"
        or target_type in ("cell", "column")
        or "table" in merged_verify_text.lower()
        or "表格" in merged_verify_text
    )
    if _is_table_ctx:
        if context != "table":
            context = "table"
            sem["context"] = "table"
        if not column and label:
            column = label
        if not column:
            column = _extract_table_column_from_expectation(merged_verify_text) or ""
        if not row and _is_table_row_reference(merged_verify_text.lower()):
            row = "first"
        if target_type in ("cell", "column") and column and label and _norm(label).lower() == column.lower():
            label = ""

    # P-VarMemory: note 步骤检测 — 即使 C# 通过 intentHint 预设了 assertion（如 type=text），
    # note 步骤也必须重新推断，因为 _infer_assertion_from_expectation 中的 note 前缀剥离逻辑
    # 会将 "Note the current total log count" → count 断言(operator=gte, expected=0)，
    # 确保步骤始终通过并捕获 captured_value 供后续步骤引用。
    _note_prefixes_norm = (
        "note ", "remember ", "record ", "extract ", "capture ", "memorize ",
        "note that ", "remember that ",
        "记录", "记住", "留意", "提取", "捕获",
    )
    _exp_lower_norm = (merged_verify_text or "").lower().strip()
    _is_note_step_norm = any(_exp_lower_norm.startswith(_p) for _p in _note_prefixes_norm)

    assertion = raw.get("assertion") or {}
    # P-StateChanged: read attribute from the ORIGINAL LLM-emitted assertion
    # before any post-processing reassigns the `assertion` variable. Allowed
    # values: checked|value|text|color|visible. Used by state_changed assertions
    # to select which snapshot attribute to compare before vs after.
    _state_attribute = assertion.get("attribute") if isinstance(assertion, dict) else None
    if not assertion or _is_note_step_norm:
        # note 步骤：忽略预设 assertion 和 verify_type，强制走推断（含前缀剥离）
        verify_type = "" if _is_note_step_norm else _lower(
            target.get("verify_type")
            or target.get("check_type")
            or raw.get("verify_type")
            or raw.get("check_type")
            or ""
        )
        exp_text = merged_verify_text
        if verify_type:
            assertion = {"type": verify_type, "expected": value or label}
        else:
            # P-Fix-HintNegativeExpected (2026-09-23): intent_hint carries the
            # negation as a STRUCTURED signal ("expected": false) while the
            # expectation text is empty. _infer_assertion_from_expectation
            # only sees the (empty) expectation text, so the dropdown branch
            # finds no negative keyword and defaults to the `selected` route
            # → "No selected value in dropdown" false failure.
            # Evidence: flow_tms batch-1 triage (triage_ledger_20260923.md F2)
            # — Disable Vendor-2/-3 step "验证在'Vendor'下拉表中不包含'VendorA'"
            # with intent_hint {target_type: dropdown, value: VendorA,
            # expected: false} and expectation="" → misrouted to selected.
            # Route to options/not_contains directly from the hint signal.
            # Disabled/enabled phrasing stays with _infer (its dropdown branch
            # owns the 禁用/启用 route; a negative-options hint must not
            # preempt a disabled-option assertion).
            _hint_expected = raw.get("expected")
            _hint_exp_l = (exp_text or "").lower()
            _hint_disabled_intent = any(
                k in _hint_exp_l for k in ("禁用", "启用", "disabled", "enabled")
            )
            _hint_tt = _lower(target_type or raw.get("target_type") or "")
            if (
                _hint_expected is False
                and not _hint_disabled_intent
                and _hint_tt in ("dropdown", "select", "combobox")
                and value
            ):
                assertion = {
                    "type": "options",
                    "property": "options",
                    "operator": "not_contains",
                    "expected": value,
                }
            else:
                assertion = _infer_assertion_from_expectation(exp_text, target_type, label, value)

    # P5-IntentInfer: When assertion.type is missing, infer from operator /
    # target_type BEFORE defaulting to "text". This is the root-cause fix for
    # V9 failures where LLM emits assertion {operator: "visible", expected: true}
    # with target_type="toast" but WITHOUT assertion.type. Without inference,
    # assertion_type defaults to "text" and the slicer in verify_executor.py
    # only keeps the "text" branch — stripping the visible/toast branch that
    # P1-VerifyBooleanExpected added to verify_runtime.py.tpl. So the P1 fix
    # never fires at runtime.
    # Fix: infer here at normalize time so downstream (slicer + template) both
    # see the correct type. P1's runtime fallback remains as a 2nd defense.
    # P8-Extend (TableOperators): also handle table-related operators like
    # row_count/row_filter_match/sort_order that LLMs emit without an explicit
    # assertion.type. Without this, operator=row_count falls through to "text"
    # branch → FILTER_MISMATCH failure (row_count verify misrouted to text).
    # Evidence: V9 runGuid=828651ff Step11 verify table has >=1 row emitted
    # {operator: "row_count", expected: "gte_1"} without assertion.type →
    # P5 inferred "text" → slicer kept text branch → row_count branch stripped
    # → "Filter mismatch: 20 of 20 rows do not match" (text branch checking
    # every row contains "gte_1" string). After P8, operator=row_count
    # infers assertion.type="row_count" → row_count branch preserved.
    _p5_raw_type = _lower(assertion.get("type") or "")
    if not _p5_raw_type:
        _p5_op = _lower(assertion.get("operator") or "")
        _p5_tt = _lower(target_type or raw.get("target_type") or "")
        if _p5_op in ("visible", "hidden", "disappears", "appears", "invalid"):
            _p5_raw_type = "visible"
        elif _p5_tt in ("toast", "notification"):
            _p5_raw_type = _p5_tt
        elif _p5_op in _SUPPORTED_ASSERTION_TYPES:
            # P8: operator itself is a valid assertion_type (e.g. row_count,
            # row_filter_match, sort_order, table_cell, count, url, title).
            # Use it directly — the LLM emitted the assertion type as the
            # operator field instead of the type field.
            _p5_raw_type = _p5_op
        else:
            _p5_raw_type = "text"
        assertion["type"] = _p5_raw_type
    assertion_type = _p5_raw_type

    # P-Fix-DropdownNegativeVisibility: Post-hoc correction for LLM mis-routing
    # "验证在'Vendor'下拉列表中不存在'VendorA'" to visible/hidden assertion.
    # The LLM sees "不存在" (not exist) and routes to visible(assertion with
    # expected_visible=false), checking if the Vendor ELEMENT is invisible.
    # But the step intent is to verify VendorA is NOT in the dropdown OPTIONS.
    # Fix: when assertion is visible/hidden + dropdown context + negative keyword,
    # override to options + not_contains.
    # Evidence: runGuid=02f64396 Step3 "验证在'Vendor'下拉列表中不存在'VendorA'"
    # → LLM emitted assertion.type=visible, expected_visible=false
    # → verify_runtime checked Vendor element visibility → "Visibility mismatch"
    # → should be options + not_contains checking VendorA not in dropdown options
    if assertion_type in ("visible", "hidden"):
        _pdnv_exp_text = merged_verify_text or expectation or ""
        _pdnv_exp_l = _pdnv_exp_text.lower()
        _pdnv_has_dropdown = any(k in _pdnv_exp_l for k in (
            "下拉", "dropdown", "select", "combobox", "下拉列表", "下拉框",
        ))
        _pdnv_has_negative = any(k in _pdnv_exp_l for k in (
            "没有", "不含", "不包含", "不存在", "无",
            "not contain", "not include", "does not contain",
            "doesn't contain", "doesn't include",
        ))
        if _pdnv_has_dropdown and _pdnv_has_negative:
            assertion = {
                "type": "options",
                "property": "options",
                "operator": "not_contains",
                "expected": value or _extract_quoted(_pdnv_exp_text) or label or "",
            }
            assertion_type = "options"

    # P-Fix-ClickableNegative: Post-hoc correction for LLM mis-routing
    # "验证'Export'按钮不可点击" to clickable assertion with expected=true.
    # The LLM sees "不可点击" but generates assertion.type=clickable WITHOUT
    # an explicit expected field (or with expected=true). verify_runtime.py.tpl
    # then computes `_expected = _assertion.get("expected", _value or _label)`
    # → fallback to label "Export" → bool("Export")=True → _want_click=True
    # → returns "Element is not clickable" failure when the button is indeed
    # disabled — exactly the expected state.
    # Fix: when assertion is clickable + expectation contains negative clickable
    # keywords, FORCE expected=False so the runtime checks "button is NOT clickable"
    # and passes. This covers both LLM-emitted expected=true and missing-expected
    # fallback-to-label cases.
    # Evidence: runGuid=db8244e3 Step10 "验证'Export'按钮不可点击"
    # → LLM emitted assertion.type=clickable (no expected field)
    # → verify_runtime: _expected=fallback "Export" → _want_click=True
    # → _is_clk=False → "Element is not clickable" → FAIL
    # → should be expected=false → _want_click=False → passes (button is disabled)
    if assertion_type == "clickable":
        _pcn_exp_text = merged_verify_text or expectation or ""
        _pcn_exp_l = _pcn_exp_text.lower()
        _pcn_has_neg_click = any(k in _pcn_exp_l for k in (
            "不可点击", "无法点击", "not clickable", "不可点",
            "不能点击", "无法点", "is not clickable", "are not clickable",
        ))
        if _pcn_has_neg_click:
            logger.info(
                f"[P-Fix-ClickableNegative] flipping expected to False: "
                f"assertion={assertion}, exp_text={_pcn_exp_text[:80]}"
            )
            assertion["expected"] = False
            # P-Fix-ClickableNegative-ShouldExist: 同时强制 raw["expected"]=True，
            # 防止 LLM 在 intent 层级设置的 expected=False 导致 should_exist=False，
            # 进而反转 _want_click (not _want_click → True)。
            # Evidence: runGuid=1ef8d32b Step10 — _expected=False but _should_exist=False
            # → _want_click = not bool(False) = True → "Element is not clickable"
            raw["expected"] = True

    # P-Fix-TableStateRouting: Post-hoc correction for LLM mis-routing table column
    # state verifications to table_header. When LLM sees "验证表格'X'列..." with a
    # state keyword (highlighted/disabled/clickable/sort/tooltip/download/bgcolor),
    # it often picks table_header because:
    #   1. The expectation contains table + column keywords
    #   2. The LLM-visible assertion list previously lacked highlighted/clickable
    # Even after Layer 1 prompt fix, this guard ensures correctness if LLM still
    # mis-routes. Evidence: runGuid=d8cbbe57 Step6/Step7 expectation="未高亮/禁用"
    # but LLM emitted assertion.type=table_header → verified header text instead of
    # cell state. Fix: detect semantic mismatch and override assertion.type.
    # Also handle non-table contexts where LLM mis-routes state verifications.
    _pfsr_exp_text = merged_verify_text or expectation or ""
    _pfsr_exp_l = _pfsr_exp_text.lower()
    if _pfsr_exp_text:
        # Detect state keywords in expectation
        _pfsr_has_highlight = any(k in _pfsr_exp_l for k in (
            "highlighted", "高亮显示", "高亮", "被高亮", "突出显示",
            "未高亮", "不高亮", "is highlighted", "are highlighted",
            "not highlighted",
        ))
        _pfsr_has_disabled = any(k in _pfsr_exp_l for k in (
            "disabled", "禁用", "为禁用状态", "是禁用", "不可用",
            "not disabled", "未禁用", "启用", "enabled",
        ))
        _pfsr_has_clickable = any(k in _pfsr_exp_l for k in (
            "clickable", "可点击", "不可点击", "not clickable",
            "hyperlink", "超链接", "为超链接", "link is active",
        ))
        _pfsr_has_sort = any(k in _pfsr_exp_l for k in (
            "sort", "排序", "降序", "升序", "descending", "ascending",
        ))
        _pfsr_has_tooltip = any(k in _pfsr_exp_l for k in (
            "tooltip", "悬浮提示", "鼠标提示", "提示框显示", "气泡提示", "悬停提示",
        ))
        _pfsr_has_download = any(k in _pfsr_exp_l for k in (
            "download", "下载", "触发下载",
        ))
        _pfsr_has_bgcolor = any(k in _pfsr_exp_l for k in (
            "background color", "background-color", "bgcolor", "背景色", "背景颜色",
        )) or _extract_color_from_expectation(_pfsr_exp_text) is not None
        _pfsr_is_neg = _is_negative(_pfsr_exp_text)

        # Override when LLM picked table_header/table_cell but expectation is about column state.
        # P-Fix-TableCellState: extend coverage to table_cell — LLM may route "验证表格'X'列的超链接启用"
        # to table_cell (textContent equality check, expected="enabled") instead of table_header.
        # Evidence: runGuid=93dbcb26 Step9 "验证'Target Language'列的超链接启用"
        # → LLM routed to table_cell → expected="enabled" vs actual="zh-CN" → Cell text mismatch.
        # Without this fix, P-Fix only catches table_header, missing the table_cell mis-route.
        if assertion_type in ("table_header", "table_cell"):
            if _pfsr_has_highlight and not _pfsr_has_bgcolor:
                _pfsr_want = not _pfsr_is_neg
                assertion = {
                    "type": "highlighted",
                    "property": "backgroundColor",
                    "operator": "distinct",
                    "expected": _pfsr_want,
                }
                assertion_type = "highlighted"
            elif _pfsr_has_disabled:
                _pfsr_want = not _pfsr_is_neg
                # "禁用" = disabled=true; "启用/未禁用" = disabled=false (use enabled)
                if any(k in _pfsr_exp_l for k in ("启用", "enabled", "not disabled", "未禁用")):
                    assertion = {"type": "enabled", "property": "disabled", "operator": "equals", "expected": True}
                    assertion_type = "enabled"
                else:
                    assertion = {"type": "disabled", "property": "disabled", "operator": "equals", "expected": _pfsr_want}
                    assertion_type = "disabled"
            elif _pfsr_has_clickable:
                _pfsr_want = not _pfsr_is_neg
                # Hyperlink disabled → use disabled; hyperlink active → clickable
                if any(k in _pfsr_exp_l for k in ("超链接禁用", "hyperlink is disabled", "link is disabled")):
                    assertion = {"type": "disabled", "property": "disabled", "operator": "equals", "expected": True}
                    assertion_type = "disabled"
                else:
                    assertion = {"type": "clickable", "property": "cursor", "operator": "equals", "expected": _pfsr_want}
                    assertion_type = "clickable"
            elif _pfsr_has_sort:
                _pfsr_op = "lt" if any(k in _pfsr_exp_l for k in ("降序", "descending", "desc")) else "gt"
                assertion = {
                    "type": "sort_order",
                    "property": "textContent",
                    "operator": _pfsr_op,
                    "expected": True,
                }
                assertion_type = "sort_order"
            elif _pfsr_has_tooltip:
                _pfsr_tip_text = _extract_quoted(_pfsr_exp_text) or value or ""
                assertion = {
                    "type": "tooltip",
                    "property": "tooltip",
                    "operator": _infer_operator(_pfsr_exp_l, "contains"),
                    "expected": _pfsr_tip_text,
                }
                assertion_type = "tooltip"
            elif _pfsr_has_download:
                assertion = {
                    "type": "download",
                    "property": "download",
                    "operator": "equals",
                    "expected": not _pfsr_is_neg,
                }
                assertion_type = "download"
            elif _pfsr_has_bgcolor:
                _pfsr_color = _extract_color_from_expectation(_pfsr_exp_text) or _extract_quoted(_pfsr_exp_text) or "red"
                assertion = {
                    "type": "background_color",
                    "property": "backgroundColor",
                    "operator": "color_match",
                    "expected": _pfsr_color,
                }
                assertion_type = "background_color"
            else:
                # P-Fix-TableCellToHeader: 当 LLM 把"验证列表包含'X','Y','Z'列"误路由为
                # table_cell 时，expected 是逗号分隔的列名列表，cell 文本不可能匹配。
                # 检测条件：table_cell + expected 含逗号 + 步骤描述含"列"/"column"/"header"
                # 且无状态关键词（已由上方 elif 排除）。
                # Evidence: runGuid=832ae2c6 Step2 "验证"Resources"页面列表包含'Email Address',
                # 'First Name','Last Name','Role','Supported Languages','Action'列"
                # → LLM 路由 table_cell → 读 Action 列单元格文本 "Remove" → 与 expected 列名列表不匹配
                # → 应路由为 table_header 检查表头是否包含这些列名。
                if assertion_type == "table_cell":
                    _pfsr_exp_tokens = [t.strip() for t in str(_pfsr_exp_text).split(",") if t.strip()]
                    _pfsr_has_column_kw = any(k in _pfsr_exp_l for k in (
                        "列", "column", "header", "表头", "字段",
                    ))
                    # expected 至少有2个逗号分隔的 token，且步骤描述含列关键词
                    if len(_pfsr_exp_tokens) >= 2 and _pfsr_has_column_kw:
                        assertion = {
                            "type": "table_header",
                            "property": "textContent",
                            "operator": "contains_all",
                            "expected": _pfsr_exp_text,
                        }
                        assertion_type = "table_header"
                # P-TableColumnContent: 当 table_header 路由但 expectation 是列内容验证
                # （含"显示文本/列显示/displays text/displays the text"等关键词，无状态关键词）时，
                # 覆盖为 table_cell + row="all" 遍历整列。
                # Evidence: runGuid=66bf348f Step5 "验证表格'Action'列显示文本'Accept'和'Decline'"
                # → LLM 路由 table_header contains_all [Action, Accept, Decline]
                # → Action 是列名在表头，Accept/Decline 是列内容不在表头
                # → 应路由为 table_cell row="all" 遍历 Action 列所有行验证内容。
                # P-Fix-DisplaysTheText: 英文步骤 "displays the text 'Accept' and 'Decline'"
                # 中间多了 "the"，原关键词 "displays text" 不匹配。增加 "displays the text"
                # 等变体。同时 expected 用引号内容（排除列名）而非 value，因为 LLM 常不传 value。
                # Evidence: runGuid=523eac63 Step4 "Verify the 'Action' column of the table
                # displays the text 'Accept' and 'Decline'" → table_header 误判 → Missing
                # table headers。
                _pfsr_has_content_kw = any(k in _pfsr_exp_l for k in (
                    "显示文本", "列显示", "displays text", "displays the text",
                    "column displays", "列内容", "column content",
                    "shows text", "shows the text", "列展示",
                    # P-Fix-DisplaysQuoted: 英文 "column ... displays 'XXX'"（无 "text" 关键词）
                    # 也应识别为列内容验证。Evidence: runGuid=b1bf6577 Step7
                    # "Verify that the 'Target Language' column in this table displays 'In Progress'"
                    # → 旧关键词不匹配 → table_header 误判 → Missing table headers。
                    "displays '", "displays \"", "displays ‘",
                    # P-Fix-ColumnAllContain: "验证表格'X'列都包含'Y'文本" 应识别为列内容验证
                    # 而非 table_header。Evidence: runGuid=f135e61f Step5
                    # "验证表格'Term Base Name'列都包含'TB Name'文本" → LLM 路由 table_header
                    # → Missing table headers, missing=["TB Name"] → 应路由为 table_cell row="all"
                    "列都包含", "列包含", "列所有", "all contain", "column contains",
                    "列应包含", "列需包含",
                    # P-Fix-ColumnValueContain: "验证表格'X'列的所有值包含'Y'" 应识别为列内容验证
                    # 而非 table_header。Evidence: runGuid=9a4841bd Step8
                    # "验证 获取表格'Source Status'列的所有值包含'Ready'或'Unreviewed'"
                    # → 旧关键词 "列所有" 不匹配（"列"和"所"之间有"的"）→ table_header 误判
                    # → Missing table headers, missing=["Source Status","Ready","Unreviewed"]
                    # → 应路由为 table_cell row="all" 遍历 Source Status 列验证内容。
                    "值包含", "的所有值", "列的值", "列值", "value contains",
                    "values contain", "values include",
                    # P-Fix-ColumnOnlyDisplay: "验证表格'X'列仅显示'Y'状态" 应识别为列内容验证
                    # 而非 table_header。Evidence: runGuid=95b3f62a Step5
                    # "验证表格'Source Status'列仅显示'Ready'状态" → LLM 路由 table_header
                    # → Missing table headers, missing=["Ready"] → 应路由为 table_cell row="all"
                    # 遍历 Source Status 列验证内容（contains_all Ready）。
                    "列仅显示", "仅显示", "只显示", "列只显示",
                    "仅包括", "列仅包括", "只包括", "列只包括",
                    "仅包含", "列仅包含", "只包含", "列只包含",
                    "only shows", "only displays", "shows only", "displays only",
                    "only contains", "only includes",
                ))
                if _pfsr_has_content_kw and column:
                    # P-Fix-DisplaysTheText: 用引号内容作为 expected（排除列名），
                    # 因为 value 常为空，而引号中包含了要验证的文本。
                    _content_quotes = [q for q in _extract_all_quoted(_pfsr_exp_text)
                                       if _norm(q).lower() != _norm(column).lower()]
                    _content_expected = value or (", ".join(_content_quotes) if _content_quotes else "")
                    assertion = {
                        "type": "table_cell",
                        "property": "textContent",
                        "operator": "contains_all",
                        "expected": _content_expected,
                    }
                    assertion_type = "table_cell"
                    row = "all"
        # Also override when LLM picked "text" but expectation is clearly state-oriented
        # in a table context (prevents false positives when LLM routes to text instead
        # of table_header).
        elif assertion_type in ("text", "value") and (
            _lower(target_type) == "cell" or _lower(raw.get("target", {}).get("semantic_locator", {}).get("context", "")) == "table"
        ):
            if _pfsr_has_highlight and not _pfsr_has_bgcolor:
                assertion = {"type": "highlighted", "property": "backgroundColor", "operator": "distinct", "expected": not _pfsr_is_neg}
                assertion_type = "highlighted"
            elif _pfsr_has_disabled:
                if any(k in _pfsr_exp_l for k in ("启用", "enabled", "not disabled", "未禁用")):
                    assertion = {"type": "enabled", "property": "disabled", "operator": "equals", "expected": True}
                    assertion_type = "enabled"
                else:
                    assertion = {"type": "disabled", "property": "disabled", "operator": "equals", "expected": not _pfsr_is_neg}
                    assertion_type = "disabled"
            elif _pfsr_has_clickable:
                if any(k in _pfsr_exp_l for k in ("超链接禁用", "hyperlink is disabled", "link is disabled")):
                    assertion = {"type": "disabled", "property": "disabled", "operator": "equals", "expected": True}
                    assertion_type = "disabled"
                else:
                    assertion = {"type": "clickable", "property": "cursor", "operator": "equals", "expected": not _pfsr_is_neg}
                    assertion_type = "clickable"

    # P-Fix-CellExpectedDegenerate (R2-C2): "verify 'Action' cell" with no row and
    # no value. _infer_assertion_from_expectation falls back expected to the quoted
    # text, which is just the COLUMN name echoed in the action text; the C# side
    # (VerifyIntentBuilder) also re-adds sem.label == column after dedup. Runtime
    # then compares the cell text against the literal column name → "Cell text
    # mismatch, operator=equals, expected='Action', actual=''" — the expected value
    # carries no cell-content semantics.
    # Disambiguation by expectation text (keep keyword lists in sync with
    # P-Fix-CellExplicitEmptyIntent in verify_runtime.py.tpl):
    #   - explicit empty intent (空值/为空/is empty/blank) → empty-cell check
    #     (table_cell equals expected="") — MUST NOT become a header check, that
    #     would silently convert an emptiness assertion into an existence one;
    #     verify_runtime.py.tpl P-Fix-CellExplicitEmptyIntent honors it as is_empty
    #   - explicit NOT-empty intent (非空/not empty) → also expected="" — the
    #     runtime's legacy empty-expected branch is a non-empty existence check,
    #     which is exactly the 非空 semantics
    #   - otherwise the only checkable fact is that the column exists →
    #     table_header existence assertion on the column name
    # Only fires when value is empty (a real expected value means a genuine cell
    # content verify) and the degenerate expected exactly equals the column name.
    # Evidence: batch 8b1c117c case 1018101071492423680 Step3 — hint
    # {column:"Action", label:"Action", value:"", expected:true} → runtime
    # expected='Action' vs actual='' → false failure; the table's Action column
    # exists (headers contain "Action").
    if assertion_type == "table_cell" and not (value or "").strip():
        _c2_column = (column or "").strip()
        _c2_expected = str(assertion.get("expected") or "").strip()
        if _c2_column and _c2_expected and _norm(_c2_expected).lower() == _norm(_c2_column).lower():
            _c2_exp_text = merged_verify_text or expectation or ""
            _c2_exp_l = _c2_exp_text.lower()
            _c2_not_empty = any(k in _c2_exp_l for k in ("非空", "not empty", "not blank"))
            _c2_empty_intent = not _c2_not_empty and any(k in _c2_exp_l for k in (
                "空值", "为空", "是空", "无内容", "没有内容", "空白",
                "is empty", "are empty", "is blank", "are blank",
            ))
            if _c2_empty_intent or _c2_not_empty:
                assertion = {
                    "type": "table_cell",
                    "property": "textContent",
                    "operator": "equals",
                    "expected": "",
                }
            else:
                assertion = {
                    "type": "table_header",
                    "property": "textContent",
                    "operator": "contains_all",
                    "expected": _c2_column,
                }
                assertion_type = "table_header"

    # P-Fix-DropdownOptionStateVerifyType: 在所有 assertion 重新赋值后（包括 P-Fix-TableStateRouting），
    # 对 dropdown 选项状态验证场景补充 target_value。
    # 之前在行 1213 的后处理会被 P-Fix-TableStateRouting 的 assertion 重新赋值覆盖。
    # Evidence: runGuid=48a0c3c8 Step10 "验证 Select Target Language下拉表中zh-CN选项为禁用状态"
    # → P-Fix-TableStateRouting 将 assertion 重置为 {"type":"disabled","property":"disabled",...}
    # → 覆盖了之前设置的 target_value → verify_runtime.py.tpl 的 _dd_target_value 为空 → 失败。
    if assertion_type in ("disabled", "enabled") and not assertion.get("target_value"):
        _pfd_exp = merged_verify_text or expectation or ""
        if "下拉" in _pfd_exp and "选项" in _pfd_exp:
            _pfd_target_value = value or ""
            if not _pfd_target_value:
                _pfd_m = re.search(r"下拉[表框]中\s*([^\s,，。]+?)\s*选项", _pfd_exp)
                if _pfd_m:
                    _pfd_target_value = _pfd_m.group(1).strip()
                else:
                    _pfd_target_value = _extract_quoted(_pfd_exp) or ""
            if _pfd_target_value:
                assertion["target_value"] = _pfd_target_value

    # P3 (v6 Spec): Rewrite composite aliases to their decomposed form so
    # verify_runtime.py.tpl sees only canonical assertion types + operators.
    #   text_equals   → type="text",       operator="equals"   (if not preset)
    #   value_contains → type="value",      operator="contains" (if not preset)
    # The decomposed form is what verify_runtime.py.tpl's _compare dispatches on.
    # We preserve any user/LLM-preset operator (assertion["operator"]) — only
    # inject the default operator when absent. This keeps the alias as a true
    # "default operator" shorthand rather than an override.
    #
    # P3: We set a temporary _alias_explicit flag so P-Fix20 (the intent-text
    # detector below) skips rewriting this assertion to visible/row_count.
    # Rationale: when the LLM/C# emits `text_equals`, it explicitly wants a
    # text-equality assertion — not a presence/visibility check. P-Fix20's
    # intent-text heuristic must not override the explicit alias choice.
    # The flag is stripped before returning so it doesn't leak into the wire
    # format (see `assertion.pop("_alias_explicit", None)` near end of function).
    _alias_explicit = False
    if assertion_type == "text_equals":
        assertion_type = "text"
        assertion["type"] = "text"
        if not assertion.get("operator"):
            assertion["operator"] = "equals"
        _alias_explicit = True
        assertion["_alias_explicit"] = True
    elif assertion_type == "value_contains":
        assertion_type = "value"
        assertion["type"] = "value"
        if not assertion.get("operator"):
            assertion["operator"] = "contains"
        _alias_explicit = True
        assertion["_alias_explicit"] = True

    # P-Fix20-A: Define exp_text / exp_l BEFORE P-Fix20 post-processing so they are
    # available regardless of whether the `if not assertion` block above was entered.
    # (When C# side preset an assertion, that block is skipped and exp_text/exp_l
    #  would otherwise be undefined, causing NameError in the P-Fix20 block below.)
    exp_text = merged_verify_text
    exp_l = exp_text.lower()

    # P-Fix20: When assertion.type=="text" and expected is not from quotes but from
    # step description (e.g., "newly updated data" from "Verify the existence of the
    # newly updated data"), the expected text is an intent description, NOT page text.
    # Detect:
    #   - Direct: expected is a substring of the step description (case-insensitive)
    #   - Fuzzy (P-Fix20-C): expected text words have >=60% overlap with step description
    #     words (handles paraphrased intent like "adjustor item name and value" from
    #     "Verify each adjustor item displays the name and value").
    # Fix:
    #   - If context is table-related → convert to row_count (gte 1), which verifies
    #     the table has data rows without needing a specific element label.
    #   - Otherwise → convert to visible assertion (element presence check).
    _quoted_vals = _extract_all_quoted(exp_text)  # shared by P-Fix20 and P-Fix20-D
    # P-Fix20-F: shared element-type-word set — used both when exp_l is present
    # (P-Fix20-E threshold lowering) and when exp_l is empty (fallback detection).
    _p20_elem_type_words = frozenset({
        "toggle", "switch", "checkbox", "radio", "slider",
        "accordion", "dropdown", "combobox", "datepicker",
        "timepicker", "calendar", "tab", "modal", "dialog",
        "popover", "tooltip", "navbar", "sidebar", "breadcrumb",
    })
    # P-Fix-CJKKeywords: 中英文双语元素类型词 — 中文没有空格分词，用 any(k in ...) 检查
    _p20_elem_type_words_cjk = ("开关", "切换", "复选框", "单选框", "滑块",
        "折叠面板", "下拉", "组合框", "日期选择器", "时间选择器",
        "日历", "标签页", "弹窗", "对话框", "弹出", "提示",
        "导航栏", "侧边栏", "面包屑")
    # P3: skip P-Fix20 for explicit aliases (text_equals / value_contains) —
    # the LLM/C# explicitly chose text-equality / value-contains semantics,
    # so the intent-text → visible/row_count re-routing must not apply.
    # P-ValueRowFilter: When user writes "Verify [value] in [container]" and LLM
    # parses it into target.value (a concrete value like 'test'12345), the intent
    # is to verify that value EXISTS in the table rows, NOT just row_count >= 1.
    # Without this, P-Fix20 converts it to row_count (just checks table has rows),
    # causing false-pass: table has 11 rows (all old data) → pass, but the new
    # value isn't in any row. Fix: route to row_filter_match with the value as
    # filter_token, so verify_runtime scans rows for the target value.
    if assertion_type == "text" and not _alias_explicit and value and _is_table_ctx:
        assertion = {
            "type": "row_filter_match",
            "property": "textContent",
            "operator": "contains_all",
            "expected": [value],
            "filter_scope": "any",
        }
        assertion_type = "row_filter_match"
    if assertion_type == "text" and not _alias_explicit:
        _exp_val = str(assertion.get("expected") or "").strip()
        _exp_lower = _exp_val.lower()
        _is_intent_text = False
        if _exp_val and exp_l:
            if _exp_lower in exp_l:
                # Direct substring match → likely intent text
                _is_intent_text = True
            else:
                # P-Fix20-C: Fuzzy match — check word overlap ratio (ignoring stop words).
                # If most content words in expected text appear in step description,
                # it's likely a paraphrased intent description, not actual page text.
                _stop_words = frozenset({
                    "the", "a", "an", "is", "are", "was", "were", "be", "been",
                    "and", "or", "not", "to", "in", "on", "at", "for", "of", "with",
                    "each", "every", "all", "this", "that", "these", "those",
                    "verify", "check", "ensure", "confirm", "validate",
                    "displays", "shows", "display", "show", "visible", "present",
                    "should", "must", "can", "will", "has", "have", "it", "its",
                })
                _exp_words = set(w for w in _exp_lower.split() if w not in _stop_words and len(w) > 2)
                if _exp_words:
                    _step_words = set(exp_l.split())
                    _overlap = len(_exp_words & _step_words) / len(_exp_words)
                    # P-Fix20-E: When expected text contains element type words
                    # (toggle, switch, checkbox, etc.) that also appear in the step
                    # description, use a lower overlap threshold (40%). These words
                    # are element descriptions, not page text — e.g., "active toggle"
                    # from "Verify the current status of the toggle (ON or OFF)" has
                    # 50% word overlap (only "toggle" matches) but is clearly intent
                    # text, not actual page text to search for.
                    _has_elem_type = bool(_exp_words & _p20_elem_type_words) or any(k in _exp_lower for k in _p20_elem_type_words_cjk)
                    _threshold = 0.4 if _has_elem_type else 0.6
                    if _overlap >= _threshold:
                        _is_intent_text = True
        elif _exp_val:
            # P-Fix20-F: When step action (exp_l) is not available — e.g., the LLM
            # pre-extracted expected text from the description and put it directly in
            # the assertion — we cannot do word-overlap matching. Fall back to:
            #   1. Expected text contains element-type words (toggle, switch, etc.)
            #      → these describe UI element types, never actual page text.
            #   2. Expected text equals the semantic_locator label or text field
            #      → the LLM copied the same string into both, which only happens
            #      for descriptive phrases extracted from the step description.
            _exp_words_fb = set(_exp_lower.split())
            _has_elem_fb = bool(_exp_words_fb & _p20_elem_type_words) or any(k in _exp_lower for k in _p20_elem_type_words_cjk)
            _sem_text_fb = _norm(sem.get("text") or "")
            _matches_label_or_text = bool(_exp_lower) and (
                _exp_lower == label.lower() or
                (_sem_text_fb and _exp_lower == _sem_text_fb)
            )
            if _has_elem_fb or _matches_label_or_text:
                _is_intent_text = True
                # P-Fix20-F: Direct conversion here (the _list_ctx check below
                # depends on exp_l which is empty). Use _is_table_ctx + element
                # type signals to pick the right target assertion.
                #   - table context or element-type words → row_count >= 1
                #     (verifies the page has content even if the specific
                #     element state can't be checked)
                #   - otherwise → visible (presence check); but visible runtime
                #     needs a real label to search, so still convert to row_count
                #     when label equals expected (intent text label, not real label)
                _intent_label_is_bad = (
                    _exp_lower == label.lower() or
                    (_sem_text_fb and _exp_lower == _sem_text_fb)
                )
                if _is_table_ctx or _has_elem_fb or _intent_label_is_bad:
                    assertion = {
                        "type": "row_count",
                        "property": "count",
                        "operator": "gte",
                        "expected": 1,
                    }
                    assertion_type = "row_count"
                else:
                    assertion = {
                        "type": "visible",
                        "property": "visible",
                        "operator": "equals",
                        "expected": True,
                    }
                    assertion_type = "visible"
        if _is_intent_text and _exp_val not in _quoted_vals and assertion_type == "text":
            # P-Fix20-B: Determine if this is a table/list context.
            # Beyond explicit "table"/"data" keywords, also check for list-item
            # indicators like "item", "row", "record", "entry", "listed", "displayed".
            _list_ctx = (
                _is_table_ctx
                or "table" in exp_l
                or "data" in exp_l
                or any(k in exp_l for k in (
                    "item", "row", "record", "entry", "listed", "displayed",
                    "adjustor", "service", "rate", "combo",
                ))
            )
            if _list_ctx:
                # table/list context → row_count >= 1 (verify data exists in table)
                assertion = {
                    "type": "row_count",
                    "property": "count",
                    "operator": "gte",
                    "expected": 1,
                }
                assertion_type = "row_count"
            else:
                assertion = {
                    "type": "visible",
                    "property": "visible",
                    "operator": "equals",
                    "expected": True,
                }
                assertion_type = "visible"

    # P-Fix20-D: Also handle visible assertions where the target label is intent text.
    # C# side may preset assertion type=visible for "are present" steps, but the label
    # (e.g., "edit and delete") is intent text from the step description, not a real
    # element label. Converting to row_count avoids searching for a non-existent label.
    if assertion_type == "visible":
        _vis_label = _norm(label)
        _vis_label_l = _vis_label.lower()
        if _vis_label and exp_l and _vis_label not in _quoted_vals:
            _is_intent_label = False
            _vw_has_elem = False
            if _vis_label_l in exp_l:
                _is_intent_label = True
            else:
                _vw_stop = frozenset({
                    "the", "a", "an", "is", "are", "was", "were", "be", "been",
                    "and", "or", "not", "to", "in", "on", "at", "for", "of", "with",
                    "each", "every", "all", "this", "that", "these", "those",
                    "verify", "check", "ensure", "confirm", "validate",
                    "displays", "shows", "display", "show", "visible", "present",
                    "should", "must", "can", "will", "has", "have", "it", "its",
                    "icons", "icon", "action", "actions", "button", "buttons",
                })
                _vw_words = set(w for w in _vis_label_l.split() if w not in _vw_stop and len(w) > 2)
                if _vw_words:
                    _vw_step_words = set(exp_l.split())
                    _vw_overlap = len(_vw_words & _vw_step_words) / len(_vw_words)
                    # P-Fix20-E: lower threshold for element type words (toggle, switch, etc.)
                    _vw_has_elem = bool(_vw_words & _p20_elem_type_words)
                    _vw_thresh = 0.4 if _vw_has_elem else 0.6
                    if _vw_overlap >= _vw_thresh:
                        _is_intent_label = True
            if _is_intent_label:
                _vis_list_ctx = (
                    _is_table_ctx
                    or "table" in exp_l
                    or "data" in exp_l
                    or any(k in exp_l for k in (
                        "item", "row", "record", "entry", "listed", "displayed",
                        "adjustor", "service", "rate", "combo",
                    ))
                )
                if _vis_list_ctx:
                    assertion = {
                        "type": "row_count",
                        "property": "count",
                        "operator": "gte",
                        "expected": 1,
                    }
                    assertion_type = "row_count"
                elif _vw_has_elem:
                    # P-Fix20-E: Non-table context with element type words in label
                    # (e.g., "active toggle" from "Verify the current status of the toggle").
                    # Convert to row_count >= 1 as best-effort: verifies page has content
                    # even though we can't verify the specific toggle state.
                    assertion = {
                        "type": "row_count",
                        "property": "count",
                        "operator": "gte",
                        "expected": 1,
                    }
                    assertion_type = "row_count"

    # P-Fix: reclassify color assertions when no actual color is mentioned in the expectation.
    # C# side may classify "badge" context as color, but if there's no color value in the text,
    # it should be a text/table_header assertion instead.
    if assertion_type in ("color", "background_color", "color_distinct"):
        _has_color = _extract_color_from_expectation(exp_text) or _is_color_verification(exp_text, exp_l)
        if not _has_color:
            # Reclassify based on context
            _quoted = _extract_all_quoted(exp_text)
            if _is_table_ctx or "table" in exp_l or "column" in exp_l or "listed" in exp_l:
                # P-Fix20: Only reclassify as table_header when we have actual quoted
                # column names. Without quotes, the step description (e.g., "Verify the
                # status badges are visually distinct from each other") is NOT a column
                # header name and would always fail the contains_all check.
                if _quoted:
                    assertion = {"type": "table_header", "property": "textContent",
                                 "operator": "contains_all", "expected": ", ".join(_quoted)}
                else:
                    assertion = _infer_assertion_from_expectation(exp_text, target_type, label, value)
            else:
                assertion = _infer_assertion_from_expectation(exp_text, target_type, label, value)
            assertion_type = _lower(assertion.get("type") or "text")

    if assertion_type == "table_header":
        quotes = _extract_all_quoted(exp_text)
        if quotes:
            assertion["expected"] = ", ".join(quotes)
            assertion["operator"] = "contains_all"

    # Post-process: dropdown presence → target type + label from quotes
    if _is_dialog_context(exp_l):
        context = "modal"
        sem["context"] = "modal"
    if assertion_type == "visible" and (
        # P-Fix-CJKKeywords: 中英文双语 — 按钮
        _is_dialog_context(exp_l) or target_type == "button" or "button" in exp_l or "按钮" in exp_l
    ):
        if not target_type or target_type == "text":
            target_type = "button"
            target["type"] = "button"
        _dialog_labels = _extract_button_labels_from_expectation(exp_text)
        if _dialog_labels:
            if len(_dialog_labels) > 1:
                assertion["expected"] = _dialog_labels
                assertion["operator"] = "any_of"
            elif not isinstance(assertion.get("expected"), list):
                assertion["expected"] = _dialog_labels[0]
            if not label:
                label = _dialog_labels[0]
                sem["label"] = _dialog_labels[0]
    # P-Fix-CJKKeywords: 中英文双语 — 下拉
    if assertion_type == "visible" and (re.search(r"\bdropdown\b", exp_l) or "下拉" in exp_l) and _is_present_check(exp_l):
        if not target_type:
            target_type = "dropdown"
        if not label:
            q = _extract_quoted(exp_text)
            if q:
                label = q
                sem["label"] = q
    # P-Fix-CJKKeywords: 中英文双语 — 表格
    if assertion_type in ("table_header", "row_count", "empty") and ("table" in exp_l or "表格" in exp_l):
        context = "table"
        sem["context"] = "table"
    if assertion_type in ("color", "background_color", "color_distinct"):
        badge_label = _label_from_quotes_excluding_colors(exp_text)
        if badge_label:
            label = badge_label
            sem["label"] = badge_label
        # Expectation is source of truth for color; IntentHint value is fallback only.
        color_from_exp = _extract_color_from_expectation(exp_text)
        color_from_hint = _extract_color_from_expectation(str(value or ""))
        if not color_from_hint and value and _is_named_color(str(value)):
            color_from_hint = _lower(value)
        if color_from_exp:
            assertion["expected"] = color_from_exp
        elif color_from_hint:
            assertion["expected"] = color_from_hint
        if _is_badge_or_status_context(exp_l) and not target_type:
            target_type = "badge"
            target["type"] = "badge"
        if assertion_type in ("color", "background_color"):
            if context == "table" or "table" in exp_l or "services" in exp_l:
                sem["context"] = "table"
            elif not sem.get("context"):
                sem["context"] = "page"
            context = sem["context"]
    if assertion_type not in _SUPPORTED_ASSERTION_TYPES:
        assertion_type = "text"
        assertion["type"] = assertion_type

    expected_flag = raw.get("expected")
    if expected_flag is None:
        expected_flag = target.get("expected")
    should_exist = _parse_bool(expected_flag, default=True)
    if assertion_type in ("hidden", "unchecked"):
        should_exist = False
    # P-Fix-StatePolarityTiebreak (2026-09-09): disabled/enabled state checks
    # REQUIRE the element to exist. A raw LLM emitted expected=false
    # (existence negation) on a POSITIVE "X is disabled" check and
    # verify_runtime inverted _want_disabled on should_exist=False →
    # expected_disabled=false vs actual_disabled=true false failure.
    # Evidence: batch d41e06c4 case 1015990114402308096 step3 "Verify 'Add
    # Option' button is disabled" — raw {"expected": false,
    # assertion.type: "disabled"}. The legacy negation path ("not disabled"
    # → state flip) is preserved: only explicitly negated texts keep the
    # parsed existence flag; positive texts force the element to exist.
    if assertion_type in ("disabled", "enabled"):
        _st_pol_txt = (merged_verify_text or "").lower()
        _st_pol_neg = any(_k in _st_pol_txt for _k in (
            "not disabled", "未禁用", "not 禁用",
        ))
        if not _st_pol_neg:
            should_exist = True

    _assertion_block = {
        "type": assertion_type,
        "property": assertion.get("property") or _default_property(assertion_type),
        "operator": assertion.get("operator") or "contains",
        "expected": assertion.get("expected", value or label),
    }
    # Preserve datetime_range specific fields (start/end/format)
    if assertion_type == "datetime_range":
        for _k in ("start", "end", "format"):
            if assertion.get(_k):
                _assertion_block[_k] = assertion[_k]

    # Preserve wait_until specific fields (timeout_seconds)
    if assertion_type == "wait_until":
        _ts = assertion.get("timeout_seconds")
        if _ts is not None:
            _assertion_block["timeout_seconds"] = _ts

    # Preserve sort_order group_column field (concept group sort verification)
    if assertion_type == "sort_order":
        _gc = assertion.get("group_column")
        if _gc:
            _assertion_block["group_column"] = _gc

    # P-StateChanged: preserve attribute for state_changed assertions.
    # attribute (checked|value|text|color|visible) selects which snapshot
    # field to compare before vs after. Read from the original LLM-emitted
    # assertion (_state_attribute) so it survives post-processing reassignment.
    if assertion_type == "state_changed" and _state_attribute:
        _assertion_block["attribute"] = _state_attribute

    # P-SemanticFieldization (2026-09-05): explicit assertion-semantics tag so
    # verify_runtime.py.tpl no longer has to guess semantics from expectation
    # keywords at scan time. Values:
    #   "negative"  — assertion holds when the token/element is ABSENT
    #                 ("Verify no row containing X appears")
    #   "filter"    — table is filtered to rows matching X; an empty table with
    #                 an explicit empty-state message is a valid outcome
    #   "existence" — at least one match must exist (default)
    # An explicit raw.assertion_semantics (LLM / standardizer-emitted) wins;
    # keyword inference is only the fallback so legacy intents keep working.
    # Because both precheck and runtime funnel through normalize_verify_intent
    # (verify_dispatch.prepare_verify_intent), the field is same-source on
    # both sides by construction.
    _sem_field = _lower(raw.get("assertion_semantics") or "")
    if _sem_field not in ("negative", "filter", "existence"):
        _sem_txt = (merged_verify_text or "").lower()
        _sem_neg = any(_k in _sem_txt for _k in (
            "no row", "no data row", "not appear", "does not appear",
            "doesn't appear", "no longer", "无匹配", "不出现", "没有包含", "不再显示",
        ))
        _sem_filt = any(_k in _sem_txt for _k in (
            "filtered to", "only shows rows", "only rows", "filters to show",
            "filter criteria", "matching the filter", "only displays rows",
            "过滤后", "只显示",
        ))
        _sem_field = "negative" if _sem_neg else ("filter" if _sem_filt else "existence")

    return {
        "action": "verify",
        "target": {
            "type": target_type or _default_target_type(assertion_type, context),
            "semantic_locator": {
                "context": context,
                "label": label,
                "column": column,
                "row": row,
                "text": sem.get("text") or label,
                # P-Fix-ContainerAnchorPassthrough: forward container_anchor so
                # _locate_table can find the correct table on multi-table pages.
                **({"container_anchor": _container_anchor} if _container_anchor else {}),
            },
            "value": value,
            # P-StateChanged: cross-step snapshot reference. When present, the
            # verify executor reads StepVariables[step_N_snapshot] instead of
            # re-locating the element by label/text.
            **({"ref_step": ref_step} if ref_step is not None else {}),
        },
        "assertion": {
            "type": assertion_type,
            "property": assertion.get("property") or _default_property(assertion_type),
            "operator": assertion.get("operator") or "contains",
            "expected": assertion.get("expected", value or label),
            **({"filter_scope": assertion["filter_scope"]} if assertion.get("filter_scope") else {}),
            **({"column": assertion["column"]} if assertion.get("column") else {}),
            **({"group_column": assertion["group_column"]} if assertion.get("group_column") else {}),
            **({"start": assertion["start"]} if assertion.get("start") else {}),
            **({"end": assertion["end"]} if assertion.get("end") else {}),
            **({"format": assertion["format"]} if assertion.get("format") else {}),
            **({"timeout_seconds": assertion["timeout_seconds"]} if assertion.get("timeout_seconds") is not None else {}),
            # P-StateChanged: attribute selects which snapshot field to compare.
            # Only emitted for state_changed assertions; see _assertion_block above.
            **({"attribute": _assertion_block["attribute"]} if _assertion_block.get("attribute") else {}),
            # P-Fix-ExpectedValuesPassthrough (2026-07-17): Preserve expected_values
            # injected by backend VerifyIntentBuilder.CrossStepAutoLink.
            # Without this, normalize_verify_intent rebuilds the assertion dict with
            # only the fixed fields above, silently dropping expected_values → MCP's
            # verify_runtime.py.tpl sees _cross_step_values=[] → falls back to strict
            # "all rows must contain assertion.expected" → false failures on tables
            # with pre-existing rows.
            # Evidence: runGuid=4026c4b4 Step7 — backend log showed
            # "Auto-injected expected_values=['test 274178', 'RLHF']", but MCP's _intent
            # JSON had no expected_values field → row_filter_match failed with
            # "11 of 12 rows do not match filter criteria".
            **({"expected_values": assertion["expected_values"]} if assertion.get("expected_values") else {}),
            # P-Fix-DropdownOptionState: target_value 用于定位下拉框中具体选项（如 "zh-CN"）的禁用态。
            # Evidence: runGuid=48a0c3c8 Step10 — target_value 被设置但返回值中缺失，因为不在 passthrough 列表。
            **({"target_value": assertion["target_value"]} if assertion.get("target_value") else {}),
            # P-Fix-SelectedExistence (R6): existence 语义标记 — verify_runtime 的
            # selected 分支据此断言"有选中值"（tags 非空）而非与 expected 文本比较。
            **({"existence_only": assertion["existence_only"]} if assertion.get("existence_only") else {}),
        },
        "expected": should_exist,
        # P-SemanticFieldization: explicit semantics consumed by the
        # verify_runtime.py.tpl row_filter_match branch (field-first, keyword
        # fallback for legacy intents without the field).
        "assertion_semantics": _sem_field,
        "highlight": raw.get("highlight", True) is not False,
        "value": value,
        "expectation": merged_verify_text,
        # P15-VerifyProjectPassthrough: Preserve the "project" field from the
        # raw intent so extract_project_from_script() can find it in the
        # generated verify script and inject the correct helper_bundle.
        # Without this, normalize_verify_intent rebuilds the dict with only
        # the fields above, silently dropping "project" → MCP logs
        # "[P2-HelperBundle] no project detected in script" → helpers NOT
        # injected → NameError at runtime when verify scripts call externalized
        # helpers like _is_choice_checked, _wait_for_content_ready, etc.
        # Evidence: V9 batch 2026-08-19 — action scripts (click/fill) get
        # helpers injected (project field present in action intent JSON), but
        # verify scripts consistently log "no project detected" because
        # normalize_verify_intent stripped the field. ~50% of V9 scripts are
        # verify steps → ~50% of scripts have NameError risk.
        # Cross-project: any project using externalized helpers in verify
        # templates is affected — not specific to testing_coworker.
        **({"project": raw["project"]} if raw.get("project") else {}),
    }


def _default_target_type(assertion_type: str, context: str) -> str:
    mapping = {
        "table_cell": "cell",
        "table_header": "table",
        "row_count": "table",
        "row_filter_match": "table",
        "empty": "table",
        "sort_order": "table",
        "value": "input",
        # P3 (v6 Spec): composite aliases map to same target type as decomposed form.
        # Defensive — normalize_verify_intent rewrites aliases before this is called,
        # but keeping the entry makes _default_target_type self-documenting and
        # robust against future callers that bypass normalization.
        "text_equals": "text",
        "value_contains": "input",
        "checked": "checkbox",
        "unchecked": "checkbox",
        "placeholder": "input",
        "selected": "dropdown",
        "options": "dropdown",
        "visible": "button",
        "required": "input",
        "readonly": "input",
        "attribute": "text",
        "form_error": "text",
        "field_error": "text",
        "modal_text": "dialog",
        "toast": "text",
        "notification": "text",
        "url": "page",
        "title": "page",
        "count": "text",
        "tooltip": "text",
        "highlighted": "cell",
        "download": "button",
        "clickable": "button",
        "cursor": "button",
        "datetime_range": "cell",
    }
    if assertion_type in mapping:
        return mapping[assertion_type]
    if context == "table":
        return "cell"
    if context == "form":
        return "input"
    return "text"


def _default_property(assertion_type: str) -> str:
    return {
        "text": "textContent",
        # P3 (v6 Spec): alias text_equals → same property as text.
        "text_equals": "textContent",
        "value": "value",
        # P3 (v6 Spec): alias value_contains → same property as value.
        "value_contains": "value",
        "checked": "checked",
        "unchecked": "checked",
        "color": "color",
        "background_color": "backgroundColor",
        "color_distinct": "color",
        "visible": "visible",
        "hidden": "visible",
        "disabled": "disabled",
        "enabled": "disabled",
        "readonly": "readOnly",
        "required": "required",
        "attribute": "value",
        "table_cell": "textContent",
        "table_header": "textContent",
        "row_count": "count",
        "empty": "empty",
        "sort_order": "sort_order",
        "count": "count",
        "options": "options",
        "selected": "selected",
        "placeholder": "placeholder",
        "form_error": "textContent",
        "field_error": "textContent",
        "modal_text": "textContent",
        "toast": "textContent",
        "notification": "textContent",
        "url": "url",
        "title": "title",
        "tooltip": "tooltip",
        "highlighted": "backgroundColor",
        "download": "download",
        "clickable": "clickable",
        "cursor": "cursor",
        "datetime_range": "datetime_range",
        # state_changed compares before/after of assertion.attribute; the
        # property field is redundant (attribute carries the comparison key).
        "state_changed": "state_changed",
    }.get(assertion_type, "textContent")


def parse_verify_intent(intent_str: str, expectation: str = "") -> Dict[str, Any]:
    """Parse JSON string and normalize to VerifyIntent."""
    raw = json.loads(intent_str) if isinstance(intent_str, str) else intent_str
    return normalize_verify_intent(raw, expectation=expectation)


def is_supported_verify_intent(intent: Dict[str, Any]) -> bool:
    """Return True if assertion type is handled by VerifyEngine."""
    at = _lower((intent.get("assertion") or {}).get("type"))
    return at in _SUPPORTED_ASSERTION_TYPES
