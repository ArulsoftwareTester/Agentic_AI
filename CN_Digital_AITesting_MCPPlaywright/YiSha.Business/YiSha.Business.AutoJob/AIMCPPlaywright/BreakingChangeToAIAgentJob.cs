using System;
using System.Collections.Generic;
using System.Drawing.Text;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Model.Result.AIMCPPlaywright.BreakingChange;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Business.AutoJob.AIMCPPlaywright
{
    /// <summary>
    /// BreakingChange调用AI相关
    /// </summary>
    public class BreakingChangeToAIAgentJob : IJobTask
    {
        BreakingChangeAndTestCaseMappingBLL breakingChangeAndTestCaseMappingBLL = new();
        BreakingChangeBLL breakingChangeBLL = new();
        TestCaseTempBLL testCaseTempBLL = new();
        public async Task<TData> Start()
        {
            TData obj = new TData();
            //查询BreakingChangeList参数
            BreakingChangeListParam breakingChangeListParam = new BreakingChangeListParam()
            {
                ChangeStatus = ChangeStatusEnum.Pending
            };
            //查询BreakingChangeList
            var breakingChangeList = await breakingChangeBLL.GetList(breakingChangeListParam);
            if (breakingChangeList != null && breakingChangeList.Data != null && breakingChangeList.Data.Count > 0)
            {
                List<BreakingChangeToAIParam> BreakingChangeToAIParamList = new List<BreakingChangeToAIParam>();
                foreach (var breakingChange in breakingChangeList.Data)
                {
                    BreakingChangeToAIParamList.Add(
                        new BreakingChangeToAIParam
                        {
                            breakingChangeEntity = breakingChange,
                            Key = breakingChange.ChangeID
                        }
                        );
                }
                MultiThreadRunner<BreakingChangeToAIParam> multiThreadRunner = new MultiThreadRunner<BreakingChangeToAIParam>(5, BreakingChangeToAI, BreakingChangeToAIParamList);
                await multiThreadRunner.ExecuteAsync();
            }
            else
            {
                obj.Message = "没找到正在运行的testcase";
            }
            obj.Tag = 1;
            return obj;
        }
        public class BreakingChangeToAIParam : MultiTheadBaseKey
        {
            public BreakingChangeEntity breakingChangeEntity;
        }
        private async Task<object> BreakingChangeToAI(BreakingChangeToAIParam breakingChangeToAIParam)
        {
            BreakingChangeEntity breakingChange = breakingChangeToAIParam.breakingChangeEntity;
            //更新的
            if (breakingChange.ChangeType == "0")
            {
                //调用AI 工作流相关 Update相关
                List<BreakingChangeAndTestCaseMappingEntity> breakingChangeAndTestCaseMappingEntities = await breakingChangeBLL.BreakChangeAiFlowOfUpdate(breakingChange);
                //将运行结果保存至BreakingChangeAndTestCaseMappingEntity表
                //只保存有变更的
                var changeList = breakingChangeAndTestCaseMappingEntities.Where(b => b.Type != CompareStatusEnum.NoChange).ToList();
                await breakingChangeAndTestCaseMappingBLL.SaveForm(changeList);
            }
            //新增的
            else if (breakingChange.ChangeType == "2")
            {
                //调用AI 工作流相关 Add相关
                List<BreakingChangeAndTestCaseMappingOfAdd> breakingChangeAndTestCaseMappingEntities = await breakingChangeBLL.BreakChangeAiFlowOfAdd(breakingChange);
                //将BreakingChangeAndTestCaseMappingOfAdd转换成TestCaseTempEntity
                List<TestCaseTempEntity> testCaseTempEntities = breakingChangeBLL.MapToTestCaseTempEntity(breakingChangeAndTestCaseMappingEntities, breakingChange);
                //保存至TestCaseTempEntity表
                await testCaseTempBLL.SaveForm(testCaseTempEntities);
            }
            //更改BreakingChange状态
            breakingChange.ChangeStatus = ChangeStatusEnum.Completed;
            await breakingChangeBLL.SaveForm(breakingChange);
            return new TData<string> { Tag = 1 };
        }
    }
}
