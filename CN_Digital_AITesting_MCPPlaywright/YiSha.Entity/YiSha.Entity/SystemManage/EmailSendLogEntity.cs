using System.ComponentModel.DataAnnotations.Schema;
using System.Text.Json.Serialization;
using YiSha.Util;

namespace YiSha.Entity.SystemManage
{

    [Table("EmailSendLogEntity")]
    public class EmailSendLogEntity : BaseExtensionEntity
    {
        /// <summary>
        /// 发送邮件账号id
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long EmailId { get; set; }       
        /// <summary>
        /// 0 失败 1 成功
        /// </summary>
        public int SendStatus { get; set; }
        /// <summary>
        /// 记录异常信息
        /// </summary>
        public string Message { get; set; }
    }
}
