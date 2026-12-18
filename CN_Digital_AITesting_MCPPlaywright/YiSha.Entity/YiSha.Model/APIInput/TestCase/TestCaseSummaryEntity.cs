namespace YiSha.Model.APIInput.TestCase
{
    public class TestCaseSummaryEntity
    {
        public int? Count { get; set; }
        public int? Pass { get; set; }
        public int? Fail { get; set; }   
        public int? Running { get; set; }
        public int? NoStartCount { get; set; }
        public int? NoRunCount { get; set; }
        public int? CancelledCount { get; set; }
    }
}
