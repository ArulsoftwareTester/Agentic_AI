# MCP Test CLI & CI/CD 升级项目 - 任务文档

> **文档版本**: v3.3 | **更新时间**: 2026-07-01 | **战略定位**: 从工具级到平台级的升级，实现原子化 API 组合能力

---

## 一、战略定位与升级必要性

### 1.1 战略定位

| 维度 | 内容 |
|------|------|
| **升级必要性** | 后端与 MCP Server 持续迭代，CLI 接口必须同步升级 |
| **命名规范** | 遵循 LLM 熟知的标准命名，避免自定义生僻名称 |
| **双重目标** | ① CI/CD 实战对接 (DevOps/Jira) ② 对外平台级共享 |
| **核心价值** | 原子化 API 组合能力，脚本式集成，差异化用户服务 |
| **未来方向** | 与微软等外部系统对接，脚本式界面集成 |
| **当前问题** | 本次迭代目标偏小，需提升战略思考深度 |

### 1.2 核心设计原则

1. **CLI 优先**：所有功能必须通过 CLI 暴露，支持脚本化集成
2. **原子化设计**：API 粒度精细，支持任意组合
3. **LLM 友好**：输出格式标准化（JSON + Markdown），便于 AI 解析
4. **增量回归**：基于变更分析的智能测试策略
5. **多项目支持**：支持双场景多项目配置（单服务器多子项目 + 多服务器多项目）

---

## 二、核心需求：多项目配置与集中管理

### 2.1 需求背景

用户反馈的核心痛点：
- "多项项目如何去配置？"
- "run 出来的结果是多个项目的一个结果，对吧？"
- "对于别人来讲是不是操作起来很方便，或者是说能不能在一个集中的地方看到？"
- "看到了以后能不能区分出来，这个是哪一个项目的？别到时候根本哪一个项目都区分不出来。"

### 2.2 两种项目部署场景（核心架构划分）

经分析，实际业务中存在**两种完全不同的多项目部署模式**，必须分别支持：

#### 场景一：单服务器多子项目（同源部署）

**定义**：同一后端系统实例中，通过 projectId 区分的多个子项目分类。

**特征**：
- 所有子项目共享同一个 Server 地址
- 共享同一套认证 Token
- 项目间通过 projectId（数字ID）区分
- API 端点相同（如 `/Cli/Run`），通过 projectId 参数路由

**示例**：
```
服务器: http://143.64.213.113:82/
  ├── 项目1: OneForma (projectId=1)
  ├── 项目2: Flow (projectId=2)
  └── 项目3: Admin (projectId=3)
```

#### 场景二：多服务器多项目（异源部署）

**定义**：不同业务系统分别部署在独立服务器上，各自拥有独立的后端实例和认证体系。

**特征**：
- 每个服务器有独立的 Server 地址（含端口）
- 每个服务器有独立的认证 Token
- API 端点结构相同但访问的实例不同
- 需要为每个服务器单独维护认证

**示例**：
```
服务器A: http://143.64.213.113:82/  → 部署 Flow 系统
  └── Token: token-flow-xxx

服务器B: http://143.64.213.113:84/login  → 部署 OneForm 系统
  └── Token: token-oneform-yyy
```

#### 两种场景对比

| 维度 | 场景一：单服务器多子项目 | 场景二：多服务器多项目 |
|------|--------------------------|------------------------|
| **Server 地址** | 共享一个 | 每个项目独立 |
| **认证 Token** | 共享一份 | 每个项目独立 |
| **项目标识** | projectId（数字） | projectId + serverId（复合） |
| **API 调用** | 同一端点，projectId 参数 | 不同端点，需切换 ApiClient |
| **结果归属** | 通过 projectId 区分 | 通过 serverId + projectId 区分 |
| **典型用法** | 同一系统的多业务模块 | 不同业务系统的集中管理 |
| **示例** | :82 下 FlowCore + FlowReport | :82 Flow + :84 OneForm |

### 2.3 核心需求

