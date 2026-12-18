# App 测试 Web 端操作流程设计 Spec（设计文档先行）

## Why

Appium App 测试执行链路已完备，但 Web 页面操作入口存在断层：项目设置（Project Setting 弹窗只有 Project Name/In use/MCP Tools）无 App 渠道配置；平台只在 TestSuite 创建抽屉可选，独立用例页与编辑模式无平台入口，步骤占位符/校验不随平台联动。用户全程在 Web 页面操作，App 测试需要与 Web 用例同构、人性化的页面操作流程。

**本次范围（用户确认）**：①项目级 App 配置设计；②创建流程平台联动设计。用例列表平台列/筛选**不在**本次范围（记录为后续可选项）。交付形态：**先设计文档供确认，确认后另立实施 spec**，本 spec 不改代码。

## What Changes

- **新建** `docs/app-ux-journey-design.md`：操作流程设计文档，含页面流转与线框（文字线框）描述
- 设计一：**项目级 App 配置**——Project Setting 弹窗扩展 App 配置区（平台类型、Appium server 等渠道参数），含存储方案（遵守零 DB 加列原则，若需项目实体扩展 JSON 需论证）、保存链路、与 harness `config.yaml` 的关系
- 设计二：**创建流程平台联动**——所有创建/编辑入口统一平台下拉，步骤占位符与校验随平台联动（复用 createTestCase.tsx 已有联动逻辑），编辑模式可查看/修改平台
- 设计需明确项目级默认平台与用例级平台的继承/覆盖关系
- 不修改任何源代码

## Impact

### Affected specs
- `fix-appium-runtime-result-contract`（执行链路前提）、`unify-platform-alias-contract`（平台契约）、`audit-platform-data-storage`（TSC platform 存储机制，设计的存储依据）

### Affected code
- 仅新增 1 个 docs 文件
- 设计涉及的实施候选（后续 spec）：Web（Project Setting 弹窗、CreateTestCaseDrawer、独立用例页）、WebApi（项目配置保存/读取链路）

## ADDED Requirements

### Requirement: 现有旅程与承载能力基线

文档 SHALL 以代码证据说明：现有用例旅程五段骨架、Project Setting 弹窗的组件结构与保存 API、项目实体的字段承载能力（有无扩展 JSON 可存 App 配置）、各创建/编辑入口的平台字段现状。

#### Scenario: 设计有据
- **WHEN** 给出任何设计决策
- **THEN** 附现状证据（文件:行号），标明"复用/扩展/新增"

### Requirement: 项目级 App 配置设计

文档 SHALL 给出 Project Setting 弹窗 App 配置区的完整交互设计：线框描述、字段清单（每字段含类型/默认值/校验）、存储方案（零 DB 加列优先）、保存与读取链路、与 harness 项目 config.yaml 的联动关系。

#### Scenario: 配置可操作
- **WHEN** 用户打开项目的 Project Setting
- **THEN** 能在页面上完成 App 渠道配置（平台类型、Appium server 等），保存后创建用例/执行时自动继承，无需改文件

### Requirement: 创建流程平台联动设计

文档 SHALL 给出全部创建/编辑入口统一平台下拉的设计：入口清单（TestSuite 抽屉、独立用例页、编辑模式）、默认值取自项目级配置、步骤占位符与校验随平台切换、编辑模式可查看/修改。

#### Scenario: 全入口一致
- **WHEN** 用户从任一入口创建或编辑用例
- **THEN** 平台选择行为一致：默认继承项目配置，切换平台后步骤输入提示/校验同步变化，编辑已有用例可见且可改平台

### Requirement: 改造点可立项

文档 SHALL 将设计拆解为可实施的改造点清单（端归属、文件锚点、验收草案），直接作为后续实施 spec 的输入。

#### Scenario: 确认后可立即立项
- **WHEN** 用户确认设计文档
- **THEN** 改造点清单无需再调研即可转为实施 spec
