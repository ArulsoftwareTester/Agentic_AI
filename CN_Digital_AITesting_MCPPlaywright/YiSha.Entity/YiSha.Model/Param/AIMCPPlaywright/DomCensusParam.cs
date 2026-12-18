using System;
using YiSha.Util.Model;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    /// <summary>
    /// UI-drift auto-detection (spec: ui-drift-auto-detection): page-list
    /// request for POST /TestCase/GetDomCensusSnapshotList. Follows the
    /// TestCaseListParam convention (Pagination subclass bound from body).
    /// </summary>
    public class DomCensusSnapshotListParam : Pagination
    {
        /// <summary>Project whose snapshot rows are requested.</summary>
        public long ProjectId { get; set; }

        /// <summary>Census batch whose rows are requested.</summary>
        public string BatchId { get; set; }
    }

    /// <summary>
    /// UI-drift auto-detection: one row per distinct census batch, returned by
    /// GET /TestCase/GetDomCensusBatches. ProbeTime is MAX(ProbeTime) of the
    /// batch's rows; ItemCount is the row count.
    /// </summary>
    public class DomCensusBatchModel
    {
        /// <summary>Census batch identifier.</summary>
        public string BatchId { get; set; }

        /// <summary>Most recent probe time within the batch.</summary>
        public DateTime ProbeTime { get; set; }

        /// <summary>Number of snapshot rows in the batch.</summary>
        public int ItemCount { get; set; }

        /// <summary>
        /// Versioned-baseline drift triage: FE baseline version shared by the
        /// batch's rows (e.g. "v1.2"). Empty for legacy pre-versioning batches.
        /// Since the version-master revision this is the STABLE VersionCode
        /// proxy key stamped by the probe.
        /// </summary>
        public string BaselineVersion { get; set; }

        /// <summary>
        /// Version master (master-data revision): the batch's stable version
        /// code — same value as BaselineVersion, explicit for consumers that
        /// key on the proxy code.
        /// </summary>
        public string VersionCode { get; set; }

        /// <summary>
        /// Version master (master-data revision): formal display name of the
        /// batch's version resolved from DriftVersionMasterEntity (shown by
        /// the UI as `versionName || versionCode`). Empty when the batch has
        /// no version stamp or no master row exists yet.
        /// </summary>
        public string VersionName { get; set; }
    }
}
