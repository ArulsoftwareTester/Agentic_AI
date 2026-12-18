using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    public class FailurePatternBLL
    {
        private readonly TestCaseRunHistoryEntityBLL _runHistoryBLL = new TestCaseRunHistoryEntityBLL();

        private static readonly List<FailurePatternDefinition> PatternDefinitions = new()
        {
            new() { PatternId = "LOGIN_TIMEOUT", Keywords = new[] { "login", "timeout", "authentication", "auth", "session expired" }, Category = "Authentication", Description = "Login/authentication timeout failures" },
            new() { PatternId = "ELEMENT_NOT_FOUND", Keywords = new[] { "element", "not found", "selector", "no such element", "not visible", "not clickable" }, Category = "UI Interaction", Description = "Element not found during interaction" },
            new() { PatternId = "NETWORK_ERROR", Keywords = new[] { "network", "connection", "timeout", "refused", "ECONNREFUSED", "ETIMEDOUT", "fetch" }, Category = "Network", Description = "Network connectivity issues" },
            new() { PatternId = "ASSERTION_FAILURE", Keywords = new[] { "assertion", "expected", "actual", "does not match", "not equal", "mismatch" }, Category = "Assertion", Description = "Test assertion failures" },
            new() { PatternId = "PERMISSION_DENIED", Keywords = new[] { "permission", "forbidden", "access denied", "403", "unauthorized" }, Category = "Authorization", Description = "Permission/access denied errors" },
            new() { PatternId = "PAGE_LOAD_ERROR", Keywords = new[] { "page", "load", "navigation", "url", "crash", "load timeout" }, Category = "Navigation", Description = "Page loading/navigation errors" },
            new() { PatternId = "DATA_VALIDATION", Keywords = new[] { "validation", "invalid", "format", "required field" }, Category = "Data", Description = "Data validation errors" }
        };

        public async Task<TData<List<FailurePatternGroup>>> AnalyzeFailurePatternsAsync(long? projectId, long? suiteId, int recentDays = 30)
        {
            var result = new TData<List<FailurePatternGroup>>();
            try
            {
                var param = new TestCaseRunHistoryParam();
                if (projectId.HasValue && projectId.Value > 0)
                    param.ProjectId = projectId.Value.ToString();
                if (suiteId.HasValue && suiteId.Value > 0)
                    param.SuiteId = suiteId.Value;

                var runHistories = await _runHistoryBLL.GetList(param);

                if (runHistories?.Data == null || !runHistories.Data.Any())
                {
                    result.Data = new List<FailurePatternGroup>();
                    result.Tag = 1;
                    return result;
                }

                var cutoffDate = DateTime.Now.AddDays(-recentDays);
                var failedRuns = runHistories.Data
                    .Where(r => r.RunResult == TestCaseRunResult.Failure
                             && r.RunStatus == TestCaseRunStatus.Finished
                             && r.BaseCreateTime >= cutoffDate
                             && !string.IsNullOrEmpty(r.IssueSummary))
                    .OrderByDescending(r => r.BaseCreateTime)
                    .ToList();

                if (!failedRuns.Any())
                {
                    result.Data = new List<FailurePatternGroup>();
                    result.Tag = 1;
                    return result;
                }

                var patternGroups = new Dictionary<string, List<TestCaseRunHistoryEntity>>();
                foreach (var def in PatternDefinitions)
                {
                    patternGroups[def.PatternId] = new List<TestCaseRunHistoryEntity>();
                }
                var unmatched = new List<TestCaseRunHistoryEntity>();

                foreach (var run in failedRuns)
                {
                    var matched = false;
                    var summaryLower = run.IssueSummary.ToLowerInvariant();
                    foreach (var def in PatternDefinitions)
                    {
                        if (def.Keywords.Any(kw => summaryLower.Contains(kw.ToLowerInvariant())))
                        {
                            patternGroups[def.PatternId].Add(run);
                            matched = true;
                            break;
                        }
                    }
                    if (!matched)
                    {
                        unmatched.Add(run);
                    }
                }

                var groups = new List<FailurePatternGroup>();

                foreach (var def in PatternDefinitions)
                {
                    var runs = patternGroups[def.PatternId];
                    if (!runs.Any())
                        continue;

                    groups.Add(new FailurePatternGroup
                    {
                        PatternId = def.PatternId,
                        Category = def.Category,
                        Description = def.Description,
                        FailureCount = runs.Count,
                        Percentage = Math.Round((double)runs.Count / failedRuns.Count * 100, 1),
                        SampleFailures = runs.Take(5).Select(r => new FailurePatternSample
                        {
                            TestCaseId = r.TestCaseId,
                            TestName = r.TestName ?? string.Empty,
                            IssueSummary = r.IssueSummary,
                            BaseCreateTime = r.BaseCreateTime
                        }).ToList()
                    });
                }

                if (unmatched.Any())
                {
                    groups.Add(new FailurePatternGroup
                    {
                        PatternId = "UNKNOWN",
                        Category = "Unknown",
                        Description = "Unmatched failure patterns",
                        FailureCount = unmatched.Count,
                        Percentage = Math.Round((double)unmatched.Count / failedRuns.Count * 100, 1),
                        SampleFailures = unmatched.Take(5).Select(r => new FailurePatternSample
                        {
                            TestCaseId = r.TestCaseId,
                            TestName = r.TestName ?? string.Empty,
                            IssueSummary = r.IssueSummary,
                            BaseCreateTime = r.BaseCreateTime
                        }).ToList()
                    });
                }

                result.Data = groups.OrderByDescending(g => g.FailureCount).ToList();
                result.Tag = 1;
            }
            catch (Exception ex)
            {
                LogHelper.Warn($"AnalyzeFailurePatternsAsync failed for projectId={projectId}, suiteId={suiteId}: {ex.Message}");
                result.Tag = 0;
                result.Message = ex.Message;
            }
            return result;
        }

        public string GetFailurePatternSummary(string issueSummary)
        {
            if (string.IsNullOrEmpty(issueSummary))
                return "UNKNOWN";

            var summaryLower = issueSummary.ToLowerInvariant();
            foreach (var def in PatternDefinitions)
            {
                if (def.Keywords.Any(kw => summaryLower.Contains(kw.ToLowerInvariant())))
                {
                    return def.PatternId;
                }
            }
            return "UNKNOWN";
        }

        public List<FailurePatternDefinition> GetPatternDefinitions()
        {
            return PatternDefinitions.ToList();
        }
    }

    public class FailurePatternDefinition
    {
        public string PatternId { get; set; }
        public string[] Keywords { get; set; }
        public string Category { get; set; }
        public string Description { get; set; }
    }
}
