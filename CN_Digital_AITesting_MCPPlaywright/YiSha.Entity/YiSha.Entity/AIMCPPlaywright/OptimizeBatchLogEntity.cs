using System.ComponentModel.DataAnnotations.Schema;
using YiSha.Enum.AIMCPPlaywright;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("OptimizeBatchLogEntity")]
    public class OptimizeBatchLogEntity : BaseExtensionEntity
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }
        public string UserName { get; set; }
        public OptimizeBatchLogStatusEnum? Status { get; set; }
        /// <summary>
        /// 是否应用到Library 1是，0否
        /// </summary>
        public int IsApply { get; set; }
        /// <summary>
        /// 撤销备注
        /// </summary>
        public string Reson { get; set; }

        public string PreprocessingName { get; set; }

    }
}
