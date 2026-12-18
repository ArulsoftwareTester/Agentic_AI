using System.ComponentModel;

namespace YiSha.Enum.AIMCPPlaywright
{
    /// <summary>
    /// 变量契约类型枚举
    /// </summary>
    public enum VariableContractTypeEnum
    {
        /// <summary>
        /// 输入参数
        /// </summary>
        [Description("输入参数")]
        In = 1,

        /// <summary>
        /// 输出参数
        /// </summary>
        [Description("输出参数")]
        Out = 2
    }

    /// <summary>
    /// 变量来源枚举
    /// </summary>
    public enum VariableSourceEnum
    {
        /// <summary>
        /// 测试用例Out参数
        /// </summary>
        [Description("测试用例Out参数")]
        TestCaseOut = 1,

        /// <summary>
        /// 用户临时变量
        /// </summary>
        [Description("用户临时变量")]
        UserTemp = 2
    }

    /// <summary>
    /// API状态枚举
    /// </summary>
    public enum ApiStatusEnum
    {
        /// <summary>
        /// 失败
        /// </summary>
        [Description("失败")]
        Fail = 0,

        /// <summary>
        /// 成功
        /// </summary>
        [Description("成功")]
        Success = 1
    }

    /// <summary>
    /// 调试模式枚举
    /// </summary>
    public enum DebugModeEnum
    {
        /// <summary>
        /// 正常模式
        /// </summary>
        [Description("正常模式")]
        Normal = 0,

        /// <summary>
        /// 调试模式
        /// </summary>
        [Description("调试模式")]
        Debug = 1
    }

    /// <summary>
    /// 操作结果标签枚举
    /// </summary>
    public enum ResultTagEnum
    {
        /// <summary>
        /// 失败
        /// </summary>
        [Description("失败")]
        Fail = 0,

        /// <summary>
        /// 成功
        /// </summary>
        [Description("成功")]
        Success = 1
    }

    /// <summary>
    /// 变量状态枚举
    /// </summary>
    public enum VariableStateEnum
    {
        /// <summary>
        /// 等待输入
        /// </summary>
        [Description("等待输入")]
        WaitingForInput = 1,

        /// <summary>
        /// 自动分配
        /// </summary>
        [Description("自动分配")]
        AutoAssigned = 2,

        /// <summary>
        /// 用户覆盖
        /// </summary>
        [Description("用户覆盖")]
        UserOverridden = 3
    }

    public enum LockClearingPolicyEnum
    {
        Protected = 1,
        Clearable = 2,
        ConfirmRequired = 3
    }
}