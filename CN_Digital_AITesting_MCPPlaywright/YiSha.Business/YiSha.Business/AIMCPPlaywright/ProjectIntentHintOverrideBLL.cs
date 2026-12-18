using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Newtonsoft.Json.Linq;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// P0: 项目级 IntentHint 覆写业务层。
    ///
    /// 设计目标：
    /// - 不污染共通 prompt（01-StandardizeTestSteps-System.txt 供所有项目使用）
    /// - 每个项目可定义自己的覆写规则（如 OneForma 的 CREATE NEW 按钮）
    /// - 优先级高于 LLM 推断：StandardizeTestSteps 完成后立即应用覆写
    ///
    /// 匹配规则：
    /// - Pattern 支持 glob：*CREATE NEW*button* 匹配 "click 'create new' button"
    /// - 步骤描述小写化后做匹配（大小写不敏感）
    /// - Priority 高的先匹配，命中即覆写（不再继续匹配低优先级）
    /// - 只覆写 context 和 target_type，不覆写 action
    /// </summary>
    public class ProjectIntentHintOverrideBLL
    {
        private readonly ProjectIntentHintOverrideService _service;

        public ProjectIntentHintOverrideBLL() : this(new ProjectIntentHintOverrideService()) { }

        /// <summary>测试用：允许注入 mock service</summary>
        internal ProjectIntentHintOverrideBLL(ProjectIntentHintOverrideService service)
        {
            _service = service ?? new ProjectIntentHintOverrideService();
        }

        /// <summary>
        /// 对已标准化的步骤列表应用项目级 IntentHint 覆写。
        ///
        /// 入参 steps 的 IntentHint 字段是 JSON 字符串，例如：
        /// {"context":"modal","action":"click","target_type":"button","target":"CREATE NEW"}
        ///
        /// 命中规则时，覆写 context 和 target_type 字段。
        /// </summary>
        internal async Task ApplyOverridesAsync(List<TestStep> steps, long projectId)
        {
            if (steps == null || steps.Count == 0 || projectId <= 0)
                return;

            try
            {
                var rules = await _service.GetEnabledByProjectAsync(projectId);
                if (rules == null || rules.Count == 0)
                    return;

                foreach (var step in steps)
                {
                    if (string.IsNullOrWhiteSpace(step.Action))
                        continue;

                    var rule = MatchRule(rules, step.Action);
                    if (rule == null)
                        continue;

                    /* P1-NVR: 当 step.IntentHint 为空时，基于规则生成默认 IntentHint
                       这样即使 LLM 未生成 IntentHint，也能注入 wait_navigation 等 NVR 配置 */
                    if (string.IsNullOrWhiteSpace(step.IntentHint))
                    {
                        step.IntentHint = "{}";
                    }

                    ApplyOverride(step, rule);
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error(
                    $"[IntentHintOverride] ApplyOverrides failed (projectId={projectId}): {ex.Message}",
                    ex);
                // 覆写失败不影响主流程，原 LLM 推断结果保持不变
            }
        }

        /// <summary>
        /// 按 Priority 降序遍历规则，返回第一个匹配的规则。
        /// 匹配对象：stepDescription 小写化后的字符串。
        /// </summary>
        private ProjectIntentHintOverrideEntity MatchRule(
            List<ProjectIntentHintOverrideEntity> rules, string stepDescription)
        {
            var descLower = (stepDescription ?? "").ToLowerInvariant();
            if (string.IsNullOrWhiteSpace(descLower))
                return null;

            // rules 已在 Service 层按 Priority 降序
            foreach (var rule in rules)
            {
                if (string.IsNullOrWhiteSpace(rule?.Pattern))
                    continue;
                if (GlobMatch(rule.Pattern.ToLowerInvariant(), descLower))
                    return rule;
            }
            return null;
        }

        /// <summary>
        /// 简单 glob 匹配：* 表示任意字符序列（含空字符）。
        /// 例如 "*create new*button*" 匹配 "click 'create new' button"
        /// </summary>
        internal static bool GlobMatch(string pattern, string input)
        {
            if (string.IsNullOrEmpty(pattern))
                return false;
            if (pattern == "*")
                return true;

            // 把 * 转为正则 .* ，其他字符转义
            var regexPattern = "^" + string.Join(
                ".*",
                pattern.Split('*')
                       .Select(p => System.Text.RegularExpressions.Regex.Escape(p))
            ) + "$";
            return System.Text.RegularExpressions.Regex.IsMatch(
                input, regexPattern, System.Text.RegularExpressions.RegexOptions.None);
        }

        /// <summary>
        /// 应用单条覆写规则到步骤：
        /// - 解析 IntentHint JSON
        /// - 覆写 context、target_type、wait_navigation（P1-NVR 新增）
        /// - 写回 IntentHint JSON
        /// </summary>
        private void ApplyOverride(TestStep step, ProjectIntentHintOverrideEntity rule)
        {
            try
            {
                var jobj = JObject.Parse(step.IntentHint);
                bool changed = false;

                if (!string.IsNullOrWhiteSpace(rule.OverrideContext))
                {
                    jobj["context"] = rule.OverrideContext;
                    changed = true;
                }
                if (!string.IsNullOrWhiteSpace(rule.OverrideTargetType))
                {
                    jobj["target_type"] = rule.OverrideTargetType;
                    changed = true;
                }
                /* P1-NVR: 覆写 wait_navigation hint，项目级配置导航型 button。
                 * 同时移除 PascalCase 变体（Wait_navigation），避免双 key 冲突。 */
                if (rule.OverrideWaitNavigation.HasValue)
                {
                    RemovePropertyIgnoreCase(jobj, "wait_navigation");
                    jobj["wait_navigation"] = rule.OverrideWaitNavigation.Value;
                    changed = true;
                }

                if (changed)
                {
                    step.IntentHint = jobj.ToString(Newtonsoft.Json.Formatting.None);
                    LogHelper.Info(
                        $"[IntentHintOverride] Step '{step.Action}' matched rule " +
                        $"(pattern='{rule.Pattern}', id={rule.Id}), " +
                        $"override context→{rule.OverrideContext}, target_type→{rule.OverrideTargetType}" +
                        (rule.OverrideWaitNavigation.HasValue ? $", wait_navigation→{rule.OverrideWaitNavigation.Value}" : ""));
                }
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    $"[IntentHintOverride] ApplyOverride failed for step '{step.Action}': {ex.Message}");
            }
        }

        /// <summary>
        /// Remove all properties whose name equals <paramref name="name"/> ignoring case
        /// (e.g. Wait_navigation / wait_navigation / WAIT_NAVIGATION).
        /// </summary>
        private static void RemovePropertyIgnoreCase(JObject jobj, string name)
        {
            if (jobj == null || string.IsNullOrEmpty(name)) return;
            var toRemove = jobj.Properties()
                .Where(p => string.Equals(p.Name, name, StringComparison.OrdinalIgnoreCase))
                .Select(p => p.Name)
                .ToList();
            foreach (var key in toRemove)
                jobj.Remove(key);
        }
    }
}
