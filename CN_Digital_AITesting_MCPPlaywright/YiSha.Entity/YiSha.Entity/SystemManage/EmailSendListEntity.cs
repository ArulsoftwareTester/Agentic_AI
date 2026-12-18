using System;
using System.Collections.Generic;
using System.ComponentModel.DataAnnotations.Schema;
using System.Text;
using System.Text.Json.Serialization;
using YiSha.Util;

namespace YiSha.Entity.SystemManage
{
    [Table("EmailSendListEntity")]
    public class EmailSendListEntity : BaseExtensionEntity
    {
        /// <summary>
        /// 发送邮件账号id
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long SenderAccountId { get; set; }
        /// <summary>
        /// 接收者
        /// </summary>
        public string To { get; set; }
        /// <summary>
        /// 抄送者
        /// </summary>
        public string CC { get; set; }
        /// <summary>
        /// 主题
        /// </summary>
        public string Subject { get; set; }
        /// <summary>
        /// 邮件内容
        /// </summary>
        public string Content { get; set; }
        /// <summary>
        /// 是否是 html 0 不是 1 是
        /// </summary>
        public int IsHtml { get; set; } = 0;
        /// <summary>
        /// 附件
        /// </summary>
        public string Attachment { get; set; }
        /// <summary>
        /// 是否发送0 未发送 1 已发送
        /// </summary>
        public int IsSend { get; set; }
        /// <summary>
        /// 是否成功 0 未成功 1 已成功
        /// </summary>
        public int IsSuccess { get; set; }
    }
}
