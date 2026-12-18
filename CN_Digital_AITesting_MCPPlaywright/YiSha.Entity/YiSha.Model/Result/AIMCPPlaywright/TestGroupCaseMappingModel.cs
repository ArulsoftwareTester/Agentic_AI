using System;

namespace YiSha.Model.Result.AIMCPPlaywright
{
    public class TestGroupCaseMappingModel
    {
        public string Id { get; set; }
        public string TestGroupId { get; set; }
        public string TestcaseId { get; set; }
        public int SortOrder { get; set; }
        public string Status { get; set; }
        public string CreatorId { get; set; }
        public string CreatorTime { get; set; }
        public string ModifyId { get; set; }
        public string ModifyTime { get; set; }
    }
}
