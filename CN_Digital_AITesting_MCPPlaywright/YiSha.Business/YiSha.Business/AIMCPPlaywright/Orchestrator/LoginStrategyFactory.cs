using System;
using System.Collections.Generic;
using System.Linq;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    public class LoginStrategyFactory : ILoginStrategyFactory
    {
        private readonly Dictionary<string, ILoginStrategy> _strategies;
        private readonly ILoginStrategy _default;

        public LoginStrategyFactory(IEnumerable<ILoginStrategy> strategies)
        {
            _strategies = strategies.ToDictionary(s => s.ProjectName, StringComparer.OrdinalIgnoreCase);
            _default = _strategies.GetValueOrDefault("OneForma")
                       ?? strategies.First();
        }

        public ILoginStrategy GetStrategy(string projectName)
        {
            return _strategies.GetValueOrDefault(projectName, _default);
        }
    }
}