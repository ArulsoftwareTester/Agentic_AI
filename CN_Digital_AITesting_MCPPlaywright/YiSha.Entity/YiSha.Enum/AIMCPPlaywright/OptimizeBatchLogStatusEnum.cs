using System.ComponentModel;
namespace YiSha.Enum.AIMCPPlaywright
{
    public enum OptimizeBatchLogStatusEnum
    {
        /// <summary>
        /// 进行中
        /// </summary>
        [Description("Inprogress")]
        Inprogress = 0,
        /// <summary>
        /// 已完成
        /// </summary>
        [Description("Completed")]
        Completed = 1,
    }
}
