﻿﻿﻿using System.Collections.Generic;

namespace YiSha.Model.Result.AIMCPPlaywright.TestCase
{    /// <summary>
     ///TestCase返回实体
     /// </summary>
    public class TestCaseAiFlowOutput
    {
        public string CaseTempId { get; set; }
        public List<CaseTemp> CaseTemps { get; set; }
        public OptimizeInsight OptimizeInsight { get; set; }
    }
    public class CaseTemp
    {
        public string TestCaseDetail { get; set; }
    }
    public class OptimizeInsight
    {
        public string Problem { get; set; }
        public string Optimization { get; set; }
    }
}
