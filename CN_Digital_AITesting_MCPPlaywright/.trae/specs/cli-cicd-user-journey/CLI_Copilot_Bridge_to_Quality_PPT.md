# Testing Copilot CLI — Bridge to Quality

## From CI/CD Pipeline to Actionable Insights in 5 Minutes

---

# The Problem

### After every deployment, teams face the same questions:

- ❌ Did the release break anything?
- ❌ Which test cases failed and why?
- ❌ Who needs to fix it — and where do they look?
- ❌ Can we trace failures back to a specific commit?

### The reality today:

- Manual smoke tests take hours
- Test results live in silos (CI logs, spreadsheets, Slack threads)
- Developers get "something broke" with no context
- No link between code changes and test failures

---

# The Solution: Testing Copilot CLI

### A bridge — not another dashboard

```
┌─────────────┐     mcp-test run      ┌──────────────────┐     Web URL      ┌─────────────┐
│  CI/CD       │ ──────────────────►   │  Testing Copilot  │ ──────────────►  │  Developer   │
│  Pipeline    │   Auto-run locked     │  Platform         │   Click to see   │  Sees it all │
│              │   cases by module     │                    │   screenshots,   │              │
│  Azure/GitHub│                       │                    │   logs, vars     │  Fixes it    │
│  /GitLab     │                       │                    │                  │              │
└─────────────┘                        └──────────────────┘                  └─────────────┘
```

**CLI is the on-ramp. Web UI is the destination.**

---

# How It Works — 3 Steps

## Step 1: Copy. Paste. Run.

```yaml
# azure-pipelines.yml — Just 3 variables to configure
variables:
  MCP_TEST_SERVER: 'https://your-copilot.company.com'   # [REQUIRED]
  MCP_TEST_API_KEY: '$(McpTestApiKey)'                   # [REQUIRED] — stored in Azure Key Vault
  MCP_TEST_PROJECT: '42'                                  # [REQUIRED] — your project ID

steps:
- script: |
    dotnet tool install -g McpTest.Cli
    mcp-test run --project $(MCP_TEST_PROJECT) --env UAT --modules "Login,Cart,Checkout" --wait --format junit --output test-results.xml
  displayName: 'Run Locked Test Cases'
  condition: succeeded()

- task: PublishTestResults@2
  inputs:
    testResultsFiles: 'test-results.xml'
    testRunTitle: 'Testing Copilot - $(Build.BuildNumber)'
```

**That's it. No custom scripts. No manual configuration.**

---

## Step 2: See Results — With Direct Links

```
Batch run completed: 47 passed, 3 failed (50 total)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
🔗 View results in Testing Copilot:
   https://copilot.company.com/site/42/batch/BR-20260517-001
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Failed cases — click to view details:
  ✗ Login validation      → https://copilot.company.com/site/42/testCase/108/run/RH-501
  ✗ Cart checkout flow    → https://copilot.company.com/site/42/testCase/215/run/RH-502
  ✗ Payment processing    → https://copilot.company.com/site/42/testCase/312/run/RH-503
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
```

**Copy the URL. Send it to the developer. Done.**

---

## Step 3: Developer Opens the Link — Sees Everything

When a developer clicks the Web URL, Testing Copilot shows:

| What They See | Why It Matters |
|---------------|----------------|
| 📸 Step screenshots | See exactly what the browser showed at each step |
| 🎥 Video replay | Watch the full test execution like a movie |
| 🔍 DOM snapshots | Inspect the page state at any point |
| 📊 Variable values | See what data was used and produced |
| 🏷️ Commit SHA | Know exactly which code change caused the failure |
| 📋 Original vs. Executed steps | Compare what was expected vs. what happened |

**No "I can't reproduce it." No "What did the test do?" Just answers.**

---

# The Complete User Journey

