# MCPPlaywright ActualResult Intelligence Spec

> Version: 1.1 | Date: 2026-07-06 | Status: Draft

---

## 1. Context & Problem

### 1.1 Current State

ActualResult 数据链路：

```
MCP Python (executor)  →  Backend StepExecutor (passthrough)  →  DB RunResult.ActualResult  →  Frontend decodeActualResult + formatL1Verify  →  UI
```

**MCP 端返回**（已包含丰富执行情况字段）：

| Action | Returned JSON Example | Source File |
|--------|----------------------|-------------|
| fill   | `{"status":"passed","filled":{"label":"Search By Project Name","value":"'HQ Job'-1783293641"}}` | [form_template.py.tpl L1477](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/projects/oneforma/templates/form_template.py.tpl#L1477) |
| click  | `{"status":"passed","clicked":{"button":"Search"}}` | [page_template.py.tpl L1651](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/projects/oneforma/templates/page_template.py.tpl#L1651) |
| click link | `{"status":"passed","clicked":{"text":"Jobs"},"nav_transition":{"url_before":"...","url_after":"...","changed":true}}` | [table_template.py.tpl L1017](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/projects/flow/templates/table_template.py.tpl#L1017) |
| checkbox | `{"status":"passed","clicked":{"type":"checkbox","row":"3"}}` | [table_template.py.tpl L1110](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/projects/flow/templates/table_template.py.tpl#L1110) |
| date   | `{"status":"passed","filled":{"label":"Start Date","value":"2026-07-06","via":"today_btn+ok_btn"}}` | [form_template.py.tpl L1405](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/projects/oneforma/templates/form_template.py.tpl#L1405) |
| failed | `{"status":"failed","error":"Element not found: ..."}` | multiple |
| warning | `{"status":"warning","error":"Click succeeded but URL did not change"}` | [table_template.py.tpl L782](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightCMP/src/mcp_server/projects/flow/templates/table_template.py.tpl#L782) |

**后端 StepExecutor**：直接 Base64 编码 MCP 返回的 JSON，写入 RunResult.ActualResult。无加工。
- Source: [OrchestratorStepExecutor.cs L2468-2486](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/OrchestratorStepExecutor.cs#L2468)

**前端**：
1. [decodeActualResult.ts L21-44](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/utils/decodeActualResult.ts#L21)：解码 Base64，仅提取 `status/error/warning/_l1_verify/_l1_root_cause`，**丢弃了 `clicked/filled/selected/nav_transition/via` 等执行情况字段**。
2. [decodeActualResult.ts L66-104 (formatL1Verify)](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/utils/decodeActualResult.ts#L66)：仅把 `stepAction`（如 "Click 'Search'"）做动词过去式转换（"clicked 'Search'"），**未消费 actualResult 中的执行情况字段**。
3. [RunResultsPanel.tsx L347-410](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/pages/SiteDetail/commponents/testCasePage/RunResultsPanel.tsx#L347)：Pass 时显示 `l1Label || decoded.warning || 'action completed'`，Fail 时显示 `decoded.errorMessage`。

### 1.2 Why Change

**问题表现**：
- fill 步骤执行后，actualResult 包含 `filled.value="'HQ Job'-1783293641"`，但 UI 显示的是 `stepAction` 的过去式（"input 'Search By Project Name'"），**用户看不到实际填入的值**。
- click link 步骤执行后，actualResult 包含 `nav_transition.url_after`，但 UI 只显示 `stepAction` 的过去式，**用户看不到 URL 跳转结果**。
- warning 步骤（click 成功但 URL 未变）时，UI 只显示 "action completed"，**用户看不到 warning 详情**。
- checkbox/date/selected 等场景同理，执行情况字段全部被丢弃。

**量化影响**：
- 6 类执行情况字段（clicked/filled/selected/nav_transition/via/warning）被丢弃
- UI 展示的事实描述准确度低，用户诊断 case 失败时需要查后端日志

### 1.3 Target State

**目标展示**：

| Step Action | Current UI | Target UI |
|-------------|------------|-----------|
| Click 'Search' button | `clicked 'Search' button` | `clicked button 'Search'` |
| Fill 'Project Name' input | `input 'Project Name'` | `filled input 'Project Name' with "'HQ Job'-1783293641"` |
| Click 'Jobs' link | `clicked 'Jobs' link` | `clicked link 'Jobs', URL → /jobs` |
| Select status 'Active' | `select status 'Active'` | `selected 'Active' from dropdown` |
| Checkbox row 3 | `check checkbox in row 3` | `checked checkbox in row 3` |
| Warning (URL not changed) | `action completed` | `⚠️ clicked link 'Jobs', URL unchanged (warning)` |

---

## 2. Call Site Inventory

### 2.1 Backend Consumers

| # | File | Line | Usage Category | Migration Strategy |
|---|------|------|----------------|-------------------|
| 1 | [OrchestratorStepExecutor.cs L2468-2486](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/OrchestratorStepExecutor.cs#L2468) | L2468-2486 | ActualResult 生成（success/warning/failed 三分支） | **无改动**（passthrough，MCP 返回什么就存什么） |

### 2.2 API Endpoints

| # | Endpoint | Method | Controller | Action |
|---|----------|--------|------------|--------|
| 1 | `/api/runresult/list` | GET | RunResultController | 返回 RunResult 列表（含 ActualResult 字段） |
| 2 | `/api/runresult/detail` | GET | RunResultController | 返回单条 RunResult（含 ActualResult 字段） |

**无改动**：API 层仅透传 ActualResult 字段。

### 2.3 Frontend Consumers

| # | File | Line | Usage | Action |
|---|------|------|-------|--------|
| 1 | [decodeActualResult.ts L10-18](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/utils/decodeActualResult.ts#L10) | L10-18 | DecodedResult 接口定义 | P1: 扩展接口，提取 clicked/filled/selected/nav_transition/via |
| 2 | [decodeActualResult.ts L21-44](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/utils/decodeActualResult.ts#L21) | L21-44 | decodeActualResult 函数 | P1: 提取新字段（clicked/filled/selected/nav_transition/via） |
| 3 | [decodeActualResult.ts L66-104](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/utils/decodeActualResult.ts#L66) | L66-104 | formatL1Verify 函数 | P1: 优先消费执行情况字段生成事实描述，stepAction 仅作 fallback |
| 4 | [decodeActualResult.ts L113-135](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/utils/decodeActualResult.ts#L113) | L113-135 | actionToPastTense 函数 | **无改动**（保留，仅作 fallback） |
| 5 | [RunResultsPanel.tsx L347-410](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/pages/SiteDetail/commponents/testCasePage/RunResultsPanel.tsx#L347) | L347-410 | Pass/Fail 渲染 | P1: warning 场景显示橙色 warning 详情 |

### 2.4 Test Files

| # | File | Action |
|---|------|--------|
| 1 | [decodeActualResult.test.ts](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/utils/__tests__/decodeActualResult.test.ts) | P1: 新增测试 case 覆盖 clicked/filled/selected/nav_transition/warning 场景 |

---

## 3. Phased Migration Plan

> Core Principle: Each phase is independently deployable and rollback-safe.
> RunFromStart MUST NOT fail at any phase.

### Phase P1: Frontend Decoding & Display (High)

**Goal**: Frontend 解码并消费 MCP 已返回的 clicked/filled/selected/nav_transition 等执行情况字段，UI 展示反映实际执行情况。

**Changes**:

| File | Change |
|------|--------|
| [decodeActualResult.ts L10-18](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/utils/decodeActualResult.ts#L10) | DecodedResult 接口扩展：`clicked?: any; filled?: any; selected?: any; navTransition?: any; via?: string` |
| [decodeActualResult.ts L21-44](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/utils/decodeActualResult.ts#L21) | decodeActualResult 提取新字段（clicked/filled/selected/nav_transition/via） |
| [decodeActualResult.ts L66-104](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/utils/decodeActualResult.ts#L66) | formatL1Verify 改造：优先消费执行情况字段生成事实描述，stepAction 仅作 fallback |
| [RunResultsPanel.tsx L347-410](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/pages/SiteDetail/commponents/testCasePage/RunResultsPanel.tsx#L347) | warning 场景显示橙色 warning 详情 |
| [decodeActualResult.test.ts](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/utils/__tests__/decodeActualResult.test.ts) | 新增测试 case：fill/click/click_link/checkbox/date/selected/warning |

**Verification**:
- [ ] Frontend: DecodedResult 接口包含 clicked/filled/selected/navTransition/via 字段
- [ ] Frontend: decodeActualResult 提取新字段
- [ ] Frontend: formatL1Verify 对 fill 步骤返回 `filled input '<label>' with '<value>'`
- [ ] Frontend: formatL1Verify 对 click link 步骤返回 `clicked link '<text>', URL → <path>`
- [ ] Frontend: formatL1Verify 对 checkbox 步骤返回 `checked checkbox in row <row>`
- [ ] Frontend: formatL1Verify 对 selected 步骤返回 `selected '<value>' from dropdown`
- [ ] Frontend: warning 场景显示橙色 warning 详情
- [ ] Frontend: 单元测试覆盖 7 种场景
- [ ] RunFromStart 不受影响（actualResult 格式未变，仅前端解码扩展）

**Rollback**: Revert decodeActualResult.ts 接口和函数回退；RunResultsPanel.tsx 渲染回退。actualResult JSON 格式未变。

**RunFromStart Impact**: ✅ None — 仅前端解码和展示层改动，actualResult JSON 格式未变。

---

## 4. Execution Order & Dependencies

```
Phase P1 (frontend only)
```

单阶段，无依赖。

---

## 5. Risk Matrix

| Phase | Risk | Mitigation | Rollback | Complexity |
|-------|------|------------|----------|------------|
| P1 | Frontend DecodedResult 接口扩展破坏旧代码 | 新字段全部可选 | 🟢 接口回退 | 🟢 |
| P1 | formatL1Verify 改造破坏现有展示 | 保留 stepAction fallback | 🟢 函数回退 | 🟢 |
| P1 | warning 渲染样式与现有 UI 不一致 | 复用 antd Tag/颜色规范 | 🟢 渲染回退 | 🟢 |

---

## 6. Verification Checklist

### Phase P1 Verification
- [ ] Frontend: DecodedResult 接口扩展 5 个可选字段
- [ ] Frontend: decodeActualResult 提取新字段
- [ ] Frontend: formatL1Verify 优先消费执行情况字段
- [ ] Frontend: 单元测试覆盖 7 种场景
- [ ] RunFromStart case 验证 actualResult 展示正常

---

## 7. Files Changed Summary

### Modified

| File | Phase | Change Type |
|------|-------|-------------|
| decodeActualResult.ts | P1 | Interface extension + function refactor |
| RunResultsPanel.tsx | P1 | warning render enhancement |
| decodeActualResult.test.ts | P1 | Test case addition |

### Deleted

| File | Phase |
|------|-------|
| (none) | - |

### Created

| File | Phase |
|------|-------|
| (none) | - |

---

## 8. ActualResult JSON Schema (MCP 已返回，无改动)

```json
{
  "status": "passed | failed | warning",
  "error": "string (failed/warning 时)",
  "warning": "string (warning 时)",

  "clicked": { "button": "Search" } | { "text": "Jobs" } | { "type": "checkbox", "row": "3" },
  "filled": { "label": "Project Name", "value": "'HQ Job'-1783293641" } | { "label": "Start Date", "value": "2026-07-06", "via": "today_btn+ok_btn" },
  "selected": { "value": "Active" },
  "nav_transition": { "url_before": "...", "url_after": "...", "changed": true, "retried": false },
  "via": "cell:text" | "label:for" | "placeholder",

  "_l1_verify": { "url_changed": true, "dom_changed": true, "page_alive": true, "error_toast": false },
  "_l1_root_cause": "NAV_NOT_TRIGGERED | ELEMENT_INVISIBLE | ..."
}
```

---

## 9. Frontend Display Rules (P1 Target)

### 9.0 核心原则：面向用户，不展示 JSON

**actual result 是给用户看的，他们不看 JSON。**

- ✅ 展示：人类可读的事实描述（如 `filled input 'Project Name' with 'HQ Job'`）
- ❌ 不展示：原始 JSON 字符串、字段名（如 `filled.label`、`nav_transition.url_after`）
- ❌ 不展示：技术内部信息（如 `via`、`retried`、`dom_signature`）
- 单词使用自然语言（"clicked"/"filled"/"selected"），不使用技术术语（"fill action"/"click event"）
- value 中的引号保留（如 `'HQ Job'-1783293641`），让用户看到实际填入的完整值

### 9.1 Pass 场景展示规则

| 场景 | 优先级 | 生成规则 | UI 样式 |
|------|--------|----------|---------|
| `filled` 存在 | 高 | `filled input '<label>' with '<value>'` | 绿色文字 |
| `clicked.button` 存在 | 高 | `clicked button '<button>'` | 绿色文字 |
| `clicked.text` + `nav_transition.changed=true` | 高 | `clicked link '<text>', URL → <path>`（path 用 extractUrlPath 提取，截断 50 字符） | 绿色文字 |
| `clicked.text` 无 nav_transition | 中 | `clicked '<text>'` | 绿色文字 |
| `clicked.type=checkbox` | 高 | `checked checkbox in row <row>` | 绿色文字 |
| `selected` 存在 | 高 | `selected '<value>' from dropdown` | 绿色文字 |
| `_l1_root_cause` 存在（Pass 时） | 最高 | `[L1:<root_cause>]` 红色标签（与上述事实描述并列展示） | 红色标签 |
| `warning` 存在 | 高 | `<warning 内容>` | 橙色文字 |
| fallback: `stepAction` 过去式 | 低 | `actionToPastTense(stepAction)` | 绿色文字 |
| fallback: 无任何信号 | 最低 | `action completed` | 灰色文字 |

### 9.2 Fail 场景展示规则

| 场景 | 优先级 | 生成规则 | UI 样式 |
|------|--------|----------|---------|
| `status=failed` + `error` | 高 | `<error>` | 红色文字 + traceback 折叠 |
| `_l1_root_cause` 存在（Fail 时） | 中 | 作为 error 前缀：`[L1:<root_cause>] <error>` | 红色文字 |

### 9.3 不展示的字段

| 字段 | 处理 | 原因 |
|------|------|------|
| `via` | 存入 DecodedResult 但**不展示** | 定位策略属于 debug 信息，用户不关心 |
| `nav_transition.url_before` | 不展示 | 仅 `url_after` 的 path 有诊断价值 |
| `nav_transition.retried` | 不展示 | 内部重试信息，用户不关心 |
| 原始 JSON 字符串 | 不展示 | 用户不看 JSON，只看事实描述 |
| `_l1_verify` 对象 | 不展示 | 内部验证信号，通过事实描述间接体现 |

### 9.4 URL path 提取规则

复用现有 [extractUrlPath](file:///d:/EDGE/AI/codenew/CN_Digital_AITesting_MCPPlaywrightWeb/src/utils/decodeActualResult.ts#L137) 函数：
- 输入：完整 URL（如 `https://app.oneforma.com/jobs`）
- 输出：path 部分（如 `/jobs`）
- 超过 50 字符截断为 `path.substring(0, 50) + '...'`

### 9.5 文案规范

- 使用过去式（clicked/filled/selected/checked）
- 使用单引号包裹用户可见的值（如 `clicked button 'Search'`）
- 不使用技术术语（避免 "element"/"locator"/"selector" 等）
- 不展示字段名（避免 "filled.label=..." 这种格式）
- warning 和 error 用自然语言描述（如 `Click succeeded but URL did not change`）

---

*End of Document — Status: Draft*
