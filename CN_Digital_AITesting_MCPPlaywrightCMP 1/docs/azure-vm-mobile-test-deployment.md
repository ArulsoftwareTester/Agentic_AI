# 手机（Android / Appium）测试部署到 Azure VM

> Date: 2026-10-19 | Status: Draft | Audience: 环境部署 / 移动端测试执行者
>
> 适用范围：把当前在本机运行的 Android 手机测试（Outlook + Intune，用例如 TestId 743401）整套迁移到一台新的 Azure Windows VM。
> Appium 本身的安装细节见 [`appium-setup.md`](./appium-setup.md)，本文只写迁移到 Azure VM 的完整流程和差异点。

## 1. 整体架构

推荐全部组件放在同一台 VM 上，组件之间都走 `localhost`：

```
Android 模拟器 (AVD, emulator-5554)
      ↑ adb
Appium Server (4723, uiautomator2 driver)
      ↑ HTTP
Python MCP Server (8002, CMP 仓库, uv run main.py)
      ↑ HTTP /api/mcp
C# WebAPI (5001, YiSha.Admin.WebApi, .NET 8)
      ↑ HTTP
Web 前端 (5173, Vite, pnpm dev)

外部依赖：SQL Server 数据库（非本机、非 Azure SQL）、LLM 服务（harness 标准化用）、
          Google Play、Microsoft Entra / Intune 服务
```

## 2. 当前本机的基线版本（照此安装，减少差异）

| 组件 | 当前版本 / 配置 |
|---|---|
| 操作系统 | Windows build 10.0.26100 |
| Node.js | 22.19.0 |
| pnpm | 10.15.1（Web 仓库 `packageManager` 指定） |
| Appium | 3.8.0（npm 全局安装） |
| UiAutomator2 driver | 8.7.0 |
| JDK | 17.0.14（`JAVA_HOME=C:\Program Files\Java\jdk-17`） |
| Python | >= 3.13（`pyproject.toml` 要求），包管理用 uv（当前 0.6.17） |
| .NET SDK | 8.x（WebAPI 目标框架 net8.0） |
| 模拟器加速 | WHPX（Windows Hypervisor Platform） |
| 系统镜像 | `android-37.2` / `google_apis_playstore_ps16k` / `x86_64`（Android API 37，带 Google Play） |
| AVD | 名称 `default_policy`，设备型号 `sdk_gphone16k_x86_64`，序列号 `emulator-5554` |
| 设备上的被测应用 | Outlook（`com.microsoft.office.outlook`）、Intune 公司门户（`com.microsoft.windowsintune.companyportal`） |

## 3. 创建 Azure VM

### 3.1 规格要求

- **必须支持嵌套虚拟化**：Android 模拟器需要硬件加速（WHPX），而 WHPX 运行在 Azure VM 内部就是嵌套虚拟化。不支持的规格上模拟器要么起不来，要么慢到不可用。
  - 建议选 Intel 平台的 v5 系列，例如 `Standard_D8s_v5`（8 vCPU / 32 GB）。最低 4 vCPU / 16 GB，但模拟器 + Appium + 三个服务同时跑会比较吃紧。
  - 安全类型（Standard / Trusted Launch）对嵌套虚拟化的支持以 Azure 官方文档为准；**创建后务必用 4.1 节的 `emulator -accel-check` 验证**，不可用就换规格或改用 Standard 安全类型重建。
- **磁盘**：建议 256 GB 以上 Premium SSD（Android SDK + 系统镜像 + AVD + 代码 + 日志/视频）。
- **操作系统**：Windows 11 Enterprise 或 Windows Server 2025（与当前 build 26100 一致）。Android 模拟器官方支持的是桌面版 Windows，优先选 Windows 11。
- **没有 GPU**：模拟器使用软件渲染 `-gpu swiftshader_indirect`。

### 3.2 网络

- **入站**：只开放 RDP，并限制来源 IP（或使用 Azure Bastion）。4723 / 8002 / 5001 不要对公网开放。
  如果需要其他人从外部访问前端，再单独开放 5173（或经反向代理），同样限制来源 IP。
- **出站**：VM 需要能访问
  - SQL Server 数据库所在主机和端口（通常要让 DB 一侧把 VM 的出站 IP 加入白名单）；
  - LLM 服务地址（MCP / harness 使用）；
  - Google Play、Microsoft Entra / Intune / Outlook 相关服务（模拟器里的应用登录和策略下发）。

## 4. 安装软件

以下命令在 VM 上用**管理员 PowerShell** 执行。

### 4.1 启用虚拟化功能（之后重启）

Windows 11：

```powershell
Enable-WindowsOptionalFeature -Online -FeatureName Microsoft-Hyper-V-All -All
Enable-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform -All
Restart-Computer
```

Windows Server：

```powershell
Install-WindowsFeature -Name Hyper-V -IncludeManagementTools
Enable-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform -All
Restart-Computer
```

