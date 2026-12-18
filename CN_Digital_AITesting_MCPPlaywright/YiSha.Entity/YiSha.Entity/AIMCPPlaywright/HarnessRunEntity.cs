using System;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// HarnessRunEntity — harness pipeline run history.
    /// Persisted so run history is visible across machine boundaries (in-memory _runs cache
    /// is lost on process restart; DB is the source of truth).
    /// Spec: harness-business-content-persist-to-db/spec.md §1 HarnessRunEntity.
    /// </summary>
    [Table("HarnessRunEntity")]
    public class HarnessRunEntity : BaseExtensionEntity
    {
        /// <summary>Pipeline run unique id (32-char GUID without hyphens).</summary>
        [MaxLength(32)]
        public string RunGuid { get; set; }

        /// <summary>FK to ProjectEntity.</summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }

        /// <summary>Pipeline status: running / success / failed / abandoned.</summary>
        [MaxLength(20)]
        public string Status { get; set; }

        /// <summary>Subprocess exit code (null while still running).</summary>
        public int? ExitCode { get; set; }

        /// <summary>Pipeline start time.</summary>
        [JsonConverter(typeof(DateTimeJsonConverter))]
        public DateTime StartedAt { get; set; }

        /// <summary>Pipeline finish time (null while still running).</summary>
        [JsonConverter(typeof(DateTimeJsonConverter))]
        public DateTime? FinishedAt { get; set; }

        /// <summary>Pipeline mode: source-driven / cases-driven.</summary>
        [MaxLength(50)]
        public string Mode { get; set; }

        /// <summary>From-stage resume parameter (null when running from the beginning).</summary>
        [MaxLength(100)]
        public string FromStage { get; set; }

        /// <summary>Whether --llm-augmented flag was passed to the pipeline.</summary>
        public bool LlmAugmented { get; set; }

        /// <summary>Whether --skip-runtime-probe flag was passed.</summary>
        public bool SkipRuntimeProbe { get; set; }

        /// <summary>Whether --skip-precheck flag was passed.</summary>
        public bool SkipPrecheck { get; set; }

        /// <summary>Whether --skip-self-verify flag was passed.</summary>
        public bool SkipSelfVerify { get; set; }

        /// <summary>Count of source:"llm" artifacts produced in this run.</summary>
        public int LlmArtifactsCount { get; set; }

        /// <summary>OS process ID of the subprocess for diagnostics (Cancel is not supported cross-machine).</summary>
        public int? SubprocessPid { get; set; }

        /// <summary>Error message when subprocess start failed (truncated to 2000 chars).</summary>
        [MaxLength(2000)]
        public string Error { get; set; }
    }
}
