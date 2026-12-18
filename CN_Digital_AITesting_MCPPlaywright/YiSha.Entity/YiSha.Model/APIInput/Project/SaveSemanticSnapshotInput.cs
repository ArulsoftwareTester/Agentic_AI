using Newtonsoft.Json;
using System;
using System.ComponentModel.DataAnnotations;
using YiSha.Util;

namespace YiSha.Model.APIInput.Project
{
    /// <summary>
    /// spec: harness-business-content-persist-to-db EF-migration
    ///
    /// Input for POST /Project/SaveSemanticSnapshot.
    /// Python db_persistence.upsert_project_semantic_snapshot_to_db calls
    /// this endpoint with the snapshot JSON to persist (EF Core Update,
    /// replaces direct SQL UPDATE).
    /// </summary>
    public class SaveSemanticSnapshotInput
    {
        /// <summary>ProjectEntity.Id (numeric Snowflake ID).</summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }

        /// <summary>
        /// Full snapshot JSON payload (the same content written to
        /// {project}.gen.yaml's semantic_snapshot field, wrapped in
        /// {"semantic_snapshot": {...}, "_probe_meta": {...}}).
        /// </summary>
        public string SnapshotJson { get; set; }

        /// <summary>
        /// Optional framework label (e.g. "antd-ai-testing") stored in
        /// _probe_meta.framework for traceability.
        /// </summary>
        public string FrameworkLabel { get; set; }
    }
}
