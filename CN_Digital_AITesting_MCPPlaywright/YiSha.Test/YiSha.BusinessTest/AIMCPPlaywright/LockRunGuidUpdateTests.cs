using System;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using FluentAssertions;
using NUnit.Framework;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// Spec: Run Standard 时 Lock 表 RunGuid 联动更新
    ///
    /// 核心原则：一旦有用户变量的步骤被锁定后就不要动 Lock 表内容（GenPhase_TestScript 等），
    /// 因为 lock 后的 run 走 LockRoute，Lock 表决定执行内容。
    /// 但 RunGuid 需要更新成新 run 的值，使 Lock 表与 RunHistory 的 RunGuid 保持一致。
    ///
    /// 依据：LogicalRunGuid 按 (TestCaseId+EnvironmentId+SuiteId) 三元组稳定不变。
    /// </summary>
    [TestFixture]
    public class LockRunGuidUpdateTests
    {
        // 上 5 级回到仓库根
        private static string RepoRoot =>
            Path.GetFullPath(Path.Combine(
                TestContext.CurrentContext.TestDirectory,
                "..", "..", "..", "..", ".."));

        private static string LockTestCaseQueryServicePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Service", "AIMCPPlaywright",
                "LockTestCaseQueryService.cs");

        private static string TestCaseEnqueueServicePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "TestCaseEnqueueService.cs");

        // ============================================================
        // Test 1: LockTestCaseQueryService.UpdateRunGuidByLogicalRunGuidAsync
        //   方法存在 + SQL 语义正确（只 update RunGuid，不 delete，不触碰其他字段）
        // ============================================================
        [Test]
        public void UpdateRunGuidByLogicalRunGuidAsync_Should_Exist_And_Only_Update_RunGuid_Field()
        {
            File.Exists(LockTestCaseQueryServicePath).Should().BeTrue();
            var source = File.ReadAllText(LockTestCaseQueryServicePath);

            // 关键约束 1：方法存在
            source.Should().Contain("UpdateRunGuidByLogicalRunGuidAsync",
                "method must exist for Run Standard Lock RunGuid update");

            // 关键约束 2：SQL 用 LogicalRunGuid 作为 WHERE 条件
            source.Should().Contain("where LogicalRunGuid=@LogicalRunGuid",
                "SQL must filter by LogicalRunGuid (triple-stable identity)");

            // 关键约束 3：SQL 只 update RunGuid 字段
            source.Should().Contain("set RunGuid=@NewRunGuid",
                "SQL must only update RunGuid field");

            // 反向约束 1：不应出现 delete（Run Standard 不删除 Lock 记录）
            source.Should().NotContain("delete from [dbo].[LockTestCaseQueryEntity] where LogicalRunGuid",
                "Run Standard must NOT delete Lock records by LogicalRunGuid");

            // 反向约束 2：不应 update GenPhase_TestScript（核心原则：lock 后不动内容）
            source.Should().NotContain("set GenPhase_TestScript=@NewRunGuid",
                "must not touch GenPhase_TestScript field");
        }

        // ============================================================
        // Test 2: 参数校验 — logicalRunGuid 或 newRunGuid 为空时返回 0
        // ============================================================
        [Test]
        public void UpdateRunGuidByLogicalRunGuidAsync_Should_Guard_Against_Null_Empty_Args()
        {
            File.Exists(LockTestCaseQueryServicePath).Should().BeTrue();
            var source = File.ReadAllText(LockTestCaseQueryServicePath);

            // 关键约束：空参数直接返回 0，不执行 SQL
            source.Should().Contain("string.IsNullOrEmpty(logicalRunGuid) || string.IsNullOrEmpty(newRunGuid)",
                "must guard against null/empty arguments");
            source.Should().Contain("return 0",
                "must return 0 for invalid arguments");
        }

        // ============================================================
        // Test 3: TestCaseEnqueueService.UpdateExistingRunHistoryAsync
        //   Run Standard (!CleanLockRecords) 时调用 update
        // ============================================================
        [Test]
        public void UpdateExistingRunHistoryAsync_Should_Call_UpdateLockRunGuid_When_RunStandard()
        {
            File.Exists(TestCaseEnqueueServicePath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseEnqueueServicePath);

            // 关键约束 1：调用条件 — Run Standard (!CleanLockRecords)
            source.Should().Contain("!request.CleanLockRecords",
                "must only update Lock RunGuid when NOT cleaning lock records (Run Standard)");

            // 关键约束 2：调用 UpdateRunGuidByLogicalRunGuidAsync
            source.Should().Contain("UpdateRunGuidByLogicalRunGuidAsync",
                "must call UpdateRunGuidByLogicalRunGuidAsync for Run Standard");

            // 关键约束 3：用 item.LogicalRunGuid 和 item.RunGuid 作为参数
            source.Should().Contain("item.LogicalRunGuid, item.RunGuid",
                "must pass current LogicalRunGuid and new RunGuid");

            // 关键约束 4：有日志记录（可追溯）
            source.Should().Contain("[Enqueue] Update Lock RunGuid by LogicalRunGuid",
                "must log the update for traceability");

            // 关键约束 5：有 try-catch 保护（不影响主流程）
            source.Should().Contain("Update Lock RunGuid failed",
                "must catch errors without breaking main flow");
        }

        // ============================================================
        // Test 4: Run From Start (CleanLockRecords=true) 时不调用 update
        //   Run From Start 走删除重建逻辑，不需要 update
        // ============================================================
        [Test]
        public void RunFromStart_Should_Not_Call_UpdateLockRunGuid()
        {
            File.Exists(TestCaseEnqueueServicePath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseEnqueueServicePath);

            // 验证 update 调用在 !request.CleanLockRecords 条件块内
            var lines = source.Split('\n');
            var updateIdx = Array.FindIndex(lines,
                l => l.Contains("UpdateRunGuidByLogicalRunGuidAsync"));
            updateIdx.Should().BeGreaterThanOrEqualTo(0,
                "UpdateRunGuidByLogicalRunGuidAsync call must exist");

            // 向上查找最近的 if 条件
            var conditionIdx = -1;
            for (int i = updateIdx; i >= 0; i--)
            {
                if (lines[i].Contains("!request.CleanLockRecords"))
                {
                    conditionIdx = i;
                    break;
                }
            }
            conditionIdx.Should().BeGreaterThanOrEqualTo(0,
                "update call must be guarded by !request.CleanLockRecords condition");
            conditionIdx.Should().BeLessThan(updateIdx,
                "condition must appear before the update call");
        }

        // ============================================================
        // Test 5: 核心原则守护 — Lock 表内容字段不被 update 逻辑触碰
        //   核心原则：lock 后的步骤走 LockRoute，Lock 表决定执行内容，
        //   所以 GenPhase_TestScript / TestScript 等字段不能被 Run Standard update 逻辑修改。
        // ============================================================
        [Test]
        public void LockTable_Content_Fields_Must_Not_Be_Touched_By_RunGuid_Update()
        {
            File.Exists(LockTestCaseQueryServicePath).Should().BeTrue();
            var source = File.ReadAllText(LockTestCaseQueryServicePath);

            // 定位 UpdateRunGuidByLogicalRunGuidAsync 方法体
            var methodStart = source.IndexOf("UpdateRunGuidByLogicalRunGuidAsync");
            methodStart.Should().BeGreaterThanOrEqualTo(0);

            // 截取方法体（到下一个 #endregion 或方法结尾）
            var methodEnd = source.IndexOf("#endregion", methodStart);
            var methodBody = source.Substring(methodStart,
                methodEnd > methodStart ? methodEnd - methodStart : source.Length - methodStart);

            // 反向约束：方法体内不应 update 以下字段（只 update RunGuid）
            methodBody.Should().NotContain("set GenPhase_TestScript",
                "must not update GenPhase_TestScript (core principle: lock content immutable)");
            methodBody.Should().NotContain("set TestScript",
                "must not update TestScript (core principle: lock content immutable)");
            methodBody.Should().NotContain("set TestSteps",
                "must not update TestSteps (core principle: lock content immutable)");
            methodBody.Should().NotContain("delete from",
                "must not delete any records (Run Standard preserves Lock table)");
        }
    }
}
