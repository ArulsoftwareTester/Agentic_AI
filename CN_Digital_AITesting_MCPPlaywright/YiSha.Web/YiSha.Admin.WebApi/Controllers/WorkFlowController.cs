using Microsoft.AspNetCore.Mvc;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.APIInput.Suite;
using YiSha.Model.APIInput.Workflow;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// 
    /// </summary>
    [Route("[controller]/[action]")]
    [ApiController]
    public class WorkFlowController : ControllerBase
    {
        AIWorkFlowBLL aIWorkFlowBLL = new AIWorkFlowBLL();
        /// <summary>
        /// 查询workflow
        /// </summary>
        /// <param name="id"></param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<AIWorkFlowEntity>> Get(long id)
        {
            var result = await aIWorkFlowBLL.GetEntity(id);
            return result;
        }
        /// <summary>
        /// 
        /// </summary>
        /// <param name="entity"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> CreateOrUpdate(WorkFlowCreateOrUpdateInput entity)
        {
            if (!string.IsNullOrEmpty(entity.WorkFlowId))
            {
                var exist = await aIWorkFlowBLL.GetEntity(entity.WorkFlowId.ParseToLong());
                if (exist != null && exist.Data != null)
                {
                    exist.Data.Name = entity.Name;
                    exist.Data.Description = entity.Description;
                    exist.Data.BaseUrl = entity.BaseUrl;
                    exist.Data.ApiKey = entity.ApiKey;
                    return await aIWorkFlowBLL.SaveForm(exist.Data);
                }
                else
                {
                    return new TData<string> { Tag=0,Message="Id 无效"};
                }
            }
            var result = await aIWorkFlowBLL.SaveForm(new AIWorkFlowEntity
            {
                Name = entity.Name,
                Description = entity.Description,
                BaseUrl = entity.BaseUrl,
                ApiKey = entity.ApiKey
            });
            return result;
        }
    }
}
