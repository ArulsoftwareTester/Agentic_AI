using System.ComponentModel;

namespace YiSha.Enum.AIMCPPlaywright
{
    public enum DebugInfoSeverity
    {
        [Description("Normal flow information")]
        Info = 0,

        [Description("Warning, non-critical issue")]
        Warn = 1,

        [Description("Error, needs attention")]
        Error = 2
    }
}
