# 手机（Android / Appium）测试部署到本地机器

> Date: 2026-10-26 | Status: Draft | Audience: 环境部署 / 移动端测试执行者
>
> 适用范围：在一台本地 Windows 电脑（台式机 / 笔记本）上，搭建与当前开发机一致的 Android 手机测试环境（Outlook + Intune，用例如 TestId 743401）。

## 1. 整体架构

全部组件放在同一台机器上，组件之间都走 `localhost`：

```
Android 模拟器 × 3（每个 Intune 策略一台，固定序列号 emulator-5554 / 5556 / 5558）
      ↑ adb
Appium Server (4723, uiautomator2 driver)
      ↑ HTTP
Python MCP Server (8002, CMP 仓库, uv run main.py)
      ↑ HTTP /api/mcp
C# WebAPI (5001, YiSha.Admin.WebApi, .NET 8)
      ↑ HTTP
Web 前端 (5173, Vite, pnpm dev)

外部依赖：SQL Server 数据库（不在本机）、LLM 服务（harness 标准化用）、
          Google Play、Microsoft Entra / Intune 服务
```

## 2. 当前开发机的基线版本（照此安装，减少差异）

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
| AVD | 三台，按 Intune 策略区分：`default_policy`（`emulator-5554`）、`least_restrictive_policy`（`emulator-5556`）、`most_restrictive_policy`（`emulator-5558`）；设备型号 `sdk_gphone16k_x86_64` |
| 设备上的被测应用 | Outlook（`com.microsoft.office.outlook`）、Intune 公司门户（`com.microsoft.windowsintune.companyportal`） |

## 3. 机器要求

### 3.1 硬件

| 项目 | 最低 | 推荐 |
|---|---|---|
| CPU | 4 核，支持硬件虚拟化（Intel VT-x 或 AMD-V） | 8 核以上 |
| 内存 | 16 GB | 32 GB（模拟器 + Appium + 三个服务同时运行） |
| 磁盘 | 100 GB 可用空间，SSD | 256 GB 以上 SSD（SDK、系统镜像、AVD、代码、日志和录屏） |
| 显卡 | 集成显卡即可 | 有独立显卡时模拟器更流畅（见 5.4 节 `-gpu host`） |

### 3.2 操作系统

- Windows 11 或 Windows 10（64 位），专业版 / 企业版 / 家庭版均可。
- 家庭版没有 Hyper-V，但有「Windows 虚拟机监控程序平台（HypervisorPlatform）」，模拟器加速只需要它，见 5.1 节。

### 3.3 BIOS 中开启虚拟化

模拟器必须有硬件加速，否则起不来或慢到不可用。先确认 CPU 虚拟化已开启：

- 任务管理器 → 性能 → CPU，右下角「虚拟化：已启用」；或
- PowerShell 运行 `systeminfo`，查看「Hyper-V 要求」一节（已启用 Hyper-V 时会显示「已检测到虚拟机监控程序」）。

如果显示「已禁用」，需要重启进入 BIOS / UEFI，开启 **Intel Virtualization Technology（VT-x）** 或 **SVM Mode（AMD-V）**。公司电脑如果 BIOS 有密码，需要找 IT 协助。

### 3.4 网络

- 需要能访问：
  - SQL Server 数据库所在主机和端口（通常要在公司内网或 VPN 内；如果数据库有 IP 白名单，要把本机出口 IP 加进去）；
  - LLM 服务地址（MCP / harness 使用）；
  - Google Play、Microsoft Entra / Intune / Outlook 相关服务（模拟器里的应用登录和策略下发）；
  - npm、PyPI、NuGet、Android SDK 下载源（安装阶段）。
- 如果公司网络需要代理，安装阶段要分别给 npm、uv、dotnet、Android SDK Manager 配置代理；模拟器里的应用走代理时，可在模拟器「扩展控制 → 设置 → 代理」中配置。
- 各服务只在本机使用时，**不需要**在 Windows 防火墙开放任何入站端口。如果要让同事从局域网访问前端，只开放 5173，并限制在公司网络（域网络配置文件）内；4723 / 8002 / 5001 不要对外开放。

## 4. 准备工作：与开发机共用数据库的注意事项

- 本地机器和现有开发机一般连同一个数据库。**不要两台机器同时运行同一条用例**，运行锁和运行记录会互相干扰。
- 每台机器都有自己的模拟器，数据库里的设备配置（第 8 节）按 RoleId 共享。只要各台机器都按 5.4 节用固定端口启动，三个角色的序列号在每台机器上都一样，可以共用同一份配置。

