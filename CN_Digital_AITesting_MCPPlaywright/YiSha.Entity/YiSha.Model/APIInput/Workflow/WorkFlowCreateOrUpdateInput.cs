namespace YiSha.Model.APIInput.Workflow
{
    public class WorkFlowCreateOrUpdateInput
    {
        public string WorkFlowId{ get; set; }
        public string Name { get; set; }
        public string Description { get; set; }
        public string BaseUrl { get; set; }
        public string ApiKey { get; set; }
    }
}
