using System.ComponentModel.DataAnnotations;

namespace YiSha.Model.APIInput.DebugInfo
{
    public class ClearSuiteDebugInfoInput
    {
        [Required]
        public long SuiteId { get; set; }
    }
}