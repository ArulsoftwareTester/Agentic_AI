using System.ComponentModel;

namespace YiSha.Enum.AIMCPPlaywright
{
    public enum TestCaseRunResult
    {
        [Description("未运行")]
        NotRun = 0,
        [Description("成功")]
        Success = 1,
        [Description("失败")]
        Failure = 2,
        [Description("已取消")]
        Cancelled = 3,
        [Description("已阻塞")]
        Blocked = 4,
    }
}
