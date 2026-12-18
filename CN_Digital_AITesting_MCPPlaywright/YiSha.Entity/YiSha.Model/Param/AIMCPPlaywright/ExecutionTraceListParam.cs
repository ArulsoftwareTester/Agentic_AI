using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    public class ExecutionTraceListParam
    {
        public string RunGuid { get; set; }

        [JsonConverter(typeof(StringJsonConverter))]
        public long? SuiteId { get; set; }

        [JsonConverter(typeof(StringJsonConverter))]
        public long? TestCaseId { get; set; }

        public string Phase { get; set; }

        public string Status { get; set; }
    }
}
