using System.Threading.Tasks;
using Newtonsoft.Json.Linq;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// 登录策略接口 — 不同项目的登录方式通过 IoC 路由
    /// </summary>
    public interface ILoginStrategy
    {
        string ProjectName { get; }

        Task<JObject> LoginAsync(string browserId, string config, int isMonitor);
    }

    /// <summary>
    /// 登录策略工厂接口
    /// </summary>
    public interface ILoginStrategyFactory
    {
        ILoginStrategy GetStrategy(string projectName);
    }
}
