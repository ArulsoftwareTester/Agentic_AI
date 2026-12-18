# Deploying Mobile (Android / Appium) Testing to a Local Machine

> Date: 2026-10-26 | Status: Draft | Audience: Environment setup / mobile test engineers
>
> Scope: set up, on a local Windows computer (desktop or laptop), an Android mobile testing environment identical to the current development machine (Outlook + Intune, e.g. TestId 743401).

## 1. Architecture

All components run on the same machine and talk to each other over `localhost`:

```
Android Emulators × 3 (one per Intune policy, fixed serials emulator-5554 / 5556 / 5558)
      ↑ adb
Appium Server (4723, uiautomator2 driver)
      ↑ HTTP
Python MCP Server (8002, CMP repo, uv run main.py)
      ↑ HTTP /api/mcp
C# WebAPI (5001, YiSha.Admin.WebApi, .NET 8)
      ↑ HTTP
Web Frontend (5173, Vite, pnpm dev)

External dependencies: SQL Server database (not on this machine), LLM service (used by harness standardization),
                       Google Play, Microsoft Entra / Intune services
```

## 2. Baseline Versions on the Current Development Machine (install these to minimize differences)

| Component | Current version / configuration |
|---|---|
| Operating system | Windows build 10.0.26100 |
| Node.js | 22.19.0 |
| pnpm | 10.15.1 (pinned by `packageManager` in the Web repo) |
| Appium | 3.8.0 (installed globally via npm) |
| UiAutomator2 driver | 8.7.0 |
| JDK | 17.0.14 (`JAVA_HOME=C:\Program Files\Java\jdk-17`) |
| Python | >= 3.13 (required by `pyproject.toml`), managed with uv (currently 0.6.17) |
| .NET SDK | 8.x (WebAPI target framework net8.0) |
| Emulator acceleration | WHPX (Windows Hypervisor Platform) |
| System image | `android-37.2` / `google_apis_playstore_ps16k` / `x86_64` (Android API 37, with Google Play) |
| AVD | Three, one per Intune policy: `default_policy` (`emulator-5554`), `least_restrictive_policy` (`emulator-5556`), `most_restrictive_policy` (`emulator-5558`); device model `sdk_gphone16k_x86_64` |
| Apps under test on the device | Outlook (`com.microsoft.office.outlook`), Intune Company Portal (`com.microsoft.windowsintune.companyportal`) |

## 3. Machine Requirements

### 3.1 Hardware

| Item | Minimum | Recommended |
|---|---|---|
| CPU | 4 cores with hardware virtualization (Intel VT-x or AMD-V) | 8 cores or more |
| Memory | 16 GB | 32 GB (emulator + Appium + three services running at the same time) |
| Disk | 100 GB free, SSD | 256 GB or more, SSD (SDK, system images, AVD, code, logs and recordings) |
| Graphics | Integrated graphics is fine | A discrete GPU makes the emulator smoother (see `-gpu host` in 5.4) |

### 3.2 Operating System

- Windows 11 or Windows 10 (64-bit); Pro, Enterprise and Home editions all work.
- Home edition has no Hyper-V, but it does have "Windows Hypervisor Platform (HypervisorPlatform)", which is all the emulator needs for acceleration. See 5.1.

### 3.3 Enable Virtualization in BIOS

The emulator requires hardware acceleration; without it, it either won't start or is too slow to use. First confirm CPU virtualization is enabled:

- Task Manager → Performance → CPU, bottom right shows "Virtualization: Enabled"; or
- Run `systeminfo` in PowerShell and check the "Hyper-V Requirements" section (when Hyper-V is already enabled it shows "A hypervisor has been detected").

If it shows "Disabled", reboot into BIOS / UEFI and enable **Intel Virtualization Technology (VT-x)** or **SVM Mode (AMD-V)**. If a company computer has a BIOS password, ask IT for help.

### 3.4 Network

