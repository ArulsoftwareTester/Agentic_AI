# AI MCP Playwright - 部署与配置文档

## 1. 系统架构概览

```
┌─────────────────────────────────────────────────────────────────────┐
│                        用户浏览器                                    │
│  http://159.27.51.86:82  (Nginx → 前端静态文件)                     │
└──────────────────────────────┬──────────────────────────────────────┘
                               │ API 请求
                               ▼
┌─────────────────────────────────────────────────────────────────────┐
│  Nginx (port 80/443)                                                │
│  /api/* → proxy_pass http://127.0.0.1:5001                          │
│  /*     → 前端静态文件                                               │
└──────────────────────────────┬──────────────────────────────────────┘
                               │
          ┌────────────────────┼─────────────────────┐
          ▼                    ▼                      ▼
┌──────────────────┐ ┌──────────────────┐ ┌──────────────────────────┐
│  WebApi          │ │  MVC Admin       │ │  Python MCP Server       │
│  port 5001       │ │  port 5000       │ │  port 8001               │
│  (后端 API)      │ │  (管理后台)      │ │                           │
│                  │ │                  │ │  /api/mcp                 │
│  Orchestrator    │ │                  │ │  → playwright_mcp         │
│  Engine          │ │                  │ │    (基础设施层)            │
│                  │ │                  │ │                           │
│                  │ │                  │ │  /oneforma/mcp            │
│                  │ │                  │ │  → oneforma_mcp           │
│                  │ │                  │ │    (业务操作层)            │
│                  │ │                  │ │                           │
│                  │ │                  │ │  /oneformabusiness/mcp    │
│                  │ │                  │ │  → oneforma_business_mcp  │
│                  │ │                  │ │    (非核心)               │
└────────┬─────────┘ └──────────────────┘ └──────────────────────────┘
         │                                        │
         ▼                                        ▼
┌──────────────────┐                  ┌──────────────────────────┐
│  Azure SQL       │                  │  Playwright Chromium     │
│  (数据库)        │                  │  (浏览器自动化)           │
└──────────────────┘                  └──────────────────────────┘
```

## 2. 项目结构

```
d:\EDGE\AI\codenew\
├── CN_Digital_AITesting_MCPPlaywright/          # 后端 (C# ASP.NET Core)
│   ├── YiSha.Entity/                             # 实体 & 模型
│   │   ├── YiSha.Entity/AIMCPPlaywright/         # 数据库实体
│   │   ├── YiSha.Model/Param/AIMCPPlaywright/    # 请求参数
│   │   ├── YiSha.Model/Result/AIMCPPlaywright/   # 响应结果
│   │   └── YiSha.Enum/AIMCPPlaywright/           # 枚举
│   ├── YiSha.Business/                           # 业务层
│   │   ├── YiSha.Business/AIMCPPlaywright/       # BLL (业务逻辑)
│   │   ├── YiSha.Service/AIMCPPlaywright/        # Service (基础设施)
│   │   └── YiSha.Business.AutoJob/AIMCPPlaywright/# 定时任务
│   ├── YiSha.Web/                                # Web 层
│   │   ├── YiSha.Admin.WebApi/                   # WebAPI (port 5001)
│   │   │   ├── Controllers/AIMCPPlaywright/      # API 控制器
│   │   │   ├── Startup.cs                        # DI 注册
│   │   │   └── appsettings.json                  # 后端配置
│   │   └── YiSha.Admin.Web/                      # MVC Admin (port 5000)
│   └── Document/                                 # 文档 & SQL 脚本
│
├── CN_Digital_AITesting_MCPPlaywrightCMP/        # MCP Server (Python)
│   ├── main.py                                   # 入口 (uvicorn port 8001)
│   ├── .env                                      # 环境变量
│   ├── src/
│   │   ├── mcp_server/                           # MCP 工具定义
│   │   │   ├── playwright_tools.py               # 基础设施工具
│   │   │   └── oneforma_tools.py                 # 业务操作工具
│   │   ├── playwright_server/
│   │   │   └── playwright_manager.py             # Playwright 管理器 (SessionPool)
│   │   ├── config/
│   │   │   └── app_config.py                     # MCP 配置
│   │   └── fast_api/                             # FastAPI 接口
│   └── .venv/                                    # Python 虚拟环境
│
└── CN_Digital_AITesting_MCPPlaywrightWeb/        # 前端 (React + Vite)
    ├── .env.development                          # 开发环境
    ├── .env.dev-ups                              # dev-ups 环境
    ├── .env.uat-oneforma                         # UAT OneForma 环境
    ├── .env.uat-flow                             # UAT Flow 环境
    ├── .env.intune                               # Intune 环境
    ├── .env.production                           # 生产环境
    ├── vite.config.ts                            # Vite 构建配置
    └── src/
        ├── pages/                                # 页面
        │   ├── SiteDetail/commponents/testCasePage/  # 测试用例页面
        │   ├── TestSuite/                        # 测试套件
        │   └── McpTestSuite/                     # MCP 工具管理
        ├── types/                                # TypeScript 类型
        └── api/                                  # API 调用
```

