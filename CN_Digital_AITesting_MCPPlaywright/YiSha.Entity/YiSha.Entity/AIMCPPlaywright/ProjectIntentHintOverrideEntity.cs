using System.ComponentModel.DataAnnotations.Schema;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// P0: 项目级 IntentHint 覆写规则表。
    /// 用于隔离项目特定的 IntentHint 规则（如 OneForma 的 CREATE NEW 按钮），
    /// 避免污染共通 prompt 文件（01-StandardizeTestSteps-System.txt）。
    ///
    /// 匹配规则：
    /// - Pattern 支持 glob：*CREATE NEW*button* 匹配 "Click 'CREATE NEW' button"
    /// - Priority 高的先匹配（数字大优先）
    /// - 只覆写 context 和 target_type，不覆写 action（避免破坏步骤语义）
    /// </summary>
    [Table("ProjectIntentHintOverride")]
    public class ProjectIntentHintOverrideEntity : BaseExtensionEntity
    {
        /// <summary>
        /// 项目 ID（0 表示全局规则，对所有项目生效）
        /// </summary>
        [JsonConverter(typeof(StringJsonConverter))]
        public long ProjectId { get; set; }

        /// <summary>
        /// 匹配模式（支持 glob，如 *CREATE NEW*button*）。
        /// 匹配对象：标准化后的步骤描述（小写化）
        /// </summary>
        [System.ComponentModel.DataAnnotations.MaxLength(500)]
        public string Pattern { get; set; }

        /// <summary>
        /// 覆写后的 context 值（page/modal/form/table/menu 等）
        /// </summary>
        [System.ComponentModel.DataAnnotations.MaxLength(50)]
        public string OverrideContext { get; set; }

        /// <summary>
        /// 覆写后的 target_type 值（button/input/select 等）
        /// </summary>
        [System.ComponentModel.DataAnnotations.MaxLength(50)]
        public string OverrideTargetType { get; set; }

        /// <summary>
        /// P1-NVR: 覆写 post_action.wait_navigation 字段。
        /// null=不覆写（保持 LLM 输出）；true=强制导航验证（URL 未变则 warning 触发重试）；false=强制不验证。
        /// 场景：OneForma "CREATE NEW/ADD NEW" button 跳转新页面，但 LLM 不主动生成 wait_navigation=true。
        /// 项目级配置，避免在共通 prompt 中硬编码项目特性。
        /// </summary>
        public bool? OverrideWaitNavigation { get; set; }

        /// <summary>
        /// 优先级（数字大优先，默认 0）
        /// </summary>
        public int Priority { get; set; }

        /// <summary>
        /// 是否启用
        /// </summary>
        public bool Enabled { get; set; } = true;

        /// <summary>
        /// 规则描述（便于管理）
        /// </summary>
        [System.ComponentModel.DataAnnotations.MaxLength(500)]
        public string Description { get; set; }
    }
}
