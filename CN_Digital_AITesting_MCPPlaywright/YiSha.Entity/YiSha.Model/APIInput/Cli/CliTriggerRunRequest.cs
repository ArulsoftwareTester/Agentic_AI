using System.ComponentModel.DataAnnotations;

namespace YiSha.Model.APIInput.Cli
{
    public class CliTriggerRunRequest
    {
        public long ProjectId { get; set; }
        public long EnvironmentId { get; set; }
        public string Modules { get; set; }
        public long? SuiteId { get; set; }
        public string TestCaseIds { get; set; }
        [MaxLength(500)]
        public string CallbackUrl { get; set; }
        
        public CiRunContext CiContext { get; set; }
        
        /// <summary>
        /// 触发类型：manual（手动触发）, ci（CI自动触发）
        /// </summary>
        public string TriggerType { get; set; }
    }
    
    public class CiRunContext
    {
        public string CommitSha { get; set; }
        public string Branch { get; set; }
        public string BuildNumber { get; set; }
        public string PipelineName { get; set; }
        public string Platform { get; set; }
    }
}
