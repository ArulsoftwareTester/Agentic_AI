using System;
using System.Collections.Generic;
using System.Text.RegularExpressions;
using YiSha.Model.Result.AIMCPPlaywright.TestCaseRunResult;

namespace YiSha.Model.AIMCPPlaywright
{
    /// <summary>
    /// 自然语言解析工具类
    /// </summary>
    public class NaturalLanguageParser
    {
        /// <summary>
        /// 正则表达式：匹配 {} 中的变量占位符
        /// </summary>
        private static readonly Regex VariableRegex = new Regex(@"\{([^}]+)\}");

        /// <summary>
        /// 解析自然语言中的变量占位符
        /// </summary>
        /// <param name="naturalLanguage">自然语言文本</param>
        /// <returns>变量占位符列表</returns>
        public static List<string> ParseVariables(string naturalLanguage)
        {
            var variables = new List<string>();
            
            if (string.IsNullOrEmpty(naturalLanguage))
            {
                return variables;
            }

            var matches = VariableRegex.Matches(naturalLanguage);
            foreach (Match match in matches)
            {
                if (match.Groups.Count > 1)
                {
                    var variable = match.Groups[1].Value.Trim();
                    if (!string.IsNullOrEmpty(variable) && !variables.Contains(variable))
                    {
                        variables.Add(variable);
                    }
                }
            }

            return variables;
        }

        /// <summary>
        /// 解析测试步骤中的变量占位符
        /// </summary>
        /// <param name="steps">测试步骤列表</param>
        /// <returns>变量占位符列表</returns>
        public static List<string> ParseVariablesFromSteps(List<TestCaseSteps> steps)
        {
            var variables = new List<string>();

            if (steps == null || steps.Count == 0)
            {
                return variables;
            }

            foreach (var step in steps)
            {
                // 解析 action 中的变量
                if (!string.IsNullOrEmpty(step.action))
                {
                    var stepVariables = ParseVariables(step.action);
                    foreach (var variable in stepVariables)
                    {
                        if (!variables.Contains(variable))
                        {
                            variables.Add(variable);
                        }
                    }
                }

                // 解析 expectation 中的变量
                if (!string.IsNullOrEmpty(step.expectation))
                {
                    var stepVariables = ParseVariables(step.expectation);
                    foreach (var variable in stepVariables)
                    {
                        if (!variables.Contains(variable))
                        {
                            variables.Add(variable);
                        }
                    }
                }
            }

            return variables;
        }

        /// <summary>
        /// 检测自然语言变化
        /// </summary>
        /// <param name="oldNaturalLanguage">旧的自然语言</param>
        /// <param name="newNaturalLanguage">新的自然语言</param>
        /// <returns>变化的变量列表</returns>
        public static List<string> DetectChanges(string oldNaturalLanguage, string newNaturalLanguage)
        {
            var changes = new List<string>();

            var oldVariables = ParseVariables(oldNaturalLanguage);
            var newVariables = ParseVariables(newNaturalLanguage);

            // 检测新增的变量
            foreach (var variable in newVariables)
            {
                if (!oldVariables.Contains(variable))
                {
                    changes.Add(variable);
                }
            }

            // 检测删除的变量
            foreach (var variable in oldVariables)
            {
                if (!newVariables.Contains(variable))
                {
                    changes.Add(variable);
                }
            }

            return changes;
        }

        /// <summary>
        /// 检测测试步骤的变化
        /// </summary>
        /// <param name="oldSteps">旧的测试步骤</param>
        /// <param name="newSteps">新的测试步骤</param>
        /// <returns>变化的变量列表</returns>
        public static List<string> DetectChangesFromSteps(List<TestCaseSteps> oldSteps, List<TestCaseSteps> newSteps)
        {
            var changes = new List<string>();

            var oldVariables = ParseVariablesFromSteps(oldSteps);
            var newVariables = ParseVariablesFromSteps(newSteps);

            // 检测新增的变量
            foreach (var variable in newVariables)
            {
                if (!oldVariables.Contains(variable))
                {
                    changes.Add(variable);
                }
            }

            // 检测删除的变量
            foreach (var variable in oldVariables)
            {
                if (!newVariables.Contains(variable))
                {
                    changes.Add(variable);
                }
            }

            return changes;
        }
    }
}