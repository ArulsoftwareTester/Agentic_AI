"""
通用探针机制模块（Probes Module）

核心原则：探测→验证→决策→恢复
1. 精确匹配优先，fallback 必须有根据
2. 决策前先探测，决策后必验证副作用
3. 失败必须恢复 UI 状态
4. LLM 意图不完整时的锚点纠正
5. 中文别名映射
6. disabled/权限检测

使用方式：
    from probes import PROBES_CODE
    _SAMPLE_CODE_TEMPLATE = '''...''' + PROBES_CODE + '''...'''

PROBES_CODE 中的函数直接访问全局 page 变量（在 sample_code 执行环境中注入）。
向后兼容：_click_blank_to_dismiss / _is_element_disabled / _find_icon 保留原名。
新增通用：_probes_click_menu_item / _probes_normalize_icon。
"""

# 通用探针函数代码字符串（嵌入到 *_executor.py 的 _SAMPLE_CODE_TEMPLATE 中）
# 注意：
# 1. 函数直接访问全局 page 变量
# 2. 缩进必须是 0（无前导空格），由 encode_custom_code 处理缩进
# 3. 不要使用 docstring（避免缩进问题）
# 4. 不要使用 f-string（避免花括号转义问题）
PROBES_CODE = '''
# ============================================================
# 通用探针机制（Probes Module）— 探测→验证→决策→恢复
# ============================================================

# ---------- 向后兼容函数（保留原名，table_executor 已有调用）----------

# 探针1: 通用 UI 恢复（关闭所有残留的 dropdown/popover/modal-overlay）
# 重要：
#   1. 当 modal/drawer 打开时，绝不按 Escape — Ant Design modal 默认 keyboard=true，
#      Escape 会关闭整个 modal（多选 select 的 dropdown 关闭后，Escape 会冒泡到 modal）
#   2. 当 modal/drawer 打开时，点击其内部空白区域，绝不点击 body(10,10)
#      否则会落在 modal mask 上，触发 Ant Design maskClosable 关闭整个 modal
async def _click_blank_to_dismiss():
    try:
        # 检测 modal/drawer 是否打开（决定是否禁用 Escape 和 body 点击）
        _modal_open = False
        try:
            _modal_open = await page.locator(
                ".ant-modal:visible, .ant-drawer:visible, "
                ".el-dialog:visible, .el-drawer:visible"
            ).first.is_visible(timeout=500)
        except Exception:
            pass

        # Escape 仅在无 modal 时使用（避免关闭 modal）
        if not _modal_open:
            try:
                await page.keyboard.press("Escape")
                await _asyncio.sleep(0.2)
            except Exception:
                pass

        try:
            if _modal_open:
                # modal 打开：点击 modal 内部空白区域（关闭 dropdown 但保留 modal）
                _modal_blank = page.locator(
                    ".ant-modal-body:visible, .ant-drawer-body:visible, "
                    ".el-dialog__body:visible, .el-drawer__body:visible"
                ).first
                if await _modal_blank.is_visible(timeout=500):
                    await _modal_blank.click(position={"x": 5, "y": 5}, force=True, timeout=2000)
            else:
                # 无 modal：点击 body（保留原行为）
                await page.locator("body").click(position={"x": 10, "y": 10}, force=True, timeout=2000)
            await _asyncio.sleep(0.2)
        except Exception:
            pass

        # 最后再尝试一次 Escape（仅当无 modal 时）
        if not _modal_open:
            try:
                await page.keyboard.press("Escape")
            except Exception:
                pass
    except Exception:
        pass


# 探针2: 通用 disabled/权限检测
# 支持：native disabled、aria-disabled、Ant Design / Element UI 的 disabled class
# 扩展：菜单项的 ant-dropdown-menu-item-disabled / el-dropdown-menu__item--disabled
async def _is_element_disabled(el):
    try:
        if await el.is_disabled(timeout=500):
            return True
    except Exception:
        pass
    try:
        return await el.evaluate("""
            (node) => {
                const target = node.closest('button,[role="button"],a,input,[aria-disabled],.ant-btn,.el-button,.ant-dropdown-menu-item,.el-dropdown-menu__item,[role="menuitem"]') || node;
                if (!target) return false;
                const aria = (target.getAttribute('aria-disabled') || '').toLowerCase();
                if (aria === 'true') return true;
                if (target.hasAttribute('disabled')) return true;
                if (target.disabled === true) return true;
                const cls = target.className || '';
                if (typeof cls === 'string' && /(disabled|is-disabled|ant-btn-disabled|el-button--disabled|ant-dropdown-menu-item-disabled|el-dropdown-menu__item--disabled)/i.test(cls)) return true;
                return false;
            }
        """)
    except Exception:
        return False


# 探针3: 图标精确匹配 + 中文别名映射
_PROBES_ICON_ALIASES = {
    "three dot": "ellipsis", "three-dot": "ellipsis", "3 dot": "ellipsis", "3-dot": "ellipsis",
    "three dots": "ellipsis", "3 dots": "ellipsis",
    "三个点": "ellipsis", "省略号": "ellipsis", "三点": "ellipsis", "更多操作": "ellipsis",
    "kebab": "ellipsis", "more": "ellipsis", "more actions": "ellipsis",
    "编辑": "edit", "铅笔": "edit", "pencil": "edit",
    "删除": "delete", "垃圾桶": "delete", "trash": "delete",
    "查看": "view", "眼睛": "view", "eye": "view",
    "关闭": "close", "x": "close", "叉": "close",
    "下载": "download",
    "导出": "export",
    "设置": "setting", "齿轮": "setting", "gear": "setting",
    "刷新": "refresh", "reload": "refresh",
    "搜索": "search",
    "筛选": "filter",
    "排序": "sort",
    "添加": "plus", "新增": "plus", "加号": "plus",
    "保存": "save",
    "取消": "cancel",
    "确认": "confirm", "确定": "confirm",
    "返回": "back", "arrow-left": "back",
    "前进": "forward", "arrow-right": "forward",
    "展开": "expand", "arrow-down": "expand",
    "折叠": "collapse", "arrow-up": "collapse",
    "复制": "copy",
    "粘贴": "paste",
    "剪切": "cut",
    "全选": "select-all",
    "上传": "upload",
    "导入": "import",
    "打印": "print",
    "分享": "share",
}

def _probes_normalize_icon(icon_name):
    _raw = (icon_name or "").strip().lower()
    if not _raw:
        return "ellipsis"
    if _raw in _PROBES_ICON_ALIASES:
        return _PROBES_ICON_ALIASES[_raw]
    # 前缀匹配（避免双向子串匹配导致 "mo" 误匹配 "more"）
    for _alias, _standard in _PROBES_ICON_ALIASES.items():
        if _raw.startswith(_alias) or _alias.startswith(_raw + " ") or _alias.startswith(_raw + "-"):
            return _standard
    return _raw


async def _find_icon(scope, icon_name):
    _icon_name = _probes_normalize_icon(icon_name)
    _selectors = [
        "span[aria-label='" + _icon_name + "']",
        "[role='img'][aria-label='" + _icon_name + "']",
        "span.anticon-" + _icon_name,
        "i.anticon-" + _icon_name,
        ".anticon-" + _icon_name,
    ]
    if _icon_name == "ellipsis":
        _selectors.extend([
            ".omit-btn span.anticon-ellipsis",
            ".more-bg span.anticon-ellipsis",
            ".omit-btn",
            ".more-bg",
            "[aria-label='ellipsis']",
            "[aria-label='more']",
            "button[aria-label='more']",
            # OneForma Actions column (three-dot menu, exclude preview icon)
            "i.table-actions__icon:not(.table-actions__icon--preview)",
            ".table-actions__icon:not(.table-actions__icon--preview)",
            ".table-actions__wrap > i.table-actions__icon:first-child",
            "[data-e2e='column-active-ellipsis']",
        ])
    for _sel in _selectors:
        try:
            _icon = scope.locator(_sel).first
            if await _icon.count() > 0:
                try:
                    await _icon.wait_for(state="visible", timeout=1000)
                    return _icon
                except Exception:
                    pass
        except Exception:
            pass
    return None


# 探针3b: 下拉菜单是否已打开（Ant / Element / OneForma 等多框架）
_DROPDOWN_MENU_OPEN_SELECTORS = [
    ".ant-dropdown-menu:visible",
    ".el-dropdown-menu:visible",
    ".ofmain-dropdown-menu:visible",
    "div.dropdown-menu:visible",
    ".el-popper:visible .el-dropdown-menu",
    ".el-popper:visible .ofmain-dropdown-menu",
    ".el-popper:visible [role='menu']",
    ".el-popper:visible [role='menuitem']",
    "[class*='dropdown-menu']:visible [role='menuitem']",
    # P1-Fix: 添加 .ant-dropdown 容器选择器（Flow 平台 ant-dropdown-trigger 触发）。
    # 根因：Step7 (page_executor) 检测 .ant-dropdown:visible → 匹配到1个 → 判定菜单打开。
    # 但 Step8 (table_executor) 的 _is_dropdown_menu_open 只检测 .ant-dropdown-menu:visible
    # (菜单ul) → 匹配到0个 → 误判菜单未打开 → "Menu item 'Delete' not found"。
    # 用户反馈"菜单一直开着，我看到delete" → 确认菜单确实打开，是检测选择器漏了容器。
    # :not(.ant-dropdown-menu) 排除菜单ul本身（避免重复匹配）。
    ".ant-dropdown:visible:not(.ant-dropdown-menu)",
    # OneForma Actions column uses el-popover + table-popover__action (not el-dropdown-menu)
    ".el-popover:visible",
    ".table-popover__list:visible",
    ".el-popper.is-light.el-popover:visible",
]

# P1-Fix: 菜单容器选择器字符串（逗号分隔，供 page.locator 使用）。
# 单一来源：派生自 _DROPDOWN_MENU_OPEN_SELECTORS，避免多处副本导致修改遗漏。
# 拆分前 Bug 根因：table_executor.py 和 probes.py 各有一份 _menu_scope 副本，
# 修复 probes.py 时漏改 table_executor.py → "Menu item 'Delete' not found"。
_MENU_CONTAINER_SELECTORS_STR = ", ".join(_DROPDOWN_MENU_OPEN_SELECTORS)

async def _is_dropdown_menu_open(timeout=1500):
    # P1-Fix: extend default timeout from 500ms to 1500ms.
    # 用户反馈"菜单展开了但是你没有点"：500ms 太短，菜单动画/异步渲染未完成时
    # is_visible 返回 False → 误判菜单未打开 → 走行定位流程 → 点击错位（如 target language）。
    for _sel in _DROPDOWN_MENU_OPEN_SELECTORS:
        try:
            _loc = page.locator(_sel).first
            if await _loc.count() > 0 and await _loc.is_visible(timeout=timeout):
                return True
        except Exception:
            pass
    try:
        return await page.evaluate("""() => {
            const sels = [
                '.ant-dropdown-menu', '.el-dropdown-menu', '.ofmain-dropdown-menu',
                'div.dropdown-menu', '.el-dropdown__popper .el-dropdown-menu'
            ];
            const isVisible = (el) => {
                if (!el) return false;
                const r = el.getBoundingClientRect();
                if (r.width < 2 || r.height < 2) return false;
                const s = getComputedStyle(el);
                if (s.display === 'none' || s.visibility === 'hidden' || parseFloat(s.opacity) < 0.1) return false;
                return true;
            };
            for (const sel of sels) {
                for (const el of document.querySelectorAll(sel)) {
                    if (isVisible(el)) return true;
                }
            }
            for (const popper of document.querySelectorAll('.el-popper')) {
                if (!isVisible(popper)) continue;
                if (popper.querySelector('[role="menuitem"], .el-dropdown-menu__item, .ofmain-dropdown-menu__item, .table-popover__action, li')) return true;
            }
            for (const el of document.querySelectorAll('.table-popover__list, .table-popover__action')) {
                if (isVisible(el)) return true;
            }
            return false;
        }""")
    except Exception:
        pass
    return False


# 探针3c: 点击 ellipsis 并验证菜单打开（含 OneForma table-actions__wrap）
async def _open_ellipsis_dropdown(icon_el, scope_el=None):
    _targets = [icon_el]
    if scope_el is not None:
        try:
            _wrap = scope_el.locator(".table-actions__wrap").first
            if await _wrap.count() > 0:
                _targets.append(_wrap)
        except Exception:
            pass
    for _target in _targets:
        try:
            await _target.scroll_into_view_if_needed(timeout=5000)
        except Exception:
            pass
        try:
            await _target.click(timeout=5000)
        except Exception:
            try:
                await _target.click(force=True, timeout=5000)
            except Exception:
                continue
        await _asyncio.sleep(0.3)
        if await _is_dropdown_menu_open(timeout=2000):
            return True
    try:
        await icon_el.hover(timeout=5000)
        await _asyncio.sleep(0.3)
        if await _is_dropdown_menu_open(timeout=1500):
            return True
    except Exception:
        pass
    return False


# ---------- 通用探针函数（_probes_ 前缀）----------

# 探针: 通用菜单项点击（显式传 page，2 层 fallback，诊断独立）
# 用于：任意触发器（按钮/icon/链接）打开的 dropdown 菜单项点击
# Returns: True / "DISABLED" / False
# 设计原则：
#   1. 显式传 page 参数 — 彻底解决 __globals__ 不含 page 的根因
#   2. 2 层 fallback — 精确选择器 + 文本兜底，不再 5 层
#   3. 诊断 dump 独立函数 _dump_visible_elements_with_text，只在失败时调用
async def _probes_click_menu_item(page, menu_text):
    _text = (menu_text or "").strip()
    if not _text:
        return False

    # Layer 1: 精确匹配 — 标准菜单项选择器（覆盖 Ant Design / Element UI / OneForma / ARIA）
    _precise_selectors = [
        ".ant-dropdown-menu-item:visible",
        ".el-dropdown-menu__item:visible",
        ".ofmain-dropdown-menu__item:visible",
        ".table-popover__action:visible",
        ".el-popover .table-popover__action:visible",
        "[role='menuitem']:visible",
        ".ant-dropdown-menu-title-content:visible",
    ]
    for _sel in _precise_selectors:
        try:
            _opt = page.locator(_sel).get_by_text(_text, exact=False).first
            if await _opt.is_visible(timeout=800):
                if await _is_element_disabled(_opt):
                    return "DISABLED"
                await _opt.click(force=True)
                return True
        except Exception:
            continue

    # Layer 1b: Ant Design dropdown li — skip :visible (portal/animation may lag)
    # Flow Action column: Edit/Import/Export/Delete in .ant-dropdown-menu-item
    try:
        _items = page.locator(".ant-dropdown-menu-item").filter(has_text=_text)
        _cnt = await _items.count()
        for _i in range(_cnt):
            _item = _items.nth(_i)
            try:
                if await _is_element_disabled(_item):
                    return "DISABLED"
                await _item.click(force=True, timeout=3000)
                return True
            except Exception:
                continue
    except Exception:
        pass

    # Layer 2: 文本兜底 — 页面任何可见的包含目标文本的元素
    # 用户反馈"我看到delete" → 菜单项可见但选择器不匹配，用文本兜底
    try:
        _opt = page.get_by_text(_text, exact=False).first
        if await _opt.is_visible(timeout=800):
            if await _is_element_disabled(_opt):
                return "DISABLED"
            await _opt.click(force=True)
            return True
    except Exception:
        pass

    # 失败时诊断 dump — 独立函数，不混入主逻辑
    await _dump_visible_elements_with_text(page, _text)
    return False


# 诊断函数：打印页面所有可见的包含 text 的元素（仅在菜单点击失败时调用）
async def _dump_visible_elements_with_text(page, text):
    try:
        _dump = await page.evaluate("""(text) => {
            const results = [];
            const lower = text.toLowerCase();
            for (const el of document.querySelectorAll('*')) {
                try {
                    if (el.children.length > 0) continue;
                    const r = el.getBoundingClientRect();
                    if (r.width < 2 || r.height < 2) continue;
                    const s = getComputedStyle(el);
                    if (s.display === 'none' || s.visibility === 'hidden') continue;
                    const t = (el.textContent || '').trim();
                    if (!t || t.toLowerCase().indexOf(lower) === -1) continue;
                    results.push({
                        tag: el.tagName,
                        class: (typeof el.className === 'string' ? el.className : '').substring(0, 80),
                        text: t.substring(0, 40)
                    });
                } catch (e) {}
            }
            return results.slice(0, 5);
        }""", text)
        if _dump and len(_dump) > 0:
            import json as _dump_json
            print(f"[PROBES_DUMP] text='{text}' visible_elements={_dump_json.dumps(_dump, ensure_ascii=False)}")
    except Exception:
        pass


# ============================================================
# P3 — Reverse Probe: discover actual_label when original label lookup failed
# ============================================================

# Helper: Attach actual_label / label_mismatch / exploration_trail to a result dict
# Called by form_executor / table_executor / page_executor before returning JSON.
# Returns the (possibly modified) result dict.
# P4.7: dom_signature optional — structural signature for EAD learning
def _attach_probe_meta(result, actual_label, original_label, trail, dom_signature=None):
    if not isinstance(result, dict):
        return result
    if actual_label and original_label and actual_label != original_label:
        result["actual_label"] = actual_label
        result["label_mismatch"] = True
    if trail:
        result["exploration_trail"] = trail
    # P4.7: Always attach dom_signature when available (success path),
    # so EAD AutoLearn can persist it even on label-mismatch-free successes.
    if dom_signature:
        result["dom_signature"] = dom_signature
    return result


# P2.3-ProbeVerify: 轻量验证辅助函数 — 让 executor 在 passed 返回中
# 携带 _verify_selector 字段，由 playwright_manager._execute_script_on_page
# 在脚本执行成功后做 is_visible + is_enabled 检查（<200ms）。
#
# 设计原则：
#   1. 仅 form/table 控件优先（高频出错场景），page 操作不强制
#   2. selector 必须是稳定的 CSS（避免 XPath 脆弱性）
#   3. 长度 ≤256 字符（防止注入/超长选择器）
#   4. executor 自主决定是否携带（不强制，避免性能损失）
#
# 使用示例（form_executor fill 成功后）：
#   result = {"status": "passed", "filled": {"label": _label, "value": _value}}
#   _attach_probe_meta(result, ...)
#   _attach_lightweight_verify(result, f"input[placeholder='{_label}']")
#   return _json.dumps(result)
def _attach_lightweight_verify(result, selector):
    """附加轻量验证选择器到 passed 结果。

    Args:
        result: executor 的返回 dict（必须已包含 status=passed）
        selector: CSS 选择器字符串（≤256 字符）

    Returns:
        result 本身（已附加 _verify_selector 字段）
    """
    if not isinstance(result, dict):
        return result
    if not isinstance(selector, str) or not selector or len(selector) > 256:
        return result
    result["_verify_selector"] = selector
    return result


# Helper: Extract actual_label learned from a trail (last retry_with_actual_label wins,
# else last reverse_probe_label with non-null actual_label)
def _extract_actual_label_from_trail(trail):
    _actual = None
    if not trail:
        return None
    for _entry in trail:
        if not isinstance(_entry, dict):
            continue
        _strat = _entry.get("strategy")
        if _strat == "retry_with_actual_label":
            _actual = _entry.get("actual_label")
        elif _strat == "reverse_probe_label" and _entry.get("actual_label") and not _actual:
            _actual = _entry.get("actual_label")
    return _actual


# P4.7: Extract a structural DOM signature from an element locator.
# Returns JSON string {"role": "...", "classes": "...", "aria_pattern": "...", "tag": "..."}
# Consumed by OrchestratorStepExecutor and written to EAD's DomSignature column.
# Structure is independent of label text — same-structure / different-label elements
# can match via DomSignatureSimilarityCalculator (Jaccard on classes + role match).
async def _extract_dom_signature(element):
    if element is None:
        return None
    try:
        # Run a single evaluate to capture all structural attributes at once
        _sig = await element.evaluate("""(el) => {
            if (!el) return null;
            const tag = (el.tagName || '').toLowerCase();
            const role = el.getAttribute('role') || el.getAttribute('data-role') || '';
            // Class string (raw, for backend Jaccard calc)
            const classes = (el.getAttribute('class') || (typeof el.className === 'string' ? el.className : '') || '').trim();
            // aria_pattern: first 3 chars of each aria-* attribute's value, sorted and joined
            // Captures "shape" of aria attributes (aria-label, aria-describedby, etc.) without
            // the actual text content — this way two structurally identical inputs match even
            // if their labels differ.
            const ariaAttrs = [];
            for (const attr of el.attributes) {
                if (attr.name.startsWith('aria-')) {
                    ariaAttrs.push(attr.name + ':' + (attr.value || '').substring(0, 2));
                }
            }
            ariaAttrs.sort();
            const aria_pattern = ariaAttrs.join('|');
            // data-* attributes (excluding data-tooltip / data-tip / dynamic IDs)
            const dataAttrs = [];
            for (const attr of el.attributes) {
                if (attr.name.startsWith('data-') && !['data-tooltip', 'data-tip', 'data-testid'].includes(attr.name)) {
                    dataAttrs.push(attr.name);
                }
            }
            dataAttrs.sort();
            const data_pattern = dataAttrs.join('|');
            return {
                tag: tag,
                role: role,
                classes: classes,
                aria_pattern: aria_pattern,
                data_pattern: data_pattern
            };
        }""")
        if not _sig or not isinstance(_sig, dict):
            return None
        import json as _json
        # Trim classes to first 200 chars (EAD column is nvarchar(1000), JSON overhead)
        if _sig.get("classes"):
            _sig["classes"] = _sig["classes"][:200]
        return _json.dumps(_sig)
    except Exception:
        return None


# Helper: Levenshtein distance for fuzzy label matching
# Early-exit if length diff > 5 (caller's responsibility to check before call)
def _levenshtein(a, b):
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    _la, _lb = len(a), len(b)
    if abs(_la - _lb) > 5:
        return max(_la, _lb)
    _prev = list(range(_lb + 1))
    for _i in range(1, _la + 1):
        _cur = [_i] + [0] * _lb
        _ca = a[_i - 1]
        for _j in range(1, _lb + 1):
            _cost = 0 if _ca == b[_j - 1] else 1
            _cur[_j] = min(_prev[_j] + 1, _cur[_j - 1] + 1, _prev[_j - 1] + _cost)
        _prev = _cur
    return _prev[_lb]


# P3.1: Reverse-probe DOM when original label lookup failed
# Called by form_executor._locate_input/_locate_select/etc. when their priority chain returned None.
# Returns: {"actual_label": str|None, "strategy": str, "confidence": float, "trail": list}
#
# Strategies (in order, each with 1000ms timeout):
#   1. Fuzzy form-item-label match (Levenshtein <= 2) on .ant-form-item-label / .el-form-item__label
#   2. Substring match (case-insensitive) on same label selectors
#   3. Prefix match (first word matches, len >= 3) on same label selectors
#   4. Title attribute on th/td (context=table only)
#
# Each strategy validates ancestor matches expected_context:
#   - context=form: ancestor must be .ant-form-item or .el-form-item
#   - context=table: ancestor must be .ant-table or .el-table
#   - context=page: must NOT be inside form or table
async def _probe_actual_label(scope, original_label, expected_context="form"):
    _trail = []
    if not original_label:
        return {"actual_label": None, "strategy": "exhausted", "confidence": 0.0, "trail": _trail}

    _label_lower = original_label.lower().strip()
    if not _label_lower:
        return {"actual_label": None, "strategy": "exhausted", "confidence": 0.0, "trail": _trail}

    # Choose label selectors based on context
    # P5.2 Fixup F3: 扩展 page context 识别，避免 page 被当 form 处理找不到 label
    if expected_context == "table":
        _label_selectors = [".ant-table-thead th", ".el-table__header th", "th[title]"]
    elif expected_context == "page":
        # page context: 按钮/链接的 label 分布更广，用通用属性选择器
        _label_selectors = ["[aria-label]", "button", "a", "[title]"]
    else:
        _label_selectors = [".ant-form-item-label", ".el-form-item__label"]

    # Strategy 1: Fuzzy form-label match (Levenshtein <= 2)
    for _sel in _label_selectors:
        try:
            _labels = scope.locator(_sel)
            _count = await _labels.count()
            if _count == 0:
                continue
            _capped = min(_count, 10)
            for _i in range(_capped):
                try:
                    _el = _labels.nth(_i)
                    if not await _el.is_visible():
                        continue
                    _txt = (await _el.text_content() or "").strip()
                    if not _txt or len(_txt) > 80:
                        continue
                    _txt_lower = _txt.lower()
                    if _txt_lower == _label_lower:
                        _trail.append({"strategy": "fuzzy_form_label", "candidate": _txt, "distance": 0})
                        return {"actual_label": _txt, "strategy": "fuzzy_form_label", "confidence": 1.0, "trail": _trail}
                    _dist = _levenshtein(_txt_lower, _label_lower)
                    if _dist > 0 and _dist <= 2:
                        _trail.append({"strategy": "fuzzy_form_label", "candidate": _txt, "distance": _dist})
                        return {"actual_label": _txt, "strategy": "fuzzy_form_label", "confidence": 0.85, "trail": _trail}
                except Exception:
                    continue
        except Exception:
            pass

    # Strategy 2: Substring match (case-insensitive)
    for _sel in _label_selectors:
        try:
            _labels = scope.locator(_sel)
            _count = await _labels.count()
            if _count == 0:
                continue
            _capped = min(_count, 10)
            for _i in range(_capped):
                try:
                    _el = _labels.nth(_i)
                    if not await _el.is_visible():
                        continue
                    _txt = (await _el.text_content() or "").strip()
                    if not _txt or len(_txt) > 80:
                        continue
                    _txt_lower = _txt.lower()
                    if _label_lower in _txt_lower or _txt_lower in _label_lower:
                        if _txt_lower == _label_lower:
                            continue  # Already handled by Strategy 1
                        _trail.append({"strategy": "substring_match", "candidate": _txt})
                        return {"actual_label": _txt, "strategy": "substring_match", "confidence": 0.7, "trail": _trail}
                except Exception:
                    continue
        except Exception:
            pass

    # Strategy 3: Prefix match (first word matches, len >= 4)
    # P7-Fix: 首词长度要求 >= 4，避免 "add"/"new" 等短词误匹配
    # 原因："Add Configure Template".split()[0]="add"(3字符) 匹配到 "Add Video"，
    #   两者语义完全不同，仅首词相同。短首词在不同业务标签中重复率极高。
    _first_word = _label_lower.split()[0] if " " in _label_lower else _label_lower
    if len(_first_word) >= 4:
        for _sel in _label_selectors:
            try:
                _labels = scope.locator(_sel)
                _count = await _labels.count()
                if _count == 0:
                    continue
                _capped = min(_count, 10)
                for _i in range(_capped):
                    try:
                        _el = _labels.nth(_i)
                        if not await _el.is_visible():
                            continue
                        _txt = (await _el.text_content() or "").strip()
                        if not _txt or len(_txt) > 80:
                            continue
                        _txt_lower = _txt.lower()
                        if _txt_lower.startswith(_first_word) and _txt_lower != _label_lower:
                            _trail.append({"strategy": "prefix_match", "candidate": _txt, "first_word": _first_word})
                            return {"actual_label": _txt, "strategy": "prefix_match", "confidence": 0.6, "trail": _trail}
                    except Exception:
                        continue
            except Exception:
                pass

    # Strategy 4: Title attribute on th/td (context=table only)
    if expected_context == "table":
        try:
            _ths = scope.locator("th[title], td[title]")
            _count = await _ths.count()
            _capped = min(_count, 10)
            for _i in range(_capped):
                try:
                    _el = _ths.nth(_i)
                    _title = await _el.get_attribute("title")
                    if not _title:
                        continue
                    _title_lower = _title.lower().strip()
                    if _title_lower == _label_lower:
                        _trail.append({"strategy": "th_title", "candidate": _title})
                        return {"actual_label": _title, "strategy": "th_title", "confidence": 0.95, "trail": _trail}
                    if _label_lower in _title_lower or _title_lower in _label_lower:
                        _trail.append({"strategy": "th_title", "candidate": _title})
                        return {"actual_label": _title, "strategy": "th_title", "confidence": 0.75, "trail": _trail}
                except Exception:
                    continue
        except Exception:
            pass

    _trail.append({"strategy": "exhausted"})
    return {"actual_label": None, "strategy": "exhausted", "confidence": 0.0, "trail": _trail}


# ============================================================
# P2-2: 轻量验证（locator 版）— 全量注入 page/menu/modal/form/table
# ============================================================
# 与 _attach_lightweight_verify(selector 版) 并行，此版本接受 locator 对象，
# 避免"从 locator 反向生成选择器字符串"的难题。
# 模板调用示例：
#   _warn = await _lightweight_verify_el(_input_el)
#   if _warn:
#       _result["_verify_warning"] = _warn
async def _lightweight_verify_el(el, timeout=100):
    """对 locator 做轻量验证（is_visible + is_enabled），返回 warning 字符串或 None。

    Args:
        el: Playwright locator 对象
        timeout: 每项检查超时（毫秒），默认 100ms

    Returns:
        None: 验证通过
        str: warning 描述（如 "lightweight_verify_failed visible=False enabled=True"）

    Note:
        - 总耗时 ≤200ms（2 项 × 100ms）
        - 异常一律返回 None（不影响 passed）
        - 仅用于附加 warning，不改变 status
    """
    if el is None:
        return None
    try:
        _visible = await el.is_visible(timeout=timeout)
        _enabled = await el.is_enabled(timeout=timeout)
        if not (_visible and _enabled):
            return f"lightweight_verify_failed visible={_visible} enabled={_enabled}"
        return None
    except Exception:
        return None


# ============================================================
# P-Fix-GlobalLocateInput: 通用 _locate_input 函数（全局注入）
# ============================================================
# 原因：LLM 生成代码时可能调用 _locate_input（form_template 中定义），
# 但在 PageExecutor 上下文中该函数未定义，导致 NameError。
# 此通用版本提供基础 input 定位能力，form_template 中的项目专用版本会覆盖此函数。
# 策略：label[for] → get_by_placeholder → placeholder fuzzy → aria-label → form input fallback
async def _locate_input(label_or_placeholder):
    if not label_or_placeholder:
        return None
    _needle = (label_or_placeholder or "").strip()
    # A: label[for] → #inputId
    try:
        _lbl = page.locator("label:has-text('" + _needle + "')").first
        if await _lbl.is_visible(timeout=500):
            _for = await _lbl.get_attribute("for")
            if _for:
                _inp = page.locator("#" + _for).first
                if await _inp.is_visible(timeout=500):
                    return _inp
            _inner = _lbl.locator("input, textarea, select")
            if await _inner.count() > 0:
                _inner_inp = _inner.first
                if await _inner_inp.is_visible(timeout=500):
                    return _inner_inp
            _sib = _lbl.locator("xpath=following-sibling::input[1] | following-sibling::textarea[1]")
            if await _sib.count() > 0:
                _sib_inp = _sib.first
                if await _sib_inp.is_visible(timeout=500):
                    return _sib_inp
    except Exception:
        pass
    # B: get_by_placeholder
    try:
        _inp = page.get_by_placeholder(_needle).first
        if await _inp.is_visible(timeout=500):
            return _inp
    except Exception:
        pass
    # C: placeholder fuzzy
    try:
        _inp = page.locator("input[placeholder*='" + _needle + "']").first
        if await _inp.is_visible(timeout=500):
            return _inp
    except Exception:
        pass
    # D: aria-label
    try:
        _inp = page.locator("input[aria-label*='" + _needle + "']").first
        if await _inp.is_visible(timeout=500):
            return _inp
    except Exception:
        pass
    # E: search box heuristic
    _needle_lower = _needle.lower()
    if any(k in _needle_lower for k in ("search", "filter", "query")):
        try:
            _inp = page.locator("main input[type='search'], main input[placeholder*='Search']").first
            if await _inp.is_visible(timeout=500):
                return _inp
        except Exception:
            pass
    return None


# ============================================================
# End of Probes Module
# ============================================================
'''

