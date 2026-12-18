# Tasks

## Phase 1: P0 — CI/CD Templates, Web URL, API Key, Heartbeat (Week 1)

- [ ] Task 1: Enhance CLI Models — Add WebUrl and CiContext fields
  - [ ] SubTask 1.1: Add `WebUrl`, `CommitSha`, `Branch`, `WriteBackStatus` to `CaseResult` in Models.cs
  - [ ] SubTask 1.2: Add `WebUrl`, `ProjectId` to `CliBatchResultModel` in Models.cs
  - [ ] SubTask 1.3: Add `CiContext` to `CliTriggerRunRequest` in Models.cs
  - [ ] SubTask 1.4: Add `CiRunContext` model class (CommitSha, Branch, PipelineName, BuildNumber, Platform)
  - [ ] SubTask 1.5: Add `WebUrl`, `ProjectId` to `CliBatchStatusModel` in Models.cs (needed by RunCommand polling)

- [ ] Task 2: Enhance Backend APIs — Return Web URLs and store CI context
  - [ ] SubTask 2.1: Add `CiContext` JSON field to `BatchRunEntity` (nvarchar max, store as JSON string)
  - [ ] SubTask 2.2: Add EF Core migration for `BatchRunEntity.CiContext` field
  - [ ] SubTask 2.3: Add `WebUiBaseUrl` config key to appsettings.json
  - [ ] SubTask 2.4: Add Web URL generation helper in CliRunBLL — build URL from `WebUiBaseUrl` + projectId + testCaseId + runHistoryId (return null if WebUiBaseUrl not configured)
  - [ ] SubTask 2.5: Modify `CliRunBLL.GetBatchRunResultsAsync` to populate `WebUrl`, `CommitSha`, `Branch`, `WriteBackStatus` for each CaseResult
  - [ ] SubTask 2.6: Modify `CliRunBLL.TriggerBatchRunAsync` to accept and store `CiContext` in BatchRunEntity
  - [ ] SubTask 2.7: Modify `CliRunBLL.GetBatchRunStatusAsync` to populate `WebUrl` and `ProjectId` in CliBatchStatusModel

- [ ] Task 3: Web URL in CLI output (P0)
  - [ ] SubTask 3.1: Modify `RunCommand.ExecuteAsync` — after batch run completes with failures, output醒目Web URL区域 (batch URL + each failed case URL)
  - [ ] SubTask 3.2: Modify `ResultsCommand.ExecuteAsync` — add Web URL column for failed cases, add batch Web URL in summary
  - [ ] SubTask 3.3: Add ANSI hyperlink support — detect terminal capability, output clickable URLs when supported, plain text fallback

- [ ] Task 4: Wait-Mode Heartbeat (P0)
  - [ ] SubTask 4.1: Modify `PollingEngine.PollUntilAsync` — add heartbeat output every 60 seconds with progress info: `[{finished}/{total}] Running... {passed} passed, {failed} failed, {pending} pending (elapsed: {time})`
  - [ ] SubTask 4.2: Add timeout warning before polling starts: `⚠ Estimated run time may exceed timeout ({timeout}s). Consider using --callback-url for async mode.`
  - [ ] SubTask 4.3: Ensure heartbeat output goes to stdout (not stderr) for CI log detection

- [ ] Task 5: CI/CD Pipeline Templates (P0)
  - [ ] SubTask 5.1: Create `templates/azure-pipelines-simple.yml` — minimal version, 3 variables only, post-deploy run locked cases, includes API Key获取指引
  - [ ] SubTask 5.2: Create `templates/azure-pipelines-full.yml` — full version with JUnit publish, Web URL output, module selection, both --wait and --callback-url modes
  - [ ] SubTask 5.3: Create `templates/azure-pipelines-with-notifications.yml` — full + Teams/Slack notification with Web URLs
  - [ ] SubTask 5.4: Create `templates/github-actions-mcp-test.yml` — workflow with PR comment integration, job summary
  - [ ] SubTask 5.5: Create `templates/gitlab-ci.yml` — GitLab CI template with artifacts and Web URL output
  - [ ] SubTask 5.6: Enhance `CiDetector` to collect full CI context using environment variable mapping table (GitHub/GitLab/Azure/Jenkins)
  - [ ] SubTask 5.7: Modify `RunCommand` to attach CiContext from CiDetector to CliTriggerRunRequest

