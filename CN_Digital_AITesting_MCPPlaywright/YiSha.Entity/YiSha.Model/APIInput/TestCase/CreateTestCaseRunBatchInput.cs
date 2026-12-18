using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace YiSha.Model.APIInput.TestCase
{
    public class CreateTestCaseRunBatchInput
    {
        public string SuiteId { get; set; }
        public List<string> TestCaseIds { get; set; }
        /// <summary>
        /// 环境Id
        /// </summary>
        public string EnvironmentId { get; set; }
        /// <summary>
        /// 模块名称
        /// </summary>
        public string Modules { get; set; }
        /// <summary>
        /// 项目Id
        /// </summary>
        public string ProjectId { get; set; }
        /// <summary>
        /// 变量契约JSON
        /// </summary>
        public string VariableContracts { get; set; }

        /// <summary>
        /// P5-Fix: 是否 Run From Start（从头标准化）。
        /// 前端勾选 RFS 时传 true，batch run 会为所有入队 case 设置 IsRunFromStart=true。
        /// 默认 false（走锁定脚本/标准脚本）。
        /// </summary>
        public bool IsRunFromStart { get; set; } = false;
    }

    /// <summary>
    /// Theme 5: Input for POST /TestCase/EnqueueAllForProject.
    /// Enqueues all imported (NotRun) test cases for a project via
    /// TestCaseEnqueueService. Called by the Python pipeline auto_execute
    /// stage (with explicit TestCaseIds) and the Harness Console CTA banner
    /// (with just ProjectId).
    /// </summary>
    public class EnqueueAllForProjectInput
    {
        /// <summary>Project ID (required).</summary>
        public string ProjectId { get; set; }

        /// <summary>Environment ID (required — must be > 0 for enqueue).</summary>
        public string EnvironmentId { get; set; }

        /// <summary>Suite ID (optional — 0 means no suite context).</summary>
        public string SuiteId { get; set; }

        /// <summary>
        /// Optional: specific case IDs to enqueue. When null/empty, enqueues
        /// ALL cases for the project. Used by Python auto_execute to pass
        /// only the cases from case_import_report.json.
        /// </summary>
        public List<string> TestCaseIds { get; set; }
    }

    /// <summary>
    /// Input for POST /TestCase/CleanupStaleAndReenqueueAll.
    /// Batch cleanup of stale Running/NoStart RunHistory rows + ghost
    /// TestCaseCurrentRunning records, then re-enqueue ALL project cases
    /// to NoStart for a clean execution slate.
    /// </summary>
    public class CleanupStaleAndReenqueueInput
    {
        /// <summary>Project ID (required).</summary>
        public string ProjectId { get; set; }

        /// <summary>Environment ID (required — must be > 0 for execution).</summary>
        public string EnvironmentId { get; set; }

        /// <summary>Suite ID (optional — 0 means no suite context).</summary>
        public string SuiteId { get; set; }
    }
}
