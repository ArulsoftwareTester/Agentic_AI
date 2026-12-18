using System.Collections.Generic;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;

namespace YiSha.Model.Result.AIMCPPlaywright
{
    public class WriteBackPreviewModel
    {
        /// <summary>
        /// Test case ID
        /// </summary>
        public long TestCaseId { get; set; }

        /// <summary>
        /// Test case name
        /// </summary>
        public string TestName { get; set; }

        /// <summary>
        /// Source steps: original natural language steps parsed from TestCaseDetail plain text
        /// </summary>
        public List<TestCaseSteps> SourceSteps { get; set; }

        /// <summary>
        /// Target steps: runtime final steps decoded from TestStepComplete (after standardization + manual changes + Run Pass)
        /// </summary>
        public List<TestCaseSteps> TargetSteps { get; set; }

        /// <summary>
        /// Source test case detail: original TestCaseDetail plain text
        /// </summary>
        public string SourceTestCaseDetail { get; set; }

        /// <summary>
        /// Target test case detail: generated from TargetSteps
        /// </summary>
        public string TargetTestCaseDetail { get; set; }

        /// <summary>
        /// Source expected result: original ExpectedResult value
        /// </summary>
        public string SourceExpectedResult { get; set; }

        /// <summary>
        /// Target expected result: generated from TargetSteps
        /// </summary>
        public string TargetExpectedResult { get; set; }

        /// <summary>
        /// Variable mappings applied during processing
        /// </summary>
        public List<WriteBackVariableMapping> VariableMappings { get; set; }

        /// <summary>
        /// Whether there are meaningful differences between source and target
        /// </summary>
        public bool HasDifferences { get; set; }

        /// <summary>
        /// Summary of changes
        /// </summary>
        public WriteBackChangeSummary ChangeSummary { get; set; }
    }

    public class WriteBackVariableMapping
    {
        /// <summary>
        /// User variable name
        /// </summary>
        public string UserVarName { get; set; }

        /// <summary>
        /// Original value (template form)
        /// </summary>
        public string OriginalValue { get; set; }

        /// <summary>
        /// Resolved value (runtime form, if applicable)
        /// </summary>
        public string ResolvedValue { get; set; }

        /// <summary>
        /// Contract type: 1=In, 2=Out
        /// </summary>
        public int ContractType { get; set; }

        /// <summary>
        /// Whether this variable was preserved in the target steps
        /// </summary>
        public bool IsPreserved { get; set; }
    }

    public class WriteBackChangeSummary
    {
        /// <summary>
        /// Total number of source steps
        /// </summary>
        public int SourceStepCount { get; set; }

        /// <summary>
        /// Total number of target steps
        /// </summary>
        public int TargetStepCount { get; set; }

        /// <summary>
        /// Number of steps with action text changes
        /// </summary>
        public int ActionChangedCount { get; set; }

        /// <summary>
        /// Number of steps with expectation changes
        /// </summary>
        public int ExpectationChangedCount { get; set; }

        /// <summary>
        /// Number of variables preserved
        /// </summary>
        public int VariablesPreservedCount { get; set; }

        /// <summary>
        /// Number of deterministic variable values restored
        /// </summary>
        public int DeterministicValuesRestoredCount { get; set; }
    }
}