| 需求编号 | 需求描述 | 优先级 | 说明 |
|----------|----------|--------|------|
| **R01** | 支持单服务器多子项目配置 | P0 | 场景一：同一 server 下多个 projectId |
| **R02** | 支持多服务器多项目配置 | P0 | 场景二：不同 server 各自独立配置 |
| **R03** | 集中查看跨服务器结果 | P0 | 跨 server 聚合结果展示 |
| **R04** | 结果区分服务器+项目归属 | P0 | 结果必须同时标识 server 和 project |
| **R05** | 服务器/项目快速切换 | P1 | 通过命令行快速切换当前上下文 |
| **R06** | 跨服务器聚合报告 | P1 | 汇总多 server 的测试结果报告 |

### 2.4 配置文件架构设计（支持两种场景）

**配置文件结构**（.mcp-test.yml）：

```yaml
# ===== 全局默认配置 =====
default:
  timeout: 600
  pollInterval: 10
  headless: false

# ===== 多服务器配置（场景二核心） =====
servers:
  # 服务器A：Flow 系统
  - id: flow-server
    name: Flow 生产环境
    url: http://143.64.213.113:82/
    apiKey: ${FLOW_TOKEN}          # 支持环境变量插值
    description: Flow 业务系统
    
    # 该服务器下的子项目（场景一）
    projects:
      - id: 1
        name: FlowCore
        description: Flow 核心模块
        modules: [Auth, Dashboard, Workflow]
        environment: 1
      - id: 2
        name: FlowReport
        description: Flow 报表模块
        modules: [ReportEngine, ExportService]
        environment: 1
  
  # 服务器B：OneForm 系统
  - id: oneform-server
    name: OneForm 生产环境
    url: http://143.64.213.113:84/
    apiKey: ${ONEFORM_TOKEN}
    description: OneForm 业务系统
    
    projects:
      - id: 1
        name: OneForma
        description: OneForm 主业务
        modules: [PMPAPC, UserAuth]
        environment: 1
      - id: 2
        name: OneFormAdmin
        description: OneForm 管理后台
        modules: [AdminCore, Reporting]
        environment: 2

# ===== 当前激活上下文 =====
current:
  server: oneform-server        # 当前默认服务器
  project: OneForma             # 当前默认项目（名称或ID）

# ===== CI/CD 配置 =====
ci:
  enabled: true
  blockPipeline: false
  failThreshold: 0
```

### 2.5 命令体系设计（支持双场景）

#### 服务器级命令（场景二）

| 命令 | 说明 | 示例 |
|------|------|------|
| `servers list` | 列出所有配置的服务器 | `mcp-test servers list` |
| `servers select <id/name>` | 切换当前服务器 | `mcp-test servers select flow-server` |
| `servers show <id/name>` | 显示服务器详细配置 | `mcp-test servers show oneform-server` |
| `servers add` | 添加新服务器配置 | `mcp-test servers add --id svr3 --name Test --url http://...` |
| `servers remove <id>` | 删除服务器配置 | `mcp-test servers remove flow-server` |
| `servers login <id/name>` | 对指定服务器登录认证 | `mcp-test servers login flow-server` |

#### 项目级命令（场景一）

| 命令 | 说明 | 示例 |
|------|------|------|
| `projects list [--server <id>]` | 列出项目（可指定服务器） | `mcp-test projects list --server flow-server` |
| `projects select <name/id>` | 切换当前项目 | `mcp-test projects select FlowCore` |
| `projects show <name/id>` | 显示项目详情 | `mcp-test projects show OneForma` |

#### 执行与结果命令

| 命令 | 说明 | 示例 |
|------|------|------|
| `run --project <name/id> [--server <id>]` | 指定项目和服务器执行 | `mcp-test run --project FlowCore --server flow-server` |
| `run --all-servers` | 对所有服务器执行测试 | `mcp-test run --all-servers` |
| `results <batchId> [--server <id>]` | 获取指定服务器的结果 | `mcp-test results BR-001 --server oneform-server` |
| `results --all-servers` | 汇总所有服务器结果 | `mcp-test results --all-servers` |
| `report --all-servers --format summary` | 跨服务器汇总报告 | `mcp-test report --all-servers` |

