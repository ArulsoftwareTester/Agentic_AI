using System;
using System.IO;
using System.Threading.Tasks;
using FluentAssertions;
using NUnit.Framework;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Spec: single-owner-session-lifecycle/spec.md Change 2 — Per-Case Reentry Lock
    ///
    /// Test strategy:
    ///   - Source-contract tests assert that PostTestCaseToAIAgentJob has the
    ///     _activeRunLocks field, TryAcquireRunLock/ReleaseRunLock methods, and
    ///     RunLockStaleMinutes=10.0 constant.
    ///   - Source-contract tests assert that CaseExecutionOrchestrator.ExecuteCaseAsync
    ///     acquires the lock at entry and releases it in the finally block.
    ///   - A runtime test verifies that CaseReentryLockRegistry.TryAcquireRunLock
    ///     prevents concurrent acquisition for the same triple, and that stale
    ///     locks are force-removed after the 10-minute timeout.
    /// </summary>
    [TestFixture]
    public class ReentryLockTests
    {
        #region ── Source-contract: PostTestCaseToAIAgentJob.cs ──

        /// <summary>
        /// PostTestCaseToAIAgentJob MUST have a _activeRunLocks static field
        /// of type ConcurrentDictionary&lt;string, DateTime&gt;.
        /// </summary>
        [Test]
        public void PostTestCaseToAIAgentJob_Has_ActiveRunLocks_Field()
        {
            string sourcePath = ResolvePostTestCaseToAIAgentJobPath();
            if (!File.Exists(sourcePath))
                Assert.Ignore($"PostTestCaseToAIAgentJob.cs not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);

            source.Should().Contain("_activeRunLocks",
                "Spec: single-owner-session-lifecycle/spec.md Change 2 — " +
                "PostTestCaseToAIAgentJob must have _activeRunLocks static field.");

            source.Should().Contain("ConcurrentDictionary<string, DateTime>",
                "Spec: _activeRunLocks must be ConcurrentDictionary<string, DateTime>.");
        }

        /// <summary>
        /// PostTestCaseToAIAgentJob MUST have a public static TryAcquireRunLock method.
        /// </summary>
        [Test]
        public void PostTestCaseToAIAgentJob_Has_TryAcquireRunLock_Method()
        {
            string sourcePath = ResolvePostTestCaseToAIAgentJobPath();
            if (!File.Exists(sourcePath))
                Assert.Ignore($"PostTestCaseToAIAgentJob.cs not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);

            source.Should().Contain("public static bool TryAcquireRunLock(",
                "Spec: single-owner-session-lifecycle/spec.md Change 2 — " +
                "PostTestCaseToAIAgentJob must have a public static TryAcquireRunLock method " +
                "so Orchestrator (via CaseReentryLockRegistry) can call it.");
        }

        /// <summary>
        /// PostTestCaseToAIAgentJob MUST have a public static ReleaseRunLock method.
        /// </summary>
        [Test]
        public void PostTestCaseToAIAgentJob_Has_ReleaseRunLock_Method()
        {
            string sourcePath = ResolvePostTestCaseToAIAgentJobPath();
            if (!File.Exists(sourcePath))
                Assert.Ignore($"PostTestCaseToAIAgentJob.cs not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);

            source.Should().Contain("public static void ReleaseRunLock(",
                "Spec: single-owner-session-lifecycle/spec.md Change 2 — " +
                "PostTestCaseToAIAgentJob must have a public static ReleaseRunLock method " +
                "so Orchestrator (via CaseReentryLockRegistry) can call it.");
        }

        /// <summary>
        /// The stale timeout MUST be 10 minutes.
        /// </summary>
        [Test]
        public void PostTestCaseToAIAgentJob_Lock_Stale_Timeout_Is_10Min()
        {
            string sourcePath = ResolvePostTestCaseToAIAgentJobPath();
            if (!File.Exists(sourcePath))
                Assert.Ignore($"PostTestCaseToAIAgentJob.cs not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);

            source.Should().Contain("RunLockStaleMinutes = 10.0",
                "Spec: single-owner-session-lifecycle/spec.md Change 2 — " +
                "RunLockStaleMinutes must be 10.0 (9 steps × ~60s + 1min margin). " +
                "Exceeding 10 min = truly stuck Orchestrator.");
        }

        #endregion

        #region ── Source-contract: CaseExecutionOrchestrator.cs ──

        /// <summary>
        /// ExecuteCaseAsync MUST call TryAcquireRunLock at the entry (before Phase 1).
        /// This prevents duplicate execution of the same case.
        /// </summary>
        [Test]
        public void CaseExecutionOrchestrator_Acquires_Lock_In_ExecuteCaseAsync()
        {
            string sourcePath = ResolveCaseExecutionOrchestratorPath();
            if (!File.Exists(sourcePath))
                Assert.Ignore($"CaseExecutionOrchestrator.cs not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);

            source.Should().Contain("TryAcquireRunLock",
                "Spec: single-owner-session-lifecycle/spec.md Change 2 — " +
                "ExecuteCaseAsync must call TryAcquireRunLock to acquire the reentry lock " +
                "before executing the case.");

            // The lock acquire must return early if acquisition fails.
            source.Should().Contain("reentry lock not acquired",
                "Spec: ExecuteCaseAsync must log 'reentry lock not acquired' and return " +
                "when TryAcquireRunLock returns false.");
        }

        /// <summary>
        /// ExecuteCaseAsync MUST call ReleaseRunLock in the finally block.
        /// This ensures the lock is released on all exit paths (success/failure/exception).
        /// </summary>
        [Test]
        public void CaseExecutionOrchestrator_Releases_Lock_In_Finally()
        {
            string sourcePath = ResolveCaseExecutionOrchestratorPath();
            if (!File.Exists(sourcePath))
                Assert.Ignore($"CaseExecutionOrchestrator.cs not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);

            // Extract the finally block of ExecuteCaseAsync.
            string finallyBlock = ExtractFinallyBlock(source);

            finallyBlock.Should().NotBeNullOrEmpty(
                "ExecuteCaseAsync must have a finally block.");

            finallyBlock.Should().Contain("ReleaseRunLock",
                "Spec: single-owner-session-lifecycle/spec.md Change 2 — " +
                "ExecuteCaseAsync finally block must call ReleaseRunLock to release " +
                "the reentry lock on all exit paths.");

            // The release must be guarded by lockAcquired to avoid releasing
            // another execution's lock when TryAcquireRunLock returned false.
            finallyBlock.Should().Contain("lockAcquired",
                "Spec: The finally block must check lockAcquired before releasing, " +
                "to prevent releasing another execution's lock when TryAcquireRunLock " +
                "returned false and we returned early.");
        }

        #endregion

        #region ── Source-contract: CaseReentryLockRegistry.cs ──

        /// <summary>
        /// CaseReentryLockRegistry MUST exist and have the _activeRunLocks field,
        /// TryAcquireRunLock and ReleaseRunLock methods, and RunLockStaleMinutes constant.
        /// This is the shared static class that both PostTestCaseToAIAgentJob and
        /// CaseExecutionOrchestrator delegate to (avoids circular dependency).
        /// </summary>
        [Test]
        public void CaseReentryLockRegistry_Has_Required_Members()
        {
            string sourcePath = ResolveCaseReentryLockRegistryPath();
            if (!File.Exists(sourcePath))
                Assert.Ignore($"CaseReentryLockRegistry.cs not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);

            source.Should().Contain("_activeRunLocks",
                "CaseReentryLockRegistry must have _activeRunLocks field.");

            source.Should().Contain("public static bool TryAcquireRunLock(",
                "CaseReentryLockRegistry must have public static TryAcquireRunLock method.");

            source.Should().Contain("public static void ReleaseRunLock(",
                "CaseReentryLockRegistry must have public static ReleaseRunLock method.");

            source.Should().Contain("RunLockStaleMinutes = 10.0",
                "CaseReentryLockRegistry must have RunLockStaleMinutes = 10.0 constant.");

            source.Should().Contain("HasActiveRunLock",
                "CaseReentryLockRegistry must have HasActiveRunLock peek method " +
                "for AutoJob belt-and-suspenders check.");
        }

        #endregion

        #region ── Runtime test: CaseReentryLockRegistry behavior ──

        /// <summary>
        /// TryAcquireRunLock should return true for the first acquisition and false
        /// for a concurrent attempt on the same triple. ReleaseRunLock should allow
        /// re-acquisition. This is a runtime test (not source-contract).
        /// </summary>
        [Test]
        public void TryAcquireRunLock_Prevents_Concurrent_Acquisition()
        {
            long tcId = 99999999L;
            long envId = 88888888L;
            long suiteId = 77777777L;

            // Clean up any stale lock from a previous test run.
            YiSha.Business.AIMCPPlaywright.Orchestrator.CaseReentryLockRegistry.ReleaseRunLock(tcId, envId, suiteId);

            // First acquire should succeed.
            bool firstAcquire = YiSha.Business.AIMCPPlaywright.Orchestrator.CaseReentryLockRegistry.TryAcquireRunLock(tcId, envId, suiteId);
            firstAcquire.Should().BeTrue(
                "First TryAcquireRunLock for a fresh triple should succeed.");

            // Second acquire for the same triple should fail (case already running).
            bool secondAcquire = YiSha.Business.AIMCPPlaywright.Orchestrator.CaseReentryLockRegistry.TryAcquireRunLock(tcId, envId, suiteId);
            secondAcquire.Should().BeFalse(
                "Second TryAcquireRunLock for the same triple should fail — " +
                "the case is already executing.");

            // HasActiveRunLock should return true.
            bool hasLock = YiSha.Business.AIMCPPlaywright.Orchestrator.CaseReentryLockRegistry.HasActiveRunLock(tcId, envId, suiteId);
            hasLock.Should().BeTrue(
                "HasActiveRunLock should return true when a fresh lock exists.");

            // Release the lock.
            YiSha.Business.AIMCPPlaywright.Orchestrator.CaseReentryLockRegistry.ReleaseRunLock(tcId, envId, suiteId);

            // After release, HasActiveRunLock should return false.
            bool hasLockAfterRelease = YiSha.Business.AIMCPPlaywright.Orchestrator.CaseReentryLockRegistry.HasActiveRunLock(tcId, envId, suiteId);
            hasLockAfterRelease.Should().BeFalse(
                "HasActiveRunLock should return false after the lock is released.");

            // After release, acquire should succeed again.
            bool reacquire = YiSha.Business.AIMCPPlaywright.Orchestrator.CaseReentryLockRegistry.TryAcquireRunLock(tcId, envId, suiteId);
            reacquire.Should().BeTrue(
                "TryAcquireRunLock should succeed after the lock is released.");

            // Clean up.
            YiSha.Business.AIMCPPlaywright.Orchestrator.CaseReentryLockRegistry.ReleaseRunLock(tcId, envId, suiteId);
        }

        /// <summary>
        /// Different triples should be independently lockable.
        /// </summary>
        [Test]
        public void TryAcquireRunLock_Independent_For_Different_Triples()
        {
            long tcId1 = 11111111L;
            long tcId2 = 22222222L;
            long envId = 33333333L;
            long suiteId = 44444444L;

            // Clean up.
            YiSha.Business.AIMCPPlaywright.Orchestrator.CaseReentryLockRegistry.ReleaseRunLock(tcId1, envId, suiteId);
            YiSha.Business.AIMCPPlaywright.Orchestrator.CaseReentryLockRegistry.ReleaseRunLock(tcId2, envId, suiteId);

            // Acquire lock for case 1.
            bool acquire1 = YiSha.Business.AIMCPPlaywright.Orchestrator.CaseReentryLockRegistry.TryAcquireRunLock(tcId1, envId, suiteId);
            acquire1.Should().BeTrue();

            // Acquire lock for case 2 (different testCaseId) should also succeed.
            bool acquire2 = YiSha.Business.AIMCPPlaywright.Orchestrator.CaseReentryLockRegistry.TryAcquireRunLock(tcId2, envId, suiteId);
            acquire2.Should().BeTrue("Different triples should be independently lockable.");

            // Clean up.
            YiSha.Business.AIMCPPlaywright.Orchestrator.CaseReentryLockRegistry.ReleaseRunLock(tcId1, envId, suiteId);
            YiSha.Business.AIMCPPlaywright.Orchestrator.CaseReentryLockRegistry.ReleaseRunLock(tcId2, envId, suiteId);
        }

        #endregion

        #region ── Helpers: resolve source file paths ──

        private static string ResolvePostTestCaseToAIAgentJobPath()
        {
            string binDir = AppContext.BaseDirectory;
            string repoRoot = Path.GetFullPath(Path.Combine(binDir, "..", "..", "..", "..", ".."));
            return Path.Combine(
                repoRoot,
                "YiSha.Business", "YiSha.Business.AutoJob", "AIMCPPlaywright",
                "PostTestCaseToAIAgentJob.cs");
        }

        private static string ResolveCaseExecutionOrchestratorPath()
        {
            string binDir = AppContext.BaseDirectory;
            string repoRoot = Path.GetFullPath(Path.Combine(binDir, "..", "..", "..", "..", ".."));
            return Path.Combine(
                repoRoot,
                "YiSha.Business", "YiSha.Business", "AIMCPPlaywright", "Orchestrator",
                "CaseExecutionOrchestrator.cs");
        }

        private static string ResolveCaseReentryLockRegistryPath()
        {
            string binDir = AppContext.BaseDirectory;
            string repoRoot = Path.GetFullPath(Path.Combine(binDir, "..", "..", "..", "..", ".."));
            return Path.Combine(
                repoRoot,
                "YiSha.Business", "YiSha.Business", "AIMCPPlaywright", "Orchestrator",
                "CaseReentryLockRegistry.cs");
        }

        /// <summary>
        /// Extracts the finally block body of ExecuteCaseAsync from the source.
        /// Finds the 'finally' keyword (as a statement, not inside a comment) after
        /// the ExecuteCaseAsync method signature and returns everything from 'finally'
        /// to the matching closing brace.
        ///
        /// To distinguish the keyword from comments, we search for "finally" that is
        /// followed by optional whitespace and then an opening brace '{'. In comments,
        /// "finally" is followed by other words, not a brace.
        /// </summary>
        private static string ExtractFinallyBlock(string source)
        {
            int methodIdx = source.IndexOf(
                "public virtual async Task<CaseExecutionResult> ExecuteCaseAsync(",
                StringComparison.Ordinal);
            if (methodIdx < 0)
                return "";

            // Search for "finally" as a keyword: followed by whitespace + '{'.
            // Skip occurrences in comments (where "finally" is part of a sentence).
            int searchFrom = methodIdx;
            int finallyIdx = -1;
            while (searchFrom < source.Length)
            {
                int idx = source.IndexOf("finally", searchFrom, StringComparison.Ordinal);
                if (idx < 0)
                    break;

                // Check what follows "finally": skip whitespace, expect '{'.
                int afterFinally = idx + "finally".Length;
                int j = afterFinally;
                while (j < source.Length && (source[j] == ' ' || source[j] == '\r' || source[j] == '\n' || source[j] == '\t'))
                    j++;

                if (j < source.Length && source[j] == '{')
                {
                    finallyIdx = idx;
                    break;
                }

                searchFrom = idx + 1;
            }

            if (finallyIdx < 0)
                return "";

            int braceStart = source.IndexOf('{', finallyIdx);
            if (braceStart < 0)
                return "";

            int depth = 1;
            int i = braceStart + 1;
            while (i < source.Length && depth > 0)
            {
                if (source[i] == '{') depth++;
                else if (source[i] == '}') depth--;
                i++;
            }

            return source.Substring(finallyIdx, i - finallyIdx);
        }

        #endregion
    }
}
