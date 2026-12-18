using System.Collections.Generic;
using System.Linq;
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
    /// P-Fix-AutoStepLockIncremental: Unit tests for BatchLockProcessor.AutoLockSingleStepAsync.
    ///
    /// Core rule: Lock a single step immediately after it passes (per-step incremental lock).
    /// Replaces batch-lock-after-run-end approach.
    ///
    /// Test scenarios:
    ///   - resultStatus="failed" → SKIP (R4)
    ///   - resultStatus="error" → SKIP (R4)
    ///   - AutoStepLock=false → SKIP (R6)
    ///   - auxiliary step ("start"/"end") → SKIP (R7)
    ///   - healed step → SKIP (R1, left to AutoLockHealedStepsAsync trial-period path)
    ///   - already locked step → SKIP (idempotent)
    ///   - success path → write lock record with IsStepLock=true, LockVersion=0
    ///   - warning path → also write lock record (R4: warning still passes)
    ///   - no RunResult found → SKIP with warning log
    ///   - existing GenPhase_TestScript preserved → not overwritten
    /// </summary>
    [TestFixture]
    public class AutoLockSingleStepAsyncTests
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

            /* GetList: filter by TestCaseId+SuiteId */
            _lockServiceMock
                .Setup(s => s.GetList(It.IsAny<LockTestCaseQueryListParam>()))
                .Returns<LockTestCaseQueryListParam>(p =>
                    Task.FromResult(new List<LockTestCaseQueryEntity>(
                        _lockStorage.FindAll(e =>
                            (p.TestCaseId == 0 || e.TestCaseId == p.TestCaseId)
                            && (p.SuiteId == 0 || e.SuiteId == 0 || e.SuiteId == p.SuiteId)))));

            /* SaveForm: Id=0 → insert with new ID; Id>0 → update */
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

            /* TestCaseBLL: default AutoStepLock=true */
            _testCaseBllMock
                .Setup(b => b.GetEntity(It.IsAny<long>()))
                .ReturnsAsync(new TData<TestCaseEntity>
                {
                    Data = new TestCaseEntity { AutoStepLock = true }
                });

            /* TestCaseRunResultService.GetList: filter by RunGuid */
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

        /// <summary>Build a RunResult entity with TestSteps="N.action" format.</summary>
        private TestCaseRunResultEntity MakeRunResult(long testCaseId, string runGuid, string action, int stepNo)
        {
            return new TestCaseRunResultEntity
            {
                TestCaseId = testCaseId,
                RunGuid = runGuid,
                TestSteps = stepNo + "." + action,
                TestScript = YiSha.Util.SecurityHelper.Base64Encoded("async def __exec__():\n    pass"),
                ActualResult = YiSha.Util.SecurityHelper.Base64Encoded("{\"status\":\"passed\"}")
            };
        }

        /* ── R4: resultStatus gate ── */

        [Test]
        public async Task AutoLockSingleStep_ResultStatusFailed_ShouldSkip()
        {
            await _processor.AutoLockSingleStepAsync(
                runGuid: "rg-1", stepNo: 1, testSteps: "1.click create",
                testCaseId: 1, suiteId: 1, resultStatus: "failed");

            _lockServiceMock.Verify(s => s.SaveForm(It.IsAny<LockTestCaseQueryEntity>()), Times.Never,
                "failed status should not trigger lock");
        }

        [Test]
        public async Task AutoLockSingleStep_ResultStatusError_ShouldSkip()
        {
            await _processor.AutoLockSingleStepAsync(
                runGuid: "rg-1", stepNo: 1, testSteps: "1.click create",
                testCaseId: 1, suiteId: 1, resultStatus: "error");

            _lockServiceMock.Verify(s => s.SaveForm(It.IsAny<LockTestCaseQueryEntity>()), Times.Never,
                "error status should not trigger lock");
        }

        /* ── R6: AutoStepLock flag ── */

        [Test]
        public async Task AutoLockSingleStep_AutoStepLockFalse_ShouldSkip()
        {
            _testCaseBllMock
                .Setup(b => b.GetEntity(It.IsAny<long>()))
                .ReturnsAsync(new TData<TestCaseEntity>
                {
                    Data = new TestCaseEntity { AutoStepLock = false }
                });

            await _processor.AutoLockSingleStepAsync(
                runGuid: "rg-1", stepNo: 1, testSteps: "1.click create",
                testCaseId: 1, suiteId: 1, resultStatus: "success");

            _lockServiceMock.Verify(s => s.SaveForm(It.IsAny<LockTestCaseQueryEntity>()), Times.Never,
                "AutoStepLock=false should not trigger lock");
        }

        /* ── R7: auxiliary step ── */

        [Test]
        public async Task AutoLockSingleStep_AuxiliaryStepStart_ShouldSkip()
        {
            await _processor.AutoLockSingleStepAsync(
                runGuid: "rg-1", stepNo: 0, testSteps: "start",
                testCaseId: 1, suiteId: 1, resultStatus: "success");

            _lockServiceMock.Verify(s => s.SaveForm(It.IsAny<LockTestCaseQueryEntity>()), Times.Never,
                "auxiliary 'start' step should not be locked");
        }

        [Test]
        public async Task AutoLockSingleStep_AuxiliaryStepEnd_ShouldSkip()
        {
            await _processor.AutoLockSingleStepAsync(
                runGuid: "rg-1", stepNo: 0, testSteps: "end",
                testCaseId: 1, suiteId: 1, resultStatus: "success");

            _lockServiceMock.Verify(s => s.SaveForm(It.IsAny<LockTestCaseQueryEntity>()), Times.Never,
                "auxiliary 'end' step should not be locked");
        }

        /* ── R1: healed step ── */

        [Test]
        public async Task AutoLockSingleStep_HealedStep_ShouldSkip()
        {
            /* Record step 1 as healed for rg-1 */
            ClosedLoopService.RecordHealedStep("rg-healed-1", 1);
            try
            {
                _runResultStorage.Add(MakeRunResult(1, "rg-healed-1", "click create", stepNo: 1));

                await _processor.AutoLockSingleStepAsync(
                    runGuid: "rg-healed-1", stepNo: 1, testSteps: "1.click create",
                    testCaseId: 1, suiteId: 1, resultStatus: "success");

                _lockServiceMock.Verify(s => s.SaveForm(It.IsAny<LockTestCaseQueryEntity>()), Times.Never,
                    "healed step should be skipped — left to AutoLockHealedStepsAsync trial-period path");
            }
            finally
            {
                /* Cleanup static state to avoid leaking into other tests */
                /* Access via reflection since ClearHealedStepNos is private */
                typeof(ClosedLoopService)
                    .GetMethod("ClearHealedStepNos", System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Static)
                    ?.Invoke(null, new object[] { "rg-healed-1" });
            }
        }

        /* ── Idempotency: already locked ── */

        [Test]
        public async Task AutoLockSingleStep_AlreadyLocked_ShouldSkip()
        {
            _runResultStorage.Add(MakeRunResult(1, "rg-1", "click create", stepNo: 1));
            _lockStorage.Add(new LockTestCaseQueryEntity
            {
                Id = 100,
                TestCaseId = 1,
                SuiteId = 1,
                StepNo = 1,
                IsStepLock = true,
                LockVersion = 0
            });

            await _processor.AutoLockSingleStepAsync(
                runGuid: "rg-1", stepNo: 1, testSteps: "1.click create",
                testCaseId: 1, suiteId: 1, resultStatus: "success");

            /* Should not add new record (already locked) */
            _lockStorage.Should().HaveCount(1, "already-locked step should not add a new record");
            _lockStorage[0].Id.Should().Be(100, "existing lock record should be preserved");
            _lockServiceMock.Verify(s => s.SaveForm(It.IsAny<LockTestCaseQueryEntity>()), Times.Never,
                "already-locked step should not call SaveForm");
        }

        /* ── Happy path: success ── */

        [Test]
        public async Task AutoLockSingleStep_Success_ShouldWriteLockRecord()
        {
            _runResultStorage.Add(MakeRunResult(1, "rg-1", "click create", stepNo: 5));

            await _processor.AutoLockSingleStepAsync(
                runGuid: "rg-1", stepNo: 5, testSteps: "5.click create",
                testCaseId: 1, suiteId: 1, resultStatus: "success");

            _lockStorage.Should().ContainSingle(e =>
                e.IsStepLock == true
                && e.StepNo == 5
                && e.LockVersion == 0,
                "success should write lock record with IsStepLock=true, LockVersion=0");
        }

        /* ── R4: warning path ── */

        [Test]
        public async Task AutoLockSingleStep_Warning_ShouldAlsoWriteLockRecord()
        {
            _runResultStorage.Add(MakeRunResult(1, "rg-1", "fill input", stepNo: 3));

            await _processor.AutoLockSingleStepAsync(
                runGuid: "rg-1", stepNo: 3, testSteps: "3.fill input",
                testCaseId: 1, suiteId: 1, resultStatus: "warning");

            _lockStorage.Should().ContainSingle(e =>
                e.IsStepLock == true
                && e.StepNo == 3,
                "warning (L1 verify warning) should also write lock record");
        }

        /* ── No RunResult found ── */

        [Test]
        public async Task AutoLockSingleStep_NoRunResultFound_ShouldSkip()
        {
            /* No RunResult in storage for rg-missing */
            await _processor.AutoLockSingleStepAsync(
                runGuid: "rg-missing", stepNo: 1, testSteps: "1.click create",
                testCaseId: 1, suiteId: 1, resultStatus: "success");

            _lockServiceMock.Verify(s => s.SaveForm(It.IsAny<LockTestCaseQueryEntity>()), Times.Never,
                "no RunResult found → should not write lock record");
        }

        /* ── R8: GenPhase_TestScript preserved ── */

        [Test]
        public async Task AutoLockSingleStep_ExistingGenPhaseTestScript_ShouldBePreserved()
        {
            _runResultStorage.Add(MakeRunResult(1, "rg-1", "click create", stepNo: 1));

            /* Pre-existing lock record with GenPhase_TestScript set (trial-period record,
             * IsStepLock=false, LockVersion=1). AutoLockSingleStep should skip because
             * alreadyLocked check only matches IsStepLock=true. */
            _lockStorage.Add(new LockTestCaseQueryEntity
            {
                Id = 200,
                TestCaseId = 1,
                SuiteId = 1,
                StepNo = 1,
                IsStepLock = false, /* trial-period, not yet formal lock */
                LockVersion = 1,
                GenPhase_TestScript = "EXISTING_GENPHASE_SCRIPT_PLACEHOLDER"
            });

            await _processor.AutoLockSingleStepAsync(
                runGuid: "rg-1", stepNo: 1, testSteps: "1.click create",
                testCaseId: 1, suiteId: 1, resultStatus: "success");

            /* Trial-period record (IsStepLock=false) is not treated as formal lock,
             * so AutoLockSingleStep should write a new formal lock.
             * WriteLockRecordAsync upserts: finds existing record by StepNo →
             * preserves GenPhase_TestScript (non-empty) → updates in place. */
            _lockStorage.Should().HaveCount(1, "should upsert in place, not add new record");
            _lockStorage[0].Id.Should().Be(200, "existing record ID should be preserved");
            _lockStorage[0].GenPhase_TestScript.Should().Be("EXISTING_GENPHASE_SCRIPT_PLACEHOLDER",
                "existing GenPhase_TestScript must be preserved (not overwritten)");
            _lockStorage[0].IsStepLock.Should().Be(true,
                "should be promoted to formal lock (IsStepLock=true)");
        }

        /* ── Multiple sequential calls (per-step incremental) ── */

        [Test]
        public async Task AutoLockSingleStep_MultipleSequentialCalls_EachStepLocksIndependently()
        {
            _runResultStorage.Add(MakeRunResult(1, "rg-1", "click create", stepNo: 1));
            _runResultStorage.Add(MakeRunResult(1, "rg-1", "fill form", stepNo: 2));
            _runResultStorage.Add(MakeRunResult(1, "rg-1", "select option", stepNo: 3));

            /* Simulate per-step execution: step 1 passes → lock; step 2 passes → lock; etc. */
            await _processor.AutoLockSingleStepAsync("rg-1", 1, "1.click create", 1, 1, "success");
            await _processor.AutoLockSingleStepAsync("rg-1", 2, "2.fill form", 1, 1, "success");
            await _processor.AutoLockSingleStepAsync("rg-1", 3, "3.select option", 1, 1, "success");

            _lockStorage.Should().HaveCount(3, "3 sequential per-step calls should create 3 lock records");
            _lockStorage.Should().OnlyContain(e => e.IsStepLock == true && e.LockVersion == 0,
                "all records should be formal locks (IsStepLock=true, LockVersion=0)");
            _lockStorage.Select(e => e.StepNo).Should().BeEquivalentTo(new[] { 1, 2, 3 },
                "step numbers should match the locked steps");
        }
    }
}
