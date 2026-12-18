# Appium App Case 按 Role 路由多模拟器 — 设计文档

> Spec: `design-role-device-routing`（`.trae/specs/design-role-device-routing/spec.md`）
> 状态：设计文档（本阶段零源码改动）
> 关联：与 `fix-appium-runtime-result-contract` / `unify-platform-alias-contract` 平行（执行路由的前置渠道层）

---

## 1. 背景与现状锚点

### 1.1 需求

多模拟器并行运行时（各自独立的 Appium server `url:port`），app case 需要按其 **Role** 字段路由到正确的模拟器并启动正确的 app。现状是**单机单模拟器隐式假设**：

| 环节 | 现状 | 后果 |
|---|---|---|
| 配置载体 | 无任何 Role→设备配置存储 | 无法表达"哪个 Role 用哪台模拟器" |
| C# 下发通道 | C# 全程不传 Appium 参数，intent JSON 仅注入 platform 0/1/2 | Python 只能读进程级单值环境变量 |
| Python 会话 | caps 硬编码 `android-debug.apk`、无 udid/deviceName；server 读单值 `APPIUM_SERVER_URL` | 多模拟器路由的三个环节全部缺失 |

### 1.2 勘测事实（全部已核实，含文件:行号）

**C# 侧（本仓 `CN_Digital_AITesting_MCPPlaywright`）**

- `YiSha.Entity\YiSha.Entity\AIMCPPlaywright\TestCaseEntity.cs:212-213`
  `RoleId` 是 `[StringLength(200)] public string RoleId`——测试域**自由字符串**，不是 SysRole 外键；登录判断由 OrchestratorEngine 按 RoleId + AgentAccountSecret 间接决定（:181-185 注释）。
- `YiSha.Business\YiSha.Business\AIMCPPlaywright\TestCaseEnqueueService.cs:287-361`
  LoginMutex 启用时的入队流程：`BuildLoginKeyMapAsync`（:290）→ `LoginMutexGroupingLogic.GroupByLoginKey`（:293，**按 RoleId 字符串分组**）→ 互斥组首 case `NoStart`、其余 `Deferred(LoginMutex)`（:326-377）。即：**同 Role 串行管道已存在**，跨 Role 天然并行。
- `YiSha.Business\YiSha.Business\AIMCPPlaywright\Orchestrator\OrchestratorEngine.cs:743-752`
  `userCredentials` 匿名对象（url/homePageUrl/name/password/extensionSecret/environmentId/projectId）——**base64 JSON 下发的成熟先例**；:810 `ResolveTestPlatform(tc)`；:812-835 组 `inputs` 字典，:817-818 `SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(userCredentials))` 入 `["userCredentials"]`；:834 platform 透传（0=Web, 1=Android, 2=iOS）。
- `OrchestratorEngine.cs:1158-1161` — `ResolveTestPlatform` 薄委托 `TestPlatformHelper.ResolveFromEntity`（TSC JSON top-level `platform` 优先，`StartUrl "app://"` 前缀兜底，:806-809 注释）。
- `Orchestrator\OrchestratorStepExecutor.cs:2209-2232`
  `InjectPlatformIntoIntentJson(intentJson, testPlatform)`——**intent 注入的成熟先例**：`testPlatform<=0` 原样返回（Web 字节不变），仅缺失时添加不覆盖。调用点 5 处：:1915 / :3616 / :4146 / :4694 / :7744，形态一致（audit checklist 已确认）。
- StepExecutor 参数管道：`ExecuteAllStepsAsync(..., int testPlatform = 0)`（:2350-2367，可选参数保持旧调用点编译）→ :2385-2386 缓存 `_testPlatform`（字段声明 :86）→ 5 个注入点消费。中间层 `OrchestratorPhaseExecutor.cs:915` 同名透传（:911-913 注释同款）。
- 迁移幂等模式：`YiSha.Data\YiSha.Data.EF\Migrations\20260924000000_AddProjectAppSettings.cs`
  `ADD COLUMN` 包裹在 `INFORMATION_SCHEMA.COLUMNS` 存在性检查内（:34-44），`Down()` 同样幂等（:51-60），仿 `20260908020000_AddRoleHandleFieldsToTestCaseEntity`（:23 注释）。
- CRUD API 三件套形态：`YiSha.Web\YiSha.Admin.WebApi\Controllers\TestCaseController.cs`
  :6712-6733 `GetRoleHandleSummary`（[HttpGet] + 参数校验 + `{Tag, Data|Message}`）、:6751-6790 `UpdateRoleHandleStatus`（[HttpPost] + 请求模型 + 业务异常分类返回）、:6805-6860 `ConfirmRoleHandle`（[HttpPost] + 复用既有服务）。
- null-不覆盖的保存先例：`ProjectController.cs:92-103`（AppSettingsJson 仅在非 null 时覆盖）。

**Python 侧（仓 `CN_Digital_AITesting_MCPPlaywrightCMP`）**

- `src\mcp_server\nl_tools_registry.py:1126-1158`
  `platform>0` 分支：:1129 `get_appium_manager()`；:1130-1133 `session_id` 兜底 **`f"appium-{_platform}-{int(time.time())}"`**（时间戳 → 每步新建 session）；:1134-1138 `get_or_create_session(session_id, platform, capabilities=parsed.get("capabilities", {}))`；:1141 `release_session(_session_id)`。
- `src\appium_server\appium_manager.py`
  :47-50 进程级环境变量 `APPIUM_SERVER_URL` 等（**单值假设**）；:52-54 `_sessions: dict[session_id → AppiumRestClient]`；:57-62 **`APPIUM_MAX_SESSIONS`（默认 4）→ `asyncio.Semaphore`**（裸信号量，不暴露槽位序号）；:93-128 `get_or_create_session`（semaphore + `_sessions_lock`，命中即刷新 idle）；:130-139 `release_session`（仅刷新 idle 时间戳）；:156+ 空闲回收循环（`APPIUM_IDLE_TIMEOUT`=600s）；:191-246 `_create_driver`——**caps 组装 + merge 覆盖点**：:204-205 `APPIUM_APPS_DIR` / `APPIUM_SERVER_URL`（env）；:207-220 caps 组装（Android：`uiautomator2` + **`app = android-debug.apk` 硬编码 :210**；iOS：`XCUITest` + **`wdaPort`（env `IOS_WDA_PORT`，默认 8100，无 `appium:` 前缀）:214** + `autoDismissAlerts` :220）；:222-223 **`caps.update(capabilities)` merge 点**；:227-244 4 次指数退避重试（base=2s ±0.5s 抖动）。
