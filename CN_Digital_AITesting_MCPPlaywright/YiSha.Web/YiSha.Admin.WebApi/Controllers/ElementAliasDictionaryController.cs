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
    /// <summary>
    /// ElementAliasDictionary (EAD) — 元素别名字典 CRUD + Smart Match + 自动学习
    /// 创 建：auto-healing
    /// 日 期：2026-06-23
    /// </summary>
    [Route("[controller]/[action]")]
    [ApiController]
    public class ElementAliasDictionaryController
    {
        ElementAliasDictionaryBLL _bll = new ElementAliasDictionaryBLL();

        /// <summary>
        /// 获取 EAD 列表（分页）
        /// </summary>
        [HttpPost]
        public async Task<TData<List<ElementAliasDictionaryEntity>>> GetList([FromBody] ElementAliasDictionaryListParam param)
        {
            var result = await _bll.GetPageList(param, param);
            return result;
        }

        /// <summary>
        /// 获取单条记录
        /// </summary>
        [HttpGet]
        public async Task<TData<ElementAliasDictionaryEntity>> Get(long id)
        {
            return await _bll.GetEntity(id);
        }

        /// <summary>
        /// 删除（软删除）
        /// </summary>
        [HttpPost]
        public async Task<TData> Del(string ids)
        {
            return await _bll.DeleteForm(ids);
        }

        /// <summary>
        /// 创建或更新（人工录入 → IsManual=1，高置信度）
        /// </summary>
        [HttpPost]
        public async Task<TData<string>> CreateOrUpdate(ElementAliasDictionaryEntity entity)
        {
            if (entity == null || string.IsNullOrEmpty(entity.Alias) || string.IsNullOrEmpty(entity.ActualLabel))
            {
                return new TData<string> { Tag = 0, Message = "Alias 和 ActualLabel 不能为空" };
            }

            long projectId = entity.ProjectId;
            if (projectId == 0)
            {
                return new TData<string> { Tag = 0, Message = "ProjectId 不能为空" };
            }

            // 检查重复（同 ProjectId + Alias + Context）
            var existing = await _bll.QueryAsync(projectId, entity.Alias, entity.Context);
            if (existing != null && existing.Id != entity.Id)
            {
                return new TData<string> { Tag = 0, Message = $"已存在相同 Alias '{entity.Alias}' (Context='{entity.Context ?? ""}')的记录" };
            }

            // 人工录入 → IsManual=1, Source="manual"
            if (entity.Id.IsNullOrZero())
            {
                entity.IsManual = 1;
                entity.Source = "manual";
                entity.HitCount = 0;
                entity.SuccessCount = 0;
                entity.FailureCount = 0;
            }
            else
            {
                // 更新时保留原有计数
                var old = await _bll.GetEntity(entity.Id.ParseToLong());
                if (old.Data != null)
                {
                    entity.HitCount = old.Data.HitCount;
                    entity.SuccessCount = old.Data.SuccessCount;
                    entity.FailureCount = old.Data.FailureCount;
                    entity.IsManual = old.Data.IsManual;
                    entity.Source = old.Data.Source;
                }
            }

            return await _bll.SaveForm(entity);
        }

        /// <summary>
        /// Smart Match（P2.5）：测试人员输入 alias，返回候选匹配列表。
        /// 前端在 ElementAliasDialog 中实时调用。
        /// </summary>
        [HttpPost]
        public async Task<TData<List<ElementAliasDictionaryEntity>>> SmartMatch([FromBody] ElementAliasSmartMatchParam param)
        {
            try
            {
                if (param == null || string.IsNullOrEmpty(param.Alias))
                {
                    return new TData<List<ElementAliasDictionaryEntity>>
                    {
                        Tag = 1,
                        Message = "Alias 为空，无匹配",
                        Data = new List<ElementAliasDictionaryEntity>()
                    };
                }

                var matches = await _bll.SmartMatchAsync(param);
                return new TData<List<ElementAliasDictionaryEntity>>
                {
                    Tag = 1,
                    Message = $"找到 {matches.Count} 条候选匹配",
                    Data = matches
                };
            }
            catch (Exception ex)
            {
                return new TData<List<ElementAliasDictionaryEntity>>
                {
                    Tag = 0,
                    Message = $"Smart Match 失败：{ex.Message}",
                    Data = new List<ElementAliasDictionaryEntity>()
                };
            }
        }

        /// <summary>
        /// 自动学习上报（P3）：执行器探路成功后调用。
        /// 仅当 failureType == "label_mismatch" 时才真正写入。
        /// </summary>
        [HttpPost]
        public async Task<TData> AutoLearn([FromBody] ElementAliasAutoLearnParam param)
        {
            try
            {
                await _bll.AutoLearnAsync(param);
                return new TData { Tag = 1, Message = "Auto-learn reported" };
            }
            catch (Exception ex)
            {
                return new TData { Tag = 0, Message = $"Auto-learn failed: {ex.Message}" };
            }
        }
    }
}
