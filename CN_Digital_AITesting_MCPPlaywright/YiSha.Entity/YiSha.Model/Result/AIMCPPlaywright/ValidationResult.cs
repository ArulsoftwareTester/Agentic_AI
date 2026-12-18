namespace YiSha.Model.Result.AIMCPPlaywright
{
    /// <summary>
    /// 验证结果
    /// </summary>
    public class ValidationResult
    {
        /// <summary>
        /// 是否成功
        /// </summary>
        public bool IsSuccess { get; set; }
        
        /// <summary>
        /// 消息
        /// </summary>
        public string Message { get; set; }
        
        /// <summary>
        /// 成功
        /// </summary>
        public static ValidationResult Success()
        {
            return new ValidationResult { IsSuccess = true };
        }
        
        /// <summary>
        /// 失败
        /// </summary>
        public static ValidationResult Failure(string message)
        {
            return new ValidationResult { IsSuccess = false, Message = message };
        }
    }
}
