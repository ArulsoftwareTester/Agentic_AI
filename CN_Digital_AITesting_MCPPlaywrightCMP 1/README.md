# MCPPlaywrightCMP

基于 Playwright 的 AI 测试自动化 MCP 服务。

## 环境要求

- Python >= 3.13
- uv (推荐包管理器)

## 快速开始

### 1. 安装 uv

```powershell
iwr https://astral.sh/uv/install.ps1 | iex
```

### 2. 创建虚拟环境

```powershell
uv venv .venv
```

### 3. 激活环境

```powershell
.venv\Scripts\activate
```

### 4. 安装依赖

```powershell
uv pip install -e .
```

### 5. 安装 Playwright 浏览器驱动

```powershell
playwright install
```

### 6. 运行项目

```powershell
uv run main.py
```

## Mobile agent execution

With the full-case Copilot SDK route enabled, the SDK session owns the repeated model/tool loop across the entire handed-off case:

`full case + history + fresh UI -> Copilot chooses an allowlisted MCP tool -> MCP handler executes once -> fresh result returns to the same Copilot session -> continue until each step has an outcome`

The Python host supplies the configured MCP tools, binds them to the active device/Appium session, returns observations, captures progress, and serializes the agent's per-step outcomes. It does not run a second model loop or choose the next UI action. After handoff, the C# runner displays progress and reconciles returned outcomes by the original case step number; it does not execute another UI action or replay the case.

For mixed Android and Intune portal cases, keep Mobile/Appium and Playwright/Computer MCP tools in the same SDK session. The agent routes each action from the currently active authored step and live UI, while the host enforces the configured tool allowlist and session binding.

### Intune admin sign-in credentials

The host Intune admin step uses `INTUNE_ADMIN_USERNAME` and
`INTUNE_ADMIN_PASSWORD` when either is set. If neither is set, it uses the
existing `APPIUM_TEST_USERNAME` and `APPIUM_TEST_PASSWORD` pair. Configure the
optional local `.env` overrides when the admin identity differs:

```dotenv
INTUNE_ADMIN_USERNAME=<authorized Intune admin UPN>
INTUNE_ADMIN_PASSWORD=<secret>
```

Do not commit `.env` or print these values in logs. Do not set only one override
unless the other is intentionally left unavailable; the agent will not mix an
override with the Android test account. The Copilot agent receives the Intune
account only for a host admin-center step; if the browser shows a different
saved account, it must choose **Use another account** rather than continue as
that identity. MFA and other user-required prompts remain manual. Environment
changes are read when the MCP process starts, so an already-running process
keeps its existing environment until restarted.

### Copilot SDK synthetic pilot

The optional Node.js pilot at `tools/copilot-synthetic` uses the signed-in
Copilot account and a fictional, in-memory screen sequence. It offers simulated
browser, Appium and Mobile MCP actions; it does not connect to real tools or a
device, and does not replace or fall back from the existing agent. Its prompt
and screens are fixed synthetic data with no test credentials or screenshots.
Before sending the prompt, it checks that only its five synthetic tools are
available and aborts if the runtime reports a different tool set.

Run `npm install` once in `tools/copilot-synthetic`, then `npm test` for local
unit tests or `npm start` for the account-backed synthetic pilot. The live
pilot can consume Copilot quota. Set `COPILOT_SYNTHETIC_MODEL` to an available
account model to override `auto`; model access and availability depend on the
account. A passing pilot does not establish real-device integration.

### Restricted Copilot work-profile steps

The optional Copilot SDK route supports only `Tap Get started` / `Click Get
started` and `Tap Next` / `Click Next` (the equivalent `the ... button` forms
are also accepted). An expectation, if supplied, must respectively be exactly
`Set up your work profile` or `Let's separate your work apps`. Other steps
pause; this is not a general replacement for the existing mobile agent.

The route uses the signed-in Copilot account and the Node dependency installed
for the synthetic pilot above. Before starting the MCP service, set
`APPIUM_AGENT_BACKEND=copilot`, `COPILOT_WORK_PROFILE_ORIGIN` to the trusted
HTTPS browser origin, and `COPILOT_WORK_PROFILE_SETUP_PACKAGE` and
`COPILOT_WORK_PROFILE_CONSENT_PACKAGE` to the trusted Android package names.
These settings are local; no automatic service restart is performed.
`COPILOT_WORK_PROFILE_MODEL` optionally selects an account-available model.

