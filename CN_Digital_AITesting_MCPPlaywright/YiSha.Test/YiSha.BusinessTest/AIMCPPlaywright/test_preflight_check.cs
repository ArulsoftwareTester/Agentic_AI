using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Business.AutoJob.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P1-PreFlight: Unit tests for PreFlight connectivity check and defer logic.
    ///
    /// Context:
    ///   PostTestCaseToAIAgentJob.PreFlightCheckAsync probes DB, MCP, and LLM
    ///   reachability before launching ExecuteViaOrchestrator. If any probe
    ///   fails, the case is deferred (RunStatus=Deferred) and retried on the
    ///   next AutoJob tick, up to MAX_DEFER_ATTEMPTS (3). This prevents
    ///   transient infrastructure failures from permanently marking cases
    ///   as Failure.
    ///
    ///   Evidence: 17/31 cases in a recent batch were marked Failure with
    ///   generic "PreExec error" messages because DB timeouts propagated
    ///   to the outer catch block. PreFlight defers these cases instead.
    ///
    /// Test approach:
    ///   PostTestCaseToAIAgentJob uses field-injected BLLs (not DI), so
    ///   PreFlightCheckAsync (which makes real HTTP/DB calls) cannot be
    ///   unit tested via mock injection. Instead, the pure decision logic
    ///   is extracted into EvaluatePreFlightResult (mirroring the
    ///   ShouldSkipExecuteViaOrchestrator pattern from P8-Fix-DoubleRun).
    ///   These tests cover the decision matrix + PreFlightResult semantics.
    ///
    /// Decision matrix (EvaluatePreFlightResult):
    ///   PreFlight passes (or null) → (shouldDefer=false, shouldFail=false)
    ///   PreFlight fails, newCount < max  → (shouldDefer=true,  shouldFail=false)
    ///   PreFlight fails, newCount >= max → (shouldDefer=false, shouldFail=true)
    ///
    /// Wiring (in PostTestCaseToAI):
    ///   shouldDefer=true  → RunStatus=Deferred, RunResult unchanged
    ///   shouldFail=true   → RunStatus=Finished, RunResult=Failure
    ///   (both false)      → proceed to ExecuteViaOrchestrator
    /// </summary>
    [TestFixture]
    public class PreFlightCheckTests
    {
        private const int MAX_DEFERS = 3;

        #region PreFlightResult semantics

        [Test]
        public void PreFlightResult_AllOk_True_When_All_Probes_Pass()
        {
            var result = new PreFlightResult { DbOk = true, McpOk = true, LlmOk = true };
            result.AllOk.Should().BeTrue("all three probes passed");
            result.FailureReason.Should().BeEmpty("no failures to report");
        }

        [Test]
        public void PreFlightResult_AllOk_False_When_Any_Probe_Fails()
        {
            var dbOnly = new PreFlightResult { DbOk = false, McpOk = true, LlmOk = true };
            var mcpOnly = new PreFlightResult { DbOk = true, McpOk = false, LlmOk = true };
            var llmOnly = new PreFlightResult { DbOk = true, McpOk = true, LlmOk = false };

            dbOnly.AllOk.Should().BeFalse("DB probe failed");
            mcpOnly.AllOk.Should().BeFalse("MCP probe failed");
            llmOnly.AllOk.Should().BeFalse("LLM probe failed");
        }

        [Test]
        public void PreFlightResult_FailureReason_Aggregates_All_Failures()
        {
            var result = new PreFlightResult
            {
                DbOk = false,
                McpOk = false,
                LlmOk = true,
                FailureReason = "DB: SqlTimeoutException: timeout; MCP: HttpRequestException: connection refused"
            };
            result.FailureReason.Should().Contain("DB:");
            result.FailureReason.Should().Contain("MCP:");
            result.FailureReason.Should().NotContain("LLM:", "LLM probe passed");
        }

        #endregion

        #region Required test: DB timeout defers case

        [Test]
        public void test_preflight_db_timeout_defers_case()
        {
            /* Scenario: DB probe timed out (SELECT 1 exceeded 5s command timeout).
             * Expected: case is deferred (RunStatus=Deferred), NOT marked Failure.
             *
             * The PreFlightCheckAsync catch block sets DbOk=false with a reason
             * like "DB: SqlException: Execution Timeout Expired". The wiring code
             * calls EvaluatePreFlightResult which returns shouldDefer=true
             * (first failure, deferCount=1 < MAX_DEFERS=3). The case is set to
             * RunStatus=Deferred and retried on the next AutoJob tick. */

            // Arrange — simulate DB timeout probe result
            var preFlight = new PreFlightResult
            {
                DbOk = false,
                McpOk = true,
                LlmOk = true,
                FailureReason = "DB: SqlException: Execution Timeout Expired"
            };

            // Act — first failure (currentDeferCount=0)
            var (shouldDefer, shouldFail, newDeferCount) =
                PostTestCaseToAIAgentJob.EvaluatePreFlightResult(preFlight, 0, MAX_DEFERS);

            // Assert — defer, not fail
            shouldDefer.Should().BeTrue("DB timeout is transient — defer for retry");
            shouldFail.Should().BeFalse("first failure should not mark as Failure");
            newDeferCount.Should().Be(1, "defer count incremented from 0 to 1");

            // Simulate wiring: shouldDefer=true → RunStatus=Deferred
            var expectedRunStatus = shouldFail ? TestCaseRunStatus.Finished : TestCaseRunStatus.Deferred;
            expectedRunStatus.Should().Be(TestCaseRunStatus.Deferred,
                "DB timeout on first attempt should defer the case, not mark it Finished");
        }

        #endregion

        #region Required test: MCP unreachable defers case

        [Test]
        public void test_preflight_mcp_unreachable_defers_case()
        {
            /* Scenario: MCP Server (port 8002) is unreachable (process crashed,
             * not started, or network partition).
             * Expected: case is deferred (RunStatus=Deferred), NOT marked Failure.
             *
             * The PreFlightCheckAsync catch block sets McpOk=false with a reason
             * like "MCP: HttpRequestException: No connection could be made". */

            // Arrange — simulate MCP unreachable probe result
            var preFlight = new PreFlightResult
            {
                DbOk = true,
                McpOk = false,
                LlmOk = true,
                FailureReason = "MCP: HttpRequestException: No connection could be made because the target machine actively refused it"
            };

            // Act — first failure (currentDeferCount=0)
            var (shouldDefer, shouldFail, newDeferCount) =
                PostTestCaseToAIAgentJob.EvaluatePreFlightResult(preFlight, 0, MAX_DEFERS);

            // Assert — defer, not fail
            shouldDefer.Should().BeTrue("MCP unreachable is transient — defer for retry");
            shouldFail.Should().BeFalse("first failure should not mark as Failure");
            newDeferCount.Should().Be(1, "defer count incremented from 0 to 1");

            // Simulate wiring: shouldDefer=true → RunStatus=Deferred
            var expectedRunStatus = shouldFail ? TestCaseRunStatus.Finished : TestCaseRunStatus.Deferred;
            expectedRunStatus.Should().Be(TestCaseRunStatus.Deferred,
                "MCP unreachable on first attempt should defer the case");
        }

        #endregion

        #region Required test: PreFlight passes → proceeds to submit

        [Test]
        public void test_preflight_passes_proceeds_to_submit()
        {
            /* Scenario: All three probes (DB, MCP, LLM) pass.
             * Expected: case proceeds to ExecuteViaOrchestrator (the modern
             * equivalent of PreExec_SubmitWorkflow).
             *
             * EvaluatePreFlightResult returns (shouldDefer=false, shouldFail=false),
             * meaning the wiring code does NOT set RunStatus=Deferred or
             * RunStatus=Finished. Instead it falls through to the Task.Run block
             * that launches ExecuteViaOrchestrator. */

            // Arrange — all probes pass
            var preFlight = new PreFlightResult
            {
                DbOk = true,
                McpOk = true,
                LlmOk = true,
                FailureReason = ""
            };

            // Act
            var (shouldDefer, shouldFail, newDeferCount) =
                PostTestCaseToAIAgentJob.EvaluatePreFlightResult(preFlight, 0, MAX_DEFERS);

            // Assert — proceed to execution (no defer, no fail)
            shouldDefer.Should().BeFalse("all probes passed — proceed to execution");
            shouldFail.Should().BeFalse("all probes passed — no failure");
            newDeferCount.Should().Be(0, "defer count unchanged when PreFlight passes");

            // Simulate wiring: shouldDefer=false && shouldFail=false → proceed to ExecuteViaOrchestrator
            bool proceedsToSubmit = !shouldDefer && !shouldFail;
            proceedsToSubmit.Should().BeTrue(
                "when all probes pass, the case proceeds to ExecuteViaOrchestrator (SubmitWorkflow equivalent)");
        }

        #endregion

        #region Required test: Max defers marks failure

        [Test]
        public void test_preflight_max_defers_marks_failure()
        {
            /* Scenario: PreFlight has failed 3 consecutive times (MAX_DEFER_ATTEMPTS=3).
             * Expected: case is marked RunStatus=Finished, RunResult=Failure.
             *
             * Timeline:
             *   Attempt 1: currentDeferCount=0 → newCount=1 < 3 → defer
             *   Attempt 2: currentDeferCount=1 → newCount=2 < 3 → defer
             *   Attempt 3: currentDeferCount=2 → newCount=3 >= 3 → FAIL
             *
             * The wiring code also clears the defer count (TryRemove) when
             * shouldFail=true, so the case starts fresh if manually retried. */

            // Arrange — DB still down after 2 prior defers
            var preFlight = new PreFlightResult
            {
                DbOk = false,
                McpOk = true,
                LlmOk = true,
                FailureReason = "DB: SqlException: Execution Timeout Expired"
            };

            // Act — third attempt (currentDeferCount=2 → newCount=3 >= MAX_DEFERS=3)
            var (shouldDefer, shouldFail, newDeferCount) =
                PostTestCaseToAIAgentJob.EvaluatePreFlightResult(preFlight, 2, MAX_DEFERS);

            // Assert — fail, not defer
            shouldDefer.Should().BeFalse("max defers reached — stop retrying");
            shouldFail.Should().BeTrue("3 consecutive failures → mark as Failure");
            newDeferCount.Should().Be(3, "defer count incremented to 3 (the threshold)");

            // Simulate wiring: shouldFail=true → RunStatus=Finished, RunResult=Failure
            var expectedRunStatus = shouldFail ? TestCaseRunStatus.Finished : TestCaseRunStatus.Deferred;
            var expectedRunResult = shouldFail ? TestCaseRunResult.Failure : TestCaseRunResult.NotRun;
            expectedRunStatus.Should().Be(TestCaseRunStatus.Finished,
                "max defers reached → case is marked Finished (give up)");
            expectedRunResult.Should().Be(TestCaseRunResult.Failure,
                "max defers reached → case is marked Failure");
        }

        #endregion

        #region Edge cases — defer count boundary

        [Test]
        public void EvaluatePreFlightResult_SecondFailure_StillDefers()
        {
            // Arrange — second failure (currentDeferCount=1 → newCount=2 < 3)
            var preFlight = new PreFlightResult
            {
                DbOk = false,
                McpOk = false,
                LlmOk = true,
                FailureReason = "DB: timeout; MCP: connection refused"
            };

            // Act
            var (shouldDefer, shouldFail, newDeferCount) =
                PostTestCaseToAIAgentJob.EvaluatePreFlightResult(preFlight, 1, MAX_DEFERS);

            // Assert — still deferring (2 < 3)
            shouldDefer.Should().BeTrue("second failure still under max — defer");
            shouldFail.Should().BeFalse("second failure should not mark as Failure");
            newDeferCount.Should().Be(2);
        }

        [Test]
        public void EvaluatePreFlightResult_NullPreFlight_ProceedsToExecution()
        {
            // Arrange — null PreFlight (shouldn't happen in practice, but defensive)
            PreFlightResult preFlight = null;

            // Act
            var (shouldDefer, shouldFail, newDeferCount) =
                PostTestCaseToAIAgentJob.EvaluatePreFlightResult(preFlight, 0, MAX_DEFERS);

            // Assert — null treated as pass
            shouldDefer.Should().BeFalse("null PreFlight = not run = proceed");
            shouldFail.Should().BeFalse("null PreFlight = not run = no failure");
            newDeferCount.Should().Be(0, "defer count unchanged for null PreFlight");
        }

        [Test]
        public void EvaluatePreFlightResult_AllThreeProbesFail_FirstAttempt_Defers()
        {
            // Arrange — all infrastructure down simultaneously
            var preFlight = new PreFlightResult
            {
                DbOk = false,
                McpOk = false,
                LlmOk = false,
                FailureReason = "DB: timeout; MCP: refused; LLM: timeout"
            };

            // Act — first attempt
            var (shouldDefer, shouldFail, newDeferCount) =
                PostTestCaseToAIAgentJob.EvaluatePreFlightResult(preFlight, 0, MAX_DEFERS);

            // Assert — defer (all three down, but first attempt)
            shouldDefer.Should().BeTrue("first failure even with all probes down → defer");
            shouldFail.Should().BeFalse("first failure should not immediately fail");
            newDeferCount.Should().Be(1);
        }

        [Test]
        public void EvaluatePreFlightResult_LlmOnlyFailure_FirstAttempt_Defers()
        {
            // Arrange — only LLM endpoint unreachable (DB and MCP fine)
            var preFlight = new PreFlightResult
            {
                DbOk = true,
                McpOk = true,
                LlmOk = false,
                FailureReason = "LLM: HttpRequestException: connection timed out"
            };

            // Act
            var (shouldDefer, shouldFail, newDeferCount) =
                PostTestCaseToAIAgentJob.EvaluatePreFlightResult(preFlight, 0, MAX_DEFERS);

            // Assert — defer (LLM unreachable is transient)
            shouldDefer.Should().BeTrue("LLM unreachable → defer for retry");
            shouldFail.Should().BeFalse();
            newDeferCount.Should().Be(1);
        }

        #endregion

        #region Full defer cycle — 3 consecutive failures

        [Test]
        public void EvaluatePreFlightResult_FullDeferCycle_Defer_Defer_Fail()
        {
            /* Full lifecycle simulation: PreFlight fails 3 times in a row.
             *   Tick 1: count=0 → newCount=1 < 3 → defer
             *   Tick 2: count=1 → newCount=2 < 3 → defer
             *   Tick 3: count=2 → newCount=3 >= 3 → fail
             *
             * This mirrors the _deferCountByTestCaseId.AddOrUpdate behavior in
             * PostTestCaseToAI: each tick increments the count, and on the 3rd
             * failure the case is marked Finished+Failure. */

            var preFlight = new PreFlightResult
            {
                DbOk = false,
                McpOk = true,
                LlmOk = true,
                FailureReason = "DB: SqlException: timeout"
            };

            // Tick 1
            var r1 = PostTestCaseToAIAgentJob.EvaluatePreFlightResult(preFlight, 0, MAX_DEFERS);
            r1.shouldDefer.Should().BeTrue("tick 1: defer");
            r1.shouldFail.Should().BeFalse();
            r1.newDeferCount.Should().Be(1);

            // Tick 2 (use newDeferCount from tick 1 as currentDeferCount)
            var r2 = PostTestCaseToAIAgentJob.EvaluatePreFlightResult(preFlight, r1.newDeferCount, MAX_DEFERS);
            r2.shouldDefer.Should().BeTrue("tick 2: defer");
            r2.shouldFail.Should().BeFalse();
            r2.newDeferCount.Should().Be(2);

            // Tick 3 (use newDeferCount from tick 2 as currentDeferCount)
            var r3 = PostTestCaseToAIAgentJob.EvaluatePreFlightResult(preFlight, r2.newDeferCount, MAX_DEFERS);
            r3.shouldDefer.Should().BeFalse("tick 3: stop deferring");
            r3.shouldFail.Should().BeTrue("tick 3: mark as Failure");
            r3.newDeferCount.Should().Be(3);
        }

        #endregion

        #region PreFlight passes after prior defers — count should clear

        [Test]
        public void EvaluatePreFlightResult_PreFlightPasses_DoesNotChangeDeferCount()
        {
            /* When PreFlight passes after prior defers, EvaluatePreFlightResult
             * returns the unchanged currentDeferCount. The wiring code separately
             * clears the defer count via TryRemove when PreFlight passes.
             *
             * This test verifies the pure function doesn't reset the count
             * (that's the caller's responsibility). */

            var passingPreFlight = new PreFlightResult
            {
                DbOk = true,
                McpOk = true,
                LlmOk = true,
                FailureReason = ""
            };

            // Simulate: 2 prior defers, now PreFlight passes
            var (shouldDefer, shouldFail, newDeferCount) =
                PostTestCaseToAIAgentJob.EvaluatePreFlightResult(passingPreFlight, 2, MAX_DEFERS);

            shouldDefer.Should().BeFalse("PreFlight passed — proceed");
            shouldFail.Should().BeFalse("PreFlight passed — no failure");
            newDeferCount.Should().Be(2, "pure function does not reset count; caller clears via TryRemove");
        }

        #endregion
    }
}