```
  DevOps Engineer                    Testing Copilot                     Developer
  ───────────────                    ────────────────                    ──────────
         │                                  │                                │
         │  1. Deploy completes             │                                │
         │  ─────────────────────►          │                                │
         │                                  │                                │
         │  2. mcp-test run --wait          │                                │
         │  ─────────────────────►          │                                │
         │                                  │                                │
         │  3. Locked cases auto-executed   │                                │
         │     by module                    │                                │
         │                                  │                                │
         │  4. Results + Web URLs           │                                │
         │  ◄─────────────────────          │                                │
         │                                  │                                │
         │  5. Copy failed case URL         │                                │
         │  ──────────────────────────────────────────────────────────────► │
         │                                  │                                │
         │                                  │   6. Open URL, see screenshots │
         │                                  │      video, logs, variables    │
         │                                  │                                │
         │                                  │   7. Fix the bug               │
         │                                  │                                │
         │  8. Next deployment              │                                │
         │  ─────────────────────►          │                                │
         │     (loop continues)             │                                │
```

---

# Key Features

## 🔗 Deep Links — The Core Value

Every test result comes with a Web URL. Not a summary. Not a log. A **direct link** to the full interactive experience.

| Command | What You Get |
|---------|-------------|
| `mcp-test run --wait` | Batch run URL + individual failed case URLs |
| `mcp-test results <id>` | Failed case URLs in tabular output |
| `mcp-test open <id>` | Opens browser directly to the results page |
| `mcp-test open <id> --failed` | Opens browser to the first failed case |

---

## 📋 CI/CD Templates — Copy & Paste Integration

### Azure DevOps
| Template | Description |
|----------|-------------|
| `azure-pipelines-simple.yml` | 3 variables, 1 step — get started in 2 minutes |
| `azure-pipelines-full.yml` | JUnit publishing, module selection, Web URL output |
| `azure-pipelines-with-notifications.yml` | Full + Teams/Slack alerts with clickable URLs |

### GitHub Actions
| Template | Description |
|----------|-------------|
| `github-actions-mcp-test.yml` | Workflow with PR comment integration and job summary |

### GitLab CI
| Template | Description |
|----------|-------------|
| `gitlab-ci.yml` | Pipeline with artifacts and Web URL output |

---

## 🔗 Commit Traceability

Every CLI-triggered run automatically captures:

- **Commit SHA** — which code change triggered the test
- **Branch** — which branch was being tested
- **Pipeline** — which CI/CD pipeline triggered it
- **Build Number** — which build artifact was deployed

This means in Web UI, you can see:

> "This test failed after commit `a3f7c2d` on branch `feature/cart-redesign` deployed by Azure Pipeline #847"

**No more guessing which change broke what.**

---

## 📊 Reports That Link Back

### HTML Report
- Interactive table with clickable test case names → Web UI
- "🔍 Open in Testing Copilot" button at the top
- Failed cases highlighted in red with direct links

### JUnit XML
- Standard format for CI/CD test result publishing
- Each `<testcase>` includes `url` attribute for traceability
- Compatible with Azure DevOps, GitHub, GitLab test result tabs

---

# Data Flow — Closed Loop

```
                    ┌─────────────────────────────────────────┐
                    │           Testing Copilot Platform       │
                    │                                         │
  ┌──────────┐      │  ┌──────────┐    ┌──────────────┐      │
  │ CI/CD    │      │  │ BatchRun │    │ RunHistory   │      │
  │ Pipeline │─────►│  │ Entity   │───►│ Entity       │      │
  │          │      │  │ +CiCtx   │    │ +Screenshots │      │
  │ Commit   │      │  │ +WebUrl  │    │ +Video       │      │
  │ Branch   │      │  └──────────┘    │ +Variables   │      │
  │ Build#   │      │                  │ +DOM         │      │
  └──────────┘      │                  └──────┬───────┘      │
                    │                         │              │
                    │  ┌──────────┐           │              │
                    │  │ TestCase │◄──────────┤              │
                    │  │ Entity   │  WriteBack│              │
                    │  │ +IsWBCpl │           │              │
                    │  └──────────┘           │              │
                    │                         ▼              │
                    │                  ┌──────────────┐      │
  ┌──────────┐      │                  │ Web UI       │      │
  │ Developer│◄─────│                  │ Deep Link    │      │
  │ Browser  │      │                  │ Full Context │      │
  └──────────┘      │                  └──────────────┘      │
                    │                                         │
                    └─────────────────────────────────────────┘
```

