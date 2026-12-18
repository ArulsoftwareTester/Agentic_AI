using System;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using Microsoft.EntityFrameworkCore;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// HarnessCanonicalFileEntity — canonical file content storage.
    /// Stores full content of canonical files (ontology.yaml / doc_rules.json / etc.) so the
    /// executor reads the same content across machines. DB is the truth; local files are cache.
    /// Spec: harness-business-content-persist-to-db/spec.md §4 HarnessCanonicalFileEntity.
    /// </summary>
    [Table("HarnessCanonicalFileEntity")]
    [Index(nameof(ProjectId), nameof(FileName), IsUnique = true, Name = "IX_HarnessCanonicalFileEntity_ProjectFile_Unique")]
    public class HarnessCanonicalFileEntity : BaseExtensionEntity
    {
        /// <summary>FK to ProjectEntity.</summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }

        /// <summary>Canonical file name (e.g. "ontology.yaml" / "doc_rules.json").</summary>
        [MaxLength(200)]
        public string FileName { get; set; }

        /// <summary>Full file content.</summary>
        [Column(TypeName = "nvarchar(max)")]
        public string Content { get; set; }

        /// <summary>Monotonic version counter — incremented on each update.</summary>
        public int Version { get; set; }

        /// <summary>Origin of this content: rule / llm_promoted / manual.</summary>
        [MaxLength(20)]
        public string Source { get; set; }

        /// <summary>MD5 checksum first 16 chars (quick "did content change?" check).</summary>
        [MaxLength(64)]
        public string Checksum { get; set; }

        /// <summary>Last time the canonical file content was updated.</summary>
        [JsonConverter(typeof(DateTimeJsonConverter))]
        public DateTime LastUpdatedTime { get; set; }
    }
}
