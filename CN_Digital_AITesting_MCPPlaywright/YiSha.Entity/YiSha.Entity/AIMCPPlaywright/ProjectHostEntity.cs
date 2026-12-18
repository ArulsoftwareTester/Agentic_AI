using System;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using Newtonsoft.Json;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// ProjectHost — AI Native project host master record.
    /// Spec: rebuild-home-and-add-ai-native-project-host/spec.md Section 2.1 / 2.2.
    /// One row per AI Native project being hosted on TC platform
    /// (e.g., oneforma / pm-workbench / future AI native projects).
    /// Each project runs through 6 steps (Wave 1 - Wave 5 + Post-Wave).
    /// </summary>
    [Table("ProjectHostEntity")]
    public class ProjectHostEntity : BaseExtensionEntity
    {
        /// <summary>
        /// Display name of the AI Native project (e.g., "OneForma" / "pm-workbench").
        /// </summary>
        [MaxLength(200)]
        public string Name { get; set; }

        /// <summary>
        /// Current wave stage (1=Wave_1 ... 6=Post_Wave).
        /// Mirrors ProjectHostWaveStage enum value as int for queryable storage.
        /// </summary>
        public int CurrentWave { get; set; } = (int)ProjectHostWaveStage.Wave_1;

        /// <summary>
        /// Overall progress 0-100, weighted sum of step completion (see BLL.ComputeOverallProgressAsync).
        /// </summary>
        public int OverallProgress { get; set; }

        /// <summary>
        /// Project-level lifecycle status (PENDING / ACTIVE / LONG_TERM_SEDIMENTATION / NEEDS_REMEDIATION).
        /// Stored as int ProjectHostStatus enum value.
        /// </summary>
        public int Status { get; set; } = (int)ProjectHostStatus.PENDING;

        /// <summary>
        /// Goal A progress 0-100: Complete Semantic Layer (Wave 3 completion + IntentHint coverage bonus).
        /// </summary>
        public int GoalAProgress { get; set; }

        /// <summary>
        /// Goal B progress 0-100: High-Executability Cases (Wave 5 completion + case execution rate).
        /// </summary>
        public int GoalBProgress { get; set; }

        /// <summary>
        /// Goal C progress 0-100: PO/PM Decision Report (Post-Wave completion + PO sign-off status).
        /// </summary>
        public int GoalCProgress { get; set; }

        /// <summary>
        /// Total cases planned for the project (PO-set target).
        /// </summary>
        public int CasesTotal { get; set; }

        /// <summary>
        /// Number of cases generated so far (updated when AI assistant submits Wave 4 output).
        /// </summary>
        public int CasesGenerated { get; set; }

        /// <summary>
        /// Number of cases executed so far (updated during Wave 5 execution).
        /// </summary>
        public int CasesExecuted { get; set; }

        /// <summary>
        /// Latest pass rate 0-100 from Wave 5 execution results.
        /// </summary>
        public int PassRate { get; set; }

        /// <summary>
        /// Latest coverage rate 0-100 from Post-Wave coverage audit.
        /// </summary>
        public int CoverageRate { get; set; }

        /// <summary>
        /// PO sign-off decision: "APPROVED" / "NEEDS_REVISION" / "REJECTED" / null (not yet signed off).
        /// </summary>
        [MaxLength(32)]
        public string SignOffDecision { get; set; }

        /// <summary>
        /// PO remediation plan (when REJECTED) or revision notes (when NEEDS_REVISION).
        /// </summary>
        [Column(TypeName = "nvarchar(max)")]
        public string SignOffNotes { get; set; }
    }
}
