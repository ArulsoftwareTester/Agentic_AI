using System.ComponentModel;

namespace YiSha.Enum.AIMCPPlaywright
{
    public enum CaseTempStatusEnum
    {   /// <summary>
        /// 
        /// </summary>
        [Description("New")]
        New = 0,
        /// <summary>
        /// 处理中
        /// </summary>
        [Description("Processing")]
        Processing = 1,
        /// <summary>
        /// 已完成
        /// </summary>
        [Description("Finished")]
        Finished = 2
    }
}
