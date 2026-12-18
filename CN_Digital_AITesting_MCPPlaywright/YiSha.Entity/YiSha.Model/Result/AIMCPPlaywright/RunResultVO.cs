using System.Collections.Generic;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Result.AIMCPPlaywright
{
    public class RunResultVO
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public string RunHistoryId { get; set; }

        public string RunGuid { get; set; }

        public string RunBatchGuid { get; set; }

        public PreprocessInfo PreprocessInfo { get; set; }
    }

    public class PreprocessInfo
    {
        public bool HasVariables { get; set; }

        public List<PreprocessVariableItem> OutVariables { get; set; } = new List<PreprocessVariableItem>();

        public List<PreprocessVariableItem> InVariables { get; set; } = new List<PreprocessVariableItem>();

        public List<PreprocessCascadeItem> CascadeCases { get; set; } = new List<PreprocessCascadeItem>();
    }

    public class PreprocessVariableItem
    {
        public string UserVarName { get; set; }

        public string OriginalValue { get; set; }

        public string ResolvedValue { get; set; }

        public int Order { get; set; }
    }

    public class PreprocessCascadeItem
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }

        public string TestCaseName { get; set; }

        public List<string> ProvidedVariables { get; set; } = new List<string>();
    }
}