- `src\appium_server\appium_rest_client.py:45-61`
  `create_session(base_url, capabilities)`——**POST `{base}/session` W3C 直连**：`{"capabilities": {"alwaysMatch": caps, "firstMatch": [{}]}}`（:48-49），sessionId 双风格解析（:57-58）。`base_url` 即 `self.base_url`，后续所有调用拼在其下——**server 覆盖的唯一切入点**。
- `scripts\semantic_harness\_80_precheck\appium_connectivity_precheck.py`
  :60 默认 `http://127.0.0.1:4723`；:76-88 URL 解析序 `FAKE_APPIUM_URL > APPIUM_SERVER_URL > 默认`；:107-136 结果条目构造器（`precheck_kind: "appium_connectivity"`，verdict 闭集 passed/failed/skipped）；:171-233 `run()`——批级 `/status` 探测（:188）→ 可选 session smoke（:205）→ **同一 verdict 扇出到每个 case**；:197-203 不可达 → `skipped`（**非阻塞**，镜像 Web precheck 浏览器崩溃语义，不写 Blocked）；:205-221 smoke 失败 → `failed`（case_importer 盖 `RunStatus=Blocked`）。
- harness 已有 **DB 直连先例**：`_90_pipeline\case_importer.py:225-250`（pymssql 优先、pyodbc 兜底的 `get_db_connection`）。
- 测试基建：`tests\appium_server\fake_appium_server.py`——纯标准库 W3C stub（`http.server + threading`，:18-23 约束注释），`monkeypatch.setenv("APPIUM_SERVER_URL", server.base_url)` 或直接传 `base_url` 即可全链路走真实 HTTP 往返。

**Web UI 侧（仓 `CN_Digital_AITesting_MCPPlaywrightWeb`）**

- Project Setting App 配置区模式的消费端：`src\hooks\useProjectDefaultPlatform.ts`（读取 Project Setting 保存的 `AppSettingsJson: {appPlatform, appiumServerUrl}` 映射创建抽屉默认平台）——即"项目级 App 渠道配置"由 C# `ProjectController` 保存、React 端读取的既有闭环，本设计的设备配置页沿用同一协作模式。

---

## 2. 总体架构

```
┌───────────────────────────────────────────────────────────────────────────────┐
│ C# 执行域（CN_Digital_AITesting_MCPPlaywright）                                │
│                                                                               │
│  TestCaseEnqueueService.cs:287-361                                            │
│  ┌──────────────────────────────────────────┐                                 │
│  │ 入队: 按 RoleId 字符串分组 (LoginMutex)   │                                 │
│  │  同 Role → 串行链 (首 NoStart 余 Deferred) │──跨 Role 天然并行──┐             │
│  └──────────────────────────────────────────┘                   │             │
│                          ↓ 每 case 执行                          │             │
│  OrchestratorEngine.cs:743-835                                  │             │
│  ┌──────────────────────────────────────────────────────────┐   │             │
│  │ ① ResolveTestPlatform(tc) (:810) → 0/1/2                  │   │             │
│  │ ② 按 tc.RoleId 查 TestCaseDeviceConfig (IsActive=1) [新增] │   │             │
│  │ ③ 组 deviceProfile base64 JSON  (仿 :743-752 userCredentials)│ │             │
│  │    StartUrl app://<pkg> 覆盖 Role 默认 appPackage          │   │             │
│  │ ④ inputs["deviceProfile"] 与 userCredentials 并列 (:817-818)│  │             │
│  └──────────────────────────────────────────────────────────┘   │             │
│                          ↓ ExecuteAllStepsAsync 新可选参数        │             │
│  OrchestratorStepExecutor.cs (:915 PhaseExecutor 透传)           │             │
│  ┌──────────────────────────────────────────────────────────┐   │             │
│  │ InjectDeviceProfileIntoIntentJson [新增, 仿 :2209-2232]    │   │             │
│  │   _testPlatform>0 且 deviceProfile 非空 → intent JSON      │   │             │
│  │   注入 "device_profile" 键 (snake_case 线格式)             │   │             │
│  │   Web (platform=0) 永不注入 → 字节不变                      │   │             │
│  └──────────────────────────────────────────────────────────┘   │             │
└────────────────────────────────────────────────────│───────────┘             │
                                                     ↓ MCP (5 注入点共用 intent)
┌───────────────────────────────────────────────────────────────────────────────┐
│ Python MCP 域（CN_Digital_AITesting_MCPPlaywrightCMP）                         │
│                                                                               │
│  nl_tools_registry.py:1126-1158                                               │
│  ┌──────────────────────────────────────────────────────────┐                 │
│  │ parsed["device_profile"] 白名单校验 [新增]                 │                 │
│  │ → get_or_create_session(platform, device_profile, caps)   │                 │
│  │   session_id 兜底键改造: (server_url, udid) 维度            │                 │
│  └──────────────────────────────────────────────────────────┘                 │
│                          ↓                                                    │
│  appium_manager.py:191-246  _create_driver                                     │
│  ┌──────────────────────────────────────────────────────────┐                 │
│  │ 槽位分配: SlotLedger (0..N-1, N=APPIUM_MAX_SESSIONS) [新增] │                 │
│  │ caps merge 序: 现组装(:207-220) → udid 族+app →            │                 │
│  │   extra_capabilities → intent capabilities(:222-223 不动)   │                 │
│  │   systemPort=8200+slot / wdaPort=8300+slot [新增]           │                 │
│  │ server_url 覆盖 env 单值 (:205)                             │                 │
│  │ 同 (server_url, udid) 串行队列 (per-key lock) [新增]         │                 │
│  └──────────────────────────────────────────────────────────┘                 │
└──────────┬──────────────────────────────────┬─────────────────────────────────┘
           ↓                                  ↓
  ┌──────────────────┐              ┌──────────────────┐
  │ Appium Server #A │              │ Appium Server #B │   …×N (url:port 各异)
  │ localhost:4723   │              │ localhost:4733   │
  └────────┬─────────┘              └────────┬─────────┘
           ↓                                 ↓
  ┌──────────────────┐              ┌──────────────────┐
  │ 模拟器 A (udid-A) │              │ 模拟器 B (udid-B) │   Role-A case ↔ A
  │ Role-A 配置指向   │              │ Role-B 配置指向   │   Role-B case ↔ B
  └──────────────────┘              └──────────────────┘
```

数据流一句话：**Enqueue 按 Role 串行 → Engine 按 RoleId 查配置组 base64 JSON → StepExecutor 注入 intent → Python 白名单解析 → caps merge + 端口槽位 → 定向 `POST {server}/session`**。

---

## 3. 数据模型与管理界面

