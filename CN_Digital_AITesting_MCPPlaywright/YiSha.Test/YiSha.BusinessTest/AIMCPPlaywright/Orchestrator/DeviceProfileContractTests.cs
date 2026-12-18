using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using FluentAssertions;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// 跨仓 device_profile 键集契约锁（appium-device-routing-by-role-design §4.2）。
    ///
    /// CMP 仓 src/appium_server/device_profile.py 的 DEVICE_PROFILE_KEYS（frozenset）
    /// 是 device_profile 键集闭集的唯一权威源（Python parse_device_profile 白名单）。
    /// 本测试跨仓正则解析该字面量，断言与 C# OrchestratorStepExecutor.DeviceProfileWireKeys
    /// （intent 注入键数组）完全一致，并锁 snake_case 映射表完整性
    /// （MapToWireFormat 值域覆盖闭集全键）。任一侧增删键即红。
    ///
    /// 模式仿 TestPlatformHelperContractTests：找不到跨仓文件 → Inconclusive。
    /// Python 侧字面量书写形式受 device_profile.py 内注释约束（勿改字面量风格）。
    /// </summary>
    [TestFixture]
    public class DeviceProfileContractTests
    {
        private static string FindDeviceProfilePy()
        {
            var candidates = new[]
            {
                // From bin/Debug/net8.0 → up to repo root → into Python project
                Path.GetFullPath(Path.Combine(
                    TestContext.CurrentContext.TestDirectory,
                    "..", "..", "..", "..", "..",
                    "CN_Digital_AITesting_MCPPlaywrightCMP",
                    "src", "appium_server", "device_profile.py")),
                // Already at repo root
                Path.GetFullPath(Path.Combine(
                    TestContext.CurrentContext.TestDirectory,
                    "..", "..", "..", "..", "..", "..",
                    "CN_Digital_AITesting_MCPPlaywrightCMP",
                    "src", "appium_server", "device_profile.py")),
            };
            foreach (var path in candidates)
            {
                if (File.Exists(path)) return path;
            }
            return null;
        }

        /// <summary>
        /// 元素级提取 frozenset 字面量：DEVICE_PROFILE_KEYS = frozenset({...}) →
        /// ["server_url", ...]。常量缺失或组体提取不到元素即 Fail（契约块被删/
        /// 重排必须显式暴露，不许静默通过）。
        /// </summary>
        private static List<string> ExtractDeviceProfileKeys(string source)
        {
            var match = Regex.Match(source, @"DEVICE_PROFILE_KEYS\s*=\s*frozenset\(\{([^}]*)\}\)");
            match.Success.Should().BeTrue(
                "DEVICE_PROFILE_KEYS frozenset not found in device_profile.py — " +
                "the device_profile key-set contract block was removed or reformatted");
            var items = Regex.Matches(match.Groups[1].Value, "\"([a-z_]+)\"")
                .Select(m => m.Groups[1].Value)
                .ToList();
            items.Should().NotBeEmpty("DEVICE_PROFILE_KEYS must list at least one key");
            return items;
        }

        [Test]
        public void CSharp_WireKeys_Match_Python_DeviceProfileKeys_Contract()
        {
            var path = FindDeviceProfilePy();
            if (path == null)
            {
                Assert.Inconclusive(
                    "device_profile.py not found (cross-repo layout missing). " +
                    "device_profile key-set contract check skipped.");
                return;
            }

            var pythonKeys = ExtractDeviceProfileKeys(File.ReadAllText(path));
            var csharpKeys = OrchestratorStepExecutor.DeviceProfileWireKeys;

            /* 键集闭集：双侧逐元素一致（增删任一键即失败）。 */
            csharpKeys.Should().BeEquivalentTo(pythonKeys,
                "device_profile is a closed key-set locked on both sides (§4.2) — " +
                "any drift between C# injection keys and Python DEVICE_PROFILE_KEYS must fail");
        }

        [Test]
        public void MapToWireFormat_Covers_The_Closed_KeySet_Exactly()
        {
            /* camelCase 全键输入 → snake_case 线格式输出键集必须与闭集完全一致：
             * 无遗漏（缺键 → Python 侧收不到）、无多余（多余键 → 白名单外漂移）。 */
            var camel = JObject.FromObject(new
            {
                serverUrl = "http://127.0.0.1:4733",
                udid = "emulator-5554",
                deviceName = "Pixel 7",
                platformVersion = "14",
                appPackage = "com.example.app",
                extraCapabilities = "{\"noReset\":true}"
            });

            var wire = OrchestratorStepExecutor.MapToWireFormat(camel);

            wire.Properties().Select(p => p.Name).Should().BeEquivalentTo(
                OrchestratorStepExecutor.DeviceProfileWireKeys,
                "the snake_case mapping table must cover the closed key set exactly — " +
                "no missing key, no extra key (§4.2 contract table)");
        }
    }

    /// <summary>
    /// P-Role-DeviceRoute 组装/注入纯函数单测（appium-device-routing-by-role-design §4.1）：
    /// OrchestratorEngine.BuildDeviceProfile / ExtractStartUrlAppPackage、
    /// OrchestratorStepExecutor.MapToWireFormat / InjectDeviceProfileIntoIntentJson。
    /// 重点：StartUrl case 级包覆盖优先、无配置 null、extraCapabilities 原文透传、
    /// Web 平台逐字节 diff=0。
    /// </summary>
    [TestFixture]
    public class DeviceProfileBuildTests
    {
        private static TestCaseDeviceConfigEntity MakeConfig() => new TestCaseDeviceConfigEntity
        {
            RoleId = "role-a",
            AppiumServerUrl = "http://127.0.0.1:4733",
            DeviceUdid = "emulator-5554",
            DeviceName = "Pixel 7",
            PlatformVersion = "14",
            DefaultAppPackage = "com.role.default",
            ExtraCapabilitiesJson = "{\"noReset\":true}"
        };

        private static string Base64Profile(object camelProfile)
        {
            return SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(camelProfile));
        }

        // ── ExtractStartUrlAppPackage ──────────────────────────────────────────

        [Test]
        public void ExtractStartUrlAppPackage_NullCase_NonAppUrl_OrEmptyPackage_ReturnsNull()
        {
            OrchestratorEngine.ExtractStartUrlAppPackage(null).Should().BeNull();
            OrchestratorEngine.ExtractStartUrlAppPackage(new TestCaseEntity()).Should().BeNull();
            OrchestratorEngine.ExtractStartUrlAppPackage(
                new TestCaseEntity { StartUrl = "https://example.com/login" }).Should().BeNull();
            OrchestratorEngine.ExtractStartUrlAppPackage(
                new TestCaseEntity { StartUrl = "app://" }).Should().BeNull();
        }

        [Test]
        public void ExtractStartUrlAppPackage_PrefixCaseInsensitive_PreservesPackageCase()
        {
            /* 前缀判定与 TestPlatformHelper.ResolveFromEntity 同语义（OrdinalIgnoreCase），
             * 包名大小写按 URL 实际值保留。 */
            OrchestratorEngine.ExtractStartUrlAppPackage(
                new TestCaseEntity { StartUrl = "app://Com.Example.App" })
                .Should().Be("Com.Example.App");
            OrchestratorEngine.ExtractStartUrlAppPackage(
                new TestCaseEntity { StartUrl = "APP://com.case.app" })
                .Should().Be("com.case.app");
        }

        // ── BuildDeviceProfile ─────────────────────────────────────────────────

        [Test]
        public void BuildDeviceProfile_NullInputs_ReturnsNull()
        {
            OrchestratorEngine.BuildDeviceProfile(null, MakeConfig()).Should().BeNull();
            OrchestratorEngine.BuildDeviceProfile(new TestCaseEntity(), null).Should().BeNull();
        }

        [Test]
        public void BuildDeviceProfile_StartUrlOverride_Wins_Over_RoleDefault()
        {
            var tc = new TestCaseEntity { StartUrl = "app://com.case.app" };
            var cfg = MakeConfig(); // DefaultAppPackage = com.role.default

            var profile = JObject.FromObject(OrchestratorEngine.BuildDeviceProfile(tc, cfg));

            ((string)profile["appPackage"]).Should().Be("com.case.app",
                "case-level StartUrl app://<pkg> must override the Role-level default (§6 matrix)");
        }

        [Test]
        public void BuildDeviceProfile_NonAppStartUrl_Falls_Back_To_RoleDefault()
        {
            var tc = new TestCaseEntity { StartUrl = "https://example.com" };
            var cfg = MakeConfig();

            var profile = JObject.FromObject(OrchestratorEngine.BuildDeviceProfile(tc, cfg));

            ((string)profile["appPackage"]).Should().Be("com.role.default");
        }

        [Test]
        public void BuildDeviceProfile_Maps_Config_Fields_And_Passes_ExtraCapabilities_Through()
        {
            var tc = new TestCaseEntity();
            var cfg = MakeConfig();

            var profile = JObject.FromObject(OrchestratorEngine.BuildDeviceProfile(tc, cfg));

            ((string)profile["serverUrl"]).Should().Be("http://127.0.0.1:4733");
            ((string)profile["udid"]).Should().Be("emulator-5554");
            ((string)profile["deviceName"]).Should().Be("Pixel 7");
            ((string)profile["platformVersion"]).Should().Be("14");
            /* extraCapabilities：JSON object 原文透传（§4.2 — C# 侧不解释其内容） */
            ((string)profile["extraCapabilities"]).Should().Be("{\"noReset\":true}");

            /* 可空字段 → null 值键（Python 侧按 falsy 跳过，等价缺省） */
            cfg.DeviceUdid = null;
            var nullable = JObject.FromObject(OrchestratorEngine.BuildDeviceProfile(tc, cfg));
            nullable["udid"].Type.Should().Be(JTokenType.Null);
        }

        // ── MapToWireFormat ────────────────────────────────────────────────────

        [Test]
        public void MapToWireFormat_Maps_CamelCase_To_SnakeCase_And_Drops_Unknown_Keys()
        {
            var camel = JObject.FromObject(new
            {
                serverUrl = "http://s",
                deviceName = "d",
                bogusKey = "should-drop"
            });

            var wire = OrchestratorStepExecutor.MapToWireFormat(camel);

            wire["server_url"].Should().NotBeNull();
            wire["device_name"].Should().NotBeNull();
            wire.Properties().Select(p => p.Name).Should().NotContain("bogusKey",
                "keys outside the closed whitelist must be dropped (§4.2, same as Python parse_device_profile)");
            wire.Properties().Select(p => p.Name).Should().NotContain("serverUrl");
        }

        // ── InjectDeviceProfileIntoIntentJson ──────────────────────────────────

        [Test]
        public void Inject_WebPlatform_Returns_Input_ByteIdentical()
        {
            var intent = "{\"action\":\"click\",\"platform\":1}";
            var payload = Base64Profile(new { serverUrl = "http://s" });

            OrchestratorStepExecutor.InjectDeviceProfileIntoIntentJson(intent, 0, payload)
                .Should().Be(intent, "Web case (platform=0) must never get device_profile — byte-identical");
        }

        [Test]
        public void Inject_NoProfile_Returns_Input_ByteIdentical()
        {
            var intent = "{\"action\":\"click\",\"platform\":1}";

            OrchestratorStepExecutor.InjectDeviceProfileIntoIntentJson(intent, 1, null)
                .Should().Be(intent);
            OrchestratorStepExecutor.InjectDeviceProfileIntoIntentJson(intent, 1, "")
                .Should().Be(intent);
        }

        [Test]
        public void Inject_Injects_SnakeCase_Wire_Format_Under_Device_Profile_Key()
        {
            var intent = "{\"action\":\"click\"}";
            var payload = Base64Profile(new
            {
                serverUrl = "http://127.0.0.1:4733",
                udid = "emulator-5554",
                deviceName = "Pixel 7",
                platformVersion = "14",
                appPackage = "com.case.app",
                extraCapabilities = "{\"noReset\":true}"
            });

            var output = OrchestratorStepExecutor.InjectDeviceProfileIntoIntentJson(intent, 1, payload);
            var parsed = JObject.Parse(output);
            var wire = (JObject)parsed["device_profile"];
            wire.Should().NotBeNull();

            ((string)wire["server_url"]).Should().Be("http://127.0.0.1:4733");
            ((string)wire["udid"]).Should().Be("emulator-5554");
            ((string)wire["device_name"]).Should().Be("Pixel 7");
            ((string)wire["platform_version"]).Should().Be("14");
            ((string)wire["app_package"]).Should().Be("com.case.app");
            ((string)wire["extra_capabilities"]).Should().Be("{\"noReset\":true}");
            /* 不得残留 camelCase 键 */
            wire.Properties().Select(p => p.Name).Should().NotContain("serverUrl");
            /* 键集 ⊆ 闭集 */
            wire.Properties().Select(p => p.Name).Should().BeSubsetOf(
                OrchestratorStepExecutor.DeviceProfileWireKeys);
        }

        [Test]
        public void Inject_Existing_Device_Profile_Key_Is_Not_Overridden()
        {
            var intent = "{\"action\":\"click\",\"device_profile\":{\"server_url\":\"http://kept\"}}";
            var payload = Base64Profile(new { serverUrl = "http://new" });

            OrchestratorStepExecutor.InjectDeviceProfileIntoIntentJson(intent, 1, payload)
                .Should().Be(intent, "an existing device_profile key must be kept (idempotent injector)");
        }

        [Test]
        public void Inject_Malformed_Payload_Returns_Original()
        {
            var intent = "{\"action\":\"click\"}";

            OrchestratorStepExecutor.InjectDeviceProfileIntoIntentJson(intent, 1, "not-base64!!!")
                .Should().Be(intent, "malformed payload degrades to the original intent (default chain)");
        }
    }
}
