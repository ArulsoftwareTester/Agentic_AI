namespace YiSha.Model.APIInput.Intent
{
    public class IntentCreateOrUpdateInput
    {
        public long? Id { get; set; }
        public long TestcaseId { get; set; }
        public string IntentName { get; set; }
        public string Role { get; set; }
        public string TestStep { get; set; }
    }
}
