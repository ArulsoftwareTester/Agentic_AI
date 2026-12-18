using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using YiSha.Enum.AIMCPPlaywright;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    public class TestCaseVariableListParam
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long? TestCaseId { get; set; }
        public VariableContractTypeEnum? ContractType { get; set; }
        public string UserVarName { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long SuiteId { get; set; }
        public string LastRunBatchGuid { get; set; }
    }
}