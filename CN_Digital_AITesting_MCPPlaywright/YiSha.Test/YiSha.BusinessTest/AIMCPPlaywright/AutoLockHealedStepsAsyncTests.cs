using System.Collections.Generic;
using System.Threading.Tasks;
using FluentAssertions;
using Moq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// P3: BatchLockProcessor.AutoLockHealedStepsAsync 单元测试。
    ///
    /// 核心规则：连续 2 次自愈成功才锁存（避免偶然成功被锁存为不稳定脚本）。
    ///
    /// 测试场景：
    ///   - 空 healedStepNos → SKIP
    ///   - null healedStepNos → SKIP
    ///   - AutoStepLock=false → SKIP
    ///   - 第 1 次自愈成功 → 写试用期记录（IsStepLock=false, LockVersion=1）
    ///   - 第 2 次自愈成功（已有试用期记录）→ 正式锁存（IsStepLock=true, LockVersion=2）
    ///   - 已锁定的 stepNo → 跳过试用期累计
    /// </summary>
    [TestFixture]
    public class AutoLockHealedStepsAsyncTests
    {
        private Mock<LockTestCaseQueryService> _lockServiceMock;
        private Mock<TestCaseBLL> _testCaseBllMock;
        private Mock<TestCaseRunResultService> _runResultServiceMock;
        private List<LockTestCaseQueryEntity> _lockStorage;
        private List<TestCaseRunResultEntity> _runResultStorage;
        private BatchLockProcessor _processor;

        [SetUp]
        public void Setup()
        {
            _lockStorage = new List<LockTestCaseQueryEntity>();
            _runResultStorage = new List<TestCaseRunResultEntity>();

            _lockServiceMock = new Mock<LockTestCaseQueryService>();
            _testCaseBllMock = new Mock<TestCaseBLL>();
            _runResultServiceMock = new Mock<TestCaseRunResultService>();

            /* GetList: 按 TestCaseId+SuiteId 过滤返回内存 storage */
            _lockServiceMock
                .Setup(s => s.GetList(It.IsAny<LockTestCaseQueryListParam>()))
                .Returns<LockTestCaseQueryListParam>(p =>
                    Task.FromResult(new List<LockTestCaseQueryEntity>(
                        _lockStorage.FindAll(e =>
                            (p.TestCaseId == 0 || e.TestCaseId == p.TestCaseId)
                            && (p.SuiteId == 0 || e.SuiteId == 0 || e.SuiteId == p.SuiteId)))));

            /* SaveForm: Id=0 时分配新 ID 插入，Id>0 时更新 */
            _lockServiceMock
                .Setup(s => s.SaveForm(It.IsAny<LockTestCaseQueryEntity>()))
                .Returns<LockTestCaseQueryEntity>(entity =>
                {
                    if (entity.Id == 0 || entity.Id == null)
                    {
                        entity.Id = _lockStorage.Count + 1;
                        _lockStorage.Add(entity);
                    }
                    else
                    {
                        var idx = _lockStorage.FindIndex(e => e.Id == entity.Id);
                        if (idx >= 0) _lockStorage[idx] = entity;
                        else _lockStorage.Add(entity);
                    }
                    return Task.CompletedTask;
                });

            /* DeleteForm: 按 ID 删除 */
            _lockServiceMock
                .Setup(s => s.DeleteForm(It.IsAny<string>()))
                .Returns<string>(ids =>
                {
                    foreach (var idStr in ids.Split(','))
                        if (long.TryParse(idStr, out var id))
                            _lockStorage.RemoveAll(e => e.Id == id);
                    return Task.CompletedTask;
                });

            /* TestCaseBLL: 默认 AutoStepLock=true */
            _testCaseBllMock
                .Setup(b => b.GetEntity(It.IsAny<long>()))
                .ReturnsAsync(new TData<TestCaseEntity>
                {
                    Data = new TestCaseEntity { AutoStepLock = true }
                });

            /* TestCaseRunResultService.GetList: 按 RunGuid 过滤返回内存 storage */
            _runResultServiceMock
                .Setup(s => s.GetList(It.IsAny<TestCaseRunResultListParam>()))
                .Returns<TestCaseRunResultListParam>(p =>
                    Task.FromResult(new List<TestCaseRunResultEntity>(
                        _runResultStorage.FindAll(e => string.IsNullOrEmpty(p.RunGuid) || e.RunGuid == p.RunGuid))));

            _processor = new BatchLockProcessor(
                _lockServiceMock.Object,
                _testCaseBllMock.Object,
                () => _runResultServiceMock.Object);
        }

        /// <summary>辅助：构造一个 RunResult entity。
        /// 注意：
        ///   - TestSteps 必须用 "{stepNo}." 前缀格式，让 ScriptHelper.ParseStepNoFromText 能解析
        ///   - TestScript 必须是 base64 编码（ReplaceHost/StripDebugLogs 内部会解码）</summary>
        private TestCaseRunResultEntity MakeRunResult(long testCaseId, string runGuid, string action, int stepNo)
        {
            return new TestCaseRunResultEntity
            {
                TestCaseId = testCaseId,
                RunGuid = runGuid,
                TestSteps = stepNo + "." + action,  /* "1.click create" 格式，ParseStepNoFromText 可解析 */
                TestScript = YiSha.Util.SecurityHelper.Base64Encoded("async def __exec__():\n    pass"),
                ActualResult = YiSha.Util.SecurityHelper.Base64Encoded("{\"status\":\"passed\"}")
            };
        }

        /// <summary>辅助：构造一个标准化的 testStepCompleteEncoded（含 1 个步骤）。
        /// 注意：JSON 必须用 {"steps":[{"step_no":N,"action":"..."}]} 格式（snake_case）。</summary>
        private static string MakeStepCompleteEncoded(int stepNo, string action)
        {
            var json = "{\"steps\":[{\"step_no\":" + stepNo + ",\"action\":\"" + action + "\"}]}";
            return YiSha.Util.SecurityHelper.Base64Encoded(json);
        }

        [Test]
        public async Task AutoLockHealedStepsAsync_EmptyHealedStepNos_ShouldSkip()
        {
            /* 空入参应 SKIP，不调用任何 service 方法 */
            await _processor.AutoLockHealedStepsAsync(
                testCaseId: 1, suiteId: 1, runGuid: "rg-1",
                testStepCompleteEncoded: "", healedStepNos: new List<int>());

            _lockServiceMock.Verify(s => s.GetList(It.IsAny<LockTestCaseQueryListParam>()), Times.Never);
            _lockServiceMock.Verify(s => s.SaveForm(It.IsAny<LockTestCaseQueryEntity>()), Times.Never);
        }

        [Test]
        public async Task AutoLockHealedStepsAsync_NullHealedStepNos_ShouldSkip()
        {
            await _processor.AutoLockHealedStepsAsync(
                testCaseId: 1, suiteId: 1, runGuid: "rg-1",
                testStepCompleteEncoded: "", healedStepNos: null);

            _lockServiceMock.Verify(s => s.GetList(It.IsAny<LockTestCaseQueryListParam>()), Times.Never);
        }

        [Test]
        public async Task AutoLockHealedStepsAsync_AutoStepLockFalse_ShouldSkip()
        {
            /* AutoStepLock=false 应 SKIP */
            _testCaseBllMock
                .Setup(b => b.GetEntity(It.IsAny<long>()))
                .ReturnsAsync(new TData<TestCaseEntity>
                {
                    Data = new TestCaseEntity { AutoStepLock = false }
                });

            await _processor.AutoLockHealedStepsAsync(
                testCaseId: 1, suiteId: 1, runGuid: "rg-1",
                testStepCompleteEncoded: MakeStepCompleteEncoded(1, "click"),
                healedStepNos: new List<int> { 1 });

            _lockServiceMock.Verify(s => s.SaveForm(It.IsAny<LockTestCaseQueryEntity>()), Times.Never,
                "AutoStepLock=false 时不应写任何 lock 记录");
        }

        [Test]
        public async Task AutoLockHealedStepsAsync_NoRunResults_ShouldSkip()
        {
            /* 无 RunResult 数据应 SKIP（无法找到对应步骤的脚本） */
            await _processor.AutoLockHealedStepsAsync(
                testCaseId: 1, suiteId: 1, runGuid: "rg-missing",
                testStepCompleteEncoded: MakeStepCompleteEncoded(1, "click"),
                healedStepNos: new List<int> { 1 });

            _lockServiceMock.Verify(s => s.SaveForm(It.IsAny<LockTestCaseQueryEntity>()), Times.Never);
        }

        [Test]
        public async Task AutoLockHealedStepsAsync_FirstHealSuccess_ShouldWriteTrialRecord()
        {
            /* 第 1 次自愈成功：应写试用期记录（IsStepLock=false, LockVersion=1） */
            _runResultStorage.Add(MakeRunResult(1, "rg-1", "click create", stepNo: 1));

            await _processor.AutoLockHealedStepsAsync(
                testCaseId: 1, suiteId: 1, runGuid: "rg-1",
                testStepCompleteEncoded: MakeStepCompleteEncoded(1, "click create"),
                healedStepNos: new List<int> { 1 });

            _lockStorage.Should().ContainSingle(e =>
                e.IsStepLock == false
                && e.LockVersion == 1
                && e.StepNo == 1,
                "第 1 次自愈成功应写试用期记录 (IsStepLock=false, LockVersion=1)");
        }

        [Test]
        public async Task AutoLockHealedStepsAsync_SecondHealSuccess_ShouldPromoteToFormalLock()
        {
            /* 已有试用期记录 → 第 2 次自愈成功应升级为正式锁存 */
            _runResultStorage.Add(MakeRunResult(1, "rg-2", "click create", stepNo: 1));
            _lockStorage.Add(new LockTestCaseQueryEntity
            {
                Id = 100,
                TestCaseId = 1,
                SuiteId = 1,
                StepNo = 1,
                IsStepLock = false,
                LockVersion = 1,
                TestSteps = "click create"
            });

            await _processor.AutoLockHealedStepsAsync(
                testCaseId: 1, suiteId: 1, runGuid: "rg-2",
                testStepCompleteEncoded: MakeStepCompleteEncoded(1, "click create"),
                healedStepNos: new List<int> { 1 });

            /* 试用期记录应被删除，正式锁存记录应被写入 */
            _lockStorage.Should().NotContain(e => e.Id == 100, "试用期记录应被删除");
            _lockStorage.Should().Contain(e =>
                e.IsStepLock == true
                && e.StepNo == 1
                && e.LockVersion == 2,
                "第 2 次自愈成功应升级为正式锁存 (IsStepLock=true, LockVersion=2)");
        }

        [Test]
        public async Task AutoLockHealedStepsAsync_AlreadyLocked_ShouldSkipTrialIncrement()
        {
            /* stepNo 已锁定（IsStepLock=true）应跳过试用期累计 */
            _runResultStorage.Add(MakeRunResult(1, "rg-1", "click create", stepNo: 1));
            _lockStorage.Add(new LockTestCaseQueryEntity
            {
                Id = 200,
                TestCaseId = 1,
                SuiteId = 1,
                StepNo = 1,
                IsStepLock = true,    /* 已锁定 */
                LockVersion = 0
            });

            await _processor.AutoLockHealedStepsAsync(
                testCaseId: 1, suiteId: 1, runGuid: "rg-1",
                testStepCompleteEncoded: MakeStepCompleteEncoded(1, "click create"),
                healedStepNos: new List<int> { 1 });

            /* 不应新增任何记录（已锁定的跳过试用期累计） */
            _lockStorage.Should().HaveCount(1, "已锁定的 stepNo 不应新增记录");
            _lockStorage[0].Id.Should().Be(200, "原记录应保持不变");
            _lockServiceMock.Verify(s => s.SaveForm(It.IsAny<LockTestCaseQueryEntity>()), Times.Never,
                "已锁定时不应调用 SaveForm");
        }

        [Test]
        public async Task AutoLockHealedStepsAsync_MultipleHealedSteps_FirstTimeAll_ShouldWriteAllTrials()
        {
            /* 多个 healedStepNos 都是第 1 次自愈成功 → 每个都写试用期记录 */
            _runResultStorage.Add(MakeRunResult(1, "rg-1", "click create", stepNo: 1));
            _runResultStorage.Add(MakeRunResult(1, "rg-1", "fill form", stepNo: 2));

            /* 构造包含 2 个 step 的 testStepCompleteEncoded */
            var json = "{\"steps\":[{\"step_no\":1,\"action\":\"click create\"},{\"step_no\":2,\"action\":\"fill form\"}]}";
            string encoded = YiSha.Util.SecurityHelper.Base64Encoded(json);

            await _processor.AutoLockHealedStepsAsync(
                testCaseId: 1, suiteId: 1, runGuid: "rg-1",
                testStepCompleteEncoded: encoded,
                healedStepNos: new List<int> { 1, 2 });

            _lockStorage.Should().HaveCount(2, "应有 2 个试用期记录");
            _lockStorage.Should().OnlyContain(e => e.IsStepLock == false && e.LockVersion == 1,
                "所有记录都应是试用期 (IsStepLock=false, LockVersion=1)");
        }

        [Test]
        public async Task AutoLockHealedStepsAsync_StepNoNotFoundInRunResults_ShouldSkipThatStep()
        {
            /* healedStepNos 中的某个 stepNo 在 RunResult 中找不到 → 跳过该 step，不抛异常 */
            _runResultStorage.Add(MakeRunResult(1, "rg-1", "click create", stepNo: 1));
            /* RunResult 中没有 stepNo=99 的记录 */

            await _processor.AutoLockHealedStepsAsync(
                testCaseId: 1, suiteId: 1, runGuid: "rg-1",
                testStepCompleteEncoded: MakeStepCompleteEncoded(1, "click create"),
                healedStepNos: new List<int> { 1, 99 });

            /* 只 stepNo=1 写了试用期记录 */
            _lockStorage.Should().ContainSingle(e => e.StepNo == 1, "只有 stepNo=1 应被处理");
        }

        [Test]
        public async Task AutoLockHealedStepsAsync_InvalidStepNo_ShouldSkip()
        {
            /* stepNo <= 0 应跳过 */
            _runResultStorage.Add(MakeRunResult(1, "rg-1", "click create", stepNo: 1));

            await _processor.AutoLockHealedStepsAsync(
                testCaseId: 1, suiteId: 1, runGuid: "rg-1",
                testStepCompleteEncoded: MakeStepCompleteEncoded(1, "click create"),
                healedStepNos: new List<int> { 0, -1 });

            _lockServiceMock.Verify(s => s.SaveForm(It.IsAny<LockTestCaseQueryEntity>()), Times.Never,
                "无效 stepNo 应跳过");
        }

        [Test]
        public async Task AutoLockHealedStepsAsync_TrialRecordWithIsStepLockTrue_ShouldNotBeTreatedAsTrial()
        {
            /* 边界：IsStepLock=true + LockVersion=1 不应被视为试用期记录
             * （试用期记录的判定条件是 IsStepLock=false + LockVersion>0） */
            _runResultStorage.Add(MakeRunResult(1, "rg-1", "click create", stepNo: 1));
            _lockStorage.Add(new LockTestCaseQueryEntity
            {
                Id = 300,
                TestCaseId = 1,
                SuiteId = 1,
                StepNo = 1,
                IsStepLock = true,     /* 注意：IsStepLock=true */
                LockVersion = 1
            });

            await _processor.AutoLockHealedStepsAsync(
                testCaseId: 1, suiteId: 1, runGuid: "rg-1",
                testStepCompleteEncoded: MakeStepCompleteEncoded(1, "click create"),
                healedStepNos: new List<int> { 1 });

            /* IsStepLock=true 时应被 healedPendingRecords 命中并跳过，不写新记录 */
            _lockStorage.Should().HaveCount(1, "已锁定记录不应被改写");
            _lockStorage[0].Id.Should().Be(300);
        }
    }
}