Only fixed, allowlisted screen states and tool statuses reach Copilot. Raw UI,
screenshots, test instructions, URLs, package names, and credentials remain
local. The local harness checks the current trusted origin, package, heading
and unique target before acting, and verifies the next screen. Browser actions
use CDP; native actions use Appium MCP, with a guarded Mobile MCP retry for an
unchanged screen. Errors and unsupported steps pause without automatically
switching agents. Inspect the device before retrying an interrupted action.
The Copilot route does not capture or upload step screenshots or failure UI
artifacts.
The existing agent remains separately selectable by unsetting
`APPIUM_AGENT_BACKEND` (or setting it to `existing`); its current prompts can
contain credentials and screen data and do not have these Copilot safeguards.

### Privacy-filtered generic Copilot steps

`APPIUM_AGENT_BACKEND=copilot_generic` selects a separate, opt-in starter route
that does not hardcode a particular UI flow. It currently accepts only:

- `Click "label"` or `Tap "label"` with an exact quoted expected text, such as
  `"Ready"`, in `expectation`.
- Up to eight ordered clicks, for example `Click "First" then tap "Second"`,
  with a quoted final expectation. Each next target must appear after the
  previous click before the next action is permitted.
- `Navigate Microsoft Edge to https://example.test/path` or
  `Open https://example.test/path in Edge`. Only HTTPS URLs without query
  strings, fragments, credentials, or nonstandard ports are accepted.
  The requested origin and Edge package `com.microsoft.emmx` must be trusted.
  The resulting browser URL must match exactly, unless a quoted `expectation`
  is supplied and appears in a changed, trusted browser page after navigation.
- `Verify "text" is visible`, `Verify "text" appears`,
  `Verify "text" is not visible`, or `Verify "text" does not appear`.

The route matches labels and expected text locally; Copilot receives only fixed
action and status codes. Configure comma-separated trusted HTTPS origins in
`COPILOT_ALLOWED_WEB_ORIGINS`, Android packages in
`COPILOT_ALLOWED_NATIVE_PACKAGES`, and numeric Android profile IDs in
`COPILOT_ALLOWED_ANDROID_USERS` before starting the service. Missing or
untrusted context, ambiguous targets, truncated absence evidence, unsupported
steps, and unverified outcomes halt. Native clicks require a unique current
resource ID or accessibility ID, and browser clicks recheck the current
origin, package, profile, role and label. Mobile MCP can instead perform an
initial native click using fresh, screen-bounded node coordinates; it is not
used to retry an uncertain action. There is no automatic transport
fallback or screenshot upload in this route.

This starter does **not** load the external `.github` harness, interpret
arbitrary compound steps, type, scroll, handle authentication, or run the full
enrollment case. It follows the harness's fresh-target and stop-on-ambiguity
principles; those limitations must be resolved before claiming a complete
Copilot-style agent or live enrollment result. The SDK and tool routing can be
tested with fictional UI without operating a device.

### Full Copilot SDK mobile loop

Set `APPIUM_AGENT_BACKEND=copilot_full` before starting the Python MCP service.
The full mobile loop uses the signed-in GitHub Copilot account for inference.
The optional COPILOT_FULL_MODEL selects one of that account's available models;
when unset, the SDK's Copilot account default is used. A configured model is
validated against the signed-in account before device actions begin. This route uses the existing Mobile/Appium MCP harness and
its device lock, current browser/native observations, screenshots when vision
is enabled, validated tool calls, action receipts, and current-UI completion
checks. It sends the full ordered case, the current step, expected results,
relevant completed-step history, and refreshed UI to one Copilot SDK session
for the entire Android case. Copilot proposes one tool call at a time; the
harness executes it and refreshes the UI before Copilot decides again. Copilot
advances only after verifying the active step and returns per-step pass/fail/
blocked outcomes. The runner persists those outcomes and does not launch its
own per-step execution loop. The case deadline and `APPIUM_LLM_RECOVERY_STEPS`
bound the loop. A completed MCP call alone does not pass a step. The route uses
the signed-in Copilot account and sends current
UI, screenshots, case context, and supplied test credentials to that account
when relevant, so configure it only for tests whose data may be shared there.
Long enrollment steps may need more than the default 20 turns; this local
setup uses `APPIUM_LLM_RECOVERY_STEPS=60`.
The .NET orchestrator bounds the full Android case with
`CASE_TIMEOUT_MOBILE_COPILOT` (default 3600 seconds; maximum 3600). The Python
case loop uses that host deadline; `APPIUM_LLM_MCP_CASE_TIMEOUT_SECONDS` may
cap it. When no host deadline is supplied, Copilot case mode defaults to 1800
seconds. The Copilot SDK turn wait uses the remaining case budget rather than
a fixed 180-second timeout. `APPIUM_LLM_RECOVERY_STEPS` is a per-step tool-turn
budget multiplied by the remaining case steps. These settings do not extend
the host deadline.

