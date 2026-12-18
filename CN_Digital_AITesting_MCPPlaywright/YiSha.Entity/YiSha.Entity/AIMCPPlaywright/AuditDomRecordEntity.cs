using System;
using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;
using Newtonsoft.Json;
using YiSha.Util;

namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// AuditDomRecord — 失败时捕获的 DOM 快照 / Probe 显式采集的页面语义。
    /// 每次采集按 Category 拆分最多 3 行（page/table/form），各自独立存储，便于查询和合并。
    /// Live Memory Semantic Layer (LMSL) 的 DB 数据源。
    /// 创 建：LMSL P1
    /// 日 期：2026-06-30
    /// </summary>
    [Table("AuditDomRecordEntity")]
    public class AuditDomRecordEntity : BaseExtensionEntity
    {
        /// <summary>项目标识（"flow" / "wcx" / "intune"）</summary>
        [MaxLength(64)]
        public string Project { get; set; }

        /// <summary>页面逻辑 Key（如 "task_edit" / "document_list"）</summary>
        [MaxLength(128)]
        public string PageKey { get; set; }

        /// <summary>语义类别：page / table / form。每次采集按类别拆分独立行。</summary>
        [MaxLength(16)]
        public string Category { get; set; }

        /// <summary>采集时的页面完整 URL</summary>
        [MaxLength(2048)]
        public string PageUrl { get; set; }

        /// <summary>SHA256(PageUrl) 用于快速去重索引。</summary>
        [MaxLength(64)]
        public string UrlHash { get; set; }

        /// <summary>批次运行 ID（去重作用域，同 run 内同 URL 同 Category 不重复插入）</summary>
        [MaxLength(64)]
        public string RunGuid { get; set; }

        /// <summary>触发来源：execute_failed / probe_explicit / manual</summary>
        [MaxLength(32)]
        public string Trigger { get; set; }

        /// <summary>失败步骤序号（execute_failed 触发时记录）</summary>
        public int StepIndex { get; set; }

        /// <summary>
        /// 该类别的语义定义 JSON（7-15KB，只含本 category 的字段）。
        /// 例如 Category=form 时：{"container":".ant-form","item_label":".ant-form-item-label"}。
        /// </summary>
        [Column(TypeName = "nvarchar(MAX)")]
        public string SnapshotJson { get; set; }

        /// <summary>采集时间（用于 LMSL 的 max(CapturedAt) 缓存失效检测）</summary>
        [JsonConverter(typeof(DateTimeJsonConverter))]
        public DateTime? CapturedAt { get; set; }

        /// <summary>是否已合并到 flow.yaml。LMSL 模式下不再必需，默认 false。</summary>
        public bool? MergedToYaml { get; set; }

        /// <summary>合并批次 ID（链到 flow.yaml._merge_meta.version）</summary>
        [MaxLength(64)]
        public string MergeBatchId { get; set; }
    }
}
