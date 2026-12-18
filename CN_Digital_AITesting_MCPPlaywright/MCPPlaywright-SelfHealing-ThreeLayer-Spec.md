# MCPPlaywright 自愈三层架构 + DebugInfo 可观测性改造 Spec

> Version: 1.0 | Date: 2026-07-03 | Status: Draft
> Scope: 让 AutoHeal / HealSignal / HealRouter / EAD / CapabilityGap 真正闭环，支撑 10000 case 规模化无需逐条调试

---

## 0. 评价标准（Evaluation Standard）—— 时刻提醒三层是否实现

> 这是整个方案的"仪表盘"。每个 Phase 落地后必须对照此表打勾，未全勾则该层未真正起作用。

### L1 — Executor 健壮性（修一次惠及所有 case）
- [ ] L1.1 dropdown-leak：多选下拉框选完后 dropdown 必定关闭（验证：audit_dom 中 `ant-select-dropdown=0` 持续到下一步开始）
- [ ] L1.2 modal-context：modal 内 verify 不再走 LmslReRoute 关 modal（验证：HasModal=true 期间 modal 持续打开）
- [ ] L1.3 executor 失败可定位：每次 executor 失败留下结构化根因码（RootCauseCode），而非裸 error 字符串
- [ ] L1.4 executor bug 修一次后，回归验证：同类失败在全量 case 中归零（由 CapabilityGap 雷达验证）

### L2 — HealRouter 结构化决策（精准 type/context 纠正）
- [ ] L2.1 HealRouter.Classify 接收结构化 intentHint（label/type/context/value），不再只靠 stepAction 字符串
- [ ] L2.2 CorrectType-A（target_type 纠正 checkbox→card）有真实 case 验证通过
- [ ] L2.3 CorrectType-B（context 纠正 table→modal）有真实 case 验证通过
- [ ] L2.4 HealRouter 决策结果写入 DebugInfo（含 signal/intent/strategy/reason）

### L3 — 失败聚合雷达（CapabilityGap 扩展）
- [ ] L3.1 CapabilityGap 记录"builder 存在但失败"（BuilderFailure 子类型），不只记"无 builder"
- [ ] L3.2 (Context, Action, ErrorPattern) 累计达阈值自动告警
- [ ] L3.3 前端 DebugInfo 新增"自愈雷达"Tab，展示三层全部信息
- [ ] L3.4 前后端打通，可在 UI 看到 HealSignal / HealRouter 决策 / CapabilityGap 聚合

### 可观测性（贯穿三层）
- [ ] O.1 步骤执行前 HealSignal 写入 DebugInfo（Info 级，含 DOM 信号快照）
- [ ] O.2 HealRouter 决策写入 DebugInfo（含 strategy + reason）
- [ ] O.3 EAD 命中/未命中写入 DebugInfo
- [ ] O.4 每步执行结束写"步骤摘要"（路由结果 + 自愈是否触发 + 最终 pass/fail）

---

## 1. Context & Problem

### 1.1 Current State

**三层机制现状（已核实源码）**：

| 机制 | 关键文件 | 现状 | 缺口 |
|------|----------|------|------|
| HealSignal | `Orchestrator/HealSignal.cs` | 采集 HasModal/SelectCount/RecommendedItemCount 等 DOM 信号 | 信号够用，但只在失败时采集，未在步骤执行前留痕 |
| HealRouter | `Orchestrator/HealRouter.cs:49` | `Classify(HealSignal signal, string stepAction, string errorMsg)` —— **只拿步骤描述字符串 + 错误字符串** | **拿不到结构化 intent**（label/type/context），靠字符串匹配"checkbox"/"not found"决策，脆弱 |
| EAD | `ElementAliasDictionaryBLL.cs` + StepExecutor L52-696 | 完整闭环：硬覆盖→fallback→AutoLearn→命中计数 | 解决"标签别名"，**不解决** type/context 错误和 executor bug |
| CapabilityGap | `CapabilityGapEntity.cs` + `CapabilityGapBLL.cs` | 只记录"无 builder"的 (Project,Context,Action,TargetType) | **不记录"builder 存在但脚本失败"** —— 10000 case 主要失败源无雷达 |
| DebugInfo | `DebugInfoEntity.cs` + `DebugInfoCategory.cs` | Category 枚举仅 6 类（Variable/Dependency/Execution/Validation/System/Container） | **无 Heal/EAD/CapabilityGap 分类**，前端无自愈视角 Tab |