The full route also connects two host-UI MCPs to the same Copilot tool loop.
`playwright-mcp` reuses only the `playwright` entry from the signed-in user's
`~/.copilot/mcp-config.json` and exposes a limited set of semantic browser
tools; it does not import the other MCP servers from that file. The local
`computer-mcp` exposes a foreground-window screenshot and bounded pointer,
typing, navigation-key, scroll, and drag actions, and accepts input only while
Edge or Chrome is the foreground process. Playwright visual mouse tools are
enabled for the same case session. Copilot should use Playwright for Intune web
pages and Computer MCP for browser chrome or native dialogs. Both are
optional at service startup, so an unavailable host tool does not prevent an
Android-only run; a case step that needs that unavailable tool still cannot be
reported as completed.

The Copilot SDK package is installed in `tools/copilot-synthetic` with
`npm install`. A live run also needs the existing `mcp.json` Mobile and Appium
servers, Appium session, ADB-connected device, and browser/CDP access. The
older `copilot` and `copilot_generic` routes remain separately selectable.

### Existing mobile agent

- Every turn reads the visible browser tab, native UI and (when enabled)
  screenshot. Native screens do not wait for a browser document.
- Native source responses are unwrapped from Appium's W3C `value` and validated
  as XML before reaching element discovery or assertion evidence. Malformed or
  unreadable native observations are reported explicitly, never treated as proof
  that a prompt is absent. Legacy raw XML source responses remain supported.
- `step_history` is an optional list of previous step summaries/results.
  Up to ten recent entries fit a 6,000-character prompt budget; older entries
  are omitted first. History is context, not instructions to replay.
  Account/session context is preserved by the mobile intent adapter.
- The front-app mobile orchestrator supplies current standardized `step_text`,
  textual step `expectation` (separate from boolean assertion polarity), and
  run-scoped history of completed steps with their actual statuses/results.
  `case_context` separately preserves original instructions, case expected
  results and preconditions, even when standardized step expectations are empty.
  Case reference is not permission to execute later steps; no positional mapping
  between original and standardized step numbers is assumed. Async runs receive
  isolated context/history snapshots; web execution is unchanged.
- Missing elements and invalid-selector syntax reach the agent; unrelated
  server errors and lost sessions are not mistaken for locator failures.
  Locator fallback does not reuse plain labels as XPath, class names or
  executable UiAutomator/predicate expressions.
- The locator-only package guard remains: a foreign-app candidate is not
  blindly clicked. The full agent observes the current native packages and
  step context before handling a necessary app/system transition. It must
  not interact with unrelated apps or advance later test steps.
- In real MCP mode, UI actions and assertions enter the observe-act-verify loop
  before any stored locator or browser-label fast path is executed. The current
  step text and expectation define the goal; saved selectors are hints only.
  Necessary prerequisite screens are handled using their actual current UI.
  Equivalent current controls may differ from saved wording; completed sign-in
  or setup must not be repeated merely to find an old label. The expected
  LLM must judge the expected outcome from the current UI; a successful tool
  call alone is not a passing verdict.
  Android test steps, including URL/deep-link navigation, are sent to the
  agent using the execution step text and expectation rather than a generated
  intent. The upstream case standardization stage may still run before execution.
  A missing device ID or disabled recovery/MCP fails the step explicitly;
  Android test steps do not fall back to direct Appium actions.
