using System;

namespace YiSha.Model.Result.AIMCPPlaywright.Library
{
    public class LibraryTestCaseSummaryEntity
    {
        public long LibraryId { get; set; }
        public int Count { get; set; }
        public int Pass { get; set; }
        public int Fail { get; set; }
        public int Running { get; set; }
        public int NoStartCount { get; set; }
        public int NoRunCount { get; set; }
        public int CancelledCount { get; set; }
    }

    public class TestCaseLibraryRefModel
    {
        public long? Id { get; set; }
        public long? LibraryId { get; set; }
    }

    public class TestCaseRunHistoryLiteModel
    {
        public long TestCaseId { get; set; }
        public int? RunResult { get; set; }
        public int? RunStatus { get; set; }
    }
}