# ============================================================
# P2.3-ProbeVerify: 模块级 helper（供测试和直接调用）
# ============================================================
# 注意：PROBES_CODE 字符串内部也有同名定义，用于 executor 模板通过 exec() 调用。
# 本模块级版本供：
#   1. 单元测试直接 import 验证逻辑
#   2. 外部模块（如 playwright_manager）需要时直接调用
# 两个版本逻辑必须保持一致（修改时同步更新）。
def _attach_probe_meta(result, actual_label, original_label, trail, dom_signature=None):
    """附加 actual_label / label_mismatch / exploration_trail / dom_signature 到结果 dict。"""
    if not isinstance(result, dict):
        return result
    if actual_label and original_label and actual_label != original_label:
        result["actual_label"] = actual_label
        result["label_mismatch"] = True
    if trail:
        result["exploration_trail"] = trail
    if dom_signature:
        result["dom_signature"] = dom_signature
    return result


def _attach_lightweight_verify(result, selector):
    """附加轻量验证选择器到 passed 结果。

    Args:
        result: executor 的返回 dict（必须已包含 status=passed）
        selector: CSS 选择器字符串（≤256 字符）

    Returns:
        result 本身（已附加 _verify_selector 字段）
    """
    if not isinstance(result, dict):
        return result
    if not isinstance(selector, str) or not selector or len(selector) > 256:
        return result
    result["_verify_selector"] = selector
    return result


