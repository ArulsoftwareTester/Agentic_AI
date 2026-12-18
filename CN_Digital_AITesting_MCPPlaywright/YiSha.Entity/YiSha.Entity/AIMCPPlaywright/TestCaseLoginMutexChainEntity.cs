using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// Login Mutex Chain — groups test cases by LoginKey (RoleId) so that cases
    /// sharing the same login credentials run serially, preventing Flow platform
    /// login mutual eviction (one login kicks the previous session).
    ///
    /// Semantics: linear linked list (one-to-one predecessor → successor),
    /// distinct from TestCaseDependencyEdge (DAG, many-to-many).
    ///
    /// Release rule: when a case completes (success OR failure), release the
    /// successor regardless of result (no failure cascade).
    /// </summary>
    [Table("TestCaseLoginMutexChain")]
    public class TestCaseLoginMutexChainEntity : BaseExtensionEntity
    {
        /// <summary>
        /// Project ID (denormalized for queries)
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }

        /// <summary>
        /// Suite ID (denormalized for queries)
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long SuiteId { get; set; }

        /// <summary>
        /// Batch run identifier — isolates chains across batches
        /// </summary>
        [MaxLength(100)]
        public string RunBatchGuid { get; set; }

        /// <summary>
        /// Current test case ID (the case waiting in chain)
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }

        /// <summary>
        /// Predecessor test case ID (the case that must complete first).
        /// ChainOrder=0 cases have PredecessorTestCaseId=0 (no predecessor).
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long PredecessorTestCaseId { get; set; }

        /// <summary>
        /// Position in chain (0 = first, can run immediately).
        /// Higher numbers wait for predecessor to complete.
        /// </summary>
        public int ChainOrder { get; set; }

        /// <summary>
        /// Login key = TestCaseEntity.RoleId (string).
        /// Cases with the same LoginKey share login credentials and must run serially.
        /// </summary>
        [MaxLength(200)]
        public string LoginKey { get; set; }
    }
}
