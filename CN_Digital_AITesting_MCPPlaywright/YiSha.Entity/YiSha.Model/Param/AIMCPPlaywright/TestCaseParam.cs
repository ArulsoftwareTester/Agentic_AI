using System;
using System.Collections.Generic;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util.Model;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-05-08 14:23
    /// 描 述：实体查询类
    /// </summary>
    public class TestCaseListParam : Pagination
    {
        public List<string>? TestCaseIds { get; set; }
        public string? ProjectId { get; set; }
        public List<long>? ProjectIds { get; set; }
        public string? SuiteId { get; set; }
        public string LibraryId { get; set; }
        public string? TestCaseName { get; set; }
        public string? Module { get; set; }
        public List<string>? ModuleList { get; set; }
        public string? Priority { get; set; }
        public string? Status { get; set; }
        public string? RunResult { get; set; }
        /// <summary>
        /// 角色筛选（按 TestCaseEntity.RoleId 模糊匹配）
        /// </summary>
        public string? Role { get; set; }
        public DateTime? TestDateStart { get; set; }
        public DateTime? TestDateEnd { get; set; }
        public string Teststep { get; set; }
        //library
        public string? testCaseId { get; set; }
        //suiet
        public string? testId { get; set; }

        public List<TestCaseRunStatus> RunStatus { get; set; }
        //标签
        public string Tag { get; set; }
        public bool IsLockQuery { get; set; }
        //版本号
        public string Version { get; set; }
        //状态
        public string MapType { get; set; }
        /// <summary>
        /// 环境Id
        /// </summary>
        public string? EnvironmentId { get; set; }
        /// <summary>
        /// 批次ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long? OptimizeBatchLogId { get; set; }
        /// <summary>
        ///查询原始数据或者预处理数据 1：原始数据 2：预处理数据
        /// </summary>
        public int IsTestCases { get; set; }
        //是否自动化
        public string IsAutomation { get; set; }
        /// <summary>
        /// UI-drift auto-detection (spec: ui-drift-auto-detection): optional
        /// drift filter for the Library / Suite case page list.
        ///   "drifted"     → UiDriftStatus == "drifted"
        ///   "not_drifted" → UiDriftStatus != "drifted"
        ///                   (clean + not_checked + null/empty)
        /// Absent/any other value → no filter (default behavior unchanged).
        /// </summary>
        public string UiDriftStatus { get; set; }
        /// <summary>
        /// Versioned-baseline drift triage (spec: versioned-baseline-drift-triage):
        /// optional filter on TestCaseEntity.DriftBaselineVersion (e.g. "v1.2",
        /// the version a case's changed/unchanged verdict targets). Paired with
        /// UiDriftStatus=changed/unchanged for the Library version-aware stat
        /// filters. Empty → no filter.
        /// </summary>
        public string DriftBaselineVersion { get; set; }
        /// <summary>
        /// 权限墙双轨处置 (spec: role-permission-handling-and-case-dualization):
        /// optional filter on TestCaseEntity.RoleHandleStatus for the Library
        /// "Role Handling (N)" stat block. Accepted values (case-insensitive):
        ///   "role_wall"/"wall"          → role_wall only
        ///   "role_privileged"/"privileged" → role_privileged only
        ///   "needs_human"               → needs_human only
        ///   "handled"                   → any non-empty status
        ///   "none"                      → legacy untouched rows (null / '')
        /// Absent/any other value → no filter (default behavior unchanged).
        /// </summary>
        public string RoleHandleStatus { get; set; }
        /// <summary>
        /// Suite 页 "Full-text search" 服务端关键字（P-Fix-SuiteFullTextSearch,
        /// 2026-09-15）：单个词对 TestId / TestName / Module / TestCaseDetail 做
        /// OR 模糊匹配，替代原先只过滤当前页 10 行的前端本地过滤（用户在
        /// suite 页输入 RunGuid/TestId 片段如 "94cd08" 时当前页无该行 → 误显
        /// 示 "No data"）。空/缺省 → 不过滤，行为不变。
        /// </summary>
        public string Keyword { get; set; }
    }
}
