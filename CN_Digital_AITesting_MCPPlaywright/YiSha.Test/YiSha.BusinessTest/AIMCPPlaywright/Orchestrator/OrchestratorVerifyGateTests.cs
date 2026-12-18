using System.Reflection;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator;

/// <summary>
/// P1.2 — Unit tests for OrchestratorMcpService.ExtractVerifyResult (private static method).
///
/// Tests the verify_result parsing logic in isolation via reflection.
/// No MCP / HTTP / browser dependencies — pure JSON parsing.
/// </summary>
[TestFixture]
public class OrchestratorVerifyGateTests
{
    /// <summary>
    /// Invoke private static method ExtractVerifyResult via reflection.
    /// </summary>
    private JObject InvokeExtractVerifyResult(JObject response)
    {
        var method = typeof(OrchestratorMcpService).GetMethod(
            "ExtractVerifyResult",
            BindingFlags.NonPublic | BindingFlags.Static);
        Assert.IsNotNull(method, "ExtractVerifyResult method not found via reflection");
        return (JObject)method.Invoke(null, new object[] { response });
    }

    private JObject InvokeEnrichVerifyResult(JObject verifyResult, JObject fullResponse)
    {
        var method = typeof(OrchestratorMcpService).GetMethod(
            "EnrichVerifyResult",
            BindingFlags.NonPublic | BindingFlags.Static);
        Assert.IsNotNull(method, "EnrichVerifyResult method not found via reflection");
        return (JObject)method.Invoke(null, new object[] { verifyResult, fullResponse });
    }

    [Test]
    public void Test_VerifyResultOkTrue_WhenTopLevelVerifyOkTrue()
    {
        /* audit_dom 返回顶层 verify_result.ok=true */
        var response = new JObject
        {
            ["status"] = "passed",
            ["verify_result"] = new JObject
            {
                ["ok"] = true,
                ["reason"] = "verified",
                ["current_url"] = "https://intune.microsoft.com/#view/DevicesWindowsMenu"
            },
            ["browser_id"] = "test-rg"
        };

        var result = InvokeExtractVerifyResult(response);

        Assert.IsTrue(result["ok"]?.Value<bool>());
        Assert.AreEqual("verified", result["reason"]?.ToString());
    }

    [Test]
    public void Test_VerifyResultOkFalse_WhenUrlMismatch()
    {
        /* audit_dom 返回顶层 verify_result.ok=false, reason=url_mismatch
         * 模拟 policyAnalyticsReport 误跳转场景 */
        var response = new JObject
        {
            ["status"] = "failed",
            ["verify_result"] = new JObject
            {
                ["ok"] = false,
                ["reason"] = "url_mismatch",
                ["current_url"] = "https://intune.microsoft.com/#view/Microsoft_Intune_DeviceSettings/DevicesWindowsMenu/~/policyAnalyticsReport",
                ["expected_url_substring"] = "DevicesWindowsMenu"
            },
            ["browser_id"] = "test-rg"
        };

        var result = InvokeExtractVerifyResult(response);

        Assert.IsFalse(result["ok"]?.Value<bool>());
        Assert.AreEqual("url_mismatch", result["reason"]?.ToString());
        StringAssert.Contains("policyAnalyticsReport", result["current_url"]?.ToString() ?? "");
    }

    [Test]
    public void Test_VerifyResultOkFalse_WhenEmptyDom()
    {
        /* audit_dom 返回 verify_result.ok=false, reason=empty_dom */
        var response = new JObject
        {
            ["status"] = "failed",
            ["verify_result"] = new JObject
            {
                ["ok"] = false,
                ["reason"] = "empty_dom",
                ["current_url"] = "https://intune.microsoft.com/#home"
            }
        };

        var result = InvokeExtractVerifyResult(response);

        Assert.IsFalse(result["ok"]?.Value<bool>());
        Assert.AreEqual("empty_dom", result["reason"]?.ToString());
    }

    [Test]
    public void Test_VerifyResultParsesFromInnerResultContent()
    {
        /* MCP 协议包装：result.content[0].text 是 JSON 字符串 */
        var innerJson = new JObject
        {
            ["status"] = "passed",
            ["verify_result"] = new JObject { ["ok"] = true, ["reason"] = "verified" }
        }.ToString();

        var response = new JObject
        {
            ["result"] = new JObject
            {
                ["content"] = new JArray
                {
                    new JObject { ["type"] = "text", ["text"] = innerJson }
                }
            }
        };

        var result = InvokeExtractVerifyResult(response);

        Assert.IsTrue(result["ok"]?.Value<bool>());
        Assert.AreEqual("verified", result["reason"]?.ToString());
    }

    [Test]
    public void Test_VerifyResultSkipsGate_WhenNoVerifyField()
    {
        /* 旧版 audit_dom 没有 verify_result 字段 → ok=true（向后兼容，跳过 gate）
         * 需要有 result.content JSON 才进入路径 2，发现 innerParsed 没有 verify_result 字段 */
        var innerJson = new JObject
        {
            ["status"] = "success",
            ["summary"] = new JObject { ["page_info"] = new JObject { ["url"] = "x" } }
        }.ToString();

        var response = new JObject
        {
            ["result"] = new JObject
            {
                ["content"] = new JArray
                {
                    new JObject { ["type"] = "text", ["text"] = innerJson }
                }
            }
        };

        var result = InvokeExtractVerifyResult(response);

        Assert.IsTrue(result["ok"]?.Value<bool>());
        Assert.AreEqual("no_verify_field", result["reason"]?.ToString());
    }