## 5. 安装软件

以下命令用**管理员 PowerShell** 执行。

### 5.1 启用虚拟化功能（之后重启）

Windows 11 / 10 专业版、企业版：

```powershell
Enable-WindowsOptionalFeature -Online -FeatureName Microsoft-Hyper-V-All -All
Enable-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform -All
Restart-Computer
```

Windows 11 / 10 家庭版（没有 Hyper-V，只启用 HypervisorPlatform 即可）：

```powershell
Enable-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform -All
Restart-Computer
```

装完 Android SDK 后验证（必须看到 `WHPX ... is installed and usable`）：

```powershell
& "$env:ANDROID_HOME\emulator\emulator.exe" -accel-check
```

> 已经在用 WSL2 或 Docker Desktop 的机器，WHPX 可以和它们共存，不需要额外处理。

### 5.2 基础工具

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

### 5.3 Android SDK

用 Android Studio 的 SDK Manager，或 `sdkmanager` 安装：

```powershell
sdkmanager "platform-tools" "emulator" "system-images;android-37.2;google_apis_playstore_ps16k;x86_64"
```

> 包名以 `sdkmanager --list` 显示的实际名称为准。必须选 **带 Google Play（playstore）** 的镜像，否则无法从商店安装 Outlook 和公司门户。
> 如果本机是 ARM 架构（例如 Snapdragon 笔记本），要改用 `arm64-v8a` 镜像。

设置用户环境变量（这些只是路径，不含任何密码）：

```powershell
$sdk = "$env:LOCALAPPDATA\Android\Sdk"
[Environment]::SetEnvironmentVariable("ANDROID_HOME", $sdk, "User")
[Environment]::SetEnvironmentVariable("ANDROID_SDK_ROOT", $sdk, "User")
[Environment]::SetEnvironmentVariable("JAVA_HOME", "<JDK 17 安装目录>", "User")
# PATH 追加：$sdk\platform-tools、$sdk\emulator
```

设置完需要重新打开 PowerShell 才能生效。

### 5.4 创建并启动模拟器

每个 Intune 策略对应一台模拟器（AVD），名称与用例的角色（RoleId）一致：

```powershell
$img = "system-images;android-37.2;google_apis_playstore_ps16k;x86_64"
avdmanager create avd -n default_policy           -k $img -d pixel_9_pro_xl
avdmanager create avd -n least_restrictive_policy -k $img -d pixel_9_pro_xl
avdmanager create avd -n most_restrictive_policy  -k $img -d pixel_9_pro_xl
```

**必须用固定端口启动**，不要从 Android Studio 的 Device Manager 里点启动：

```powershell
Start-Process emulator -ArgumentList "-avd default_policy -port 5554"
Start-Process emulator -ArgumentList "-avd least_restrictive_policy -port 5556"
Start-Process emulator -ArgumentList "-avd most_restrictive_policy -port 5558"
```

启动后核对序列号和模拟器的对应关系：

```powershell
adb devices | Select-String 'emulator-\d+' | ForEach-Object { $s = $_.Matches[0].Value; "$s -> " + (adb -s $s emu avd name | Select-Object -First 1) }
# 期望输出：
# emulator-5554 -> default_policy
# emulator-5556 -> least_restrictive_policy
# emulator-5558 -> most_restrictive_policy
```

为什么必须固定端口：

- 模拟器的序列号（`emulator-xxxx`）不是绑定在模拟器上的，而是按**启动先后**分配：先启动的是 5554，第二台是 5556，第三台是 5558。启动顺序一变，序列号就跟着变。
- 第 8 节的设备配置按序列号把用例派到设备上。序列号一变，用例就会跑到别的策略的模拟器上，测试结论会完全错（例如在 most_restrictive 设备上测 least_restrictive 的用例）。
- 用 `-port` 指定后序列号固定为 `emulator-<端口>`。端口必须是 5554～5682 之间的偶数；端口被占用时模拟器会直接报错，不会悄悄换成别的序列号。

其他说明：

- 三台同时运行内存占用较大（每台约 2～4 GB）。只跑某一个角色的用例时，可以只启动对应那一台，序列号不受影响。
- 需要显卡加速时在参数里加 `-gpu host`；如果模拟器窗口黑屏、闪退或画面异常，改用 `-gpu swiftshader_indirect`（软件渲染）。
- 设备定义名（`-d`）用 `avdmanager list device` 里有的即可，不影响测试。