#### 命令解析逻辑

```
--server <id/name>  可选参数，未指定时使用 current.server
--project <id/name> 可选参数，未指定时使用 current.project
                    服务器名可通过 --server 指定，项目名需在对应服务器下解析
```

### 2.6 集中结果查看设计（支持跨服务器）

**results --all-servers 输出格式**：

```
╔══════════════════════════════════════════════════════════════════════════╗
║                  跨服务器多项目测试结果汇总                              ║
╚══════════════════════════════════════════════════════════════════════════╝

┌──────────────────────────────────────────────────────────────────────────┐
│ 服务器: Flow 生产环境 (flow-server)                                      │
│ 地址: http://143.64.213.113:82/                                          │
├──────────────────────────────────────────────────────────────────────────┤
│  └─ 项目: FlowCore (ID: 1)                                              │
│     最新批次: BR-20260701-001                                            │
│     状态: Finished | 结果: 15通过/2失败/17总计 (88.2%) | 耗时: 4m30s    │
│     链接: http://143.64.213.113:82/batch/BR-20260701-001                 │
│                                                                          │
│  └─ 项目: FlowReport (ID: 2)                                            │
│     最新批次: BR-20260701-002                                            │
│     状态: Running | 结果: 5通过/0失败/12总计 (41.7%) | 耗时: 2m15s      │
│     链接: http://143.64.213.113:82/batch/BR-20260701-002                 │
└──────────────────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────────────────┐
│ 服务器: OneForm 生产环境 (oneform-server)                                │
│ 地址: http://143.64.213.113:84/                                         │
├──────────────────────────────────────────────────────────────────────────┤
│  └─ 项目: OneForma (ID: 1)                                              │
│     最新批次: BR-20260701-003                                            │
│     状态: Finished | 结果: 20通过/0失败/20总计 (100%) | 耗时: 3m45s     │
│     链接: http://143.64.213.113:84/batch/BR-20260701-003                 │
│                                                                          │
│  └─ 项目: OneFormAdmin (ID: 2)                                          │
│     最新批次: BR-20260701-004                                            │
│     状态: Finished | 结果: 18通过/1失败/19总计 (94.7%) | 耗时: 5m10s     │
│     链接: http://143.64.213.113:84/batch/BR-20260701-004                 │
└──────────────────────────────────────────────────────────────────────────┘

╔══════════════════════════════════════════════════════════════════════════╗
║ 汇总: 2个服务器 | 4个项目 | 58通过/3失败/68总计 (85.3% 综合通过率)      ║
╚══════════════════════════════════════════════════════════════════════════╝
```

### 2.7 结果区分机制（服务器+项目双标识）

所有结果输出必须同时标识服务器和项目：

| 输出场景 | 标识方式 |
|----------|----------|
| CLI 结果列表 | 前缀显示 `[服务器名/项目名]` |
| JSON 输出 | 包含 `serverId`、`serverName`、`projectId`、`projectName` |
| HTML 报告 | 按服务器分组，每个服务器下按项目分组，不同服务器用不同主色调 |
| Teams 通知 | 消息标题包含 `[服务器名] 项目名` |
| Jira Issue | Issue 标题包含 `[服务器名/项目名]` 前缀 |
| 退出码 | 非零退出码时输出包含失败的服务器和项目列表 |

### 2.8 架构层级关系图

