using System;
using System.Collections.Generic;

namespace YiSha.Model.APIInput.TestCase
{
    /// <summary>
    /// UI-drift auto-detection (spec: ui-drift-auto-detection): request body
    /// for POST /TestCase/ImportDomCensusSnapshot. Bulk-persists one DOM
    /// census batch — every interactive element of every page the Playwright
    /// probe visited in a single run.
    ///
    /// The caller is the Python census probe (live-ui-drift-probe style
    /// pipeline stage): it walks the deployed app's nav menu, opens each page,
    /// collects interactive elements, and posts the whole snapshot here. The
    /// stored batches are then diffed (prev vs latest) to produce
    /// UiDriftReportEntity rows via POST /TestCase/SaveUiDriftReport.
    /// </summary>
    public class ImportDomCensusSnapshotRequest
    {
        /// <summary>Project the census was run against.</summary>
        public long ProjectId { get; set; }

        /// <summary>Census batch identifier (one per probe run, e.g. ISO timestamp or GUID).</summary>
        public string BatchId { get; set; }

        /// <summary>When the probe ran (shared by all items of the batch).</summary>
        public DateTime ProbeTime { get; set; }

        /// <summary>
        /// Batch-level baseline version stamp (spec: versioned-baseline-drift-triage)
        /// — the FE baseline version the whole batch was captured against
        /// (e.g. "V2"). Fallback for items that carry no per-item stamp; the
        /// Python probe sends BOTH shapes, so an item-level value wins.
        /// Empty for legacy unstamped batches.
        /// </summary>
        public string BaselineVersion { get; set; }

        /// <summary>One entry per interactive element per page.</summary>
        public List<ImportDomCensusSnapshotItem> Items { get; set; } = new();
    }

    /// <summary>Single interactive element captured by the census probe.</summary>
    public class ImportDomCensusSnapshotItem
    {
        /// <summary>Logical page name (matches the element_registry page key).</summary>
        public string PageName { get; set; }

        /// <summary>Page URL the element was found on.</summary>
        public string Url { get; set; }

        /// <summary>Element label / accessible name (IntentHint matching key).</summary>
        public string ElementLabel { get; set; }

        /// <summary>Element tag/type (button, input, select, a, ...).</summary>
        public string ElementType { get; set; }

        /// <summary>Whether the element was visible.</summary>
        public bool Visible { get; set; }

        /// <summary>Whether the element was enabled.</summary>
        public bool Enabled { get; set; }

        /// <summary>Number of DOM nodes sharing this label on the page.</summary>
        public int Count { get; set; }

        /// <summary>Whether the element lives inside a modal/dialog.</summary>
        public bool InModal { get; set; }

        /// <summary>
        /// Per-item baseline version stamp (spec: versioned-baseline-drift-triage)
        /// — the FE baseline version this row was captured against (e.g. "V2").
        /// Empty on the item falls back to the request's batch-level stamp.
        /// </summary>
        public string BaselineVersion { get; set; }
    }

    /// <summary>Response body for POST /TestCase/ImportDomCensusSnapshot.</summary>
    public class ImportDomCensusSnapshotResponse
    {
        /// <summary>Snapshot rows inserted.</summary>
        public int Imported { get; set; }
    }
}
