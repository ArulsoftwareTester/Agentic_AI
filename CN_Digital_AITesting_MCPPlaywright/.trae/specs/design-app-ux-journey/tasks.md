# Tasks

- [x] **Task 1: 现状调研（只读）**
  - [x] SubTask 1.1: Project Setting 弹窗现状——前端组件结构与两个 tab（Setting/MCP Tools）的字段、保存 API 与链路；项目实体（TestCaseProject）字段承载能力：有无扩展 JSON 列可存 App 配置（零 DB 加列可行性）
  - [x] SubTask 1.2: 创建/编辑入口盘点——TestSuite 创建抽屉（platform 下拉 0-4、占位符联动 L47-75、默认 0）、独立用例页（SiteDetail/testCasePage、GroupPage）的创建/编辑入口有无平台字段、编辑模式现状；WebApi CreateOrUpdateTestcase 输入模型对 platform 的支持；项目级默认平台与用例级平台的继承关系现状

- [x] **Task 2: 撰写 docs/app-ux-journey-design.md**
  - [x] SubTask 2.1: 现有旅程基线（五段骨架 + 证据，为设计服务）
  - [x] SubTask 2.2: 设计一——项目级 App 配置：弹窗线框（文字）、字段清单（类型/默认值/校验）、存储方案（零 DB 加列优先）、保存/读取链路、与 harness config.yaml 联动
  - [x] SubTask 2.3: 设计二——创建流程平台联动：全入口下拉统一（含独立用例页与编辑模式）、默认值继承项目配置、占位符/校验联动、项目级与用例级平台的继承/覆盖关系
  - [x] SubTask 2.4: 改造点清单（端归属、文件锚点、验收草案）+ 明确 out-of-scope 项（列表平台列/筛选）

- [x] **Task 3: 验收**
  - [x] SubTask 3.1: 每个设计决策附现状证据与"复用/扩展/新增"标注
  - [x] SubTask 3.2: 三原则检查（既有 Web 旅程不变、App 横向扩展、差异仅渠道层；零 DB 加列或论证充分）
  - [x] SubTask 3.3: 零源码改动（仅新增 1 个 docs 文件）；改造点清单可直接转实施 spec

# Task Dependencies
- Task 1 → Task 2 → Task 3（串行；Task 1 两个子任务可并行调研）
