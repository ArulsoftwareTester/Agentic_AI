using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Mvc;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.BreakingChange;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// BreakingChange控制器
    /// </summary>
    [Route("[controller]/[action]")]
    [ApiController]
    public class BreakingChangeController : ControllerBase
    {
        private readonly BreakingChangeBLL breakingChangeBLL = new BreakingChangeBLL();
        private readonly BreakingChangeImportHistoryBLL breakingChangeImportHistoryBLL = new BreakingChangeImportHistoryBLL();

        /// <summary>
        /// 查询所有版本号
        /// </summary>
        [HttpGet]
        public Task<TData<List<VersionListResult>>> GetVersionList(string ProjectId)
        {
            var result = breakingChangeBLL.GetVersionList(ProjectId);
            return result;
        }
        /// <summary>
        /// 查询所有历史版本号版本号
        /// </summary>
        [HttpGet]
        public Task<TData<List<VersionListResult>>> GetHistoryVersionList(string ProjectId)
        {
            var result = breakingChangeBLL.GetHistoryVersionList(ProjectId);
            return result;
        }
        /// <summary>
        /// 下载模板BreakingchangesTemplate
        /// </summary>
        [HttpGet]
        public TData<FileContentResult> DownLoadTemplate()
        {
            var result = FileHelper.DownloadFile("StaticFile/BreakingchangesTemplate.xlsx", 0);
            return result;
        }

        /// <summary>
        /// 上传BreakingChange
        /// </summary>
        /// <param name="file">Excel文件</param>
        /// <param name="releaseVersion">版本号</param>
        [HttpPost]
        public async Task<TData<object>> UploadBreakingChange(IFormFile file, [FromForm] string releaseVersion, [FromForm] string projectId)
        {
            TData<object> obj = new TData<object>();
            obj = await breakingChangeBLL.UploadBreakingChange(file, releaseVersion, projectId);
            return obj;
        }

        #region 获取数据
        /// <summary>
        /// 查询BreakingChange统计结果
        /// </summary>
        /// <param name="batchId">批次id</param>
        /// <param name="releaseVersion">版本号</param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<BreakingChangeStatisticsResult>> GetBreakingChangeStatistics([FromQuery] string batchId, [FromQuery] string releaseVersion)
        {
            TData<BreakingChangeStatisticsResult> obj = await breakingChangeBLL.GetBreakingChangeStatistics(batchId, releaseVersion);
            return obj;
        }
        #endregion

        /// <summary>
        /// 删除BreakingChange
        /// </summary>
        /// <param name="BatchId">BatchId</param>
        ///  <param name="Type">Type</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData> DeleteFormModuleAndVersion([FromQuery] string BatchId, [FromQuery] string Type)
        {
            TData obj = await breakingChangeBLL.DeleteFormModuleAndVersion(BatchId, Type);
            return obj;
        }

        /// <summary>
        /// Roll Back操作：根据releaseVersion和batchId从历史表查询数据并替换到当前表
        /// </summary>
        /// <param name="releaseVersion">版本号</param>
        /// <param name="batchId">批次ID</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<IActionResult> RollBack(string releaseVersion, string batchId)
        {
            TData<object> obj = await breakingChangeBLL.RollBack(releaseVersion, batchId);
            return new JsonResult(obj);
        }

        /// <summary>
        /// 获取历史版本数据
        /// </summary>
        [HttpGet]
        public async Task<TData<object>> GetHistoryList([FromQuery] string module, [FromQuery] string releaseVersion)
        {
            // 参数验证
            if (string.IsNullOrEmpty(releaseVersion))
            {
                return new TData<object>() { Tag = 0, Message = "模块和版本号不能为空" };
            }

            try
            {
                // 使用breakingChangeBLL获取BatchId数据
                TData<List<BreakingChangeImportHistoryEntity>> obj = await breakingChangeImportHistoryBLL.GetList(
                    new BreakingChangeImportHistoryListParam() { Module = module, ReleaseVersion = releaseVersion });

                if (obj.Tag == 0 || obj.Data == null || !obj.Data.Any())
                {
                    return new TData<object>() { Tag = 0, Message = "无数据" };
                }

                // 获取第一个BatchId
                var firstItem = obj.Data.First();
                if (firstItem == null || firstItem.BatchId == null)
                {
                    return new TData<object>() { Tag = 0, Message = "未找到有效的批次ID" };
                }

                // 使用BatchId查询详细数据
                TData<List<BreakingChangeImportHistoryEntity>> listResult = await breakingChangeImportHistoryBLL.GetList(
                    new BreakingChangeImportHistoryListParam() { batchId = firstItem.BatchId.Value });

                // 初始化结果对象
                TData<object> result = new TData<object>
                {
                    Tag = listResult.Tag,
                    Message = listResult.Message,
                    Data = new { breakingChangesList = new List<object>(), newFeaturesList = new List<object>() }
                };

                // 如果有数据，进行分类处理
                if (listResult.Data != null && listResult.Data.Any())
                {
                    // 使用LINQ进行数据转换和分类
                    var processedData = listResult.Data.Select(item => new
                    {
                        item.Id,
                        item.ChangeName,
                        item.ChangeDescription,
                        item.ChangeStatus,
                        item.ReleaseVersion,
                        item.ChangeID,
                        item.Module,
                        item.ChangeType,
                        item.ChangeTitle,
                        item.CompareStatus,
                        BatchId = item.BatchId?.ToString()
                    });

                    // 分类数据
                    result.Data = new
                    {
                        breakingChangesList = processedData.Where(item => !string.IsNullOrWhiteSpace(item.Module)).ToList(),
                        newFeaturesList = processedData.Where(item => string.IsNullOrWhiteSpace(item.Module)).ToList()
                    };
                }

                return result;
            }
            catch (Exception ex)
            {
                LogHelper.Error(ex);
                return new TData<object>() { Tag = 0, Message = $"获取历史版本数据失败: {ex.Message}" };
            }
        }
        /// <summary>
        /// 下载历史版本数据（Excel格式）
        /// </summary>
        /// <param name="releaseVersion">版本号</param>
        /// <param name="batchId">批次id</param>
        /// <returns>Excel文件</returns>
        [HttpGet]
        public async Task<IActionResult> DownloadHistoryData([FromQuery] string releaseVersion, [FromQuery] string batchId)
        {
            try
            {
                // 验证参数
                if (string.IsNullOrEmpty(releaseVersion))
                {
                    return BadRequest("请提供版本号");
                }

                // 调用业务层生成Excel文件
                var result = await breakingChangeBLL.DownloadHistoryData(releaseVersion, batchId);

                if (result.Tag == 0 || result.Data == null || result.Data.Length == 0)
                {
                    return NotFound(result.Message ?? "未找到数据");
                }

                // 返回Excel文件
                string fileName = $"BreakingChange_History_{releaseVersion}_{batchId}.xlsx";
                return File(result.Data,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    fileName);
            }
            catch (Exception ex)
            {
                LogHelper.Error("下载历史版本数据失败：" + ex.Message);
                return StatusCode(500, "下载文件时发生错误");
            }
        }

        /// <summary>
        /// 确认导入BreakingChange数据
        /// </summary>
        /// <param name="param">数据集合</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<object>> ConfirmImportBreakingChange([FromBody] BreakingChangeConfirmParam param)
        {
            TData<object> obj = new TData<object>();
            obj = await breakingChangeBLL.ConfirmImportBreakingChange(param.BreakingChangesList, param.NewFeaturesList, param.ReleaseVersion);
            return obj;
        }
    }
}