- The machine must be able to reach:
  - The host and port of the SQL Server database (usually requires the corporate network or VPN; if the database has an IP allowlist, add this machine's outbound IP);
  - The LLM service endpoint (used by MCP / harness);
  - Google Play and Microsoft Entra / Intune / Outlook services (app sign-in and policy delivery inside the emulator);
  - npm, PyPI, NuGet and Android SDK download sources (during installation).
- If the corporate network requires a proxy, configure it separately for npm, uv, dotnet and the Android SDK Manager during installation. For apps inside the emulator, configure the proxy under the emulator's "Extended controls → Settings → Proxy".
- When the services are only used on this machine, you do **not** need to open any inbound ports in Windows Firewall. If colleagues need to reach the frontend over the LAN, open only 5173 and restrict it to the corporate network (Domain network profile); never expose 4723 / 8002 / 5001.

## 4. Before You Start: Sharing the Database with the Development Machine

- The local machine and the existing development machine usually connect to the same database. **Do not run the same test case on two machines at the same time**; run locks and run records will interfere with each other.
- Each machine has its own emulators, but the device configuration in the database (section 8) is shared by RoleId. As long as every machine starts its emulators on the fixed ports in 5.4, the three roles have the same serials everywhere and can share one configuration.

## 5. Install Software

Run the following commands in an **Administrator PowerShell**.

### 5.1 Enable Virtualization Features (reboot afterwards)

Windows 11 / 10 Pro and Enterprise:

```powershell
Enable-WindowsOptionalFeature -Online -FeatureName Microsoft-Hyper-V-All -All
Enable-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform -All
Restart-Computer
```

Windows 11 / 10 Home (no Hyper-V; enabling HypervisorPlatform is enough):

```powershell
Enable-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform -All
Restart-Computer
```

After installing the Android SDK, verify (you must see `WHPX ... is installed and usable`):

```powershell
& "$env:ANDROID_HOME\emulator\emulator.exe" -accel-check
```

> On machines already using WSL2 or Docker Desktop, WHPX coexists with them; no extra steps are needed.

### 5.2 Base Tools

```powershell
winget install --id Git.Git -e
winget install --id OpenJS.NodeJS.LTS -e        # afterwards confirm node --version is 22.x; pin with --version if needed
winget install --id Microsoft.OpenJDK.17 -e
winget install --id Microsoft.DotNet.SDK.8 -e
winget install --id Python.Python.3.13 -e
winget install --id astral-sh.uv -e
winget install --id Google.AndroidStudio -e     # used to install the Android SDK / create the AVD; cmdline-tools alone also works

corepack enable
corepack prepare pnpm@10.15.1 --activate
```

### 5.3 Android SDK

Install with the SDK Manager in Android Studio, or with `sdkmanager`:

```powershell
sdkmanager "platform-tools" "emulator" "system-images;android-37.2;google_apis_playstore_ps16k;x86_64"
```

> Use the exact package names shown by `sdkmanager --list`. You must choose an image **with Google Play (playstore)**; otherwise Outlook and Company Portal cannot be installed from the store.
> If the machine is ARM-based (e.g. a Snapdragon laptop), use an `arm64-v8a` image instead.

Set user environment variables (these are paths only and contain no passwords):

```powershell
$sdk = "$env:LOCALAPPDATA\Android\Sdk"
[Environment]::SetEnvironmentVariable("ANDROID_HOME", $sdk, "User")
[Environment]::SetEnvironmentVariable("ANDROID_SDK_ROOT", $sdk, "User")
[Environment]::SetEnvironmentVariable("JAVA_HOME", "<JDK 17 install directory>", "User")
# Append to PATH: $sdk\platform-tools, $sdk\emulator
```

Reopen PowerShell for the changes to take effect.

### 5.4 Create and Start the Emulators

Create one emulator (AVD) per Intune policy, named after the test-case role (RoleId):

```powershell
$img = "system-images;android-37.2;google_apis_playstore_ps16k;x86_64"
avdmanager create avd -n default_policy           -k $img -d pixel_9_pro_xl
avdmanager create avd -n least_restrictive_policy -k $img -d pixel_9_pro_xl
avdmanager create avd -n most_restrictive_policy  -k $img -d pixel_9_pro_xl
```

**Always start them on fixed ports**; do not start them from Device Manager in Android Studio:

```powershell
Start-Process emulator -ArgumentList "-avd default_policy -port 5554"
Start-Process emulator -ArgumentList "-avd least_restrictive_policy -port 5556"
Start-Process emulator -ArgumentList "-avd most_restrictive_policy -port 5558"
```

After startup, verify the serial-to-emulator mapping:

```powershell
adb devices | Select-String 'emulator-\d+' | ForEach-Object { $s = $_.Matches[0].Value; "$s -> " + (adb -s $s emu avd name | Select-Object -First 1) }
# Expected output:
# emulator-5554 -> default_policy
# emulator-5556 -> least_restrictive_policy
# emulator-5558 -> most_restrictive_policy
```

Why fixed ports are required:

- An emulator's serial (`emulator-xxxx`) is not tied to the emulator; it is assigned by **startup order**: the first one started gets 5554, the second 5556, the third 5558. Change the startup order and the serials change with it.
- The device configuration in section 8 routes test cases to devices by serial. If the serials change, test cases run on another policy's emulator and the results are completely wrong (e.g. a least_restrictive case running on the most_restrictive device).
- With `-port`, the serial is fixed to `emulator-<port>`. The port must be an even number between 5554 and 5682; if the port is in use, the emulator fails with an error instead of silently taking a different serial.

Other notes:

- Running all three at once uses a lot of memory (about 2–4 GB each). When you only run cases for one role, you can start just that emulator; its serial is unaffected.
- Add `-gpu host` to the arguments for GPU acceleration; if the emulator window is black, crashes or renders incorrectly, use `-gpu swiftshader_indirect` (software rendering) instead.
- Any device definition (`-d`) listed by `avdmanager list device` works; it does not affect testing.

### 5.5 Appium

```powershell
npm install -g appium@3.8.0
appium driver install uiautomator2@8.7.0
appium driver doctor uiautomator2     # checks that ANDROID_HOME / JAVA_HOME / adb are ready
appium                                # listens on 4723 by default
```

Verify:

```powershell
Invoke-WebRequest -UseBasicParsing http://127.0.0.1:4723/status   # returns ready:true
```

> A 500 response from the session list endpoint `/appium/sessions` is expected (Appium 3 disables session discovery by default) and does not affect testing.
> **Do not close the Appium window while tests are running.** If it is closed, test cases fail at step 1 with `All connection attempts failed`.

## 6. Prepare the Apps Under Test in the Emulator (manual)

This part cannot be scripted; it must be done by hand in the emulator. **Do it on each of the three emulators**, signing Outlook in with the test account for that emulator's policy:

1. **Turn off clipboard sharing**: emulator sidebar "…" (Extended controls) → Settings → turn off "Enable clipboard sharing".
2. Sign in with a Google account and install **Intune Company Portal** and **Outlook** from the Play Store.
3. In Outlook, sign in with the test accounts: the account for that policy (e.g. `default_policy@...`), and the `unmanaged@...` storage account used by the test cases. Wait for the Intune app protection policy to be applied.
4. Set the Intune PIN when prompted by the policy.
5. Prepare test data: the first email in the Inbox must have the subject `Subject, mobile test` and an attachment `test.pdf`.
6. Make sure there is no "Please sign in to ..." banner at the bottom of Outlook; if there is, tap Sign in and sign in to that account again.
7. Before running, switch Outlook back to the starting account the test case expects (e.g. default_policy).

Notes:

- **Why clipboard sharing must be off**: when it is on, anything copied or typed on the host computer is synced to the emulator's clipboard. In copy/paste test cases (e.g. `CutCopyPaste:*`), if something is copied on the computer between the "copy" and "paste" steps, the wrong content gets pasted and the check step fails for no obvious reason.
- **A new emulator is a new device to Intune.** Do not copy an AVD directory from another machine; device identity and enrollment state may conflict.
- **The PIN lock reappears after the app has been idle for a while.** Open Outlook and unlock it manually before each run.
- **Black step screenshots are expected.** Managed apps block screen capture; this is not a deployment problem.

## 7. Deploy Code and Services

Put the three repositories under the same parent directory (e.g. `D:\Pactera\AITesting\`):

```powershell
git clone <CMP repo URL>  CN_Digital_AITesting_MCPPlaywrightCMP
git clone <API repo URL>  CN_Digital_AITesting_MCPPlaywright
git clone <Web repo URL>  CN_Digital_AITesting_MCPPlaywrightWeb
```

### 7.1 Python MCP Server (CMP repo, port 8002)

```powershell
cd CN_Digital_AITesting_MCPPlaywrightCMP
uv sync
uv run playwright install chromium   # still needed for Web projects; App runs also call the close-browser endpoint at the end
```

- Copy `.env` from the existing development machine **through a secure channel** (do not commit it to git; do not share it via public file-sharing or chat tools).
- Update the Appium-related entries for this machine's paths:
  `APPIUM_SERVER_URL` (keep `http://localhost:4723` for a same-machine setup), `ANDROID_HOME`, `APPIUM_APPS_DIR`.

Start:

```powershell
uv run main.py
```

### 7.2 C# WebAPI (API repo, port 5001)

- Securely copy `YiSha.Web\YiSha.Admin.WebApi\appsettings.json` and `appsettings.Development.json` from the existing development machine.
  **Keep the database connection string in the configuration files; do not put it in environment variables.**
- Update for this machine:
  - `CmpRepoRoot`: points to the CMP repo path on this machine (the harness subprocess and report files depend on it);
  - `PlaywrightMcpEndpoint` / `OneFormaMcpEndpoint`: `http://localhost:8002/api/mcp` for a same-machine setup;
  - `WebApiBaseUrl`: set to the actual access address.
- Confirm this machine can connect to the database (see 3.4).

Start it the same way as on the development machine (`dotnet run` the `YiSha.Admin.WebApi` project, listening on 5001).

> When debugging the solution in Visual Studio, stop the API started from the command line first; otherwise the build fails because the DLLs are locked.

### 7.3 Web Frontend (Web repo, port 5173)

```powershell
cd CN_Digital_AITesting_MCPPlaywrightWeb
pnpm install
pnpm dev
```

Configure the following in `.env.development`:

| Variable | Description |
|---|---|
| `VITE_API_BASE_URL` | C# WebAPI address (same machine: `http://localhost:5001`) |
| `VITE_MCP_BASE_URL` | MCP address (same machine: `http://localhost:8002`) |
| `VITE_HARNESS_TOKEN` | Must match `HARNESS_TOKEN` on the MCP server |
| `VITE_ENV_NAME` | Environment name, set as needed |

## 8. Database Checks

- **Device configuration**: the `TestCaseDeviceConfig` table stores device information per RoleId and is maintained on the frontend "Device Config" page (`/device-config`). Create one entry per role using the fixed ports from 5.4; once set, it never needs to change:

  | RoleId | Appium Server | Device Udid | Device Name | Default App Package | Extra Capabilities |
  |---|---|---|---|---|---|
  | default_policy | `http://127.0.0.1:4723` | `emulator-5554` | default_policy | `com.microsoft.office.outlook` | `{"appActivity": "com.microsoft.office.outlook.MainActivity"}` |
  | least_restrictive_policy | `http://127.0.0.1:4723` | `emulator-5556` | least_restrictive_policy | `com.microsoft.office.outlook` | Same as above |
  | most_restrictive_policy | `http://127.0.0.1:4723` | `emulator-5558` | most_restrictive_policy | `com.microsoft.office.outlook` | Same as above |

  If a role has no entry, the system does not launch Outlook (step 1 is skipped) and Appium may pick any device, so every role in use must be configured.
- **Shared database**: see section 4; do not run the same test case on another machine at the same time.

## 9. Startup Order and Daily Use

Startup order:

1. Emulators: start the ones you need with the fixed-port commands in 5.4, and confirm the serials with the verification command
2. Appium (`appium`)
3. MCP (`uv run main.py`)
4. WebAPI (5001)
5. Web frontend (`pnpm dev`)

Before each test run:

1. Confirm the Appium window is still open (`http://127.0.0.1:4723/status` returns `ready: true`).
2. Open Outlook in the emulator, unlock the Intune PIN, and switch to the starting account the test case expects.
3. Click Run Standard in the frontend.

Notes:

- Do not let the computer go to sleep during testing. Locking Windows does not affect the emulator, but sleep interrupts all services.

## 10. Deployment Verification Checklist

| Check | Method | Expected result |
|---|---|---|
| Hardware acceleration | `emulator -accel-check` | WHPX is installed and usable |
| Device connection | Verification command in 5.4 | `emulator-5554 -> default_policy`, `emulator-5556 -> least_restrictive_policy`, `emulator-5558 -> most_restrictive_policy` |
| Device configuration | Frontend `/device-config` page | Device Udid for the three roles matches the row above (see section 8) |
| Clipboard sharing | Extended controls → Settings on each emulator | "Enable clipboard sharing" is off |
| Appium | `GET http://127.0.0.1:4723/status` | `ready: true` |
| Driver | `appium driver list --installed` | `uiautomator2@8.7.0` |
| MCP | Check `logs\mcp-<date>.log` | No startup errors |
| WebAPI | Check `bin\Debug\net8.0\logs\<date>.log` | No startup errors; database reachable |
| Frontend | Open `http://localhost:5173` in a browser | Can sign in and see project appiumtest |
| End to end | After unlocking the Outlook PIN, click Run Standard on test case 1029039885203283968 | API log shows `skipping browser login`, 12 steps `AppiumVerdict ... passed`, result Success |

## 11. Troubleshooting

- **Emulator reports no hardware acceleration / is extremely slow**: virtualization is disabled in BIOS, or `HypervisorPlatform` is not enabled. See 3.3 and 5.1.
- **Emulator window is black, crashes or renders incorrectly**: change `-gpu host` to `-gpu swiftshader_indirect`; update the graphics driver.
- **Test case fails at step 1 with** `All connection attempts failed`: Appium is not running or its window was closed; run `appium` again.
- **Test case fails around step 2 and the screenshot shows the PIN screen**: the Intune PIN lock reappeared; unlock it manually and rerun.
- **The account-switch step passes, but a later check cannot find the account email**: the account may need to sign in again (there is a "Please sign in" banner at the bottom). See step 6 in section 6.
- **The first Run Standard waits an extra 1–3 minutes**: when a test case is judged stale, harness standardization (which calls the LLM) runs first. This is expected and should not recur if the steps are unchanged.
- **API reports it cannot find the CMP repo, or harness fails**: check that `CmpRepoRoot` in `appsettings` points to the path on this machine.
- **A test case ran on another policy's emulator / results do not match the policy**: the emulators were not started on fixed ports, so the serials no longer match the device configuration. Check with the verification command in 5.4; if they are wrong, close the emulators and restart them with the fixed-port commands.
- **A copy/paste test case pastes the wrong content** (e.g. text just typed or copied on the computer): clipboard sharing is still on for that emulator. See step 1 in section 6.
- `adb devices` **shows no devices**: the emulator has not finished booting, or another adb version conflicts (e.g. one bundled with phone-assistant software). Close that software and run `adb kill-server; adb start-server`.
