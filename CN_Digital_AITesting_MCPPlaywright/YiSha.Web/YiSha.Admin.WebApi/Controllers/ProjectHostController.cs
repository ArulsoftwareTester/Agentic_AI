using System.Collections.Generic;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Model.APIInput.ProjectHost;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// ProjectHost — AI Native Project Host API.
    /// Spec: rebuild-home-and-add-ai-native-project-host/spec.md Section 4.
    /// Endpoints:
    ///   GET  /api/projecthost                                            — list all projects
    ///   GET  /api/projecthost/{projectId}                                — project detail with all 6 steps
    ///   POST /api/projecthost                                            — create a new AI Native project
    ///   POST /api/projecthost/{projectId}/ai-output                      — submit AI output JSON
    ///   POST /api/projecthost/{projectId}/step/{stepId}/start            — trigger TC execution
    ///   GET  /api/projecthost/{projectId}/step/{stepId}/status           — poll step status + progress (MVP+1)
    ///   POST /api/projecthost/{projectId}/step/{stepId}/progress         — update step progress (MVP+1, TC executor)
    ///   POST /api/projecthost/{projectId}/signoff                        — PO sign-off
    /// </summary>
    [Route("api/projecthost")]
    [ApiController]
    [AllowAnonymous]
    public class ProjectHostController
    {
        private readonly ProjectHostBLL _bll;

        public ProjectHostController(ProjectHostBLL bll)
        {
            _bll = bll;
        }

        /// <summary>
        /// GET /api/projecthost
        /// List all AI Native projects (oldest first).
        /// </summary>
        [HttpGet]
        public async Task<TData<List<ProjectHostSummaryDto>>> List()
        {
            return await _bll.GetAllProjectsAsync();
        }

        /// <summary>
        /// GET /api/projecthost/{projectId}
        /// Get a single project with all 6 steps + goal progress.
        /// </summary>
        [HttpGet("{projectId}")]
        public async Task<TData<ProjectHostDetailDto>> Detail(long projectId)
        {
            if (projectId <= 0)
            {
                return new TData<ProjectHostDetailDto> { Tag = 0, Message = "projectId must be greater than 0" };
            }
            return await _bll.GetProjectDetailAsync(projectId);
        }

        /// <summary>
        /// POST /api/projecthost
        /// Create a new AI Native project. Creates the project + 6 default steps (Wave 1..5 + Post-Wave) all in PENDING.
        /// </summary>
        [HttpPost]
        public async Task<TData<ProjectHostDetailDto>> Create([FromBody] CreateProjectRequestDto request)
        {
            if (request == null || string.IsNullOrWhiteSpace(request.Name))
            {
                return new TData<ProjectHostDetailDto> { Tag = 0, Message = "name is required" };
            }
            return await _bll.CreateProjectAsync(request.Name, request.CasesTotal);
        }

        /// <summary>
        /// POST /api/projecthost/{projectId}/ai-output
        /// Submit AI output JSON for a step. Validates the JSON against the AI Output Schema (spec Section 3.1),
        /// stores it, transitions the step to COMPLETED (or BLOCKED if blockers present), and advances the project.
        /// </summary>
        [HttpPost("{projectId}/ai-output")]
        public async Task<TData<bool>> SubmitAIOutput(long projectId, [FromBody] SubmitAIOutputRequestDto request)
        {
            if (projectId <= 0)
            {
                return new TData<bool> { Tag = 0, Message = "projectId must be greater than 0" };
            }
            if (request == null)
            {
                return new TData<bool> { Tag = 0, Message = "request body is required" };
            }
            return await _bll.SubmitAIOutputAsync(projectId, request.StepId, request.AIOutputJson);
        }

        /// <summary>
        /// POST /api/projecthost/{projectId}/step/{stepId}/start
        /// Trigger TC execution for a step (Wave 2 probe scan / Wave 5 case execution).
        /// MVP+1: transitions the step PENDING -> IN_PROGRESS and seeds ProgressPercent=0 +
        /// a per-wave ProgressMessage. Actual TC trigger (probe / batch run) is still a TODO in the BLL
        /// — for MVP+1 the TC executor is expected to call /progress periodically and /ai-output on completion.
        /// </summary>
        [HttpPost("{projectId}/step/{stepId}/start")]
        public async Task<TData<bool>> StartExecution(long projectId, string stepId)
        {
            if (projectId <= 0)
            {
                return new TData<bool> { Tag = 0, Message = "projectId must be greater than 0" };
            }
            if (string.IsNullOrEmpty(stepId))
            {
                return new TData<bool> { Tag = 0, Message = "stepId is required" };
            }
            return await _bll.StartExecutionAsync(projectId, stepId);
        }

        /// <summary>
        /// GET /api/projecthost/{projectId}/step/{stepId}/status  (MVP+1)
        /// Lightweight polling endpoint — returns the current step status + progress percent/message.
        /// Frontend polls this every few seconds while the step is IN_PROGRESS to render a progress bar
        /// without re-fetching the whole project detail.
        /// </summary>
        [HttpGet("{projectId}/step/{stepId}/status")]
        public async Task<TData<ProjectHostStepStatusDto>> GetStepStatus(long projectId, string stepId)
        {
            if (projectId <= 0)
            {
                return new TData<ProjectHostStepStatusDto> { Tag = 0, Message = "projectId must be greater than 0" };
            }
            if (string.IsNullOrEmpty(stepId))
            {
                return new TData<ProjectHostStepStatusDto> { Tag = 0, Message = "stepId is required" };
            }
            return await _bll.GetStepStatusAsync(projectId, stepId);
        }

        /// <summary>
        /// POST /api/projecthost/{projectId}/step/{stepId}/progress  (MVP+1)
        /// Update the step's progress mid-execution. Called by the TC executor (Wave 2 probe / Wave 5 case run)
        /// as it works through the task. Only valid when step is IN_PROGRESS.
        /// </summary>
        [HttpPost("{projectId}/step/{stepId}/progress")]
        public async Task<TData<bool>> UpdateStepProgress(long projectId, string stepId, [FromBody] UpdateStepProgressRequestDto request)
        {
            if (projectId <= 0)
            {
                return new TData<bool> { Tag = 0, Message = "projectId must be greater than 0" };
            }
            if (string.IsNullOrEmpty(stepId))
            {
                return new TData<bool> { Tag = 0, Message = "stepId is required" };
            }
            if (request == null)
            {
                return new TData<bool> { Tag = 0, Message = "request body is required" };
            }
            return await _bll.UpdateStepProgressAsync(projectId, stepId, request.ProgressPercent, request.ProgressMessage);
        }

        /// <summary>
        /// POST /api/projecthost/{projectId}/signoff
        /// PO sign-off for the project (Post-Wave step).
        /// decision: APPROVED -> project status = LONG_TERM_SEDIMENTATION
        ///           REJECTED  -> project status = NEEDS_REMEDIATION (remediationPlan required)
        ///           NEEDS_REVISION -> keep status, store revisionNotes
        /// </summary>
        [HttpPost("{projectId}/signoff")]
        public async Task<TData<bool>> SignOff(long projectId, [FromBody] SignOffRequestDto request)
        {
            if (projectId <= 0)
            {
                return new TData<bool> { Tag = 0, Message = "projectId must be greater than 0" };
            }
            if (request == null || string.IsNullOrEmpty(request.Decision))
            {
                return new TData<bool> { Tag = 0, Message = "decision is required" };
            }
            return await _bll.SignOffAsync(projectId, request.Decision, request.RemediationPlan, request.RevisionNotes);
        }
    }
}