### 3.1 新表 `TestCaseDeviceConfig`（DDL 级描述）

| 列 | 类型 | 约束 | 说明 |
|---|---|---|---|
| Id | BIGINT IDENTITY | PK | |
| RoleId | NVARCHAR(200) | NOT NULL，**唯一过滤索引**（`WHERE BaseIsDelete = 0`） | 挂载键 = `TestCaseEntity.RoleId` 自由字符串（TestCaseEntity.cs:212-213），软删后可复用同名 Role |
| AppiumServerUrl | NVARCHAR(500) | NOT NULL | 例 `http://127.0.0.1:4733`（含 scheme，无尾斜杠归一） |
| DeviceUdid | NVARCHAR(100) | NULL | `adb devices` 的 udid / iOS udid；空 = 由 Appium server 自选空闲设备 |
| DeviceName | NVARCHAR(100) | NULL | 人类可读名（avd 名称 / iPhone 名），仅注入 caps 不参与路由键 |
| PlatformVersion | NVARCHAR(50) | NULL | 例 `14`、`17.5`（字符串，Appium 接受） |
| DefaultAppPackage | NVARCHAR(200) | NULL | Role 级默认包名；被 case 级 StartUrl `app://<pkg>` 覆盖 |
| ExtraCapabilitiesJson | NVARCHAR(MAX) | NULL | Role 级自由 caps（JSON object），merge 序最高（§6 矩阵） |
| IsActive | BIT | NOT NULL DEFAULT 1 | 停用 = 路由降级回默认链（§6） |
| BaseIsDelete / BaseCreateTime / BaseModifyTime / BaseCreatorId | — | NOT NULL / NULL | YiSha 审计字段，实体继承 `BaseExtensionEntity`（BaseEntity.cs:121-131 契约） |

设计理由（已定决策）：Role 是测试域自由字符串而非 SysRole 外键，且同 Role 串行管道（TestCaseEnqueueService.cs:287-361）已按该字符串分组——配置载体选择**按同一字符串挂载**，零侵入既有权限体系；独立新表而非塞进 Project.AppSettingsJson，因为键粒度是 Role 不是 Project，且需要 IsActive/审计字段。

### 3.2 迁移（仿 20260924000000_AddProjectAppSettings 幂等模式）

新迁移 `2026MMDD000000_AddTestCaseDeviceConfig`，文件放 `YiSha.Data\YiSha.Data.EF\Migrations\`，形态完全对齐 20260924000000_AddProjectAppSettings.cs：

```sql
-- Up(): 幂等建表 + 幂等索引（INFORMATION_SCHEMA 存在性检查包裹，:34-44 同款）
IF OBJECT_ID(N'dbo.TestCaseDeviceConfig', N'U') IS NULL
BEGIN
    CREATE TABLE [dbo].[TestCaseDeviceConfig] (
        [Id] BIGINT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        [RoleId] NVARCHAR(200) NOT NULL,
        [AppiumServerUrl] NVARCHAR(500) NOT NULL,
        [DeviceUdid] NVARCHAR(100) NULL,
        [DeviceName] NVARCHAR(100) NULL,
        [PlatformVersion] NVARCHAR(50) NULL,
        [DefaultAppPackage] NVARCHAR(200) NULL,
        [ExtraCapabilitiesJson] NVARCHAR(MAX) NULL,
        [IsActive] BIT NOT NULL DEFAULT 1,
        [BaseIsDelete] INT NOT NULL DEFAULT 0,
        [BaseCreateTime] DATETIME NULL,
        [BaseModifyTime] DATETIME NULL,
        [BaseCreatorId] BIGINT NULL
    );
END
IF NOT EXISTS (SELECT 1 FROM sys.indexes
               WHERE name = 'UX_TestCaseDeviceConfig_RoleId'
                 AND object_id = OBJECT_ID(N'dbo.TestCaseDeviceConfig'))
BEGIN
    CREATE UNIQUE INDEX UX_TestCaseDeviceConfig_RoleId
        ON [dbo].[TestCaseDeviceConfig]([RoleId])
        WHERE [BaseIsDelete] = 0;   -- 软删行不占唯一键
END
-- Down(): DROP INDEX IF EXISTS + DROP TABLE IF EXISTS（同样幂等）
```

EF 侧同步新增 `TestCaseDeviceConfigEntity : BaseExtensionEntity`（YiSha.Entity）、Repository 注册、`SqlServerDbContext` DbSet。

### 3.3 CRUD API（挂 TestCaseController，仿 RoleHandle 三件套形态）

挂在 `YiSha.Web\YiSha.Admin.WebApi\Controllers\TestCaseController.cs`，响应统一 `{Tag, Data|Message}`，参数校验失败直接返回 `Tag=0`（:6714-6718 同款），业务异常分类捕获（:6772-6789 同款）：

| API | 语义 | 仿照锚点 |
|---|---|---|
| `GET /TestCase/GetDeviceConfigList?keyword=&includeInactive=` | 列表（RoleId/设备名/服务器摘要），支持按 Role 关键字过滤 | GetRoleHandleSummary :6712-6733 |
| `GET /TestCase/GetDeviceConfig?id=` | 单条详情（ExtraCapabilitiesJson 原文回显） | 同上 |
| `POST /TestCase/SaveDeviceConfig` | Upsert：新建时 RoleId 已存在（活跃行）→ `Tag=0` 拒绝；编辑时校验 RoleId 唯一性；ExtraCapabilitiesJson 做 JSON-object 语法校验（反序列化必须成功且为 object，否则拒绝——**不下发畸形 caps 到设备**） | UpdateRoleHandleStatus :6751-6790（请求模型 + InvalidOperationException→拒绝） |
| `POST /TestCase/DeleteDeviceConfig` | 软删（BaseIsDelete=1），同 Role 执行中 case 的降级语义见 §10 | ConfirmRoleHandle :6805-6860 |
| `POST /TestCase/TestDeviceConfigConnectivity` | 入参 `{id}` 或 `{appiumServerUrl, deviceUdid}`；对 server 发 `GET /status`，再 `GET /sessions` 报告目标 udid 是否已被占用；返回 `{serverAlive, udidBusy, detail}` | precheck 同一探测逻辑复用（§8） |

BLL 层新增 `TestCaseDeviceConfigBLL`（GetList/GetEntityByRoleId/SaveForm/DeleteForm 标准 YiSha 分层）；Engine 与 Precheck 消费 `GetEntityByRoleId(roleId)`（只取 `IsActive=1 && BaseIsDelete=0` 单行）。

### 3.4 管理 UI（仿 Project Setting App 配置区模式）

**独立配置页**（非塞进现有 Case/Suite 页），协作模式对齐 Project Setting AppSettingsJson 闭环（C# 保存 → React 读取）：

```
┌─ Appium 设备路由配置 ────────────────────────────────────────────┐
│ [搜索 Role: ____________]  [仅显示启用 ☑]        [+ 新增配置]    │
│ ┌───────────────────────────────────────────────────────────┐  │
│ │ Role: checkout_operator    Server: http://127.0.0.1:4733   │  │
│ │ udid: emulator-5556  设备名: Pixel_7_API_34  版本: 14       │  │
│ │ 默认包: com.example.checkout   启用: ✓    [测试连通] [编辑] [停用]│
│ ├───────────────────────────────────────────────────────────┤  │
│ │ Role: inventory_auditor    Server: http://127.0.0.1:4723   │  │
│ │ …                                                          │  │
│ └───────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
编辑/新增抽屉（三段式）:
  ① Role 输入框（必填, trim, ≤200, 提示"与 TestCase 的 Role 字段精确匹配"）
  ② 设备参数表单（Server URL 必填; udid/设备名/版本/默认包/ExtraCapabilities JSON textarea）
  ③ [测试连通性] 按钮 → TestDeviceConfigConnectivity → 行内回显 serverAlive/udidBusy
