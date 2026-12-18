using System.Collections.Generic;

namespace YiSha.Model.Result.AIMCPPlaywright
{
    public class VariableDependencyGraphDTO
    {
        public List<TestCaseDependencyNode> TestCases { get; set; } = new List<TestCaseDependencyNode>();
    }

    public class TestCaseDependencyNode
    {
        public string TestCaseId { get; set; }
        public string TestCaseName { get; set; }
        public List<VariableEdgeInfo> OutVariables { get; set; } = new List<VariableEdgeInfo>();
        public List<VariableEdgeInfo> InVariables { get; set; } = new List<VariableEdgeInfo>();
        public List<string> DependsOn { get; set; } = new List<string>();
        public List<string> ConsumedBy { get; set; } = new List<string>();
    }

    public class VariableEdgeInfo
    {
        public string UserVarName { get; set; }
        public string ResolvedValue { get; set; }
        public string SourceTestCaseId { get; set; }
    }
}
