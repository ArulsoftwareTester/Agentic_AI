using System.ComponentModel.DataAnnotations;

namespace YiSha.Model.APIInput.TestCase
{
    public class WriteBackStandardStepsInput
    {
        /// <summary>
        /// Test case ID
        /// </summary>
        [Required]
        public string TestCaseId { get; set; }

        /// <summary>
        /// Suite ID (for variable context)
        /// </summary>
        public string SuiteId { get; set; }

        /// <summary>
        /// Target steps: runtime final steps (Base64-encoded JSON of TestStepEntity)
        /// </summary>
        public string TargetSteps { get; set; }

        /// <summary>
        /// Target test case detail: generated from target steps (plain text)
        /// </summary>
        public string TargetTestCaseDetail { get; set; }

        /// <summary>
        /// Target expected result: generated from target steps
        /// </summary>
        public string TargetExpectedResult { get; set; }
    }
}