- [ ] Task 6: One-Click CI/CD Key Creation (P0)
  - [ ] SubTask 6.1: Add API Key entity/model (KeyHash, KeyPrefix, Type, Scopes, CreatedBy, CreatedTime, ExpiresTime)
  - [ ] SubTask 6.2: Add `/ApiKeys/GenerateCiKey` API endpoint — generate scoped key for CLI operations only
  - [ ] SubTask 6.3: Add API Key authentication middleware — validate key, enforce scope restrictions (CI key only allows /Cli/* routes)
  - [ ] SubTask 6.4: Add Web UI page: Settings > API Keys — "Generate CI/CD Key" button, 3-click flow, no approval needed
  - [ ] SubTask 6.5: Display key once with copy button, mask after first view

## Phase 2: P1 — open Command, Commit Association, Enhanced Reports (Week 2)

- [ ] Task 7: Implement `mcp-test open` Command (P1)
  - [ ] SubTask 7.1: Add `OpenCommand.cs` — fetch batch run status, build Web URL
  - [ ] SubTask 7.2: In CI environment: output URL text only
  - [ ] SubTask 7.3: In local environment: open browser via `Process.Start` (Windows) / `xdg-open` (Linux) / `open` (macOS)
  - [ ] SubTask 7.4: WSL/remote fallback — if browser launch fails, auto-degrade to --print mode with message "Cannot open browser. Copy this URL to view results:"
  - [ ] SubTask 7.5: Support `--failed` flag to open first failed case directly
  - [ ] SubTask 7.6: Support `--print` flag for explicit URL-only output (script integration)
  - [ ] SubTask 7.7: Register `open` command in Program.cs

- [ ] Task 8: Commit Association in Web UI (P1)
  - [ ] SubTask 8.1: In RunResultsPanel, show "CI/CD Triggered" badge when BatchRunEntity has CiContext
  - [ ] SubTask 8.2: Display CI context info (pipeline, build, commit SHA with link to Git repo, branch) in run history detail
  - [ ] SubTask 8.3: Add run source indicator (CLI / Manual / Schedule) in run history list

- [ ] Task 9: Enhanced Report with Deep Links (P1)
  - [ ] SubTask 9.1: Add `HtmlReporter.cs` — generate HTML report with embedded deep links, "Open in Testing Copilot" button, failed case red highlight
  - [ ] SubTask 9.2: Modify `JUnitReporter` to add `url` attribute to `<testcase>` elements
  - [ ] SubTask 9.3: Register `html` format option in ReportCommand and RunCommand

## Phase 3: P2 — Lightweight Failure Summary (Week 3)

- [ ] Task 10: Implement `mcp-test analyze` as Lightweight Summary (P2)
  - [ ] SubTask 10.1: Add `AnalyzeCommand.cs` — fetch results, classify failures by category (Environment/Functional/Timeout/Data), output summary + Web URL
  - [ ] SubTask 10.2: Support `--format json` for CI pipeline consumption
  - [ ] SubTask 10.3: Register `analyze` command in Program.cs

# Task Dependencies
- [Task 2] depends on [Task 1]
- [Task 3] depends on [Task 2]
- [Task 4] depends on [Task 1] (PollingEngine modification)
- [Task 5.6, 5.7] depends on [Task 1]
- [Task 6] is independent (can start in parallel with Task 1-2)
- [Task 7] depends on [Task 2]
- [Task 8] depends on [Task 2]
- [Task 9] depends on [Task 2]
- [Task 10] depends on [Task 2]
- [Task 3, 4, 5, 6] can be parallelized (all P0)
- [Task 7, 8, 9] can be parallelized (all P1, after Task 2)
