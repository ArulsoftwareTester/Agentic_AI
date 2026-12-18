using System.ComponentModel.DataAnnotations.Schema;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("TestCaseDependencyEdge")]
    public class TestCaseDependencyEdge : BaseExtensionEntity
    {
        /// <summary>
        /// Batch run identifier
        /// </summary>
        [System.ComponentModel.DataAnnotations.MaxLength(100)]
        public string RunBatchGuid { get; set; }

        /// <summary>
        /// The dependent (downstream) test case
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }

        /// <summary>
        /// The upstream test case this depends on
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long UpstreamCaseId { get; set; }

        /// <summary>
        /// Whether the upstream has finished
        /// </summary>
        public bool IsResolved { get; set; }
    }
}