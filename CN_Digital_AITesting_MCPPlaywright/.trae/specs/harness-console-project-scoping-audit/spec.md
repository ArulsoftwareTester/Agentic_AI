# Harness Console 项目级数据隔离审计（harness-console-project-scoping-audit）Spec

## Why
用户在 Home 切换项目后发现 Harness Console 未跟随（已由 P-Fix-ProjectScopedConsole 修复前端联动），随后提出两个质疑：
1. "落库的内容是不是也没存 ProjectId？每个项目可以配置自己的 console（含 harness 部分与 run harness pipeline 的结果）"——需要审计所有落库点确认隔离是否成立。
2. "验证 DealForce 项目下是否真的没有存档"——需要用证据回答。

本 spec 记录审计结论、DealForce 存档验证证据，并修复审计中发现的一个真实缺陷（load→save 幂等回写）。

## 审计结论：落库点全部存有 ProjectId（Read-only 调查，2026-09-01）

| # | 数据 | 存储 | 隔离键 | 证据 |
|---|------|------|--------|------|
| 1 | Step 2 表单 inputs | DB `HarnessInputsEntity` | `ProjectId`（unique，一行/项目） | [HarnessInputsEntity.cs](../../YiSha.Entity/YiSha.Entity/AIMCPPlaywright/HarnessInputsEntity.cs) L20；`GetByProjectIdAsync` / `UpsertByProjectIdAsync`（HarnessController L353/L382） |
| 2 | Pipeline 运行历史 | DB `HarnessRunEntity` | `ProjectId` | [HarnessRunEntity.cs](../../YiSha.Entity/YiSha.Entity/AIMCPPlaywright/HarnessRunEntity.cs) L24；日志 `InsertRun projectId=1013446403617202176` |
| 3 | Pipeline 运行报告（Stage Map/漏斗数据） | DB `HarnessRunReportEntity` | `ProjectId` | [HarnessRunReportEntity.cs](../../YiSha.Entity/YiSha.Entity/AIMCPPlaywright/HarnessRunReportEntity.cs) L24；日志 `GetPipelineRunReportAsync DB hit — projectId=1013446403617202176, runGuid=fedd09292121` |
| 4 | L7 隔离区建议 | DB `HarnessQuarantineSuggestionEntity` | `ProjectId`（slug 经 `ResolveProjectIdAsync` 归一化解析） | [HarnessQuarantineSuggestionEntity.cs](../../YiSha.Entity/YiSha.Entity/AIMCPPlaywright/HarnessQuarantineSuggestionEntity.cs) L24；HarnessBLL L1668-1713 |
| 5 | CQ 质量报告 | 文件 `notes/{project-slug}/harness/cq_quality_report.json` | 项目 slug（per-project 目录） | HarnessShowcase.tsx CqQualityKpiBlock（先按 projectId 查 report，再读该项目目录的文件） |
| 6 | 前端表单缓存 | localStorage `harness_user_inputs::{projectId}` | `ProjectId` | P-Fix-ProjectScopedConsole（2026-09-01 已修，此前为全局单 key——这就是切换项目不跟随的唯一根因） |

**回答用户问题 1**：落库内容**全部存了 ProjectId**。此前"切换项目不跟随"的问题**不在 DB 层**——DB 四张表全部按 ProjectId 隔离；根因纯在前端（localStorage 单 key + `userInputs.project_name` 不随 projectId 联动），已在前一轮修复并双向验证。

## DealForce 存档验证（回答用户问题 2）

**结论：DealForce 项目下确实有存档（并非空）**，后端日志证据（2026-09-01）：

1. `LoadInputs projectId=1013446403617202176 → found=True`（09:51:11 / 09:57:08 两次）——`HarnessInputsEntity` 存在 DealForce 的行：SourceCodePath=`C:\MCPPlayWright\DealForce`、AppURL=`https://trustproxy.oneforma2.com/apps/dealforce-test/...`、Login=`jun.lu@centific.com`。
2. 今天 09:25:53 DealForce 有一次 pipeline run（runGuid=`fedd09292121`，overallStatus=failed）——`HarnessRunEntity` + `HarnessRunReportEntity` 均有行（页面上看到的 "Pipeline Run Report dealforce Partial 09:33" 即来自此数据链）。
3. 09:41:05 有一次 `case-standardize,resolver` 模式的 run（runGuid=`581d77a1a046`，projectId=1013446403617202176）——即用户测试 Batch Standardize 按钮时产生。

因此 Console 显示的是 **DealForce 自己的存档**，不是 Testing Coworker 的泄漏。

## 审计发现的唯一缺陷：load→save 幂等回写

**现象**（日志证据）：每次 `LoadInputs` 成功后 ~1.2s 必触发一次 `SaveInputs`（09:51:11→09:51:12、09:57:08→09:57:09、09:57:46→09:57:47，三组配对）。

