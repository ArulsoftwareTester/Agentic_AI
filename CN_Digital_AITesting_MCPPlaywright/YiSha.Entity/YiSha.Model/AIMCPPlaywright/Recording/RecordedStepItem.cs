using System;

namespace YiSha.Model.AIMCPPlaywright
{
    /// <summary>
    /// 录制步骤 DTO（v3.0：无 source 字段，录制步骤与手写步骤完全混排）。
    ///
    /// 由 MCP nl_converter 批量转换产出，通过 RecordingController API 回传后端，
    /// 最终 InsertRange 到 OrchestratorStepExecutor 的 steps 列表，与手写步骤混排执行。
    ///
    /// Spec: interactive-case-recorder/spec.md §4 NL Conversion via LLM
    /// </summary>
    [Serializable]
    public class RecordedStepItem
    {
        /// <summary>步骤序号（录制器产出，InsertRange 时由 OrchestratorStepExecutor 重排）</summary>
        public int StepNo { get; set; }

        /// <summary>自然语言动作描述（如 "Click 'Submit' button"）</summary>
        public string Action { get; set; } = "";

        /// <summary>期望结果（可为空，verify 类步骤才有值）</summary>
        public string Expectation { get; set; } = "";

        /// <summary>输入参数（fill/select 类步骤的值，click 类为空）</summary>
        public string Parameter { get; set; } = "";

        /// <summary>
        /// Screenshot URL bound to this step (e.g. "/uploads/recording/{runGuid}/step_{N}.png").
        /// Empty for handwritten steps; populated for recorded steps when MCP stop_recording
        /// returns screenshot bytes. Spec: recording-human-in-the-loop/spec.md §2.1 改动 2.
        /// </summary>
        public string ScreenshotUrl { get; set; } = "";

        /// <summary>
        /// Probe verification warning (null/empty if element was found on page).
        /// Populated by MCP stop_recording's step_verifier when the target element
        /// is not found on the current page. The frontend shows a ⚠️ icon for
        /// steps with warnings, prompting the user to review the label.
        /// Non-fatal: steps with warnings are still inserted into TestStepComplete.
        /// </summary>
        public string VerifyWarning { get; set; } = "";

        /// <summary>
        /// Intent hint JSON blob from MCP's NL converter (Phase 2+).
        /// Holds the structured intent (context/action/target_type/label) plus
        /// recorded_locator and container_anchor captured during recording.
        /// Serialized as a compact JSON string to match TestStep.IntentHint format.
        /// Empty string when MCP did not produce an intent_hint for the step.
        /// Flow: MCP nl_converter → intent_hint JSON object → ParseRecordedStepsFromMcpResponse
        ///   → IntentHint string → ConvertToTestSteps → TestStep.IntentHint → FastPath/LLM routing.
        /// </summary>
        public string IntentHint { get; set; } = "";

        /// <summary>
        /// Immutable recorder-produced intent hint (P-Fix-RecordIntentHint).
        /// Source: MCP nl_converter writes "record_intenthint" (snake_case) into each
        /// action object — same JSON payload as IntentHint but flagged as recorder-captured
        /// so the standardize pass must NOT overwrite it. Carries the original
        /// recorded_locator + container_anchor selector data verbatim.
        /// Serialized as compact JSON string; empty = MCP did not produce record_intenthint.
        /// Flow: MCP nl_converter → record_intenthint JSON → ParseRecordedStepsFromMcpResponse
        ///   → RecordIntentHint string → ConvertToTestSteps → TestStep.RecordIntentHint →
        ///   FastPath merge (inject recorded_locator + container_anchor into cached IntentHintJson).
        /// </summary>
        public string RecordIntentHint { get; set; } = "";
    }
}
