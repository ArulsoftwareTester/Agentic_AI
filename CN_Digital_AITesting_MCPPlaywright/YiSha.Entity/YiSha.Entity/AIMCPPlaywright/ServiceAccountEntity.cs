using System;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("ServiceAccountEntity")]
    public class ServiceAccountEntity : BaseExtensionEntity
    {
        [MaxLength(200)]
        public string Name { get; set; }

        [MaxLength(100)]
        public string ApiKeyHash { get; set; }

        [MaxLength(50)]
        public string ApiKeyPrefix { get; set; }

        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }

        [MaxLength(500)]
        public string RoleIds { get; set; }

        public DateTime? ExpiresAt { get; set; }

        public bool IsRevoked { get; set; } = false;

        public DateTime? RevokedAt { get; set; }

        public DateTime? LastUsedAt { get; set; }

        [MaxLength(500)]
        public string Description { get; set; }
    }
}
