using System;
using System.Collections.Generic;
using System.Linq;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// P0-HealRouter: 步骤执行前的简化 DOM 信号（内存传递，不写 DB）。
    /// 用于 HealRouter 分类失败根因，决定走 AutoHeal / LMSL-ReRoute / DefaultRetry。
    /// 
    /// 数据来源：
    ///   1. 复用 Step N 成功后的 McpVerifyPage audit_dom summary（== Step N+1 的前置状态）
    ///   2. Step 1 边界：执行前快速采集一次（&lt; 300ms）
    /// 
    /// 设计原则：够用就行，主力 audit_dom 仍是 fail 后的完整采集 + DB 写入。
    /// </summary>
    public class HealSignal
    {
        public bool HasModal { get; set; }
        public List<string> ModalButtons { get; set; } = new List<string>();
        public bool HasForm { get; set; }
        public List<string> FormButtons { get; set; } = new List<string>();
        public int AntSelectCount { get; set; }
        public int AntSelectDropdownOpenCount { get; set; }
        public int ElSelectCount { get; set; }
        public int ElSelectDropdownOpenCount { get; set; }
        public int SkeletonCount { get; set; }
        public int SpinnerCount { get; set; }
        public int TableCount { get; set; }
        public List<string> MenuItems { get; set; } = new List<string>();
        public List<string> VisibleButtons { get; set; } = new List<string>();
        public string PageUrl { get; set; }
        public DateTime CapturedAt { get; set; } = DateTime.Now;

        /// <summary>
        /// P1-CorrectType: 卡片式选择项计数（Flow Create Translation Task 高级设置）。
        /// DOM: &lt;div class="recommended-item recommended-item-selected"&gt;
        /// 选中状态：class 包含 recommended-item-selected（不是 input.checked）
        /// 用途：HealRouter 规则 9 判断 type=checkbox 错误时纠正为 card
        /// </summary>
        public int RecommendedItemCount { get; set; }

        /// <summary>AntDesign checkbox 计数（label.ant-checkbox-wrapper）</summary>
        public int AntCheckboxCount { get; set; }

        /// <summary>AntDesign switch 计数（button.ant-switch）</summary>
        public int AntSwitchCount { get; set; }

        /// <summary>
        /// 从 audit_dom 的 summary JSON 提取简化版 HealSignal。
        /// 复用 McpVerifyPage 已采集的 summary，避免重复采集。
        /// </summary>
        public static HealSignal ExtractFromAuditSummary(JObject summary)
        {
            if (summary == null) return null;
            try
            {
                var signal = new HealSignal();

                /* 页面 URL */
                signal.PageUrl = summary["page_info"]?["url"]?.ToString() ?? "";

                /* selectors 计数（兼容 inline JS / scan_engine 两种格式） */
                var selectors = summary["selectors"] as JObject;
                var intuneFrameworkCounts = summary["intune_framework_counts"] as JObject;
                if (selectors == null && intuneFrameworkCounts != null)
                    selectors = intuneFrameworkCounts["static_counts"] as JObject;
                if (selectors != null)
                {
                    signal.AntSelectCount = selectors["ant-select"]?.Value<int>() ?? 0;
                    signal.AntSelectDropdownOpenCount = selectors["ant-select-dropdown"]?.Value<int>() ?? 0;
                    signal.ElSelectCount = selectors["el-select"]?.Value<int>() ?? 0;
                    signal.ElSelectDropdownOpenCount = selectors["el-select-dropdown"]?.Value<int>() ?? 0;
                    signal.SkeletonCount = selectors["skeleton-box"]?.Value<int>() ?? 0;
                    signal.SpinnerCount = selectors["ms-Spinner"]?.Value<int>() ?? 0;

                    int antTable = selectors["ant-table"]?.Value<int>() ?? 0;
                    int elTable = selectors["el-table"]?.Value<int>() ?? 0;
                    int msDetailsList = selectors["ms-DetailsList"]?.Value<int>() ?? 0;
                    int proListTable = selectors["pro-list-table"]?.Value<int>() ?? 0;
                    signal.TableCount = antTable + elTable + msDetailsList + proListTable;

                    /* P1-CorrectType: 采集卡片/checkbox/switch 计数 */
                    signal.RecommendedItemCount = selectors["recommended-item"]?.Value<int>() ?? 0;
                    signal.AntCheckboxCount = selectors["ant-checkbox-wrapper"]?.Value<int>() ?? 0;
                    signal.AntSwitchCount = selectors["ant-switch"]?.Value<int>() ?? 0;
                }

                /* modals 信息（关键：让 HealRouter 判断按钮是否在 modal 里） */
                var modals = summary["modals"] as JArray;
                if (modals != null && modals.Count > 0)
                {
                    signal.HasModal = true;
                    /* 提取 modal 内的按钮文本 */
                    foreach (var modal in modals.Take(3))
                    {
                        var modalButtons = modal["buttons"] as JArray;
                        if (modalButtons != null)
                        {
                            foreach (var btn in modalButtons.Take(10))
                            {
                                var text = btn["text"]?.ToString()?.Trim();
                                if (!string.IsNullOrEmpty(text))
                                    signal.ModalButtons.Add(text);
                            }
                        }
                    }
                }

                /* forms 信息 */
                var forms = summary["forms"] as JArray;
                if (forms != null && forms.Count > 0)
                {
                    signal.HasForm = true;
                    foreach (var form in forms.Take(3))
                    {
                        var formButtons = form["buttons"] as JArray;
                        if (formButtons != null)
                        {
                            foreach (var btn in formButtons.Take(10))
                            {
                                var text = btn["text"]?.ToString()?.Trim();
                                if (!string.IsNullOrEmpty(text))
                                    signal.FormButtons.Add(text);
                            }
                        }
                    }
                }

                /* 菜单项 */
                var menuItems = summary["menu_items"] as JArray;
                if (menuItems != null)
                {
                    signal.MenuItems = menuItems
                        .Take(10)
                        .Select(m => m["text"]?.ToString())
                        .Where(t => !string.IsNullOrEmpty(t))
                        .ToList();
                }

                /* 可见按钮 */
                var buttons = summary["buttons"] as JArray;
                if (buttons != null)
                {
                    signal.VisibleButtons = buttons
                        .Take(20)
                        .Select(b => b["text"]?.ToString()?.Trim())
                        .Where(t => !string.IsNullOrEmpty(t))
                        .ToList();
                }

                return signal;
            }
            catch
            {
                return null;
            }
        }

        /// <summary>
        /// 快速诊断摘要，用于日志输出。
        /// </summary>
        public string ToDiagString()
        {
            return $"HasModal={HasModal}(btns={ModalButtons.Count}), HasForm={HasForm}, " +
                   $"AntSelect={AntSelectCount}/{AntSelectDropdownOpenCount}, " +
                   $"Skeleton={SkeletonCount}, Spinner={SpinnerCount}, Table={TableCount}, " +
                   $"Recommended={RecommendedItemCount}, AntCheckbox={AntCheckboxCount}, AntSwitch={AntSwitchCount}, " +
                   $"MenuItems={MenuItems.Count}, VisibleButtons={VisibleButtons.Count}, Url={PageUrl}";
        }
    }
}
