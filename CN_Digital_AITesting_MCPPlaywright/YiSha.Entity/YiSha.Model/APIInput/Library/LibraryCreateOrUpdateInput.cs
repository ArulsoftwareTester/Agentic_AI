namespace YiSha.Model.APIInput.Library

{
    public class LibraryCreateOrUpdateInput
    {
        /// <summary>
        /// Id
        /// </summary>
    
        public string Id { get; set; }
        /// <summary>
        /// Project Id
        /// </summary>
        public string ProjectId { get; set; }
        /// <summary>
        /// 名称
        /// </summary>
        public string Name { get; set; }
        /// <summary>
        /// 描述
        /// </summary>
        public string Description { get; set; }
    }
}
