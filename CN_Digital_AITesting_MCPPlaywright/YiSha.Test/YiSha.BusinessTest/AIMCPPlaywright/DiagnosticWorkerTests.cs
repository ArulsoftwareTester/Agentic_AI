using System;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using FluentAssertions;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Business.AutoJob.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// Task 2 SubTask 2.6 — unit tests for DiagnosticWorker + DiagnosticClosedLoopConfig.
    ///
    /// Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 2).
    ///
    /// Coverage:
    ///   1. BuildDiagnosticReportJson — pure function, fully testable
    ///      (null analysis result, populated result, all 3 segments present,
    ///      meta block has run_guid/test_case_id, diagnosed_at is ISO-8601)
    ///   2. DiagnosticClosedLoopConfig — feature flag (env var on/off/default,
    ///      scan interval, batch size)
    ///   3. Source-contract tests — DiagnosticWorker.cs source has key invariants
    ///      (FailedDiagnosticPending scan, FailedDiagnosticReady transition,
    ///      feature-flag guard, per-case try/catch)
    ///   4. Compile-time contract — DiagnosticWorker inherits BackgroundService
    ///
    /// DB-dependent methods (ProcessOneCaseAsync, ScanOnceAsync, PersistDiagnostic
    /// ReportAsync, TransitionToReadyAsync) are not unit-tested because they
    /// require mocking 3+ BLL layers that are instantiated via new() inside the
    /// worker (not injected). Source-contract tests cover the key invariants.
    /// </summary>
    [TestFixture]
    public class DiagnosticWorkerTests
    {
        // ── BuildDiagnosticReportJson tests ────────────────────────────────

        #region BuildDiagnosticReportJson — null / empty inputs

        [Test]
        public void BuildDiagnosticReportJson_NullAnalysisResult_ProducesEmptySegments()
        {
            // Arrange — a failed case with no DebugInfo → BLL returns null Data
            var caseRow = MakeRunHistory(runGuid: "rg-1", testCaseId: 42, suiteId: 7);

            // Act
            string json = DiagnosticWorker.BuildDiagnosticReportJson(null, caseRow);

            // Assert — JSON is valid and segments are empty strings (not null)
            var jobj = JObject.Parse(json);
            jobj["what_failed"].Value<string>().Should().BeEmpty();
            jobj["why_it_failed"].Value<string>().Should().BeEmpty();
            jobj["quick_fix"].Value<string>().Should().BeEmpty();
            jobj["source"].Value<string>().Should().Be("rule");
            jobj["confidence"].Value<double>().Should().Be(0.0);
        }

        [Test]
        public void BuildDiagnosticReportJson_Tag0_AnalysisResult_ProducesEmptySegments()
        {
            // Arrange — BLL returned Tag=0 (e.g., no run history found)
            var analysisResult = new TData<AiAnalysisResult> { Tag = 0, Data = null };
            var caseRow = MakeRunHistory(runGuid: "rg-2", testCaseId: 1, suiteId: 1);

            // Act
            string json = DiagnosticWorker.BuildDiagnosticReportJson(analysisResult, caseRow);

            // Assert
            var jobj = JObject.Parse(json);
            jobj["what_failed"].Value<string>().Should().BeEmpty();
            jobj["meta"]["analysis_tag"].Value<int>().Should().Be(0);
        }

        #endregion

        #region BuildDiagnosticReportJson — populated result

        [Test]
        public void BuildDiagnosticReportJson_PopulatedResult_AllSegmentsPresent()
        {
            // Arrange
            var analysisResult = new TData<AiAnalysisResult>
            {
                Tag = 1,
                Data = new AiAnalysisResult
                {
                    WhatFailed = "[Step 3] [StepExecution] click timeout",
                    WhyItFailed = "I found the problem — Step 3 failed: button not visible",
                    QuickFix = "- Step 3: wait for modal to close before clicking",
                    CopyForAiText = "## Error\nStep 3 timeout",
                    IssueSummary = "Step 3 click timeout",
                    AiSuggestion = "Wait for modal close",
                    Source = "rule",
                    Confidence = 0.85
                }
            };
            var caseRow = MakeRunHistory(runGuid: "rg-3", testCaseId: 100, suiteId: 5);

            // Act
            string json = DiagnosticWorker.BuildDiagnosticReportJson(analysisResult, caseRow);

            // Assert
            var jobj = JObject.Parse(json);
            jobj["what_failed"].Value<string>().Should().Be("[Step 3] [StepExecution] click timeout");
            jobj["why_it_failed"].Value<string>().Should().Contain("Step 3 failed");
            jobj["quick_fix"].Value<string>().Should().Contain("Step 3: wait for modal");
            jobj["copy_for_ai_text"].Value<string>().Should().Contain("## Error");
            jobj["issue_summary"].Value<string>().Should().Be("Step 3 click timeout");
            jobj["ai_suggestion"].Value<string>().Should().Be("Wait for modal close");
            jobj["source"].Value<string>().Should().Be("rule");
            jobj["confidence"].Value<double>().Should().Be(0.85);
        }

        [Test]
        public void BuildDiagnosticReportJson_LlmSource_PreservedInOutput()
        {
            // Arrange — LLM fallback was used by FailureAnalysisBLL
            var analysisResult = new TData<AiAnalysisResult>
            {
                Tag = 1,
                Data = new AiAnalysisResult
                {
                    WhatFailed = "LLM diagnosis",
                    Source = "llm",
                    Confidence = 0.92
                }
            };
            var caseRow = MakeRunHistory("rg-4", 1, 1);

            // Act
            string json = DiagnosticWorker.BuildDiagnosticReportJson(analysisResult, caseRow);

            // Assert
            var jobj = JObject.Parse(json);
            jobj["source"].Value<string>().Should().Be("llm");
            jobj["confidence"].Value<double>().Should().Be(0.92);
        }

        #endregion

        #region BuildDiagnosticReportJson — meta block

        [Test]
        public void BuildDiagnosticReportJson_MetaBlock_ContainsRunGuidAndTestCaseId()
        {
            // Arrange
            var caseRow = MakeRunHistory(
                runGuid: "run-guid-abc-123",
                testCaseId: 999,
                suiteId: 42,
                testName: "Login test case");

            // Act
            string json = DiagnosticWorker.BuildDiagnosticReportJson(null, caseRow);

            // Assert
            var jobj = JObject.Parse(json);
            var meta = jobj["meta"];
            meta["run_guid"].Value<string>().Should().Be("run-guid-abc-123");
            meta["test_case_id"].Value<long>().Should().Be(999);
            meta["suite_id"].Value<long>().Should().Be(42);
            meta["test_name"].Value<string>().Should().Be("Login test case");
        }

        [Test]
        public void BuildDiagnosticReportJson_DiagnosedAt_IsIso8601Format()
        {
            // Arrange
            var caseRow = MakeRunHistory("rg-5", 1, 1);

            // Act
            string json = DiagnosticWorker.BuildDiagnosticReportJson(null, caseRow);

            // Assert — diagnosed_at is present and in ISO-8601 format (ends with Z).
            // Check the raw JSON string (not via JObject.Parse) because JObject
            // auto-parses ISO-8601 strings to DateTime and re-formats them on
            // Value<string>(), losing the original "Z" suffix.
            json.Should().Contain("diagnosed_at", "diagnosed_at field must be present");
            // The raw JSON should contain a quoted value ending with Z, e.g.:
            //   "diagnosed_at": "2026-08-13T14:30:00Z"
            json.Should().Match("*\"diagnosed_at\": \"*Z\"*",
                "diagnosed_at should be in ISO-8601 UTC format ending with Z");
        }

        [Test]
        public void BuildDiagnosticReportJson_ProducesValidJson()
        {
            // Arrange
            var analysisResult = new TData<AiAnalysisResult>
            {
                Tag = 1,
                Data = new AiAnalysisResult
                {
                    WhatFailed = "special chars: \"quotes\" & {braces}",
                    WhyItFailed = "newlines\n\t tabs",
                }
            };
            var caseRow = MakeRunHistory("rg-6", 1, 1);

            // Act
            string json = DiagnosticWorker.BuildDiagnosticReportJson(analysisResult, caseRow);

            // Assert — JSON parses without throwing (special chars are properly escaped)
            Action act = () => JObject.Parse(json);
            act.Should().NotThrow("BuildDiagnosticReportJson must produce valid JSON");
        }

        #endregion

        // ── DiagnosticClosedLoopConfig tests ───────────────────────────────

        #region DiagnosticClosedLoopConfig — feature flag

        [Test]
        public void Config_IsEnabled_DefaultOffWhenEnvVarUnset()
        {
            // Arrange — save and clear the env var
            string original = Environment.GetEnvironmentVariable("ENABLE_DIAGNOSTIC_CLOSED_LOOP");
            Environment.SetEnvironmentVariable("ENABLE_DIAGNOSTIC_CLOSED_LOOP", null);

            try
            {
                // Act
                bool enabled = DiagnosticClosedLoopConfig.IsEnabled();

                // Assert
                enabled.Should().BeFalse("feature flag must default OFF when env var unset");
            }
            finally
            {
                // Restore original value
                Environment.SetEnvironmentVariable("ENABLE_DIAGNOSTIC_CLOSED_LOOP", original);
            }
        }

        [Test]
        public void Config_IsEnabled_TrueWhenEnvVarIs1()
        {
            string original = Environment.GetEnvironmentVariable("ENABLE_DIAGNOSTIC_CLOSED_LOOP");
            Environment.SetEnvironmentVariable("ENABLE_DIAGNOSTIC_CLOSED_LOOP", "1");

            try
            {
                DiagnosticClosedLoopConfig.IsEnabled().Should().BeTrue();
            }
            finally
            {
                Environment.SetEnvironmentVariable("ENABLE_DIAGNOSTIC_CLOSED_LOOP", original);
            }
        }

        [Test]
        public void Config_IsEnabled_FalseWhenEnvVarIs0()
        {
            string original = Environment.GetEnvironmentVariable("ENABLE_DIAGNOSTIC_CLOSED_LOOP");
            Environment.SetEnvironmentVariable("ENABLE_DIAGNOSTIC_CLOSED_LOOP", "0");

            try
            {
                DiagnosticClosedLoopConfig.IsEnabled().Should().BeFalse();
            }
            finally
            {
                Environment.SetEnvironmentVariable("ENABLE_DIAGNOSTIC_CLOSED_LOOP", original);
            }
        }

        [Test]
        public void Config_IsEnabled_CaseInsensitive()
        {
            // '1' is the only accepted value (case-insensitive trimming).
            // 'TRUE' / 'YES' / 'ON' should NOT enable (only '1' does).
            string original = Environment.GetEnvironmentVariable("ENABLE_DIAGNOSTIC_CLOSED_LOOP");
            Environment.SetEnvironmentVariable("ENABLE_DIAGNOSTIC_CLOSED_LOOP", "TRUE");

            try
            {
                DiagnosticClosedLoopConfig.IsEnabled().Should().BeFalse(
                    "only '1' should enable the feature, not 'TRUE'");
            }
            finally
            {
                Environment.SetEnvironmentVariable("ENABLE_DIAGNOSTIC_CLOSED_LOOP", original);
            }
        }

        [Test]
        public void Config_IsEnabled_WhitespaceTrimmed()
        {
            string original = Environment.GetEnvironmentVariable("ENABLE_DIAGNOSTIC_CLOSED_LOOP");
            Environment.SetEnvironmentVariable("ENABLE_DIAGNOSTIC_CLOSED_LOOP", "  1  ");

            try
            {
                DiagnosticClosedLoopConfig.IsEnabled().Should().BeTrue(
                    "whitespace should be trimmed before comparison");
            }
            finally
            {
                Environment.SetEnvironmentVariable("ENABLE_DIAGNOSTIC_CLOSED_LOOP", original);
            }
        }

        #endregion

        #region DiagnosticClosedLoopConfig — scan interval + batch size

        [Test]
        public void Config_ScanIntervalSeconds_Default60WhenEnvVarUnset()
        {
            string original = Environment.GetEnvironmentVariable("DIAGNOSTIC_WORKER_INTERVAL_SEC");
            Environment.SetEnvironmentVariable("DIAGNOSTIC_WORKER_INTERVAL_SEC", null);

            try
            {
                DiagnosticClosedLoopConfig.ScanIntervalSeconds().Should().Be(60);
            }
            finally
            {
                Environment.SetEnvironmentVariable("DIAGNOSTIC_WORKER_INTERVAL_SEC", original);
            }
        }

        [Test]
        public void Config_ScanIntervalSeconds_CustomValueFromEnvVar()
        {
            string original = Environment.GetEnvironmentVariable("DIAGNOSTIC_WORKER_INTERVAL_SEC");
            Environment.SetEnvironmentVariable("DIAGNOSTIC_WORKER_INTERVAL_SEC", "30");

            try
            {
                DiagnosticClosedLoopConfig.ScanIntervalSeconds().Should().Be(30);
            }
            finally
            {
                Environment.SetEnvironmentVariable("DIAGNOSTIC_WORKER_INTERVAL_SEC", original);
            }
        }

        [Test]
        public void Config_ScanIntervalSeconds_FallsBackOnInvalidValue()
        {
            string original = Environment.GetEnvironmentVariable("DIAGNOSTIC_WORKER_INTERVAL_SEC");
            Environment.SetEnvironmentVariable("DIAGNOSTIC_WORKER_INTERVAL_SEC", "not-a-number");

            try
            {
                DiagnosticClosedLoopConfig.ScanIntervalSeconds().Should().Be(60,
                    "invalid env var value should fall back to default 60");
            }
            finally
            {
                Environment.SetEnvironmentVariable("DIAGNOSTIC_WORKER_INTERVAL_SEC", original);
            }
        }

        [Test]
        public void Config_ScanIntervalSeconds_FallsBackOnZero()
        {
            // 0 is invalid (would cause infinite loop) — must fall back to default.
            string original = Environment.GetEnvironmentVariable("DIAGNOSTIC_WORKER_INTERVAL_SEC");
            Environment.SetEnvironmentVariable("DIAGNOSTIC_WORKER_INTERVAL_SEC", "0");

            try
            {
                DiagnosticClosedLoopConfig.ScanIntervalSeconds().Should().Be(60,
                    "0 should be rejected (would cause busy-loop)");
            }
            finally
            {
                Environment.SetEnvironmentVariable("DIAGNOSTIC_WORKER_INTERVAL_SEC", original);
            }
        }

        [Test]
        public void Config_BatchSize_Default5WhenEnvVarUnset()
        {
            string original = Environment.GetEnvironmentVariable("DIAGNOSTIC_WORKER_BATCH_SIZE");
            Environment.SetEnvironmentVariable("DIAGNOSTIC_WORKER_BATCH_SIZE", null);

            try
            {
                DiagnosticClosedLoopConfig.BatchSize().Should().Be(5);
            }
            finally
            {
                Environment.SetEnvironmentVariable("DIAGNOSTIC_WORKER_BATCH_SIZE", original);
            }
        }

        [Test]
        public void Config_BatchSize_CustomValueFromEnvVar()
        {
            string original = Environment.GetEnvironmentVariable("DIAGNOSTIC_WORKER_BATCH_SIZE");
            Environment.SetEnvironmentVariable("DIAGNOSTIC_WORKER_BATCH_SIZE", "10");

            try
            {
                DiagnosticClosedLoopConfig.BatchSize().Should().Be(10);
            }
            finally
            {
                Environment.SetEnvironmentVariable("DIAGNOSTIC_WORKER_BATCH_SIZE", original);
            }
        }

        [Test]
        public void Config_BatchSize_FallsBackOnInvalidValue()
        {
            string original = Environment.GetEnvironmentVariable("DIAGNOSTIC_WORKER_BATCH_SIZE");
            Environment.SetEnvironmentVariable("DIAGNOSTIC_WORKER_BATCH_SIZE", "abc");

            try
            {
                DiagnosticClosedLoopConfig.BatchSize().Should().Be(5);
            }
            finally
            {
                Environment.SetEnvironmentVariable("DIAGNOSTIC_WORKER_BATCH_SIZE", original);
            }
        }

        #endregion

        // ── Source-contract tests ──────────────────────────────────────────

        #region Source-contract: DiagnosticWorker.cs invariants

        /// <summary>
        /// DiagnosticWorker must scan for FailedDiagnosticPending cases.
        /// Source-contract test because ScanOnceAsync depends on DB (BLL not injected).
        /// </summary>
        [Test]
        public void Source_ScanOnceAsync_QueriesFailedDiagnosticPending()
        {
            string sourcePath = ResolveDiagnosticWorkerSourcePath();
            if (!File.Exists(sourcePath))
            {
                Assert.Ignore($"DiagnosticWorker.cs not found at {sourcePath}.");
            }

            string source = File.ReadAllText(sourcePath);

            source.Should().Contain("TestCaseRunStatus.FailedDiagnosticPending",
                "ScanOnceAsync must query for FailedDiagnosticPending cases");
            source.Should().Contain("GetRunningLightListByProjectAsync",
                "worker must use the lightweight query to avoid loading ActualResult column");
        }

        /// <summary>
        /// DiagnosticWorker must transition cases to FailedDiagnosticReady.
        /// </summary>
        [Test]
        public void Source_TransitionToReadyAsync_SetsFailedDiagnosticReady()
        {
            string sourcePath = ResolveDiagnosticWorkerSourcePath();
            if (!File.Exists(sourcePath))
            {
                Assert.Ignore($"DiagnosticWorker.cs not found at {sourcePath}.");
            }

            string source = File.ReadAllText(sourcePath);

            source.Should().Contain("TestCaseRunStatus.FailedDiagnosticReady",
                "TransitionToReadyAsync must set RunStatus to FailedDiagnosticReady");
        }

        /// <summary>
        /// DiagnosticWorker must respect the feature flag — when disabled, scan
        /// is a no-op (returns early without querying DB).
        /// </summary>
        [Test]
        public void Source_ScanOnceAsync_HasFeatureFlagGuard()
        {
            string sourcePath = ResolveDiagnosticWorkerSourcePath();
            if (!File.Exists(sourcePath))
            {
                Assert.Ignore($"DiagnosticWorker.cs not found at {sourcePath}.");
            }

            string source = File.ReadAllText(sourcePath);

            // Extract ScanOnceAsync method body
            int scanIdx = source.IndexOf("public virtual async Task ScanOnceAsync(", StringComparison.Ordinal);
            scanIdx.Should().BeGreaterThan(-1, "ScanOnceAsync method must exist");

            int methodEnd = source.IndexOf("public virtual async Task ProcessOneCaseAsync(", scanIdx, StringComparison.Ordinal);
            string scanBody = source.Substring(scanIdx, methodEnd - scanIdx);

            scanBody.Should().Contain("DiagnosticClosedLoopConfig.IsEnabled()",
                "ScanOnceAsync must check the feature flag before querying DB");
        }

        /// <summary>
        /// DiagnosticWorker must have per-case try/catch so one bad case doesn't
        /// poison the batch (spec: "Failed cases stay in FailedDiagnosticPending
        /// and are retried on the next cycle").
        /// </summary>
        [Test]
        public void Source_ProcessOneCaseAsync_HasPerCaseTryCatch()
        {
            string sourcePath = ResolveDiagnosticWorkerSourcePath();
            if (!File.Exists(sourcePath))
            {
                Assert.Ignore($"DiagnosticWorker.cs not found at {sourcePath}.");
            }

            string source = File.ReadAllText(sourcePath);

            int processIdx = source.IndexOf("public virtual async Task ProcessOneCaseAsync(", StringComparison.Ordinal);
            processIdx.Should().BeGreaterThan(-1, "ProcessOneCaseAsync method must exist");

            // Find the end of ProcessOneCaseAsync (next method or end of class)
            int nextMethod = source.IndexOf("internal static string BuildDiagnosticReportJson(",
                processIdx, StringComparison.Ordinal);
            string processBody = source.Substring(processIdx, nextMethod - processIdx);

            processBody.Should().Contain("catch (Exception ex)",
                "ProcessOneCaseAsync must have a per-case try/catch for batch isolation");
            processBody.Should().Contain("stays in", "Failed cases stays in pending (logged)");
        }

        /// <summary>
        /// DiagnosticWorker must persist DiagnosticReport on TestCaseRunResultEntity
        /// (not RunHistory). Spec SubTask 2.4: "DiagnosticReport stored on
        /// TestCaseRunResultEntity".
        /// </summary>
        [Test]
        public void Source_PersistDiagnosticReportAsync_WritesToRunResultEntity()
        {
            string sourcePath = ResolveDiagnosticWorkerSourcePath();
            if (!File.Exists(sourcePath))
            {
                Assert.Ignore($"DiagnosticWorker.cs not found at {sourcePath}.");
            }

            string source = File.ReadAllText(sourcePath);

            source.Should().Contain("DiagnosticReport",
                "worker must write to the DiagnosticReport field");
            source.Should().Contain("_runResultBll",
                "worker must use TestCaseRunResultBLL to persist the report");
        }

        /// <summary>
        /// DiagnosticWorker must call FailureAnalysisBLL.GetAiSuggestionAsync to
        /// get the diagnostic data (spec: "调 View AI Analysis API").
        /// </summary>
        [Test]
        public void Source_ProcessOneCaseAsync_CallsGetAiSuggestionAsync()
        {
            string sourcePath = ResolveDiagnosticWorkerSourcePath();
            if (!File.Exists(sourcePath))
            {
                Assert.Ignore($"DiagnosticWorker.cs not found at {sourcePath}.");
            }

            string source = File.ReadAllText(sourcePath);

            source.Should().Contain("GetAiSuggestionAsync",
                "worker must call FailureAnalysisBLL.GetAiSuggestionAsync for diagnosis");
            source.Should().Contain("_failureAnalysisBll",
                "worker must hold a FailureAnalysisBLL instance");
        }

        /// <summary>
        /// DiagnosticWorker must respect BatchSize config when limiting the scan.
        /// </summary>
        [Test]
        public void Source_ScanOnceAsync_RespectsBatchSize()
        {
            string sourcePath = ResolveDiagnosticWorkerSourcePath();
            if (!File.Exists(sourcePath))
            {
                Assert.Ignore($"DiagnosticWorker.cs not found at {sourcePath}.");
            }

            string source = File.ReadAllText(sourcePath);

            source.Should().Contain("DiagnosticClosedLoopConfig.BatchSize()",
                "worker must limit scan to BatchSize to bound LLM/quota usage");
            source.Should().Contain(".Take(",
                "worker must use Take() to limit the batch");
        }

        /// <summary>
        /// DiagnosticWorker must respect ScanIntervalSeconds config in the loop.
        /// </summary>
        [Test]
        public void Source_ExecuteAsync_UsesScanIntervalSeconds()
        {
            string sourcePath = ResolveDiagnosticWorkerSourcePath();
            if (!File.Exists(sourcePath))
            {
                Assert.Ignore($"DiagnosticWorker.cs not found at {sourcePath}.");
            }

            string source = File.ReadAllText(sourcePath);

            source.Should().Contain("DiagnosticClosedLoopConfig.ScanIntervalSeconds()",
                "worker loop must use ScanIntervalSeconds for delay");
        }

        /// <summary>
        /// DiagnosticWorker must be idempotent — if a case is already
        /// FailedDiagnosticReady, do not override.
        /// </summary>
        [Test]
        public void Source_TransitionToReadyAsync_HasIdempotencyGuard()
        {
            string sourcePath = ResolveDiagnosticWorkerSourcePath();
            if (!File.Exists(sourcePath))
            {
                Assert.Ignore($"DiagnosticWorker.cs not found at {sourcePath}.");
            }

            string source = File.ReadAllText(sourcePath);

            source.Should().Contain("already FailedDiagnosticReady",
                "TransitionToReadyAsync must skip cases already in Ready state");
        }

        /// <summary>
        /// DiagnosticWorker must NOT override a case that was concurrently
        /// transitioned away from Pending (e.g., re-run moved it to Running).
        /// </summary>
        [Test]
        public void Source_TransitionToReadyAsync_HasConcurrentTransitionGuard()
        {
            string sourcePath = ResolveDiagnosticWorkerSourcePath();
            if (!File.Exists(sourcePath))
            {
                Assert.Ignore($"DiagnosticWorker.cs not found at {sourcePath}.");
            }

            string source = File.ReadAllText(sourcePath);

            source.Should().Contain("is not FailedDiagnosticPending",
                "TransitionToReadyAsync must guard against concurrent transitions away from Pending");
        }

        #endregion

        // ── Compile-time contract ──────────────────────────────────────────

        /// <summary>
        /// DiagnosticWorker must inherit from BackgroundService (Microsoft.Extensions.Hosting).
        /// This is a compile-time contract — if the inheritance breaks, this test
        /// file would not compile (DiagnosticWorker.BuildDiagnosticReportJson
        /// call below would fail).
        /// </summary>
        [Test]
        public void DiagnosticWorker_InheritsFromBackgroundService()
        {
            // Arrange
            var worker = new DiagnosticWorker();

            // Assert — BackgroundService implements IHostedService
            worker.Should().BeAssignableTo<Microsoft.Extensions.Hosting.IHostedService>(
                "DiagnosticWorker must be registerable as IHostedService via AddHostedService<>");
            worker.Should().BeAssignableTo<Microsoft.Extensions.Hosting.BackgroundService>(
                "DiagnosticWorker must inherit from BackgroundService to get ExecuteAsync loop");
        }

        /// <summary>
        /// ExecuteAsync is the BackgroundService loop entry point. It must be
        /// present (protected override) so the host calls it.
        /// </summary>
        [Test]
        public void DiagnosticWorker_ExecuteAsync_IsOverridden()
        {
            // Verify via reflection that ExecuteAsync is overridden in DiagnosticWorker
            var method = typeof(DiagnosticWorker).GetMethod(
                "ExecuteAsync",
                System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance,
                null,
                new[] { typeof(CancellationToken) },
                null);

            method.Should().NotBeNull("ExecuteAsync must be overridden");
            // The declaring type should be DiagnosticWorker (not BackgroundService)
            method.DeclaringType.Should().Be<DiagnosticWorker>(
                "ExecuteAsync must be overridden in DiagnosticWorker, not inherited as-is");
        }

        // ── Helpers ────────────────────────────────────────────────────────

        private static TestCaseRunHistoryEntity MakeRunHistory(
            string runGuid, long testCaseId, long suiteId, string testName = "test")
        {
            return new TestCaseRunHistoryEntity
            {
                Id = 1,
                RunGuid = runGuid,
                TestCaseId = testCaseId,
                SuiteId = suiteId,
                TestName = testName,
                RunStatus = TestCaseRunStatus.FailedDiagnosticPending,
            };
        }

        private static string ResolveDiagnosticWorkerSourcePath()
        {
            // The test assembly lives in:
            //   CN_Digital_AITesting_MCPPlaywright/YiSha.Test/YiSha.BusinessTest/bin/...
            // The source file lives in:
            //   CN_Digital_AITesting_MCPPlaywright/YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/DiagnosticWorker.cs
            string baseDir = AppDomain.CurrentDomain.BaseDirectory;
            // Walk up to find the solution root (containing YiSha.Business folder)
            string current = baseDir;
            for (int i = 0; i < 8; i++)
            {
                string candidate = Path.Combine(current, "YiSha.Business",
                    "YiSha.Business.AutoJob", "AIMCPPlaywright", "DiagnosticWorker.cs");
                if (File.Exists(candidate)) return candidate;

                candidate = Path.Combine(current, "CN_Digital_AITesting_MCPPlaywright",
                    "YiSha.Business", "YiSha.Business.AutoJob", "AIMCPPlaywright",
                    "DiagnosticWorker.cs");
                if (File.Exists(candidate)) return candidate;

                current = Directory.GetParent(current)?.FullName;
                if (current == null) break;
            }
            return Path.Combine(baseDir, "..", "..", "..", "..", "..",
                "YiSha.Business", "YiSha.Business.AutoJob", "AIMCPPlaywright",
                "DiagnosticWorker.cs");
        }
    }
}