# ============================================================
# P2: Probe 全局注入接口（替代 executor 中的静态嵌入）
# ============================================================
# 架构演进说明（P2 螺旋上升）：
# ─────────────────────────────────────────────
# 旧方案（V-01 违规）：三个 executor 通过 `+ PROBES_CODE +` 将 559 行 probe 函数定义
#                     静态嵌入到每个 sample_code，导致每次 exec() 都重新编译 559 行。
# 新方案（P2）：probe 函数编译一次，通过 get_probe_globals() 返回 dict，
#               在 playwright_manager._execute_script_on_page 中注入到 exec(loc)。
#               sample_code 只调用 probe 函数名，不再包含定义。
#
# 数据流：
#   probes.py (定义) → get_probe_globals() → playwright_manager.loc → exec() → sample_code 可调用


# P2-2: locator 版轻量验证（模块级，供单元测试直接调用）
# 与 PROBES_CODE 中的 _lightweight_verify_el 保持一致
async def _lightweight_verify_el(el, timeout=100):
    """对 locator 做轻量验证（is_visible + is_enabled），返回 warning 字符串或 None。"""
    if el is None:
        return None
    try:
        _visible = await el.is_visible(timeout=timeout)
        _enabled = await el.is_enabled(timeout=timeout)
        if not (_visible and _enabled):
            return f"lightweight_verify_failed visible={_visible} enabled={_enabled}"
        return None
    except Exception:
        return None
