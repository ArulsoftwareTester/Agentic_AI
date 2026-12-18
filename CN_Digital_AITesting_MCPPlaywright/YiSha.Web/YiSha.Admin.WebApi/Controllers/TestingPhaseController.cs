using Microsoft.AspNetCore.Mvc;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    [Route("[controller]/[action]")]
    [ApiController]
    ///<summary>
    ///TestingPhase
    ///</summary>
    public class TestingPhaseController : ControllerBase
    {
        private TestingPhaseBLL testingPhaseBLL = new TestingPhaseBLL();

        /// <summary>
        /// 获取测试阶段列表
        /// </summary>
        /// <param name="param">查询参数</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<List<TestingPhaseEntity>>> GetList(TestingPhaseListParam param)
        {
            TData<List<TestingPhaseEntity>> result = await testingPhaseBLL.GetList(param);
            return result;
        }

        /// <summary>
        /// 获取测试阶段分页列表
        /// </summary>
        /// <param name="param">查询参数</param>
        /// <param name="pagination">分页参数</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<List<TestingPhaseEntity>>> GetPageList([FromBody] TestingPhaseListParam param, [FromQuery] Pagination pagination)
        {
            TData<List<TestingPhaseEntity>> result = await testingPhaseBLL.GetPageList(param, pagination);
            return result;
        }

        /// <summary>
        /// 获取测试阶段详情
        /// </summary>
        /// <param name="id">主键ID</param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<TestingPhaseEntity>> GetEntity(long id)
        {
            TData<TestingPhaseEntity> result = await testingPhaseBLL.GetEntity(id);
            return result;
        }

        /// <summary>
        /// 保存测试阶段（新增/修改）
        /// </summary>
        /// <param name="entity">测试阶段实体</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> SaveForm([FromBody] TestingPhaseEntity entity)
        {
            TData<string> result = new TData<string>();
            try
            {
                // 参数验证
                if (entity == null)
                {
                    result.Tag = 0;
                    result.Message = "参数不能为空";
                    return result;
                }

                if (string.IsNullOrEmpty(entity.TestingPhaseName))
                {
                    result.Tag = 0;
                    result.Message = "测试阶段名称不能为空";
                    return result;
                }

                if (entity.ProjectId <= 0)
                {
                    result.Tag = 0;
                    result.Message = "项目ID不能为空";
                    return result;
                }

                // 检查TestingPhaseName是否重复
                if (entity.Id.HasValue && entity.Id.Value > 0)
                {
                    // 更新操作：检查是否有其他相同名称的测试阶段
                    var allPhases = await testingPhaseBLL.GetList(new TestingPhaseListParam());
                    if (allPhases.Data != null && allPhases.Data.Any(p => p.TestingPhaseName == entity.TestingPhaseName && p.Id != entity.Id))
                    {
                        result.Tag = 0;
                        result.Message = "测试阶段名称已存在";
                        return result;
                    }
                }
                else
                {
                    // 新增操作：检查是否有任何相同名称的测试阶段
                    var allPhases = await testingPhaseBLL.GetList(new TestingPhaseListParam());
                    if (allPhases.Data != null && allPhases.Data.Any(p => p.TestingPhaseName == entity.TestingPhaseName))
                    {
                        result.Tag = 0;
                        result.Message = "测试阶段名称已存在";
                        return result;
                    }
                }

                // 调用BLL层保存数据
                result = await testingPhaseBLL.SaveForm(entity);
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "保存失败：" + ex.Message;
                LogHelper.Error(ex);
            }
            return result;
        }

        /// <summary>
        /// 删除测试阶段
        /// </summary>
        /// <param name="ids">主键ID集合，多个用逗号分隔</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData> DeleteForm([FromBody] string ids)
        {
            TData result = await testingPhaseBLL.DeleteForm(ids);
            return result;
        }
    }
}
