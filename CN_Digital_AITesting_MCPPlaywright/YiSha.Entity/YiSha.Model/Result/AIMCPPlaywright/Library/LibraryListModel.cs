
using System;

namespace YiSha.Model.Result.AIMCPPlaywright.Library
{
    public class LibraryListModel
    {
        public string Id { get; set; }
        public string ProjectId { get; set; }

        public string AccountId { get; set; }

        public string Name { get; set; }

        public string Description { get; set; }
        public int Count { get; set; }
        public int Pass { get; set; }
        public int Fail { get; set; }
        public int Pending { get; set; }
        public int Running { get; set; }
        public DateTime? BaseCreateTime { get; set; }
    }
}