```

页面落位 `CN_Digital_AITesting_MCPPlaywrightWeb`（React 仓），路由挂 Setting 菜单组；不做：设备池可视化、实时占用监控（属"不做"范围 §10.3）。

---

## 4. C# 下发通道

### 4.1 注入点代码级方案

**A. Engine 组装（OrchestratorEngine.cs，:743-835 区段内）**

在 :743-752 `userCredentials` 组装之后、:812 `inputs` 字典之前，新增并列查询与组装（伪代码，与 userCredentials 同生命周期、同 case 粒度，每 case 查一次非每步）：

```csharp
// P-Role-DeviceRoute: 按 case.RoleId 查设备路由配置（IsActive=1，无配置 → 不注入该键）
var deviceProfile = await BuildDeviceProfileAsync(tc);   // tc.RoleId 自由字符串

private async Task<object> BuildDeviceProfileAsync(TestCaseEntity tc)
{
    if (string.IsNullOrWhiteSpace(tc?.RoleId)) return null;          // 缺省链场景①
    var cfg = await _deviceConfigBll.GetEntityByRoleId(tc.RoleId.Trim());
    if (cfg == null || !cfg.IsActive) return null;                   // 缺省链场景②
    return new
    {
        serverUrl        = cfg.AppiumServerUrl,
        udid             = cfg.DeviceUdid,          // 可空 → Python 侧 "auto"
        deviceName       = cfg.DeviceName,
        platformVersion  = cfg.PlatformVersion,
        // app 包覆盖优先级（§6 矩阵）: case 级 StartUrl app://<pkg> > Role 级默认包
        appPackage       = ExtractStartUrlAppPackage(tc) ?? cfg.DefaultAppPackage,
        extraCapabilities = cfg.ExtraCapabilitiesJson,   // JSON object 原文（可空）
    };
}
// ExtractStartUrlAppPackage: tc.StartUrl 以 "app://" 开头 → 取其后为包名（与
// TestPlatformHelper.ResolveFromEntity 的 StartUrl 判定同一语义，Engine :806-809 注释），
// 大小写按 URL 实际值保留。case 级覆盖在 C# 组装期完成 → Python 无需感知 StartUrl。
```

`inputs` 注入（:817-818 并列处）：

```csharp
if (deviceProfile != null)
{
    inputs["deviceProfile"] = SecurityHelper.Base64Encoded(
        JsonConvert.SerializeObject(deviceProfile));   // 与 userCredentials 同款 :817-818
}
```

**B. 参数管道（Engine → PhaseExecutor → StepExecutor）**

完全复制 `testPlatform` 的管道形态（OrchestratorPhaseExecutor.cs:911-915 / OrchestratorStepExecutor.cs:2365-2367 / :2385-2386）：

1. `ExecuteAllStepsAsync` 新增可选参数 `string deviceProfileBase64 = null`（可选默认值保持旧调用点编译，与 :2365-2367 注释同款）；
2. PhaseExecutor 透传（:915 调用点加一个实参）；
3. StepExecutor 缓存字段 `private string _deviceProfileBase64;`（:86 区段，紧邻 `_testPlatform`）。

**C. StepExecutor intent 注入（仿 InjectPlatformIntoIntentJson :2209-2232）**

```csharp
internal static string InjectDeviceProfileIntoIntentJson(
    string intentJson, int testPlatform, string deviceProfileBase64)
{
    if (testPlatform <= 0) return intentJson;      // Web 永不注入（与 :2211 同守卫）
    if (string.IsNullOrWhiteSpace(deviceProfileBase64)) return intentJson;  // 无配置零改动
    try
    {
        var parsed = JObject.Parse(intentJson);
        if (parsed["device_profile"] != null) return intentJson;   // 已存在不覆盖（:2222 同款）
        // base64 JSON → snake_case 线格式（§4.2 契约映射，唯一映射点）
        var profile = MapToWireFormat(JObject.Parse(
            Encoding.UTF8.GetString(Convert.FromBase64String(deviceProfileBase64))));
        parsed["device_profile"] = profile;
        return parsed.ToString(Formatting.None);
    }
    catch (Exception ex)
    {
        LogHelper.Warn($"[StepExecutor-DeviceProfileInject] failed ({ex.Message}) — using original");
        return intentJson;   // 解析失败回退原样（:2225-2231 同款降级）
    }
}
```

5 个既有注入点（:1915 / :3616 / :4146 / :4694 / :7744）在 `InjectPlatformIntoIntentJson(...)` 旁并列加一层 `InjectDeviceProfileIntoIntentJson(..., _deviceProfileBase64)`——两函数均幂等（已存在键不覆盖），叠加顺序无影响。

### 4.2 传输格式与键集契约

三层同构、以 **snake_case 为唯一线格式**：

- **C# inputs 层**（`inputs["deviceProfile"]`）：base64(JSON, camelCase) —— 沿用 userCredentials 的 C# 匿名对象风格（:743-752），仅在注入 intent 时经 `MapToWireFormat` 一次性转 snake_case。
- **intent JSON 层**（`device_profile`）：明文 snake_case dict —— Python 直接可读，无第二次解码（intent JSON 本身已是 C#→MCP 的载体）。
- **Python 解析层**：`parsed["device_profile"]`，键集白名单闭集。

**键集契约（双侧锁死的闭集）：**

```
device_profile ⊆ { server_url, udid, device_name, platform_version,
                   app_package, extra_capabilities }
