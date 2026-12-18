using System;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// HarnessInputsEntity — persisted Step 2 form inputs per project.
    /// Keyed by ProjectId (unique). Lets the Console page load saved inputs
    /// from DB on page refresh (replaces localStorage-only persistence).
    /// Spec: harness-console-ux-fixes/spec.md Task 1.
    /// </summary>
    [Table("HarnessInputsEntity")]
    public class HarnessInputsEntity : BaseExtensionEntity
    {
        /// <summary>FK to ProjectEntity. Unique — one saved inputs set per project.</summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }

        /// <summary>Path to source code directory (React/Vue).</summary>
        [Column(TypeName = "nvarchar(max)")]
        public string SourceCodePath { get; set; }

        /// <summary>URL of the running application for runtime census.</summary>
        [MaxLength(500)]
        public string ApplicationUrl { get; set; }

        /// <summary>Login username for runtime census authentication.</summary>
        [MaxLength(200)]
        public string LoginUsername { get; set; }

        /// <summary>Login password for runtime census authentication.</summary>
        [Column(TypeName = "nvarchar(max)")]
        public string LoginPassword { get; set; }

        /// <summary>Pipeline mode: source-driven / cases-driven.</summary>
        [MaxLength(50)]
        public string Mode { get; set; }

        /// <summary>Skip runtime probe checkbox (Step 2 advanced options).</summary>
        public bool SkipRuntimeProbe { get; set; }

        /// <summary>Skip precheck checkbox (Step 2 advanced options).</summary>
        public bool SkipPrecheck { get; set; }

        /// <summary>Skip self-verify checkbox (Step 2 advanced options).</summary>
        public bool SkipSelfVerify { get; set; }
    }
}
