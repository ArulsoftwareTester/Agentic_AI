using System;
using System.Collections.Generic;

namespace YiSha.Model.APIInput.ProjectHost
{
    /// <summary>
    /// Summary DTO for the project host list view (Home page AI Native Project Host section).
    /// Spec Section 2.1.
    /// </summary>
    public class ProjectHostSummaryDto
    {
        /// <summary>ProjectHostEntity.Id as string (frontend-friendly).</summary>
        public string ProjectId { get; set; }

        public string Name { get; set; }

        /// <summary>Wave stage label (e.g., "Wave 1", "Post-Wave").</summary>
        public string CurrentWave { get; set; }

        public int OverallProgress { get; set; }

        /// <summary>Project status label (e.g., "PENDING", "ACTIVE", "LONG_TERM_SEDIMENTATION", "NEEDS_REMEDIATION").</summary>
        public string Status { get; set; }

        public int CasesTotal { get; set; }

        public int CasesGenerated { get; set; }

        public int CasesExecuted { get; set; }

        public int PassRate { get; set; }

        public int CoverageRate { get; set; }
    }

    /// <summary>
    /// Detail DTO for a single project host with all 6 steps.
    /// Spec Section 2.2.
    /// </summary>
    public class ProjectHostDetailDto
    {
        public ProjectHostSummaryDto Project { get; set; }

        /// <summary>3 goal progress bars (Goal A / B / C). Spec Section 2.3.</summary>
        public int GoalAProgress { get; set; }

        public int GoalBProgress { get; set; }

        public int GoalCProgress { get; set; }

        /// <summary>PO sign-off decision ("APPROVED" / "NEEDS_REVISION" / "REJECTED" / null).</summary>
        public string SignOffDecision { get; set; }

        public List<ProjectHostStepDto> Steps { get; set; } = new List<ProjectHostStepDto>();
    }

    /// <summary>
    /// Single step DTO (parsed JSON arrays for frontend convenience).
    /// </summary>
    public class ProjectHostStepDto
    {
        public string StepId { get; set; }

        /// <summary>Wave stage label (e.g., "Wave 1").</summary>
        public string Wave { get; set; }

        public string Name { get; set; }

        /// <summary>Responsibility label (AI / TC / PO / Human).</summary>
        public string Responsibility { get; set; }

        /// <summary>Status label (PENDING / IN_PROGRESS / COMPLETED / BLOCKED).</summary>
        public string Status { get; set; }

        /// <summary>Parsed from ProjectHostStepEntity.Inputs JSON array.</summary>
        public List<string> Inputs { get; set; } = new List<string>();

        /// <summary>Parsed from ProjectHostStepEntity.Outputs JSON array.</summary>
        public List<string> Outputs { get; set; } = new List<string>();

        /// <summary>Parsed from ProjectHostStepEntity.Blockers JSON array.</summary>
        public List<string> Blockers { get; set; } = new List<string>();

        public DateTime? StartedAt { get; set; }

        public DateTime? CompletedAt { get; set; }

        /// <summary>
        /// MVP+1: real-time execution progress 0-100 (null when PENDING or COMPLETED).
        /// Frontend displays a progress bar when Status=IN_PROGRESS and this value is set.
        /// </summary>
        public int? ProgressPercent { get; set; }

        /// <summary>
        /// MVP+1: human-readable progress message (e.g., "Probing page 3 of 10...").
        /// </summary>
        public string ProgressMessage { get; set; }
    }

    /// <summary>
    /// Request body for POST /api/projecthost (create new AI Native project).
    /// Spec Section 2.1 / Section 7 Step 0.
    /// </summary>
    public class CreateProjectRequestDto
    {
        public string Name { get; set; }

        /// <summary>Optional PO-set target. Default 0 (set later).</summary>
        public int? CasesTotal { get; set; }
    }

    /// <summary>
    /// Request body for POST /api/projecthost/{projectId}/ai-output.
    /// Spec Section 3.1.
    /// </summary>
    public class SubmitAIOutputRequestDto
    {
        /// <summary>Stable step identifier (e.g., "wave_1_static_scan").</summary>
        public string StepId { get; set; }

        /// <summary>Full AI output JSON string (validated against schema Section 3.1).</summary>
        public string AIOutputJson { get; set; }
    }

    /// <summary>
    /// Request body for POST /api/projecthost/{projectId}/signoff.
    /// Spec Section 4 PO sign-off scenario.
    /// </summary>
    public class SignOffRequestDto
    {
        /// <summary>"APPROVED" | "NEEDS_REVISION" | "REJECTED".</summary>
        public string Decision { get; set; }

        /// <summary>Required when REJECTED.</summary>
        public string RemediationPlan { get; set; }

        /// <summary>Optional when NEEDS_REVISION.</summary>
        public string RevisionNotes { get; set; }
    }

    /// <summary>
    /// MVP+1: Response DTO for GET /api/projecthost/{projectId}/step/{stepId}/status.
    /// Lightweight polling payload — only current status + progress (no input/output checklists).
    /// Frontend polls this every few seconds while step is IN_PROGRESS.
    /// </summary>
    public class ProjectHostStepStatusDto
    {
        public string StepId { get; set; }

        /// <summary>Status label (PENDING / IN_PROGRESS / COMPLETED / BLOCKED).</summary>
        public string Status { get; set; }

        /// <summary>Progress 0-100 (null when PENDING or COMPLETED).</summary>
        public int? ProgressPercent { get; set; }

        /// <summary>Human-readable progress message.</summary>
        public string ProgressMessage { get; set; }

        public DateTime? StartedAt { get; set; }

        public DateTime? CompletedAt { get; set; }

        /// <summary>Blockers (parsed from Blockers JSON array, empty when not blocked).</summary>
        public List<string> Blockers { get; set; } = new List<string>();
    }

    /// <summary>
    /// MVP+1: Request body for POST /api/projecthost/{projectId}/step/{stepId}/progress.
    /// Used by TC executor (Wave 2 probe / Wave 5 case run) to update progress mid-execution.
    /// </summary>
    public class UpdateStepProgressRequestDto
    {
        /// <summary>Progress 0-100. Null clears the progress.</summary>
        public int? ProgressPercent { get; set; }

        /// <summary>Optional human-readable message.</summary>
        public string ProgressMessage { get; set; }
    }
}
