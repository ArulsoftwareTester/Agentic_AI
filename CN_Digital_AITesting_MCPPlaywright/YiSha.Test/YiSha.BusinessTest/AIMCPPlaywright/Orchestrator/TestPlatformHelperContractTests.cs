using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using FluentAssertions;
using Newtonsoft.Json;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// 跨仓 platform 别名契约锁（unify-platform-alias-contract）。
    ///
    /// CMP 仓 scripts/semantic_harness/_00_config/project_config.py 的
    /// PLATFORM_WEB_ALIASES / PLATFORM_APP_ALIASES / PLATFORM_IOS_ALIASES 是
    /// platform 字符串载体的唯一权威别名源（Python 8 处消费点全部经
    /// resolve_platform_value 消费）。本测试跨仓解析这三个常量，断言 C#
    /// TestPlatformHelper.ResolveFromEntity 对每个别名的路由值与之同构：
    /// web → 0、app 族 → 1、ios → 2。任一端增删别名即失败。
    ///
    /// 模式仿 IntentHintSchemaTests.Category M：找不到跨仓文件 → Inconclusive；
    /// 常量书写形式受 project_config.py 内注释约束（勿改字面量风格）。
    /// </summary>
    [TestFixture]
    public class TestPlatformHelperContractTests
    {
        private static string FindProjectConfigPy()
        {
            var candidates = new[]
            {
                // From bin/Debug/net8.0 → up to repo root → into Python project
                Path.GetFullPath(Path.Combine(
                    TestContext.CurrentContext.TestDirectory,
                    "..", "..", "..", "..", "..",
                    "CN_Digital_AITesting_MCPPlaywrightCMP",
                    "scripts", "semantic_harness", "_00_config", "project_config.py")),
                // Already at repo root
                Path.GetFullPath(Path.Combine(
                    TestContext.CurrentContext.TestDirectory,
                    "..", "..", "..", "..", "..", "..",
                    "CN_Digital_AITesting_MCPPlaywrightCMP",
                    "scripts", "semantic_harness", "_00_config", "project_config.py")),
            };
            foreach (var path in candidates)
            {
                if (File.Exists(path)) return path;
            }
            return null;
        }

        /// <summary>
        /// 元素级提取元组字面量：PLATFORM_APP_ALIASES = ("app", "android", "mobile")
        /// → ["app", "android", "mobile"]。常量缺失或组体提取不到元素即 Fail
        /// （契约块被删/重排必须显式暴露，不许静默通过）。
        /// </summary>
        private static List<string> ExtractAliases(string source, string constantName)
        {
            var match = Regex.Match(source, constantName + @"\s*=\s*\(([^)]*)\)");
            match.Success.Should().BeTrue(
                $"constant '{constantName}' not found in project_config.py — " +
                "the platform alias contract block was removed or reformatted");
            var items = Regex.Matches(match.Groups[1].Value, "[\"']([a-z]+)[\"']")
                .Select(m => m.Groups[1].Value)
                .ToList();
            items.Should().NotBeEmpty(
                $"constant '{constantName}' must list at least one alias");
            return items;
        }

        private static int ResolveViaTsc(string platform)
        {
            var tsc = SecurityHelper.Base64Encoded(
                JsonConvert.SerializeObject(new { platform }));
            return TestPlatformHelper.ResolveFromEntity(
                new TestCaseEntity { TestStepComplete = tsc, StartUrl = null });
        }

        [Test]
        public void CSharp_Alias_Routing_Matches_Python_Contract_Constants()
        {
            var path = FindProjectConfigPy();
            if (path == null)
            {
                Assert.Inconclusive(
                    "project_config.py not found (cross-repo layout missing). " +
                    "Platform alias contract check skipped.");
                return;
            }

            var source = File.ReadAllText(path);
            var webAliases = ExtractAliases(source, "PLATFORM_WEB_ALIASES");
            var appAliases = ExtractAliases(source, "PLATFORM_APP_ALIASES");
            var iosAliases = ExtractAliases(source, "PLATFORM_IOS_ALIASES");

            /* 防御提取噪声：全部别名必须属于已知平台词表。 */
            var knownValues = new HashSet<string> { "web", "app", "android", "ios", "mobile" };
            foreach (var alias in webAliases.Concat(appAliases).Concat(iosAliases))
            {
                knownValues.Should().Contain(alias,
                    "extracted alias '{0}' is outside the known platform vocabulary", alias);
            }

            /* 路由同构断言：每个别名 → C# 路由 int 与契约一致。 */
            foreach (var alias in webAliases)
            {
                ResolveViaTsc(alias).Should().Be(0,
                    "web alias '{0}' must route to Web (0)", alias);
            }
            foreach (var alias in appAliases)
            {
                ResolveViaTsc(alias).Should().Be(1,
                    "android alias '{0}' must route to Android/Appium (1)", alias);
            }
            foreach (var alias in iosAliases)
            {
                ResolveViaTsc(alias).Should().Be(2,
                    "ios alias '{0}' must route to iOS/Appium (2)", alias);
            }

            /* 契约完整性：三组各含 canonical 值（组空/被清空即失败）。 */
            webAliases.Should().Contain("web");
            appAliases.Should().Contain("app");
            iosAliases.Should().Contain("ios");
        }
    }
}