```
┌─────────────────────────────────────────────────────────┐
│              CLI 命令层 (mcp-test)                       │
├─────────────────────────────────────────────────────────┤
│  servers list/select/show/add/remove/login             │
│  projects list/select/show                             │
│  run/status/results/cancel/report                     │
└──────────────────┬──────────────────────────────────────┘
                   │
        ┌──────────┴──────────┐
        │                     │
        ▼                     ▼
┌─────────────────┐   ┌─────────────────┐
│  服务器A         │   │  服务器B         │
│  flow-server    │   │  oneform-server │
│  url: :82       │   │  url: :84       │
│  token: xxx     │   │  token: yyy     │
├─────────────────┤   ├─────────────────┤
│ ApiClient A     │   │ ApiClient B     │
├─────────────────┤   ├─────────────────┤
│ 项目1: FlowCore│   │ 项目1: OneForma │
│ 项目2: FlowRep │   │ 项目2: OneFormAd│
└─────────────────┘   └─────────────────┘
        │                     │
        └──────────┬──────────┘
                   ▼
┌─────────────────────────────────────────────────────────┐
│           结果聚合层 (ResultAggregator)                  │
│  跨服务器汇总 | 项目归属标识 | 综合报告生成            │
└─────────────────────────────────────────────────────────┘
```

---

## 三、CLI 命令增强（第一阶段）

### 3.1 命令列表（当前已实现 vs 待增强）

| 命令 | 功能 | 状态 | 说明 |
|------|------|------|------|
| `mcp-test auth login/status/logout` | 认证管理 | ✅ 已实现 | 支持单服务器认证 |
| `mcp-test projects list` | 列出项目 | ✅ 已实现 | 单服务器场景，待增强支持 --server |
| `mcp-test modules/suites/environments list` | 查询模块/套件/环境 | ✅ 已实现 | 支持 --project 参数 |
| `mcp-test run` | 执行测试 | ✅ 已实现 | 待增强 --server/--all-servers |
| `mcp-test status` | 查询状态 | ✅ 已实现 | 待增强 --server |
| `mcp-test results` | 获取结果 | ✅ 已实现 | 待增强 --all-servers |
| `mcp-test cancel` | 取消测试 | ✅ 已实现 | - |
| `mcp-test report` | 生成报告 | ✅ 已实现 | 支持 junit/html/summary |
| `mcp-test open` | 打开浏览器 | ✅ 已实现 | 自动生成免登录链接 |
| `mcp-test config init/show` | 配置管理 | ✅ 已实现 | 支持 ${VAR} 变量插值 |
| `mcp-test commands` | 命令帮助 | ✅ 已实现 | - |
| `mcp-test servers list/select/show/add/remove/login` | **多服务器管理** | 🔨 待开发 | 场景二核心命令 |
| `mcp-test run --all-servers` | **跨服务器批量执行** | 🔨 待开发 | 多服务器并发执行 |
| `mcp-test results --all-servers` | **跨服务器结果汇总** | 🔨 待开发 | 跨服务器聚合展示 |
| `mcp-test report --all-servers` | **跨服务器汇总报告** | 🔨 待开发 | 跨服务器综合报告 |

### 3.2 Run 命令增强参数（多服务器场景）

| 参数 | 说明 | 示例 |
|------|------|------|
| `--server <id/name>` | 指定服务器（场景二） | `--server flow-server` |
| `--project <id/name>` | 指定项目（场景一） | `--project OneForma` |
| `--all-servers` | 对所有服务器执行 | `--all-servers` |
| `--modules <m1,m2>` | 指定模块 | `--modules Auth,User` |
| `--suite <id>` | 指定套件 | `--suite 10` |
| `--testcases <ids>` | 指定测试用例 | `--testcases 101,102` |
| `--environment <id>` | 指定环境 | `--environment 2` |
| `--wait` | 等待完成 | `--wait` |
| `--timeout <sec>` | 超时时间 | `--timeout 600` |
| `--callback-url <url>` | 异步回调通知 | `--callback-url http://cb.example.com` |
| `--headless` | 无头模式 | `--headless` |
| `--ci` | CI模式执行（等同 --headless --wait） | `--ci` |

### 3.3 配置文件向后兼容设计

为保持向后兼容，采用**渐进式配置演进**策略：

