# App 测试 Web 端操作流程实施 Spec

## Why

设计文档 `docs/app-ux-journey-design.md`（spec design-app-ux-journey，用户已确认）给出了项目级 App 配置与创建流程平台联动的完整设计与改造点清单（§5）。本 spec 实施其中 P0-1~4 与 P1-1~2。

## What Changes

- P0-1（Web）：双份 CreateTestCaseDrawer 收敛为共享组件，Site/McpTestSuite 入口补平台下拉与联动占位符
- P0-2（WebApi）：ProjectEntity 新增 AppSettingsJson 列（EF 迁移）+ ProjectCreateOrUpdateInput/Controller/Service 扩展 + 项目查询 API 透出
- P0-3（Web）：Project Setting 弹窗 setting tab 新增 App 渠道配置区（默认平台 + Appium Server，回显与校验）
- P0-4（Web）：创建抽屉默认平台继承项目配置（Android→1、iOS→3 族默认）
- P1-1（WebApi）：用例详情 API 透出解析后 platform int（服务端 ResolveFromEntity）
- P1-2（Web）：用例详情页基本信息区平台查看/修改控件
- 不做（设计 §5 out-of-scope）：列表平台列/筛选；deviceName/caps；P2-1 config.yaml 联动

## Impact

- Affected code：Web（src/components/CreateTestCaseDrawer 新共享组件、constants/platform.ts、ActionModal/ProjectSelector、Site/McpTestSuite/TestSuite 引用方、SiteDetail/testCasePage）；WebApi（ProjectEntity/迁移/DTO/Controller/Service、用例详情接口）
- 约束：既有 Web 用例旅程 diff=0（新字段可空、默认行为不变）；MapInputPlatformToKey/P-Platform-Persist 既有保护不改动

## ADDED Requirements

### Requirement: 项目级 App 配置可页面操作
用户 SHALL 在 Project Setting 弹窗完成默认平台与 Appium Server 配置，保存后重开回显。

#### Scenario: 保存回显
- **WHEN** 配置默认平台 Android 并保存后重新打开弹窗
- **THEN** 下拉显示 Android，DB AppSettingsJson 含 appPlatform=android

### Requirement: 全入口平台联动
三个创建入口（TestSuite/Site/McpTestSuite）SHALL 均提供平台下拉与占位符联动，默认值继承项目配置；详情页 SHALL 可查看/修改平台。

#### Scenario: 继承与保留
- **WHEN** 项目默认 Android 时新建用例（不传细分）THEN 预选 Android 族；**WHEN** 编辑用例未改平台保存 THEN TSC 顶层 platform 键保留原值
