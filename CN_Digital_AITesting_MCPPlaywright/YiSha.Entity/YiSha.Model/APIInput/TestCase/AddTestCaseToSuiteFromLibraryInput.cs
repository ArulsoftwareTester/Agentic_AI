using System.Collections.Generic;

namespace YiSha.Model.APIInput.TestCase
{
    public class AddTestCaseToSuiteFromLibraryInput
    {
        public List<string> TestCaseIds { get; set; }
        public List<string> TargetSuiteId { get; set; }
        /// <summary>
        /// Role to set on each test case when adding to suite.
        /// If empty/null, test case RoleId is not modified.
        /// </summary>
        public string RoleId { get; set; }
    }
}
