using System;
using System.Collections.Generic;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using System.Text;

namespace YiSha.Entity.SystemManage
{
    [Table("EmailSenderAccountEntity")]
    public class EmailSenderAccountEntity: BaseExtensionEntity
    {
        /// <summary>
        /// 服务地址 格式：smtp.126.com  smtp.164.com
        /// </summary>
        public string Host { get; set; }
        /// <summary>
        /// 账号
        /// </summary>
        public string Account { get; set; }
        /// <summary>
        /// 密码
        /// </summary>
        public string PassWord { get; set; }
        /// <summary>
        /// 端口号
        /// </summary>
        public int Port { get; set; }
        /// <summary>
        /// 显示名称
        /// </summary>
        public string DisplayName { get; set; }
    }
}
