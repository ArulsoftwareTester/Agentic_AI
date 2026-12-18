using System;
using System.Collections.Generic;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 链表断裂信息 — 记录被跳过的节点，便于排查。
    /// </summary>
    public class ChainBreak
    {
        public long TestCaseId { get; set; }
        public string RunStatus { get; set; }
        public string DeferredReason { get; set; }
    }

    /// <summary>
    /// 链表遍历结果 — 包含待释放的 case 列表与断裂记录。
    /// </summary>
    public class ReleasePlan
    {
        /// <summary>
        /// 待释放的 TestCaseId 列表（Deferred(LoginMutex) → NoStart）。
        /// 通常只有 1 个（链表后继），断裂自愈时可能跨越多个节点后释放 1 个。
        /// </summary>
        public List<long> TestCaseIdsToRelease { get; set; } = new();

        /// <summary>
        /// 链表断裂记录（被跳过的节点）。
        /// </summary>
        public List<ChainBreak> Breaks { get; set; } = new();

        /// <summary>
        /// 是否达到 maxIterations 安全网（true=疑似成环）。
        /// </summary>
        public bool MaxIterationsExceeded { get; set; }

        /// <summary>
        /// 是否到达链表尾部（无后继可释放）。
        /// </summary>
        public bool ReachedChainTail => TestCaseIdsToRelease.Count == 0 && !MaxIterationsExceeded;
    }

    /// <summary>
    /// Login Mutex 释放纯逻辑 — 不依赖 DB，可完全单元测试。
    ///
    /// 职责：
    /// 1. 迭代遍历链表查找可释放的后继（非递归，避免长链表堆栈溢出）
    /// 2. 处理链表断裂自愈：跳过状态异常的节点，继续找下一个
    /// 3. maxIterations=100 安全网，防止成环导致无限循环
    ///
    /// 释放规则（Spec v1.3 §3 Phase P2）：
    /// - 后继 RunStatus == Deferred 且 DeferredReason == "LoginMutex" → 释放
    /// - 后继 RunStatus != Deferred（被用户手动改/已删除/已重跑）→ 跳过，继续找下一个
    /// - 不级联失败：无论前序成功或失败，后继都正常释放
    /// </summary>
    public static class LoginMutexReleaseLogic
    {
        /// <summary>
        /// LoginMutex 标识符，写入 DeferredReason 字段区分 Dependency。
        /// </summary>
        public const string DeferredReasonLoginMutex = "LoginMutex";

        /// <summary>
        /// 安全网：maxIterations 上限。链表长度通常 <100，超过则视为成环。
        /// </summary>
        public const int MaxIterations = 100;

        /// <summary>
        /// 迭代遍历链表，查找可释放的后继 case。
        ///
        /// 算法：
        /// 1. 从 startTestCaseId 开始
        /// 2. 查询后继节点
        /// 3. 若无后继 → 链表尾，返回空 ReleasePlan
        /// 4. 检查后继的 RunStatus：
        ///    - Deferred + LoginMutex → 加入释放列表，返回
        ///    - 其他状态 → 记录断裂，跳到该节点的后继继续查找
        /// 5. 重复直到找到可释放节点、到达链表尾、或达到 maxIterations
        /// </summary>
        /// <param name="startTestCaseId">起始 TestCaseId（已完成的前序 case）</param>
        /// <param name="getSuccessor">查询后继节点：返回 null 表示链表尾</param>
        /// <param name="getRunHistory">查询 RunHistory 状态</param>
        /// <returns>释放计划</returns>
        public static ReleasePlan FindReleasableSuccessors(
            long startTestCaseId,
            Func<long, TestCaseLoginMutexChainEntity> getSuccessor,
            Func<long, TestCaseRunHistoryEntity> getRunHistory)
        {
            if (getSuccessor == null)
                throw new ArgumentNullException(nameof(getSuccessor));
            if (getRunHistory == null)
                throw new ArgumentNullException(nameof(getRunHistory));

            var plan = new ReleasePlan();
            var currentCaseId = startTestCaseId;
            var visited = new HashSet<long> { currentCaseId };

            for (int iteration = 0; iteration < MaxIterations; iteration++)
            {
                var successorNode = getSuccessor(currentCaseId);
                if (successorNode == null)
                {
                    // 链表尾 — 无后继可释放
                    return plan;
                }

                var successorCaseId = successorNode.TestCaseId;

                // 成环检测：访问过同一节点说明链表有环
                if (!visited.Add(successorCaseId))
                {
                    plan.MaxIterationsExceeded = true;
                    return plan;
                }

                var runHistory = getRunHistory(successorCaseId);

                if (IsReleasable(runHistory))
                {
                    // 正常释放：Deferred(LoginMutex) → NoStart
                    plan.TestCaseIdsToRelease.Add(successorCaseId);
                    return plan;
                }

                // 断裂自愈：后继状态异常，跳过该节点继续找下一个
                plan.Breaks.Add(new ChainBreak
                {
                    TestCaseId = successorCaseId,
                    RunStatus = runHistory?.RunStatus.ToString() ?? "null",
                    DeferredReason = runHistory?.DeferredReason ?? "null"
                });

                // 跳到后继节点，继续查找它的后继
                currentCaseId = successorCaseId;
            }

            // 达到 maxIterations — 疑似成环
            plan.MaxIterationsExceeded = true;
            return plan;
        }

        /// <summary>
        /// 判断 RunHistory 是否可释放：必须是 Deferred 状态 + LoginMutex 原因。
        /// </summary>
        private static bool IsReleasable(TestCaseRunHistoryEntity runHistory)
        {
            if (runHistory == null) return false;
            if (runHistory.RunStatus != TestCaseRunStatus.Deferred) return false;
            return string.Equals(runHistory.DeferredReason, DeferredReasonLoginMutex, StringComparison.Ordinal);
        }
    }
}
