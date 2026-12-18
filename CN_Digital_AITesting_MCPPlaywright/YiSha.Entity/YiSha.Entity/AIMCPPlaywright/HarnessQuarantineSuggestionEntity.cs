using System;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// HarnessQuarantineSuggestionEntity — L7 quarantine suggestion review state.
    /// Persists reviewer / validated_count / status so audit work is not lost across machines.
    /// The local _quarantine/*.json is kept as diff input; DB is the audit-state truth.
    /// Spec: harness-business-content-persist-to-db/spec.md §3 HarnessQuarantineSuggestionEntity.
    /// </summary>
    [Table("HarnessQuarantineSuggestionEntity")]
    public class HarnessQuarantineSuggestionEntity : BaseExtensionEntity
    {
        /// <summary>GUID-like unique suggestion id.</summary>
        [MaxLength(64)]
        public string SuggestionId { get; set; }

        /// <summary>FK to ProjectEntity.</summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }

        /// <summary>Source case id that produced this suggestion.</summary>
        [MaxLength(64)]
        public string SourceCaseId { get; set; }

        /// <summary>Canonical file name reference (e.g. "ontology.yaml"); full content stored in HarnessCanonicalFileEntity.</summary>
        [MaxLength(500)]
        public string CanonicalFile { get; set; }

        /// <summary>Proposed diff text (full content).</summary>
        [Column(TypeName = "nvarchar(max)")]
        public string ProposedDiff { get; set; }

        /// <summary>Proposed full file content after applying the diff.</summary>
        [Column(TypeName = "nvarchar(max)")]
        public string ProposedContent { get; set; }

        /// <summary>LLM confidence score (0.0000 - 1.0000).</summary>
        [Column(TypeName = "decimal(5,4)")]
        public decimal Confidence { get; set; }

        /// <summary>Raw LLM suggestion text (full content).</summary>
        [Column(TypeName = "nvarchar(max)")]
        public string LlmSuggestionText { get; set; }

        /// <summary>Review status: pending / approved / rejected / promoted.</summary>
        [MaxLength(20)]
        public string Status { get; set; }

        /// <summary>Validation counter (0-3); auto-promote when it reaches 3.</summary>
        public int ValidatedCount { get; set; }

        /// <summary>Reviewer name (set on approve/reject).</summary>
        [MaxLength(100)]
        public string Reviewer { get; set; }

        /// <summary>Reviewer comment.</summary>
        [Column(TypeName = "nvarchar(max)")]
        public string Comment { get; set; }

        /// <summary>Time the suggestion was first created.</summary>
        [JsonConverter(typeof(DateTimeJsonConverter))]
        public DateTime CreatedTime { get; set; }

        /// <summary>Time the suggestion was promoted to canonical file (null until promoted).</summary>
        [JsonConverter(typeof(DateTimeJsonConverter))]
        public DateTime? PromotedTime { get; set; }
    }
}
