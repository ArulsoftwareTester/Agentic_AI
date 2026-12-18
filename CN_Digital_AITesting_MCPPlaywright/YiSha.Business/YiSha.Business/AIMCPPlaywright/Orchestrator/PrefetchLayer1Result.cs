using System.Collections.Generic;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Layer1 预取结果 DTO
    ///
    /// 表示 PrefetchLayer1Router.RouteAsync 的返回值，
    /// 仅包含 LLM Tool Router 路由结果（toolName + args），
    /// 不包含脚本内容（脚本下载推迟到消费时执行，避免并发竞争 browser session）。
    ///
    /// 详见 specs/MCPPlaywright-Prefetch-Layer1-Advance-Spec.md §3.2 层级 3
    /// </summary>
    public class PrefetchLayer1Result
    {
        /// <summary>
        /// 目标步骤号（用于消费时匹配 _prefetchedLayer1Result.StepNo == step.StepNo）
        /// </summary>
        public int StepNo { get; set; }

        /// <summary>
        /// LLM Tool Router 路由出的工具名（如 "fill_input_by_label_or_placeholder"）
        /// </summary>
        public string ToolName { get; set; }

        /// <summary>
        /// LLM Tool Router 提取的工具参数（Dictionary 形式）
        /// 消费时会序列化成 JSON 传给 CallOneFormaToolAsync
        /// </summary>
        public Dictionary<string, object> ToolArgs { get; set; }

        /// <summary>
        /// 是否命中（LLM 路由成功）
        /// false 表示 LLM 未选择工具或异常，需走降级路径（Layer2 或正常生成）
        /// </summary>
        public bool IsHit { get; set; }
    }
}