### 5.5 Appium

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
> **Appium 窗口在测试期间不要关闭。** 关掉后，用例会在第 1 步失败，报错 `All connection attempts failed`。

## 6. 准备模拟器里的被测环境（手工）

这部分没法脚本化，需要人在模拟器上操作。**三台模拟器都要分别做一遍**，Outlook 登录各自策略对应的测试账号：

1. **关闭剪贴板共享**：模拟器侧边栏「…」（Extended controls）→ Settings → 关闭「Enable clipboard sharing」。
2. 登录一个 Google 账号，从 Play 商店安装 **Intune 公司门户** 和 **Outlook**。
3. 在 Outlook 里登录测试账号：该策略对应的账号（例如 `default_policy@...`），以及用例用到的 `unmanaged@...` 存储账号。等待 Intune 应用保护策略下发。
4. 按策略提示设置 Intune PIN。
5. 准备测试数据：收件箱第一封邮件主题为 `Subject, mobile test`，并带有附件 `test.pdf`。
6. 确认 Outlook 底部没有「Please sign in to ...」提示条；有的话点 Sign in 重新登录对应账号。
7. 运行前把 Outlook 切回用例预设的起始账号（例如 default_policy）。

注意：

- **为什么要关闭剪贴板共享**：开启时，电脑上复制或输入的内容会同步到模拟器的剪贴板。复制粘贴类用例（如 `CutCopyPaste:*`）在「复制」和「粘贴」两步之间，如果电脑上恰好复制了别的东西，粘贴出来的就是错的内容，检查步骤会莫名失败。
- **新模拟器对 Intune 来说是一台新设备**，不建议把其他机器的 AVD 目录直接拷过来复用，设备标识和注册状态可能冲突。
- **PIN 锁会在应用闲置一段时间后重新出现**：每次运行前需要手动打开 Outlook 解锁。
- **步骤截图是黑屏属正常现象**：受管应用禁止截屏，不是部署问题。

## 7. 部署代码和服务

把三个仓库放在同一个父目录下（例如 `D:\Pactera\AITesting\`）：

```powershell
git clone <CMP 仓库地址>  CN_Digital_AITesting_MCPPlaywrightCMP
git clone <API 仓库地址>  CN_Digital_AITesting_MCPPlaywright
git clone <Web 仓库地址>  CN_Digital_AITesting_MCPPlaywrightWeb
```

### 7.1 Python MCP Server（CMP 仓库，端口 8002）

```powershell
cd CN_Digital_AITesting_MCPPlaywrightCMP
uv sync
uv run playwright install chromium   # Web 项目仍需要；App 运行结束时也会调用关闭浏览器接口
```

- 从现有开发机**通过安全渠道**拷贝 `.env`（不要提交到 git，不要通过公开网盘、聊天工具传递）。
- 按本机路径修改其中的 Appium 相关项  
`APPIUM_SERVER_URL`（同机部署保持 `http://localhost:4723`）、`ANDROID_HOME`、`APPIUM_APPS_DIR`。

启动：

```powershell
uv run main.py
```

### 7.2 C# WebAPI（API 仓库，端口 5001）

- 从现有开发机安全拷贝 `YiSha.Web\YiSha.Admin.WebApi\appsettings.json` 和 `appsettings.Development.json`。
**数据库连接串保留在配置文件里，不要放到环境变量。**
- 按本机修改：
  - `CmpRepoRoot`：指向本机 CMP 仓库路径（harness 子进程和报告文件依赖它）；
  - `PlaywrightMcpEndpoint` / `OneFormaMcpEndpoint`：同机部署为 `http://localhost:8002/api/mcp`；
  - `WebApiBaseUrl`：按实际访问地址填写。
- 确认本机能连上数据库（见 3.4 节）。

启动方式与开发机一致（`dotnet run` 运行 `YiSha.Admin.WebApi` 项目，监听 5001）。

> 用 Visual Studio 打开解决方案调试时，要先停掉命令行启动的 API，否则编译时会因为 DLL 被占用而失败。

### 7.3 Web 前端（Web 仓库，端口 5173）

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

## 8. 数据库侧检查