```

| wire 键 (snake_case) | C# 对象属性 | 必填 | 语义 |
|---|---|---|---|
| `server_url` | serverUrl | ✅ | Appium server 基址，覆盖 env 单值 |
| `udid` | udid | ❌ | 设备路由键后半段；缺省 = server 自选 |
| `device_name` | deviceName | ❌ | caps 注入用 |
| `platform_version` | platformVersion | ❌ | caps 注入用 |
| `app_package` | appPackage | ❌ | 已按 §6 完成 case 级覆盖后的最终 Role 侧包名 |
| `extra_capabilities` | extraCapabilities | ❌ | **JSON object 字符串**（C# 侧原文透传，Python 侧 parse 后参与 merge） |

`extra_capabilities` 保持字符串形态传输的理由：C# 侧不解释其内容（SaveDeviceConfig 已做语法校验），Python 侧失败时整包丢弃该键并记日志（降级到无 extra caps），避免一处畸形配置毒化整个 device_profile。

---

## 5. Python 消费

### 5.1 解析与白名单校验（nl_tools_registry.py:1126-1158）

新模块 `src/appium_server/device_profile.py`（契约常量 + 校验单一来源）：

```python
# 键集闭集（C# TestPlatformHelperContractTests 模式的跨仓契约锁对端）
DEVICE_PROFILE_KEYS = frozenset({
    "server_url", "udid", "device_name",
    "platform_version", "app_package", "extra_capabilities",
})

def parse_device_profile(parsed: dict) -> dict | None:
    """intent dict → 规整 device_profile dict | None。
    - 缺键 / 非 dict / 空 dict → None（全分支旁路，缺省链场景③④）
    - 白名单外键 → 丢弃该键并 warn（不整包失败，宽容前向兼容）
    - extra_capabilities 为 JSON 字符串 → json.loads；失败 → 置 None + warn
    - server_url 必须 http(s):// 前缀，否则整包视为无效 → None
    """
```

:1126-1158 分支改造（diff 控制在 5 行内）：

```python
_platform = int(parsed.get("platform", 0) or 0)
if _platform > 0:
    _device_profile = parse_device_profile(parsed)        # [新增] None = 全旁路
    _session_id = (
        parsed.get("session_id")
        or build_pool_session_id(_platform, _device_profile)   # [改] §5.3 兜底键
    )
    _client = await _appium_mgr.get_or_create_session(
        session_id=_session_id,
        platform=_platform,
        capabilities=parsed.get("capabilities", {}) or {},
        device_profile=_device_profile,                   # [新增] 透传
    )
    ...  # appium_execute_intent / release_session 不变（:1139-1142）
```

### 5.2 caps merge（appium_manager.py `_create_driver` :204-223）

`get_or_create_session` / `_create_driver` 签名增加 `device_profile: dict | None = None`。caps 组装改造（:207-223 区段）：

```python
# —— 第 1 层：现组装（:207-220 逐行保留，diff=0 基线）——
caps = {"platformName": "Android" if platform == 1 else "iOS"}
if platform == 1:
    caps["automationName"] = "uiautomator2"
    caps["app"] = os.path.join(apps_dir, "android-debug.apk")   # :210 兜底保留
else:
    caps["automationName"] = "XCUITest"
    caps["wdaPort"] = int(os.getenv("IOS_WDA_PORT", "8100"))    # :214 保留
    caps["autoDismissAlerts"] = False                            # :220 保留

if device_profile:                                               # —— 第 2 层：Role 注入 ——
    if device_profile.get("udid"):       caps["udid"] = device_profile["udid"]
    if device_profile.get("device_name"): caps["deviceName"] = device_profile["device_name"]
    if device_profile.get("platform_version"): caps["platformVersion"] = device_profile["platform_version"]
    if device_profile.get("app_package"):
        caps["app"] = device_profile["app_package"]             # 覆盖 :210 硬编码
    # appium:options 嵌套（W3C 规范形态，Appium 2.x 权威入口）
    caps["appium:options"] = {k: caps[k] for k in
        ("udid", "deviceName", "platformVersion") if k in caps}
    if platform == 1: caps["appium:options"]["systemPort"] = 8200 + slot_index
    else:               caps["appium:options"]["wdaPort"]   = 8300 + slot_index
    # 兼容 :214 既有无前缀 wdaPort：注入槽位值同步覆盖顶层键
    if platform == 2:   caps["wdaPort"] = 8300 + slot_index

    extra = device_profile.get("extra_capabilities")             # —— 第 3 层：Role 自由覆盖 ——
    if isinstance(extra, dict): caps = _merge_caps(caps, extra)  # appium:options 一层嵌套合并

if capabilities:                                                 # —— 第 4 层：case/步级（:222-223 原样不动）——
    caps.update(capabilities)

server_url = (device_profile or {}).get("server_url") \
             or os.getenv("APPIUM_SERVER_URL", "http://localhost:4723")   # :205 覆盖序
client = await AppiumRestClient.create_session(server_url, caps)          # :229 → :45-61 直连
```

**merge 优先级即 §6 矩阵的实现**：第 4 层（case 级 intent `capabilities`）> 第 3 层（Role extra_capabilities）> 第 2 层（Role udid 族 + app 包）> 第 1 层（现组装/硬编码）。`_merge_caps` 对 `appium:options` 做一层浅嵌套合并（extra 内的 options 子键覆盖注入值，其余顶层键整体覆盖）。

`server_url` 覆盖无需改 `appium_rest_client.py`——`create_session(base_url, ...)`（:45-61）以参数为基址，覆盖发生在调用点。

### 5.3 会话池键与端口槽位（伪代码）

**池维度改造（appium_manager.py :52-63 区段）**

```python
# 现状: _sessions: dict[session_id(str 时间戳兜底) → client]；裸 Semaphore(4)
# 改造: 双轨并存，保证无 profile 时 diff=0
class _PoolEntry:
    client: AppiumRestClient
    slot_index: int          # 绑定的槽位（端口分配依据）
    idle_since: float

self._sessions: dict[pool_key, _PoolEntry]        # 池本体
self._aliases: dict[str, pool_key]                # 旧 session_id → 池键（兼容 release_session 调用点）
self._device_locks: dict[pool_key, asyncio.Lock]  # 同 (server,udid) 串行队列（并发=1）
self._slots = SlotLedger(max(1, APPIUM_MAX_SESSIONS))   # 裸信号量 → 槽位账本

class SlotLedger:                                  # 信号量语义 + 可见序号
    # acquire() → slot_index | 等待；release(slot_index)；并发上限与原 Semaphore 一致
