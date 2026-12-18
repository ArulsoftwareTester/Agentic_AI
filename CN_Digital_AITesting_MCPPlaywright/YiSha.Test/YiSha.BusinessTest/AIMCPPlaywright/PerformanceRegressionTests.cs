using NUnit.Framework;
using FluentAssertions;
using System;
using System.Collections.Generic;
using System.Linq;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    [TestFixture]
    public class PerformanceRegressionTests
    {
        #region Test 1: MCP Tool Batch Dictionary 逻辑

        private class McpToolStepRelation
        {
            public long TestCaseStepId { get; set; }
            public long MCPToolId { get; set; }
            public string MCPToolName { get; set; }
        }

        private static Dictionary<long, McpToolStepRelation> BuildBatchLookup(IEnumerable<McpToolStepRelation> rawResults)
        {
            if (rawResults == null || !rawResults.Any())
                return new Dictionary<long, McpToolStepRelation>();

            return rawResults
                .GroupBy(x => x.TestCaseStepId)
                .ToDictionary(g => g.Key, g => g.First());
        }

        [Test]
        [Description("T1-01: 空输入返回空字典，TryGetValue 安全")]
        public void BatchLookup_EmptyInput_ReturnsEmpty()
        {
            var emptyList = new List<McpToolStepRelation>();
            var dict = BuildBatchLookup(emptyList);

            dict.Should().BeEmpty();
            dict.TryGetValue(1, out _).Should().BeFalse();
        }

        [Test]
        [Description("T1-02: 单条记录正常命中")]
        public void BatchLookup_SingleRecord_Hit()
        {
            var records = new List<McpToolStepRelation>
            {
                new() { TestCaseStepId = 100, MCPToolId = 5, MCPToolName = "ClickTool" }
            };
            var dict = BuildBatchLookup(records);

            dict.Should().HaveCount(1);
            dict.TryGetValue(100, out var found).Should().BeTrue();
            found.MCPToolId.Should().Be(5);
        }

        [Test]
        [Description("T1-03: 多条记录各自命中，不存在 ID 返回 false")]
        public void BatchLookup_MultiRecord_CorrectLookup()
        {
            var records = new List<McpToolStepRelation>
            {
                new() { TestCaseStepId = 10, MCPToolId = 1 },
                new() { TestCaseStepId = 20, MCPToolId = 2 },
                new() { TestCaseStepId = 30, MCPToolId = 3 },
            };
            var dict = BuildBatchLookup(records);

            dict.Should().HaveCount(3);
            dict.TryGetValue(10, out var r10).Should().BeTrue();
            r10.MCPToolId.Should().Be(1);

            dict.TryGetValue(20, out var r20).Should().BeTrue();
            r20.MCPToolId.Should().Be(2);

            dict.TryGetValue(999, out _).Should().BeFalse();
        }

        [Test]
        [Description("T1-04: 同一个 TestCaseStepId 关联多条 MCPTool 记录 — GroupBy 取 First 不抛异常")]
        public void BatchLookup_DuplicateStepId_NoException_TakesFirst()
        {
            var records = new List<McpToolStepRelation>
            {
                new() { TestCaseStepId = 111, MCPToolId = 10, MCPToolName = "First" },
                new() { TestCaseStepId = 111, MCPToolId = 20, MCPToolName = "Second" },
            };

            Action act = () => BuildBatchLookup(records);
            act.Should().NotThrow();

            var dict = BuildBatchLookup(records);
            dict.Should().HaveCount(1);
            dict.TryGetValue(111, out var found).Should().BeTrue();
            found.MCPToolId.Should().Be(10);
            found.MCPToolName.Should().Be("First");
        }

        [Test]
        [Description("T1-05: Distinct 后批量 — 混合辅助步骤和非辅助步骤只查非辅助")]
        public void BatchLookup_DistinctCollectsOnlyNonAuxiliary()
        {
            var allSteps = new List<(long? Id, string TestSteps)>
            {
                (1, "click button"),
                (2, "navigate to page"),
                (null, "verify text"),
                (3, "Workflow formatted prompt words"),
                (4, "click link"),
            };

            var collectedIds = allSteps
                .Where(s => !s.TestSteps.Contains("Workflow formatted prompt words") && s.Id.HasValue)
                .Select(s => s.Id.Value)
                .Distinct()
                .ToList();

            collectedIds.Should().BeEquivalentTo(new long[] { 1, 2, 4 });
        }

        #endregion

        #region Test 2: RunHistory 排序等价性（C# 内存 vs SQL ROW_NUMBER）

        private class RunHistoryRecord
        {
            public long TestCaseId { get; set; }
            public int RunResult { get; set; }
            public int IsLockQuery { get; set; }
            public DateTime? BaseCreateTime { get; set; }
        }

        private static Dictionary<long, RunHistoryRecord> CSharpOrderByPickFirst(List<RunHistoryRecord> records)
        {
            return records
                .GroupBy(k => k.TestCaseId)
                .ToDictionary(
                    k => k.Key,
                    v => v.OrderByDescending(o => o.BaseCreateTime ?? DateTime.MinValue)
                          .FirstOrDefault()
                );
        }

        private static Dictionary<long, RunHistoryRecord> SqlRowNumberEmulation(List<RunHistoryRecord> records)
        {
            return records
                .GroupBy(x => x.TestCaseId)
                .Select(g => g
                    .Select(x => new
                    {
                        x,
                        RowNum = g.Where(y =>
                            (y.BaseCreateTime ?? DateTime.MinValue) > (x.BaseCreateTime ?? DateTime.MinValue)
                        ).Count() + 1
                    })
                    .Where(ri => ri.RowNum == 1)
                    .Select(ri => ri.x)
                    .First()
                )
                .ToDictionary(r => r.TestCaseId, r => r);
        }

        [Test]
        [Description("T2-01: BaseCreateTime DESC 最新记录排最前（C# 逻辑）")]
        public void Ordering_BaseCreateTimeDesc_CSharp()
        {
            var now = DateTime.UtcNow;
            var records = new List<RunHistoryRecord>
            {
                new() { TestCaseId = 1, RunResult = 1, IsLockQuery = 0, BaseCreateTime = now.AddHours(-1) },
                new() { TestCaseId = 1, RunResult = 2, IsLockQuery = 1, BaseCreateTime = now },
            };

            var result = CSharpOrderByPickFirst(records);
            result[1].RunResult.Should().Be(2);
            result[1].BaseCreateTime.Should().Be(now);
        }

        [Test]
        [Description("T2-02: BaseCreateTime DESC 最新记录排最前（SQL 等价模拟）")]
        public void Ordering_BaseCreateTimeDesc_SqlEquiv()
        {
            var now = DateTime.UtcNow;
            var records = new List<RunHistoryRecord>
            {
                new() { TestCaseId = 1, RunResult = 1, IsLockQuery = 0, BaseCreateTime = now.AddHours(-1) },
                new() { TestCaseId = 1, RunResult = 2, IsLockQuery = 1, BaseCreateTime = now },
            };

            var result = SqlRowNumberEmulation(records);
            result[1].RunResult.Should().Be(2);
            result[1].BaseCreateTime.Should().Be(now);
        }

        [Test]
        [Description("T2-03: 相同 BaseCreateTime 时去重")]
        public void Ordering_SameBaseCreateTime_Distinct()
        {
            var baseTime = new DateTime(2026, 5, 1, 12, 0, 0, DateTimeKind.Utc);
            var records = new List<RunHistoryRecord>
            {
                new() { TestCaseId = 1, RunResult = 10, IsLockQuery = 1, BaseCreateTime = baseTime },
                new() { TestCaseId = 1, RunResult = 20, IsLockQuery = 1, BaseCreateTime = baseTime },
            };

            var result = SqlRowNumberEmulation(records);
            result.Should().ContainKey(1);
        }

        [Test]
        [Description("T2-04: C# 与 SQL 等价排序在复杂数据集上完全一致")]
        public void Ordering_CSharpAndSql_ProduceSameResult()
        {
            var baseTime = new DateTime(2026, 5, 24, 0, 0, 0, DateTimeKind.Utc);
            var records = new List<RunHistoryRecord>
            {
                new() { TestCaseId = 1, RunResult = 10, IsLockQuery = 0, BaseCreateTime = baseTime },
                new() { TestCaseId = 1, RunResult = 20, IsLockQuery = 1, BaseCreateTime = baseTime.AddMinutes(10) },
                new() { TestCaseId = 1, RunResult = 30, IsLockQuery = 1, BaseCreateTime = baseTime.AddMinutes(5) },
                new() { TestCaseId = 1, RunResult = 40, IsLockQuery = 0, BaseCreateTime = baseTime.AddMinutes(30) },
                new() { TestCaseId = 2, RunResult = 50, IsLockQuery = 0, BaseCreateTime = baseTime },
                new() { TestCaseId = 2, RunResult = 60, IsLockQuery = 1, BaseCreateTime = baseTime.AddDays(-1) },
                new() { TestCaseId = 3, RunResult = 70, IsLockQuery = 0, BaseCreateTime = null },
                new() { TestCaseId = 3, RunResult = 80, IsLockQuery = 0, BaseCreateTime = baseTime },
            };

            var csharpResult = CSharpOrderByPickFirst(records);
            var sqlResult = SqlRowNumberEmulation(records);

            csharpResult.Should().HaveSameCount(sqlResult);
            foreach (var kvp in csharpResult)
            {
                sqlResult.Should().ContainKey(kvp.Key);
                sqlResult[kvp.Key].RunResult.Should().Be(kvp.Value.RunResult,
                    $"TestCaseId={kvp.Key}: C# 选 RunResult={kvp.Value.RunResult}, SQL 应相同");
            }
        }

        [Test]
        [Description("T2-05: BaseCreateTime=NULL 不抛异常（null→MinValue 排最后）")]
        public void Ordering_NullBaseCreateTime_NoException_GoesLast()
        {
            var baseTime = new DateTime(2026, 5, 24, 0, 0, 0, DateTimeKind.Utc);
            var records = new List<RunHistoryRecord>
            {
                new() { TestCaseId = 1, RunResult = 100, IsLockQuery = 0, BaseCreateTime = baseTime },
                new() { TestCaseId = 1, RunResult = 200, IsLockQuery = 0, BaseCreateTime = null },
            };

            var result = CSharpOrderByPickFirst(records);
            result[1].RunResult.Should().Be(100, "BaseCreateTime 为 NULL 的记录应排在 MinValue，同 IsLockQuery 下有值的时间在前");
        }

        #endregion
    }
}