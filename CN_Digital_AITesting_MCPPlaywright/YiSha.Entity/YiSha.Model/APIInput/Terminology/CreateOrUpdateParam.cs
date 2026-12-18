using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.Model.APIInput.Terminology
{
    public class CreateOrUpdateParam
    {
        public string ProjectId { get; set; }
        public string Id { get; set; }
        public MCPToolEnum MCPTool { get; set; }
        public string Explaination { get; set; }
        public string Word { get; set; }
    }
}
