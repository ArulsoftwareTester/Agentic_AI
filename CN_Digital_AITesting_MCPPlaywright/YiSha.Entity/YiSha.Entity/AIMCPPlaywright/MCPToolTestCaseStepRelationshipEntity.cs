using System.ComponentModel.DataAnnotations.Schema;

namespace YiSha.Entity.AIMCPPlaywright
{
    [Table("MCPToolTestCaseStepRelationshipEntity")]
    public class MCPToolTestCaseStepRelationshipEntity : BaseExtensionEntity
    {
        public long MCPToolId { get; set; }
        public long TestCaseId { get; set; }
        public long EnvironmentId { get; set; }
        public long TestCaseStepId { get; set; }
        public string Parameter { get; set; }
        public string Version { get; set; }
        public string MCPCallName { get; set; }
    }
}
