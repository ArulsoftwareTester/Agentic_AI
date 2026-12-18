using Newtonsoft.Json;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("FileUploadEntity")]
    public class FileUploadEntity : BaseExtensionEntity
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }
        [MaxLength(200)]
        public string OriginalFileName { get; set; }
        [MaxLength(200)]
        public string NewFileName { get; set; }
        [MaxLength(500)]
        public string FilePath { get; set; }
        public bool UploadStatus { get; set; } = false;

    }
}