## 3. 环境配置

### 3.1 后端配置 (appsettings.json)

文件路径: `CN_Digital_AITesting_MCPPlaywright/YiSha.Web/YiSha.Admin.WebApi/appsettings.json`

```json
{
  "SystemConfig": {
    "LoginProvider": "WebApi",
    "SnowFlakeWorkerId": 2,
    "AllowCorsSite": "http://localhost:5000,http://localhost:5173,http://localhost:5174",
    "DBProvider": "SqlServer",
    "DBConnectionString": "<见下方环境配置>",
    "DBCommandTimeout": 180,
    "ExpiredMinutes": 30,
    "CacheProvider": "Memory",
    "IsEnableAutoJob": true
  },
  "Orchestrator": {
    "MCP": {
      "BaseUrl": "http://localhost:8001",
      "PlaywrightMcpEndpoint": "http://localhost:8001/api/mcp",
      "OneFormaMcpEndpoint": "http://localhost:8001/oneforma/mcp"
    },
    "OpenAI": {
      "ApiType": "azure",
      "BaseUrl": "https://gpt-demo.openai.azure.com",
      "ApiKey": "",
      "ApiVersion": "2024-12-01-preview",
      "DeploymentName": "gpt-4.1",
      "Model": "gpt-4.1"
    }
  }
}
```

**数据库连接字符串 (按环境切换):**

> **NOTE (P-Fix-Credential-Centralization 2026-08-03):** Passwords are no longer
> documented in this file. The single source of truth for DB credentials is
> `YiSha.Web/YiSha.Admin.WebApi/appsettings.json` → `SystemConfig:DBConnectionString`.
> For environment-specific overrides, set env var `HARNESS_DB_CONN_STR` or
> restore `DBConnectionString` in the corresponding `appsettings.{Environment}.json`.

| 环境 | 连接字符串 |
|------|-----------|
| dev (开发) | `Server=tcp:centificaitestingazuresqlserver.database.chinacloudapi.cn,1433;Initial Catalog=AIMCPPlaywrightV2_dev;User ID=centific;Password=<see appsettings.json>;Encrypt=True;TrustServerCertificate=False;Connection Timeout=30;` |
| Flow (测试/生产) | `server=143.64.213.113;database=AIMCPPlaywrightV2_Flow;user=AI;password=<see appsettings.json>;TrustServerCertificate=True;Encrypt=False` |

### 3.2 MCP Server 配置

**环境变量** (`.env`):
```
FASTMCP_HOST=127.0.0.1
FASTMCP_PORT=8080
OPENAI_API_KEY=<GitHub PAT Token>
```

**应用配置** (`src/config/app_config.py`):
```python
class AppConfig:
    UPLOAD_SERVER_URL = "http://159.27.51.86/"    # 文件上传服务器
    EXECUTABLE_PATH = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe"  # Chrome 路径
    HEADLESS = False                                # 是否无头模式
    VIEW_SIZE = None                                # 浏览器窗口大小 (None=默认)
    CLOUD_SERVER_URL = "http://159.27.51.86/CloudService/GetContainerGroup"  # 容器服务
    DELETEE_SERVICE_SECOND = 12000                  # 容器占用超时(秒)
```

**端口配置**: 环境变量 `TC_PORT`，默认 `8000`（当前实际使用 `8001`）

**MCP 路由挂载** (`main.py`):
```python
Mount("/api", app=playwright_mcp.streamable_http_app())              # 基础设施层
Mount("/oneforma", app=oneforma_mcp.streamable_http_app())           # 业务操作层
Mount("/oneformabusiness", app=oneforma_business_mcp.streamable_http_app())  # 非核心
```

### 3.3 前端配置

**环境变量文件:**

