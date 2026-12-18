using NUnit.Framework;
using FluentAssertions;
using System.Collections.Generic;
using System.Linq;

namespace YiSha.BusinessTest
{
    [TestFixture]
    public class LockStabilityTests
    {
        private class LockRecord
        {
            public long TestCaseId { get; set; }
            public int StepNo { get; set; }
            public bool IsStepLock { get; set; }
            public int LockVersion { get; set; }
        }

        private class LockManager
        {
            private readonly List<LockRecord> _locks = new List<LockRecord>();

            public void AddLock(LockRecord record) => _locks.Add(record);

            public List<LockRecord> GetLocks(long testCaseId) => _locks.Where(l => l.TestCaseId == testCaseId).ToList();

            public int SelectiveUnlock(long testCaseId, List<int> stepNos)
            {
                var toRemove = _locks.Where(l => l.TestCaseId == testCaseId && stepNos.Contains(l.StepNo)).ToList();
                foreach (var record in toRemove)
                    _locks.Remove(record);
                return toRemove.Count;
            }

            public bool ShouldBeLockQuery(long testCaseId)
            {
                return _locks.Any(l => l.TestCaseId == testCaseId && l.IsStepLock);
            }

            public bool TryUpdateWithVersion(long testCaseId, int stepNo, int expectedVersion)
            {
                var record = _locks.FirstOrDefault(l => l.TestCaseId == testCaseId && l.StepNo == stepNo);
                if (record == null) return false;
                if (record.LockVersion != expectedVersion) return false;
                record.LockVersion++;
                return true;
            }

            public void FullUnlock(long testCaseId)
            {
                _locks.RemoveAll(l => l.TestCaseId == testCaseId);
            }
        }

        [Test]
        public void SelectiveUnlock_OnlyClearsSpecifiedSteps()
        {
            var manager = new LockManager();
            manager.AddLock(new LockRecord { TestCaseId = 1, StepNo = 1, IsStepLock = true });
            manager.AddLock(new LockRecord { TestCaseId = 1, StepNo = 2, IsStepLock = true });
            manager.AddLock(new LockRecord { TestCaseId = 1, StepNo = 3, IsStepLock = true });

            manager.SelectiveUnlock(1, new List<int> { 2, 3 });

            var remaining = manager.GetLocks(1);
            remaining.Should().HaveCount(1);
            remaining[0].StepNo.Should().Be(1);
        }

        [Test]
        public void ConsolidateLockQueryStatus_WithStepLocks_IsLockQueryTrue()
        {
            var manager = new LockManager();
            manager.AddLock(new LockRecord { TestCaseId = 1, StepNo = 1, IsStepLock = true });
            manager.AddLock(new LockRecord { TestCaseId = 1, StepNo = 2, IsStepLock = false });

            manager.ShouldBeLockQuery(1).Should().BeTrue();
        }

        [Test]
        public void ConsolidateLockQueryStatus_NoStepLocks_IsLockQueryFalse()
        {
            var manager = new LockManager();
            manager.AddLock(new LockRecord { TestCaseId = 1, StepNo = 1, IsStepLock = false });

            manager.ShouldBeLockQuery(1).Should().BeFalse();
        }

        [Test]
        public void LockVersion_OptimisticConcurrency_DetectsConflict()
        {
            var manager = new LockManager();
            manager.AddLock(new LockRecord { TestCaseId = 1, StepNo = 1, IsStepLock = true, LockVersion = 0 });

            var firstUpdate = manager.TryUpdateWithVersion(1, 1, 0);
            firstUpdate.Should().BeTrue();

            var secondUpdate = manager.TryUpdateWithVersion(1, 1, 0);
            secondUpdate.Should().BeFalse();
        }

        [Test]
        public void FullUnlock_ClearsAllLocks()
        {
            var manager = new LockManager();
            manager.AddLock(new LockRecord { TestCaseId = 1, StepNo = 1, IsStepLock = true });
            manager.AddLock(new LockRecord { TestCaseId = 1, StepNo = 2, IsStepLock = true });

            manager.FullUnlock(1);

            manager.GetLocks(1).Should().BeEmpty();
            manager.ShouldBeLockQuery(1).Should().BeFalse();
        }

        [Test]
        public void SelectiveUnlock_PreservesUnaffectedLocks()
        {
            var manager = new LockManager();
            for (int i = 1; i <= 5; i++)
                manager.AddLock(new LockRecord { TestCaseId = 1, StepNo = i, IsStepLock = true });

            manager.SelectiveUnlock(1, new List<int> { 3, 4, 5 });

            var remaining = manager.GetLocks(1);
            remaining.Should().HaveCount(2);
            remaining.Select(l => l.StepNo).Should().BeEquivalentTo(new[] { 1, 2 });
        }

        [Test]
        public void DifferentTestCaseIds_IsolatedFromEachOther()
        {
            var manager = new LockManager();
            manager.AddLock(new LockRecord { TestCaseId = 1, StepNo = 1, IsStepLock = true });
            manager.AddLock(new LockRecord { TestCaseId = 2, StepNo = 1, IsStepLock = true });

            manager.FullUnlock(1);

            manager.GetLocks(1).Should().BeEmpty();
            manager.GetLocks(2).Should().HaveCount(1);
        }

        [Test]
        public void LockVersion_SequentialUpdates_SucceedIndividually()
        {
            var manager = new LockManager();
            manager.AddLock(new LockRecord { TestCaseId = 1, StepNo = 1, IsStepLock = true, LockVersion = 0 });

            manager.TryUpdateWithVersion(1, 1, 0).Should().BeTrue();
            manager.TryUpdateWithVersion(1, 1, 1).Should().BeTrue();
            manager.TryUpdateWithVersion(1, 1, 2).Should().BeTrue();
        }

        [Test]
        public void SelectiveUnlock_NonExistentStep_NoEffect()
        {
            var manager = new LockManager();
            manager.AddLock(new LockRecord { TestCaseId = 1, StepNo = 1, IsStepLock = true });

            var removed = manager.SelectiveUnlock(1, new List<int> { 99 });

            removed.Should().Be(0);
            manager.GetLocks(1).Should().HaveCount(1);
        }

        [Test]
        public void SelectiveUnlock_NonExistentTestCase_NoEffect()
        {
            var manager = new LockManager();
            manager.AddLock(new LockRecord { TestCaseId = 1, StepNo = 1, IsStepLock = true });

            var removed = manager.SelectiveUnlock(999, new List<int> { 1 });

            removed.Should().Be(0);
            manager.GetLocks(1).Should().HaveCount(1);
        }

        [Test]
        public void LockVersion_UpdateNonExistentStep_ReturnsFalse()
        {
            var manager = new LockManager();

            manager.TryUpdateWithVersion(1, 99, 0).Should().BeFalse();
        }

        [Test]
        public void ShouldBeLockQuery_NoRecords_ReturnsFalse()
        {
            var manager = new LockManager();

            manager.ShouldBeLockQuery(1).Should().BeFalse();
        }

        [Test]
        public void SelectiveUnlock_ReturnsCorrectRemovalCount()
        {
            var manager = new LockManager();
            manager.AddLock(new LockRecord { TestCaseId = 1, StepNo = 1, IsStepLock = true });
            manager.AddLock(new LockRecord { TestCaseId = 1, StepNo = 2, IsStepLock = true });
            manager.AddLock(new LockRecord { TestCaseId = 1, StepNo = 3, IsStepLock = true });

            var removed = manager.SelectiveUnlock(1, new List<int> { 1, 3 });

            removed.Should().Be(2);
        }
    }
}
