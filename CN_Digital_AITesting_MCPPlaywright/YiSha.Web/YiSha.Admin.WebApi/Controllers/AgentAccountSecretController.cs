using System.Collections.Generic;
using System.Threading.Tasks;
using Microsoft.AspNetCore.Mvc;
using YiSha.Util.Model;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;

namespace YiSha.Admin.Web.Areas.AIMCPPlaywright.Controllers
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2025-11-11 15:10
    /// 描 述：平台账号信息控制器类
    /// </summary>
    [Route("[controller]/[action]")]
    [ApiController]
    public class AgentAccountSecretController : ControllerBase
    {
        private AgentAccountSecretBLL agentAccountSecretBLL = new AgentAccountSecretBLL();

        #region 获取数据
        /// <summary>
        /// 查询账号信息
        /// </summary>
        /// <param name="param"></param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<List<AgentAccountSecretEntity>>> GetListJson([FromQuery]AgentAccountSecretListParam param)
        {
            TData<List<AgentAccountSecretEntity>> obj = await agentAccountSecretBLL.GetList(param);
            return obj;
        }
        /// <summary>
        /// 分页查询账号信息
        /// </summary>
        /// <param name="param"></param>
        /// <param name="pagination"></param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<List<AgentAccountSecretEntity>>> GetPageListJson([FromQuery] AgentAccountSecretListParam param, [FromQuery] Pagination pagination)
        {
            TData<List<AgentAccountSecretEntity>> obj = await agentAccountSecretBLL.GetPageList(param, pagination);
            return obj;
        }
        /// <summary>
        /// 查询单个账号信息
        /// </summary>
        /// <param name="id"></param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<AgentAccountSecretEntity>> GetFormJson([FromQuery] long id)
        {
            TData<AgentAccountSecretEntity> obj = await agentAccountSecretBLL.GetEntity(id);
            return obj;
        }
        #endregion

        #region 提交数据
        /// <summary>
        /// 增加或更新账号信息
        /// </summary>
        /// <param name="entity"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> SaveFormJson([FromBody] AgentAccountSecretEntity entity)
        {
            TData<string> obj = await agentAccountSecretBLL.SaveForm(entity);
            return obj;
        }
        /// <summary>
        /// 删除账号信息
        /// </summary>
        /// <param name="ids"></param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData> DeleteFormJson(string ids)
        {
            TData obj = await agentAccountSecretBLL.DeleteForm(ids);
            return obj;
        }
        #endregion
    }
}