| 文件 | API 地址 | 用途 |
|------|---------|------|
| `.env.development` | `http://localhost:5001` | 本地开发 |
| `.env.dev-ups` | `http://159.27.51.86:8080` | dev-ups 环境 |
| `.env.uat-oneforma` | `http://143.64.213.113:8080` | UAT OneForma |
| `.env.uat-flow` | `http://143.64.213.113:80` | UAT Flow |
| `.env.intune` | `http://143.64.213.113:8081` | Intune |
| `.env.production` | (注释掉) | 生产环境 |

**构建命令:**
```bash
# 开发模式 (默认 .env.development)
npm run dev

# 指定环境构建
npm run build -- --mode dev-ups          # dev-ups
npm run build -- --mode uat-oneforma     # UAT OneForma
npm run build -- --mode uat-flow         # UAT Flow
```

**Vite 代理配置** (`vite.config.ts`):
- 开发模式下 `/api` 代理到 `http://159.27.51.86`
- 构建时通过 `VITE_API_BASE_URL` 环境变量注入 API 地址

## 4. 部署步骤

### 4.1 后端部署

```bash
# 1. 修改 appsettings.json 中的数据库连接字符串和 MCP 端点

# 2. 构建
dotnet build YiSha.Web/YiSha.Admin.WebApi/YiSha.Admin.WebApi.csproj

# 3. 运行 WebAPI
dotnet run --project YiSha.Web/YiSha.Admin.WebApi/YiSha.Admin.WebApi.csproj --no-build
# 默认监听 http://localhost:5001
```

### 4.2 MCP Server 部署

```bash
# 1. 创建虚拟环境
cd CN_Digital_AITesting_MCPPlaywrightCMP
uv venv .venv

# 2. 激活环境
.venv\Scripts\activate

# 3. 安装依赖
uv pip install -e .

# 4. 安装 Playwright 浏览器驱动
playwright install

# 5. 修改 .env 和 app_config.py 中的配置

# 6. 启动 (默认 port 8001)
python main.py
# 或指定端口: set TC_PORT=8001 && python main.py
```

### 4.3 前端部署

```bash
# 1. 安装依赖
cd CN_Digital_AITesting_MCPPlaywrightWeb
npm install

# 2. 构建指定环境
npm run build -- --mode dev-ups

# 3. 部署 dist/ 目录到 Nginx 静态文件目录
```

### 4.4 Nginx 配置

参考 `Document/nginx.conf`，关键配置:

```nginx
server {
    listen 82;
    server_name 159.27.51.86;

    # 前端静态文件
    location / {
        root /path/to/dist;
        try_files $uri $uri/ /index.html;
    }

    # API 代理
    location /api/ {
        proxy_pass http://127.0.0.1:5001/;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }
}
```

## 5. SessionPool 机制

### 5.1 概述

SessionPool 实现**浏览器上下文复用**，避免每次测试用例都启动新浏览器。同一用户+环境+项目的测试用例共享一个 BrowserContext，通过 Tab (Page) 隔离不同测试用例。

### 5.2 Session Key 生成

```python
session_key = hashlib.md5(f"{name}_{env}_{project}".encode()).hexdigest()[:24]
```

- `name`: 登录用户名
- `env`: 环境标识
- `project`: 项目标识

### 5.3 生命周期

```
login_to_oneforma (runGuid=A)
  → 创建 Browser + Context + Page
  → session_pool[key] = {browser, context, pages: {A: page}, ref_count: 1}
  → runGuid_to_session[A] = key

login_to_oneforma (runGuid=B, 同一 session_key)
  → 复用 Browser + Context
  → 创建新 Page
  → session_pool[key].pages[B] = new_page
  → session_pool[key].ref_count = 2
  → runGuid_to_session[B] = key

close_browser (runGuid=A)
  → 关闭 Page A
  → ref_count = 1
  → 浏览器保持打开

close_browser (runGuid=B)
  → 关闭 Page B
  → ref_count = 0
  → 浏览器保持打开 (等待下次复用)
```

### 5.4 runGuid 传递链

C# Orchestrator 中所有 MCP 工具调用必须传递 `runGuid`，否则 SessionPool 无法定位正确的 Page:

```
OrchestratorMcpService.cs:
  McpLogin         → runGuid = browserId (= runGuid)
  McpGetPageHtml   → runGuid = browserId
  McpExecuteScript → runGuid = browserId
  McpCloseBrowser  → runGuid = browserId
```

## 6. 执行流程

### 6.1 Orchestrator 执行阶段

