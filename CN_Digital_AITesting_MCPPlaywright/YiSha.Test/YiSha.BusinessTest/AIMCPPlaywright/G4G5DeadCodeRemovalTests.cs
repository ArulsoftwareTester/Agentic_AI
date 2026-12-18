using System;
using System.IO;
using System.Linq;
using System.Reflection;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// Spec: MCPPlaywright-RunGuid-Stability-Spec.md (Phase P0)
    ///
    /// G4/G5 死代码删除验证：
    ///   - G4: CliRunBLL.cs L104 原 cliRunGuid 同时被用作 (1) BatchPreprocess runBatchGuid（有用）
    ///         和 (2) EnqueueTestCaseRequest.RunGuid（死代码）。已删除 (2) 的传播。
    ///   - G5: TestCaseController.cs L3065-L3134 的 dead private methods
    ///         CreateNewRunHistoryAsync / UpdateExistingRunHistoryAsync（无调用者）。
    ///
    /// 这些测试用反射 + 源文件扫描验证死代码确实已删除，防止未来回归。
    /// </summary>
    [TestFixture]
    public class G4G5DeadCodeRemovalTests
    {
        // TestContext.CurrentContext.TestDirectory = .../YiSha.Test/YiSha.BusinessTest/bin/Debug/net8.0
        // 上 5 级回到仓库根 CN_Digital_AITesting_MCPPlaywright/
        private static string RepoRoot =>
            Path.GetFullPath(Path.Combine(
                TestContext.CurrentContext.TestDirectory,
                "..", "..", "..", "..", ".."));

        private static string TestCaseControllerPath =>
            Path.Combine(RepoRoot, "YiSha.Web", "YiSha.Admin.WebApi", "Controllers", "TestCaseController.cs");

        private static string CliRunBllPath =>
            Path.Combine(RepoRoot, "YiSha.Business", "YiSha.Business", "AIMCPPlaywright", "CliRunBLL.cs");

        /// <summary>
        /// G5: TestCaseController.cs 不应再包含 private CreateNewRunHistoryAsync 方法定义。
        ///     CreateTestCaseStandardRun 已改用 _enqueueService.EnqueueTestCaseAsync。
        ///     TestCaseEnqueueService 中的同名方法是活代码，不受此约束。
        /// </summary>
        [Test]
        public void TestCaseController_Source_Should_Not_Contain_Private_CreateNewRunHistoryAsync()
        {
            File.Exists(TestCaseControllerPath).Should().BeTrue(
                $"test requires source file at: {TestCaseControllerPath}");

            var source = File.ReadAllText(TestCaseControllerPath);

            // 移除注释/字符串中的字面量后再检查（保守起见，要求匹配方法签名模式）
            var hasPrivateCreateNew = source.Contains("private async Task<TData<string>> CreateNewRunHistoryAsync(")
                || source.Contains("private Task<TData<string>> CreateNewRunHistoryAsync(");

            hasPrivateCreateNew.Should().BeFalse(
                "G5: TestCaseController.CreateNewRunHistoryAsync is dead code (no caller) and must be removed. " +
                "CreateTestCaseStandardRun should use _enqueueService.EnqueueTestCaseAsync instead. " +
                "If this fails, the G5 dead code was reintroduced.");
        }

        /// <summary>
        /// G5: TestCaseController.cs 不应再包含 private UpdateExistingRunHistoryAsync 方法定义。
        /// </summary>
        [Test]
        public void TestCaseController_Source_Should_Not_Contain_Private_UpdateExistingRunHistoryAsync()
        {
            File.Exists(TestCaseControllerPath).Should().BeTrue(
                $"test requires source file at: {TestCaseControllerPath}");

            var source = File.ReadAllText(TestCaseControllerPath);

            var hasPrivateUpdateExisting = source.Contains("private async Task<TData<string>> UpdateExistingRunHistoryAsync(")
                || source.Contains("private Task<TData<string>> UpdateExistingRunHistoryAsync(");

            hasPrivateUpdateExisting.Should().BeFalse(
                "G5: TestCaseController.UpdateExistingRunHistoryAsync is dead code (no caller) and must be removed.");
        }

        /// <summary>
        /// G4 互补断言：TestCaseEnqueueService 中的 CreateNewRunHistoryAsync / UpdateExistingRunHistoryAsync
        /// 必须仍然存在（活代码），避免误删。
        /// </summary>
        [Test]
        public void TestCaseEnqueueService_Should_Keep_Live_CreateNewRunHistoryAsync_And_UpdateExistingRunHistoryAsync()
        {
            var enqueueServiceType = typeof(TestCaseEnqueueService);

            var createNew = enqueueServiceType.GetMethod(
                "CreateNewRunHistoryAsync",
                BindingFlags.Instance | BindingFlags.NonPublic,
                binder: null,
                types: new[] { typeof(EnqueueTestCaseRequest) },
                modifiers: null);

            var updateExisting = enqueueServiceType.GetMethod(
                "UpdateExistingRunHistoryAsync",
                BindingFlags.Instance | BindingFlags.NonPublic,
                binder: null,
                types: new[] { typeof(TestCaseRunHistoryEntity), typeof(EnqueueTestCaseRequest) },
                modifiers: null);

            createNew.Should().NotBeNull(
                "TestCaseEnqueueService.CreateNewRunHistoryAsync is live code (called by EnqueueTestCaseAsync) " +
                "and must NOT be removed when deleting G5 dead code from TestCaseController.");
            updateExisting.Should().NotBeNull(
                "TestCaseEnqueueService.UpdateExistingRunHistoryAsync is live code " +
                "and must NOT be removed when deleting G5 dead code from TestCaseController.");
        }

        /// <summary>
        /// G4: CliRunBLL.cs 中不应再出现 `RunGuid = cliRunGuid` 或 `RunGuid = runBatchGuid` 形式
        /// 向 EnqueueTestCaseRequest 传播 RunGuid 的代码。
        /// </summary>
        [Test]
        public void CliRunBLL_Source_Should_Not_Propagate_RunGuid_To_EnqueueTestCaseRequest()
        {
            File.Exists(CliRunBllPath).Should().BeTrue(
                $"test requires source file at: {CliRunBllPath}");

            var source = File.ReadAllText(CliRunBllPath);

            // 检查 EnqueueTestCaseRequest 初始化块中是否还有 RunGuid 赋值
            // 允许在注释中提到，但代码赋值应被删除
            var lines = source.Split('\n');
            var codeLines = lines
                .Where(l => !l.TrimStart().StartsWith("//"))
                .Where(l => !l.TrimStart().StartsWith("/*") && !l.TrimStart().StartsWith("*"))
                .ToList();

            var runGuidPropagation = codeLines.FirstOrDefault(l =>
                l.Contains("RunGuid =") && l.Contains("cliRunGuid"));

            runGuidPropagation.Should().BeNull(
                "G4: CliRunBLL must not propagate cliRunGuid to EnqueueTestCaseRequest.RunGuid (dead code, " +
                "EnqueueTestCaseAsync does not read request.RunGuid). Only runBatchGuid for BatchPreprocess is kept.");
        }

        /// <summary>
        /// G4: CliRunBLL.cs 中应仍保留 runBatchGuid 局部变量（BatchPreprocess 使用，活代码）。
        /// </summary>
        [Test]
        public void CliRunBLL_Source_Should_Keep_runBatchGuid_For_BatchPreprocess()
        {
            File.Exists(CliRunBllPath).Should().BeTrue();
            var source = File.ReadAllText(CliRunBllPath);

            source.Contains("runBatchGuid").Should().BeTrue(
                "G4 only removes the RunGuid propagation to EnqueueTestCaseRequest. " +
                "runBatchGuid is used by BatchPreprocess and must be retained.");
            source.Contains("BatchPreprocessAsync").Should().BeTrue(
                "BatchPreprocessAsync call site must remain (live code)");
        }

        /// <summary>
        /// G4 关键断言：EnqueueTestCaseRequest.RunGuid 属性应仍然存在（保留向后兼容），
        /// 但 EnqueueTestCaseService 不应读取它（由 TestCaseEnqueueService 自己生成 RunGuid）。
        /// 此属性保留是为了避免破坏序列化/反序列化场景。
        /// </summary>
        [Test]
        public void EnqueueTestCaseRequest_RunGuid_Property_Should_Remain_For_Backward_Compat()
        {
            var requestType = typeof(EnqueueTestCaseRequest);
            var runGuidProp = requestType.GetProperty("RunGuid");

            runGuidProp.Should().NotBeNull(
                "EnqueueTestCaseRequest.RunGuid property is retained for backward compatibility " +
                "(serialization/old callers). G4 only removes CliRunBLL's propagation to this property.");
            runGuidProp.PropertyType.Should().Be(typeof(string));
        }
    }
}
