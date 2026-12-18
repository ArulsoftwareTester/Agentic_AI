using System;
using System.Collections.Generic;

namespace YiSha.Model.Result.AIMCPPlaywright
{
    /// <summary>
    /// Result of GET /api/smarthint/daily. Either the cached LLM-generated tips
    /// (source="cache") or the static embedded fallback tips (source="static").
    /// Spec: ghost-intent-hint-and-smart-tips/spec.md §"Daily Tips API Endpoint".
    /// </summary>
    public class DailyTipsResult
    {
        /// <summary>"cache" when served from SemanticCache, "static" when served from StaticSmartTips.json.</summary>
        public string Source { get; set; }

        /// <summary>The tip items (max 25 when from cache).</summary>
        public List<SmartTipItem> Tips { get; set; } = new List<SmartTipItem>();

        /// <summary>When the cached tips were generated (null for static fallback).</summary>
        public DateTime? GeneratedAt { get; set; }
    }

    /// <summary>
    /// A single smart tip. category ∈ {writing, debugging, variables, recording, locator};
    /// source ∈ {docs, telemetry, both} (optional for static tips).
    /// </summary>
    public class SmartTipItem
    {
        public string Title { get; set; }
        public string Content { get; set; }
        public string Category { get; set; }
        public string Source { get; set; }
    }
}