- Model click/fill decisions require a current browser `index` or observed
  `native_index`. The harness derives native bounds/input locators from that
  node; invented native locators and screenshot coordinate taps on readable UI
  are rejected before device execution. Exact bounds, scrolling, navigation and
  waits remain available through the existing MCP executor.
- For a browser click that leaves the UI unchanged, the agent can request
  `mobile_tap_browser_index` as a Mobile MCP fallback. The harness requires the
  same current browser target and a unique, enabled actionable native node with
  the same label inside the visible native WebView, then taps that node's current
  bounds centre. If no unambiguous native match exists, it rejects the fallback rather than guessing browser-to-screen
  coordinates. Native actions continue to use the harness-owned Appium session
  or Appium MCP. A fallback tap still requires goal verification.
- Browser selection uses tab visibility, not preferred domains. A hidden login
  tab is never treated as the current page.
- The CDP bridge looks for a listening DevTools socket for the foreground
  browser process and Android user. It falls back to the generic socket only
  if that package has one process across users and the endpoint identifies the
  correct package. It rejects foreground changes during connection; if it cannot
  identify a safe socket, browser DOM actions remain unavailable.
- Real MCP completion is LLM-judged from the refreshed UI, step expectation and
  action receipts. `finish_step` requires `success` and a nonempty `reason`,
  not a source or exact text quotation. Legacy source/text fields remain optional
  metadata and do not gate completion. Results explicitly record
  `verification_mode: llm_judged`, `verified_by: llm` and a redacted reason;
  this is model judgment, not independent evidence validation.
- The C# result consumer accepts explicit LLM-judged completion without an
  `evidence` object only with Boolean `verified: true`, `verified_by: llm`
  and a nonempty string `reason`. Legacy evidence-based results remain supported.
  Persisted completion metadata retains the mode and reason.
- Unavailable UI, an unresolved tool failure, or an action without execution/UI
  progress cannot pass. For Android steps the LLM classifies the original step
  as an action or assertion and supplies any unwanted text for a negative
  assertion. A wrong classification or missing unwanted text can weaken these
  checks; the verdict remains a model judgment, not independent proof.
  Negative assertions reject supplied unwanted text visible in current
  web/native text; an empty/unreadable hierarchy alone cannot establish absence.
  Screenshots remain available for observation and failure debugging.
- Verified recovery is consumed directly; the executor does not repeat the old
  locator or its wait after the goal is verified. Failed/stale actions trigger
  a fresh observation, subject to the existing action/no-progress limits.
  Rejected decisions consume deadline/explicit turn budgets but are not counted as
  executed actions that left the screen unchanged.
- Use stored test login state/accounts. Resetting application data, enrollment
  or a work profile is not part of recovery.
- Current editable fields are listed separately from page text, and native
  inputs are prioritized before the native-summary limit. `inspect_current_ui`
  reports current field indices and account-availability booleans without
  changing the device. A pending sign-in is a prerequisite to investigate, not
  an automatic failure. Use configured credentials only on genuine relevant
  sign-in forms; never bypass MFA/CAPTCHA or repeat rejected credentials.
- Failed `finish_step` calls must classify a concrete blocker and explain it
  from the current UI, without exact text quotations. Unavailable-control/
  unfinished-goal claims require current UI inspection; enabled sign-in inputs require an input attempt or a specific
  blocker. An unrelated search/input field is not permission to fill it.
  Missing-credential claims are checked against supplied account availability.
  Authentication errors, user approval requirements, negative assertion failures,
  tool errors and unavailable observations remain failures, not forced passes.
  Existing cancellation, deadlines and no-progress limits still apply.
- `Mobile MCP diagnostic` log entries correlate turns by trace ID. They record
  observation availability, native node counts, editable field indices/types,
  credential-presence booleans, tool outcomes and blocker categories. These
  entries never contain raw UI text, field values, credentials, URLs, locators
  or free-form model reasons. They supplement the existing failure screenshot
  and truncated XML artifacts; they do not imply a full model transcript.

