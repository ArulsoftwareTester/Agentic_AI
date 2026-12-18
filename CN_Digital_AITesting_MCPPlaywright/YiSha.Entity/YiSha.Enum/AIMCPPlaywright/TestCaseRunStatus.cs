using System.ComponentModel;

namespace YiSha.Enum.AIMCPPlaywright
{
    public enum TestCaseRunStatus
    {
        [Description("未运行")]
        NoRun = 0,
        [Description("未开始")]
        NoStart = 1,
        [Description("正在执行")]
        Running = 2,
        [Description("已结束")]
        Finished = 3,
        [Description("等待上游完成")]
        Deferred = 4,
        /// <summary>
        /// 录制中（v3.0 Interactive Case Recorder）— step 失败或用户主动暂停时进入。
        /// AutoJob 显式跳过此状态的 case（不调度、不计入并发）。
        /// 录制完成/超时后回到 Running 继续，或标记 Finished。
        /// Spec: interactive-case-recorder/spec.md §3.4 / §4 Case Recording State
        /// </summary>
        [Description("录制中")]
        Recording = 5,
        /// <summary>
        /// Blocked (P1-Precheck harness-runtime-executability-precheck): the case failed
        /// the runtime executability precheck stage (_80_precheck). The case is still
        /// persisted in DB (so it can be re-checked after a harness/runtime fix), but
        /// it is NOT enqueued into batch runs — TestCaseEnqueueService filters by
        /// RunStatus != Blocked when building the batch.
        ///
        /// Set by case_importer when PrecheckResult = "failed". Cleared by the
        /// Re-run precheck API when a re-check flips the case to "passed"
        /// (RunStatus is reset to NoStart so the case becomes eligible again).
        ///
        /// Distinct from Deferred (4): Deferred means "waiting for upstream" and
        /// AutoJob may pick it up; Blocked means "intentionally held back due to a
        /// known executability failure" and AutoJob must skip it entirely.
        /// </summary>
        [Description("已阻断")]
        Blocked = 6,
        /// <summary>
        /// Failed + awaiting auto-diagnosis (Task 2 SubTask 2.3 — DiagnosticWorker).
        /// Set by OrchestratorStepExecutor when IntentDirect + LLM fallback both
        /// fail (or eligible=false / quota exhausted → direct diagnostic).
        /// DiagnosticWorker scans this status every 60s, calls View AI Analysis
        /// API, stores DiagnosticReport, then transitions to FailedDiagnosticReady.
        ///
        /// AutoJob query (RunStatus == Running) does NOT include this status →
        /// diagnostic-pending cases are NOT picked up by batch scheduler.
        /// Concurrency counter query (Running + Recording) does NOT include
        /// this status either → diagnostic-pending cases release their browser
        /// session immediately (case has already finished execution).
        ///
        /// Spec: restore-llm-fallback-with-throttling-and-incremental-harness
        /// (Task 2 — IntentDirect 失败进诊断 SOP 自动闭环).
        /// </summary>
        [Description("诊断待处理")]
        FailedDiagnosticPending = 7,
        /// <summary>
        /// Diagnosis complete — DiagnosticReport is ready for user review.
        /// Set by DiagnosticWorker after calling FailureAnalysisBLL.GetAiSuggestionAsync
        /// and persisting the result to TestCaseRunResultEntity.DiagnosticReport.
        ///
        /// Frontend shows a "Diagnostic Report" badge/icon on cases with this
        /// status; clicking opens a modal displaying WhatFailed / WhyItFailed /
        /// QuickFix (parsed from DiagnosticReport JSON).
        ///
        /// User resolution paths (per spec "用户修复后重跑"):
        ///   1. Edit IntentHint (DB update) → rerun this case → status flips to
        ///      Running/Finished (existing flow).
        ///   2. Edit standardize prompt → batch re-standardize → rerun.
        ///   3. Edit template → rerun.
        ///   4. Add resolver rule → batch re-resolve → rerun.
        ///
        /// Spec: restore-llm-fallback-with-throttling-and-incremental-harness
        /// (Task 2 SubTask 2.5 — frontend diagnostic report button).
        /// </summary>
        [Description("诊断就绪")]
        FailedDiagnosticReady = 8
    }
}