    [Test]
    public void Test_VerifyResultSkipsGate_WhenResponseMissingVerifyResult()
    {
        /* 完全没有 verify_result 字段 → ok=true, reason=verify_result_missing */
        var response = new JObject { ["status"] = "success" };

        var result = InvokeExtractVerifyResult(response);

        Assert.IsTrue(result["ok"]?.Value<bool>());
        Assert.AreEqual("verify_result_missing", result["reason"]?.ToString());
    }

    [Test]
    public void Test_VerifyResultFailOpen_WhenNonJsonContent()
    {
        /* content 不是 JSON → 跳过路径 2，进入路径 3 → verify_result_missing (fail-open) */
        var response = new JObject
        {
            ["result"] = new JObject
            {
                ["content"] = new JArray
                {
                    new JObject { ["type"] = "text", ["text"] = "not json" }
                }
            }
        };

        var result = InvokeExtractVerifyResult(response);

        Assert.IsTrue(result["ok"]?.Value<bool>());
    }

    [Test]
    public void Test_EnrichVerifyResult_AttachesSummary_WhenMissing()
    {
        /* verify_result 没有 summary 字段，但 fullResponse 有 → 注入 */
        var verifyResult = new JObject { ["ok"] = true, ["reason"] = "verified" };
        var fullResponse = new JObject
        {
            ["summary"] = new JObject { ["page_info"] = new JObject { ["url"] = "https://x.com" } }
        };

        var result = InvokeEnrichVerifyResult(verifyResult, fullResponse);

        Assert.IsNotNull(result["summary"]);
        Assert.AreEqual("https://x.com", result["summary"]?["page_info"]?["url"]?.ToString());
    }

    [Test]
    public void Test_EnrichVerifyResult_DoesNotOverride_WhenSummaryPresent()
    {
        /* verify_result 已有 summary → 不覆盖 */
        var existingSummary = new JObject { ["page_info"] = new JObject { ["url"] = "existing" } };
        var verifyResult = new JObject
        {
            ["ok"] = true,
            ["reason"] = "verified",
            ["summary"] = existingSummary
        };
        var fullResponse = new JObject
        {
            ["summary"] = new JObject { ["page_info"] = new JObject { ["url"] = "should_not_override" } }
        };

        var result = InvokeEnrichVerifyResult(verifyResult, fullResponse);

        Assert.AreEqual("existing", result["summary"]?["page_info"]?["url"]?.ToString());
    }

    [Test]
    public void Test_EnrichVerifyResult_FindsSummaryInResultInner()
    {
        /* summary 在 result.summary 内层（execute_script 返回结构） */
        var verifyResult = new JObject { ["ok"] = true, ["reason"] = "verified" };
        var fullResponse = new JObject
        {
            ["result"] = new JObject
            {
                ["summary"] = new JObject { ["page_info"] = new JObject { ["url"] = "from_result" } }
            }
        };

        var result = InvokeEnrichVerifyResult(verifyResult, fullResponse);

        Assert.IsNotNull(result["summary"]);
        Assert.AreEqual("from_result", result["summary"]?["page_info"]?["url"]?.ToString());
    }

    [Test]
    public void Test_VerifyGateSimulatesRealPolicyAnalyticsReportScenario()
    {
        /* End-to-end: 模拟真实 case policyAnalyticsReport 场景
         * LLM 误点 → URL 跳到 policyAnalyticsReport → audit_dom 返回 verify_result.ok=false
         * Orchestrator 应识别并 abort case */
        var response = new JObject
        {
            ["status"] = "failed",
            ["verify_result"] = new JObject
            {
                ["ok"] = false,
                ["reason"] = "url_mismatch",
                ["current_url"] = "https://intune.microsoft.com/#view/Microsoft_Intune_DeviceSettings/DevicesWindowsMenu/~/policyAnalyticsReport",
                ["expected_url_substring"] = "DevicesWindowsMenu"
            },
            ["result"] = new JObject
            {
                ["status"] = "success",
                ["summary"] = new JObject
                {
                    ["page_info"] = new JObject
                    {
                        ["url"] = "https://intune.microsoft.com/#view/.../policyAnalyticsReport",
                        ["title"] = "Windows - Microsoft Intune admin center"
                    },
                    ["selectors"] = new JObject
                    {
                        ["el-select"] = 0,
                        ["el-select-dropdown"] = 0,
                        ["ant-select"] = 0,
                        ["el-table"] = 0
                    }
                }
            },
            ["browser_id"] = "test-rg"
        };

        var result = InvokeExtractVerifyResult(response);

        /* Gate 触发：ok=false */
        Assert.IsFalse(result["ok"]?.Value<bool>());
        Assert.AreEqual("url_mismatch", result["reason"]?.ToString());

        /* summary 也应被注入（来自 result.summary） */
        Assert.IsNotNull(result["summary"]);
    }
}
