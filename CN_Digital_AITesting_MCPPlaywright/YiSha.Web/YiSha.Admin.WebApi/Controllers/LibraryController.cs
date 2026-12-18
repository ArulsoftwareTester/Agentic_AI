using Microsoft.AspNetCore.Mvc;
using NPOI.SS.Formula.Functions;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.APIInput.Library;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.Library;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// 
    /// </summary>
    [Route("[controller]/[action]")]
    [ApiController]
    public class LibraryController : ControllerBase
    {
        LibraryBLL libraryBLL = new LibraryBLL();
        TestCaseBLL testCaseBLL = new TestCaseBLL();

        /// <summary>
        /// (首页)分页获取Library List
        /// </summary>
        /// <param name="input"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<List<LibraryListModel>>> GetList(LibraryListParam input)
        {
            var result = new List<LibraryListModel>();
            var libraryResult = await libraryBLL.GetPageList(input, input);

            if (libraryResult?.Data?.Any() != true)
                return new TData<List<LibraryListModel>> { Tag = 1, Data = result, Total = 0 };

            // 预查询项目总用例数（仅一次）
            int? projectTotalCount = null;
            var hasAllTestCaseLib = libraryResult.Data.Any(item => item.Name.Contains("ALL Test Case"));
            if (hasAllTestCaseLib && !string.IsNullOrEmpty(input.ProjectId) && input.ProjectId != "0")
            {
                var totalCount = await testCaseBLL.GetProjectTestCaseCount(input.ProjectId.ParseToLong());
                projectTotalCount = totalCount;
            }

            var libraryIds = libraryResult.Data.Select(item => item.Id.Value).ToList();
            Dictionary<long, LibraryTestCaseSummaryEntity> summaryMap;
            if (input.Summeryinfo == true)
            {
                var batchSummaries = await testCaseBLL.GetLibraryTestCaseSummaryDataBatch(libraryIds);
                summaryMap = batchSummaries.ToDictionary(s => s.LibraryId);
            }
            else
            {
                summaryMap = new Dictionary<long, LibraryTestCaseSummaryEntity>();
            }

            foreach (var item in libraryResult.Data)
            {
                var model = new LibraryListModel
                {
                    Id = item.Id.Value.ToString(),
                    Name = item.Name,
                    Description = item.Description,
                    ProjectId = item.ProjectId.ToString(),
                    AccountId = item.AccountId.ToString(),
                    Pending = 0,
                    BaseCreateTime = item.BaseCreateTime,
                    Pass = 0,
                    Fail = 0,
                    Count = 0,
                    Running = 0
                };

                if (input.Summeryinfo == true && summaryMap.TryGetValue(item.Id.Value, out var summary))
                {
                    model.Pass = summary.Pass;
                    model.Fail = summary.Fail;
                    model.Count = summary.Count;
                    model.Running = summary.Running;
                }

                if (item.Name.Contains("ALL Test Case"))
                    model.Count = projectTotalCount ?? 0;

                result.Add(model);
            }

            return new TData<List<LibraryListModel>>
            {
                Tag = 1,
                Data = result,
                Total = libraryResult.Total // 使用原始分页总条数
            };
        }

        /// <summary>
        /// （Library页面）创建或更新Library
        /// </summary>
        /// <param name="entity"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> CreateOrUpdate(LibraryCreateOrUpdateInput entity)
        {
            if (string.IsNullOrEmpty(entity.ProjectId))
            {
                return new TData<string> { Tag = 0, Message = "ProjectId不能为空" };
            }

            long? excludeId = string.IsNullOrEmpty(entity.Id) ? null : entity.Id.ParseToLong();
            bool exists = await libraryBLL.ExistByName(entity.ProjectId.ParseToLong(), entity.Name, excludeId);
            if (exists)
            {
                return new TData<string> { Tag = 0, Message = "该ProjectId下已存在相同名称的Library" };
            }

            if (!string.IsNullOrEmpty(entity.Id))
            {
                var exist = await libraryBLL.GetEntity(entity.Id.ParseToLong());
                if (exist != null && exist.Data != null)
                {
                    exist.Data.Name = entity.Name;
                    exist.Data.Description = entity.Description;
                    return await libraryBLL.SaveForm(exist.Data);
                }
            }
            var result = await libraryBLL.SaveForm(new LibraryEntity { ProjectId = entity.ProjectId.ParseToLong(), Name = entity.Name, Description = entity.Description });
            return result;
        }
        /// <summary>
        /// （Library页面）删除 Library
        /// </summary>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData> DeleteLibrary(string ids)
        {
            var exist = await libraryBLL.GetEntity(ids.ParseToLong());
            if (exist != null && exist.Data != null)
            {
                var result = await libraryBLL.DeleteForm(ids);
                return result;
            }
            else
            {
                return new TData { Tag = 0, Message = "ids 无效" };
            }
        }
    }
}
