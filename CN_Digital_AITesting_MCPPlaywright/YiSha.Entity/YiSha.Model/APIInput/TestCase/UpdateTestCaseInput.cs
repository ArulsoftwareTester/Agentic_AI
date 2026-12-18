namespace YiSha.Model.APIInput.TestCase
{
    public class UpdateTestCaseInput
    {
        public string Id { get; set; }
        public string ExpectedResult { get; set; }
        public string ActualResult { get; set; }
        public string TestId { get; set; }
        public string TestName { get; set; }
        public string TestCaseDetail { get; set; }
        public string Module { get; set; }
        public int Priority { get; set; }
        public string Status { get; set; }
    }
}
