using System.Collections.Generic;

namespace YiSha.Model.APIInput.TestCase
{
    /// <summary>
    /// Versioned-baseline drift triage — VERSION MASTER (spec:
    /// versioned-baseline-drift-triage, master-data revision): request body
    /// for POST /TestCase/ResolveDriftVersionMaster.
    ///
    /// Return-or-create semantics:
    ///   - rawVersion non-empty → find the master row whose DisplayName equals
    ///     the raw text (e.g. the FE package.json version); create it when
    ///     missing (VersionCode = next auto number, DisplayName = rawVersion,
    ///     Source = "pkg").
    ///   - rawVersion empty → return the project's existing draft row
    ///     (Source = "manual", empty DisplayName); create it when missing
    ///     (the "version not known yet" placeholder — census batches still
    ///     get a stable VersionCode to stamp).
    /// </summary>
    public class ResolveDriftVersionMasterRequest
    {
        /// <summary>Project the version belongs to.</summary>
        public long ProjectId { get; set; }

        /// <summary>
        /// Raw version text (e.g. the FE package.json "version"). May be empty
        /// — an empty value resolves/creates the project's draft row.
        /// </summary>
        public string RawVersion { get; set; }

        /// <summary>
        /// Optional row origin override for CREATED rows (closed set:
        /// pkg | manual | seed — default behavior: "pkg" for a non-empty
        /// rawVersion, "manual" for a draft). Only the one-shot seed script
        /// passes "seed"; the census probe and the UI omit this field.
        /// </summary>
        public string Source { get; set; }
    }

    /// <summary>
    /// Version master: request body for POST /TestCase/SaveDriftVersionMaster.
    /// Create (Id = 0) or update (Id &gt; 0). Only DisplayName / Confirmed /
    /// Remark are editable — VersionCode is allocated server-side and never
    /// changed (history keeps pointing at the same proxy key).
    /// </summary>
    public class SaveDriftVersionMasterRequest
    {
        /// <summary>Master row id; 0 = create a new row.</summary>
        public long Id { get; set; }

        /// <summary>Project the version belongs to (required for create).</summary>
        public long ProjectId { get; set; }

        /// <summary>Formal version name (the "one row rename" workflow).</summary>
        public string DisplayName { get; set; }

        /// <summary>
        /// Confirmed flag; null = keep the existing value (create: false).
        /// </summary>
        public bool? Confirmed { get; set; }

        /// <summary>Free-form note.</summary>
        public string Remark { get; set; }
    }

    /// <summary>
    /// Version master row returned by ResolveDriftVersionMaster /
    /// GetDriftVersionMasterList / SaveDriftVersionMaster.
    /// </summary>
    public class DriftVersionMasterModel
    {
        /// <summary>Master row id.</summary>
        public long Id { get; set; }

        /// <summary>Owning project id.</summary>
        public long ProjectId { get; set; }

        /// <summary>Stable proxy key stamped on census rows / case verdicts.</summary>
        public string VersionCode { get; set; }

        /// <summary>Formal (human-facing) version name; empty = draft.</summary>
        public string DisplayName { get; set; }

        /// <summary>Whether a human has confirmed this row.</summary>
        public bool Confirmed { get; set; }

        /// <summary>Row origin: pkg | manual | seed.</summary>
        public string Source { get; set; }

        /// <summary>Free-form note.</summary>
        public string Remark { get; set; }
    }
}
