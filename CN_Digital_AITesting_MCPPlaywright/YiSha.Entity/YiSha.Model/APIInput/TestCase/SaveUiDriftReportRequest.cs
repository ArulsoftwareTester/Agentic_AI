using System;
using System.Collections.Generic;

namespace YiSha.Model.APIInput.TestCase
{
    /// <summary>
    /// UI-drift auto-detection (spec: ui-drift-auto-detection): request body
    /// for POST /TestCase/SaveUiDriftReport. Bulk-persists the diff between
    /// two DOM census batches — one row per Added / Removed / Changed element.
    ///
    /// The caller is the Python drift-diff stage: it loads two batches via
    /// GET /TestCase/GetDomCensusBatches + POST /TestCase/GetDomCensusSnapshotList,
    /// computes the per-page/per-label diff, and posts the result here so the
    /// UI-drift report is queryable alongside the per-case UiDriftStatus.
    /// </summary>
    public class SaveUiDriftReportRequest
    {
        /// <summary>Project the compared batches belong to.</summary>
        public long ProjectId { get; set; }

        /// <summary>Older census batch the comparison started from.</summary>
        public string BatchIdPrev { get; set; }

        /// <summary>Newer census batch the comparison ended at.</summary>
        public string BatchIdLatest { get; set; }

        /// <summary>Detected changes (one entry per changed element).</summary>
        public List<SaveUiDriftReportItem> Items { get; set; } = new();
    }

    /// <summary>Single detected change between two census batches.</summary>
    public class SaveUiDriftReportItem
    {
        /// <summary>Logical page name where the change was detected.</summary>
        public string PageName { get; set; }

        /// <summary>Label of the changed element.</summary>
        public string ElementLabel { get; set; }

        /// <summary>"Added" | "Removed" | "Changed".</summary>
        public string ChangeType { get; set; }

        /// <summary>Human-readable description, e.g.
        /// "Button '+ New Deal' no longer present on HistoricalPage".</summary>
        public string Detail { get; set; }
    }

    /// <summary>Response body for POST /TestCase/SaveUiDriftReport.</summary>
    public class SaveUiDriftReportResponse
    {
        /// <summary>Report rows inserted.</summary>
        public int Saved { get; set; }
    }
}
