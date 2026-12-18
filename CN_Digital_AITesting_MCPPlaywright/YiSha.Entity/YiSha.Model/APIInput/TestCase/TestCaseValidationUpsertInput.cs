using System;
using System.ComponentModel.DataAnnotations;

namespace YiSha.Model.APIInput.TestCase
{
    /// <summary>
    /// Harness upsert input for TestCaseValidationEntity.
    ///
    /// Spec: whole_case_validation Stage 6.5 — Option C (DB persist).
    /// Mirrors the sidecar JSON schema produced by
    /// scripts/semantic_harness/_65_dryrun/whole_case_validator.py.validate_case.
    ///
    /// Harness calls POST /TestCaseValidation/Upsert with this payload after
    /// each case's validation result is computed.
    /// </summary>
    public class TestCaseValidationUpsertInput
    {
        /// <summary>
        /// TestCaseEntity.Id (foreign key, 1:1).
        /// Required. Must reference an existing TestCaseEntity row.
        /// </summary>
        [Required]
        public long TestCaseId { get; set; }

        /// <summary>
        /// ProjectId (redundant for fast filtering without JOIN).
        /// Should match TestCaseEntity.ProjectId.
        /// </summary>
        [Required]
        public long ProjectId { get; set; }

        /// <summary>
        /// Total warning count (both WARNING and FAIL severities).
        /// </summary>
        public int TotalWarnings { get; set; }

        /// <summary>
        /// Whether the case should be rejected at import (hard gate).
        /// true when total_warnings > 10 OR any Category A FAIL is present.
        /// </summary>
        public bool ShouldFail { get; set; }

        /// <summary>
        /// Count of Category A FAIL warnings (hard-stop class).
        /// Pre-aggregated so UI can flag hard errors without parsing JSON.
        /// </summary>
        public int CategoryAFailCount { get; set; }

        /// <summary>
        /// Per-category counts JSON, e.g. {"A":2,"B":1,"C":0,"D":0}.
        /// For fast UI filtering by category without deserializing WarningsJson.
        /// </summary>
        public string CategoryCountsJson { get; set; }

        /// <summary>
        /// Full warnings array JSON. Each entry mirrors
        /// whole_case_validator.ValidationWarning.to_dict():
        ///   {
        ///     "category": "A"|"B"|"C"|"D",
        ///     "step_no": 0,
        ///     "severity": "WARNING"|"FAIL",
        ///     "message": "...",
        ///     "fix_suggestion": "..."
        ///   }
        /// </summary>
        public string WarningsJson { get; set; }

        /// <summary>
        /// Harness run identifier (Guid string).
        /// For traceability to "which harness run produced this validation".
        /// </summary>
        public string HarnessRunGuid { get; set; }

        /// <summary>
        /// UTC timestamp when validation was produced.
        /// When null, server stamps DateTime.UtcNow at upsert time.
        /// </summary>
        public DateTime? ValidatedAt { get; set; }

        /// <summary>
        /// Validator version (semantic version, e.g. "1.0.0").
        /// When null, defaults to "1.0.0".
        /// </summary>
        public string ValidatorVersion { get; set; }
    }
}
