using System.Threading.Tasks;
using Newtonsoft.Json.Linq;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    public class FlowLoginStrategy : ILoginStrategy
    {
        public string ProjectName => "Flow";

        private readonly OrchestratorMcpService _mcpService;

        public FlowLoginStrategy(OrchestratorMcpService mcpService)
        {
            _mcpService = mcpService;
        }

        public async Task<JObject> LoginAsync(string browserId, string config, int isMonitor)
        {
            return await _mcpService.McpLogin(browserId, config, isMonitor);
        }
    }
}
