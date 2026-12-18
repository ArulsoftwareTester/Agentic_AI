using Microsoft.EntityFrameworkCore;
using Newtonsoft.Json;
using System;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// UI-drift auto-detection (spec: ui-drift-auto-detection): one row per
    /// detected change between two DOM census batches of the same project.
    ///
    /// Produced by diffing DomCensusSnapshotEntity batches
    /// (BatchIdPrev vs BatchIdLatest): elements Added / Removed / Changed
    /// (e.g. label renamed, visibility flipped, duplicate count changed).
    /// Gives the "why" behind drifted precheck verdicts — the human-readable
    /// audit trail of what the FE deploy actually changed.
    ///
    /// Registered automatically: SqlServerDbContext.OnModelCreating scans the
    /// YiSha.Entity assembly for [Table]-attributed classes (same mechanism as
    /// TestCaseEntity / TestCaseValidationEntity).
    /// </summary>
    [Table("UiDriftReportEntity")]
    [Index(nameof(ProjectId), Name = "IX_UiDriftReportEntity_ProjectId")]
    public class UiDriftReportEntity : BaseExtensionEntity
    {
        /// <summary>
        /// Owning project (denormalized for fast project-level filtering,
        /// mirrors TestCaseValidationEntity.ProjectId pattern).
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }

        /// <summary>
        /// Census batch the comparison started from (older snapshot).
        /// </summary>
        [MaxLength(100)]
        public string BatchIdPrev { get; set; }

        /// <summary>
        /// Census batch the comparison ended at (newer snapshot).
        /// </summary>
        [MaxLength(100)]
        public string BatchIdLatest { get; set; }

        /// <summary>
        /// Logical page name where the change was detected
        /// (matches DomCensusSnapshotEntity.PageName).
        /// </summary>
        [MaxLength(200)]
        public string PageName { get; set; }

        /// <summary>
        /// Label of the changed element (matches
        /// DomCensusSnapshotEntity.ElementLabel).
        /// </summary>
        [MaxLength(200)]
        public string ElementLabel { get; set; }

        /// <summary>
        /// Change classification: "Added" | "Removed" | "Changed".
        /// </summary>
        [MaxLength(20)]
        public string ChangeType { get; set; }

        /// <summary>
        /// Human-readable change description, e.g.
        /// "Button '+ New Deal' no longer present on HistoricalPage".
        /// </summary>
        [MaxLength(500)]
        public string Detail { get; set; }

        /// <summary>
        /// When the diff (comparison) was computed. Server time stamped by
        /// SaveUiDriftReport when the rows are persisted.
        /// </summary>
        public DateTime DetectedAt { get; set; }

        /// <summary>
        /// Versioned-baseline drift triage (spec: versioned-baseline-drift-triage):
        /// baseline version of the prev batch used for this diff (e.g. "v1.1").
        /// </summary>
        [MaxLength(32)]
        public string VersionPrev { get; set; }

        /// <summary>
        /// Baseline version of the latest batch used for this diff (e.g. "v1.2").
        /// A row with VersionPrev == VersionLatest (both non-empty) signals
        /// "code changed but version not bumped" — the version-distortion
        /// warning surfaced by GetDriftVersionSummary.
        /// </summary>
        [MaxLength(32)]
        public string VersionLatest { get; set; }
    }
}