**典型 bug 案例（本次 runGuid=6d44a67b）**：
- Step 4 "在Source Status下拉列表框选择'Ready'" —— LLM 路由正确（label="Source Status"），executor 选对了（[1] value='Ready'）
- 但多选下拉框选完未关闭（ant-select-dropdown=1 泄漏到 Step 6）
- Step 6 "勾选表格前两行" 因 dropdown 遮挡表格失败 "No row found"
- **根因是 executor bug（dropdown-leak），不是路由/标签问题** —— 证明 L1 是最高 ROI

### 1.2 Why Change

- 若 10000 条 case 逐条看 log 调试，平台无意义
- 80% 失败是 executor 模板 bug（修一次惠及全部），但当前无聚合雷达暴露这些 bug
- HealRouter 靠字符串匹配决策，无法精准纠正 type/context 错误
- DebugInfo 无自愈视角，开发者看不到 HealSignal/HealRouter/EAD/CapabilityGap 的运作

### 1.3 Target State

```
步骤执行前 → 采集 HealSignal → 写 DebugInfo(Info)
     ↓
LLM 路由 → 产出结构化 intentHint(label/type/context/value)
     ↓
EAD 硬覆盖查询 → 命中则覆盖 label → 写 DebugInfo
     ↓
执行脚本 → 失败 → 采集 HealSignal(失败时) + 结构化 errorMsg
     ↓
HealRouter.Classify(signal, intentHint, errorMsg) → 精准策略 → 写 DebugInfo
     ↓
策略执行(CorrectType-A/B, AutoHeal, LmslReRoute) → 重试
     ↓
最终结果 → 写步骤摘要 DebugInfo
     ↓
失败 → CapabilityGap 上报(BuilderFailure) → 雷达聚合 → 前端展示
```

---

## 2. Call Site Inventory

### 2.1 Backend Consumers

| # | File | Line | Usage | Migration |
|---|------|------|-------|-----------|
| 1 | `HealRouter.cs` | 49 | `Classify(signal, stepAction, errorMsg)` 签名 | P2: 改签名为 `Classify(signal, intentHint, errorMsg)` |
| 2 | `OrchestratorStepExecutor.cs` | ~1010 | 调用 `HealRouter.Classify` | P2: 传 intentHint 而非 stepAction |
| 3 | `OrchestratorStepExecutor.cs` | 595-696 | EAD 硬覆盖 | P3: 加 DebugInfo 写入 |
| 4 | `OrchestratorStepExecutor.cs` | ~1000 | 步骤执行前 | P3/O.1: 加 HealSignal 预采集 + DebugInfo |
| 5 | `DebugInfoCategory.cs` | 全文件 | 枚举 6 类 | P3: 扩展 Heal/EAD/CapabilityGap 分类 |
| 6 | `CapabilityGapEntity.cs` | 全文件 | 只记"无 builder" | P3: 加 GapType 字段 + BuilderFailure 子类型 |
| 7 | `CapabilityGapBLL.cs` | 全文件 | upsert OccurrenceCount | P3: 加 ErrorPattern 字段 + 阈值告警 |
| 8 | `DebugInfoBLL.cs` / `DebugInfoService.cs` | 全文件 | 持久化 | P3: 支持新 Category 查询过滤 |

### 2.2 API Endpoints