装完 Android SDK 后验证（必须看到 `WHPX ... is installed and usable`）：

```powershell
& "$env:ANDROID_HOME\emulator\emulator.exe" -accel-check
```

### 4.2 基础工具

```powershell
winget install --id Git.Git -e
winget install --id OpenJS.NodeJS.LTS -e        # 安装后确认 node --version 为 22.x，必要时用 --version 指定
winget install --id Microsoft.OpenJDK.17 -e
winget install --id Microsoft.DotNet.SDK.8 -e
winget install --id Python.Python.3.13 -e
winget install --id astral-sh.uv -e
winget install --id Google.AndroidStudio -e     # 用于装 Android SDK / 创建 AVD；也可只装 cmdline-tools

corepack enable
corepack prepare pnpm@10.15.1 --activate
```

### 4.3 Android SDK

用 Android Studio 的 SDK Manager，或 `sdkmanager` 安装：

```powershell
sdkmanager "platform-tools" "emulator" "system-images;android-37.2;google_apis_playstore_ps16k;x86_64"
```

> 包名以 `sdkmanager --list` 显示的实际名称为准。必须选 **带 Google Play（playstore）** 的镜像，否则无法从商店安装 Outlook 和公司门户。

设置系统环境变量（这些只是路径，不含任何密码）：

```powershell
$sdk = "$env:LOCALAPPDATA\Android\Sdk"
[Environment]::SetEnvironmentVariable("ANDROID_HOME", $sdk, "User")
[Environment]::SetEnvironmentVariable("ANDROID_SDK_ROOT", $sdk, "User")
[Environment]::SetEnvironmentVariable("JAVA_HOME", "<JDK 17 安装目录>", "User")
# PATH 追加：$sdk\platform-tools、$sdk\emulator
```

### 4.4 创建并启动模拟器

```powershell
avdmanager create avd -n default_policy -k "system-images;android-37.2;google_apis_playstore_ps16k;x86_64" -d pixel_9_pro_xl
emulator -avd default_policy -gpu swiftshader_indirect
adb devices        # 应看到 emulator-5554  device
```

> 设备定义名（`-d`）用 `avdmanager list device` 里有的即可，不影响测试。

### 4.5 Appium

```powershell
npm install -g appium@3.8.0
appium driver install uiautomator2@8.7.0
appium driver doctor uiautomator2     # 检查 ANDROID_HOME / JAVA_HOME / adb 是否就绪
appium                                # 默认监听 4723
```

验证：

```powershell
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:4723/status   # 返回 ready:true
```

> 查询会话列表 `/appium/sessions` 返回 500 是正常的（Appium 3 默认关闭了会话查询功能），不影响测试。

## 5. 准备模拟器里的被测环境（手工）

这部分没法脚本化，需要人在 RDP 里操作模拟器：

1. 在模拟器里登录一个 Google 账号，从 Play 商店安装 **Intune 公司门户** 和 **Outlook**。
2. 在 Outlook 里登录测试账号（例如用例里用到的 `default_policy@...`，以及 `unmanaged@...` 存储账号），等待 Intune 应用保护策略下发。
3. 按策略提示设置 Intune PIN。
4. 准备测试数据：收件箱第一封邮件主题为 `Subject, mobile test`，并带有附件 `test.pdf`（对应用例第 5～8 步）。

注意：

- **新模拟器对 Intune 来说是一台新设备**，不建议把旧机器的 AVD 目录直接拷过来复用，设备标识和注册状态可能冲突。
- **PIN 锁会在应用闲置一段时间后重新出现**：每次运行前需要手动打开 Outlook 解锁（与当前本机一致）。
- **步骤截图是黑屏属正常现象**：受管应用禁止截屏，不是部署问题。

## 6. 部署代码和服务

把三个仓库放在同一个父目录下（例如 `D:\Pactera\AITesting\`）：

```powershell
git clone <CMP 仓库地址>  CN_Digital_AITesting_MCPPlaywrightCMP
git clone <API 仓库地址>  CN_Digital_AITesting_MCPPlaywright
git clone <Web 仓库地址>  CN_Digital_AITesting_MCPPlaywrightWeb
```

### 6.1 Python MCP Server（CMP 仓库，端口 8002）

```powershell
cd CN_Digital_AITesting_MCPPlaywrightCMP
uv sync
uv run playwright install chromium   # Web 项目仍需要；App 运行结束时也会调用关闭浏览器接口
```

- 从旧机器**通过安全渠道**拷贝 `.env`（不要提交到 git，不要通过公开网盘传递）。
- 按新机器路径修改其中的 Appium 相关项（变量说明见 [`appium-setup.md`](./appium-setup.md) 第 4 节）：
  `APPIUM_SERVER_URL`（同机部署保持 `http://localhost:4723`）、`ANDROID_HOME`、`APPIUM_APPS_DIR`。
- `HARNESS_TOKEN` 必须与 Web 前端的 `VITE_HARNESS_TOKEN` 一致。

