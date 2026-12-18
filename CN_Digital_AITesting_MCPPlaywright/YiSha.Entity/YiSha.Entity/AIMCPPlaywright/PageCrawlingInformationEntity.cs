using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("PageCrawlingInformationEntity")]
    public class PageCrawlingInformationEntity : BaseExtensionEntity
    {

        /// <summary>
        ///   环境ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long EnvironmentId { get; set; }
        /// <summary>
        /// 项目ID
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }
        /// <summary>
        /// 角色Id
        /// </summary>
        /// <returns></returns>
        [StringLength(200)]
        public string RoleId { get; set; }
        /// <summary>
        /// 页面名称
        /// </summary>
        public string PageName { get; set; }
        /// <summary>
        /// 页面URL
        /// </summary>
        public string PageUrl { get; set; } = string.Empty;
        /// <summary>
        /// json结果
        /// </summary>
        public string JsonResult { get; set; } = string.Empty;
        /// <summary>
        /// 页面DOM
        /// </summary>
        public string PageDom { get; set; } = string.Empty;
        /// <summary>
        /// 页面层级level
        /// </summary>
        public string PageLevel { get; set; } = string.Empty;
        /// <summary>
        /// 页面base64截图
        /// </summary>
        public string Screenshot { get; set; } = string.Empty;
        /// <summary>
        /// 页面内容描述CN
        /// </summary>
        public string PageContentDescriptionCN { get; set; } = string.Empty;
        /// <summary>
        /// 页面内容描述EN
        /// </summary>
        public string PageContentDescriptionEN { get; set; } = string.Empty;

    }
}