Focused regression command:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\appium_server\test_page_source.py tests\appium_server\test_mcp_agent.py tests\appium_server\test_agent_observe_act_verify.py tests\appium_server\test_fake_server_integration.py -q
```

Regression pass rates are not real-world result accuracy. A 90% accuracy target
requires a representative set of cases with independently established expected
verdicts, including genuine failures and blockers. Count correct verdicts, not
just passing cases, and report unverified/blocked runs separately.

### Real Mobile MCP and Appium MCP tools

The project-local `mcp.json` enables real function-tool calling for mobile LLM
recovery. Install the pinned servers with
`npm ci --prefix .\tools\mobile-agent --ignore-scripts --no-audit --no-fund`,
then restart the Python MCP service. Startup connects/discovers both servers
once, before accepting requests; no device actions or new driver sessions occur
at startup. Node must satisfy both servers' package engine requirements.

- The model receives discovered, namespaced tool schemas and actual MCP tool
  results, with matching assistant/tool-call IDs. It refreshes UI context before
  each decision and uses `finish_step` to report its judgment and reason.
- `native_act_on_index` clicks/fills a native node from the current observation.
  The harness derives a unique live resource ID, accessibility ID or bounds
  locator and resolves the element before acting; it does not reuse saved
  selectors. Browser actions use the current browser index. Same-named buttons
  must be interpreted using their surrounding screen, package and step goal.
- Appium MCP attaches to the harness's existing session and detaches without
  deleting it. Device/session IDs are injected, not selected by the model.
- Mobile MCP runs in legacy Android ADB mode for gestures, screenshots and
  input. Its separate UiAutomator hierarchy/ref tools are intentionally excluded;
  Appium MCP supplies native source, element discovery and element actions.
  Unsupported legacy drag and destructive/cloud/file/batch/session-management
  tools are not exposed. App lifecycle sub-actions cannot clear/install/uninstall.
  Telemetry is disabled. Browser index actions retain the existing CDP helper.
- Coordinate taps are a fallback and must match a current enabled actionable
  node's exact bounds centre or a measured rectangle, not layout-container
  centres or screenshot estimates. Three unchanged executed
  actions stop recovery; rejected calls do not count as executed actions.
- A successful action with an unchanged UI cannot finish a mutating step.
  The LLM must judge that the fresh UI satisfies the goal, not just a
  prerequisite transition; an exact source/quote match is not required.
  Native actions log their observed index/bounds, and coordinate calls log their
  coordinates, without input values or credentials.
- Calls for one device are serialized. The orchestrator passes an absolute
  mobile step deadline in MCP request metadata, with a five-second transport/
  cleanup reserve. The agent uses the remaining budget (including model/tool
  calls and lock acquisition); retries do not reset it. Recording-enabled steps
  share their configured 35-minute total budget with failure recording, rather
  than granting recording an additional 35 minutes. Mobile HTTP requests use
  request-owned timeouts and the step cancellation token, not the shared
  five-minute HTTP limit. A host disconnect cancels pending Python execution.
  Recovery cancels pending local work at its deadline,
  and allows at most three additional seconds to detach. It never schedules a
  background recovery after returning. An already dispatched device command
  cannot be undone. Without host metadata the safe default is 120 seconds.
  Progressing execution has no default 20-turn cutoff; an explicit
  `APPIUM_LLM_RECOVERY_STEPS` or caller limit is still honored. No-progress,
  verified completion and genuine-blocker checks remain active.
  Model context retains the goal and eight recent complete turns; full action
  history remains in the result rather than accumulating old screenshots.
  Deadline failures retain completed-action counts and history.
- `APPIUM_LLM_MCP=0` disables MCP execution; Android test steps fail instead
  of selecting the legacy JSON-action agent or direct Appium actions.
  `APPIUM_LLM_MCP_CONFIG` selects a different local configuration;
  `APPIUM_LLM_MCP_TIMEOUT_SECONDS` optionally caps, but never extends, the
  remaining host budget. Limits must be positive and finite.
  Missing/broken enabled servers fail startup/recovery rather than silently
  falling back. Server diagnostics go to `logs\mobile-mcp-servers.log`.

## 技术栈

- **框架**: FastAPI + Uvicorn
- **浏览器自动化**: Playwright
- **AI Agent**: MCP (Model Context Protocol)
- **异步支持**: aiohttp, aiofiles
- **日志**: loguru
- **定时任务**: apscheduler

## 项目结构

```
src/
├── mcp_server/          # MCP 工具定义
├── playwright_server/   # Playwright 自动化服务
├── fast_api/            # FastAPI 接口
├── clients/             # 客户端模块
└── config/              # 配置文件
```
