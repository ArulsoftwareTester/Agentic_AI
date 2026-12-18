using Microsoft.AspNetCore.Mvc;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// 获取上传文件的接口
    /// </summary>
    [Route("[controller]/[action]")]
    [ApiController]
    public class UploadFileController : ControllerBase
    {
        FileUploadBLL fileUploadBLL = new FileUploadBLL();

        /// <summary>
        /// 根据ProjectId查询文件列表
        /// </summary>
        /// <param name="projectId">项目ID</param>
        /// <returns>文件列表</returns>
        [HttpGet]
        public async Task<TData<List<FileUploadResult>>> GetFilesByProjectId(long projectId)
        {
            TData<List<FileUploadResult>> result = new TData<List<FileUploadResult>>();
            try
            {
                // 构建查询参数
                var param = new FileUploadListParam
                {
                    ProjectId = projectId
                };

                // 查询文件列表
                var fileList = await fileUploadBLL.GetList(param);
                if (fileList.Data != null && fileList.Data.Count > 0)
                {
                    // 转换为返回模型
                    List<FileUploadResult> fileResults = new List<FileUploadResult>();
                    foreach (var file in fileList.Data)
                    {
                        // 确定文件类型
                        string fileType = string.Empty;
                        if (file.FilePath != null)
                        {
                            if (file.FilePath.EndsWith(".xlsx", System.StringComparison.OrdinalIgnoreCase))
                            {
                                fileType = "Excel";
                            }
                            else if (file.FilePath.EndsWith(".docx", System.StringComparison.OrdinalIgnoreCase))
                            {
                                fileType = "Word";
                            }
                            else
                            {
                                fileType = "Other";
                            }
                        }

                        fileResults.Add(new FileUploadResult
                        {
                            FileName = file.OriginalFileName,
                            FilePath = file.FilePath,
                            FileType = fileType,
                            CreateTime = file.BaseCreateTime ?? System.DateTime.Now
                        });
                    }

                    result.Data = fileResults;
                    result.Total = fileResults.Count;
                    result.Tag = 1;
                    result.Message = "获取文件列表成功";
                }
                else
                {
                    result.Data = new List<FileUploadResult>();
                    result.Total = 0;
                    result.Tag = 1;
                    result.Message = "没有找到文件";
                }
            }
            catch (System.Exception ex)
            {
                result.Tag = 0;
                result.Message = $"获取文件列表失败：{ex.Message}";
                result.Data = new List<FileUploadResult>();
            }
            return result;
        }
    }
}
