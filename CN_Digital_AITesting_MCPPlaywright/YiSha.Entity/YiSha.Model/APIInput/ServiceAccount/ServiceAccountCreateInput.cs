using System;
using System.ComponentModel.DataAnnotations;

namespace YiSha.Model.APIInput.ServiceAccount
{
    public class ServiceAccountCreateInput
    {
        [MaxLength(200)]
        public string Name { get; set; }

        public long ProjectId { get; set; }

        [MaxLength(500)]
        public string RoleIds { get; set; }

        public DateTime? ExpiresAt { get; set; }

        [MaxLength(500)]
        public string Description { get; set; }
    }
}
