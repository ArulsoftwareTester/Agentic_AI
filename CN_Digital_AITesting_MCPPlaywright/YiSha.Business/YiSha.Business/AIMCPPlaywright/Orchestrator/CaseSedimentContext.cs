using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Linq;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// P-Fix-DeferredSediment (P-DefSed): defers CapabilityLearned sedimentation
    /// until case completion to prevent silent false-pass pollution.
    ///
    /// Background:
    ///   Step-level L1Verify cannot detect silent false-pass (e.g., click hits
    ///   wrong button but has side effect, dom_delta>0, judged as warning).
    ///   Previously C1Fix immediately sedimented each passing step's intent_hint,
    ///   which cached WRONG intents (e.g., context=table for a button actually
    ///   outside the table) → FastPath kept reusing the wrong intent → repeated
    ///   failures across runs.
    ///
    /// Fix:
    ///   1. StepExecutor step passed → AddPending (no DB write yet)
    ///   2. Case success → FlushAll (sediment all pending)
    ///   3. Case failure at Step N → FlushUntil(N - SUSPECT_WINDOW)
    ///      (steps after N-window are suspicious: may be affected by silent
    ///       false-pass at an earlier step, e.g. modal/wizard/row dependency)
    ///   4. verify steps: clear expected field before sedimentation
    ///      (expected value is page-state-dependent, should not be cached)
    ///
    /// Lifecycle: AddPending during case execution → Flush at case end →
    /// ClearContext after flush. Service restart loses pending (acceptable:
    /// equivalent to first run with no FastPath).
    /// </summary>
    public static class CaseSedimentContext
    {
        /// <summary>
        /// Suspect window: steps within N..N-window of the failed Step N are
        /// considered suspicious and NOT sedimented. Rationale:
        /// - N-1: directly depends on N (verify after action)
        /// - N-2: modal/wizard dependency (2-hop)
        /// - N-3: row/table context (3-hop, e.g., add row → fill → verify)
        /// - N-4: defensive coverage for indirect effects
        /// Almost no case has Step N-4 silent false-pass yet Steps N-3..N all pass.
        /// </summary>
        public const int SUSPECT_WINDOW = 5;

        private static readonly ConcurrentDictionary<string, ConcurrentBag<PendingSediment>> _pendingByRunGuid = new();

        /// <summary>
        /// Add a pending sediment entry. Called by StepExecutor when a step passes
        /// via LLM (FastPath miss path). FastPath HIT path calls StrengthenAsync
        /// directly (not deferred — strengthening an existing cap is safe).
        /// </summary>
        public static void AddPending(string runGuid, PendingSediment entry)
        {
            if (string.IsNullOrEmpty(runGuid) || entry == null) return;
            var bag = _pendingByRunGuid.GetOrAdd(runGuid, _ => new ConcurrentBag<PendingSediment>());
            bag.Add(entry);
        }

        /// <summary>
        /// Flush ALL pending sediments (case success path).
        /// Returns the number of entries actually sedimented.
        /// </summary>
        public static async System.Threading.Tasks.Task<int> FlushAllAsync(
            string runGuid,
            Func<PendingSediment, System.Threading.Tasks.Task<bool>> sedimentAction)
        {
            if (string.IsNullOrEmpty(runGuid)) return 0;
            if (!_pendingByRunGuid.TryRemove(runGuid, out var bag) || bag.IsEmpty) return 0;

            int count = 0;
            foreach (var entry in bag)
            {
                try
                {
                    bool ok = await sedimentAction(entry);
                    if (ok) count++;
                }
                catch (Exception ex)
                {
                    LogHelper.Warn(
                        $"[CaseSedimentContext] runGuid={runGuid}, Step{entry.StepNo} " +
                        $"sediment exception (non-fatal): {ex.Message}");
                }
            }
            LogHelper.Info(
                $"[CaseSedimentContext] runGuid={runGuid}, FlushAll: sedimented={count}, total={bag.Count}");
            return count;
        }

        /// <summary>
        /// Flush pending sediments up to (failedStepNo - SUSPECT_WINDOW).
        /// Steps within suspect window are discarded (not sedimented).
        /// Returns the number of entries actually sedimented.
        /// </summary>
        public static async System.Threading.Tasks.Task<int> FlushUntilSuspectWindowAsync(
            string runGuid,
            int failedStepNo,
            Func<PendingSediment, System.Threading.Tasks.Task<bool>> sedimentAction)
        {
            if (string.IsNullOrEmpty(runGuid)) return 0;
            if (!_pendingByRunGuid.TryRemove(runGuid, out var bag) || bag.IsEmpty) return 0;

            int cutoff = failedStepNo - SUSPECT_WINDOW;
            int sedimented = 0;
            int skipped = 0;
            foreach (var entry in bag)
            {
                if (entry.StepNo > cutoff)
                {
                    skipped++;
                    continue;
                }
                try
                {
                    bool ok = await sedimentAction(entry);
                    if (ok) sedimented++;
                }
                catch (Exception ex)
                {
                    LogHelper.Warn(
                        $"[CaseSedimentContext] runGuid={runGuid}, Step{entry.StepNo} " +
                        $"sediment exception (non-fatal): {ex.Message}");
                }
            }
            LogHelper.Info(
                $"[CaseSedimentContext] runGuid={runGuid}, FlushUntilSuspectWindow: " +
                $"failedStep={failedStepNo}, cutoff={cutoff}, sedimented={sedimented}, skipped={skipped}, total={bag.Count}");
            return sedimented;
        }

        /// <summary>
        /// Clear pending sediments without flushing (e.g., manual stop, abort).
        /// </summary>
        public static void ClearContext(string runGuid)
        {
            _pendingByRunGuid.TryRemove(runGuid, out _);
        }

        /// <summary>
        /// Get pending count for diagnostics.
        /// </summary>
        public static int GetPendingCount(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid)) return 0;
            return _pendingByRunGuid.TryGetValue(runGuid, out var bag) ? bag.Count : 0;
        }
    }

    /// <summary>
    /// Pending sediment entry: holds all data needed to call
    /// CapabilityLearnedBLL.UpsertVerifiedRunAsync at case completion.
    /// </summary>
    public class PendingSediment
    {
        public int StepNo { get; set; }
        public string Project { get; set; }
        public string Context { get; set; }
        public string Action { get; set; }
        public string TargetType { get; set; }
        public string IntentHintJson { get; set; }
        public string TemplateHash { get; set; }

        /// <summary>
        /// Whether this step is a verify action. If true, the expected field
        /// will be cleared from IntentHintJson before sedimentation (expected
        /// values are page-state-dependent and must not be cached).
        /// </summary>
        public bool IsVerifyAction => string.Equals(Action, "verify", StringComparison.OrdinalIgnoreCase);
    }
}
