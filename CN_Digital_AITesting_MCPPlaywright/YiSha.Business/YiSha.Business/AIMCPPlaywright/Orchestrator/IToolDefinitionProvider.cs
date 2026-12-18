using System.Threading.Tasks;
using Newtonsoft.Json.Linq;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// 工具定义提供者接口（窄接口）
    ///
    /// 用途：PrefetchLayer1Router 通过此接口获取 MCP 工具定义，
    /// 物理上隔离对 OrchestratorMcpService 执行类方法
    /// （CallOneFormaToolAsync / McpExecuteScript / McpGetPageHtml / McpLogin 等）的访问。
    ///
    /// 设计原理（4 层纵深防御 - 层级 1）：
    ///   PrefetchLayer1Router 类只注入 IToolDefinitionProvider，
    ///   不注入 OrchestratorMcpService，
    ///   从而 100% 保证 Layer1 预取不会调用任何碰 browser session 的方法，
    ///   避免与 Step N 的 MCP 执行竞争 browser session。
    ///
    /// 该接口只暴露 MCP 协议 tools/list 元数据查询（不碰 browser），
    /// 实现类 OrchestratorMcpService 用显式接口实现，避免污染主接口。
    ///
    /// 详见 specs/MCPPlaywright-Prefetch-Layer1-Advance-Spec.md §3.2 层级 1
    /// </summary>
    public interface IToolDefinitionProvider
    {
        /// <summary>
        /// 获取 oneforma_mcp 工具定义列表（带 5 分钟缓存）
        ///
        /// 调用 MCP 协议 tools/list，仅查询工具元数据（name/description/inputSchema），
        /// 不执行任何 Playwright 命令，不碰 browser session。
        ///
        /// 缓存策略：
        ///   - 首次调用走 MCP HTTP（~100ms）
        ///   - 后续 5 分钟内走内存缓存（~0ms）
        ///   - 缓存过期后自动刷新
        /// </summary>
        /// <returns>工具定义 JArray，每个元素包含 name/description/inputSchema</returns>
        Task<JArray> GetToolDefinitionsAsync();
    }
}