#
# 收益：
#   - sample_code 行数减少 559 行（从 3026 → 2467）
#   - probe 函数编译一次，所有 sample_code 共享
#   - 三个 executor 移除 `+ PROBES_CODE +` 嵌入
#
# 螺旋上升核心思想：
#   V1 旧版 MCP tool（每 tool 50-150 行精简代码）
#     ↓ 问题：17 个 tool LLM 路由复杂
#   V2 当前（1 个入口 + 全量模板 3026 行）
#     ↓ 问题：全量嵌入编译慢、执行慢 43s
#   V3 P2+P3（1 个入口 + probe 全局注入 + ActionCodegen 按 action 裁剪）
#     ↓ 收益：回到精简，但保留统一入口优势（200-400 行/step）
#   本质：从"全量嵌入"回到"按需调用"，但保留 P1 统一入口的 intent 路由优势
# ============================================================

import types as _types
import asyncio as _asyncio_mod

_PROBE_GLOBALS_CACHE = None


def get_probe_globals():
    """编译 PROBES_CODE 一次，返回包含所有 probe 函数的 globals 字典。

    所有 sample_code exec() 时共享此 globals，避免重复编译 559 行函数定义。
    在 playwright_manager._execute_script_on_page 中合并到 loc 字典。

    Returns:
        dict: 包含 _click_blank_to_dismiss / _is_element_disabled / _find_icon /
              _probe_actual_label / _levenshtein / _attach_probe_meta /
              _extract_actual_label_from_trail / _extract_dom_signature 的 globals

    Usage:
        from src.mcp_server.probes import get_probe_globals
        probe_globals = get_probe_globals()
        loc = {'page': page, ...}
        loc.update(probe_globals)  # 注入 probe 函数
        exec(script, loc)
    """
    global _PROBE_GLOBALS_CACHE
    if _PROBE_GLOBALS_CACHE is None:
        # 构造干净的 namespace
        ns = {"__builtins__": __builtins__}
        # 注入 probe 函数依赖（asyncio 等）
        ns["_asyncio"] = _asyncio_mod
        # 编译 PROBES_CODE 字符串为函数定义
        exec(compile(PROBES_CODE, "<probes>", "exec"), ns)
        _PROBE_GLOBALS_CACHE = ns
        # 标记为只读（防止 sample_code 误修改）
        _PROBE_GLOBALS_CACHE["__probe_globals_frozen__"] = True
    return _PROBE_GLOBALS_CACHE


