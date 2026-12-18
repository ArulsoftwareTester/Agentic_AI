using Microsoft.AspNetCore.Mvc;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.APIInput.MetaData;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    [Route("[controller]/[action]")]
    [ApiController]
    public class MetaDataController
    {
        MetaDataBLL metaDataBLL = new MetaDataBLL();

        ///<summary>
        /// 根据id获取MetaData详情
        ///</summary>
        [HttpGet]
        public async Task<TData<MetaDataEntity>> Get(long id)
        {
            var result = await metaDataBLL.GetEntity(id);
            return result;
        }
        ///<summary>
        /// 添加或修改MetaData内容
        ///</summary>
        [HttpPost]
        public async Task<TData<string>> CreateOrUpdate(MetaDataCreateOrUpdateInput entity)
        {
            if (!string.IsNullOrEmpty(entity.Id))
            {
                var exist = await metaDataBLL.GetEntity(entity.Id.ParseToLong());
                if (exist != null && exist.Data != null)
                {
                    exist.Data.SuiteEntityId = entity.SuiteEntityId.ParseToLong();
                    exist.Data.Name = entity.Name;
                    exist.Data.Value = entity.Value;
                    return await metaDataBLL.SaveForm(exist.Data);
                }
            }
            var result = await metaDataBLL.SaveForm(new MetaDataEntity
            {
                SuiteEntityId = entity.SuiteEntityId.ParseToLong(),
                Name = entity.Name,
                Value = entity.Value
            });
            return result;
        }
        ///<summary>
        ///删除MetaData内容
        ///</summary>
        [HttpPost]
        public async Task<TData> Delete(string metaDataId)
        {
            var exist = await metaDataBLL.GetEntity(metaDataId.ParseToLong());
            if (exist != null && exist.Data != null)
            {
                var result = await metaDataBLL.DeleteForm(metaDataId);
                return result;
            }
            else
            {
                return new TData { Tag = 0, Message = "metaDataId 无效" };
            }
        }
    }
}