```

**get_or_create_session 主流程（:93-128 改造）**

```python
async def get_or_create_session(self, session_id, platform, capabilities=None,
                                device_profile=None):
    if device_profile is None:
        # 双轨 A（缺省链）: 行为与现状完全一致 —— session_id 时间戳兜底键原样入池、
        # 不绑定槽位、不注入端口，仅占用一个槽位序号（原 Semaphore 等价等待）
        ...原逻辑...；entry.slot_index = await self._slots.acquire()

    pool_key = (device_profile["server_url"],
                device_profile.get("udid") or "auto", platform)   # 双轨 B: (server, udid) 维度
    async with self._device_locks.setdefault(pool_key, asyncio.Lock()):  # 同键并发=1
        if pool_key in self._sessions:
            刷新 idle；_aliases[session_id] = pool_key；return 复用
        slot = await self._slots.acquire()
        client = await self._create_driver(platform, capabilities,
                                           device_profile=device_profile, slot_index=slot)
        self._sessions[pool_key] = _PoolEntry(client, slot, now())
        self._aliases[session_id] = pool_key
        return client
```

**兜底键（nl_tools_registry 侧，仅双轨 B 有意义）**

```python
def build_pool_session_id(platform, profile):
    if not profile:
        return f"appium-{platform}-{int(time.time())}"            # :1132 原样（diff=0）
    host = profile["server_url"].split("//", 1)[-1].rstrip("/")
    return f"appium-{platform}-{host}-{profile.get('udid') or 'auto'}"
```

**端口槽位分配（slot 由既有信号量槽位机制派生——已定决策）**

- `SlotLedger` 把 :58-62 的裸 `asyncio.Semaphore(APPIUM_MAX_SESSIONS)` 升级为"带序号的信号量"：并发上限、等待语义与现状完全一致，仅额外暴露 `0..N-1` 序号。
- Android 注入 `systemPort = 8200 + slot`（uiautomator2 与设备端 adb 通道口）；iOS 注入 `wdaPort = 8300 + slot`（WebDriverAgent 桥接口）——两族端口区间不相交，避免同一模拟器上 Android/iOS 混跑撞口。
- 槽位为**进程内全局序号**（跨 server 保守唯一）：不同 Appium server 主机重复使用同一 systemPort 本无冲突（adb forward 按设备隔离），进程内全局唯一是零成本保守态（槽位数 ≤ APPIUM_MAX_SESSIONS，总量有界）。
- 释放：`release_session` / 空闲回收（:130-139, :156+）/ `close_all`（:141-154）三条路径均需 `self._slots.release(entry.slot_index)`——通过 `_aliases` 反查 pool_key → entry，release 后从两字典摘除（防止槽位泄漏）。

---

## 6. 覆盖优先级矩阵与缺省链 diff=0 论证

### 6.1 覆盖优先级矩阵（app 包为例，server / caps 同理）

**生效包名：**

| 优先级 | 来源 | 粒度 | 实现点 |
|---|---|---|---|
| 1（最高） | StartUrl `app://<pkg>` | case 级 | **C# Engine 组装期**：`ExtractStartUrlAppPackage(tc) ?? cfg.DefaultAppPackage`（§4.1），Python 无感知 |
| 2 | `device_profile.app_package`（= Role DefaultAppPackage） | Role 级 | Python caps 第 2 层覆盖 `caps["app"]`（appium_manager.py:210 硬编码之上） |
| 3（兜底） | 硬编码 `android-debug.apk`（appium_manager.py:210） | 全局 | 第 1 层原样保留 |

**生效 server：**

| 优先级 | 来源 | 实现点 |
|---|---|---|
| 1 | `device_profile.server_url`（Role 级） | `_create_driver` 调用点覆盖（§5.2 末行） |
| 2 | `APPIUM_SERVER_URL` env（appium_manager.py:47/:205） | 覆盖序 else 分支 |
| 3 | 默认 `http://localhost:4723` | 同上 |

**生效 caps（每键独立，高者胜）：**

```
extra_capabilities(Role 自由) 胜过 注入的 udid/deviceName/platformVersion/systemPort/wdaPort 胜过 现组装(:207-220)
而 case 级 intent capabilities(:1137, :222-223 merge) 整体最高 —— 与"case > Role > 全局"总序一致
```

### 6.2 缺省链逐场景表（diff=0 论证）

| # | 场景 | C# 行为 | Python 行为 | 与现状 diff |
|---|---|---|---|---|
| ① | case 无 Role（RoleId 空） | `BuildDeviceProfileAsync` 返回 null，**不注入 `inputs["deviceProfile"]`** | intent 无 `device_profile` 键 → `parse_device_profile` → None | **0**（inputs 键数不变，intent 字节不变） |
| ② | 有 Role 但无配置 / IsActive=0 | 同上返回 null，不注入 | 同上 | **0** |
| ③ | 非 App 平台（`_testPlatform=0`，Web case） | 即便配置存在也不注入（注入函数 ：2211 同款守卫先于 base64 解码） | Web 走 Playwright 路径（:1160+），Appium 分支不进入 | **0**（Web 永不注入，字节不变） |
| ④ | App 平台 + 有配置 | 注入 base64 `deviceProfile`；`InjectDeviceProfileIntoIntentJson` 注入 snake_case `device_profile` | 白名单解析 → 双轨 B：server 覆盖 + udid 族 caps + 端口槽位 + (server,udid) 串行 | **定向变更**（即本设计目标） |
| ⑤ | App 平台 + 配置缺 udid | profile 含 server_url 无 udid | 双轨 B，路由键 `(server, "auto")`；Appium server 自选空闲设备；槽位端口仍注入 | 新增能力（可接受的增强，路由仍生效于 server 维度） |
| ⑥ | intent JSON 解析失败（注入端） | 注入函数 catch → 原样返回（:2225-2231 同款），本次运行降级为场景①② 行为 | — | **0**（失败即旁路） |
| ⑦ | `parse_device_profile` 遇畸形/超白名单 | — | 丢弃非法键 / 整包置 None + warn → 双轨 A | **0**（宽容降级） |

**结论**：①②③⑥⑦ 五条路径上，C# `inputs`/intent JSON 与 Python 会话创建的行为逐字节等价于现状；唯一行为变化发生在 ④⑤（存在有效配置的 App case），即设计目标本身。风险面收敛在"新键存在时"的单侧分支，存量回归面为零。

---

## 7. 并行安全分析

### 7.1 跨 Role 并行矩阵

