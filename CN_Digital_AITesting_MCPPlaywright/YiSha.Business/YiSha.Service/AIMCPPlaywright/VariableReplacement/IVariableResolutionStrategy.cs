using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;

namespace YiSha.Service.AIMCPPlaywright.VariableReplacement
{
    public interface IVariableResolutionStrategy
    {
        Task<VariableResolutionResult> ResolveAsync(
            string content,
            Dictionary<string, string> userVariables,
            BuiltinVariableManager builtinManager,
            ReplacementOrder order);

        ReplacementOrder DetermineOrder(
            Dictionary<string, string> userVariables,
            BuiltinVariableManager builtinManager);
    }

    public class VariableResolutionResult
    {
        public string ProcessedContent { get; set; }
        public Dictionary<string, string> DeterministicMapping { get; set; } = new Dictionary<string, string>();
        public bool Success { get; set; }
        public string ErrorMessage { get; set; }

        public static VariableResolutionResult Ok(string content, Dictionary<string, string> mapping = null)
        {
            return new VariableResolutionResult
            {
                ProcessedContent = content,
                DeterministicMapping = mapping ?? new Dictionary<string, string>(),
                Success = true
            };
        }

        public static VariableResolutionResult Fail(string errorMessage)
        {
            return new VariableResolutionResult
            {
                Success = false,
                ErrorMessage = errorMessage
            };
        }
    }
}
