# Platform 类型数据存储机制调研 Spec

## Why

用户 review Appium 适配代码后提出疑问："不同的测试案例的平台类型数据是如何存储的，没看到有对表结构的调整呢"。需要一份权威说明：platform 数据的存储载体是什么、为什么零 DB 加列是设计决策而非遗漏、以及各写入路径（UI 创建/编辑、harness 导入、回写）如何保证该键不丢失。

## 已核实的关键事实（spec 写作输入）

- `TestStepComplete`（TSC）列是**既有的** `nvarchar(max)` JSON 大列（EF 迁移 `20251022061229_addBreakingChange.cs` L115 即存在），platform 无需新列
- platform 存 TSC JSON **顶层 "platform" 键**；C# `TestPlatformHelper.ResolveFromEntity` 解析（"ios"→2、"app"/"android"/"mobile"→1、"web"→0、未知落出→StartUrl `app://` 兜底）
- 写入侧 `MapInputPlatformToKey`：前端 int 0-4（1/2=Android、3/4=iOS）归一为 `"app"`/`"ios"`（0 不注入）
- 保护机制：`TestStepSaveMergeHelper.cs` L72-76（P-Platform-Persist，UI 保存步骤时保留顶层 platform 键）、`WriteBackBLL` `PreservePlatformOnWriteBack` + `HasPlatformKey` 早退（防序列化往返丢失）
- harness 侧：case JSON 顶层 platform（`case_generator_v2.save_cases` 盖章，统一别名契约 `resolve_platform_value`，`case_importer` 导入分流）——platform 载体 = case JSON 顶层 platform 字段 + StartUrl `app://` 前缀兜底，**零 DB 加列**（spec adapt-appium-to-harness 的明确设计决策）

## What Changes

- **新建** `docs/platform-data-storage-reference.md`（CMP 仓）：platform 数据存储机制全景
- 只读调研，不修改任何源代码

## Impact

### Affected specs
- 结论须与 `adapt-appium-to-harness`（零 DB 加列决策来源）、`fix-appium-runtime-result-contract`（运行时消费）一致

### Affected code
- 仅新增 1 个 docs 文件
- 只读调研对象：`TestPlatformHelper.cs`、`TestStepSaveMergeHelper.cs`、`WriteBackBLL.cs`、`TestCaseEntity`/EF 迁移、`case_generator_v2.py`、`case_importer.py`、前端 `TestSuite.tsx`

## ADDED Requirements

### Requirement: 存储机制全景文档

系统 SHALL 提供以存储载体为单元的 platform 数据说明文档，每个结论附代码证据（文件:行号）。

#### Scenario: 回答"为什么没有表结构调整"
- **WHEN** 文档完成
- **THEN** 明确说明 platform 存于既有 TSC nvarchar(max) JSON 列顶层键 + StartUrl 前缀兜底，零 DB 加列是 spec 决策，并给出"若加列会怎样"的权衡说明

#### Scenario: 三载体矩阵完整
- **WHEN** 文档完成
- **THEN** 覆盖 TSC JSON 顶层键 / StartUrl `app://` 前缀 / harness case JSON 顶层键三个载体，每个载体列出写入方、读取方、兜底关系、保护机制

#### Scenario: 端到端流转可追溯
- **WHEN** 读者按文档流转图走一遍
- **THEN** 能从 UI 创建（前端 int 0-4）追到 TSC 落库、执行路由（ResolveTestPlatform int）、harness 导入（case JSON→TSC→RunHistory）、回写保护全链路
