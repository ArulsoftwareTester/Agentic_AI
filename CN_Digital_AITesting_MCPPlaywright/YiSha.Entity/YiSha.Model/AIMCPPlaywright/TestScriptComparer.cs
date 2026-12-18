using System;
using System.Collections.Generic;
using System.Text;
using System.Text.RegularExpressions;

namespace YiSha.Model.AIMCPPlaywright
{
    /// <summary>
    /// TestScript 比较工具类
    /// </summary>
    public class TestScriptComparer
    {
        /// <summary>
        /// 比较两个 TestScript 的差异（增强版）
        /// </summary>
        /// <param name="oldScript">旧的 TestScript</param>
        /// <param name="newScript">新的 TestScript</param>
        /// <returns>差异列表</returns>
        public static List<ScriptChange> CompareScripts(string oldScript, string newScript)
        {
            var changes = new List<ScriptChange>();

            if (string.IsNullOrEmpty(oldScript) || string.IsNullOrEmpty(newScript))
            {
                return changes;
            }

            // 简单的字符串比较
            if (oldScript == newScript)
            {
                return changes;
            }

            // 增强的结构分析
            var oldStructure = AnalyzeScriptStructure(oldScript);
            var newStructure = AnalyzeScriptStructure(newScript);

            // 基于结构进行比较
            changes.AddRange(CompareStructures(oldStructure, newStructure));

            // 如果结构比较没有发现差异，回退到传统的分词比较
            if (changes.Count == 0)
            {
                // 分词比较
                var oldTokens = TokenizeScript(oldScript);
                var newTokens = TokenizeScript(newScript);

                // 找出不同的 token
                for (int i = 0; i < Math.Min(oldTokens.Count, newTokens.Count); i++)
                {
                    if (oldTokens[i] != newTokens[i])
                    {
                        changes.Add(new ScriptChange
                        {
                            OldValue = oldTokens[i],
                            NewValue = newTokens[i],
                            Position = i
                        });
                    }
                }

                // 处理长度不同的情况
                if (oldTokens.Count > newTokens.Count)
                {
                    for (int i = newTokens.Count; i < oldTokens.Count; i++)
                    {
                        changes.Add(new ScriptChange
                        {
                            OldValue = oldTokens[i],
                            NewValue = null,
                            Position = i
                        });
                    }
                }
                else if (newTokens.Count > oldTokens.Count)
                {
                    for (int i = oldTokens.Count; i < newTokens.Count; i++)
                    {
                        changes.Add(new ScriptChange
                        {
                            OldValue = null,
                            NewValue = newTokens[i],
                            Position = i
                        });
                    }
                }
            }

            return changes;
        }

        /// <summary>
        /// 分析脚本结构
        /// </summary>
        /// <param name="script">脚本内容</param>
        /// <returns>脚本结构</returns>
        private static ScriptStructure AnalyzeScriptStructure(string script)
        {
            var structure = new ScriptStructure();

            // 提取选择器
            var selectorPattern = new Regex(@"selector\s*[:=]\s*['""]([^'""]+)['""]");
            var selectorMatches = selectorPattern.Matches(script);
            foreach (Match match in selectorMatches)
            {
                if (match.Groups.Count > 1)
                {
                    structure.Selectors.Add(match.Groups[1].Value);
                }
            }

            // 提取操作类型
            var actionPattern = new Regex(@"action\s*[:=]\s*['""]([^'""]+)['""]");
            var actionMatches = actionPattern.Matches(script);
            foreach (Match match in actionMatches)
            {
                if (match.Groups.Count > 1)
                {
                    structure.Actions.Add(match.Groups[1].Value);
                }
            }

            // 提取值
            var valuePattern = new Regex(@"value\s*[:=]\s*['""]([^'""]+)['""]");
            var valueMatches = valuePattern.Matches(script);
            foreach (Match match in valueMatches)
            {
                if (match.Groups.Count > 1)
                {
                    structure.Values.Add(match.Groups[1].Value);
                }
            }

            return structure;
        }

        /// <summary>
        /// 比较两个脚本结构
        /// </summary>
        /// <param name="oldStructure">旧结构</param>
        /// <param name="newStructure">新结构</param>
        /// <returns>差异列表</returns>
        private static List<ScriptChange> CompareStructures(ScriptStructure oldStructure, ScriptStructure newStructure)
        {
            var changes = new List<ScriptChange>();

            // 比较选择器
            for (int i = 0; i < Math.Min(oldStructure.Selectors.Count, newStructure.Selectors.Count); i++)
            {
                if (oldStructure.Selectors[i] != newStructure.Selectors[i])
                {
                    changes.Add(new ScriptChange
                    {
                        OldValue = oldStructure.Selectors[i],
                        NewValue = newStructure.Selectors[i],
                        Position = i
                    });
                }
            }

            // 比较操作类型
            for (int i = 0; i < Math.Min(oldStructure.Actions.Count, newStructure.Actions.Count); i++)
            {
                if (oldStructure.Actions[i] != newStructure.Actions[i])
                {
                    changes.Add(new ScriptChange
                    {
                        OldValue = oldStructure.Actions[i],
                        NewValue = newStructure.Actions[i],
                        Position = i + oldStructure.Selectors.Count
                    });
                }
            }

            // 比较值
            for (int i = 0; i < Math.Min(oldStructure.Values.Count, newStructure.Values.Count); i++)
            {
                if (oldStructure.Values[i] != newStructure.Values[i])
                {
                    changes.Add(new ScriptChange
                    {
                        OldValue = oldStructure.Values[i],
                        NewValue = newStructure.Values[i],
                        Position = i + oldStructure.Selectors.Count + oldStructure.Actions.Count
                    });
                }
            }

            return changes;
        }

        /// <summary>
        /// 分词处理
        /// </summary>
        /// <param name="script">脚本内容</param>
        /// <returns>分词结果</returns>
        private static List<string> TokenizeScript(string script)
        {
            var tokens = new List<string>();
            var sb = new StringBuilder();

            foreach (char c in script)
            {
                if (char.IsWhiteSpace(c) || char.IsPunctuation(c))
                {
                    if (sb.Length > 0)
                    {
                        tokens.Add(sb.ToString());
                        sb.Clear();
                    }
                    if (!char.IsWhiteSpace(c))
                    {
                        tokens.Add(c.ToString());
                    }
                }
                else
                {
                    sb.Append(c);
                }
            }

            if (sb.Length > 0)
            {
                tokens.Add(sb.ToString());
            }

            return tokens;
        }
    }

    /// <summary>
    /// 脚本结构
    /// </summary>
    public class ScriptStructure
    {
        /// <summary>
        /// 选择器列表
        /// </summary>
        public List<string> Selectors { get; set; }

        /// <summary>
        /// 操作类型列表
        /// </summary>
        public List<string> Actions { get; set; }

        /// <summary>
        /// 值列表
        /// </summary>
        public List<string> Values { get; set; }

        /// <summary>
        /// 构造函数
        /// </summary>
        public ScriptStructure()
        {
            Selectors = new List<string>();
            Actions = new List<string>();
            Values = new List<string>();
        }
    }

    /// <summary>
    /// 脚本变化
    /// </summary>
    public class ScriptChange
    {
        /// <summary>
        /// 旧值
        /// </summary>
        public string OldValue { get; set; }

        /// <summary>
        /// 新值
        /// </summary>
        public string NewValue { get; set; }

        /// <summary>
        /// 位置
        /// </summary>
        public int Position { get; set; }
    }
}