| # | Endpoint | Method | Controller | Action |
|---|----------|--------|------------|--------|
| 1 | `/api/DebugInfo/GetList` | GET | DebugInfoController | 现有，扩展支持 Category 过滤 |
| 2 | `/api/CapabilityGap/GetList` | GET | CapabilityGapController | 现有，扩展返回 BuilderFailure 聚合 |
| 3 | **新增** `/api/DebugInfo/GetHealRadar` | GET | DebugInfoController | P3: 返回三层聚合视图（HealSignal/HealRouter/CapabilityGap） |

### 2.3 Frontend Consumers

| # | File | Usage | Action |
|---|------|-------|--------|
| 1 | `RunResultsPanel.tsx` | 展示 DebugInfo | P3: 新增"自愈雷达"Tab |
| 2 | `CapabilityGapDrawer/index.tsx` | 展示 CapabilityGap | P3: 展示 BuilderFailure 聚合 + 告警 |
| 3 | `src/api/capabilityGap.ts` | API 调用 | P3: 加 GetHealRadar 接口 |

### 2.4 MCP-side Consumers

| # | File | Usage | Action |
|---|------|-------|--------|
| 1 | `form_template.py.tpl` | executor 模板 | P1: 修 dropdown-leak + 失败返回 RootCauseCode |
| 2 | `modal_template.py.tpl` | modal executor | P1: 已加 radio verify（Phase0 完成） |
| 3 | `action_codegen.py` | CapabilityGap 上报 | P3: 扩展上报 BuilderFailure |

---

## 3. Phased Migration Plan

### Phase P0: 已完成（CorrectType 基础 + radio verify）
> Status: Done
> - HealSignal 加 RecommendedItemCount/AntCheckboxCount/AntSwitchCount
> - HealRouter 规则 9 + CorrectType 枚举
> - OrchestratorStepExecutor CorrectType-A/B 实现
> - modal_template radio verify
> - form_template card verify

### Phase P1: Executor 健壮性 — dropdown-leak 修复 + RootCauseCode（L1, 最高 ROI）

**Goal**: 修一次 executor bug，消除所有 case 的 dropdown-leak 类失败

**Changes**:
| File | Change |
|------|--------|
| `form_template.py.tpl:1919-1930` | 单选路径返回前检查 dropdown 泄漏，泄漏则调 `_dismiss_open_dropdown`（已改） |
| `form_template.py.tpl:1301-1344` | `_dismiss_open_dropdown` 加 toggle fallback：Escape+click_blank 失败时点 `.ant-select-selector` toggle 关闭（已改） |
| `form_template.py.tpl` 全模板 | **新增 RootCauseCode**：所有 failed return 增加 `"_root_cause": "DROPDOWN_LEAK"\|"ELEMENT_NOT_FOUND"\|"STRICT_MODE"\|"TIMEOUT"\|"STATE_MISMATCH"` 字段 |
| `OrchestratorStepExecutor.cs` | 解析 `_root_cause` 字段，写入 DebugInfo.Detail + 传给 HealRouter |

**RootCauseCode 规范**（executor 统一返回）：
```python
# 所有 failed return 统一加 _root_cause 字段
return _json.dumps({
    "status": "failed",
    "error": "...",
    "_root_cause": "DROPDOWN_LEAK"  # 见下表
})
```
| Code | 含义 | HealRouter 对应策略 |
|------|------|-------------------|
| `ELEMENT_NOT_FOUND` | 元素找不到 | AutoHealScript / CorrectType |
| `STRICT_MODE` | 匹配多个元素 | AutoHealScript |
| `TIMEOUT` | 超时 | DefaultRetry |
| `STATE_MISMATCH` | 状态不符（verify 失败） | CorrectType / DefaultRetry |
| `DROPDOWN_LEAK` | 下拉框未关闭 | 不重试（executor bug 已修） |
| `MODAL_BLOCKED` | modal 遮挡 | CorrectType-B / LmslReRoute |
| `LOCATOR_AMBIGUOUS` | 定位器歧义 | AutoHealScript |

**Verification**:
- [ ] L1.1 dropdown-leak：跑含 Source Status 下拉的 case，下一步开始时 audit_dom `ant-select-dropdown=0`
- [ ] L1.3 executor 失败返回含 `_root_cause` 字段
- [ ] Step6 "No row found" 失败消除

