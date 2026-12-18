# Role 设备路由实施 Spec

## Why

设计文档 `docs/appium-device-routing-by-role-design.md`（spec design-role-device-routing 已批准）给出完整方案。本 spec 按 §9 Phase1-5 实施。

## What Changes

- Phase1（C# 数据层）：TestCaseDeviceConfigEntity + EF 幂等迁移 + BLL/Service + TestCaseController CRUD（仿 RoleHandle 三件套）
- Phase2（C# 下发）：Engine BuildDeviceProfileAsync（RoleId 查配置 + StartUrl app:// case 级覆盖）→ inputs["deviceProfile"]；StepExecutor 仅 _testPlatform>0 注入 intent device_profile；DeviceProfileContractTests 跨仓互锁
- Phase3（Python 消费）：device_profile 白名单解析（DEVICE_PROFILE_KEYS frozenset）+ caps 四层 merge + 双轨会话池（无 profile 原路径 diff=0）+ SlotLedger 端口槽位（systemPort=8200+slot/wdaPort=8300+slot）
- Phase4（Web UI）：设备配置管理页（Role + 设备参数 + 连通性测试按钮）
- Phase5（Precheck）：appium_connectivity_precheck 按 Role 查配置校验 server/udid，不可达非阻塞 skipped
- 硬约束：无 profile 场景逐字节 diff=0；同 Role 串行复用 LoginMutex 零新增排队

## ADDED Requirements

### Requirement: Role 路由可配置可执行
配置 Role→模拟器后，App case 执行 SHALL 路由到配置的 (server, udid) 并启动覆盖序正确的 app；并行不冲突；无配置行为与现状一致。

#### Scenario: 路由与兜底
- **WHEN** 配置了 Role 的 App case 执行 THEN 连到配置 server/udid、caps 带 udid/systemPort 槽位；**WHEN** 无配置 THEN 走原 APPIUM_SERVER_URL 路径（diff=0）
