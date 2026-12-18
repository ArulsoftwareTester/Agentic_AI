using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;

namespace YiSha.Model.APIInput.TestCase
{
    public class CreateTestCaseStandardRunInput
    {
        public string Id { get; set; }
        public string EnvironmentId { get; set; }
        public List<TestCaseSteps> TestStepComplete { get; set; }
        public List<TestCaseSteps> OldTestStepComplete { get; set; }
        public List<string> ReferenceTestCaseIds { get; set; }
        public string VariableContracts { get; set; }
        public string SuiteId { get; set; }
        public bool EnableRecording { get; set; } = false;
    }
}
