using System;
using System.IO;
using System.Threading.Tasks;
using FluentAssertions;
using Moq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// Unit tests for RecordingScreenshotCleanupService — the file-system cleanup logic
    /// backing RecordingScreenshotCleanupJob.
    ///
    /// The DB reference check (IRecordingScreenshotReferenceChecker) is mocked so the tests
    /// run against a real temp directory without a database.
    /// </summary>
    [TestFixture]
    public class RecordingScreenshotCleanupJobTests
    {
        private string _tempRoot;
        private Mock<IRecordingScreenshotReferenceChecker> _checkerMock;

        [SetUp]
        public void SetUp()
        {
            // Isolated temp directory per test run; passed as baseRootPath so tests do not
            // depend on GlobalContext.HostingEnvironment.
            _tempRoot = Path.Combine(Path.GetTempPath(), "rec-screenshot-cleanup-" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(_tempRoot);
            _checkerMock = new Mock<IRecordingScreenshotReferenceChecker>();
        }

        [TearDown]
        public void TearDown()
        {
            if (Directory.Exists(_tempRoot))
            {
                Directory.Delete(_tempRoot, recursive: true);
            }
        }

        /// <summary>
        /// Create screenshot files with the flat naming convention
        /// ({runGuid}_step_{N}.png) in the shared Resource/ScreenShot/ directory.
        /// The cleanup service groups files by runGuid prefix.
        /// </summary>
        private string CreateRunDir(string runGuid, DateTime lastWriteTime, int stepCount = 1)
        {
            var dir = RecordingScreenshotStorage.GetScreenshotDirectory(runGuid, _tempRoot);
            Directory.CreateDirectory(dir);
            for (int i = 1; i <= stepCount; i++)
            {
                var filePath = Path.Combine(dir, $"{runGuid}_step_{i}.png");
                File.WriteAllBytes(filePath, new byte[] { 0x89, 0x50 });
            }
            // Age the files so the cleanup sees them as old/recent as required.
            for (int i = 1; i <= stepCount; i++)
            {
                var filePath = Path.Combine(dir, $"{runGuid}_step_{i}.png");
                File.SetLastWriteTime(filePath, lastWriteTime);
            }
            return dir;
        }

        #region Old + not referenced -> deleted

        [Test]
        public async Task Cleanup_OldDirectoryNotReferenced_Deleted()
        {
            var runGuid = "run-old-unreferenced";
            CreateRunDir(runGuid, DateTime.Now.AddDays(-35));
            _checkerMock.Setup(c => c.IsReferencedAsync(runGuid)).ReturnsAsync(false);

            var service = new RecordingScreenshotCleanupService(_checkerMock.Object);
            var result = await service.CleanupAsync(30, _tempRoot);

            result.DeletedCount.Should().Be(1);
            result.SkippedReferencedCount.Should().Be(0);
            result.SkippedRecentCount.Should().Be(0);
            result.Errors.Should().BeEmpty();
            File.Exists(RecordingScreenshotStorage.GetScreenshotFilePath(runGuid, 1, _tempRoot))
                .Should().BeFalse("old unreferenced files should be deleted");
        }

        #endregion

        #region Old + referenced -> preserved

        [Test]
        public async Task Cleanup_OldDirectoryReferenced_Preserved()
        {
            var runGuid = "run-old-referenced";
            CreateRunDir(runGuid, DateTime.Now.AddDays(-35));
            _checkerMock.Setup(c => c.IsReferencedAsync(runGuid)).ReturnsAsync(true);

            var service = new RecordingScreenshotCleanupService(_checkerMock.Object);
            var result = await service.CleanupAsync(30, _tempRoot);

            result.DeletedCount.Should().Be(0);
            result.SkippedReferencedCount.Should().Be(1);
            result.SkippedRecentCount.Should().Be(0);
            File.Exists(RecordingScreenshotStorage.GetScreenshotFilePath(runGuid, 1, _tempRoot))
                .Should().BeTrue("referenced files must be preserved as evidence");
        }

        #endregion

        #region Recent -> preserved

        [Test]
        public async Task Cleanup_RecentDirectory_Preserved()
        {
            var runGuid = "run-recent";
            CreateRunDir(runGuid, DateTime.Now.AddDays(-5));
            // Even if unreferenced, recent dirs are preserved.
            _checkerMock.Setup(c => c.IsReferencedAsync(It.IsAny<string>())).ReturnsAsync(false);

            var service = new RecordingScreenshotCleanupService(_checkerMock.Object);
            var result = await service.CleanupAsync(30, _tempRoot);

            result.DeletedCount.Should().Be(0);
            result.SkippedRecentCount.Should().Be(1);
            result.SkippedReferencedCount.Should().Be(0);
            File.Exists(RecordingScreenshotStorage.GetScreenshotFilePath(runGuid, 1, _tempRoot))
                .Should().BeTrue();
            // Reference check should not even be called for recent files.
            _checkerMock.Verify(c => c.IsReferencedAsync(It.IsAny<string>()), Times.Never);
        }

        #endregion

        #region Empty recording directory -> no-op

        [Test]
        public async Task Cleanup_EmptyRecordingDirectory_NoOpNoError()
        {
            // Create the uploads/recording/ parent but no runGuid subdirectories.
            var recordingRoot = RecordingScreenshotStorage.GetRecordingRootDirectory(_tempRoot);
            Directory.CreateDirectory(recordingRoot);

            var service = new RecordingScreenshotCleanupService(_checkerMock.Object);
            var result = await service.CleanupAsync(30, _tempRoot);

            result.ScannedCount.Should().Be(0);
            result.DeletedCount.Should().Be(0);
            result.Errors.Should().BeEmpty();
        }

        #endregion

        #region Non-existent recording directory -> no-op

        [Test]
        public async Task Cleanup_NonExistentRecordingDirectory_NoOpNoError()
        {
            // Do not create the uploads/recording/ directory at all.
            var service = new RecordingScreenshotCleanupService(_checkerMock.Object);
            var result = await service.CleanupAsync(30, _tempRoot);

            result.ScannedCount.Should().Be(0);
            result.DeletedCount.Should().Be(0);
            result.Errors.Should().BeEmpty();
        }

        #endregion

        #region Mixed old/new subdirectories -> only old deleted

        [Test]
        public async Task Cleanup_MixedOldAndNewDirectories_OnlyOldDeleted()
        {
            var oldGuid = "run-old-mixed";
            var newGuid = "run-new-mixed";
            CreateRunDir(oldGuid, DateTime.Now.AddDays(-40));
            CreateRunDir(newGuid, DateTime.Now.AddDays(-3));
            _checkerMock.Setup(c => c.IsReferencedAsync(oldGuid)).ReturnsAsync(false);
            _checkerMock.Setup(c => c.IsReferencedAsync(newGuid)).ReturnsAsync(false);

            var service = new RecordingScreenshotCleanupService(_checkerMock.Object);
            var result = await service.CleanupAsync(30, _tempRoot);

            result.ScannedCount.Should().Be(2);
            result.DeletedCount.Should().Be(1);
            result.SkippedRecentCount.Should().Be(1);
            File.Exists(RecordingScreenshotStorage.GetScreenshotFilePath(oldGuid, 1, _tempRoot))
                .Should().BeFalse("old files should be deleted");
            File.Exists(RecordingScreenshotStorage.GetScreenshotFilePath(newGuid, 1, _tempRoot))
                .Should().BeTrue("recent files should be preserved");
            // Reference check should only be invoked for the old files.
            _checkerMock.Verify(c => c.IsReferencedAsync(oldGuid), Times.Once);
            _checkerMock.Verify(c => c.IsReferencedAsync(newGuid), Times.Never);
        }

        #endregion

        #region Multiple old dirs, mixed referenced/unreferenced

        [Test]
        public async Task Cleanup_MultipleOldDirs_MixedReferenced_OnlyUnreferencedDeleted()
        {
            var refGuid = "run-old-referenced-2";
            var unrefGuid = "run-old-unreferenced-2";
            CreateRunDir(refGuid, DateTime.Now.AddDays(-45));
            CreateRunDir(unrefGuid, DateTime.Now.AddDays(-45));
            _checkerMock.Setup(c => c.IsReferencedAsync(refGuid)).ReturnsAsync(true);
            _checkerMock.Setup(c => c.IsReferencedAsync(unrefGuid)).ReturnsAsync(false);

            var service = new RecordingScreenshotCleanupService(_checkerMock.Object);
            var result = await service.CleanupAsync(30, _tempRoot);

            result.DeletedCount.Should().Be(1);
            result.SkippedReferencedCount.Should().Be(1);
            File.Exists(RecordingScreenshotStorage.GetScreenshotFilePath(refGuid, 1, _tempRoot))
                .Should().BeTrue();
            File.Exists(RecordingScreenshotStorage.GetScreenshotFilePath(unrefGuid, 1, _tempRoot))
                .Should().BeFalse();
        }

        #endregion

        #region Constructor validation

        [Test]
        public void Constructor_NullChecker_Throws()
        {
            Action act = () => new RecordingScreenshotCleanupService(null);

            act.Should().Throw<ArgumentNullException>();
        }

        #endregion

        #region Non-positive retentionDays -> no-op

        [Test]
        public async Task Cleanup_ZeroRetentionDays_NoOp()
        {
            var runGuid = "run-zero-retention";
            CreateRunDir(runGuid, DateTime.Now.AddDays(-100));

            var service = new RecordingScreenshotCleanupService(_checkerMock.Object);
            var result = await service.CleanupAsync(0, _tempRoot);

            result.DeletedCount.Should().Be(0);
            result.ScannedCount.Should().Be(0);
            File.Exists(RecordingScreenshotStorage.GetScreenshotFilePath(runGuid, 1, _tempRoot))
                .Should().BeTrue();
        }

        #endregion
    }
}