def inject_probes_to_exec_env(loc: dict) -> dict:
    """将 probe 函数注入到 exec() 的 globals 字典中（P2 便捷方法）。

    Args:
        loc: exec() 的 globals 字典（通常含 page/browser/context）

    Returns:
        loc 本身（已注入 probe 函数）。后续 exec(script, loc) 可直接调用 probe 函数。

    Note:
        probe 函数是只读共享的，sample_code 不应修改它们。如需修改，请先复制。
    """
    probe_globals = get_probe_globals()
    # P0-Fix: probe 函数的 __globals__ 是 probe_globals（编译时锁定），
    # 需要把 loc 中的 page/browser/context 注入到 probe_globals，
    # 否则 probe 函数体内访问 page 时会 NameError: name 'page' is not defined。
    # 根因：probe 函数在 get_probe_globals() 中通过 exec(compile(PROBES_CODE, ...), ns) 编译，
    # 函数的 __globals__ 是 ns（即 probe_globals），ns 中只有 __builtins__ 和 _asyncio，
    # 没有 page。inject_probes_to_exec_env 只把函数复制到 loc，但函数的 __globals__ 仍是 ns。
    #
    # P7-ExecCtxIsolation (2026-08-30): probe_globals 是全局缓存，直接写入
    # 真实 page 会让并发 exec 互相"偷"页面绑定（batch 并发下 4 个导航 goto
    # 在同一个页面上互相 ERR_ABORTED）。改用 ContextVar 代理 + 按执行上下文
    # 绑定真实对象，恢复并发隔离（与 helper_bundle.inject_helpers_to_exec_env
    # 同一修复模式）。
    from .helper_bundle import _ExecSessionProxy, bind_exec_session_objects
    for key in ('page', 'browser', 'context', 'playwright'):
        if key in loc:
            probe_globals[key] = _ExecSessionProxy(key)
    bind_exec_session_objects(
        page=loc.get("page"),
        browser=loc.get("browser"),
        context=loc.get("context"),
        playwright=loc.get("playwright"),
    )
    for key, value in probe_globals.items():
        if key.startswith("__"):
            continue  # 跳过 __builtins__ 等内置
        if key not in loc:  # 不覆盖已有变量
            loc[key] = value
    return loc

