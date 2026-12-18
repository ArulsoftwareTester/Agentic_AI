using System;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// ProjectHostStepOutput — record of an AI assistant (or TC) output submission for a ProjectHost step.
    /// Spec: rebuild-home-and-add-ai-native-project-host/spec.md Section 2.2 / Section 3.1.
    /// One row per submission: stores the full AI output JSON (validated against schema).
    /// The file content itself is NOT stored (constraint #6 — file stays on AI assistant side);
    /// only the metadata (file_name / file_path / summary) inside OutputJson is captured.
    /// </summary>
    [Table("ProjectHostStepOutputEntity")]
    public class ProjectHostStepOutputEntity : BaseExtensionEntity
    {
        /// <summary>
        /// FK to ProjectHostStepEntity.Id.
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long StepId { get; set; }

        /// <summary>
        /// FK to ProjectHostEntity.Id (denormalized for query convenience).
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectHostId { get; set; }

        /// <summary>
        /// Full AI output JSON (validated against schema Section 3.1).
        /// nvarchar(max). Includes project / wave / step / responsibility / completed_at /
        /// inputs_used / outputs / quality_metrics / next_step_recommendation / blockers.
        /// </summary>
        [Column(TypeName = "nvarchar(max)")]
        public string OutputJson { get; set; }

        /// <summary>
        /// Timestamp when the output was submitted.
        /// </summary>
        [JsonConverter(typeof(DateTimeJsonConverter))]
        public DateTime? SubmittedAt { get; set; }

        /// <summary>
        /// Submitter identifier (operator id or "ai-cli" / "tc-engine").
        /// </summary>
        [MaxLength(64)]
        public string SubmittedBy { get; set; }
    }
}
