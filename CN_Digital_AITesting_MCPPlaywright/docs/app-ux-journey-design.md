# App 测试 Web 端操作流程设计（项目级 App 配置 + 创建流程平台联动）

> Spec: `.trae/specs/design-app-ux-journey/` · 设计文档，未改任何源代码
> 范围（用户确认）：①项目级 App 配置；②创建流程平台联动。Out-of-scope：用例列表平台列/筛选。

## 1. 目标与三原则

让用户**全程在 Web 页面**完成 App 测试配置与创建，与现有 Web 用例旅程同构：

1. 既有功能不变（现有 Web 旅程零影响，新功能全部以增量挂载）
2. App 仅横向扩展（复用既有组件/链路，差异只在渠道层）
3. 差异全在渠道层（执行真相仍是用例级 platform，项目级配置只是"默认值来源"）

## 2. 现状基线（证据）

### 2.1 旅程骨架（五段）

| 段 | 页面/组件 | 证据 |
|---|---|---|
| 项目 | ProjectSelector（左上切换器）+ Project Setting 弹窗 | [ProjectSelector.tsx L324-383](file:///c:/MCPPlayWright/CN_Digital_AITesting_MCPPlaywrightWeb/src/components/Layout/components/ProjectSelector/ProjectSelector.tsx#L324-L383)、[ActionModal.tsx L199-220](file:///c:/MCPPlayWright/CN_Digital_AITesting_MCPPlaywrightWeb/src/components/Layout/components/ActionModal/ActionModal.tsx#L199-L220) |
| 套件/用例 | TestSuite 页（套件列表 + 用例表 + 创建抽屉） | [TestSuite.tsx L1081-1109](file:///c:/MCPPlayWright/CN_Digital_AITesting_MCPPlaywrightWeb/src/pages/TestSuite/TestSuite.tsx#L1081-L1109)、L3939-3946 |
| 用例详情/步骤 | SiteDetail/testCasePage（步骤编辑器含 Appium 语义关键词） | [useStepEditor.ts L228-256](file:///c:/MCPPlayWright/CN_Digital_AITesting_MCPPlaywrightWeb/src/pages/SiteDetail/commponents/testCasePage/useStepEditor.ts#L228-L256) |
| 执行 | 入队（单个/批量/套件）→ RunHistory 队列 | routes.config.tsx L252-303 |
| 结果 | 结果页，appium 五信号中文渲染已有 | [decodeActualResult.ts L371-389](file:///c:/MCPPlayWright/CN_Digital_AITesting_MCPPlaywrightWeb/src/utils/decodeActualResult.ts#L371-L389) |

### 2.2 Project Setting 弹窗现状（设计一的挂载点）

- 弹窗 = `ActionModal`（Tabs 两页）：`setting` tab 表单仅 `projectName` + `optionType(In use/Unused)`；`mcp` tab **嵌入 `MCPToolsModal`**（`<MCPToolsModal embedded visible/>`，宽 1280）——[ActionModal.tsx L205-218](file:///c:/MCPPlayWright/CN_Digital_AITesting_MCPPlaywrightWeb/src/components/Layout/components/ActionModal/ActionModal.tsx#L205-L218)
- 保存链路：`handleBatchAddToSuite` → `createOrUpadteProject` → `POST /Project/CreateOrUpdate`（[projectApi.ts L181-184](file:///c:/MCPPlayWright/CN_Digital_AITesting_MCPPlaywrightWeb/src/api/projectApi.ts#L181-L184)）→ [ProjectController.CreateOrUpdate L79-99](file:///c:/MCPPlayWright/CN_Digital_AITesting_MCPPlaywright/YiSha.Web/YiSha.Admin.WebApi/Controllers/ProjectController.cs#L79-L99) 仅复制 Name/Description/IsInUse → `ProjectService.SaveForm`
- DTO：[ProjectCreateOrUpdateInput L12-39](file:///c:/MCPPlayWright/CN_Digital_AITesting_MCPPlaywright/YiSha.Entity/YiSha.Model/APIInput/Project/ProjectCreateOrUpdateInput.cs#L12-L39) 无任何渠道配置字段
- 实体：[ProjectEntity](file:///c:/MCPPlayWright/CN_Digital_AITesting_MCPPlaywright/YiSha.Entity/YiSha.Entity/AIMCPPlaywright/ProjectEntity.cs) 仅 Name/Description/IsInUse + `SemanticSnapshotJson`（L71-86，**JSON 承载先例**，但属 harness 语义快照版本化数据，不宜混放渠道配置）

### 2.3 创建/编辑入口与平台现状（设计二的改造面）

| 入口 | 组件 | platform 现状 |
|---|---|---|
| TestSuite 页创建抽屉 | [TestSuite 版 createTestCase.tsx](file:///c:/MCPPlayWright/CN_Digital_AITesting_MCPPlaywrightWeb/src/pages/TestSuite/components/CreateTestCaseDrawer/createTestCase.tsx) | **有**：下拉 0-4（L38-45）、占位符联动（L47-75）、`useWatch` 实时联动（L163-164）、默认 0（L281-324） |
| Site 页创建抽屉 | [Site 版 createTestCase.tsx](file:///c:/MCPPlayWright/CN_Digital_AITesting_MCPPlaywrightWeb/src/pages/Site/components/CreateTestCaseDrawer/createTestCase.tsx) | **无**：initialValues 仅 priority/testCaseTag（L240-248），表单无 platform 字段（L290-333）——两份抽屉是复制的独立文件 |
| McpTestSuite 页 | [McpTestSuite.tsx L38-39](file:///c:/MCPPlayWright/CN_Digital_AITesting_MCPPlaywrightWeb/src/pages/McpTestSuite/McpTestSuite.tsx#L38-L39) | 挂载创建抽屉（沿用其导入版本的 platform 现状） |
| 编辑已有用例 | 抽屉无编辑模式（无 GetTestCase 详情加载）；步骤编辑在详情页 useStepEditor | **不可见不可改**：前端不解码 TSC 顶层 platform |

### 2.4 后端承载能力（已就绪，无需改动即支持前端联动）

- [TestCaseCreateOrUpdateInput.Platform L64-69](file:///c:/MCPPlayWright/CN_Digital_AITesting_MCPPlaywright/YiSha.Entity/YiSha.Model/APIInput/Suite/TestCaseCreateOrUpdateInput.cs#L64-L69)：int 0-4
- [TestPlatformHelper.MapInputPlatformToKey L79-98](file:///c:/MCPPlayWright/CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/TestPlatformHelper.cs#L79-L98)：1/2→`"app"`、3/4→`"ios"`、0→null **不注入**（不破坏已有值）
- 保存合并保留键：TestStepSaveMergeHelper P-Platform-Persist（L72-76）——编辑保存不传 platform 时原值保留
- 执行真相解析：`ResolveFromEntity`（TSC 顶层键 → StartUrl `app://` 兜底）

## 3. 设计一：项目级 App 配置（Project Setting 弹窗）

### 3.1 线框（文字）

`Project Setting` 弹窗 `setting` tab，在 Project Name / In use 之下新增分组：

```
┌ Project Setting ──────────────────────────────┐
│ [Setting] [MCP Tools]                          │
│ * Project Name   [ AppiumTest            ]     │
│ * Project in use  ○ In use  ● Unused           │
│ ── App 渠道配置（Appium）─────────────────── │
│   默认平台      [ Web ▼ ]  (Web/Android/iOS)   │
│   Appium Server [ http://127.0.0.1:4723 ]      │
│                  (留空 = 使用全局配置)          │
│                  (仅默认平台 ≠ Web 时启用)      │
│           [Cancel] [Delete Project] [Save]     │
└────────────────────────────────────────────────┘
```

仿既有模式：字段少的配置放 `setting` tab 内分组（不新增 tab，与 MCP Tools 的大表单量级区分）。

### 3.2 字段清单

| 字段 | 控件 | 默认 | 校验 | 说明 |
|---|---|---|---|---|
| appPlatform | Select：`Web / Android / iOS` | `Web` | 必填（有默认即满足） | 项目级**默认平台**，创建用例时作为初始值；`Android/iOS`→用例 int 1-4 的族默认 |
| appiumServerUrl | Input URL | 空 | 可选；非空时校验 URL 格式 | 项目级 Appium server 覆盖；空 = 用 C# 全局配置（现行为不变） |

刻意最小化：deviceName/caps 等留待真实需要再加（避免过度设计；执行侧 caps 已有环境配置承载）。

### 3.3 存储方案（零 DB 加列论证）

**推荐：`ProjectEntity` 新增一列 `AppSettingsJson`（nvarchar(max) NULL）**，存 `{"appPlatform":"app","appiumServerUrl":"..."}`。

论证：
- "用例平台零 DB 加列"原则针对的是 **platform 值本身**（由 TSC JSON 顶层键承载，已实现）——项目级渠道配置是**新的数据类目**，与当年 `SemanticSnapshotJson` 加列同类
- 不复用 `SemanticSnapshotJson`：它是 harness 语义快照、带版本递增语义（ProjectService.SaveSemanticSnapshotAsync L87-136），混放渠道配置会破坏其版本化契约
- 单列单行直读，链路最短；JSON 形态便于未来加字段不再迁移

### 3.4 保存/读取链路（扩展点，全为增量）

```
Web: ActionModal setting tab 新增字段
  → ProjectCreateOrUpdateInput 新增 AppSettingsJson (string)
  → ProjectController.CreateOrUpdate 复制该字段（一行）
  → ProjectService.SaveForm 落列
读取：项目列表/详情 API 透出 AppSettingsJson → 前端回显 + 创建抽屉取默认
```

### 3.5 与 harness `config.yaml` 的关系（边界，避免双写漂移）

- 页面项目配置属**执行侧**（DB）；`_00_config/projects/<name>/config.yaml` 属**生成侧**（harness 流水线）——两套体系**不自动同步**
- 真相链不变：用例级 platform（TSC）> StartUrl `app://` 兜底；项目级配置只影响"创建抽屉默认值"
- harness 导入判定读 case 级 platform（case_importer L569-597），不读页面配置——无需改动即兼容
- P2 可选联动（本次不做）：页面保存时提示"生成侧 config.yaml 需手工同步"或导出片段

## 4. 设计二：创建流程平台联动

### 4.1 抽屉收敛为共享组件（消除双份漂移）

- 将 TestSuite 版抽屉提升为共享组件 `src/components/CreateTestCaseDrawer/`（platformOptions 常量同步抽到 `src/constants/platform.ts`）
- Site 版删除，Site/McpTestSuite 页改为引用共享组件（props 兼容：现有 onSubmit/fields 透传）
- 效果：Site/McpTestSuite 入口**自动获得** platform 下拉 + 占位符联动（TestSuite 版已有能力）

### 4.2 默认值继承项目配置

- 创建抽屉打开时：`initialValues.platform` 不再硬编码 0，改从项目配置取（`getSelectedProject()` 上下文已有）：
  - 项目 `appPlatform=Web` → 默认 0
  - `Android` → 默认 1（Native；Hybrid 需用户自选细分，项目级只到族）
  - `iOS` → 默认 3
- 用户仍可改；下拉五选项不变（族默认 + 细分选择两层语义）

### 4.3 联动行为（复用为主）

- 占位符联动：L47-75 已有（App 文案 tap/scroll/switch to webview），共享化后全入口生效
- 校验联动（新增，轻量）：platform ∈ {1-4} 时，步骤文本提示 App 语义（复用 useStepEditor L228-256 关键词集做输入提示，不做强校验——避免误伤混合场景）

### 4.4 编辑可查看/修改平台

- **回显缺口**：前端不解码 TSC → 由 **WebApi 详情接口新增"已解析平台"字段**（服务端 `ResolveFromEntity` 已有，int 0-4 透出），前端不碰 Base64
- **修改**：详情页基本信息区加平台下拉（同共享常量）；保存走既有 `CreateOrUpdateTestcase` 带 platform → `MapInputPlatformToKey` 归一写 TSC；用户未改动时传 0 → null 不注入 → P-Platform-Persist 保留原值（已有保护，零风险）
- 抽屉本身保持"仅创建"（现状职责不变，编辑入口收敛在详情页，与既有旅程一致）

### 4.5 继承/覆盖关系总图

```
项目级 appPlatform（页面配置，默认值来源）
        │ 创建时预填
        ▼
用例级 platform（创建/编辑可选择覆盖）──写入──▶ TSC JSON 顶层键（执行真相）
        │                                       ▲
        └──── StartUrl app:// 前缀（兜底通道）──┘
执行路由：ResolveFromEntity（TSC 键 → app:// 兜底 → int）→ Web=Playwright / App=Appium
```

## 5. 改造点清单（可直接转实施 spec）

| # | 端 | 改造内容 | 文件锚点 | 验收草案 |
|---|---|---|---|---|
| P0-1 | Web | 抽屉共享化 + Site/McpTestSuite 入口补平台下拉 | 两份 `CreateTestCaseDrawer/createTestCase.tsx` → `src/components/`；引用方 TestSuite.tsx / Site 页 / McpTestSuite.tsx | 三入口创建 App 用例均含平台下拉与联动占位符 |
| P0-2 | WebApi | `ProjectEntity.AppSettingsJson` 列（EF 迁移）+ DTO/Controller/Service 扩展 | ProjectEntity.cs / ProjectCreateOrUpdateInput.cs / ProjectController.cs L79-99 / ProjectService.cs | 保存后 DB 有 JSON；既有字段行为 diff=0 |
| P0-3 | Web | Project Setting 弹窗 App 配置区（字段+校验+回显） | ActionModal.tsx setting tab / ProjectSelector.tsx L324-383 | 页面可配置默认平台与 server；保存后重开回显 |
| P0-4 | Web | 创建抽屉默认平台继承项目配置 | 共享抽屉 initialValues + 项目详情 API | 项目默认 Android 时新建用例预选 Android 族 |
| P1-1 | WebApi | 用例详情 API 透出解析后 platform int | 详情接口 + TestPlatformHelper.ResolveFromEntity | 详情返回 0-4，与 TSC 一致 |
| P1-2 | Web | 详情页平台查看/修改控件 | SiteDetail/testCasePage 基本信息区 | 可改平台且保存后 TSC 键更新；不改传 0 原值保留 |
| P2-1 | Python | config.yaml 与页面联动提示/导出 | 暂缓（边界见 3.5） | — |

Out-of-scope（记录）：用例列表平台列/平台筛选；deviceName/caps 项目级配置。

## 6. 风险与对策

- **双份抽屉收敛风险**：Site 版可能存在隐藏差异字段 → 实施前 diff 两份抽屉 props/字段清单，字段并集进共享组件
- **项目 API 兼容**：DTO 加可空字段，旧调用方不传 → null，行为不变
- **Appium server 项目级覆盖的消费侧**：执行链路读取点暂用全局配置（现行为），项目级 URL 的实际生效需在实施 spec 中明确消费点（可先仅存储展示，逐步接线）
