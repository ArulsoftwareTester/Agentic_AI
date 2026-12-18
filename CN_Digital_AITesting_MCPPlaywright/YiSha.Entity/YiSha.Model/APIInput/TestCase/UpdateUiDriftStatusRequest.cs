using System.Collections.Generic;
using Newtonsoft.Json;

namespace YiSha.Model.APIInput.TestCase
{
    /// <summary>
    /// UI-drift auto-detection (spec: ui-drift-auto-detection): request body
    /// for POST /TestCase/UpdateUiDriftStatus. Bulk-writes the per-case
    /// drift verdict back to TestCaseEntity after the census-diff stage has
    /// mapped report changes to affected cases.
    ///
    /// Only the two UiDrift columns (+ BaseModifyTime) are touched — the same
    /// narrow-update contract as UpdatePrecheckResults, so a drift write-back
    /// can never clobber concurrent case edits.
    /// </summary>
    public class UpdateUiDriftStatusRequest
    {
        /// <summary>Per-case drift verdicts (keyed by TestCaseId).</summary>
        public List<UpdateUiDriftStatusItem> Updates { get; set; } = new();
    }

    /// <summary>Single case's drift verdict (keyed by TestCaseId).</summary>
    public class UpdateUiDriftStatusItem
    {
        /// <summary>TestCaseEntity.Id.</summary>
        public long TestCaseId { get; set; }

        /// <summary>
        /// "changed" | "unchanged" | "not_checked" (versioned-baseline triage)
        /// or the legacy "clean" | "drifted" values.
        /// </summary>
        public string UiDriftStatus { get; set; }

        /// <summary>Human-readable drift evidence (null/empty when clean or not_checked).</summary>
        public string UiDriftDetail { get; set; }

        /// <summary>
        /// Versioned-baseline drift triage: FE baseline version the verdict was
        /// computed against (e.g. "v1.2"). Empty/null keeps the row's existing
        /// DriftBaselineVersion (never overwritten with an empty value).
        /// </summary>
        public string DriftBaselineVersion { get; set; }
    }

    /// <summary>Response body for POST /TestCase/UpdateUiDriftStatus.</summary>
    public class UpdateUiDriftStatusResponse
    {
        /// <summary>TestCaseEntity rows actually updated.</summary>
        public int Updated { get; set; }
    }

    /// <summary>
    /// Response body for GET /TestCase/GetUiDriftStatusCount: project-level
    /// drift summary for the Library page stat card. NotDrifted aggregates
    /// clean + not_checked + null/empty statuses (SQL NULL ≠ 'drifted').
    /// </summary>
    public class UiDriftStatusCountResponse
    {
        /// <summary>Cases with UiDriftStatus == "drifted".</summary>
        public int Drifted { get; set; }

        /// <summary>Cases with any other status (clean / not_checked / null / empty).</summary>
        public int NotDrifted { get; set; }
    }

    /// <summary>
    /// Response body for GET /TestCase/GetDriftVersionSummary: version-scoped
    /// drift triage summary (spec: versioned-baseline-drift-triage). Counts are
    /// computed purely from UiDriftStatus + DriftBaselineVersion on non-deleted
    /// cases — no census diffing. Legacy "drifted" rows surface in their own
    /// drifted bucket (never merged into changed). JSON keys are camelCase
    /// (JsonProperty pins the FE contract — the API's global resolver keeps
    /// PascalCase, which the FE cannot read).
    /// </summary>
    public class DriftVersionSummaryResponse
    {
        /// <summary>Cases marked changed against this version.</summary>
        [JsonProperty("changed")]
        public int Changed { get; set; }

        /// <summary>
        /// Legacy mask-source verdicts (UiDriftStatus == "drifted") against this
        /// version — kept as a separate bucket so the legacy recovery rows stay
        /// visible without blurring the versioned changed/unchanged semantics.
        /// </summary>
        [JsonProperty("drifted")]
        public int Drifted { get; set; }

        /// <summary>Cases positively marked unchanged against this version.</summary>
        [JsonProperty("unchanged")]
        public int Unchanged { get; set; }

        /// <summary>Non-deleted cases without a changed/drifted/unchanged verdict for this version.</summary>
        [JsonProperty("not_checked")]
        public int NotChecked { get; set; }

        /// <summary>
        /// True when a drift report row exists with VersionPrev == VersionLatest
        /// (non-empty) for this version — "code changed but version not bumped".
        /// </summary>
        [JsonProperty("version_distortion")]
        public bool VersionDistortion { get; set; }

        /// <summary>
        /// Version master (master-data revision): the resolved stable version
        /// code the counts were computed against. When the query param was a
        /// DisplayName (or empty for the draft), this is the master row's
        /// VersionCode; a raw legacy string with no master row is echoed back.
        /// </summary>
        [JsonProperty("versionCode")]
        public string VersionCode { get; set; }

        /// <summary>
        /// Version master (master-data revision): the formal display name of
        /// the resolved master row (DisplayName) — shown by the Library/Home
        /// UI as `versionName || versionCode`. Empty when no master row exists
        /// for the requested version.
        /// </summary>
        [JsonProperty("versionName")]
        public string VersionName { get; set; }
    }
}
