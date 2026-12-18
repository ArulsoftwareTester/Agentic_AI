
using System.ComponentModel.DataAnnotations.Schema;
using YiSha.Enum.AIMCPPlaywright;
using Newtonsoft.Json;
using YiSha.Util;


namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("BreakingChangeAndTestCaseMappingEntity")]

    public class BreakingChangeAndTestCaseMappingEntity : BaseExtensionEntity
    {
        /// <summary>
        ///BreakingChangeID关联BreakingChangeEntity.ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long BreakingChangeID { get; set; }
        /// <summary>
        /// 测试用例ID关联TestCaseEntity.ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long TestCaseID { get; set; }
        /// <summary>
        /// 影响
        /// </summary>
        public string Effect { get; set; }
        /// <summary>
        /// 状态（0Open、1Close）
        /// </summary>
        public int Status { get; set; }
        /// <summary>
        /// 类型     // 0：更新，1：增加，2：删除，4：无变动
        /// </summary>
        public CompareStatusEnum Type { get; set; }
    }
}