```yaml
# ===== 兼容模式（单服务器，旧配置文件仍可用） =====
server: http://159.27.51.86:82
apiKey: ${MCP_TEST_TOKEN}
project: OneForma          # 默认项目

# ===== 新模式（多服务器，向下兼容） =====
servers:
  - id: default-server
    name: 默认服务器
    url: http://159.27.51.86:82       # 与 server 字段同步
    apiKey: ${MCP_TEST_TOKEN}          # 与 apiKey 字段同步
    projects:
      - id: 1
        name: OneForma                 # 与 project 字段同步
        modules: [PMPAPC, UserAuth]
```

**兼容规则**：
1. 检测到顶层 `server` 字段时，自动构建单元素的 `servers` 数组
2. 检测到顶层 `apiKey` 时，应用到第一个服务器
3. 检测到顶层 `project` 时，作为默认项目名应用到第一个服务器
4. 同时存在新旧配置时，新配置（servers）优先级更高

---

## 四、CI/CD Pipeline 集成

### 4.1 单服务器 CI 场景（场景一）

适用于同一系统内多子项目的测试触发：

```yaml
# 单服务器多项目测试
- script: |
    mcp-test run --project $(ProjectName) --modules $(Modules) --ci
  displayName: 'Run tests for $(ProjectName)'

- script: |
    mcp-test results $(BatchRunId) --output json > test-results.json
  displayName: 'Collect test results'

- script: |
    mcp-test report $(BatchRunId) --format junit --output ./test-results/junit.xml
  displayName: 'Generate JUnit report'
```

### 4.2 多服务器 CI 场景（场景二）

适用于不同业务系统分别部署的跨服务器测试：

```yaml
# 跨服务器批量测试（并发执行）
- script: |
    mcp-test run --server flow-server --project FlowCore --ci
  displayName: 'Run tests on Flow server'
  continueOnError: true

- script: |
    mcp-test run --server oneform-server --project OneForma --ci
  displayName: 'Run tests on OneForm server'
  continueOnError: true

# 或使用 --all-servers 一键触发所有服务器
- script: |
    mcp-test run --all-servers --ci
  displayName: 'Run tests on all servers'

# 跨服务器结果汇总
- script: |
    mcp-test results --all-servers --output json > all-results.json
    cat all-results.json
  displayName: 'Collect all server results'

# 生成跨服务器汇总报告
- script: |
    mcp-test report --all-servers --format summary --output ./test-results/summary.json
  displayName: 'Generate cross-server summary'
```

### 4.3 质量门禁配置（规划中）

```yaml
- task: QualityGate@1
  inputs:
    passRateThreshold: '90'
    maxFailures: '5'
    crossServerCheck: true    # 跨服务器质量检查
  displayName: 'Quality gate check'
```

---

## 五、数据流程图

> **流程图已迁移至独立 HTML 页面**，包含详细注释、风险等级判定标准和交互式导航。

### 访问方式

直接打开 HTML 文件查看完整流程图：

