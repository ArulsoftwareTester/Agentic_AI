using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("AccountEntity")]
    public class AccountEntity : BaseExtensionEntity
    {
        public string URL { get; set; }
        [MaxLength(200)]
        public string Role { get; set; }
        [MaxLength(200)]
        public string SiteMap { get; set; }
        [MaxLength(200)]
        public string SiteMapPath { get; set; }
        [MaxLength(200)]
        public string AccountName { get; set; }
        [MaxLength(200)]
        public string Password { get; set; }
        [MaxLength(200)]
        public string OTPKey { get; set; }
        [JsonConverter(typeof(StringJsonConverter))]
        public long WorkFlowId { get; set; }
    }
}