**Rollback**: 还原 form_template 两处改动（git revert）

**RunFromStart Impact**: ✅ None（只改 executor 模板，脚本生成逻辑不变）

---

### Phase P2: HealRouter 结构化决策（L2）

**Goal**: HealRouter 拿到结构化 intent，精准判断 type/context 错误

**Changes**:
| File | Change |
|------|--------|
| `HealRouter.cs:49` | 签名改为 `Classify(HealSignal signal, IntentHint intentHint, string errorMsg)`，新增重载兼容旧签名 |
| `HealRouter.cs` | 新增 `IntentHint` 入参类（或复用 `OrchestratorModels.IntentHint`）：含 Label/Action/TargetType/Context/Value |
| `HealRouter.cs` 规则 9 | 用 `intentHint.TargetType` 判断而非 err 字符串匹配 "checkbox" |
| `HealRouter.cs` 规则 1.5 | 用 `intentHint.Action` 判断 IsVerifyAction（已有），改用 intentHint.Context 判断 table→modal 纠正 |
| `OrchestratorStepExecutor.cs:~1010` | 调用 `Classify(signal, resolvedHintForEad, errorMsg)` 传结构化 intent |

**决策逻辑升级**（用结构化字段替代字符串匹配）：
```csharp
// 旧：err.Contains("checkbox") && err.Contains("not found")  ← 脆弱
// 新：
if (intentHint.TargetType == "checkbox" && signal.RecommendedItemCount > 0
    && errorMsg.Contains("not found"))
    return HealStrategy.CorrectType;  // type 错误

if (intentHint.Context == "table" && signal.HasModal
    && intentHint.Action == "verify" && errorMsg.Contains("not found"))
    return HealStrategy.CorrectType;  // context 错误
```

**Verification**:
- [ ] L2.1 HealRouter 接收结构化 intentHint
- [ ] L2.2 CorrectType-A 真实 case（Audio Acceleration card）通过
- [ ] L2.3 CorrectType-B 真实 case（modal 内 radio）通过

**Rollback**: 保留旧 `Classify(signal, stepAction, errorMsg)` 重载，新签名失败时回退

**RunFromStart Impact**: ⚠️ 低风险 —— 决策逻辑变化，需回归已通过 case

---

### Phase P3: 失败聚合雷达 + DebugInfo 可观测性（L3 + O）

**Goal**: CapabilityGap 记录 builder 失败；DebugInfo 新增自愈视角 Tab；前后端打通

**P3.1 DebugInfo Category 扩展**：
| File | Change |
|------|--------|
| `DebugInfoCategory.cs` | 新增枚举值：`HealSignal=7`, `HealRouter=8`, `EAD=9`, `CapabilityGap=10`, `StepSummary=11` |

| Category | Severity | 写入时机 | 内容 |
|----------|----------|----------|------|
| HealSignal(7) | Info | **步骤执行前** + 失败时 | DOM 信号快照（HasModal/SelectCount/RecommendedItemCount...）|
| HealRouter(8) | Info/Warn | 决策后 | strategy + reason + signal + intentHint |
| EAD(9) | Info | 硬覆盖查询后 | hit/miss/override + alias→actualLabel |
| CapabilityGap(10) | Warn/Error | 上报时 | gapType + (context,action,errorPattern) |
| StepSummary(11) | Info/Warn/Error | 每步结束 | 路由结果 + 自愈触发 + 最终 pass/fail + rootCause |

**P3.2 HealSignal 步骤执行前留痕（O.1）**：
```
位置：OrchestratorStepExecutor.cs 步骤执行入口（EAD 查询前）
时机：每步开始时 collect_heal_signal → 写 DebugInfo(HealSignal, Info)
内容：{HasModal, SelectCount, RecommendedItemCount, AntCheckboxCount, ...}
目的：失败回溯时可看到"执行前页面状态"，而非只有失败时快照
```

