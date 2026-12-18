namespace YiSha.Model.APIInput.Suite
{
    public class TestCaseEntityModel
    {
        /// <summary>
        /// 主键id
        /// </summary>
        public string Id { get; set; }
        /// <summary>
        /// SuiteId
        /// </summary>
        public string SuiteId { get; set; }
        public string TestCaseId { get; set; }
        /// <summary>
        ///  Test Case Name
        /// </summary>
        public string TestCaseName { get; set; }
        /// <summary>
        /// Module
        /// </summary>
        public string Module { get; set; }
        /// <summary>
        /// Priority
        /// </summary>
        public int Priority { get; set; }
        public string Status { get; set; }
        public string ExpectedResult { get; set; }
        public string ActualResult { get; set; }
        public string TestCaseDetail { get; set; }
        public string BatchDetailId { get; set; }
    }
}
