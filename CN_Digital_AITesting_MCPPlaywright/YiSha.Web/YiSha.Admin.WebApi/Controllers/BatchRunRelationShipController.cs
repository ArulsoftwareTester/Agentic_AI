using Microsoft.AspNetCore.Mvc;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    [Route("[controller]/[action]")]
    [ApiController]
    ///<summary>
    /// 创 建：admin
    /// 日 期：2021-03-09 15:07
    /// 描 述：控制器类
    /// </summary>
    public class BatchRunRelationShipController : ControllerBase
    {
        private BatchRunRelationShipBLL batchRunRelationShipBLL = new BatchRunRelationShipBLL();

        /// <summary>
        /// 获取批量运行关系列表
        /// </summary>
        /// <param name="param">查询参数</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<List<BatchRunRelationShipEntity>>> GetList(BatchRunRelationShipListParam param)
        {
            TData<List<BatchRunRelationShipEntity>> result = await batchRunRelationShipBLL.GetList(param);
            return result;
        }

        /// <summary>
        /// 获取批量运行关系分页列表
        /// </summary>
        /// <param name="param">查询参数</param>
        /// <param name="pagination">分页参数</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<List<BatchRunRelationShipEntity>>> GetPageList([FromBody] BatchRunRelationShipListParam param, [FromQuery] Pagination pagination)
        {
            TData<List<BatchRunRelationShipEntity>> result = await batchRunRelationShipBLL.GetPageList(param, pagination);
            return result;
        }

        /// <summary>
        /// 获取批量运行关系详情
        /// </summary>
        /// <param name="id">主键ID</param>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<BatchRunRelationShipEntity>> GetEntity(long id)
        {
            TData<BatchRunRelationShipEntity> result = await batchRunRelationShipBLL.GetEntity(id);
            return result;
        }

        /// <summary>
        /// 保存批量运行关系（新增/修改）
        /// </summary>
        /// <param name="entity">批量运行关系实体</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> SaveForm([FromBody] BatchRunRelationShipEntity entity)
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

                if (entity.BatchRunId <= 0)
                {
                    result.Tag = 0;
                    result.Message = "批次运行ID不能为空";
                    return result;
                }

                // 调用BLL层保存数据
                result = await batchRunRelationShipBLL.SaveForm(entity);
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
        /// 批量保存批量运行关系
        /// </summary>
        /// <param name="entities">批量运行关系实体列表</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> BatchSaveForm([FromBody] List<BatchRunRelationShipEntity> entities)
        {
            TData<string> result = new TData<string>();
            try
            {
                // 参数验证
                if (entities == null || !entities.Any())
                {
                    result.Tag = 0;
                    result.Message = "参数不能为空";
                    return result;
                }

                // 验证每个实体的必填字段
                foreach (var entity in entities)
                {
                    if (entity.BatchRunId <= 0)
                    {
                        result.Tag = 0;
                        result.Message = "批次运行ID不能为空";
                        return result;
                    }
                    if (string.IsNullOrEmpty(entity.Module))
                    {
                        result.Tag = 0;
                        result.Message = "模块名称不能为空";
                        return result;
                    }
                }

                // 批量保存数据
                List<string> savedIds = new List<string>();
                foreach (var entity in entities)
                {
                    // 检查是否存在相同的batchId和module
                    var existingEntity = await batchRunRelationShipBLL.GetEntityByBatchIdAndModule(entity.BatchRunId, entity.Module);
                    if (existingEntity != null)
                    {
                        // 存在则更新
                        entity.Id = existingEntity.Id;
                    }
                    // 保存数据
                    var saveResult = await batchRunRelationShipBLL.SaveForm(entity);
                    if (saveResult.Tag != 1)
                    {
                        result.Tag = 0;
                        result.Message = "保存失败：" + saveResult.Message;
                        return result;
                    }
                    savedIds.Add(saveResult.Data);
                }

                result.Tag = 1;
                result.Message = "批量保存成功";
                result.Data = string.Join(",", savedIds);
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
        /// 删除批量运行关系
        /// </summary>
        /// <param name="ids">主键ID集合，多个用逗号分隔</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData> DeleteForm([FromBody] string ids)
        {
            TData result = await batchRunRelationShipBLL.DeleteForm(ids);
            return result;
        }

        /// <summary>
        /// 根据模块删除批量运行关系
        /// </summary>
        /// <param name="module">模块名称</param>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData> DeleteByModule([FromBody] DeleteByModuleInput input)
        {
            TData result = new TData();
            try
            {
                // 参数验证
                if (string.IsNullOrEmpty(input.Module))
                {
                    result.Tag = 0;
                    result.Message = "模块名称不能为空";
                    return result;
                }

                if (string.IsNullOrEmpty(input.BatchId))
                {
                    result.Tag = 0;
                    result.Message = "批次ID不能为空";
                    return result;
                }

                // 调用BLL层删除数据
                result = await batchRunRelationShipBLL.DeleteByModule(input.Module, input.BatchId.ParseToLong());
            }
            catch (Exception ex)
            {
                result.Tag = 0;
                result.Message = "删除失败：" + ex.Message;
                LogHelper.Error(ex);
            }
            return result;
        }

        /// <summary>
        /// 删除模块的输入模型
        /// </summary>
        public class DeleteByModuleInput
        {
            /// <summary>
            /// 模块名称
            /// </summary>
            public string Module { get; set; }

            /// <summary>
            /// 批次ID
            /// </summary>
            public string BatchId { get; set; }
        }
    }
}
