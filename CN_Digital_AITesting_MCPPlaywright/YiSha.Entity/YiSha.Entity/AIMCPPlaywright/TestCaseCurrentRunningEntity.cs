using Newtonsoft.Json;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("TestCaseCurrentRunningEntity")]
    public class TestCaseCurrentRunningEntity : BaseExtensionEntity
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseId { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long EnvironmentId { get; set; }
        [MaxLength(50)]
        public string RunGuid { get; set; }
        /// <summary>
        /// 0- 日常调试或运行单个多个测试用例 
        /// 4- 批量运行测试用例
        /// </summary>
        public ScreenNameEnum ScreenName { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long SuiteId { get; set; }
    }
}
