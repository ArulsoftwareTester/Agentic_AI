using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using FluentAssertions;
using Moq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Phase 3 Task 14 unit tests: verify the auto-invoke View AI Analysis hook on step failure.
    ///
    /// Tests target OrchestratorStepExecutor.InvokeAutoAiSuggestionAsync directly (internal method,
    /// InternalsVisibleTo YiSha.BusinessTest). A mocked FailureAnalysisBLL (GetAiSuggestionAsync is
    /// virtual) provides controlled AI suggestions, and a mocked DebugInfoBLL (SaveDebugInfoAsync is
    /// virtual) captures the written DebugInfoEntry for assertion.
    ///
    /// Spec: harness-business-driven-pipeline Phase 3 Task 14.1-14.5
    ///
    /// Test categories:
    ///   A. SubTask 14.2 — ai_suggestion written to DebugInfoEntity (Category=AutoHeal, Severity=Info)
    ///   B. SubTask 14.3 — "re-record" → semantic_extender marker
    ///   C. SubTask 14.4 — "locator" → locator_extender marker
    ///   D. No-marker suggestion — entry written without extender
    ///   E. Null/empty AI result — no DebugInfo write (graceful no-op)
    ///   F. GetAiSuggestionAsync throws — exception swallowed, no DebugInfo write (non-blocking)
    /// </summary>
    [TestFixture]
    public class OrchestratorStepExecutorAutoAiSuggestionTests
    {
        private Mock<FailureAnalysisBLL> _failureAnalysisMock;
        private Mock<DebugInfoBLL> _debugMock;
        private DebugInfoEntry _capturedEntry;
        private bool _saveDebugInfoCalled;

        [SetUp]
        public void Setup()
        {
            _failureAnalysisMock = new Mock<FailureAnalysisBLL>(MockBehavior.Loose);
            _debugMock = new Mock<DebugInfoBLL>(MockBehavior.Loose);
            _capturedEntry = null;
            _saveDebugInfoCalled = false;

            _debugMock
                .Setup(d => d.SaveDebugInfoAsync(
                    It.IsAny<long>(), It.IsAny<List<DebugInfoEntry>>(), It.IsAny<string>()))
                .Callback<long, List<DebugInfoEntry>, string>((suiteId, entries, runGuid) =>
                {
                    _saveDebugInfoCalled = true;
                    _capturedEntry = entries.FirstOrDefault();
                })
                .Returns(Task.CompletedTask);
        }

        /// <summary>
        /// Creates an OrchestratorStepExecutor via the internal constructor, injecting the mocked
        /// FailureAnalysisBLL and DebugInfoBLL. Other dependencies are null — InvokeAutoAiSuggestionAsync
        /// only touches _failureAnalysisBll and _debugBll.
        /// </summary>
        private OrchestratorStepExecutor CreateExecutor()
        {
            return new OrchestratorStepExecutor(
                mcpService: null,
                openAiService: null,
                resultService: null,
                executionTraceBll: null,
                debugBll: _debugMock.Object,
                webApiBaseUrl: null,
                capabilityGapBll: null,
                failureAnalysisBll: _failureAnalysisMock.Object);
        }

        private static TData<AiAnalysisResult> BuildAiResult(string quickFix, string whatFailed = "what", string whyItFailed = "why")
        {
            return new TData<AiAnalysisResult>
            {
                Tag = 1,
                Data = new AiAnalysisResult
                {
                    WhatFailed = whatFailed,
                    WhyItFailed = whyItFailed,
                    QuickFix = quickFix
                }
            };
        }

        // ──────────────────────────────────────────────────────────────────
        // A. SubTask 14.2 — ai_suggestion written to DebugInfoEntity (AutoHeal / Info)
        // ──────────────────────────────────────────────────────────────────

        [Test]
        public async Task A1_InvokeAutoAiSuggestion_WritesAutoHealCategoryEntry()
        {
            _failureAnalysisMock
                .Setup(f => f.GetAiSuggestionAsync(It.IsAny<long>(), It.IsAny<long>()))
                .ReturnsAsync(BuildAiResult("Fix the step"));

            var executor = CreateExecutor();
            await executor.InvokeAutoAiSuggestionAsync(
                testCaseId: 1001, suiteId: 200, stepNo: 3,
                stepExpectation: "visible", scriptError: "timeout", runGuid: "guid-ai-1");

            _saveDebugInfoCalled.Should().BeTrue("AutoHeal DebugInfo entry must be written on step failure");
            _capturedEntry.Should().NotBeNull();
            _capturedEntry.Category.Should().Be("AutoHeal",
                "SubTask 14.2: AI suggestion must use Category=AutoHeal");
            _capturedEntry.Severity.Should().Be(0,
                "AI suggestion is diagnostic (Info), not an error");
        }

        [Test]
        public async Task A2_InvokeAutoAiSuggestion_UsesQuickFixAsSuggestionText()
        {
            _failureAnalysisMock
                .Setup(f => f.GetAiSuggestionAsync(It.IsAny<long>(), It.IsAny<long>()))
                .ReturnsAsync(BuildAiResult(quickFix: "Use a more specific selector", whatFailed: "wf", whyItFailed: "wf-why"));

            var executor = CreateExecutor();
            await executor.InvokeAutoAiSuggestionAsync(
                testCaseId: 1001, suiteId: 200, stepNo: 3,
                stepExpectation: "visible", scriptError: "err", runGuid: "guid-ai-2");

            _capturedEntry.Suggestion.Should().Contain("more specific selector",
                "QuickFix is the preferred suggestion field");
            _capturedEntry.Message.Should().Contain("more specific selector");
            _capturedEntry.Detail.Should().Contain("WhatFailed: wf");
            _capturedEntry.Detail.Should().Contain("WhyItFailed: wf-why");
        }

        [Test]
        public async Task A3_InvokeAutoAiSuggestion_PersistsStepContextFields()
        {
            _failureAnalysisMock
                .Setup(f => f.GetAiSuggestionAsync(It.IsAny<long>(), It.IsAny<long>()))
                .ReturnsAsync(BuildAiResult("fix"));

            var executor = CreateExecutor();
            await executor.InvokeAutoAiSuggestionAsync(
                testCaseId: 4242, suiteId: 99, stepNo: 7,
                stepExpectation: "expected-val", scriptError: "script-failed", runGuid: "guid-ai-3");

            _capturedEntry.TestCaseId.Should().Be(4242);
            _capturedEntry.StepNo.Should().Be(7);
            _capturedEntry.ExpectedValue.Should().Be("expected-val");
            _capturedEntry.ActualValue.Should().Contain("script-failed");
        }

        // ──────────────────────────────────────────────────────────────────
        // B. SubTask 14.3 — "re-record" → semantic_extender
        // ──────────────────────────────────────────────────────────────────

        [Test]
        public async Task B1_InvokeAutoAiSuggestion_ReRecordSuggestion_MarksSemanticExtender()
        {
            _failureAnalysisMock
                .Setup(f => f.GetAiSuggestionAsync(It.IsAny<long>(), It.IsAny<long>()))
                .ReturnsAsync(BuildAiResult("Please re-record the step to capture the correct action"));

            var executor = CreateExecutor();
            await executor.InvokeAutoAiSuggestionAsync(
                testCaseId: 1, suiteId: 1, stepNo: 1,
                stepExpectation: "", scriptError: "err", runGuid: "guid-b1");

            _capturedEntry.ProviderTestCaseName.Should().Be("semantic_extender",
                "SubTask 14.3: suggestion containing 're-record' must mark step for semantic_extender");
        }

        [Test]
        public async Task B2_InvokeAutoAiSuggestion_ReRecordCaseInsensitive_MarksSemanticExtender()
        {
            _failureAnalysisMock
                .Setup(f => f.GetAiSuggestionAsync(It.IsAny<long>(), It.IsAny<long>()))
                .ReturnsAsync(BuildAiResult("Re-Record this step again"));

            var executor = CreateExecutor();
            await executor.InvokeAutoAiSuggestionAsync(
                testCaseId: 1, suiteId: 1, stepNo: 1,
                stepExpectation: "", scriptError: "err", runGuid: "guid-b2");

            _capturedEntry.ProviderTestCaseName.Should().Be("semantic_extender",
                "'re-record' match must be case-insensitive");
        }

        // ──────────────────────────────────────────────────────────────────
        // C. SubTask 14.4 — "locator" → locator_extender
        // ──────────────────────────────────────────────────────────────────

        [Test]
        public async Task C1_InvokeAutoAiSuggestion_LocatorSuggestion_MarksLocatorExtender()
        {
            _failureAnalysisMock
                .Setup(f => f.GetAiSuggestionAsync(It.IsAny<long>(), It.IsAny<long>()))
                .ReturnsAsync(BuildAiResult("Update the locator to use a more specific CSS selector"));

            var executor = CreateExecutor();
            await executor.InvokeAutoAiSuggestionAsync(
                testCaseId: 1, suiteId: 1, stepNo: 2,
                stepExpectation: "", scriptError: "err", runGuid: "guid-c1");

            _capturedEntry.ProviderTestCaseName.Should().Be("locator_extender",
                "SubTask 14.4: suggestion containing 'locator' must mark step for locator_extender");
        }

        // ──────────────────────────────────────────────────────────────────
        // D. No-marker suggestion — entry written without extender
        // ──────────────────────────────────────────────────────────────────

        [Test]
        public async Task D1_InvokeAutoAiSuggestion_NoMarkerSuggestion_NoExtenderMarker()
        {
            _failureAnalysisMock
                .Setup(f => f.GetAiSuggestionAsync(It.IsAny<long>(), It.IsAny<long>()))
                .ReturnsAsync(BuildAiResult("Wait for the page to load completely"));

            var executor = CreateExecutor();
            await executor.InvokeAutoAiSuggestionAsync(
                testCaseId: 1, suiteId: 1, stepNo: 4,
                stepExpectation: "", scriptError: "err", runGuid: "guid-d1");

            _saveDebugInfoCalled.Should().BeTrue("entry is still written even without an extender marker");
            _capturedEntry.ProviderTestCaseName.Should().BeNull(
                "no extender marker when suggestion contains neither 're-record' nor 'locator'");
        }

        [Test]
        public async Task D2_InvokeAutoAiSuggestion_ReRecordTakesPrecedenceOverLocator()
        {
            /* Both keywords present — 're-record' is checked first (SubTask 14.3 before 14.4) */
            _failureAnalysisMock
                .Setup(f => f.GetAiSuggestionAsync(It.IsAny<long>(), It.IsAny<long>()))
                .ReturnsAsync(BuildAiResult("Re-record the step and fix the locator"));

            var executor = CreateExecutor();
            await executor.InvokeAutoAiSuggestionAsync(
                testCaseId: 1, suiteId: 1, stepNo: 5,
                stepExpectation: "", scriptError: "err", runGuid: "guid-d2");

            _capturedEntry.ProviderTestCaseName.Should().Be("semantic_extender",
                "when both keywords present, re-record (SubTask 14.3) takes precedence");
        }

        // ──────────────────────────────────────────────────────────────────
        // E. Null/empty AI result — no DebugInfo write (graceful no-op)
        // ──────────────────────────────────────────────────────────────────

        [Test]
        public async Task E1_InvokeAutoAiSuggestion_NullData_DoesNotWriteDebugInfo()
        {
            _failureAnalysisMock
                .Setup(f => f.GetAiSuggestionAsync(It.IsAny<long>(), It.IsAny<long>()))
                .ReturnsAsync(new TData<AiAnalysisResult> { Tag = 0, Data = null, Message = "no data" });

            var executor = CreateExecutor();
            await executor.InvokeAutoAiSuggestionAsync(
                testCaseId: 1, suiteId: 1, stepNo: 1,
                stepExpectation: "", scriptError: "err", runGuid: "guid-e1");

            _saveDebugInfoCalled.Should().BeFalse(
                "no DebugInfo write when GetAiSuggestionAsync returns null Data");
        }

        [Test]
        public async Task E2_InvokeAutoAiSuggestion_EmptySuggestionText_StillWritesEntry()
        {
            /* All suggestion fields null/empty → suggestionText="" → entry still written with empty text.
             * This is acceptable: the entry records that AI analysis was attempted. */
            _failureAnalysisMock
                .Setup(f => f.GetAiSuggestionAsync(It.IsAny<long>(), It.IsAny<long>()))
                .ReturnsAsync(new TData<AiAnalysisResult>
                {
                    Tag = 1,
                    Data = new AiAnalysisResult { WhatFailed = null, WhyItFailed = null, QuickFix = null }
                });

            var executor = CreateExecutor();
            await executor.InvokeAutoAiSuggestionAsync(
                testCaseId: 1, suiteId: 1, stepNo: 1,
                stepExpectation: "", scriptError: "err", runGuid: "guid-e2");

            _saveDebugInfoCalled.Should().BeTrue("entry written even with empty suggestion (records attempt)");
            _capturedEntry.ProviderTestCaseName.Should().BeNull("no extender for empty suggestion");
        }

        // ──────────────────────────────────────────────────────────────────
        // F. GetAiSuggestionAsync throws — exception swallowed (non-blocking)
        // ──────────────────────────────────────────────────────────────────

        [Test]
        public async Task F1_InvokeAutoAiSuggestion_GetAiSuggestionThrows_DoesNotPropagate()
        {
            _failureAnalysisMock
                .Setup(f => f.GetAiSuggestionAsync(It.IsAny<long>(), It.IsAny<long>()))
                .ThrowsAsync(new InvalidOperationException("DB connection lost"));

            var executor = CreateExecutor();

            /* Must NOT throw — AI suggestion failure must not block the main failure flow */
            Func<Task> act = async () => await executor.InvokeAutoAiSuggestionAsync(
                testCaseId: 1, suiteId: 1, stepNo: 1,
                stepExpectation: "", scriptError: "err", runGuid: "guid-f1");

            await act.Should().NotThrowAsync("AI suggestion failure must be swallowed (non-blocking)");
            _saveDebugInfoCalled.Should().BeFalse("no DebugInfo write when GetAiSuggestionAsync throws");
        }

        [Test]
        public async Task F2_InvokeAutoAiSuggestion_SaveDebugInfoThrows_DoesNotPropagate()
        {
            _failureAnalysisMock
                .Setup(f => f.GetAiSuggestionAsync(It.IsAny<long>(), It.IsAny<long>()))
                .ReturnsAsync(BuildAiResult("fix it"));
            _debugMock
                .Setup(d => d.SaveDebugInfoAsync(
                    It.IsAny<long>(), It.IsAny<List<DebugInfoEntry>>(), It.IsAny<string>()))
                .ThrowsAsync(new InvalidOperationException("DB write failed"));

            var executor = CreateExecutor();

            Func<Task> act = async () => await executor.InvokeAutoAiSuggestionAsync(
                testCaseId: 1, suiteId: 1, stepNo: 1,
                stepExpectation: "", scriptError: "err", runGuid: "guid-f2");

            await act.Should().NotThrowAsync("DebugInfo write failure must be swallowed (non-blocking)");
        }
    }
}
