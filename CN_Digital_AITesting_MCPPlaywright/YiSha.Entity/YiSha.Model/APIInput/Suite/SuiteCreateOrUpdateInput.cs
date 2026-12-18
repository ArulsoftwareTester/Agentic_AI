using System;

namespace YiSha.Model.APIInput.Suite
{
    public class SuiteCreateOrUpdateInput
    {
        /// <summary>
        /// Id
        /// </summary>
        public string Id { get; set; }
        /// <summary>
        /// Project Id
        /// </summary>
        public string ProjectId { get; set; }
        /// <summary>
        /// 名称
        /// </summary>
        public string Name { get; set; }
        /// <summary>
        /// 描述
        /// </summary>
        public string Description { get; set; }
        /// <summary>
        /// 角色
        /// </summary>
        public string Role { get; set; }
        /// <summary>
        /// 最大运行次数
        /// </summary>
        public string queueSize { get; set; }
        public DateTime? RunTime { get; set; } = null;
        public string TestPhase { get; set; }
        public bool IsBVT { get; set; }

        public byte DebugMode { get; set; }

        /// <summary>
        /// Suite 级 LoginMutex 开关（Spec P5 灰度发布）。
        /// null=跟随全局配置，true=强制启用（灰度验证），false=强制禁用（紧急回滚）。
        /// </summary>
        public bool? EnableLoginMutex { get; set; }
    }
}
