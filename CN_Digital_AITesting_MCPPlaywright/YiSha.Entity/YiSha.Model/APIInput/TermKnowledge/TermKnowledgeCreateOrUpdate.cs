using Newtonsoft.Json;
using YiSha.Util;
﻿using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;

namespace YiSha.Model.APIInput.TermKnowledge
{
    public class TermKnowledgeCreateOrUpdate
    {
        public string Id { get; set; }
        public string ProjectId { get; set; }
        public string? SuiteId { get; set; }
        public string? SuiteName { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long? TestCaseId { get; set; }
        public string? TestCaseName { get; set; }
        public string TermKnowledge { get; set; }
    }
}
