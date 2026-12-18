using Microsoft.AspNetCore.Mvc;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// 创 建：admin
    /// 日 期：2022-04-01
    /// 描 述：页面爬虫信息表
    /// </summary>
    [Route("[controller]/[action]")]
    [ApiController]
    public class PageCrawlingInformationController : ControllerBase
    {
        PageCrawlingInformationBLL pageBLL = new PageCrawlingInformationBLL();

        /// <summary>
        /// 获取页面爬虫信息列表
        /// </summary>
        /// <param name="param">查询参数</param>
        [HttpPost]
        public async Task<TData<List<PageCrawlingInformationEntity>>> GetPageList(PageCrawlingInformationListParam param)
        {
            return await pageBLL.GetPageList(param, (Pagination)param);
        }

        /// <summary>
        /// 获取页面爬虫信息详情
        /// </summary>
        /// <param name="id">主键ID</param>
        [HttpGet]
        public async Task<TData<PageCrawlingInformationEntity>> GetInfo(long id)
        {
            return await pageBLL.GetEntity(id);
        }

        /// <summary>
        /// 保存页面爬虫信息
        /// </summary>
        /// <param name="entity">实体对象</param>
        [HttpPost]
        public async Task<TData<string>> SaveForm(PageCrawlingInformationEntity entity)
        {
            return await pageBLL.SaveForm(entity);
        }

        /// <summary>
        /// 批量保存页面爬虫信息
        /// </summary>
        /// <param name="entities">实体对象列表</param>
        [HttpPost]
        public async Task<TData<string>> SaveFormBatch([FromBody] List<PageCrawlingInformationEntity> entities)
        {
            var result = new TData<string>();
            foreach (var entity in entities)
            {
                await pageBLL.SaveForm(entity);
            }
            result.Tag = 1;
            result.Message = "保存成功";
            return result;
        }

        /// <summary>
        /// 删除页面爬虫信息
        /// </summary>
        /// <param name="ids">主键ID列表，用逗号分隔</param>
        [HttpPost]
        public async Task<TData> Delete(string ids)
        {
            return await pageBLL.DeleteForm(ids);
        }

        /// <summary>
        /// 删除所有页面爬虫信息
        /// </summary>
        [HttpPost]
        public async Task<TData> DeleteAll()
        {
            return await pageBLL.DeleteAll();
        }

        /// <summary>
        /// 根据PageUrl查询数据库是否存在数据
        /// </summary>
        /// <param name="pageUrl">页面URL</param>
        /// <returns>存在返回true，否则返回false</returns>
        [HttpGet]
        public async Task<TData<bool>> ExistsByPageUrl(string pageUrl, string RoleId)
        {
            return await pageBLL.ExistsByPageUrl(pageUrl, RoleId);
        }
    }

}