**根因**（比初判更深，2026-09-01 浏览器复现 + 控制台证据修正）：
1. `loadingFromDbRef` gate 在 DB load 的 `finally` 中经 `setTimeout(0)` 清除，与 React 携带已加载 state 的 commit 存在竞态——gate 先清则 save effect 在无门控状态下运行；
2. 项目启用 React StrictMode：state updater 被**双调用**，在 updater 内写 ref 的对象身份检查会因 ref 与提交 state 指向不同对象而失效（控制台证据：`mount: prefill inputs` 出现两次，savedProjectName 第二次为空）。

**修复**（已实施，HarnessConsole.tsx）：
- DB load merge 改为纯 updater（不在 updater 内写 ref），同时 `setInputsLoadVersion(v => v + 1)`；
- 在 debounced save effect **之前**声明快照 effect：load merge 的同一 commit 内将 `JSON.stringify(userInputs)` 写入 `loadedInputsSnapshotRef`（声明顺序保证先于 save effect 运行）；
- save effect 中做**值比较**：表单仍等于加载快照 → 跳过（加载链路非用户编辑）；一旦不等 → 置空快照并正常保存（真实编辑不回归）。
- 值快照 + effect 记录 = StrictMode 安全 + 时序无关。

**影响**：原为幂等回写（写回刚加载的相同值），无数据损坏；修复后消除多余网络写入及"刚加载即被标脏"的误判风险。

**验证证据**（2026-09-01，后端日志 + 浏览器）：
- 修复前：09:51 / 09:57（×2）三组 Load→Save 配对；修复后首轮验证仍复现 3 组（10:45:29→30、10:45:41→42、10:46:13→14，对象身份方案被 StrictMode 破坏），改值快照方案后：
- 10:55:57 LoadInputs(TC) → **无** 紧随 SaveInputs；10:56:40 LoadInputs(DF) → **无** 紧随 SaveInputs；
- 11:00:56 / 11:01:13 两次 SaveInputs(DF) = 用户编辑 App URL（追加/复原 "z"）触发的 debounced 保存——编辑保存路径不回归；
- 两项目表单各自正确加载：TC 显示 `D:\EDGE\AI\codenew` + `http://localhost:5173/`；DF 显示 `C:\MCPPlayWright\DealForce` + `https://trustproxy.oneforma2.com/apps/dealforce-test/?view=dashboard`。

**顺带发现的相邻问题（已修复，2026-09-01 用户要求）**：mount 时 persist effect（写 localStorage）先于 restore 提交运行，把 per-project localStorage key 覆写为 EMPTY_INPUTS；StrictMode 下 restore effect 双调用，第二次读取的已是覆写后的空值（控制台证据：第二次 `mount: prefill inputs` 的 savedProjectName 为空）。修复：persist effect 跳过「userInputs 仍是模块级常量 EMPTY_INPUTS 对象」的运行（身份判断，StrictMode 安全；restore/项目切换重置/DB 加载/用户编辑均产生新对象，持久化不受影响）。验证：DealForce 页面 reload 前后 localStorage key 均完整保留 `project_name: "DealForce"` + `C:\MCPPlaywright\DealForce` 数据；`tsc --noEmit` 零错误。

## What Changes

- 修复 [HarnessConsole.tsx](../../../CN_Digital_AITesting_MCPPlaywrightWeb/src/pages/HarnessConsole/HarnessConsole.tsx) 中 load→prefill→save 的幂等回写（已实施）：引入 `loadedInputsSnapshotRef`（JSON 值快照）+ `inputsLoadVersion` 计数 + 快照 effect（声明于 debounced save effect 之前），save effect 通过值比较跳过"表单仍等于 DB 加载快照"的运行——StrictMode 安全、时序无关；详见上方「修复」小节。
- 不改任何 DB 层（审计确认 DB 层隔离正确，无需变更）。
- 不改 CQ 质量报告文件链路（per-project slug 目录隔离成立；无 report 时前端已显示空态）。

## Impact

- Affected code: `CN_Digital_AITesting_MCPPlaywrightWeb/src/pages/HarnessConsole/HarnessConsole.tsx`（仅 gate 时序，约 10 行）
- Affected specs: harness-console-ux-fixes（Task 2 的 load/save 语义微调，行为不变）
- 无 breaking change；DB schema、API 契约均不变

## ADDED Requirements

### Requirement: 加载不回写（No Save-After-Load）
系统 SHALL 在「从 DB 加载 Step 2 inputs → projectId/名称 prefill 修正」链路完成后，不因链路自身引发的状态变更触发 SaveInputs 回写。

#### Scenario: 正常加载
- **WHEN** 用户切换到某项目且该项目有 DB 存档
- **THEN** LoadInputs 拉取存档填充表单，且后端日志中不出现紧随其后的 SaveInputs 调用（用户未做任何编辑时）

#### Scenario: 用户编辑仍正常保存
- **WHEN** 加载完成后用户修改任一表单字段
- **THEN** debounced SaveInputs 照常触发（既有行为不回归）

## MODIFIED Requirements

（无）

## REMOVED Requirements

（无）
