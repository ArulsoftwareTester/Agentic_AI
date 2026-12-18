using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Net.Http;
using System.Reflection;
using System.Threading;
using System.Threading.Tasks;
using FluentAssertions;
using Moq;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Util.Model;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// P2-SideEffects unit tests: verify FireAndForgetAsync helper behavior and
    /// that all 11 user-invisible DB writes are wrapped in Task.Run.
    ///
    /// Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P2.
    ///
    /// Test categories:
    ///   A. FireAndForgetAsync behavior (10 tests)
    ///   B. Closure capture semantics (3 tests)
    ///   C. Concurrent / stress tests (4 tests)
    ///   D. Exception swallowing (4 tests)
    ///   E. Grep-based call site verification (5 tests)
    /// </summary>
    [TestFixture]
    public class OrchestratorStepExecutorFireAndForgetTests
    {
        private Mock<OrchestratorMcpService> _mcpMock;
        private Mock<OrchestratorOpenAiService> _openAiMock;
        private Mock<OrchestratorResultService> _resultMock;
        private Mock<ExecutionTraceBLL> _traceMock;

        [SetUp]
        public void Setup()
        {
            _mcpMock = new Mock<OrchestratorMcpService>(MockBehavior.Loose,
                "http://localhost:8000/api/mcp", (string)null);
            _openAiMock = new Mock<OrchestratorOpenAiService>(MockBehavior.Loose,
                new HttpClient { BaseAddress = new Uri("https://test.openai.com") },
                "key", "azure", "2024-12-01-preview", "gpt-4.1");
            _resultMock = new Mock<OrchestratorResultService>(null, null, null, null, null);
            _traceMock = new Mock<ExecutionTraceBLL>();
            _traceMock
                .Setup(t => t.WriteTraceAsync(
                    It.IsAny<string>(), It.IsAny<long>(), It.IsAny<long>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<DateTime?>(), It.IsAny<DateTime?>(),
                    It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<long?>()))
                .ReturnsAsync(new TData<string> { Tag = 1, Data = "trace" });
        }

        private OrchestratorStepExecutor CreateExecutor()
        {
            return new OrchestratorStepExecutor(
                _mcpMock.Object, _openAiMock.Object, _resultMock.Object, _traceMock.Object);
        }

        // ──────────────────────────────────────────────────────────────────
        // A. FireAndForgetAsync behavior
        // ──────────────────────────────────────────────────────────────────

        [Test]
        public async Task A1_FireAndForgetAsync_InvokesAction_Successfully()
        {
            var executor = CreateExecutor();
            var wasInvoked = false;

            var task = executor.FireAndForgetAsync(
                () => { wasInvoked = true; return Task.CompletedTask; },
                "TestOp");

            await task;
            wasInvoked.Should().BeTrue("action should be invoked by FireAndForgetAsync");
        }

        [Test]
        public async Task A2_FireAndForgetAsync_NullAction_ReturnsCompletedTask()
        {
            var executor = CreateExecutor();

            var task = executor.FireAndForgetAsync(null, "NullOp");

            task.Should().NotBeNull();
            task.IsCompleted.Should().BeTrue("null action should return Task.CompletedTask immediately");
            await task; // should not throw
        }

        [Test]
        public async Task A3_FireAndForgetAsync_AsyncAction_Completes()
        {
            var executor = CreateExecutor();
            var completionSignal = new TaskCompletionSource<bool>();
            var task = executor.FireAndForgetAsync(
                async () => { await completionSignal.Task; },
                "AsyncOp");

            task.IsCompleted.Should().BeFalse("should not be complete until inner task completes");
            completionSignal.SetResult(true);
            await task;
            task.IsCompleted.Should().BeTrue();
        }

        [Test]
        public async Task A4_FireAndForgetAsync_ReturnsTaskThatCanBeAwaited()
        {
            var executor = CreateExecutor();
            var invoked = 0;

            var task = executor.FireAndForgetAsync(
                () => { invoked++; return Task.CompletedTask; },
                "AwaitTest");

            await task; // awaiting should not throw
            invoked.Should().Be(1);
        }

        [Test]
        public async Task A5_FireAndForgetAsync_PreservesOperationNameInLog()
        {
            /* Spec verification: catch block should log "operationName background failed"
             * We can't easily intercept LogHelper (static NLog), but we verify the operation
             * name is passed through and used. Indirect verification via exception swallowing. */
            var executor = CreateExecutor();

            var task = executor.FireAndForgetAsync(
                () => throw new InvalidOperationException("test failure"),
                "CustomOpName");

            // Should NOT throw — exception swallowed
            Func<Task> act = async () => await task;
            await act.Should().NotThrowAsync("CustomOpName background failure should be swallowed");
        }

        // ──────────────────────────────────────────────────────────────────
        // B. Closure capture semantics
        // ──────────────────────────────────────────────────────────────────

        [Test]
        public async Task B1_Closure_CapturesLocalsByReference()
        {
            /* Verify the lambda captures local variables (deferred evaluation inside Task.Run). */
            var executor = CreateExecutor();
            var capturedValue = "initial";
            var taskCompletion = new TaskCompletionSource<bool>();

            var task = executor.FireAndForgetAsync(
                () =>
                {
                    capturedValue = "modified-inside-lambda";
                    taskCompletion.SetResult(true);
                    return Task.CompletedTask;
                },
                "ClosureTest");

            await task;
            capturedValue.Should().Be("modified-inside-lambda",
                "lambda should be able to modify captured locals");
        }

        [Test]
        public async Task B2_Closure_CapturesParameterValue()
        {
            /* Verify the lambda can read parameters captured at call time.
             * This is important for the production use case where FireAndForgetAsync
             * captures `runGuid`, `suiteId`, etc. */
            var executor = CreateExecutor();
            string capturedRunGuid = null;
            long capturedSuiteId = 0;

            var task = executor.FireAndForgetAsync(
                () =>
                {
                    capturedRunGuid = "guid-123";
                    capturedSuiteId = 999;
                    return Task.CompletedTask;
                },
                "CaptureTest");

            await task;
            capturedRunGuid.Should().Be("guid-123");
            capturedSuiteId.Should().Be(999);
        }

        [Test]
        public async Task B3_Closure_CanCallMockedTraceBll()
        {
            /* Verify the captured `_executionTraceBll` field works inside the lambda. */
            var executor = CreateExecutor();

            var task = executor.FireAndForgetAsync(
                () => _traceMock.Object.WriteTraceAsync(
                    "runGuid-1", 100, 200, "Phase_Test", "Success"),
                "WriteTrace");

            await task;
            _traceMock.Verify(
                t => t.WriteTraceAsync(
                    "runGuid-1", 100, 200, "Phase_Test", "Success",
                    It.IsAny<DateTime?>(), It.IsAny<DateTime?>(),
                    It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<long?>()),
                Times.Once,
                "captured _executionTraceBll should be invoked inside the lambda");
        }

        // ──────────────────────────────────────────────────────────────────
        // C. Concurrent / stress tests
        // ──────────────────────────────────────────────────────────────────

        [Test]
        public async Task C1_Concurrent_50Calls_AllComplete()
        {
            /* Spec verification: enqueue multiple trace writes, all complete,
             * no exception propagates to caller. */
            var executor = CreateExecutor();
            var invocationCount = 0;
            var tasks = new List<Task>(50);

            for (int i = 0; i < 50; i++)
            {
                int index = i; // capture for closure
                tasks.Add(executor.FireAndForgetAsync(
                    () => { Interlocked.Increment(ref invocationCount); return Task.CompletedTask; },
                    $"Concurrent_{index}"));
            }

            await Task.WhenAll(tasks);
            invocationCount.Should().Be(50, "all 50 concurrent calls should complete");
        }

        [Test]
        public async Task C2_Stress_100TraceWrites_AllComplete_NoExceptionPropagates()
        {
            /* Spec verification (exact match): "enqueue 100 trace writes, all complete,
             * no exception propagates to caller" */
            var executor = CreateExecutor();
            var tasks = new List<Task>(100);

            for (int i = 0; i < 100; i++)
            {
                tasks.Add(executor.FireAndForgetAsync(
                    () => _traceMock.Object.WriteTraceAsync(
                        $"guid-{i}", 1, 1, "Phase_Stress", "Success"),
                    "WriteTrace"));
            }

            // Should NOT throw — even if some fail, exceptions are swallowed
            Func<Task> act = async () => await Task.WhenAll(tasks);
            await act.Should().NotThrowAsync("no exception should propagate to caller");

            _traceMock.Verify(
                t => t.WriteTraceAsync(
                    It.IsAny<string>(), It.IsAny<long>(), It.IsAny<long>(),
                    It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<DateTime?>(), It.IsAny<DateTime?>(),
                    It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<long?>()),
                Times.Exactly(100),
                "all 100 trace writes should be invoked");
        }

        [Test]
        public async Task C3_Concurrent_MixedSuccessAndFailure_AllSwallowed()
        {
            /* Mix successful and failing actions — verify no exception propagates. */
            var executor = CreateExecutor();
            var tasks = new List<Task>();

            for (int i = 0; i < 50; i++)
            {
                int index = i;
                tasks.Add(executor.FireAndForgetAsync(
                    () => index % 2 == 0
                        ? Task.CompletedTask
                        : throw new Exception($"fail-{index}"),
                    $"Mixed_{index}"));
            }

            Func<Task> act = async () => await Task.WhenAll(tasks);
            await act.Should().NotThrowAsync(
                "even-numbered calls succeed, odd-numbered calls throw — all should be swallowed");
        }

        [Test]
        public async Task C4_Concurrent_ThreadSafeCounter()
        {
            /* Verify thread safety: multiple concurrent FireAndForgetAsync calls incrementing
             * a shared counter should produce the correct total (no lost updates). */
            var executor = CreateExecutor();
            var counter = 0;
            var tasks = new List<Task>(100);

            for (int i = 0; i < 100; i++)
            {
                tasks.Add(executor.FireAndForgetAsync(
                    () => { Interlocked.Increment(ref counter); return Task.CompletedTask; },
                    "Counter"));
            }

            await Task.WhenAll(tasks);
            counter.Should().Be(100, "Interlocked should ensure no lost updates");
        }

        // ──────────────────────────────────────────────────────────────────
        // D. Exception swallowing
        // ──────────────────────────────────────────────────────────────────

        [Test]
        public async Task D1_Exception_Sync_Thrown_Swallowed()
        {
            /* Action throws synchronously (e.g., before returning a Task). */
            var executor = CreateExecutor();

            var task = executor.FireAndForgetAsync(
                () => throw new InvalidOperationException("sync throw"),
                "SyncThrow");

            Func<Task> act = async () => await task;
            await act.Should().NotThrowAsync("sync exception should be caught and logged, not propagated");
        }

        [Test]
        public async Task D2_Exception_Async_Thrown_Swallowed()
        {
            /* Action throws asynchronously (inside async lambda). */
            var executor = CreateExecutor();

            var task = executor.FireAndForgetAsync(
                async () => { await Task.Yield(); throw new InvalidOperationException("async throw"); },
                "AsyncThrow");

            Func<Task> act = async () => await task;
            await act.Should().NotThrowAsync("async exception should be caught and logged, not propagated");
        }

        [Test]
        public async Task D3_Exception_NullReference_Swallowed()
        {
            /* Action throws NullReferenceException (common bug). */
            var executor = CreateExecutor();
            string nullString = null;

            var task = executor.FireAndForgetAsync(
                () => { int len = nullString.Length; return Task.CompletedTask; },
                "NullRef");

            Func<Task> act = async () => await task;
            await act.Should().NotThrowAsync("NullReferenceException should be swallowed");
        }

        [Test]
        public async Task D4_Exception_WithInnerException_Swallowed()
        {
            /* Action throws exception with nested inner exception. */
            var executor = CreateExecutor();

            var task = executor.FireAndForgetAsync(
                () => throw new Exception("outer",
                    new Exception("inner",
                        new InvalidOperationException("innermost"))),
                "NestedEx");

            Func<Task> act = async () => await task;
            await act.Should().NotThrowAsync("nested exception should be swallowed");
        }

        // ──────────────────────────────────────────────────────────────────
        // E. Grep-based call site verification (spec verification criteria 1-4)
        // ──────────────────────────────────────────────────────────────────

        private static readonly string StepExecutorPath =
            Path.Combine(
                AppDomain.CurrentDomain.BaseDirectory,
                "..", "..", "..", "..", "..",
                "YiSha.Business", "YiSha.Business", "AIMCPPlaywright", "Orchestrator",
                "OrchestratorStepExecutor.cs");

        private static string ReadStepExecutorSource()
        {
            // Resolve relative to test bin directory. Tests run in:
            //   CN_Digital_AITesting_MCPPlaywright\YiSha.Test\YiSha.BusinessTest\bin\Debug\net8.0
            // Source is at:
            //   CN_Digital_AITesting_MCPPlaywright\YiSha.Business\YiSha.Business\AIMCPPlaywright\Orchestrator\OrchestratorStepExecutor.cs
            var candidates = new[]
            {
                StepExecutorPath,
                Path.GetFullPath(Path.Combine(
                    AppDomain.CurrentDomain.BaseDirectory,
                    "..", "..", "..", "..", "..",
                    "YiSha.Business", "YiSha.Business", "AIMCPPlaywright", "Orchestrator",
                    "OrchestratorStepExecutor.cs")),
                Path.GetFullPath(Path.Combine(
                    AppDomain.CurrentDomain.BaseDirectory,
                    "..", "..", "..", "..", "..", "..",
                    "CN_Digital_AITesting_MCPPlaywright",
                    "YiSha.Business", "YiSha.Business", "AIMCPPlaywright", "Orchestrator",
                    "OrchestratorStepExecutor.cs")),
            };

            foreach (var path in candidates.Distinct())
            {
                if (File.Exists(path))
                {
                    return File.ReadAllText(path);
                }
            }

            // Try alternative search via Assembly location
            var asmDir = Path.GetDirectoryName(typeof(OrchestratorStepExecutor).Assembly.Location);
            for (int i = 0; i < 8; i++)
            {
                asmDir = Path.GetDirectoryName(asmDir);
                if (asmDir == null) break;
                var candidate = Path.Combine(asmDir,
                    "YiSha.Business", "YiSha.Business", "AIMCPPlaywright", "Orchestrator",
                    "OrchestratorStepExecutor.cs");
                if (File.Exists(candidate)) return File.ReadAllText(candidate);
                var upperCandidate = Path.Combine(asmDir,
                    "CN_Digital_AITesting_MCPPlaywright",
                    "YiSha.Business", "YiSha.Business", "AIMCPPlaywright", "Orchestrator",
                    "OrchestratorStepExecutor.cs");
                if (File.Exists(upperCandidate)) return File.ReadAllText(upperCandidate);
            }

            Assert.Fail($"Could not find OrchestratorStepExecutor.cs. Tried: {string.Join(", ", candidates)}");
            return null;
        }

        [Test]
        public void E1_WriteTraceAsync_All5CallSites_WrappedInFireAndForget()
        {
            /* Spec verification criterion #1:
             * "All `WriteTraceAsync` call sites wrapped in `Task.Run` (grep confirms 0 `await _executionTraceBll.WriteTraceAsync`)"
             *
             * Note: L1581 uses `executionTraceBll` (parameter, not field) — it's the final
             * end-of-case summary, intentionally NOT in the wrap list per spec. */
            var source = ReadStepExecutorSource();
            var lines = source.Split('\n');

            // Count `await _executionTraceBll.WriteTraceAsync` (should be 0 — all wrapped)
            // Exclude doc comments (/// prefix) which contain example usage
            var awaitCount = lines
                .Count(l => l.Contains("await _executionTraceBll.WriteTraceAsync")
                            && !l.TrimStart().StartsWith("///"));
            awaitCount.Should().Be(0,
                $"all 'await _executionTraceBll.WriteTraceAsync' should be wrapped (found {awaitCount} unwrapped)");

            // Count wrapped FireAndForget calls that contain WriteTraceAsync (exclude doc comments)
            var wrappedCount = lines
                .Count(l => l.Contains("FireAndForgetAsync(() => _executionTraceBll.WriteTraceAsync")
                            && !l.TrimStart().StartsWith("///"));
            wrappedCount.Should().Be(5,
                $"exactly 5 WriteTraceAsync call sites should be wrapped in FireAndForgetAsync (found {wrappedCount})");
        }

        [Test]
        public void E2_WriteStepDebugInfoAsync_AllCallSites_WrappedInFireAndForget()
        {
            /* Spec verification criterion #2 (part 1):
             * "All `WriteStepDebugInfoAsync` (user-invisible sites) wrapped in `Task.Run`"
             *
             * The method definitions (`private async Task WriteStepDebugInfoAsync`) are NOT
             * call sites — they're the method bodies. Originally 4 call sites; grew to 6
             * with the Task 2 diagnostic SOP paths (LLM fallback failed / script blocked /
             * fallback skipped). Every call site must stay wrapped — the count assertion
             * guards against accidental unwrapped additions. */
            var source = ReadStepExecutorSource();
            var lines = source.Split('\n');

            // Count `await WriteStepDebugInfoAsync` excluding method definitions and doc comments
            var awaitCallCount = lines
                .Count(l => l.Contains("await WriteStepDebugInfoAsync")
                            && !l.Contains("private async Task WriteStepDebugInfoAsync")
                            && !l.TrimStart().StartsWith("///"));
            awaitCallCount.Should().Be(0,
                $"all 'await WriteStepDebugInfoAsync' call sites should be wrapped (found {awaitCallCount} unwrapped)");

            // Count wrapped FireAndForget calls for WriteStepDebugInfoAsync (exclude doc comments)
            var wrappedCount = lines
                .Count(l => l.Contains("FireAndForgetAsync(() => WriteStepDebugInfoAsync")
                            && !l.TrimStart().StartsWith("///"));
            wrappedCount.Should().Be(6,
                $"exactly 6 WriteStepDebugInfoAsync call sites should be wrapped (found {wrappedCount})");
        }

        [Test]
        public void E3_SaveDebugInfoAsync_InWriteStepDebugInfoMethods_WrappedInFireAndForget()
        {
            /* Spec verification criterion #2 (part 2):
             * "All `SaveDebugInfoAsync` (user-invisible sites) wrapped in `Task.Run`"
             *
             * Per spec, 2 SaveDebugInfoAsync calls (inside WriteStepDebugInfoAsync methods)
             * should be wrapped. Other SaveDebugInfoAsync calls (in pre-step collection, gap
             * reporting, etc.) are intentionally left blocking per spec. */
            var source = ReadStepExecutorSource();

            // The 2 wrapped sites use FireAndForgetAsync with SaveDebugInfoAsync
            var wrappedSavePattern = "FireAndForgetAsync";
            var wrappedSaveCount = source
                .Split('\n')
                .Where(l => l.Contains(wrappedSavePattern))
                .Select((line, idx) => new { line, idx })
                .Count();

            // Verify both inner SaveDebugInfoAsync sites are wrapped
            var lines = source.Split('\n').ToList();
            var saveDebugAwaitLines = lines
                .Select((line, idx) => new { line, idx })
                .Where(x => x.line.Contains("await _debugBll.SaveDebugInfoAsync"))
                .ToList();

            // The L5220 wrap site uses async lambda (multi-line) — verify it's inside FireAndForgetAsync
            var hasSaveLambdaWrap = source.Contains("FireAndForgetAsync(async () =>");
            hasSaveLambdaWrap.Should().BeTrue(
                "SaveDebugInfoAsync at first inner site should be wrapped in async lambda (log inside)");

            // The L6060 wrap site uses simple lambda — verify both wraps exist
            var hasSaveSimpleWrap = source.Contains(
                "FireAndForgetAsync(() => _debugBll.SaveDebugInfoAsync(suiteId, entries, runGuid)");
            hasSaveSimpleWrap.Should().BeTrue(
                "SaveDebugInfoAsync at second inner site should be wrapped in simple lambda");
        }

        [Test]
        public void E4_SaveRunResult_All4Sites_StillBlocking()
        {
            /* Spec verification criterion #3:
             * "SaveRunResult STILL BLOCKS (confirmed via grep that sites are NOT wrapped)"
             *
             * SaveRunResult is user-visible (step result) — must stay blocking. */
            var source = ReadStepExecutorSource();

            // Count `await _resultService.SaveRunResult` (should be 4 — all blocking)
            var awaitPattern = "await _resultService.SaveRunResult";
            var awaitCount = CountOccurrences(source, awaitPattern);
            awaitCount.Should().BeGreaterOrEqualTo(4,
                $"at least 4 SaveRunResult sites should still be blocking 'await' (found {awaitCount})");

            // Verify NONE of them are wrapped in FireAndForgetAsync
            var wrappedPattern = "FireAndForgetAsync(() => _resultService.SaveRunResult";
            var wrappedCount = CountOccurrences(source, wrappedPattern);
            wrappedCount.Should().Be(0,
                $"no SaveRunResult calls should be wrapped in FireAndForgetAsync (found {wrappedCount})");
        }

        [Test]
        public void E5_FireAndForgetAsync_HelperMethod_Exists_And_Internal()
        {
            /* Spec: helper method should exist as a small, testable method.
             * "No new class" rule is satisfied (we added a method, not a class). */
            var method = typeof(OrchestratorStepExecutor)
                .GetMethod("FireAndForgetAsync",
                    BindingFlags.Instance | BindingFlags.NonPublic);

            method.Should().NotBeNull("FireAndForgetAsync helper method should exist");
            method.IsAbstract.Should().BeFalse("should be a concrete method");
            // Marked internal (visible to tests via InternalsVisibleTo)
            method.IsAssembly.Should().BeTrue("should be internal for testability");
            // Returns Task (awaitable in tests)
            method.ReturnType.Should().Be(typeof(Task),
                "should return Task for testability (caller discards with _ = ...)");

            // Parameters: (Func<Task> asyncAction, string operationName)
            var parameters = method.GetParameters();
            parameters.Length.Should().Be(2);
            parameters[0].ParameterType.Should().Be(typeof(Func<Task>));
            parameters[1].ParameterType.Should().Be(typeof(string));
        }

        [Test]
        public void E6_TotalFireAndForgetUsageCount_MatchesSpec()
        {
            /* Spec: "Remove user-invisible DB writes from main step path"
             *
             * P-Fix-RevertToBatchLock (2026-07-20): Spec updated to verify per-type minimum
             * counts instead of exact total. Reason:
             *   - 5 trace (Phase3 / pre-execute / post-execute / fail / verify)
             *   - 4 WriteStepDebugInfoAsync (debug)
             *   - 2 SaveDebugInfoAsync inside WriteStepDebugInfoAsync methods (spec-locked)
             *   - 10+ SaveDebugInfoAsync in main step path (P0-2 added — also user-invisible,
             *     wrapped in FireAndForgetAsync to remove from blocking path)
             *
             * Total ≥ 11 (spec minimum) — exact count varies as new user-invisible sites
             * are added. Test verifies minimum per-type, not exact total (brittle). */
            var source = ReadStepExecutorSource();
            var lines = source.Split('\n');

            // Count call sites: lines containing "_ = FireAndForgetAsync("
            // but EXCLUDING the helper definition (`internal Task FireAndForgetAsync`)
            // and EXCLUDING doc comments (`///   _ = FireAndForgetAsync`)
            var callSites = lines
                .Where(l => l.Contains("_ = FireAndForgetAsync("))
                .Where(l => !l.Contains("///"))
                .ToList();

            // Per-type classification (each call site belongs to exactly one type)
            var traceSites = callSites.Where(l => l.Contains("WriteTraceAsync")).ToList();
            var debugSites = callSites.Where(l => l.Contains("WriteStepDebugInfoAsync")).ToList();
            var saveSites = callSites.Where(l => l.Contains("SaveDebugInfoAsync")).ToList();
            var asyncLambdaSites = callSites.Where(l => l.Contains("FireAndForgetAsync(async () =>")).ToList();

            // Spec minimums (must not regress below these)
            traceSites.Count.Should().BeGreaterOrEqualTo(5,
                $"at least 5 WriteTraceAsync call sites should be wrapped (found {traceSites.Count})");
            debugSites.Count.Should().BeGreaterOrEqualTo(4,
                $"at least 4 WriteStepDebugInfoAsync call sites should be wrapped (found {debugSites.Count})");
            saveSites.Count.Should().BeGreaterOrEqualTo(2,
                $"at least 2 SaveDebugInfoAsync call sites should be wrapped (found {saveSites.Count})");

            // Total should meet spec minimum of 11
            callSites.Count.Should().BeGreaterOrEqualTo(11,
                $"should have at least 11 FireAndForgetAsync call sites (5 trace + 4 debug + 2 save minimum). " +
                $"Found {callSites.Count}:\n{string.Join("\n", callSites)}");

            // Async lambda wrapper should exist (for SaveDebugInfo with log-after-save semantics)
            asyncLambdaSites.Count.Should().BeGreaterOrEqualTo(1,
                $"at least 1 async lambda FireAndForgetAsync should exist for save-with-log pattern (found {asyncLambdaSites.Count})");
        }

        [Test]
        public void E7_AutoLockSingleStep_NoLongerCalledFromStepExecutor()
        {
            /* P-Fix-RevertToBatchLock (2026-07-20): Per-step auto-lock removed.
             *
             * Spec verification criterion #4 (original):
             *   "AutoLockSingleStepAsync still fire-and-forget (unchanged)"
             *
             * Updated (2026-07-20): Per-step auto-lock was reverted to batch-lock
             * because per-step 5×N roundtrips caused SQL connection pool starvation
             * (11s "SET IMPLICIT_TRANSACTIONS OFF" stalls). Batch lock runs once
             * at run-end in ClosedLoopService.FinalizeAsync → AutoLockPassedStepsAsync.
             *
             * This test verifies the removal:
             *   - 0 RunAutoLockFireAndForgetAsync calls in OrchestratorStepExecutor
             *   - 0 RunAutoLockFireAndForgetAsync method definitions
             *
             * AutoLockSingleStepAsync method itself is preserved (used by AutoLockSingleStepAsyncTests,
             * may be reused if future per-step locking is needed). */
            var source = ReadStepExecutorSource();

            var autoLockCallPattern = "_ = RunAutoLockFireAndForgetAsync(";
            var autoLockCallCount = CountOccurrences(source, autoLockCallPattern);
            autoLockCallCount.Should().Be(0,
                $"RunAutoLockFireAndForgetAsync call should be REMOVED (reverted to batch lock). Found {autoLockCallCount}");

            var methodDefPattern = "private static async Task RunAutoLockFireAndForgetAsync(";
            var methodDefCount = CountOccurrences(source, methodDefPattern);
            methodDefCount.Should().Be(0,
                "RunAutoLockFireAndForgetAsync method definition should be REMOVED");
        }

        // ──────────────────────────────────────────────────────────────────
        // F. Additional edge cases for robustness
        // ──────────────────────────────────────────────────────────────────

        [Test]
        public async Task F1_FireAndForgetAsync_EmptyOperationName_DoesNotThrow()
        {
            /* Edge case: empty operation name (defensive — should not crash). */
            var executor = CreateExecutor();
            var task = executor.FireAndForgetAsync(
                () => Task.CompletedTask,
                "");

            // FireAndForgetAsync swallows exceptions internally — awaiting should never throw
            await task;
        }

        [Test]
        public async Task F2_FireAndForgetAsync_NullOperationName_DoesNotThrow()
        {
            /* Edge case: null operation name (defensive). */
            var executor = CreateExecutor();
            var task = executor.FireAndForgetAsync(
                () => Task.CompletedTask,
                null);

            // FireAndForgetAsync swallows exceptions internally — awaiting should never throw
            await task;
        }

        [Test]
        public async Task F3_FireAndForgetAsync_ActionReturningNull_ThrowsButSwallowed()
        {
            /* Edge case: action returns null Task (invalid). Should be swallowed. */
            var executor = CreateExecutor();
            var task = executor.FireAndForgetAsync(
                () => null,
                "NullTask");

            // NullReferenceException from awaiting null Task should be swallowed
            Func<Task> act = async () => await task;
            await act.Should().NotThrowAsync("null Task should cause exception but be swallowed");
        }

        [Test]
        public void F4_FireAndForgetAsync_DoesNotBlockCallingThread_LongRunningAction()
        {
            /* Spec target: "saves 3-6s/step" — verify calling thread is NOT blocked
             * even when action takes a long time. */
            var executor = CreateExecutor();
            var stopwatch = Stopwatch.StartNew();
            var slowActionStarted = new ManualResetEventSlim();

            var task = executor.FireAndForgetAsync(
                () =>
                {
                    slowActionStarted.Set();
                    Thread.Sleep(500); // Simulate slow DB write
                    return Task.CompletedTask;
                },
                "SlowAction");

            stopwatch.Stop();
            var callReturnMs = stopwatch.ElapsedMilliseconds;

            // Calling thread should return almost immediately (not wait 500ms)
            // Allow some margin for thread scheduling (50ms is generous)
            callReturnMs.Should().BeLessThan(100,
                $"FireAndForgetAsync should not block calling thread (returned in {callReturnMs}ms, " +
                "should be < 100ms even for 500ms action)");

            // Wait for slow action to complete (avoid task being orphaned)
            slowActionStarted.Wait(1000).Should().BeTrue("slow action should have started");
            task.Wait(2000).Should().BeTrue("slow action should have completed");
        }

        // ──────────────────────────────────────────────────────────────────
        // Helpers
        // ──────────────────────────────────────────────────────────────────

        private static int CountOccurrences(string source, string pattern)
        {
            int count = 0;
            int index = 0;
            while ((index = source.IndexOf(pattern, index, StringComparison.Ordinal)) != -1)
            {
                count++;
                index += pattern.Length;
            }
            return count;
        }
    }
}