**P3.3 CapabilityGap 扩展（L3.1-L3.2）**：
| File | Change |
|------|--------|
| `CapabilityGapEntity.cs` | 新增字段：`GapType`(int: 1=NoBuilder, 2=BuilderFailure), `ErrorPattern`(string, 256), `RootCauseCode`(string, 64) |
| `CapabilityGapBLL.cs` | upsert 时按 (Project,Context,Action,TargetType,GapType,ErrorPattern) 聚合；新增 `GetBuilderFailureAggregation` 方法 |
| `OrchestratorStepExecutor.cs` | executor 失败时（有 `_root_cause`）→ fire-and-forget 上报 CapabilityGap(GapType=BuilderFailure) |
| 新增 EF Migration | AddColumnsToCapabilityGapEntity |

**告警阈值**：同一 (Context, Action, ErrorPattern) 累计 ≥ 3 次 → DebugInfo 写 Error 级告警 + 前端雷达标红

**P3.4 前端"自愈雷达"Tab（L3.3-L3.4）**：
| File | Change |
|------|--------|
| `RunResultsPanel.tsx` | 新增 Tab："自愈雷达" |
| 新增 `HealRadarTab.tsx` | 三栏展示：① HealSignal 时间线 ② HealRouter 决策日志 ③ CapabilityGap 聚合 |
| `src/api/capabilityGap.ts` | 加 `getHealRadar(runGuid)` 接口 |
| `DebugInfoController.cs` | 加 `GetHealRadar` 端点，返回三层聚合 JSON |

**雷达 Tab 布局**：
```
┌─ 自愈雷达 ──────────────────────────────────────┐
│ [L1 Executor健康]  RootCauseCode 分布饼图        │
│   DROPDOWN_LEAK:0  ELEMENT_NOT_FOUND:12  ...    │
├──────────────────────────────────────────────────┤
│ [L2 HealRouter决策]  Step | Strategy | Reason   │
│   Step4 | AutoHealScript | modal blocking       │
│   Step14| CorrectType-B | table→modal           │
├──────────────────────────────────────────────────┤
│ [L3 CapabilityGap雷达] Context|Action|Count|状态 │
│   flow_form|select|12|🔴 告警(≥3)               │
│   flow_table|click|2|🟡 观察                    │
├──────────────────────────────────────────────────┤
│ [EAD]  Step | Alias→ActualLabel | Hit/Miss      │
└──────────────────────────────────────────────────┘
```

**Verification**:
- [ ] L3.1 CapabilityGap 记录 BuilderFailure
- [ ] L3.2 阈值告警触发
- [ ] L3.3 前端雷达 Tab 可见
- [ ] L3.4 前后端打通（GetHealRadar 端点返回数据）
- [ ] O.1-O.4 DebugInfo 各类写入正常

**Rollback**: 新 Category 不影响旧数据查询；CapabilityGap 新字段可空，向前兼容

**RunFromStart Impact**: ✅ None（只加观测，不改执行逻辑）

---

### Phase P4: 典型 bug 修复 — "3步结束 / verify 与 pass 不协调"

**Goal**: 解决 run 执行 3 步就结束、失败未展示、verify 与 pass 状态不一致

**待诊断根因**（spec 完成后立即排查）：
1. **3步结束**：可能是 CaseExecutionOrchestrator 遇到某步"非 failed 但 abort"提前退出，或并发/超时
2. **失败未展示**：DebugInfo 未写入失败步骤，或前端过滤掉
3. **verify 与 pass 不协调**：executor 返回 `{"status":"passed"}` 但实际 verify 字段为 failed，或反之

**诊断步骤**：
| Step | 操作 |
|------|------|
| 1 | 复现 run，取 runGuid |
| 2 | 查后端 log 该 runGuid 的 Step1-3 完整链路（route/execute/result/abort） |
| 3 | 查 CaseExecutionOrchestrator 退出条件（是否 abort on non-failed） |
| 4 | 查 executor verify 返回结构（passed 与 verified 字段是否一致） |
| 5 | 查 DebugInfo 是否写入失败步骤 |

