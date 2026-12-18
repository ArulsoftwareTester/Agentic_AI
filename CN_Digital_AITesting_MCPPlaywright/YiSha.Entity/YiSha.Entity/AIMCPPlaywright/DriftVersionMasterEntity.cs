using Microsoft.EntityFrameworkCore;
using Newtonsoft.Json;
using System;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// Versioned-baseline drift triage — VERSION MASTER TABLE (spec:
    /// versioned-baseline-drift-triage, master-data revision).
    ///
    /// One row per known baseline version of a project. Census snapshot rows
    /// (DomCensusSnapshotEntity.BaselineVersion) and case verdicts
    /// (TestCaseEntity.DriftBaselineVersion) store the STABLE VersionCode
    /// proxy key — never the human-facing version name. When the real FE
    /// version label becomes known (or changes), ONLY the master row's
    /// DisplayName is edited and every consumer (Library dropdown, Home
    /// baseline card, drift summaries) immediately shows the new name.
    ///
    /// VersionCode allocation: auto-generated "V1", "V2", ... unique per
    /// project (highest existing numeric suffix + 1). DisplayName is the
    /// formal version name (e.g. "v1.2", "v1.1-legacy") and may be empty for
    /// draft rows created before the version was known.
    ///
    /// Registered automatically: SqlServerDbContext.OnModelCreating scans the
    /// YiSha.Entity assembly for [Table]-attributed classes (same mechanism
    /// as DomCensusSnapshotEntity / UiDriftReportEntity).
    /// </summary>
    [Table("DriftVersionMasterEntity")]
    [Index(nameof(ProjectId), Name = "IX_DriftVersionMasterEntity_ProjectId")]
    [Index(nameof(ProjectId), nameof(VersionCode), IsUnique = true, Name = "UX_DriftVersionMasterEntity_ProjectId_VersionCode")]
    public class DriftVersionMasterEntity : BaseExtensionEntity
    {
        /// <summary>
        /// Owning project (denormalized for fast project-level filtering,
        /// mirrors DomCensusSnapshotEntity.ProjectId pattern).
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }

        /// <summary>
        /// Stable proxy key stored on census rows and case verdicts
        /// (auto-generated "V1", "V2", ... — unique within the project).
        /// Immutable after creation: history keeps pointing at the same
        /// version even when the display name is corrected later.
        /// </summary>
        [MaxLength(32)]
        public string VersionCode { get; set; }

        /// <summary>
        /// Formal (human-facing) version name, e.g. "v1.2" or "v1.1-legacy".
        /// Empty for draft rows whose real version label is not known yet.
        /// Renaming this single row is the whole "formal version name"
        /// workflow — no census/case rows are ever rewritten.
        /// </summary>
        [MaxLength(200)]
        public string DisplayName { get; set; }

        /// <summary>
        /// Whether a human has confirmed this version row (false for
        /// auto-created draft/pkg rows until reviewed).
        /// </summary>
        public bool Confirmed { get; set; }

        /// <summary>
        /// Where the row came from: "pkg" (resolved from the FE package.json
        /// version by the census probe), "manual" (draft row for an unknown
        /// version), or "seed" (one-shot legacy backfill script).
        /// </summary>
        [MaxLength(20)]
        public string Source { get; set; }

        /// <summary>
        /// Free-form note (e.g. why the display name was corrected).
        /// </summary>
        [MaxLength(500)]
        public string Remark { get; set; }
    }
}
