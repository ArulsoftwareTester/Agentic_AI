using System.ComponentModel;

namespace YiSha.Enum.AIMCPPlaywright
{
    public enum DebugInfoCategory
    {
        [Description("Variable resolution error")]
        Variable = 1,

        [Description("Dependency resolution error")]
        Dependency = 2,

        [Description("Execution error")]
        Execution = 3,

        [Description("Validation error")]
        Validation = 4,

        [Description("System/infrastructure error")]
        System = 5,

        [Description("Container lifecycle event")]
        Container = 6,

        [Description("HealSignal — 步骤执行前/失败时采集的 DOM 信号快照")]
        HealSignal = 7,

        [Description("HealRouter — 自愈决策（strategy + reason + signal + intent）")]
        HealRouter = 8,

        [Description("EAD — ElementAliasDictionary 命中/未命中/硬覆盖")]
        EAD = 9,

        [Description("CapabilityGap — 能力缺口（无 builder / builder 失败聚合）")]
        CapabilityGap = 10,

        [Description("StepSummary — 步骤摘要（路由结果 + 自愈触发 + 最终 pass/fail + rootCause）")]
        StepSummary = 11,

        [Description("LLMDiagnosis — LLM-generated failure diagnosis (Phase 4 / Plugin L6 fallback)")]
        LLMDiagnosis = 12
    }
}
