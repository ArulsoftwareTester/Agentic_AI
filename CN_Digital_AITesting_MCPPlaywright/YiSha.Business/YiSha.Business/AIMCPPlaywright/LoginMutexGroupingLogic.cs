using System;
using System.Collections.Generic;
using System.Linq;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// 一个 LoginKey 分组（同 RoleId 的 case 集合）。
    /// 单元素分组不构成互斥关系，可独立执行。
    /// </summary>
    public class LoginMutexGroup
    {
        /// <summary>
        /// LoginKey = TestCaseEntity.RoleId。空 RoleId 的 case 不进入分组。
        /// </summary>
        public string LoginKey { get; set; }

        /// <summary>
        /// 该分组下的所有 case（已按 Priority → TestCaseId 排序）。
        /// </summary>
        public List<EnqueueTestCaseRequest> Cases { get; set; } = new();

        /// <summary>
        /// 是否真正构成互斥组（>=2 个 case 才需要串行）。
        /// 单个 case 的分组退化为普通独立 case。
        /// </summary>
        public bool IsMutexGroup => Cases.Count > 1;
    }

    /// <summary>
    /// 分组结果 — 包含互斥组与独立 case（无 RoleId 或单元素组的首个 case）。
    /// </summary>
    public class LoginMutexGroupingResult
    {
        /// <summary>
        /// 互斥分组列表（每组 >=2 个 case，需要串行）。
        /// </summary>
        public List<LoginMutexGroup> MutexGroups { get; set; } = new();

        /// <summary>
        /// 不参与互斥的独立 case（无 RoleId 或单元素组的首个 case）。
        /// 这些 case 直接 NoStart 入队，可并行执行。
        /// </summary>
        public List<EnqueueTestCaseRequest> StandaloneCases { get; set; } = new();
    }

    /// <summary>
    /// Login Mutex 分组纯逻辑 — 不依赖 DB，可完全单元测试。
    ///
    /// 职责：
    /// 1. 按 RoleId 分组独立 case
    /// 2. 单元素组或不参与分组的 case → StandaloneCases（NoStart）
    /// 3. 多元素组 → MutexGroups（首个 NoStart，其余 Deferred(LoginMutex)）
    /// 4. 每组按 Priority → TestCaseId 排序，保证确定性
    /// </summary>
    public static class LoginMutexGroupingLogic
    {
        /// <summary>
        /// 按 LoginKey (RoleId) 分组 case。
        ///
        /// 规则（Spec v1.3 §8.4）：
        /// - RoleId 为空/null 的 case 不参与分组 → 直接进入 StandaloneCases
        /// - RoleId 非空的 case 按 RoleId 分组
        /// - 单元素组（同 RoleId 仅 1 个 case）→ 进入 StandaloneCases（无互斥需要）
        /// - 多元素组（同 RoleId >=2 个 case）→ 进入 MutexGroups
        /// - 排序：Priority 升序 → TestCaseId 升序（保证确定性）
        /// </summary>
        /// <param name="independentCases">已剔除依赖关系的独立 case 集合</param>
        /// <param name="loginKeyResolver">从 TestCaseId 解析 LoginKey (RoleId) 的委托</param>
        /// <returns>分组结果</returns>
        public static LoginMutexGroupingResult GroupByLoginKey(
            IEnumerable<EnqueueTestCaseRequest> independentCases,
            Func<long, string> loginKeyResolver)
        {
            if (independentCases == null)
                throw new ArgumentNullException(nameof(independentCases));
            if (loginKeyResolver == null)
                throw new ArgumentNullException(nameof(loginKeyResolver));

            var result = new LoginMutexGroupingResult();
            var noRoleIdCases = new List<EnqueueTestCaseRequest>();
            var groupsByLoginKey = new Dictionary<string, List<EnqueueTestCaseRequest>>(StringComparer.Ordinal);

            foreach (var req in independentCases)
            {
                var loginKey = loginKeyResolver(req.TestCaseId);

                if (string.IsNullOrWhiteSpace(loginKey))
                {
                    // 无 RoleId 的 case 不参与分组（Spec v1.3 §8.4）
                    // 理由：无 RoleId 的 case 不存在登录互踢风险
                    noRoleIdCases.Add(req);
                    continue;
                }

                if (!groupsByLoginKey.TryGetValue(loginKey, out var group))
                {
                    group = new List<EnqueueTestCaseRequest>();
                    groupsByLoginKey[loginKey] = group;
                }
                group.Add(req);
            }

            // 排序：Priority 升序 → TestCaseId 升序（保证确定性，便于排查）
            foreach (var group in groupsByLoginKey.Values)
            {
                group.Sort(CompareByPriorityThenTestCaseId);
            }

            // 区分单元素组 vs 多元素组
            foreach (var kvp in groupsByLoginKey)
            {
                var group = kvp.Value;
                if (group.Count <= 1)
                {
                    // 单元素组退化为独立 case
                    result.StandaloneCases.AddRange(group);
                }
                else
                {
                    result.MutexGroups.Add(new LoginMutexGroup
                    {
                        LoginKey = kvp.Key,
                        Cases = group
                    });
                }
            }

            // 无 RoleId 的 case 全部加入 StandaloneCases
            result.StandaloneCases.AddRange(noRoleIdCases);

            return result;
        }

        /// <summary>
        /// 比较器：Priority 升序 → TestCaseId 升序。
        /// Priority 为 null 时视为 int.MaxValue（最低优先级，最后执行）。
        /// </summary>
        private static int CompareByPriorityThenTestCaseId(EnqueueTestCaseRequest a, EnqueueTestCaseRequest b)
        {
            var pA = a.Priority ?? int.MaxValue;
            var pB = b.Priority ?? int.MaxValue;
            if (pA != pB) return pA.CompareTo(pB);
            return a.TestCaseId.CompareTo(b.TestCaseId);
        }
    }
}