**Every piece of data is connected. Every link leads to context. Every failure is traceable.**

---

# Comparison: Before vs. After

| Aspect | Before Testing Copilot CLI | After Testing Copilot CLI |
|--------|---------------------------|--------------------------|
| **Setup** | Write custom scripts per pipeline | Copy YAML template, set 3 variables |
| **Test Execution** | Manual or custom scripts | Auto-run locked cases after deployment |
| **Result Visibility** | Buried in CI logs | Direct Web URL in CI output |
| **Failure Analysis** | Read logs, guess root cause | Click URL → see screenshots, video, DOM |
| **Sharing** | Screenshot + paste in Slack | Send Web URL — developer sees everything |
| **Commit Traceability** | Manual correlation | Automatic — linked to commit SHA |
| **Time to Action** | 30-60 minutes | 2 minutes |

---

# Security & Compliance

- **Scoped API Keys** — CI/CD keys restricted to `/Cli/*` routes only, no admin access
- **One-Click Key Generation** — Self-service, no approval bottleneck
- **No Secrets in Code** — API keys stored in CI/CD secret management (Azure Key Vault, GitHub Secrets, GitLab Variables)
- **Audit Trail** — Every CLI-triggered run is logged with full CI context (commit, branch, pipeline)
- **Data Residency** — All test data stays in your Testing Copilot instance
- **Role-Based Access** — Web URLs respect existing permission model

---

# Getting Started — 5 Minutes

### 1. Get Your API Key (1 click)
```
Settings → API Keys → Generate CI/CD Key → Copy
```
No approval needed. Scoped to CLI operations only. 3 clicks, 30 seconds.

### 2. Install the CLI
```bash
dotnet tool install -g McpTest.Cli
```

### 3. Add to your pipeline
Copy one of the YAML templates → Set 3 variables → Push → Done.

```bash
# Verify it works locally first
mcp-test run --project 42 --env UAT --modules "Login" --wait
```

---

# Built for Real CI/CD Environments

### Long-Running Tests? No Problem.
- **Heartbeat**: `--wait` mode outputs progress every 60 seconds — your CI job stays alive
- **Async Mode**: Use `--callback-url` for fire-and-forget — platform POSTs results when done
- **Timeout Warning**: Get warned before timeout expires, with suggestion to switch modes

```
[12/50] Running... 24 passed, 0 failed, 14 pending  (elapsed: 3m 42s)
[24/50] Running... 47 passed, 1 failed, 2 pending   (elapsed: 7m 15s)
⚠ Estimated run time may exceed timeout (600s). Consider using --callback-url for async mode.
```

### WSL / Remote SSH? Handled.
- `mcp-test open` auto-detects environment
- Browser launch fails? Auto-falls back to URL output
- Use `--print` for explicit URL-only mode in scripts

### API Key Security
- **Scoped Permissions**: CI/CD keys only access `/Cli/*` routes — no admin access
- **One-Click Generation**: No waiting for admin approval
- **Secret Management**: Keys stored in Azure Key Vault / GitHub Secrets / GitLab Variables
- **Audit Trail**: Every CLI-triggered run logged with full CI context

---

# Roadmap

| Phase | Timeline | Deliverables |
|-------|----------|-------------|
| **Phase 1** | Week 1 | CI/CD templates + Web URLs in CLI output + One-Click CI Key + Heartbeat mechanism |
| **Phase 2** | Week 2 | `mcp-test open` command + Commit association in Web UI + HTML/JUnit reports with deep links |
| **Phase 3** | Week 3 | Lightweight failure summary (`mcp-test analyze`) + Run source filtering in Web UI |

---

# Summary

### Three things to remember:

1. **Copy → Paste → Run**
   CI/CD templates make integration a 5-minute task, not a 5-day project.

2. **Click the Link → See Everything**
   Every failed case comes with a Web URL. Developers see screenshots, video, logs, variables — not just "test failed."

3. **Every Run is Traceable**
   Automatic commit association means you always know which code change caused which failure.

### CLI is the bridge. Web UI is the destination. Quality is the outcome.

---

*Testing Copilot — AI-Powered Testing for the Enterprise*
*Contact: your-copilot@company.com*
