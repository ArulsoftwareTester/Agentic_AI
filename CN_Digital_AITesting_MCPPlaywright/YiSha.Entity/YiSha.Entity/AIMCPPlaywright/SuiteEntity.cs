using Newtonsoft.Json;
using System;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// test case suite 维护表
    /// </summary>
    [Table("SuiteEntity")]
    public class SuiteEntity : BaseExtensionEntity
    {
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }
        [MaxLength(200)]
        public string Name { get; set; }
        public string Description { get; set; }
        public int Maxmum { get; set; }
        /// <summary>
        /// 用来保存testcase id 列表
        /// </summary>
        public string TestCaseIds { get; set; }
        public string Role { get; set; }
        public DateTime? RunTime { get; set; }
        public string TestPhase { get; set; }
        public bool IsBVT { get; set; }
        /// <summary>
        /// 调试模式（0=正常模式，1=调试模式）
        /// </summary>
        public byte DebugMode { get; set; }

        /// <summary>
        /// Debug info visibility level (1-5). Controls which category levels are visible.
        /// 1=Variable, 2=+Dependency, 3=+Execution, 4=+Validation, 5=All.
        /// Admin always sees all levels regardless of this setting.
        /// </summary>
        public int DebugInfoLevel { get; set; } = 5;

        /// <summary>
        /// Suite 级 LoginMutex 开关（null=跟随全局配置，true=强制启用，false=强制禁用）。
        /// 用于灰度发布：先在指定 Suite 上验证 LoginMutex，再全量启用。
        /// </summary>
        public bool? EnableLoginMutex { get; set; }
    }
}
