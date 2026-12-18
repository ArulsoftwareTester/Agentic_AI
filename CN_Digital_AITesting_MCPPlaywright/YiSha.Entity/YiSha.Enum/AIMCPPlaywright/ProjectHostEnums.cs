using System.ComponentModel;

namespace YiSha.Enum.AIMCPPlaywright
{
    /// <summary>
    /// Wave stage of an AI Native project pipeline (Wave 1 - Wave 5 + Post-Wave).
    /// Spec: rebuild-home-and-add-ai-native-project-host/spec.md Section 2.2.
    /// </summary>
    public enum ProjectHostWaveStage
    {
        [Description("Wave 1: Static Scan")]
        Wave_1 = 1,

        [Description("Wave 2: Dynamic Probe Scan")]
        Wave_2 = 2,

        [Description("Wave 3: Merge to Practical Foundation")]
        Wave_3 = 3,

        [Description("Wave 4: Generate Cases")]
        Wave_4 = 4,

        [Description("Wave 5: Execute & Validate")]
        Wave_5 = 5,

        [Description("Post-Wave: Coverage Audit & Sign-Off")]
        Post_Wave = 6
    }

    /// <summary>
    /// Lifecycle status of a single ProjectHost step (state machine value).
    /// Spec Section 4: PENDING -> IN_PROGRESS -> COMPLETED, with BLOCKED branch.
    /// </summary>
    public enum ProjectHostStepStatus
    {
        [Description("Pending")]
        PENDING = 0,

        [Description("In Progress")]
        IN_PROGRESS = 1,

        [Description("Completed")]
        COMPLETED = 2,

        [Description("Blocked")]
        BLOCKED = 3
    }

    /// <summary>
    /// Overall status of an AI Native Project Host (project-level lifecycle).
    /// Spec Section 7: PENDING -> ACTIVE -> LONG_TERM_SEDIMENTATION or NEEDS_REMEDIATION.
    /// </summary>
    public enum ProjectHostStatus
    {
        [Description("Pending")]
        PENDING = 0,

        [Description("Active")]
        ACTIVE = 1,

        [Description("Long-Term Sedimentation")]
        LONG_TERM_SEDIMENTATION = 2,

        [Description("Needs Remediation")]
        NEEDS_REMEDIATION = 3
    }

    /// <summary>
    /// Responsibility party for a ProjectHost step (AI / TC / PO / Human).
    /// Spec Section 2.2 table. "AI" is assistant-agnostic — works with Trae, Cursor, Claude, Copilot, etc.
    /// </summary>
    public enum ProjectHostResponsibility
    {
        [Description("AI")]
        AI = 1,

        [Description("TC")]
        TC = 2,

        [Description("PO")]
        PO = 3,

        [Description("Human")]
        HUMAN = 4
    }
}