| 并行组合 | 冲突面 | 消除机制 |
|---|---|---|
| Role-A (server-A, udid-A) × Role-B (server-B, udid-B) | 无——不同 server、不同设备 | 路由即隔离（§4/§5） |
| Role-A × Role-B 指向**同一 server**、不同 udid | 同 server 并发 session 建立（uiautomator2 初始化竞态） | 槽位端口隔离：systemPort=8200+slot / wdaPort=8300+slot 互异（§5.3）；SlotLedger 上限 = APPIUM_MAX_SESSIONS 兜底总量 |
| Role-A × Role-B 指向**同一 (server, udid)**（配置错误或故意共用） | 同设备双 session 硬冲突（Android 安装/登录态互踩） | per-key `asyncio.Lock` 串行队列（§5.3），同键并发=1；建议 SaveDeviceConfig 校验时告警（§3.3） |
| 同 Role 多 case（同批/跨批） | 同设备登录态互踩 | **复用既有 LoginMutex 串行管道**（TestCaseEnqueueService.cs:287-361）：首 case NoStart、其余 Deferred(LoginMutex)，逐链释放——**不新增任何排队机制**（已定决策） |
| Routed × 非 Routed（无配置 App case）混跑 | 非 Routed 走默认 server + 时间戳键 | 双轨 A/B 独立池键；槽位账本统一计数，总量仍受 APPIUM_MAX_SESSIONS 约束 |
| Web case 与 App case 并行 | 无交集 | platform=0 不注入（§6 场景③），Playwright 池 untouched |

### 7.2 端口冲突消除的正确性论证

- **同一 udid 上两个 session**：被 per-key lock 禁止（并发=1），systemPort 不可能同设备重复。
- **同一 server 上不同 udid 两 session**：各持独立 slot → systemPort/wdaPort 必互异，server 侧初始化竞态消除。
- **不同 server 两 session**：进程内 slot 仍互异（保守），即便同端口也因 server 主机不同而无冲突。
- **wdaPort 既有行为**：现状单值 env（:214）在多 session 并行时本就存在撞口风险；槽位化后 iOS 并行安全，且无 profile 场景维持 env 单值（diff=0）。

### 7.3 同 Role 串行复用（不新增排队）

已定决策明确不做设备池动态调度/抢占排队（§10.3）。同 Role case 的串行由 `LoginMutexGroupingLogic.GroupByLoginKey`（TestCaseEnqueueService.cs:293）在**入队期**静态编排完成，Python 侧 per-key lock 只是同键误配并发的最后防线，两者叠加后不存在额外等待环：Engine 每 case 一次查询 + StepExecutor 每步一次字符串注入，均无锁竞争点。

---

## 8. Precheck 扩展

### 8.1 只读通道建议：**DB 直查**（给出理由）

| 方案 | 评估 |
|---|---|
| **DB 直查（建议）** | harness 流水线已内建 DB 连接（case_importer.py:225-250 pymssql→pyodbc 兜底），precheck 位于同一 `scripts/semantic_harness` 域内，新增一条只读 `SELECT ... WHERE RoleId IN (...) AND IsActive=1 AND BaseIsDelete=0` 即可；无新增认证/网络依赖，连接失败走既有 skipped 语义 |
| 经 C# API | 需要新增匿名/鉴权只读端点 + WebApi base url 配置注入 precheck 运行环境 + 失败模式处理（API 不可达会被误判为"环境不可用"）——依赖链更长、失败模式与被检测对象（Appium server）混叠，**不建议** |

实现建议：在 `_80_precheck\appium_connectivity_precheck.py` 增加可选 `device_config_loader: Callable[[list[str]], dict[role_id, config]] | None` 构造参数——**依赖注入而非内联 SQL**，纯函数核心可测；流水线侧（run_pipeline 装配处）提供 pymssql 实现，DB 不可用时 loader 返回空 dict → 全部 case 走"无配置"口径。

### 8.2 校验逻辑（保留既有口径）

现状 `run()`（:171-233）是批级单 server 探测；扩展为**按 RoleId 分组的批级探测**：

```
1. cases 按 RoleId 分组（无 Role/无配置 → 归入 "default" 组，沿用 resolve_appium_server_url :76-88）
2. 每组解析 (server_url, udid)：
   a. GET {server}/status        —— server 存活（:237-251 同款探测，任何 200 即活）
   b. GET {server}/sessions      —— 目标 udid 是否已被活动 session 占用
      （/sessions 是"占用"探测而非严格"在线"探测；adb 级在线核验为开放问题 §10.2）
3. verdict 扇出（既有闭集，:197-221 语义不动）：
   - server 不可达 → 该组全部 "skipped" / precheck_failed_reason="environment_unavailable: ..."
     （非阻塞，不卡流水线——既有口径 :197-203）
   - server 活但 udid 被占用 → 该组 "passed" + notes 字段标注 udid_busy=true（警告不阻塞，
     因同键串行队列 §7.1 已兜底；不引入新的 Blocked 路径）
   - 全部通过 → "passed"
4. 每组条目附加路由诊断字段：role_id / routed_server_url / routed_udid（与
   execution_engine/precheck_kind 等 app-branch marker :130-135 同风格，case_importer
   不认识的新字段被自然忽略——:43-46 已论证其字段读取按名取值）
```

session smoke（:205-221，env 开关）扩展：对有配置的组用**组内 caps**（含 udid）做 create→delete，比默认 caps 更真实；默认 OFF 的决策不变（真机有副作用）。

---

## 9. 分阶段实施拆分

### Phase 1 — 数据层 + CRUD API（C# 仓）

- 内容：`TestCaseDeviceConfigEntity` / Repository / BLL / 迁移（§3.1-3.2）/ `TestCaseController` 五个端点（§3.3）。
- 验收：迁移在空库与已含旧数据的库上均幂等通过（重复 `update-database` 不报错）；SaveDeviceConfig 拒绝重复 RoleId 与非 object 的 ExtraCapabilitiesJson；GetEntityByRoleId 只返回活跃行；现有全部测试零失败。

### Phase 2 — C# 下发通道（Engine + StepExecutor）

- 内容：`BuildDeviceProfileAsync` + `inputs["deviceProfile"]`（§4.1A）；参数管道 `deviceProfileBase64`（§4.1B）；`InjectDeviceProfileIntoIntentJson` + 5 注入点并列调用（§4.1C）。
- 验收：
  - 单测矩阵：无 Role / 无配置 / IsActive=0 / platform=0 / base64 畸形 → intent JSON 与现状逐字节一致（§6 ①②③⑥）；
  - 有配置 App case → intent JSON 含合法 snake_case `device_profile`，重复注入幂等；
  - **契约锁测试** `DeviceProfileContractTests`（仿 `TestPlatformHelperContractTests.cs:29-70` 跨仓互锁模式）：C# 侧常量数组（snake_case 键闭集）与 CMP 仓 `src/appium_server/device_profile.py` 的 `DEVICE_PROFILE_KEYS` 逐元素相等——任一端增删键即红。