```
ExecuteTestCaseDirect API
  → OrchestratorEngine.ExecuteAsync
    → CaseExecutionOrchestrator.ExecuteCaseAsync
      → Phase1: 解析路由 (LockRoute / AIRoute / AIWithLockedRoute)
      → Phase2: 登录 (login_Oneforma + SessionPool 注册)
      → Phase3: 逐步骤执行
          → 优先: oneforma_mcp 业务工具 → 生成代码 URL → 下载 → execute_script
          → 降级: LLM 生成脚本 → execute_script
      → Phase4: 关闭浏览器 (close_browser → SessionPool 释放 Tab)
```

### 6.2 步骤执行策略

| 路由类型 | Phase1 标准化 | Phase3 执行策略 |
|---------|-------------|---------------|
| LockRoute | 跳过 (使用锁定脚本) | 直接执行锁定脚本 |
| AIWithLockedRoute | 跳过 | 优先 MCP 工具 → 降级 LLM |
| AIRoute | OpenAI 标准化 | LLM 生成脚本 |

## 7. 关键配置检查清单

部署新环境时，请逐项确认:

- [ ] `appsettings.json` 数据库连接字符串正确
- [ ] `appsettings.json` MCP 端点地址正确 (BaseUrl, PlaywrightMcpEndpoint, OneFormaMcpEndpoint)
- [ ] `appsettings.json` OpenAI 配置正确 (或从数据库 AIWorkFlowEntity 表获取)
- [ ] MCP Server `.env` 中 OPENAI_API_KEY 已配置
- [ ] MCP Server `app_config.py` 中 UPLOAD_SERVER_URL 指向正确服务器
- [ ] MCP Server `app_config.py` 中 EXECUTABLE_PATH 指向 Chrome 可执行文件
- [ ] MCP Server `app_config.py` 中 HEADLESS 模式设置正确
- [ ] 前端 `.env.*` 文件中 VITE_API_BASE_URL 指向正确后端
- [ ] Nginx 代理配置正确 (API 转发 + 前端静态文件)
- [ ] Playwright 浏览器驱动已安装 (`playwright install`)
- [ ] Python 虚拟环境依赖已安装 (`uv pip install -e .`)

## 8. 常见问题排查

### 8.1 Chrome 浏览器被关闭

**症状**: 测试用例执行完后 Chrome 浏览器被关闭

**原因**: `close_browser` 调用时未传递 `runGuid`，导致走旧路径关闭整个浏览器

**排查**:
1. 检查 MCP 日志: `close_browser` 调用时 `runGuid` 是否为 `None`
2. 检查 `OrchestratorMcpService.cs` 中所有 MCP 工具调用是否传递了 `runGuid`

### 8.2 HTML is empty

**症状**: 步骤执行时报 "HTML is empty"

**原因**: `get_page_html` 未传递 `runGuid`，无法通过 SessionPool 找到正确的 Page

**排查**:
1. 检查 MCP 日志: `get_page_html` 是否使用了 SessionPool 路径
2. 检查 `OrchestratorMcpService.cs` 中 `McpGetPageHtml` 是否传递了 `runGuid`

### 8.3 Lock is not acquired

**症状**: MCP 工具调用报 `RuntimeError: Lock is not acquired`

**原因**: `asyncio.Lock` 跨 task 使用，acquire 和 release 不在同一 task

**解决**: SessionPool 路径中移除 `asyncio.Lock`，Orchestrator 保证串行执行

### 8.4 步骤状态显示错误 (passed 显示为 Fail)

**症状**: API 返回 `IsSuccess: true`，但前端显示 "Fail"

**排查**:
1. 直接调用 API 确认返回数据: `GET /TestCaseRunResult/GetTestCaseRunResult?TestCaseId=xxx&environmentId=xxx`
2. 检查 `StepsDetail[].IsSuccess` 是否为 `true`
3. 确认前端代码已构建部署最新版本
4. 检查浏览器缓存 (Ctrl+Shift+R 强制刷新)

### 8.5 SessionPool 复用登录返回空 HTML

**症状**: 复用 session 时 `login_to_oneforma` 返回 `html: ''`

**原因**: 复用 session 时只创建新 Page，未执行导航和登录流程

**解决**: 复用 session 时在新 Page 上执行完整登录流程 (navigate → fill → click → OTP)

## 9. 端口汇总

| 服务 | 端口 | 说明 |
|------|------|------|
| WebAPI | 5001 | C# 后端 API |
| MVC Admin | 5000 | 管理后台 |
| MCP Server | 8001 | Python MCP 服务 |
| 前端 Dev | 5173/5174 | Vite 开发服务器 |
| Nginx | 80/82/443 | 反向代理 + 静态文件 |
