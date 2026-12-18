using System;

namespace YiSha.Model.Result.AIMCPPlaywright
{
    /// <summary>
    /// 文件上传结果模型
    /// </summary>
    public class FileUploadResult
    {
        /// <summary>
        /// 文件名
        /// </summary>
        public string FileName { get; set; }
        
        /// <summary>
        /// 文件地址
        /// </summary>
        public string FilePath { get; set; }
        
        /// <summary>
        /// 文件类型
        /// </summary>
        public string FileType { get; set; }
        
        /// <summary>
        /// 创建时间
        /// </summary>
        public DateTime CreateTime { get; set; }
    }
}
