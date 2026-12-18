using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    public interface IBatchLockProcessor
    {
        Task<TData> LockAllAsync(long testCaseId, long suiteId, string environmentId);
        /// <param name="suiteId">Tier A: &gt;0 仅清该 Suite 的锁；0 保留给删 Case / FullUnlock 等全量清理。</param>
        Task<TData> UnlockAllAsync(long testCaseId, string environmentId, long suiteId = 0);
        Task<TData> LockFromRunResultsAsync(string runGuid, long suiteId = 0);

        /// <summary>
        /// P-Fix-RevertToBatchLock: Batch-lock all PASSED business steps at run end.
        /// Replaces per-step AutoLockSingleStepAsync (introduced 2026-07-16) which caused
        /// SQL connection pool starvation (5 roundtrips × N steps competing with main flow).
        ///
        /// User requirement: "渐进锁我要的是结果，并不是要 run 一步锁一步".
        /// Batch approach: run completes → check AutoStepLock flag → lock all passed steps
        /// in one batch (1 query for RunResults + 1 query for existing locks + 1 query for
        /// variable mapping + N inserts for lock records).
        ///
        /// Filters:
        ///   R4 — only lock steps with status="passed" (skip failed/error)
        ///   R6 — respect AutoStepLock flag (caller must check before invoking)
        ///   R7 — skip auxiliary steps (start/end/login)
        ///   R1 — skip healed steps (handled separately by AutoLockHealedStepsAsync)
        ///   Idempotent — skip already-locked steps
        /// </summary>
        /// <param name="runGuid">Run identifier</param>
        /// <param name="testCaseId">Test case id (for lock record ownership)</param>
        /// <param name="suiteId">Suite id</param>
        /// <returns>Task</returns>
        Task AutoLockPassedStepsAsync(string runGuid, long testCaseId, long suiteId);

        /// <summary>
        /// P-Fix-AutoStepLockIncremental: Lock a single step immediately after it passes.
        /// Replaces the batch-lock-after-run-end approach with per-step incremental locking.
        ///
        /// R1 mitigation: skips healed steps (handled by AutoLockHealedStepsAsync trial-period path).
        /// R4 mitigation: accepts both "success" and "warning" resultStatus (L1 verify warning still passes).
        /// </summary>
        /// <param name="runGuid">Current run identifier</param>
        /// <param name="stepNo">Step number that just passed</param>
        /// <param name="testSteps">Step text (e.g., "1.Click create")</param>
        /// <param name="testCaseId">Test case id</param>
        /// <param name="suiteId">Suite id</param>
        /// <param name="resultStatus">"success" or "warning" — both trigger lock</param>
        /// <returns>Task</returns>
        Task AutoLockSingleStepAsync(string runGuid, int stepNo, string testSteps,
            long testCaseId, long suiteId, string resultStatus);
        /// <summary>
        /// P3: 锁存"修复脚本"步骤 — 经过 AutoHealScript/DefaultRetry 自愈成功的步骤，
        /// 其修复后的脚本应被锁存，避免下次重复走自愈链。
        ///
        /// 防误报：连续 2 次成功才锁存（避免网络波动等偶然成功）。
        /// </summary>
        /// <param name="testCaseId">测试用例 ID</param>
        /// <param name="suiteId">套件 ID</param>
        /// <param name="runGuid">本次运行的 RunGuid</param>
        /// <param name="testStepCompleteEncoded">Base64 编码的标准化步骤 JSON</param>
        /// <param name="healedStepNos">本次运行中通过自愈成功的步骤编号列表</param>
        Task AutoLockHealedStepsAsync(long testCaseId, long suiteId, string runGuid,
            string testStepCompleteEncoded, System.Collections.Generic.List<int> healedStepNos);
        Task ConsolidateAsync(long testCaseId, bool? targetState = null, long suiteId = 0);
        Task<TData> ClearLocksAfterWriteBackAsync(long testCaseId);
        Task<TData> CleanupForRunFromStartAsync(long testCaseId, long suiteId, string environmentId);
    }
}
