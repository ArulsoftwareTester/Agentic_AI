using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Param.AIMCPPlaywright
{
    public class TestCaseVariableHistoryListParam
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long? TestCaseId { get; set; }
        public string UserVarName { get; set; }
        public string ChangeType { get; set; }
    }
}