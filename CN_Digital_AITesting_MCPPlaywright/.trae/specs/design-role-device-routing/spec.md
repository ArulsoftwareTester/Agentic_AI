# Appium 按 Role 路由多模拟器设计 Spec（设计文档先行）

## Why

多个模拟器并行运行时（各自不同的 Appium server url:port），app case 需要按其 Role 字段路由到正确的模拟器并启动正确的 app。现状是单机单模拟器隐式假设：C# 全程不传 Appium 参数（intent JSON 仅注入 platform 0/1/2），Python 读进程级单值 `APPIUM_SERVER_URL`，caps 硬编码 `android-debug.apk` 且无 udid/deviceName——多模拟器路由的三个环节（配置载体/下发通道/会话消费）全部缺失。

## What Changes

- **产出** `docs/appium-device-routing-by-role-design.md` 设计文档（本 spec 阶段零源码改动），以勘测事实为锚点给出：
  - **配置载体**：新表 `TestCaseDeviceConfig`（RoleId 字符串唯一键 + AppiumServerUrl/DeviceUdid/DeviceName/PlatformVersion/DefaultAppPackage/ExtraCapabilitiesJson/IsActive）——Role 在测试域是 TestCaseEntity.RoleId 自由字符串（非 SysRole 外键），配置按该字符串挂载；管理界面仿 Project Setting App 配置区模式
  - **下发通道**：仿 Environment userCredentials 成熟先例（OrchestratorEngine.cs:743-752 组 base64 JSON 入 inputs）——Engine 按 case RoleId 查 DeviceConfig 组 `deviceProfile` 与 userCredentials 并列下发 → StepExecutor 仿 InjectPlatformIntoIntentJson（:2208-2231）注入 intent JSON `device_profile` 字段
  - **Python 消费**：`device_profile` 可空 dict——server_url 覆盖 rest client base、udid/deviceName/platform_version 注入 caps merge 点（appium_manager.py:204-223）、app 包覆盖 android-debug.apk 硬编码（StartUrl `app://<pkg>` case 级优先于 Role 级默认）
  - **会话隔离**：session 池 key 从 platform 时间戳兜底改为 `(server_url, udid)` 维度；并行 systemPort/wdaPort 按 APPIUM_MAX_SESSIONS 槽位递增分配（8200+slot），消除多 session 端口冲突
  - **缺省链（diff=0）**：case 无 Role 或 Role 无配置 → 现行为不变（APPIUM_SERVER_URL 单值 + 硬编码 caps）；逐级覆盖序 StartUrl app:// > Role DefaultAppPackage > 现硬编码
  - **Precheck**：appium_connectivity_precheck 按 Role 配置校验 server 可达 + udid 在线，环境不可用仍非阻塞 skipped
  - **不做**：设备池动态调度/抢占排队（同 Role 串行已有 LoginMutex 管道复用）；iOS 真机签名细节；SysRole 权限角色体系不动

## Impact

- Affected specs：与 fix-appium-runtime-result-contract / unify-platform-alias-contract 平行（执行路由前置渠道层）
- Affected code（设计文档需给锚点）：C# OrchestratorEngine/StepExecutor 注入点、新 Entity/BLL/迁移、TestCaseController 配置 CRUD；Python appium_manager/appium_rest_client/nl_tools_registry；Web 设备配置管理页
- 关键勘测锚点：TestCaseEntity.RoleId:212-213（string 自由文本）、TestCaseEnqueueService.cs:287-361（LoginMutex 同 Role 串行）、OrchestratorEngine.cs:743-752/:817-818（userCredentials 下发先例）、OrchestratorStepExecutor.cs:2208-2231（platform 注入点）、appium_manager.py:204-223（caps 组装+merge 覆盖点）、appium_rest_client.py:48-61（POST /session W3C 直连）、nl_tools_registry.py:1129-1140（session 兜底 key）

## ADDED Requirements

### Requirement: Role→模拟器路由设计文档
系统 SHALL 提供以勘测锚点为依据的完整设计：数据模型（表/迁移/CRUD）、C# 下发通道（仿 userCredentials）、Python 会话消费（caps 注入 + server 覆盖 + 端口槽位分配）、缺省链 diff=0 论证、Precheck 扩展、管理界面方案、分阶段任务拆分与验收标准。

#### Scenario: 设计可落地
- **WHEN** 团队按文档实施
- **THEN** 每个改造点有文件:行号锚点与验收口径，无配置场景行为与现状完全一致

#### Scenario: 并行安全
- **WHEN** 跨 Role 的多个 App case 并行执行
- **THEN** 各自路由到配置的 (server, udid)，systemPort/wdaPort 槽位隔离，互不冲突
