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
    /// interactive element per page, captured by a Playwright DOM census probe
    /// run against the live deployed app.
    ///
    /// A "census batch" (identified by BatchId) snapshots every interactive
    /// element (button, input, select, link...) of every page at ProbeTime.
    /// Comparing two batches (prev vs latest) yields the concrete UI changes
    /// (see UiDriftReportEntity) that explain why prechecked cases flip from
    /// clean to drifted after a FE deploy.
    ///
    /// BatchId is a caller-supplied identifier (e.g. ISO timestamp or GUID),
    /// unique per census run within a project. The composite index
    /// (ProjectId, BatchId) backs the batch-diff and snapshot-list queries.
    ///
    /// Registered automatically: SqlServerDbContext.OnModelCreating scans the
    /// YiSha.Entity assembly for [Table]-attributed classes (same mechanism as
    /// TestCaseEntity / TestCaseValidationEntity).
    /// </summary>
    [Table("DomCensusSnapshotEntity")]
    [Index(nameof(ProjectId), Name = "IX_DomCensusSnapshotEntity_ProjectId")]
    [Index(nameof(ProjectId), nameof(BatchId), Name = "IX_DomCensusSnapshotEntity_ProjectId_BatchId")]
    public class DomCensusSnapshotEntity : BaseExtensionEntity
    {
        /// <summary>
        /// Owning project (denormalized for fast project-level filtering,
        /// mirrors TestCaseValidationEntity.ProjectId pattern).
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }

        /// <summary>
        /// Census batch identifier (one per probe run). Combined with
        /// ProjectId it identifies a full page/element snapshot set.
        /// </summary>
        [MaxLength(100)]
        public string BatchId { get; set; }

        /// <summary>
        /// Logical page name the element was found on (e.g. "HistoricalPage",
        /// matches the element_registry page key).
        /// </summary>
        [MaxLength(200)]
        public string PageName { get; set; }

        /// <summary>
        /// Page URL the element was found on.
        /// </summary>
        [MaxLength(500)]
        public string Url { get; set; }

        /// <summary>
        /// Element label / accessible name used by IntentHint matching
        /// (e.g. "＋ New Case").
        /// </summary>
        [MaxLength(200)]
        public string ElementLabel { get; set; }

        /// <summary>
        /// Element tag/type (button, input, select, a, ...).
        /// </summary>
        [MaxLength(50)]
        public string ElementType { get; set; }

        /// <summary>
        /// Whether the element was visible at probe time.
        /// </summary>
        public bool Visible { get; set; }

        /// <summary>
        /// Whether the element was enabled at probe time.
        /// </summary>
        public bool Enabled { get; set; }

        /// <summary>
        /// Number of DOM nodes sharing this label on the page (label
        /// collisions are a drift signal: 1 → 2 breaks IntentHint matching).
        /// </summary>
        public int Count { get; set; }

        /// <summary>
        /// Whether the element lives inside a modal/dialog.
        /// </summary>
        public bool InModal { get; set; }

        /// <summary>
        /// When the census probe captured this element (shared by all rows of
        /// one batch; kept per-row so rows are self-describing).
        /// </summary>
        public DateTime ProbeTime { get; set; }

        /// <summary>
        /// Versioned-baseline drift triage (spec: versioned-baseline-drift-triage):
        /// FE baseline version this batch was captured against (e.g. "v1.2",
        /// sourced from the FE repo package.json). Empty for legacy batches
        /// captured before version stamping — those never participate in a
        /// version-pair diff.
        /// </summary>
        [MaxLength(32)]
        public string BaselineVersion { get; set; } = "";
    }
}
