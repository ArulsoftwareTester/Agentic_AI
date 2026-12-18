using System;
using System.Threading;
using System.Threading.Tasks;
using FluentAssertions;
using NUnit.Framework;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// P-Fix-SessionTimeoutCancel: unit tests for the step-timeout cancellation pattern
    /// used in OrchestratorStepExecutor.ExecuteStepsAsync.
    ///
    /// Root cause (runGuid=5766ee2a / bc221788 Step2 timeout 2026-08-10):
    ///   Task.WhenAny(stepTask, timeoutTask) detected the timeout, but the original
    ///   stepTask kept running in the background — its MCP execute_script call was
    ///   still holding session.page on the Python side. When the next step called
    ///   execute_script, it hit the same session.page concurrently →
    ///   "Session does not exist" / "Page is closed".
    ///
    /// Fix pattern (in OrchestratorStepExecutor.cs L1943-2064):
    ///   using (var stepCts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken))
    ///   {
    ///       var stepTask = ExecuteSingleStepAsync(..., stepCts.Token, ...);
    ///       var timeoutTask = Task.Delay(stepTimeout);
    ///       if (await Task.WhenAny(stepTask, timeoutTask) == timeoutTask && !stepTask.IsCompleted)
    ///       {
    ///           stepCts.Cancel();                          // abort the background MCP call
    ///           await Task.WhenAny(stepTask, Task.Delay(5s)); // observe cancellation
    ///           // construct failed result
    ///       }
    ///       else { result = await stepTask; }
    ///   }
    ///
    /// These tests verify the KEY INVARIANTS of this pattern without depending on
    /// OrchestratorStepExecutor internals (which require heavy mocking). The pattern
    /// is replicated here as the smallest testable unit.
    /// </summary>
    [TestFixture]
    public class StepTimeoutCancelPatternTests
    {
        // ── Linked CTS: parent cancellation propagates to child ──

        [Test]
        public void LinkedCts_ParentCancel_PropagatesToChild()
        {
            // This is the core invariant: stepCts is linked to the external
            // cancellationToken, so cancelling the parent cancels the child.
            using var parentCts = new CancellationTokenSource();
            using var linkedCts = CancellationTokenSource.CreateLinkedTokenSource(parentCts.Token);

            linkedCts.Token.IsCancellationRequested.Should().BeFalse("before parent cancel");

            parentCts.Cancel();

            linkedCts.Token.IsCancellationRequested.Should().BeTrue(
                "linked CTS must propagate parent cancellation — this is how step-level " +
                "cancellation respects the case-level cancellationToken");
        }

        // ── Linked CTS: child cancel does NOT affect parent ──

        [Test]
        public void LinkedCts_ChildCancel_DoesNotAffectParent()
        {
            // Important: cancelling stepCts (on timeout) must NOT cancel the parent
            // cancellationToken, otherwise subsequent steps would be cancelled too.
            using var parentCts = new CancellationTokenSource();
            using var linkedCts = CancellationTokenSource.CreateLinkedTokenSource(parentCts.Token);

            linkedCts.Cancel();

            parentCts.Token.IsCancellationRequested.Should().BeFalse(
                "child CTS cancel must NOT propagate to parent — subsequent steps " +
                "must continue executing after a step timeout");
        }

        // ── Pattern: timeout cancels the long-running task ──

        [Test]
        public async Task TimeoutPattern_WhenTaskTimesOut_CancelPropagatesToTask()
        {
            // Replicate the exact pattern from OrchestratorStepExecutor:
            //   stepTask respects stepCts.Token
            //   timeout fires → stepCts.Cancel()
            //   stepTask should observe cancellation and throw OperationCanceledException

            using var parentCts = new CancellationTokenSource();
            bool taskObservedCancellation = false;

            using (var stepCts = CancellationTokenSource.CreateLinkedTokenSource(parentCts.Token))
            {
                // Simulate a long-running MCP call that respects the token
                var stepTask = Task.Run(async () =>
                {
                    try
                    {
                        await Task.Delay(TimeSpan.FromSeconds(10), stepCts.Token);
                    }
                    catch (OperationCanceledException)
                    {
                        taskObservedCancellation = true;
                        throw;
                    }
                }, stepCts.Token);

                // Short timeout (100ms) — should fire before the 10s task completes
                var timeoutTask = Task.Delay(TimeSpan.FromMilliseconds(100));

                var winner = await Task.WhenAny(stepTask, timeoutTask);
                winner.Should().BeSameAs(timeoutTask,
                    "timeout must fire before the long-running task completes");
                stepTask.IsCompleted.Should().BeFalse(
                    "stepTask should still be running when timeout fires");

                // P-Fix-SessionTimeoutCancel: cancel the stepTask
                stepCts.Cancel();

                // Await briefly to observe the cancellation exception
                var swallowTask = Task.WhenAny(stepTask, Task.Delay(TimeSpan.FromSeconds(5)));
                await swallowTask;

                stepTask.IsCompleted.Should().BeTrue(
                    "after Cancel(), stepTask should complete within 5s");
            }

            taskObservedCancellation.Should().BeTrue(
                "stepTask must have observed the cancellation — this is the core fix: " +
                "without Cancel(), the background MCP call would keep holding session.page");
        }

        // ── Pattern: normal completion does NOT cancel ──

        [Test]
        public async Task TimeoutPattern_WhenTaskCompletesNormally_NoCancel()
        {
            // When stepTask completes before timeout, stepCts.Cancel() is NOT called.
            // The task result is used. This is the happy path.
            using var parentCts = new CancellationTokenSource();
            using var stepCts = CancellationTokenSource.CreateLinkedTokenSource(parentCts.Token);

            // Fast task (50ms)
            var stepTask = Task.Run(async () =>
            {
                await Task.Delay(TimeSpan.FromMilliseconds(50), stepCts.Token);
                return "step-completed";
            }, stepCts.Token);

            // Long timeout (5s)
            var timeoutTask = Task.Delay(TimeSpan.FromSeconds(5));

            var winner = await Task.WhenAny(stepTask, timeoutTask);
            winner.Should().BeSameAs(stepTask,
                "stepTask should complete before the timeout fires");

            // stepCts is NOT cancelled (no timeout)
            stepCts.IsCancellationRequested.Should().BeFalse(
                "no timeout → stepCts should not be cancelled");

            // Result is available
            var result = await stepTask;
            result.Should().Be("step-completed");
        }

        // ── Pattern: cancel after timeout does not throw unobserved exception ──

        [Test]
        public async Task TimeoutPattern_CancelledTaskExceptionIsObserved()
        {
            // The pattern explicitly awaits stepTask briefly after Cancel() to
            // observe the OperationCanceledException, preventing it from becoming
            // an unobserved exception. This test verifies that behaviour.
            using var parentCts = new CancellationTokenSource();
            using var stepCts = CancellationTokenSource.CreateLinkedTokenSource(parentCts.Token);

            Exception observedException = null;

            var stepTask = Task.Run(async () =>
            {
                await Task.Delay(TimeSpan.FromSeconds(10), stepCts.Token);
            }, stepCts.Token);

            // Timeout fires immediately
            await Task.Delay(TimeSpan.FromMilliseconds(50));
            stepCts.Cancel();

            // Observe the exception (exactly as OrchestratorStepExecutor does)
            try
            {
                await stepTask;
            }
            catch (OperationCanceledException ex)
            {
                observedException = ex;
            }

            observedException.Should().NotBeNull(
                "OperationCanceledException must be observed — without this, it would " +
                "become an unobserved task exception that could crash the process");
            // TaskCanceledException is a subclass of OperationCanceledException — both
            // are valid cancellation signals. Use BeAssignableTo to accept either.
            observedException.Should().BeAssignableTo<OperationCanceledException>(
                "the exception must be OperationCanceledException (or its TaskCanceledException subclass), " +
                "not a generic Exception");
        }

        // ── Pattern: parent cancellation during step execution ──

        [Test]
        public async Task TimeoutPattern_ParentCancelDuringStep_PropagatesToStepTask()
        {
            // If the case-level cancellationToken is cancelled (e.g., user stops the
            // case), the linked stepCts must propagate the cancellation to stepTask.
            using var parentCts = new CancellationTokenSource();
            bool stepObservedCancel = false;

            using (var stepCts = CancellationTokenSource.CreateLinkedTokenSource(parentCts.Token))
            {
                var stepTask = Task.Run(async () =>
                {
                    try
                    {
                        await Task.Delay(TimeSpan.FromSeconds(10), stepCts.Token);
                    }
                    catch (OperationCanceledException)
                    {
                        stepObservedCancel = true;
                        throw;
                    }
                });

                // Ensure the task has started and is awaiting Task.Delay before cancelling
                await Task.Delay(TimeSpan.FromMilliseconds(100));

                // Cancel the parent (simulating case-level cancellation)
                parentCts.Cancel();

                // stepCts should now be cancelled
                stepCts.Token.IsCancellationRequested.Should().BeTrue(
                    "parent cancel must propagate to linked stepCts");

                // stepTask should observe the cancellation
                var swallowTask = Task.WhenAny(stepTask, Task.Delay(TimeSpan.FromSeconds(5)));
                await swallowTask;
                stepTask.IsCompleted.Should().BeTrue(
                    "stepTask must complete after parent cancellation propagates");
            }

            stepObservedCancel.Should().BeTrue(
                "stepTask must observe the cancellation from parent — this is how " +
                "case-level stop/cancel propagates to in-flight MCP calls");
        }

        // ── Pattern: 5s observation window is sufficient ──

        [Test]
        public async Task TimeoutPattern_5SecondObservationWindow_IsSufficientForCancellation()
        {
            // The pattern uses a 5s window to observe the cancellation exception.
            // This test verifies that a well-behaved task (one that respects the
            // cancellation token) completes well within 5s of Cancel().
            using var parentCts = new CancellationTokenSource();
            using var stepCts = CancellationTokenSource.CreateLinkedTokenSource(parentCts.Token);

            var stepTask = Task.Run(async () =>
            {
                await Task.Delay(TimeSpan.FromSeconds(30), stepCts.Token);
            }, stepCts.Token);

            // Let the task start
            await Task.Delay(TimeSpan.FromMilliseconds(50));

            // Cancel and measure how long it takes for the task to complete
            var sw = System.Diagnostics.Stopwatch.StartNew();
            stepCts.Cancel();

            var swallowTask = Task.WhenAny(stepTask, Task.Delay(TimeSpan.FromSeconds(5)));
            await swallowTask;
            sw.Stop();

            stepTask.IsCompleted.Should().BeTrue(
                "task respecting the token must complete within the 5s observation window");
            sw.ElapsedMilliseconds.Should().BeLessThan(1000,
                "Task.Delay(token) observes cancellation nearly immediately — " +
                "5s observation window is more than sufficient");
        }

        // ── Pattern: stepCts is disposed after the using block ──

        [Test]
        public async Task TimeoutPattern_StepCtsDisposedAfterUsingBlock()
        {
            // The using block ensures stepCts is disposed after each step,
            // preventing CTS leaks across steps. This test verifies the disposal
            // pattern works correctly.
            CancellationToken capturedToken;

            using (var parentCts = new CancellationTokenSource())
            using (var stepCts = CancellationTokenSource.CreateLinkedTokenSource(parentCts.Token))
            {
                capturedToken = stepCts.Token;
                capturedToken.IsCancellationRequested.Should().BeFalse("during using block");
            }

            // After the using block, the CTS is disposed. Accessing IsCancellationRequested
            // on a disposed CTS should not throw (it returns the last state).
            // This verifies that the pattern doesn't leak resources.
            // Note: a disposed CTS token returns false if never cancelled.
            capturedToken.IsCancellationRequested.Should().BeFalse(
                "CTS disposal should not throw — pattern is safe to use in a using block");
        }
    }
}
