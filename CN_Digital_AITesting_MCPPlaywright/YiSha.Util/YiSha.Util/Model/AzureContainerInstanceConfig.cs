namespace YiSha.Util.Model
{
    public class CloudServiceContainerConfig
    {
        /// <summary>
        /// CloudName
        /// </summary>
        public string CloudName { get; set; }
        /// <summary>
        /// AuthorityHost
        /// </summary>
        public string AuthorityHost { get; set; }
        /// <summary>
        /// ArmEnvironment
        /// </summary>
        public string ArmEnvironment { get; set; }
        /// <summary>
        /// TenantId
        /// </summary>
        public string TenantId { get; set; }
        /// <summary>
        /// ClientId
        /// </summary>
        public string ClientId { get; set; }
        /// <summary>
        /// ClientSecret
        /// </summary>
        public string ClientSecret { get; set; }
        /// <summary>
        /// SubscriptionId
        /// </summary>
        public string SubscriptionId { get; set; }
        /// <summary>
        /// ResourceGroupName
        /// </summary>
        public string ResourceGroupName { get; set; }
        /// <summary>
        /// ContainerImage
        /// </summary>
        public string ContainerImage { get; set; }
        /// <summary>
        /// ContainerImageRegistryServer
        /// </summary>
        public string ContainerImageRegistryServer { get; set; }
        /// <summary>
        /// ContainerImageUsername
        /// </summary>
        public string ContainerImageUsername { get; set; }
        /// <summary>
        /// ContainerImagePassword
        /// </summary>
        public string ContainerImagePassword { get; set; }
        /// <summary>
        /// AzureLocation
        /// </summary>
        public string AzureLocation { get; set; }
        /// <summary>
        /// ApiVersion
        /// </summary>
        public string ApiVersion { get; set; }
        public double CPU { get; set; }
        public double MemoryInGB { get; set; }
    }
}