启动：

```powershell
uv run main.py
```

### 6.2 C# WebAPI（API 仓库，端口 5001）

- 从旧机器安全拷贝 `YiSha.Web\YiSha.Admin.WebApi\appsettings.json` 和 `appsettings.Development.json`。
  **数据库连接串保留在配置文件里，不要放到环境变量。**
- 按新机器修改：
  - `CmpRepoRoot`：指向新机器上的 CMP 仓库路径（harness 子进程和报告文件依赖它）；
  - `PlaywrightMcpEndpoint` / `OneFormaMcpEndpoint`：同机部署为 `http://localhost:8002/api/mcp`；
  - `WebApiBaseUrl`：按实际访问地址填写。
- 确认 VM 能连上数据库（见 3.2 节出站白名单）。

启动方式与当前本机一致（`dotnet run` 运行 `YiSha.Admin.WebApi` 项目，监听 5001）。

### 6.3 Web 前端（Web 仓库，端口 5173）

```powershell
cd CN_Digital_AITesting_MCPPlaywrightWeb
pnpm install
pnpm dev
```

`.env.development` 中需要配置：

| 变量 | 说明 |
|---|---|
| `VITE_API_BASE_URL` | C# WebAPI 地址（同机：`http://localhost:5001`） |
| `VITE_MCP_BASE_URL` | MCP 地址（同机：`http://localhost:8002`） |
| `VITE_HARNESS_TOKEN` | 必须与 MCP 的 `HARNESS_TOKEN` 一致 |
| `VITE_ENV_NAME` | 环境名称，按需填写 |

如果要让其他人从外部访问，用 `pnpm dev -- --host`，或 `pnpm build` 后用 IIS / nginx 托管。

## 7. 数据库侧检查

- **设备配置**：`TestCaseDeviceConfig` 表按 RoleId 保存设备信息（`server_url`、`udid`、`device_name`、`platform_version`）。
  同机部署、模拟器仍为 `emulator-5554` 时一般不用改；如果 Appium 地址或设备序列号变了，要同步更新。
- **共用数据库的风险**：如果新 VM 和旧机器连的是同一个数据库，**不要两边同时运行同一条用例**（运行锁和运行记录会互相干扰）。迁移完成后建议停用旧机器上的服务。

## 8. 启动顺序与开机自启

启动顺序：

1. 模拟器（`emulator -avd default_policy -gpu swiftshader_indirect`）
2. Appium（`appium`）
3. MCP（`uv run main.py`）
4. WebAPI（5001）
5. Web 前端（`pnpm dev`）

注意事项：

- 模拟器需要**交互式桌面会话**。建议配置一个专用账号自动登录，用「任务计划程序 → 登录时触发」按上面顺序启动。
- RDP 用完请**断开连接，不要注销**；注销会关掉模拟器和所有前台进程。
- 关闭睡眠和锁屏：

  ```powershell
  powercfg /change standby-timeout-ac 0
  powercfg /change monitor-timeout-ac 0
  ```

- 如果 VM 配置了 Azure「自动关机」，下次开机后需要重新登录桌面会话，服务才会被拉起。

## 9. 部署验证清单

| 检查项 | 方法 | 期望结果 |
|---|---|---|
| 硬件加速 | `emulator -accel-check` | WHPX is installed and usable |
| 设备连接 | `adb devices` | `emulator-5554  device` |
| Appium | `GET http://127.0.0.1:4723/status` | `ready: true` |
| Driver | `appium driver list --installed` | `uiautomator2@8.7.0` |
| MCP | 查看 `logs\mcp-<日期>.log` | 无启动错误 |
| WebAPI | 查看 `bin\Debug\net8.0\logs\<日期>.log` | 无启动错误，能连上数据库 |
| 前端 | 浏览器打开 `http://localhost:5173` | 能登录、能看到项目 appiumtest |
| 端到端 | 解锁 Outlook PIN 后，对用例 1029039885203283968 点 Run Standard | API 日志出现 `skipping browser login`，12 步 `AppiumVerdict ... passed`，结果 Success |

## 10. 常见问题

- **模拟器启动报没有硬件加速 / 极慢**：VM 规格或安全类型不支持嵌套虚拟化，或没启用 `HypervisorPlatform`。见 3.1 和 4.1 节。
- **模拟器窗口黑屏或卡顿**：确认使用 `-gpu swiftshader_indirect`；适当增大 VM 规格。
- **用例第 2 步左右失败、截图停在 PIN 界面**：Intune PIN 锁又出现了，手动解锁后重跑。
- **首次 Run Standard 前面多等 1～3 分钟**：用例被判定为过期时，会先重新跑 harness 标准化（调用 LLM），属正常；步骤未修改时不应再出现。
- **API 报找不到 CMP 仓库或 harness 失败**：检查 `appsettings` 中 `CmpRepoRoot` 是否指向新路径。