- **设备配置**：`TestCaseDeviceConfig` 表按 RoleId 保存设备信息，在前端「设备配置」页面（`/device-config`）维护。三个角色各一条，按 5.4 节的固定端口填写，配好后不需要再改：

  | RoleId | Appium Server | Device Udid | Device Name | Default App Package | Extra Capabilities |
  |---|---|---|---|---|---|
  | default_policy | `http://127.0.0.1:4723` | `emulator-5554` | default_policy | `com.microsoft.office.outlook` | `{"appActivity": "com.microsoft.office.outlook.MainActivity"}` |
  | least_restrictive_policy | `http://127.0.0.1:4723` | `emulator-5556` | least_restrictive_policy | `com.microsoft.office.outlook` | 同上 |
  | most_restrictive_policy | `http://127.0.0.1:4723` | `emulator-5558` | most_restrictive_policy | `com.microsoft.office.outlook` | 同上 |

  某个角色没有配置时，系统不会启动 Outlook（第 1 步被跳过），Appium 也可能随便挑一台设备，所以每个用到的角色都要配。
- **共用数据库**：见第 4 节，不要和其他机器同时运行同一条用例。

## 9. 启动顺序与日常使用

启动顺序：

1. 模拟器：按 5.4 节的固定端口命令启动需要的模拟器，并用核对命令确认序列号
2. Appium（`appium`）
3. MCP（`uv run main.py`）
4. WebAPI（5001）
5. Web 前端（`pnpm dev`）

每次运行用例前：

1. 确认 Appium 窗口还开着（`http://127.0.0.1:4723/status` 返回 `ready: true`）。
2. 在模拟器上打开 Outlook，解锁 Intune PIN，切到用例预设的起始账号。
3. 在前端点 Run Standard。

注意事项：

- 测试期间不要让电脑进入睡眠。Windows 锁屏不影响模拟器运行，但睡眠会中断所有服务。

## 10. 部署验证清单

| 检查项 | 方法 | 期望结果 |
|---|---|---|
| 硬件加速 | `emulator -accel-check` | WHPX is installed and usable |
| 设备连接 | 5.4 节的核对命令 | `emulator-5554 -> default_policy`、`emulator-5556 -> least_restrictive_policy`、`emulator-5558 -> most_restrictive_policy` |
| 设备配置 | 前端 `/device-config` 页面 | 三个角色的 Device Udid 与上一行一致（见第 8 节） |
| 剪贴板共享 | 每台模拟器的 Extended controls → Settings | 「Enable clipboard sharing」已关闭 |
| Appium | `GET http://127.0.0.1:4723/status` | `ready: true` |
| Driver | `appium driver list --installed` | `uiautomator2@8.7.0` |
| MCP | 查看 `logs\mcp-<日期>.log` | 无启动错误 |
| WebAPI | 查看 `bin\Debug\net8.0\logs\<日期>.log` | 无启动错误，能连上数据库 |
| 前端 | 浏览器打开 `http://localhost:5173` | 能登录、能看到项目 appiumtest |
| 端到端 | 解锁 Outlook PIN 后，对用例 1029039885203283968 点 Run Standard | API 日志出现 `skipping browser login`，12 步 `AppiumVerdict ... passed`，结果 Success |

## 11. 常见问题

- **模拟器启动报没有硬件加速 / 极慢**：BIOS 没开虚拟化，或没启用 `HypervisorPlatform`。见 3.3 和 5.1 节。
- **模拟器窗口黑屏、闪退或画面异常**：把 `-gpu host` 改成 `-gpu swiftshader_indirect`；更新显卡驱动。
- **用例第 1 步失败，报** `All connection attempts failed`：Appium 没有启动或窗口被关掉了，重新运行 `appium`。
- **用例第 2 步左右失败、截图停在 PIN 界面**：Intune PIN 锁又出现了，手动解锁后重跑。
- **切换账号的步骤通过了，但后续检查找不到账号邮箱**：账号可能需要重新登录（底部有「Please sign in」提示条），见第 6 节第 6 条。
- **首次 Run Standard 前面多等 1～3 分钟**：用例被判定为过期时，会先重新跑 harness 标准化（调用 LLM），属正常；步骤未修改时不应再出现。
- **API 报找不到 CMP 仓库或 harness 失败**：检查 `appsettings` 中 `CmpRepoRoot` 是否指向本机路径。
- **用例跑到了别的策略的模拟器上 / 测试结论和策略不符**：模拟器没有按固定端口启动，序列号和设备配置对不上。用 5.4 节的核对命令检查，不对的话关掉模拟器、按固定端口命令重新启动。
- **复制粘贴类用例粘贴出来的内容不对**（例如出现电脑上刚输入或复制的文字）：模拟器的剪贴板共享没有关闭，见第 6 节第 1 条。
- `adb devices` **看不到设备**：模拟器还没启动完成，或者有其他 adb 版本冲突（例如手机助手类软件自带的 adb），关掉这些软件后运行 `adb kill-server; adb start-server`。
