using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 创 建：auto-healing
    /// 日 期：2026-06-23
    /// 描 述：ElementAliasDictionary 业务类 — 供 Controller 和 Orchestrator 调用
    /// </summary>
    public class ElementAliasDictionaryBLL
    {
        private readonly ElementAliasDictionaryService _service = new ElementAliasDictionaryService();

        #region 获取数据

        public async Task<TData<List<ElementAliasDictionaryEntity>>> GetList(ElementAliasDictionaryListParam param)
        {
            TData<List<ElementAliasDictionaryEntity>> obj = new TData<List<ElementAliasDictionaryEntity>>();
            obj.Data = await _service.GetList(param);
            obj.Total = obj.Data.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<List<ElementAliasDictionaryEntity>>> GetPageList(ElementAliasDictionaryListParam param, Pagination pagination)
        {
            TData<List<ElementAliasDictionaryEntity>> obj = new TData<List<ElementAliasDictionaryEntity>>();
            obj.Data = await _service.GetPageList(param, pagination);
            obj.Total = pagination.TotalCount;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<ElementAliasDictionaryEntity>> GetEntity(long id)
        {
            TData<ElementAliasDictionaryEntity> obj = new TData<ElementAliasDictionaryEntity>();
            obj.Data = await _service.GetEntity(id);
            if (obj.Data != null) obj.Tag = 1;
            return obj;
        }

        /// <summary>
        /// 按 Alias + ProjectId + Context 查询（Orchestrator 硬覆盖时调用）。
        /// </summary>
        public async Task<ElementAliasDictionaryEntity> QueryAsync(long projectId, string alias, string context = null)
        {
            return await _service.QueryAsync(projectId, alias, context);
        }

        /// <summary>增加命中计数</summary>
        public async Task IncrementHitCountAsync(long id)
        {
            await _service.IncrementHitCountAsync(id);
        }

        /// <summary>更新成功/失败计数</summary>
        public async Task UpdateResultCountAsync(long id, bool isSuccess)
        {
            await _service.UpdateResultCountAsync(id, isSuccess);
        }

        #endregion

        #region 提交数据

        public async Task<TData<string>> SaveForm(ElementAliasDictionaryEntity entity)
        {
            TData<string> obj = new TData<string>();
            await _service.SaveForm(entity);
            obj.Data = entity.Id.ParseToString();
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> DeleteForm(string ids)
        {
            TData obj = new TData();
            await _service.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }

        /// <summary>
        /// 自动学习（P3）：仅在 label_mismatch 时触发。
        /// </summary>
        public async Task AutoLearnAsync(ElementAliasAutoLearnParam param)
        {
            await _service.AutoLearnAsync(param);
        }

        /// <summary>
        /// Smart Match（P2.5）：返回候选匹配列表。
        /// </summary>
        public async Task<List<ElementAliasDictionaryEntity>> SmartMatchAsync(ElementAliasSmartMatchParam param)
        {
            return await _service.SmartMatchAsync(param);
        }

        #endregion
    }
}
