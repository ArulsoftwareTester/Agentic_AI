using System.Collections.Generic;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Model.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// Recording — Interactive Case Recorder API（v3.0，无 SignalR，前端 60s 轮询）。
    ///
    /// 端点：
    ///   POST /api/recording/start  { runGuid }               — 前端点"开始录制"（进入 RecordingInProgress）
    ///   POST /api/recording/stop   { runGuid, steps? }       — 前端点"完成录制"（唤醒 Orchestrator 继续执行）
    ///   POST /api/recording/pause  { runGuid }               — v3.0：前端点"暂停"（设置 _pauseRequested 信号）
    ///   GET  /api/recording/status/{runGuid}                 — 前端 60s 轮询查询状态
    ///   GET  /api/recording/steps/{runGuid}                  — 录制完成后拉取 TestStepItem[]
    ///
    /// 鉴权：全局 AuthorizeFilterAttribute 强制 JWT（不加 [AllowAnonymous]）。
    ///
    /// Spec: interactive-case-recorder/spec.md §3.1 / §4 RecordingCoordinator Service
    /// </summary>
    [Route("api/recording")]
    [ApiController]
    public class RecordingController : ControllerBase
    {
        private readonly RecordingCoordinator _coordinator;

        public RecordingController(RecordingCoordinator coordinator)
        {
            _coordinator = coordinator;
        }

        /// <summary>
        /// POST /api/recording/start
        /// 前端点"开始录制" → 状态改为 RecordingInProgress。
        /// Phase 2 会在此处调 MCP start_recording 注入 JS 监听器。
        /// </summary>
        [HttpPost("start")]
        public async Task<TData<bool>> Start([FromBody] RecordingRequest request)
        {
            if (request == null || string.IsNullOrEmpty(request.RunGuid))
            {
                return new TData<bool> { Tag = 0, Message = "runGuid 不能为空" };
            }

            var ok = await _coordinator.StartAsync(request.RunGuid);
            return new TData<bool>
            {
                Tag = ok ? 1 : 0,
                Message = ok ? "Recording started" : "Failed to start recording (runGuid not in Recording state)",
                Data = ok
            };
        }

        /// <summary>
        /// POST /api/recording/stop
        /// 前端点"完成录制" → 状态改为 RecordingCompleted + SetSignal 唤醒 Orchestrator。
        /// 可选 steps：Phase 2 MCP 转换后的 TestStepItem[]，未提供时由 Orchestrator 调 GetRecordedStepsAsync 获取。
        /// </summary>
        [HttpPost("stop")]
        public async Task<TData<bool>> Stop([FromBody] RecordingStopRequest request)
        {
            if (request == null || string.IsNullOrEmpty(request.RunGuid))
            {
                return new TData<bool> { Tag = 0, Message = "runGuid 不能为空" };
            }

            // Phase 2: MCP stop_recording + LLM 转 NL → steps。Phase 1: 前端可直传。
            if (request.Steps != null && request.Steps.Count > 0)
            {
                // Save screenshots carried in the request body and bind ScreenshotUrl onto steps.
                // Failures are logged inside the helper and never block the stop flow
                // (spec recording-human-in-the-loop/spec.md §4 Requirement).
                if (request.Screenshots != null && request.Screenshots.Count > 0)
                {
                    RecordingScreenshotStorage.SaveScreenshotsFromRequest(
                        request.RunGuid, request.Screenshots, request.Steps);
                }

                _coordinator.SetRecordedSteps(request.RunGuid, request.Steps);
            }

            var ok = await _coordinator.StopAsync(request.RunGuid);
            return new TData<bool>
            {
                Tag = ok ? 1 : 0,
                Message = ok ? "Recording completed, orchestrator resumed" : "Failed to stop recording (no active recording for this runGuid)",
                Data = ok
            };
        }

        /// <summary>
        /// POST /api/recording/pause  (v3.0 新增)
        /// 前端点"暂停" → 设置 _pauseRequested 信号。
        /// OrchestratorStepExecutor 在下一个 step 边界检查到信号 → 进入 Recording 状态。
        /// </summary>
        [HttpPost("pause")]
        public async Task<TData<bool>> Pause([FromBody] RecordingRequest request)
        {
            if (request == null || string.IsNullOrEmpty(request.RunGuid))
            {
                return new TData<bool> { Tag = 0, Message = "runGuid 不能为空" };
            }

            await _coordinator.RequestPauseAsync(request.RunGuid);
            return new TData<bool>
            {
                Tag = 1,
                Message = "Pause requested, orchestrator will enter Recording at next step boundary",
                Data = true
            };
        }

        /// <summary>
        /// GET /api/recording/status/{runGuid}
        /// 前端 60s 轮询查询状态。
        /// 返回：Recording / RecordingInProgress / RecordingCompleted / Timeout / None
        /// 含 TriggerType (Failure/Pause) + TriggerStepNo + TriggerReason 供前端区分弹窗文案。
        /// </summary>
        [HttpGet("status/{runGuid}")]
        public async Task<TData<RecordingStatusResult>> Status(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid))
            {
                return new TData<RecordingStatusResult> { Tag = 0, Message = "runGuid 不能为空" };
            }

            var status = await _coordinator.GetStatusAsync(runGuid);
            return new TData<RecordingStatusResult>
            {
                Tag = 1,
                Data = status
            };
        }

        /// <summary>
        /// GET /api/recording/steps/{runGuid}
        /// 录制完成后拉取 TestStepItem[]。
        /// 前端检测到 status == "RecordingCompleted" 时调用，调 handleAddRecordedSteps 插入到 TestStepComplete 数组。
        /// </summary>
        [HttpGet("steps/{runGuid}")]
        public async Task<TData<List<RecordedStepItem>>> Steps(string runGuid)
        {
            if (string.IsNullOrEmpty(runGuid))
            {
                return new TData<List<RecordedStepItem>> { Tag = 0, Message = "runGuid 不能为空" };
            }

            var steps = await _coordinator.GetRecordedStepsAsync(runGuid);
            return new TData<List<RecordedStepItem>>
            {
                Tag = 1,
                Data = steps
            };
        }

        /// <summary>
        /// GET /api/recording/screenshot/{runGuid}/{stepNo}
        /// Serve a recorded step screenshot as image/png.
        /// AllowAnonymous so &lt;img src="..."&gt; tags can load screenshots without JWT headers
        /// (spec recording-human-in-the-loop/spec.md §2.1 改动 2 — screenshot URL).
        /// </summary>
        [HttpGet("screenshot/{runGuid}/{stepNo}")]
        [AllowAnonymous]
        public IActionResult GetScreenshot(string runGuid, int stepNo)
        {
            if (string.IsNullOrEmpty(runGuid) || stepNo <= 0)
            {
                return NotFound();
            }

            var (exists, bytes) = RecordingScreenshotStorage.TryReadScreenshot(runGuid, stepNo);
            if (!exists || bytes.Length == 0)
            {
                return NotFound();
            }

            return File(bytes, "image/png");
        }
    }

    /// <summary>start / pause 请求体</summary>
    public class RecordingRequest
    {
        public string RunGuid { get; set; }
    }

    /// <summary>stop 请求体（steps 可选，Phase 2 由 MCP 填充）</summary>
    public class RecordingStopRequest
    {
        public string RunGuid { get; set; }
        /// <summary>录制步骤（Phase 2: MCP stop_recording + LLM 转 NL 产出；Phase 1: 可由前端直传）</summary>
        public List<RecordedStepItem> Steps { get; set; }
        /// <summary>
        /// Per-step screenshots (base64 PNG) forwarded from the MCP stop_recording response.
        /// Optional — absent for handwritten steps. Saved to uploads/recording/{runGuid}/step_{N}.png.
        /// </summary>
        public List<RecordingScreenshotPayload> Screenshots { get; set; }
    }
}
