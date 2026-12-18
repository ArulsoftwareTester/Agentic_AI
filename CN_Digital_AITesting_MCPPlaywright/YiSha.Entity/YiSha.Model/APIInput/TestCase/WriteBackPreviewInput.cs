using System.ComponentModel.DataAnnotations;

namespace YiSha.Model.APIInput.TestCase
{
    public class WriteBackPreviewInput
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
    }
}