**Verification**:
- [ ] run 能执行完全部步骤（非 3 步结束）
- [ ] 失败步骤在 DebugInfo 可见
- [ ] verify 状态与 pass/fail 一致

**Rollback**: 视具体根因定

---

## 4. Execution Order & Dependencies

```
P0(已完成) ──→ P2(HealRouter结构化) ──→ P3(雷达+可观测)
                    ↑
P1(Executor健壮性) ─┘  ← P1 独立可并行，最高 ROI 先做
                    ↓
                 P4(bug修复)  ← 依赖 P3 的 DebugInfo 可见性来诊断
```

- **P1 与 P2 可并行**：P1 改 executor 模板，P2 改 HealRouter，无冲突
- **P3 依赖 P2**：HealRouter 决策需先结构化，雷达才能展示有意义数据
- **P4 依赖 P3**：DebugInfo 可观测后才能高效诊断"3步结束"

---

## 5. Risk Matrix

| Phase | Risk | Mitigation | Rollback | Complexity |
|-------|------|------------|----------|------------|
| P1 | toggle fallback 误关 modal | `_dismiss_open_dropdown` 内已检测 modal，modal 开时不 toggle | git revert 模板 | 🟢 |
| P1 | RootCauseCode 字段被旧解析逻辑忽略 | 字段以 `_` 前缀，向后兼容 | 移除字段 | 🟢 |
| P2 | HealRouter 签名变更影响调用方 | 保留旧重载，新签名失败回退 | 回退旧重载 | 🟡 |
| P2 | 结构化决策误判 | 每条规则保留字符串兜底 | 回退字符串匹配 | 🟡 |
| P3 | EF Migration 风险 | 新字段可空，向前兼容 | 移除 migration | 🟡 |
| P3 | 前端雷达数据量大 | 分页 + 按 runGuid 过滤 | 关闭 Tab | 🟢 |
| P4 | 根因未明 | 诊断步骤逐条排查 | N/A | 🔴 |

---

## 6. Verification Checklist

### P1
- [ ] dropdown-leak 案例验证（audit_dom ant-select-dropdown=0）
- [ ] executor 失败返回 `_root_cause`
- [ ] Step6 "No row found" 消除

### P2
- [ ] HealRouter 接收结构化 intentHint
- [ ] CorrectType-A 真实 case 通过
- [ ] CorrectType-B 真实 case 通过
- [ ] 旧字符串匹配规则作为兜底保留

### P3
- [ ] DebugInfoCategory 新增 5 类
- [ ] 步骤执行前 HealSignal 写入
- [ ] HealRouter 决策写入
- [ ] EAD 命中写入
- [ ] CapabilityGap 记录 BuilderFailure
- [ ] 阈值告警触发
- [ ] 前端雷达 Tab 可见
- [ ] GetHealRadar 端点返回数据

### P4
- [ ] run 执行完全部步骤
- [ ] 失败步骤 DebugInfo 可见
- [ ] verify 与 pass/fail 一致

---

## 7. Files Changed Summary

### Modified
| File | Phase |
|------|-------|
| `form_template.py.tpl` (dropdown-leak + RootCauseCode) | P1 |
| `HealRouter.cs` (结构化签名 + 规则升级) | P2 |
| `OrchestratorStepExecutor.cs` (传 intentHint + DebugInfo 写入 + CapabilityGap 上报) | P2,P3 |
| `DebugInfoCategory.cs` (新增枚举) | P3 |
| `CapabilityGapEntity.cs` (新增字段) | P3 |
| `CapabilityGapBLL.cs` (BuilderFailure 聚合) | P3 |
| `DebugInfoController.cs` (GetHealRadar 端点) | P3 |
| `RunResultsPanel.tsx` (雷达 Tab) | P3 |

### Created
| File | Phase |
|------|-------|
| `HealRadarTab.tsx` | P3 |
| EF Migration `AddColumnsToCapabilityGapEntity` | P3 |

---

*End of Document — Status: Draft*
