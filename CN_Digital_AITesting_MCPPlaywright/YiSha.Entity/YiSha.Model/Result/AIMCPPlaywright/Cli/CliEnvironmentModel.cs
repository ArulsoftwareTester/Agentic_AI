namespace YiSha.Model.Result.AIMCPPlaywright.Cli
{
    public class CliEnvironmentModel
    {
        public long Id { get; set; }
        public string EnvironmentName { get; set; }
        public bool? IsDefault { get; set; }
        public string TargetServerURL { get; set; }
    }
}
