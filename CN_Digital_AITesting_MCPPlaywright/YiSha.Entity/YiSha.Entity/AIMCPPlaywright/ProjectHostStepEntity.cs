using System;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using Newtonsoft.Json;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// ProjectHostStep — single step in an AI Native project pipeline.
    /// Spec: rebuild-home-and-add-ai-native-project-host/spec.md Section 2.2 table.
    /// Each ProjectHostEntity has 6 rows: Wave 1, 2, 3, 4, 5 + Post-Wave.
    /// </summary>
    [Table("ProjectHostStepEntity")]
    public class ProjectHostStepEntity : BaseExtensionEntity
    {
        /// <summary>
        /// FK to ProjectHostEntity.Id.
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectHostId { get; set; }

        /// <summary>
        /// Stable step identifier used by frontend / state machine
        /// (e.g., "wave_1_static_scan", "wave_5_execute_validate").
        /// </summary>
        [MaxLength(64)]
        public string StepId { get; set; }

        /// <summary>
        /// Wave stage (1=Wave_1 ... 6=Post_Wave). Mirrors ProjectHostWaveStage enum value.
        /// </summary>
        public int Wave { get; set; }

        /// <summary>
        /// Human-readable step name (e.g., "Wave 1: Static Scan").
        /// </summary>
        [MaxLength(200)]
        public string Name { get; set; }

        /// <summary>
        /// Responsibility party (1=AI, 2=TC, 3=PO, 4=HUMAN). Mirrors ProjectHostResponsibility enum value.
        /// Note: Wave 3 is AI (TC补builder不在MVP), Wave 6 is AI for the audit part.
        /// </summary>
        public int Responsibility { get; set; }

        /// <summary>
        /// Step lifecycle status (0=PENDING, 1=IN_PROGRESS, 2=COMPLETED, 3=BLOCKED).
        /// Mirrors ProjectHostStepStatus enum value.
        /// </summary>
        public int Status { get; set; } = (int)ProjectHostStepStatus.PENDING;

        /// <summary>
        /// JSON array of input file names (e.g., ["source_code_path", "db_cases_nl"]).
        /// Spec Section 2.2 input column. nvarchar(max).
        /// </summary>
        [Column(TypeName = "nvarchar(max)")]
        public string Inputs { get; set; }

        /// <summary>
        /// JSON array of expected output file names (e.g., ["gap_report.json", "step_patterns.json"]).
        /// Spec Section 2.2 output column. nvarchar(max).
        /// </summary>
        [Column(TypeName = "nvarchar(max)")]
        public string Outputs { get; set; }

        /// <summary>
        /// JSON array of blocker strings (set when status=BLOCKED). nvarchar(max).
        /// </summary>
        [Column(TypeName = "nvarchar(max)")]
        public string Blockers { get; set; }

        /// <summary>
        /// Timestamp when this step transitioned to IN_PROGRESS.
        /// </summary>
        [JsonConverter(typeof(DateTimeJsonConverter))]
        public DateTime? StartedAt { get; set; }

        /// <summary>
        /// Timestamp when this step transitioned to COMPLETED.
        /// </summary>
        [JsonConverter(typeof(DateTimeJsonConverter))]
        public DateTime? CompletedAt { get; set; }

        /// <summary>
        /// MVP+1: real-time execution progress 0-100 (nullable when step is PENDING or COMPLETED).
        /// Updated by TC executor (Wave 2 probe scan / Wave 5 case execution) via UpdateStepProgressAsync.
        /// Frontend polls GET /api/projecthost/{projectId}/step/{stepId}/status to read this value.
        /// </summary>
        public int? ProgressPercent { get; set; }

        /// <summary>
        /// MVP+1: human-readable progress message (e.g., "Probing page 3 of 10...").
        /// Updated alongside ProgressPercent. Nullable. nvarchar(500).
        /// </summary>
        [MaxLength(500)]
        public string ProgressMessage { get; set; }
    }
}
