using Newtonsoft.Json;
using YiSha.Util;
﻿using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace YiSha.Model.Result.AIMCPPlaywright.TestCaseRunHistory
{
    public class TestCaseRunHistoryLockedOutput
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long Id { get; set; }
        public long TestCaseId { get; set; }
        public int RunStatus { get; set; }
        public int RunResult { get; set; }
    }
}
