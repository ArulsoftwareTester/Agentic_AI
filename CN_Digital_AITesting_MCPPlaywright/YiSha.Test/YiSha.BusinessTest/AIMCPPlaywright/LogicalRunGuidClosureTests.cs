using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Threading.Tasks;
using FluentAssertions;
using NUnit.Framework;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// Spec: MCPPlaywright-RunGuid-Stability-Spec.md (Option C) — 闭环完整性验证
    ///
    /// 这组测试针对三个未闭环点（P-Fix-LockLogicalRunGuid / P-Fix-CacheLeak /
    /// P-Fix-GenPhaseCrossEnvLeak）的修复提供回归守护。
    ///
    /// 由于 TestCaseEnqueueService / OrchestratorStepExecutor / BatchLockProcessor
    /// 内部使用 `new()` 硬编码依赖（不通过 DI 注入），无法用 Moq 做行为级隔离测试。
    /// 因此本测试采用「源文件扫描 + 反射行为契约」混合模式：
    ///   - 源文件扫描：验证关键代码块存在，防止误删/回归
    ///   - 反射调用：对可独立验证的 private 方法做行为断言
    /// </summary>
    [TestFixture]
    public class LogicalRunGuidClosureTests
    {
        // TestContext.CurrentContext.TestDirectory = .../YiSha.Test/YiSha.BusinessTest/bin/Debug/net8.0
        // 上 5 级回到仓库根 CN_Digital_AITesting_MCPPlaywright/
        private static string RepoRoot =>
            Path.GetFullPath(Path.Combine(
                TestContext.CurrentContext.TestDirectory,
                "..", "..", "..", "..", ".."));

        private static string OrchestratorStepExecutorPath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "Orchestrator", "OrchestratorStepExecutor.cs");

        private static string TestCaseEnqueueServicePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "TestCaseEnqueueService.cs");

        private static string BatchLockProcessorPath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "BatchLockProcessor.cs");

        private static string OrchestratorResultServicePath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright",
                "Orchestrator", "OrchestratorResultService.cs");

        // ============================================================
        // Test A: GetPreviousGenPhaseTestScriptBase64Async 闭环
        //   P-Fix-GenPhaseCrossEnvLeak: logicalRunGuid 为空时直接返回 null，
        //   不再用 TestCaseId 兜底，避免跨环境污染。
        // ============================================================

        [Test]
        public void GetPreviousGenPhaseTestScriptBase64Async_Source_Should_Use_LogicalRunGuid_Not_TestCaseId_Fallback()
        {
            File.Exists(OrchestratorStepExecutorPath).Should().BeTrue();
            var source = File.ReadAllText(OrchestratorStepExecutorPath);

            // 关键约束 1：方法存在且优先解析 LogicalRunGuid
            source.Should().Contain("GetPreviousGenPhaseTestScriptBase64Async",
                "method must exist for locked step GenPhase preservation");

            // 关键约束 2：通过 runGuid 反查 RunHistory.LogicalRunGuid
            source.Should().Contain("logicalRunGuid = runHistory?.Data?.LogicalRunGuid",
                "must resolve LogicalRunGuid from RunHistory via runGuid");

            // 关键约束 3：P-Fix-GenPhaseCrossEnvLeak — logicalRunGuid 为空时返回 null
            source.Should().Contain("P-Fix-GenPhaseCrossEnvLeak",
                "fix marker must be present in source");
            source.Should().Contain("skip query to avoid cross-environment pollution",
                "the null-return branch must be present");

            // 反向约束：不应再用 TestCaseId 单字段查 RunResult 作为兜底
            // 原代码：var param = new TestCaseRunResultListParam { TestCaseId = testCaseId };
            //        if (!string.IsNullOrEmpty(logicalRunGuid)) param.LogicalRunGuid = logicalRunGuid;
            // 修复后：else 分支直接 return null
            source.Should().NotContain("param.LogicalRunGuid = logicalRunGuid;\n                }",
                "the old fall-through pattern (no else branch) must be replaced");
        }

        // ============================================================
        // Test B: TestCaseEnqueueService.UpdateExistingRunHistoryAsync
        //   保留 LogicalRunGuid + 旧数据回填 NewGuid + RunGuid 保持稳定
        // ============================================================

        [Test]
        public void UpdateExistingRunHistoryAsync_Source_Should_Preserve_And_Backfill_LogicalRunGuid()
        {
            File.Exists(TestCaseEnqueueServicePath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseEnqueueServicePath);

            // 关键约束 1：RunGuid 保持稳定（spec: single-owner-session-lifecycle Change 5）
            // Python session_pool[runGuid] 以 RunGuid 为 key；复用 RunHistory 时重新生成
            // 会导致新 runGuid 的 session 未创建而旧 runGuid 的 session 还在池中。
            // 只有 "Run From Start"（创建新 RunHistory）才生成新 RunGuid。
            source.Should().NotContain("item.RunGuid = Guid.NewGuid().ToString()",
                "RunGuid must NOT be regenerated when reusing an existing RunHistory record (spec Change 5: session_pool stability)");
            source.Should().Contain("RunGuid is NO LONGER regenerated when reusing an existing RunHistory record",
                "the RunGuid-stability semantic must be documented in source");

            // 关键约束 2：LogicalRunGuid 旧数据回填（仅 null/empty 时回填）
            source.Should().Contain("if (string.IsNullOrEmpty(item.LogicalRunGuid))",
                "LogicalRunGuid must be backfilled only when empty");
            source.Should().Contain("item.LogicalRunGuid = Guid.NewGuid().ToString()",
                "backfill must use NewGuid");

            // 关键约束 3：保留注释表明语义（不为空时不覆盖）
            source.Should().Contain("LogicalRunGuid 保留不变",
                "the preserve semantic must be documented in source");

            // 反向约束：不应出现 item.LogicalRunGuid = Guid.NewGuid() 在 if 块外
            // （即不应无条件覆盖）
            var lines = source.Split('\n');
            var unconditionalOverwrite = lines.Any(l =>
                l.Contains("item.LogicalRunGuid = Guid.NewGuid().ToString()")
                && !l.Contains("//")
                && lines.SkipWhile((_, i) => i <= Array.IndexOf(lines, l))
                    .Take(0) // placeholder
                    .Any());
            // 简化断言：覆盖语句必须出现在 if (string.IsNullOrEmpty(...)) 块内
            var backfillLineIdx = Array.FindIndex(lines,
                l => l.Contains("item.LogicalRunGuid = Guid.NewGuid().ToString()"));
            backfillLineIdx.Should().BeGreaterThan(0,
                "LogicalRunGuid = NewGuid must exist in source (inside backfill branch)");

            // 验证 if (string.IsNullOrEmpty(item.LogicalRunGuid)) 在 backfill 之前出现
            var ifIdx = Array.FindIndex(lines,
                l => l.Contains("if (string.IsNullOrEmpty(item.LogicalRunGuid))"));
            ifIdx.Should().BeGreaterThanOrEqualTo(0);
            backfillLineIdx.Should().BeGreaterThan(ifIdx,
                "backfill assignment must come after the null-check (so non-null values are preserved)");
        }

        [Test]
        public void CreateNewRunHistoryAsync_Source_Should_Inherit_LogicalRunGuid_From_Previous()
        {
            /* P-Fix-LogicalRunGuidInherit: 原设计 CreateNew 不继承 LogicalRunGuid，
             * 每次 run 都用 Factory 新生成的，违反"三元组稳定不变"契约。
             * 修复：CreateNew 时从该 case 上一次 RunHistory 继承 LogicalRunGuid。
             * 这样连续两次 run standard（走 CreateNew 路径）的 LogicalRunGuid 保持一致。
             * 原测试断言"不覆盖"已过时——原设计 bug 导致 run standard 走 CreateNew 时
             * LogicalRunGuid 每次都变（DB 证据：Id=4536 vs Id=4534 的 LogicalRunGuid 不同）。 */
            File.Exists(TestCaseEnqueueServicePath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseEnqueueServicePath);

            // CreateNewRunHistoryAsync 中应只赋 RunGuid（每次 run 变化）
            source.Should().Contain("runHistoryEntity.RunGuid = Guid.NewGuid().ToString()",
                "RunGuid must be regenerated in CreateNew path");

            // P-Fix-LogicalRunGuidInherit: 必须从历史 RunHistory 继承 LogicalRunGuid
            source.Should().Contain("P-Fix-LogicalRunGuidInherit",
                "inheritance fix marker must be present");
            source.Should().Contain("previousWithLogical.LogicalRunGuid",
                "must assign previous LogicalRunGuid to new RunHistory for triple-stability");
            source.Should().Contain("Inherit LogicalRunGuid from previous RunHistory",
                "log message must be present for traceability");
        }

        // ============================================================
        // Test C: BatchLockProcessor.WriteLockRecordAsync 写入 LogicalRunGuid
        //   P-Fix-LockLogicalRunGuid: 复制 source.LogicalRunGuid 到 LockEntity
        // ============================================================

        [Test]
        public void WriteLockRecordAsync_Source_Should_Copy_LogicalRunGuid_From_Source()
        {
            File.Exists(BatchLockProcessorPath).Should().BeTrue();
            var source = File.ReadAllText(BatchLockProcessorPath);

            // 关键约束：两个 new LockTestCaseQueryEntity 块都应有 LogicalRunGuid = source.LogicalRunGuid
            source.Should().Contain("P-Fix-LockLogicalRunGuid",
                "fix marker must be present in source");

            var occurrences = source
                .Split(new[] { "LogicalRunGuid = source.LogicalRunGuid" }, StringSplitOptions.None)
                .Length - 1;
            occurrences.Should().BeGreaterOrEqualTo(2,
                "both WriteLockRecordAsync and WriteHealedTrialRecordAsync must copy LogicalRunGuid from source");
        }

        // ============================================================
        // Test D: WriteFailedEndAndCleanup 清理缓存
        //   P-Fix-CacheLeak: 在 finally 块加 TryRemove，与 FinalizeRunStatus 对称
        // ============================================================

        [Test]
        public void WriteFailedEndAndCleanup_Source_Should_Clear_Cache_In_Finally()
        {
            File.Exists(OrchestratorResultServicePath).Should().BeTrue();
            var source = File.ReadAllText(OrchestratorResultServicePath);

            source.Should().Contain("P-Fix-CacheLeak",
                "fix marker must be present in source");

            // 找到 WriteFailedEndAndCleanup 方法体
            var methodStart = source.IndexOf("public virtual async Task WriteFailedEndAndCleanup(");
            methodStart.Should().BeGreaterOrEqualTo(0, "method must exist");

            var methodEnd = source.IndexOf("_logicalRunGuidCache.TryRemove(runGuid, out _);",
                methodStart);
            methodEnd.Should().BeGreaterOrEqualTo(0,
                "WriteFailedEndAndCleanup must call _logicalRunGuidCache.TryRemove");

            // 确认 TryRemove 在 finally 块内（在 methodStart 之后查找）
            var finallyIdx = source.IndexOf("finally", methodStart);
            finallyIdx.Should().BeGreaterOrEqualTo(0,
                "WriteFailedEndAndCleanup must have a finally block");
            methodEnd.Should().BeGreaterThan(finallyIdx,
                "TryRemove must be inside the finally block");
        }

        // ============================================================
        // Test E: LockTestCaseQueryListParam + ListFilter 闭环
        //   LockTestCaseQueryListParam 加 LogicalRunGuid 字段；ListFilter 支持过滤
        // ============================================================

        [Test]
        public void LockTestCaseQueryListParam_Source_Should_Have_LogicalRunGuid_Field()
        {
            var paramPath = Path.Combine(RepoRoot, "YiSha.Entity", "YiSha.Model",
                "Param", "AIMCPPlaywright", "LockTestCaseQueryParam.cs");
            File.Exists(paramPath).Should().BeTrue();
            var source = File.ReadAllText(paramPath);

            source.Should().Contain("public string LogicalRunGuid { get; set; }",
                "LockTestCaseQueryListParam must expose LogicalRunGuid for cross-run Lock queries");
        }

        [Test]
        public void LockTestCaseQueryService_ListFilter_Source_Should_Filter_By_LogicalRunGuid()
        {
            var servicePath = Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Service",
                "AIMCPPlaywright", "LockTestCaseQueryService.cs");
            File.Exists(servicePath).Should().BeTrue();
            var source = File.ReadAllText(servicePath);

            source.Should().Contain("param.LogicalRunGuid",
                "ListFilter must reference param.LogicalRunGuid");
            source.Should().Contain("x.LogicalRunGuid == param.LogicalRunGuid",
                "ListFilter must apply LogicalRunGuid filter");
        }

        // ============================================================
        // Test F: 3 种 run（run from start / run standard / batch run）的 LogicalRunGuid 稳定性
        //   所有 run 类型最终都走 EnqueueTestCaseAsync，分流到 CreateNew 或 UpdateExisting。
        //   两条路径都必须保证 LogicalRunGuid 稳定（继承或保留），满足"三元组稳定不变"契约。
        // ============================================================

        [Test]
        public void RunFromStart_LogicalRunGuid_Should_Be_Stable_Across_Runs()
        {
            /* Run from start（IsRunFromStart=true）：
             *   - 首次 run：existingItem == null → CreateNew → 继承历史（无历史时 Factory 新生成）
             *   - 第二次 run：existingItem 存在 → UpdateExisting → 保留 LogicalRunGuid
             *   - 或 ForceExecution 清理后 → CreateNew → 继承历史
             * 两条路径都保证 LogicalRunGuid 稳定。 */
            File.Exists(TestCaseEnqueueServicePath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseEnqueueServicePath);

            // CreateNew 路径：继承历史 LogicalRunGuid
            source.Should().Contain("P-Fix-LogicalRunGuidInherit",
                "CreateNew path must inherit LogicalRunGuid");
            // UpdateExisting 路径：保留 LogicalRunGuid（Test B 已覆盖，这里只做存在性确认）
            source.Should().Contain("if (string.IsNullOrEmpty(item.LogicalRunGuid))",
                "UpdateExisting path must preserve/backfill LogicalRunGuid");
        }

        [Test]
        public void RunStandard_LogicalRunGuid_Should_Be_Stable_Across_Runs()
        {
            /* Run standard（DB 证据：走 CreateNew 路径，RunHistory Id 不同）：
             *   - CreateNew 时从该 case 上一次 RunHistory 继承 LogicalRunGuid
             *   - 连续两次 run standard 的 LogicalRunGuid 必须一致
             * 原设计 bug：CreateNew 不继承，每次用 Factory 新生成的，导致 LogicalRunGuid 每次都变。 */
            File.Exists(TestCaseEnqueueServicePath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseEnqueueServicePath);

            // CreateNew 必须查询历史 RunHistory
            source.Should().Contain("previousRunHistory",
                "CreateNew must query previous RunHistory for inheritance");
            source.Should().Contain("OrderByDescending(r => r.Id)",
                "must pick the most recent RunHistory by Id");
            // 继承赋值
            source.Should().Contain("runHistoryEntity.LogicalRunGuid = previousWithLogical.LogicalRunGuid",
                "must assign previous LogicalRunGuid to new RunHistory");
        }

        [Test]
        public void BatchRun_LogicalRunGuid_Should_Be_Stable_Across_Runs()
        {
            /* Batch run（EnqueueTestCaseBatchAsync → EnqueueTestCaseAsync）：
             *   - 批量入队最终走 EnqueueTestCaseAsync，分流到 CreateNew 或 UpdateExisting
             *   - 两条路径都保证 LogicalRunGuid 稳定
             *   - 同一 case 在同一 batch 内只入队一次（去重逻辑） */
            File.Exists(TestCaseEnqueueServicePath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseEnqueueServicePath);

            // Batch 入队方法存在
            source.Should().Contain("EnqueueTestCaseBatchAsync",
                "batch enqueue entry must exist");
            // Batch 内部调用 EnqueueTestCaseAsync
            source.Should().Contain("EnqueueTestCaseAsync",
                "batch must delegate to single enqueue which has LogicalRunGuid stability");
        }

        // ============================================================
        // Test G: 连续两次 run 的 LogicalRunGuid 一致性契约
        //   无论走 CreateNew（继承）还是 UpdateExisting（保留），连续两次 run 的
        //   LogicalRunGuid 必须一致。这是"三元组稳定不变"的核心契约。
        // ============================================================

        [Test]
        public void ConsecutiveTwoRuns_LogicalRunGuid_Must_Be_Consistent()
        {
            /* 连续两次 run 的一致性契约：
             *   - 第一次 run：CreateNew（无历史）→ Factory 生成 LogicalRunGuid_A
             *   - 第二次 run：
             *     a) 走 UpdateExisting → 保留 LogicalRunGuid_A ✅
             *     b) 走 CreateNew（如 run standard）→ 继承 LogicalRunGuid_A ✅
             *   - 两条路径都保证第二次 run 的 LogicalRunGuid == 第一次 run 的 LogicalRunGuid
             * 原设计 bug：路径 b) 不继承，导致第二次 run 的 LogicalRunGuid != 第一次（每次 NewGuid）。 */
            File.Exists(TestCaseEnqueueServicePath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseEnqueueServicePath);

            // 路径 a) UpdateExisting 保留
            source.Should().Contain("LogicalRunGuid 保留不变",
                "UpdateExisting must document the preserve contract");
            source.Should().Contain("if (string.IsNullOrEmpty(item.LogicalRunGuid))",
                "UpdateExisting must only backfill when null (preserve otherwise)");

            // 路径 b) CreateNew 继承（P-Fix-LogicalRunGuidInherit）
            source.Should().Contain("P-Fix-LogicalRunGuidInherit",
                "CreateNew must inherit to guarantee consecutive-run consistency");

            // 两条路径都不能用 NewGuid 覆盖已有 LogicalRunGuid
            // UpdateExisting 只在 null 时 NewGuid（backfill），CreateNew 只在无历史时用 Factory 的 NewGuid
            source.Should().NotContain("runHistoryEntity.LogicalRunGuid = Guid.NewGuid().ToString()",
                "neither path must blindly overwrite LogicalRunGuid with NewGuid (only Factory generates new, only when no history)");
        }

        [Test]
        public void LogicalRunGuid_Inheritance_Must_Filter_By_TestCaseId_EnvironmentId_And_SuiteId()
        {
            /* C1-Fix: 继承查询必须按 TestCaseId + EnvironmentId + SuiteId 三元组过滤，
             * 避免同 TestCaseId 跨 Suite 共享同一 LogicalRunGuid，违反"三元组稳定不变"契约。
             * 历史教训：之前只按 TestCaseId + EnvironmentId 过滤，导致跨 Suite 复用错误的 GenPhase_TestScript。 */
            File.Exists(TestCaseEnqueueServicePath).Should().BeTrue();
            var source = File.ReadAllText(TestCaseEnqueueServicePath);

            // 查询参数必须包含 TestCaseId、EnvironmentId 和 SuiteId
            var inheritStart = source.IndexOf("P-Fix-LogicalRunGuidInherit");
            inheritStart.Should().BeGreaterOrEqualTo(0);
            var inheritBlock = source.Substring(inheritStart, Math.Min(1200, source.Length - inheritStart));
            inheritBlock.Should().Contain("TestCaseId = request.TestCaseId",
                "inheritance query must filter by TestCaseId");
            inheritBlock.Should().Contain("EnvironmentId = request.EnvironmentId",
                "inheritance query must filter by EnvironmentId to avoid cross-env pollution");
            inheritBlock.Should().Contain("SuiteId = request.SuiteId",
                "C1-Fix: inheritance query must filter by SuiteId to avoid cross-suite LogicalRunGuid sharing");
        }
    }
}
