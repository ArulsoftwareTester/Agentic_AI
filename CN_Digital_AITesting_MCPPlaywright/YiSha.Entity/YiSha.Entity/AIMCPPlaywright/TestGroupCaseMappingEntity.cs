using System.ComponentModel.DataAnnotations.Schema;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("TestGroupCaseMappingEntity")]
    public class TestGroupCaseMappingEntity : BaseExtensionEntity
    {

        /// <summary>
        /// 测试组ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestGroupId { get; set; }
        /// <summary>
        /// 测试案例ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestcaseId { get; set; }
        /// <summary>
        /// 执行顺序（执行顺序号（数字越小越先执行）1,2,3）
        /// </summary>
        public int SortOrder { get; set; }
        // <summary>
        /// 状态
        /// </summary>
        public int Status { get; set; }
    }
}
