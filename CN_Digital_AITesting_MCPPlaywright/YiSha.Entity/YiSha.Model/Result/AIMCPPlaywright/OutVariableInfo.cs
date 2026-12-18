using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Model.Result.AIMCPPlaywright
{
    /// <summary>
    /// Out参数变量信息
    /// </summary>
    public class OutVariableInfo
    {
        /// <summary>
        /// 测试用例ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }
        
        /// <summary>
        /// 步骤编号
        /// </summary>
        public int? StepNo { get; set; }
        
        /// <summary>
        /// 用户变量名
        /// </summary>
        public string UserVarName { get; set; }
    }
}