[📊 数据流程图 HTML 页面](file:///d:/Code/AI%20Testing/MCPPlaywright/docs/flowcharts.html)

### 流程图概览

| 流程图编号 | 名称 | 主要内容 | 状态 |
|------------|------|----------|------|
| 6.1 | CLI 命令执行数据流 | 从用户/CI输入到后端API执行的完整流程 | 当前实现 |
| 6.2 | Run 命令完整执行流程 | 项目ID解析、CI检测、轮询、报告导出 | 当前实现 |
| 6.3 | 配置与认证数据流 | 三层配置合并、Token管理 | 当前实现 |
| 6.4 | CI/CD Pipeline 数据流 | CI环境检测、自动等待、BlockPipeline | 当前+规划 |
| 6.5 | 增量回归数据流 | 风险等级判定、智能测试策略 | 规划中 |
| 6.6 | 外部系统集成数据流 | Jira/Teams/Azure DevOps反馈闭环 | 未来演进 |
| 6.7 | 多服务器架构数据流 | 双场景多项目架构、跨服务器聚合 | 规划中 |

---

## 六、未来演进路线

| 阶段 | 目标 | 时间 |
|------|------|------|
| **Phase 1** | CLI 命令增强 + 多项目配置（双场景） | 当前 |
| **Phase 2** | 多服务器管理命令（servers 命令组） | 1周 |
| **Phase 3** | CI/CD 实战对接（--all-servers） | 2周 |
| **Phase 4** | 外部系统集成（Jira/Teams） | 3周 |
| **Phase 5** | 平台级 API 开放 | 4周 |
| **Phase 6** | AI Agent 集成 | 6周 |

---

## 七、风险评估

| 风险 | 等级 | 缓解措施 |
|------|------|----------|
| 后端 API 不支持多项目 | 高 | 与后端团队同步需求，确认 /Cli/Run 支持 projectId |
| 多服务器认证复杂度 | 高 | 为每个服务器独立维护 Token，servers login 命令 |
| 配置文件格式变更 | 中 | 向后兼容设计，旧配置自动转换 |
| 认证机制变更 | 中 | 保持向后兼容 |
| CLI 性能问题 | 低 | 使用异步请求 |
| 结果数据量大 | 中 | 分页 + 缓存 |
| 跨服务器结果聚合延迟 | 中 | 并行请求 + 超时控制 |

---

## 八、边界场景与异常处理

### 8.1 多服务器异常场景

| 场景 | 处理策略 |
|------|----------|
| **部分服务器不可达** | --all-servers 模式下，单个服务器连接失败不应阻塞其他服务器执行，最终在汇总报告中标记该服务器为 "Unreachable" |
| **部分服务器认证过期** | 调用 API 返回 401 时，提示用户执行 `servers login <serverId>` 重新认证，不影响其他已认证服务器 |
| **跨服务器聚合超时** | 每个服务器请求设置独立超时（默认30秒），超时的服务器结果标记为 "Timeout"，不阻塞整体汇总 |
| **BatchRunId 冲突** | 不同服务器的 BatchRunId 可能重复，结果存储时必须携带 serverId 作为复合主键 |
| **网络代理需求** | 支持每服务器独立配置 `proxy` 字段，满足企业内网代理场景 |

### 8.2 并发执行策略

| 参数 | 说明 |
|------|------|
| `--all-servers` | 默认**并发执行**所有服务器的测试，提升整体效率 |
| `--all-servers --sequential` | 可选串行模式，适用于资源受限环境 |
| 并发数控制 | 默认并发数=服务器数，可通过 `--max-parallel <n>` 限制 |
| 结果同步 | 每个服务器独立轮询状态，互不干扰，最终通过 ResultAggregator 汇总 |

### 8.3 配置迁移场景

从单服务器配置迁移到多服务器配置的步骤：

```bash
# 步骤1：备份旧配置
cp .mcp-test.yml .mcp-test.yml.bak

# 步骤2：添加新服务器
mcp-test servers add --id new-server --name "新服务器" --url http://new-server:port

# 步骤3：对新服务器认证
mcp-test servers login new-server

# 步骤4：迁移项目配置
mcp-test projects list --server new-server  # 查看新服务器的项目列表

# 步骤5：切换默认服务器
mcp-test servers select new-server
```

### 8.4 其他边界场景

| 场景 | 处理策略 |
|------|----------|
| **空项目列表** | servers list 显示 "No projects configured"，引导用户配置 |
| **项目名称冲突** | 同一服务器下项目名称必须唯一，跨服务器可重名 |
| **环境差异** | 每个项目可独立配置 environment，支持不同环境并行测试 |
| **超时控制** | --all-servers 模式下整体超时 = max(各服务器超时)，单服务器超时不影响其他 |
| **取消操作** | `cancel <batchId> --server <id>` 取消指定服务器的任务；`cancel --all-servers` 取消所有 |
| **报告合并** | 跨服务器报告按服务器分目录存储：./test-results/{serverId}/junit.xml |

---

*文档版本: v3.3 | 更新时间: 2026-07-01 | 支持双场景多项目架构*
