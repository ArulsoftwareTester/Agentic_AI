# MCPPlaywright Locator Resolver — 懒打分定位策略

> Version: 2.1 | Date: 2026-07-02 | Status: Review

> Review Feedback (DeepSeek): ✅ 设计正确，可执行。3 个细节已采纳：
> 1. `expected_context` 根据 root 类型动态判断（form/page）
> 2. `label_requires_modal` 保持项目专属配置（硬编码关键词，非通用规则）
> 3. 候选收集补充 `aria-labelledby` 策略（现有 P2，原 Spec 遗漏）

---

## 1. Context & Problem

### 1.1 Current State

当前 `_locate_input`（[flow/form_template.py.tpl:120](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/projects/flow/templates/form_template.py.tpl#L120)）采用 **优先级链式策略**（first-match-wins）：
8 个 priority 逐个 try-except，第一个 `is_visible` 通过即返回。

### 1.2 Why Change

**核心缺陷**：链式策略不知道页面还有几个候选，first-match 不一定是 best-match。

**实际案例**（runGuid=2b62a17c，2026-07-02 16:08:43）：
Create Project modal 打开时，"Project Name" 同时匹配：
- modal 内的 input（正确目标）
- 页面级搜索框（错误目标）

链式策略先命中页面级 input → `_guard_modal_form_field` 事后拦截 → 报 `modal_scope_guard` → MCP 工具失败 → 降级 LLM → LLM 用 `label:has-text` 返回 label → fill 失败。

### 1.3 Target State

**懒打分策略**：候选收集 → 按数量分流。

```
[1] 收集所有候选（遍历现有策略，不提前返回）
    │
    ├─ N == 0 → probe 兜底 / 返回 None
    │
    ├─ N == 1 → 直接返回（90%+ 场景，零打分）
    │
    └─ N >= 2 → 简单规则过滤选最优（歧义场景）
                │
                ├─ 规则 1: modal 打开时，优先 in_modal 的候选
                ├─ 规则 2: action=fill 时，优先 input/textarea，排除 label
                └─ 规则 3: 同分则按 strategy 优先级（label_for > get_by_label > placeholder）
```

**设计原则**：
- 单候选零开销（90%+ 场景）
- 多候选用简单规则，不用 5 维度打分
- 保留 modal 兜底硬拦截作为安全网

---

## 2. Call Site Inventory

### 2.1 被改造函数

| # | 文件:行 | 函数 | 当前策略数 |
|---|---------|------|-----------|
| 1 | flow/form_template.py.tpl:120 | `_locate_input` | 8 priority |
| 2 | flow/form_template.py.tpl:276 | `_locate_select` | 7 strategy |
| 3 | flow/form_template.py.tpl:713 | `_locate_button` | 多 strategy |
| 4 | flow/form_template.py.tpl:868 | `_locate_radio_or_checkbox` | 多 strategy |
| 5 | flow/form_template.py.tpl:1216 | `_guard_modal_form_field` | 事后拦截 |

### 2.2 调用点（flow 模板，36 处）

调用模式统一：先 `_form` 内调用，失败扩大到 `page` 级再调用（双次调用）。见 [flow/form_template.py.tpl:1597-1600](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/projects/flow/templates/form_template.py.tpl#L1597)。

### 2.3 重复实现

- flow/form_template.py.tpl（最完整）
- oneforma/form_template.py.tpl（重复实现）
- intune/form_template.py.tpl（无独立实现）

---

## 3. Phased Migration Plan

> Core Principle: Each phase is independently deployable and rollback-safe.
> RunFromStart MUST NOT fail at any phase.

### Phase P1: 改造 _locate_input（Critical）

**Goal**: 解决 Project Name case 失败，验证懒打分策略。

**新增文件** `src/mcp_server/locator_resolver.py`：

```python
# 极简实现：候选收集 + 懒打分

async def resolve_input(root, page, label, placeholder, action, modal_is_open, label_requires_modal):
    """懒打分定位 input。返回 (element, trail) 或 (None, trail)。"""
    _trail = []

    # 判断 root 类型，用于 probe 的 expected_context（DeepSeek 反馈#1）
    _is_page_root = root is page
    _probe_ctx = "page" if _is_page_root else "form"

    # === 阶段 1: 收集候选（遍历现有策略，不提前返回）===
    _candidates = []  # [(element, strategy, element_type), ...]

    if label:
        # 策略 A: label[for] → #inputId（对应现有 P1）
        try:
            _label_el = root.locator(f"label:has-text('{label}')").first
            if await _label_el.is_visible(timeout=500):
                _for_attr = await _label_el.get_attribute("for")
                if _for_attr:
                    _input = page.locator(f"#{_for_attr}").first
                    if await _input.is_visible(timeout=500):
                        _candidates.append((_input, "label_for", "input"))
        except Exception:
            pass

        # 策略 B: aria-labelledby（对应现有 P2，DeepSeek 反馈#3 补充）
        try:
            _input = root.locator(f"[aria-labelledby]:has-text('{label}')").first
            if await _input.is_visible(timeout=500):
                _candidates.append((_input, "aria_labelledby", "input"))
        except Exception:
            pass

        # 策略 C: ant-form-item-label → form-item 内 input（对应现有 P3）
        try:
            _label_el = root.locator(".ant-form-item-label").get_by_text(label, exact=False).first
            if await _label_el.is_visible(timeout=500):
                _form_item = _label_el.locator(_XPATH_UP_ANT_FORM_ITEM)
                _input = _form_item.locator("input, textarea").first
                if await _input.is_visible(timeout=500):
                    _candidates.append((_input, "ant_form_item", "input"))
        except Exception:
            pass

        # 策略 D: el-form-item__label → form-item 内 input（对应现有 P4）
        try:
            _label_el = root.locator(".el-form-item__label").get_by_text(label, exact=False).first
            if await _label_el.is_visible(timeout=500):
                _form_item = _label_el.locator(_XPATH_UP_EL_FORM_ITEM)
                _input = _form_item.locator("input, textarea").first
                if await _input.is_visible(timeout=500):
                    _candidates.append((_input, "el_form_item", "input"))
        except Exception:
            pass

        # 策略 E: get_by_label（对应现有 P6，Playwright 原生语义化）
        try:
            _input = root.get_by_label(label).first
            if await _input.is_visible(timeout=500):
                _candidates.append((_input, "get_by_label", "input"))
        except Exception:
            pass

    if placeholder:
        # 策略 F: placeholder 匹配（对应现有 P5）
        try:
            _input = root.locator(f"input[placeholder*='{placeholder}'], textarea[placeholder*='{placeholder}']").first
            if await _input.is_visible(timeout=500):
                _candidates.append((_input, "placeholder", "input"))
        except Exception:
            pass

    _trail.append({"stage": "collect", "count": len(_candidates)})

    # === 阶段 2: 按数量分流（懒打分核心）===

    # N == 0 → probe 兜底
    if not _candidates:
        if label:
            # DeepSeek 反馈#1: expected_context 根据 root 类型动态判断
            _probe = await _probe_actual_label(root, label, expected_context=_probe_ctx)
            _trail.append({"stage": "probe", "result": _probe, "probe_ctx": _probe_ctx})
            _actual = _probe.get("actual_label")
            if _actual and _actual != label:
                _el, _t = await resolve_input(root, page, _actual, placeholder, action,
                                              modal_is_open, label_requires_modal)
                if _el:
                    _trail.append({"stage": "retry_with_actual_label", "actual": _actual})
                    return _el, _trail
        return None, _trail

    # N == 1 → 直接返回（快速路径，90%+ 场景）
    if len(_candidates) == 1:
        _el, _strategy, _ = _candidates[0]
        # 仅 modal 场景做兜底硬拦截
        if label_requires_modal and modal_is_open:
            if not await _is_inside_modal_el(_el):
                return None, _trail + [{"stage": "fast_path_blocked", "reason": "outside modal"}]
        _trail.append({"stage": "fast_path", "strategy": _strategy})
        return _el, _trail

    # N >= 2 → 简单规则过滤（歧义路径）
    _filtered = _candidates

    # 规则 1: modal 打开时，优先 in_modal 的候选
    if label_requires_modal and modal_is_open:
        _in_modal = []
        for _el, _strategy, _type in _filtered:
            try:
                if await _is_inside_modal_el(_el):
                    _in_modal.append((_el, _strategy, _type))
            except Exception:
                pass
        if _in_modal:
            _filtered = _in_modal

    # 规则 2: action=fill 时，排除 label 元素，优先 input/textarea
    if action in ("fill", "clear"):
        _inputs_only = [c for c in _filtered if c[2] in ("input", "textarea")]
        if _inputs_only:
            _filtered = _inputs_only

    # 规则 3: 同分则按 strategy 优先级（对应现有 priority 顺序）
    _priority = {"label_for": 0, "aria_labelledby": 1, "ant_form_item": 2,
                 "el_form_item": 3, "get_by_label": 4, "placeholder": 5}
    _filtered.sort(key=lambda c: _priority.get(c[1], 99))

    _top = _filtered[0]
    _trail.append({"stage": "decide", "strategy": _top[1],
                   "candidates": [{"strategy": c[1]} for c in _candidates]})
    return _top[0], _trail
```

**改造 `_locate_input`**（薄包装）：

```python
async def _locate_input(form_type, form, label, placeholder, trail=None):
    from mcp_server.locator_resolver import resolve_input
    _root = form if form_type != "page" else page
    _el, _t = await resolve_input(
        root=_root, page=page, label=label, placeholder=placeholder,
        action="fill",  # 由调用方传入更精确
        modal_is_open=await _modal_is_open(),
        label_requires_modal=_label_requires_create_project_modal(label) if label else False,
    )
    if trail is not None:
        trail.extend(_t)
    return _el
```

**Changes**:
| File | Change |
|------|--------|
| `src/mcp_server/locator_resolver.py` | **新建**：`resolve_input` 函数，候选收集 + 懒打分 |
| `flow/form_template.py.tpl:120-274` | `_locate_input` 改为薄包装 |
| `flow/form_template.py.tpl:1597-1601` | 移除双次调用（resolver 内部已覆盖 form + page） |

**Verification**:
- [ ] `_locate_input` 签名不变，调用方零改动
- [ ] Project Name case 重跑：选中 modal 内 input，status=passed
- [ ] 现有 fill case 回归：无新增 failed
- [ ] 单次定位耗时 < 3 秒

**Rollback**: 删除 `locator_resolver.py`，还原 `_locate_input` 到 8-priority 链式实现。

**RunFromStart Impact**: ✅ None — 签名兼容。

---

### Phase P2: 改造 _locate_select / _locate_button / _locate_radio_or_checkbox（High）

**Goal**: 其余 3 个 `_locate_*` 函数接入 resolver，统一懒打分策略。

**Changes**:
| File | Change |
|------|--------|
| `locator_resolver.py` | 新增 `resolve_select` / `resolve_button` / `resolve_radio` |
| `flow/form_template.py.tpl:276-498` | `_locate_select` 改为薄包装 |
| `flow/form_template.py.tpl:713-866` | `_locate_button` 改为薄包装 |
| `flow/form_template.py.tpl:868-925` | `_locate_radio_or_checkbox` 改为薄包装 |

**Verification**:
- [ ] 下拉框/按钮/单选多选 case 通过

**Rollback**: 还原 3 个函数到链式实现。

**RunFromStart Impact**: ⚠️ 低风险 — 需回归验证。

---

### Phase P3: modal_scope_guard 转为 resolver 内规则（High）

**Goal**: 移除 `_guard_modal_form_field` 的事后拦截，in_modal 检查由 resolver 内规则 1 处理。

> **关于 `label_requires_modal` 的通用化（DeepSeek 反馈#2）**：
> 现有 `_label_requires_create_project_modal` 是**项目专属硬编码**（11 个关键词：
> project name / vendor / due date / tm name 等），语义就是"Create Project modal 字段"。
> 保持现状，不通用化——因为通用规则会误判（如列表页搜索框也含 "project name"）。
> resolver 只调用该函数，不修改其逻辑。其他项目（oneforma/intune）若有类似需求，
> 各自实现专属的 `label_requires_xxx_modal` 函数。

**Changes**:
| File | Change |
|------|--------|
| `flow/form_template.py.tpl:1216-1240` | `_guard_modal_form_field` 降级为只检查 modal 是否打开（closed_guard） |
| `flow/form_template.py.tpl:1603-1606` | 移除 `_guard_modal_form_field(_label, _input_el)` 调用 |

**Verification**:
- [ ] modal 关闭时操作 modal 字段 → 报 `modal_closed_guard`（保留）
- [ ] modal 打开时定位到 modal 外元素 → resolver 内规则 1 过滤
- [ ] 无 `modal_scope_guard` 错误出现

**Rollback**: 恢复 `_guard_modal_form_field` 的 scope 检查。

**RunFromStart Impact**: ✅ None — guard 行为等价。

---

### Phase P4: 同步 oneforma / intune 模板（Medium）

**Goal**: oneforma 和 intune 的 `_locate_*` 接入同一 resolver，消除重复实现。

**Changes**:
| File | Change |
|------|--------|
| `oneforma/form_template.py.tpl` | `_locate_*` 改为薄包装 |
| `intune/form_template.py.tpl` | 同步改造（若有独立实现） |

**Verification**:
- [ ] OneForma / Intune 表单 case 通过

**Rollback**: 还原模板。

**RunFromStart Impact**: ⚠️ 中风险 — 跨项目回归。

---

## 4. Execution Order & Dependencies

```
Phase P1 ──→ Phase P2 ──→ Phase P3 ──→ Phase P4
(resolver   (select/       (guard       (同步
 + input)    button)        转规则)      oneforma)
```

P3 可与 P2 并行。P4 必须在 P1-P3 稳定后进行。

---

## 5. Risk Matrix

| Phase | Risk | Mitigation | Rollback | Complexity |
|-------|------|------------|----------|------------|
| P1 | 候选收集遗漏策略 | 覆盖现有 8 priority 的所有选择器 | 还原 `_locate_input` | 🟡 |
| P1 | 多候选规则选错 | 规则基于实际 case 调优 | 调整规则优先级 | 🟢 |
| P2 | select/button 策略不完整 | 参照 P1 全覆盖 | 还原各函数 | 🟡 |
| P3 | guard 移除后误操作 | resolver 规则 1 保留 in_modal 过滤 | 恢复 guard | 🟢 |
| P4 | 跨项目选择器差异 | 逐项目验证 | 还原模板 | 🟡 |

---

## 6. Verification Checklist

### Phase P1
- [ ] `locator_resolver.py` 创建，`resolve_input` 可导入
- [ ] `_locate_input` 签名不变
- [ ] Project Name case：选中 modal 内 input，passed
- [ ] 现有 fill case 回归：无新增 failed
- [ ] 单次定位 P95 < 3 秒

### Phase P2
- [ ] select/button/radio case 通过

### Phase P3
- [ ] modal 关闭 → `modal_closed_guard`
- [ ] modal 打开 + modal 外元素 → resolver 规则 1 过滤
- [ ] 无 `modal_scope_guard` 错误

### Phase P4
- [ ] OneForma / Intune case 通过

---

## 7. Files Changed Summary

### Modified
| File | Phase | Change Type |
|------|-------|-------------|
| `flow/form_template.py.tpl` | P1 | `_locate_input` 改为薄包装 + 移除双次调用 |
| `flow/form_template.py.tpl` | P2 | `_locate_select` / `_locate_button` / `_locate_radio_or_checkbox` 改为薄包装 |
| `flow/form_template.py.tpl` | P3 | `_guard_modal_form_field` 降级 + 移除调用 |
| `oneforma/form_template.py.tpl` | P4 | `_locate_*` 改为薄包装 |
| `intune/form_template.py.tpl` | P4 | 同步改造 |

### Created
| File | Phase |
|------|-------|
| `src/mcp_server/locator_resolver.py` | P1 |

---

## 8. 性能保障

### 8.1 当前瓶颈

| 操作 | 耗时 | 原因 |
|------|------|------|
| `_locate_input` 最坏路径 | 12 秒 | 8 priority × `is_visible(1500ms)` |
| 双次调用（form + page） | ×2 = 24 秒 | fill 分支先 form 再 page |

### 8.2 懒打分性能

| 路径 | 场景占比 | 耗时 | 说明 |
|------|---------|------|------|
| **N == 1 快速路径** | 90%+ | 5 策略 × 500ms = **2.5 秒** | 单候选直接返回，零打分 |
| **N >= 2 歧义路径** | < 10% | 2.5 秒 + 规则过滤 < 100ms | 仅歧义场景才过滤 |
| **N == 0 probe 路径** | < 5% | 2.5 秒 + probe ≈ 4 秒 | 兜底，罕见 |

**对比**：当前最坏 24 秒 → 改造后 P95 < 3 秒（90% 走快速路径）。

### 8.3 性能红线

- 单次 `resolve_input` P95 < 3 秒
- 50 轮监控期间无 timeout 报警

---

## 9. 数据流闭环

```
[1] Case 执行
    ▼
[2] OrchestratorStepExecutor (C#) — MCP 工具优先 → 降级 LLM
    ▼
[3] MCP 工具调用 (fill_input)
    ▼
[4] form_template.py.tpl — _action == "fill"
    ▼
[5] _locate_input (薄包装) → locator_resolver.resolve_input
    │
    ├─ [5a] 收集候选（5 策略，不提前返回）
    │
    ├─ [5b] N == 0 → probe 兜底 → 重试
    ├─ [5c] N == 1 → 直接返回（90%+ 场景，零打分）
    └─ [5d] N >= 2 → 规则过滤（in_modal 优先 + input 优先 + strategy 优先级）
    │
    ▼
[6] element 存在 → scroll + fill → passed
    │  element 为 None → trail + probe_meta → failed
    ▼
[7] MCP 工具返回 failed → 降级 LLM
    ▼
[8] LLM 生成脚本 (prompt 已修复：禁止 label:has-text) → get_by_label → 执行
```

**闭环验证点**：
- [5a] 候选收集覆盖所有现有策略
- [5c] 单候选场景零打分
- [5d] 多候选场景规则选出正确目标（如 Project Name modal 内 input）
- [5c/5d] modal 兜底硬拦截保留安全性
- [8] LLM 降级路径 prompt 已修复

---

*End of Document — Status: Draft*