### Phase 3 — Python 消费（CMP 仓）

- 内容：`device_profile.py`（键集 + `parse_device_profile`）/ nl_tools_registry 分支改造（§5.1）/ appium_manager 双轨池 + SlotLedger + per-key lock + caps 四层 merge + server 覆盖（§5.2-5.3）。
- 验收：
  - 单测：`parse_device_profile` 白名单/畸形/缺省全分支；无 profile 时 `get_or_create_session` 行为与现状一致（池键、caps、server 逐项断言）；
  - 契约锁对端：Python 侧测试断言 C# 注入样例（fixture 内嵌）解析后键集 ⊆ `DEVICE_PROFILE_KEYS`；
  - 既有 `tests/appium_server/` 全套（fake server 集成、session retry、failure artifacts）零回归。

### Phase 4 — 管理 UI（Web 仓）

- 内容：设备路由配置独立页 + 编辑抽屉 + 连通性按钮（§3.4）。
- 验收：增删改查全流程；连通性按钮对 fake server 与真实 server 的回显正确；未配置 Role 的 case 运行旅程无任何 UI/API 行为变化。

### Phase 5 — Precheck 扩展（CMP 仓 harness）

- 内容：loader 注入 + Role 分组探测 + 诊断字段（§8）。
- 验收：无配置批 → 与现状输出逐字节同构（仅多 loader 空路径）；含两组不同 server 配置的批 → 每组独立 verdict；server 宕 → 该组 skipped 且流水线继续。

### fake appium 多实例测试方案（Phase 3/5 共用，仿既有 duck-typing stub 模式）

基于 `tests/appium_server/fake_appium_server.py`（纯标准库 W3C stub）：

1. **多实例**：同测试内起 `FakeAppiumServer(port=0)` × 2（端口自动分配），得到 `serverA.base_url` / `serverB.base_url`；stub 若无 caps 记录则补一个线程安全的 `session_caps_log: list[dict]`（记录每次 POST /session 的 alwaysMatch）——仅测试件改动，零生产依赖。
2. **路由正确性断言**：
   - 构造两组 device_profile（serverA+udid-emulator-5554 / serverB+udid-emulator-5556），分别驱动 `get_or_create_session`；
   - 断言 `serverA.session_caps_log` 中的 caps 含 `udid=emulator-5554`、`app=RoleA 包名`、`appium:options.systemPort=8200+slot`；serverB 对应 5556 / RoleB 包 / 互异端口；
   - 断言两 client 的 `base_url` 各自指向 A/B（§5.2 server 覆盖落到 `POST {base}/session` 的真实 URL）。
3. **并行安全断言**：`asyncio.gather` 并发 4 个跨两 server 的会话创建，断言全部成功、slot 序号两两互异、per-key lock 下同键第二个创建串行在后。
4. **precheck 集成**：`FAKE_APPIUM_URL` 指向 serverA + loader 注入 Role→server 映射，断言分组 verdict 与诊断字段（§8.2）。

---

## 10. 风险与开放问题

### 10.1 已识别风险

| 风险 | 影响 | 处置 |
|---|---|---|
| Role 字符串大小写/空格不归一 | `Admin` 与 `admin `（尾空格）视为两个 Role，配置挂载落空 | 设计取向：**trim 后精确匹配、区分大小写**（与 LoginMutex 分组同语义，避免两端归一规则漂移）；SaveDeviceConfig 保存 trim 值；UI 提示精确匹配。是否大小写折叠 → 开放问题 Q1 |
| 配置删除/停用时执行中 case | Engine 在 case 分发期已缓存 deviceProfile（§4.1A），本次运行按旧配置走完；后续 case 回落默认链（§6 ②） | 可接受的一致性窗口（运行内自洽）；无缓存雪崩。是否需要运行中止断 → 开放问题 Q2 |
| ExtraCapabilitiesJson 畸形/注入危险键（如 `app` 指向任意路径） | caps 被整包覆盖，执行期才爆 | SaveDeviceConfig 语法校验（§3.3）+ parse 期宽容降级（§5.1）；不建白名单键校验（Role 级自由覆盖是特性）——标记为文档化约束 |
| 双轨池并存的心智成本 | 无 profile 走时间戳键、有 profile 走 (server,udid) 键 | §5.3 双轨注释 + 单测锁两轨行为；后续可统一（开放问题 Q3） |
| SlotLedger 释放路径遗漏 → 槽位泄漏 | APPIUM_MAX_SESSIONS 渐进耗尽 | release/空闲回收/close_all 三路径统一走单一 `_release_entry`；加"池空但槽位尽"的自检日志 |
| intent JSON 体积增长 | device_profile ≤ 数百字节，TSC intent 已远大于此 | 不设专门上限；SaveDeviceConfig 限制 ExtraCapabilitiesJson ≤ 8KB |

### 10.2 开放问题

- **Q1** RoleId 归一化口径（是否大小写折叠）需与 LoginMutex 分组（LoginMutexGroupingLogic）对齐后定稿；
- **Q2** udid "在线" 的严格语义：`GET /sessions` 只能证占用，`adb devices` 级在线核验是否进 Phase5（涉及 harness 运行环境是否装 adb）；
- **Q3** 双轨池是否在 Phase 3 直接统一为 (server,udid) 单轨（无 profile 时 server=env 值、udid="auto"）——统一更简洁但会使无配置场景的 session 复用行为变化（时间戳每步新建 → 同键复用），违背 diff=0 承诺，故本设计取双轨，待稳定后评估；
- **Q4** TestCaseDeviceConfig 是否需要 ProjectId 维度（跨项目 Role 同名冲突时全局唯一索引会拒绝第二条）——当前决策为全局唯一（已定），若多项目隔离成需求再演进；
- **Q5** iOS 多模拟器并行的 wdaPort 需与各模拟器启动参数（WDA 启动端口）协同配置，超出本设计范围（iOS 真机签名/多模拟器启动编排不做，§10.3），仅保证 caps 注入正确。

### 10.3 明确不做（已定决策）

- 设备池动态调度 / 抢占排队（同 Role 串行由 LoginMutex 管道复用，§7.3）；
- iOS 真机签名细节；
- SysRole 权限体系改动（Role 仍为测试域自由字符串）；
- Web case 任何影响（platform=0 三重守卫：Engine 不组装、StepExecutor 不注入、Python 不进入 Appium 分支）。
