using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;

namespace YiSha.Util
{
    public class ScriptHelper
    {
        public static string ReplaceHost(string base64code)
        {
            var code = SecurityHelper.Base64Decoded(base64code);
            var regex = new Regex(@"(https?://)([a-zA-Z0-9\.\-]+)(:[0-9]+)?", RegexOptions.IgnoreCase);
            string replaced = regex.Replace(code, m =>
            {
                var protocol = m.Groups[1].Value;
                var port = m.Groups[3].Success ? m.Groups[3].Value : string.Empty;
                return $"{protocol}{{{{host}}}}{port}";
            });
            return SecurityHelper.Base64Encoded(replaced);
        }

        /// <summary>
        /// 清理 base64 编码的 Python 脚本中的调试日志行（logger.info/warning/error/debug）。
        /// 用于 AutoLock 时生成干净的锁定脚本，移除 Run from start 阶段的调试日志。
        /// 注意：用同缩进的 pass 替换 logger 行，避免 except/try/if 块体变空导致 SyntaxError。
        /// </summary>
        public static string StripDebugLogs(string base64code)
        {
            if (string.IsNullOrEmpty(base64code))
            {
                return base64code;
            }

            try
            {
                var code = SecurityHelper.Base64Decoded(base64code);

                // 1. 把 logger.info/warning/error/debug 行替换成同缩进的 pass
                //    P-Fix-EmptyBlock: 整行删除会导致 except/try/if 块体变空 → SyntaxError
                //    用 pass 替换保持块体非空，后续清理多余 pass
                var logRegex = new Regex(@"^([ \t]*)logger\.(info|warning|error|debug)\(.*\)[ \t]*\r?\n", RegexOptions.Multiline);
                code = logRegex.Replace(code, m => $"{m.Groups[1].Value}pass\n");

                // 2. 把单行 print(...) 调用替换成同缩进的 pass（同上原因）
                var printRegex = new Regex(@"^([ \t]*)print\([^\n]*\)[ \t]*\r?\n", RegexOptions.Multiline);
                code = printRegex.Replace(code, m => $"{m.Groups[1].Value}pass\n");

                // 3. 移除 # DEBUG: / # TODO: / # FIXME: 调试注释行（注释删除安全，不影响块体）
                var debugCommentRegex = new Regex(@"^[ \t]*#\s*(DEBUG|TODO|FIXME):[^\n]*\r?\n", RegexOptions.Multiline);
                code = debugCommentRegex.Replace(code, string.Empty);

                // 4. 清理多余空行（连续3个以上换行变成2个）
                code = Regex.Replace(code, @"\n{3,}", "\n\n");

                // 5. P-Fix-RedundantPass: 清理多余的 pass
                //    模式1：pass 后紧跟同一缩进的 pass（保留一个）
                var redundantPassRegex = new Regex(@"^([ \t]*)pass\r?\n([ \t]*)pass\r?\n", RegexOptions.Multiline);
                while (redundantPassRegex.IsMatch(code))
                {
                    code = redundantPassRegex.Replace(code, m => $"{m.Groups[1].Value}pass\n");
                }
                //    模式2：pass 块后紧跟其他代码，pass 是块体唯一内容时保留（不动）

                return SecurityHelper.Base64Encoded(code);
            }
            catch (Exception ex)
            {
                LogHelper.Error($"StripDebugLogs 失败: {ex.Message}", ex);
                return base64code;
            }
        }

        public static Dictionary<string, int> BuildActionToStepNoMap(string testStepCompleteBase64)
        {
            var map = new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase);
            if (string.IsNullOrEmpty(testStepCompleteBase64))
            {
                return map;
            }

            try
            {
                var decoded = SecurityHelper.Base64Decoded(testStepCompleteBase64);
                var testStepObj = Newtonsoft.Json.JsonConvert.DeserializeObject<dynamic>(decoded);
                if (testStepObj?.steps != null)
                {
                    foreach (var step in testStepObj.steps)
                    {
                        int stepNo = (int)step.step_no;
                        string action = (string)step.action;
                        if (stepNo > 0 && !string.IsNullOrEmpty(action) && !map.ContainsKey(action))
                        {
                            map[action] = stepNo;
                        }
                    }
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"BuildActionToStepNoMap 解析 TestStepComplete 失败: {ex.Message}", ex);
            }

            return map;
        }

        /// <summary>
        /// Build a set of step numbers that have dna_id in their IntentHint Target.
        /// Spec: unify-harness-update-flow-and-promote-intenthint Decision 4 — IntentHints
        /// JSON (TestCaseEntity.IntentHints) is the single source of truth for IntentHint
        /// data. TSC no longer contains intent_hint field, so there is no TSC-based
        /// fallback. Empty/null IntentHints → empty set (graceful degradation: DNA steps
        /// are not detected and get locked like normal steps, then re-evaluated at
        /// execution time via DNA registry checkpoint).
        ///
        /// Expected IntentHints JSON format (list of IntentHintEntry):
        /// [{"StepNo": 1, "Action": "...", "Target": {"action": "...", "dna_id": "login_form"}, ...}]
        /// </summary>
        public static HashSet<int> BuildDnaStepNosMapFromIntentHints(string intentHintsJson)
        {
            var set = new HashSet<int>();
            if (string.IsNullOrEmpty(intentHintsJson))
            {
                return set;
            }

            try
            {
                var entries = Newtonsoft.Json.JsonConvert.DeserializeObject<List<Newtonsoft.Json.Linq.JObject>>(intentHintsJson);
                if (entries == null) return set;

                foreach (var entry in entries)
                {
                    int stepNo = entry["StepNo"]?.ToObject<int>() ?? 0;
                    if (stepNo <= 0) continue;

                    var target = entry["Target"];
                    if (target == null) continue;

                    string dnaId = target["dna_id"]?.ToString();
                    if (!string.IsNullOrEmpty(dnaId))
                    {
                        set.Add(stepNo);
                    }
                }
            }
            catch (Exception ex)
            {
                LogHelper.Error($"BuildDnaStepNosMapFromIntentHints 解析 IntentHints 失败: {ex.Message}", ex);
            }

            return set;
        }

        public static int ResolveStepNo(string testSteps, Dictionary<string, int> actionToStepNoMap)
        {
            if (string.IsNullOrEmpty(testSteps))
            {
                return 0;
            }

            int parsedStepNo = ParseStepNoFromText(testSteps);
            if (parsedStepNo > 0)
            {
                return parsedStepNo;
            }

            if (actionToStepNoMap != null && actionToStepNoMap.Count > 0)
            {
                foreach (var kvp in actionToStepNoMap.OrderByDescending(x => x.Key.Length))
                {
                    if (testSteps.IndexOf(kvp.Key, StringComparison.OrdinalIgnoreCase) >= 0)
                    {
                        return kvp.Value;
                    }
                }
            }

            return parsedStepNo;
        }

        public static int ParseStepNoFromText(string testSteps)
        {
            if (string.IsNullOrEmpty(testSteps))
            {
                return 0;
            }

            var match = Regex.Match(testSteps, @"^(\d+)\.");
            if (match.Success && int.TryParse(match.Groups[1].Value, out int stepNo))
            {
                return stepNo;
            }

            return 0;
        }
    }
}
