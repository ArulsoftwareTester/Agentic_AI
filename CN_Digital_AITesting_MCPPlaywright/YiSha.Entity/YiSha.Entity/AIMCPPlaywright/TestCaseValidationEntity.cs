using Microsoft.EntityFrameworkCore;
using Newtonsoft.Json;
using System;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// TestCase whole-case validation result entity (1:1 with TestCaseEntity).
    ///
    /// Spec: whole_case_validation Stage 6.5 — Option C (DB persist).
    /// Replaces sidecar JSON files as the authoritative source for validation
    /// warnings. Sidecar files (_90_pipeline/output/<case_id>_validation.json)
    /// are still written for local debugging, but DB is the canonical store
    /// queried by the frontend UI.
    ///
    /// Why a new table (not adding columns to TestCaseEntity):
    ///   - Task 2 constraint: "no new DB columns on TestCaseEntity"
    ///   - Mirrors the TestCaseVariableEntity / TestCaseRunHistoryEntity
    ///     child-table convention
    ///
    /// Relationship:
    ///   TestCaseEntity.Id (1) ──── (1) TestCaseValidationEntity.TestCaseId
    ///   Unique index on TestCaseId guarantees at most one row per case.
    ///   Upsert semantics: harness overwrites on re-run (BaseModifyTime records
    ///   the last harness run that produced this validation).
    ///
    /// WarningsJson schema (one entry per warning, mirrors
    /// whole_case_validator.ValidationWarning.to_dict):
    ///   [{
    ///     "category": "A" | "B" | "C" | "D",
    ///       A = Helper Cascading (hard-stop on FAIL)
    ///       B = Label/DNA Consistency
    ///       C = Cross-Step Reachability
    ///       D = Field Serialization
    ///     "step_no": 0,           // 0 = case-level, 1+ = step-level
    ///     "severity": "WARNING" | "FAIL",
    ///     "message": "...",       // human-readable description
    ///     "fix_suggestion": "..." // actionable hint (may be "")
    ///   }]
    /// </summary>
    [Table("TestCaseValidationEntity")]
    [Index(nameof(TestCaseId), IsUnique = true, Name = "IX_TestCaseValidationEntity_TestCaseId_Unique")]
    [Index(nameof(ProjectId), Name = "IX_TestCaseValidationEntity_ProjectId")]
    [Index(nameof(ShouldFail), Name = "IX_TestCaseValidationEntity_ShouldFail")]
    [Index(nameof(HarnessRunGuid), Name = "IX_TestCaseValidationEntity_HarnessRunGuid")]
    public class TestCaseValidationEntity : BaseExtensionEntity
    {
        /// <summary>
        /// Foreign key → TestCaseEntity.Id.
        /// 1:1 relationship (unique index guarantees one validation row per case).
        /// Naming convention matches TestCaseVariableEntity.TestCaseId and
        /// TestCaseRunHistoryEntity.TestCaseId.
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }

        /// <summary>
        /// ProjectId (redundant storage for fast project-level filtering
        /// without JOIN). Mirrors TestCaseRunHistoryEntity.ProjectId pattern.
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }

        /// <summary>
        /// Total warning count (includes both WARNING and FAIL severities).
        /// Gate rule: should_fail=true when total_warnings > 10 OR any
        /// Category A FAIL is present.
        /// Used by UI to quickly filter "cases with warnings".
        /// </summary>
        public int TotalWarnings { get; set; }

        /// <summary>
        /// Whether the case should be rejected at import (hard gate).
        /// true = case must NOT enter batch run (Category A FAIL or
        /// warning count exceeds threshold).
        /// false = case is importable, but may have non-blocking warnings
        /// (stored in WarningsJson).
        /// </summary>
        public bool ShouldFail { get; set; }

        /// <summary>
        /// Count of Category A FAIL warnings (hard-stop class).
        /// Pre-aggregated from WarningsJson so the UI can prominently
        /// flag "hard error" cases without deserializing the JSON.
        /// </summary>
        public int CategoryAFailCount { get; set; }

        /// <summary>
        /// Per-category counts pre-aggregated as JSON for fast UI filtering
        /// without deserializing the full WarningsJson.
        /// Format: {"A":2,"B":1,"C":0,"D":0}
        /// </summary>
        [MaxLength(100)]
        public string CategoryCountsJson { get; set; }

        /// <summary>
        /// Full warnings array (JSON string).
        /// Each entry mirrors whole_case_validator.ValidationWarning.to_dict().
        /// Storage pattern matches TestCaseEntity.IntentHints (JSON string column).
        /// NULL = case not yet validated by harness (legacy case).
        /// </summary>
        public string WarningsJson { get; set; }

        /// <summary>
        /// Harness run identifier (Guid string).
        /// Each harness run generates a new Guid, allowing traceability to
        /// "which harness run produced this validation". Can be null for
        /// legacy rows migrated from sidecar files.
        /// </summary>
        [MaxLength(50)]
        public string HarnessRunGuid { get; set; }

        /// <summary>
        /// UTC timestamp when validation was produced.
        /// Set by harness on upsert. Mirrors IntentHintObtainedAt pattern
        /// for UI sorting by "most recently validated".
        /// </summary>
        public DateTime? ValidatedAt { get; set; }

        /// <summary>
        /// Validator version (semantic version, e.g. "1.0.0").
        /// When whole_case_validator rules are upgraded, this allows
        /// detecting "stale validation results that need re-running".
        /// </summary>
        [MaxLength(20)]
        public string ValidatorVersion { get; set; }
    }
}
