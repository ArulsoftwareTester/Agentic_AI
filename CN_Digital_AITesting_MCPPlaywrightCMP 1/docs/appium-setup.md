# Appium 2.x 安装与配置

> Date: 2026-09-18 | Status: Active | Audience: 移动端测试执行者 / 环境部署

> 适用范围：本项目的 Appium driver 集成（Android UiAutomator2 + iOS XCUITest）。
> 与 Playwright/Web 测试无依赖，仅在做移动端 APP 测试时需要安装。

## 1. 前置条件

- Node.js >= 18（Appium 2.x 要求）
- Python >= 3.10（项目已要求）
- Java JDK >= 8（Android driver 必需），配置 `JAVA_HOME`
- Android SDK（Android 测试必需），配置 `ANDROID_HOME`
- Xcode 13+ + Carthage（仅 iOS 测试，且必须 macOS）
- 真机或模拟器：
  - Android：开发者模式 + USB 调试
  - iOS：开发者证书 + 设备信任

## 2. 安装 Appium 2.x Server

```bash
npm install -g appium
appium --version    # 应 >= 2.0.0
```

验证：

```bash
appium --use-plugins=images
# 输出包含 "Appium REST http interface listener started" 即可
```

## 3. 安装 Drivers

```bash
# Android（UiAutomator2）
appium driver install uiautomator2
appium driver list                  # 确认已安装

# iOS（XCUITest，仅 macOS）
appium driver install xcuitest
```

升级：

```bash
appium driver update uiautomator2
appium driver update xcuitest
```

## 4. 配置环境变量

在项目根目录 `c:\MCPPlayWright\CN_Digital_AITesting_MCPPlaywrightCMP\.env` 中设置：

```env
APPIUM_SERVER_URL=http://localhost:4723
ANDROID_HOME=C:\Users\<You>\AppData\Local\Android\Sdk
IOS_WDA_PORT=8100
APPIUM_APPS_DIR=c:\MCPPlayWright\CN_Digital_AITesting_MCPPlaywrightCMP\apps
```

| 变量 | 用途 | 必需 |
|---|---|---|
| `APPIUM_SERVER_URL` | Appium Server 监听地址，Python 端 `webdriver.Remote()` 连此 URL | 是 |
| `ANDROID_HOME` | Android SDK 路径，UiAutomator2 driver 启动时读取 | Android 测试 |
| `IOS_WDA_PORT` | WebDriverAgent 端口（iOS 专属），由 `appium_manager.py` 写入 `wdaPort` capability | iOS 测试 |
| `APPIUM_APPS_DIR` | 被测 app 安装包存放目录，`appium_manager.py` 默认从此处拼 `android-debug.apk` | 是 |

harness 17-stage 流水线（semantic_harness）可选变量——无设备联调模式；读取方为 harness 侧模块（`appium_census.py` / `appium_dry_run.py` / `appium_connectivity_precheck.py`）而非 `appium_manager.py`，详见 [`docs/appium-test-flow-reference.md`](./appium-test-flow-reference.md) §10.5：

```env
# 可选：无设备 fake Appium Server（fake_appium_server.py），优先级高于 APPIUM_SERVER_URL
FAKE_APPIUM_URL=http://127.0.0.1:4723
# 可选：precheck session 冒烟开关（1/true/yes/on 开启；默认 OFF 只探活 /status，真实设备零副作用）
APPIUM_PRECHECK_SESSION_SMOKE=0
```

| 变量 | 用途 | 必需 |
|---|---|---|
| `FAKE_APPIUM_URL` | 无设备 fake Appium Server 地址；harness census / dry_run / precheck 的 server 解析优先级为 显式参数 > `FAKE_APPIUM_URL` > `APPIUM_SERVER_URL` > 默认 `http://127.0.0.1:4723` | 否 |
| `APPIUM_PRECHECK_SESSION_SMOKE` | harness 连接性预检的 session 冒烟开关：开启时 create→delete 一次冒烟，默认 OFF 仅 GET `/status` 探活 | 否 |

C# 后端可选配置（`c:\MCPPlayWright\CN_Digital_AITesting_MCPPlaywright\YiSha.Web\YiSha.Admin.WebApi\appsettings.json`）：

```json
"Orchestrator": {
  "MCP": {
    "PlaywrightMcpEndpoint": "http://localhost:5001/api/mcp",
    "AppiumServerUrl": "http://localhost:4723"
  }
}
```

> 注：单一 MCP 端点策略下，`PlaywrightMcpEndpoint` 是统一 MCP server 入口；`AppiumServerUrl` 仅作参考配置，Python 端以 `.env` 为准。

## 5. 放置被测应用

将 Android `.apk` 放到 `APPIUM_APPS_DIR` 下，默认命名为 `android-debug.apk`（可在 capability 中覆盖 `app` 字段）。
iOS 的 `.app` 或 `.ipa` 同样放置，capability 中提供 `app` 路径或 `bundleId`。

## 6. 启动顺序

```bash
# 1. 启动 Appium Server（CMD/Terminal）
appium --use-plugins=images

# 2. 启动 Python MCP server（项目根目录）
cd c:\MCPPlayWright\CN_Digital_AITesting_MCPPlaywrightCMP
python main_fast_api.py

# 3. 启动 C# 后端 + Web 前端（按既有方式）
```

## 7. 验证 Driver 可用

```bash
# 列出已安装 driver
appium driver list

# 查看 driver 详细信息
appium driver info uiautomator2
appium driver info xcuitest
```

UI 检查（推荐）：启动 Appium Desktop 或运行 `appium` 后访问 `http://localhost:4723/`，能开 inspector session 即安装成功。

## 8. 常见问题

- **`UiAutomator2 driver not found`**：`appium driver install uiautomator2` 重装，检查 `appium driver list`。
- **`Cannot find Android SDK`**：确认 `ANDROID_HOME` 指向 SDK 根目录（含 `platform-tools/` 子目录）。
- **iOS `WebDriverAgent` 启动失败**：需要 Apple Developer 账号 + 设备已信任，参考 https://github.com/appium/appium-xcuitest-driver。
- **`Appium-Python-Client` 版本不兼容**：本项目**不依赖** `Appium-Python-Client`，所有 Appium 调用通过 `AppiumRestClient`（async httpx）直连 Appium Server REST endpoint；如误装旧版（3.x Appium 1.x 风格）请卸载，避免 `selenium`/`appium` 旧依赖冲突。
- **Windows 上 iOS 测试**：不支持，必须在 macOS 上跑。
- **iOS 系统 alert 自动 dismiss 问题**：`AppiumManager._create_driver` iOS 分支 caps 已默认 `autoDismissAlerts: False`（JSON bool），无需用户配置。测试用例通过 step 字段 `step["accept_alert"] = True` / `step["dismiss_alert"] = True` 在 `pre_step_hook` 显式控制 alert；详见 [`docs/appium-test-flow-reference.md`](./appium-test-flow-reference.md) "iOS Alert 处理" 章节。

## 9. 与 Playwright 共存

- 两套驱动并行：Web 测试走 `platform=0` → Playwright；移动端测试走 `platform=1`（Android）或 `platform=2`（iOS）→ Appium。
- 共用同一 MCP server（`main_fast_api.py`），按 `platform` 参数内部分派，无需两个进程。
- 共用同一 C# orchestrator 与 Web 前端。
