using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using FluentAssertions;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Model.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// Unit tests for RecordingScreenshotStorage — screenshot file save/read logic
    /// backing RecordingController.stop (save) and GET /api/recording/screenshot (read).
    ///
    /// Spec: recording-human-in-the-loop/spec.md §2.1 改动 2 / §3.2 Screenshot technical design.
    /// </summary>
    [TestFixture]
    public class RecordingScreenshotTests
    {
        private string _tempRoot;

        [SetUp]
        public void SetUp()
        {
            // Isolated temp directory per test run; passed as baseRootPath so tests do not
            // depend on GlobalContext.HostingEnvironment.
            _tempRoot = Path.Combine(Path.GetTempPath(), "rec-screenshot-tests-" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(_tempRoot);
        }

        [TearDown]
        public void TearDown()
        {
            if (Directory.Exists(_tempRoot))
            {
                Directory.Delete(_tempRoot, recursive: true);
            }
        }

        #region SaveScreenshotBytes

        [Test]
        public void SaveScreenshots_ValidBytes_WritesFile()
        {
            var runGuid = "run-valid";
            var bytes = new byte[] { 0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A }; // PNG header

            var saved = RecordingScreenshotStorage.SaveScreenshotBytes(runGuid, 1, bytes, _tempRoot);

            saved.Should().BeTrue();
            var expectedPath = RecordingScreenshotStorage.GetScreenshotFilePath(runGuid, 1, _tempRoot);
            File.Exists(expectedPath).Should().BeTrue();
            File.ReadAllBytes(expectedPath).Should().Equal(bytes);
        }

        [Test]
        public void SaveScreenshots_EmptyBytes_DoesNotWriteFile()
        {
            var runGuid = "run-empty";

            var saved = RecordingScreenshotStorage.SaveScreenshotBytes(runGuid, 1, Array.Empty<byte>(), _tempRoot);

            saved.Should().BeFalse();
            var expectedPath = RecordingScreenshotStorage.GetScreenshotFilePath(runGuid, 1, _tempRoot);
            File.Exists(expectedPath).Should().BeFalse();
        }

        [Test]
        public void SaveScreenshots_NullBytes_DoesNotWriteFile()
        {
            var runGuid = "run-null";

            var saved = RecordingScreenshotStorage.SaveScreenshotBytes(runGuid, 1, null, _tempRoot);

            saved.Should().BeFalse();
        }

        [Test]
        public void SaveScreenshots_DirectoryExists_DoesNotThrow()
        {
            var runGuid = "run-idempotent";
            var bytes = new byte[] { 0x01, 0x02, 0x03 };

            // First call creates the directory + file
            var first = RecordingScreenshotStorage.SaveScreenshotBytes(runGuid, 1, bytes, _tempRoot);
            first.Should().BeTrue();

            // Second call for a different step in the same runGuid — directory already exists
            var second = RecordingScreenshotStorage.SaveScreenshotBytes(runGuid, 2, bytes, _tempRoot);
            second.Should().BeTrue();

            // Both files should exist
            File.Exists(RecordingScreenshotStorage.GetScreenshotFilePath(runGuid, 1, _tempRoot)).Should().BeTrue();
            File.Exists(RecordingScreenshotStorage.GetScreenshotFilePath(runGuid, 2, _tempRoot)).Should().BeTrue();
        }

        #endregion

        #region TryReadScreenshot (backs GET endpoint)

        [Test]
        public void GetScreenshot_FileExists_ReturnsPng()
        {
            var runGuid = "run-read";
            var bytes = new byte[] { 0x89, 0x50, 0x4E, 0x47 }; // PNG magic
            RecordingScreenshotStorage.SaveScreenshotBytes(runGuid, 1, bytes, _tempRoot);

            var (exists, readBytes) = RecordingScreenshotStorage.TryReadScreenshot(runGuid, 1, _tempRoot);

            exists.Should().BeTrue();
            readBytes.Should().Equal(bytes);
        }

        [Test]
        public void GetScreenshot_FileNotExists_ReturnsNotFound()
        {
            var (exists, readBytes) = RecordingScreenshotStorage.TryReadScreenshot("run-missing", 9, _tempRoot);

            exists.Should().BeFalse();
            readBytes.Should().NotBeNull();
            readBytes.Length.Should().Be(0);
        }

        #endregion

        #region SaveScreenshotsFromRequest

        [Test]
        public void SaveScreenshotsFromRequest_BindsUrlOntoMatchingStep()
        {
            var runGuid = "run-req";
            var pngBytes = new byte[] { 0x89, 0x50, 0x4E, 0x47 };
            var steps = new List<RecordedStepItem>
            {
                new RecordedStepItem { StepNo = 1, Action = "Click 'Submit' button" },
                new RecordedStepItem { StepNo = 2, Action = "Fill 'Email' input" }
            };
            var screenshots = new List<RecordingScreenshotPayload>
            {
                new RecordingScreenshotPayload { StepNo = 1, ScreenshotBytesBase64 = Convert.ToBase64String(pngBytes) },
                new RecordingScreenshotPayload { StepNo = 2, ScreenshotBytesBase64 = Convert.ToBase64String(pngBytes) }
            };

            RecordingScreenshotStorage.SaveScreenshotsFromRequest(runGuid, screenshots, steps, _tempRoot);

            steps[0].ScreenshotUrl.Should().Be($"/Resource/ScreenShot/{runGuid}_step_1.png");
            steps[1].ScreenshotUrl.Should().Be($"/Resource/ScreenShot/{runGuid}_step_2.png");
            File.Exists(RecordingScreenshotStorage.GetScreenshotFilePath(runGuid, 1, _tempRoot)).Should().BeTrue();
            File.Exists(RecordingScreenshotStorage.GetScreenshotFilePath(runGuid, 2, _tempRoot)).Should().BeTrue();
        }

        [Test]
        public void SaveScreenshotsFromRequest_EmptyBytes_SkipsThatStep()
        {
            var runGuid = "run-req-empty";
            var steps = new List<RecordedStepItem>
            {
                new RecordedStepItem { StepNo = 1, Action = "Click" }
            };
            var screenshots = new List<RecordingScreenshotPayload>
            {
                new RecordingScreenshotPayload { StepNo = 1, ScreenshotBytesBase64 = "" }
            };

            RecordingScreenshotStorage.SaveScreenshotsFromRequest(runGuid, screenshots, steps, _tempRoot);

            steps[0].ScreenshotUrl.Should().BeEmpty();
            File.Exists(RecordingScreenshotStorage.GetScreenshotFilePath(runGuid, 1, _tempRoot)).Should().BeFalse();
        }

        [Test]
        public void SaveScreenshotsFromRequest_NullScreenshots_DoesNotThrow()
        {
            var steps = new List<RecordedStepItem> { new RecordedStepItem { StepNo = 1 } };

            Action act = () => RecordingScreenshotStorage.SaveScreenshotsFromRequest(
                "run-null", null, steps, _tempRoot);

            act.Should().NotThrow();
        }

        #endregion

        #region SaveScreenshotsFromMcpResponse

        [Test]
        public void SaveScreenshotsFromMcpResponse_UnwrappedPayload_SavesAndBinds()
        {
            var runGuid = "run-mcp";
            var pngBytes = new byte[] { 0x89, 0x50, 0x4E, 0x47 };
            var steps = new List<RecordedStepItem>
            {
                new RecordedStepItem { StepNo = 1, Action = "Click 'Submit' button" }
            };
            // Already-unwrapped tool payload (as produced by ParseRecordedStepsFromMcpResponse unwrap)
            var response = JObject.Parse(
                "{\"status\":\"success\",\"actions\":[{\"step_no\":1,\"action\":\"Click\"}]," +
                "\"screenshots\":[{\"step_no\":1,\"screenshot_bytes\":\"" +
                Convert.ToBase64String(pngBytes) + "\"}]}");

            RecordingScreenshotStorage.SaveScreenshotsFromMcpResponse(runGuid, response, steps, _tempRoot);

            steps[0].ScreenshotUrl.Should().Be($"/Resource/ScreenShot/{runGuid}_step_1.png");
            File.Exists(RecordingScreenshotStorage.GetScreenshotFilePath(runGuid, 1, _tempRoot)).Should().BeTrue();
        }

        [Test]
        public void SaveScreenshotsFromMcpResponse_McpEnvelope_UnwrapsContentText()
        {
            var runGuid = "run-mcp-env";
            var pngBytes = new byte[] { 0x89, 0x50, 0x4E, 0x47 };
            var steps = new List<RecordedStepItem>
            {
                new RecordedStepItem { StepNo = 1, Action = "Click" }
            };
            // Raw MCP JSON-RPC envelope: result.content[0].text holds the tool JSON
            var innerJson = "{\"status\":\"success\",\"actions\":[],\"screenshots\":[{\"step_no\":1,\"screenshot_bytes\":\"" +
                            Convert.ToBase64String(pngBytes) + "\"}]}";
            var response = new JObject
            {
                ["result"] = new JObject
                {
                    ["content"] = new JArray
                    {
                        new JObject
                        {
                            ["type"] = "text",
                            ["text"] = innerJson
                        }
                    }
                }
            };

            RecordingScreenshotStorage.SaveScreenshotsFromMcpResponse(runGuid, response, steps, _tempRoot);

            steps[0].ScreenshotUrl.Should().Be($"/Resource/ScreenShot/{runGuid}_step_1.png");
            File.Exists(RecordingScreenshotStorage.GetScreenshotFilePath(runGuid, 1, _tempRoot)).Should().BeTrue();
        }

        [Test]
        public void SaveScreenshotsFromMcpResponse_NoScreenshotsField_DoesNotThrow()
        {
            var steps = new List<RecordedStepItem> { new RecordedStepItem { StepNo = 1 } };
            var response = JObject.Parse("{\"status\":\"success\",\"actions\":[{\"step_no\":1}]}");

            Action act = () => RecordingScreenshotStorage.SaveScreenshotsFromMcpResponse(
                "run-none", response, steps, _tempRoot);

            act.Should().NotThrow();
            steps[0].ScreenshotUrl.Should().BeEmpty();
        }

        #endregion

        #region URL + path helpers

        [Test]
        public void GetScreenshotUrl_ReturnsExpectedFormat()
        {
            var url = RecordingScreenshotStorage.GetScreenshotUrl("run-abc", 3);

            url.Should().Be("/Resource/ScreenShot/run-abc_step_3.png");
        }

        [Test]
        public void GetScreenshotFilePath_EndsWithStepPng()
        {
            var path = RecordingScreenshotStorage.GetScreenshotFilePath("run-xyz", 7, _tempRoot);

            path.Should().EndWith("run-xyz_step_7.png");
            path.Should().Contain(Path.Combine("Resource", "ScreenShot"));
        }

        #endregion
    }
}
