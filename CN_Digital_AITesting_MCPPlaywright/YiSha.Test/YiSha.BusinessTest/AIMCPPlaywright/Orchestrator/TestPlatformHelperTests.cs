using FluentAssertions;
using Newtonsoft.Json;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// TestPlatformHelper 单元测试：路由解析（ResolveFromEntity）与前端
    /// platform int → TSC 载体键映射（MapInputPlatformToKey）。
    /// TSC 载体形态与生产一致：Base64(JSON)，用 SecurityHelper.Base64Encoded 构造。
    /// </summary>
    [TestFixture]
    public class TestPlatformHelperTests
    {
        private static TestCaseEntity BuildEntity(string tsc, string startUrl)
        {
            return new TestCaseEntity { TestStepComplete = tsc, StartUrl = startUrl };
        }

        /// <summary>P-Appium-PlatformRoute: TSC 顶层 "platform":"app" → 1 (Android/Appium)。</summary>
        [Test]
        public void ResolveFromEntity_TscPlatformApp_ReturnsAndroidKey()
        {
            var tsc = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                platform = "app",
                steps = new[] { new { step_no = 1, action = "Click Admin" } }
            }));

            TestPlatformHelper.ResolveFromEntity(BuildEntity(tsc, null)).Should().Be(1);
        }

        /// <summary>P-Appium-PlatformRoute: TSC 顶层 "platform":"ios" → 2 (iOS/Appium)。</summary>
        [Test]
        public void ResolveFromEntity_TscPlatformIos_ReturnsIosKey()
        {
            var tsc = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                platform = "ios",
                steps = new[] { new { step_no = 1, action = "Click Admin" } }
            }));

            TestPlatformHelper.ResolveFromEntity(BuildEntity(tsc, null)).Should().Be(2);
        }

        /// <summary>P-Appium-PlatformRoute: TSC 顶层 "platform":"web" → 0 (Web/Playwright)。</summary>
        [Test]
        public void ResolveFromEntity_TscPlatformWeb_ReturnsWebKey()
        {
            var tsc = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                platform = "web",
                steps = new[] { new { step_no = 1, action = "Open page" } }
            }));

            TestPlatformHelper.ResolveFromEntity(BuildEntity(tsc, null)).Should().Be(0);
        }

        /// <summary>P-Appium-PlatformRoute: TSC 缺失时 StartUrl "app://" 前缀兜底 → 1。</summary>
        [Test]
        public void ResolveFromEntity_NullTscWithAppSchemeStartUrl_ReturnsAndroidKey()
        {
            TestPlatformHelper.ResolveFromEntity(BuildEntity(null, "app://settings")).Should().Be(1);
        }

        /// <summary>P-Appium-PlatformRoute: TSC 缺失且 StartUrl 非 app:// → 0 (Web)。</summary>
        [Test]
        public void ResolveFromEntity_NullTscWithHttpStartUrl_ReturnsWebKey()
        {
            TestPlatformHelper.ResolveFromEntity(BuildEntity(null, "https://example.com")).Should().Be(0);
        }

        /// <summary>
        /// P-Appium-PlatformRoute: TSC 为非法 base64 / 解码后非 JSON 时必须吞掉异常，
        /// 兜底到 0 (Web)，不得影响路由主流程。
        /// </summary>
        [Test]
        public void ResolveFromEntity_InvalidTsc_DoesNotThrowAndReturnsWebKey()
        {
            /* 非 base64 字符序列：IsBase64String 判定失败 → 按明文 JSON 解析同样失败。
             * 直接调用：若实现抛出异常，测试即失败（同时覆盖"不抛异常"语义）。 */
            var invalidBase64 = "!!!not-a-valid-base64-payload!!!";
            TestPlatformHelper.ResolveFromEntity(BuildEntity(invalidBase64, null)).Should().Be(0);

            /* 合法 base64 但解码结果不是 JSON。 */
            var base64OfNonJson = SecurityHelper.Base64Encoded("this is plain text, not json");
            TestPlatformHelper.ResolveFromEntity(BuildEntity(base64OfNonJson, null)).Should().Be(0);
        }

        /// <summary>
        /// 统一 platform 别名契约：TSC "android"/"mobile" → 1（大小写不敏感）。
        /// 权威别名集见 CMP 仓 project_config.py PLATFORM_APP_ALIASES，
        /// 跨仓一致性由 TestPlatformHelperContractTests 锁定。
        /// </summary>
        [Test]
        public void ResolveFromEntity_TscPlatformAndroidAndMobileAliases_ReturnAndroidKey()
        {
            foreach (var alias in new[] { "android", "ANDROID", "mobile", "Mobile" })
            {
                var tsc = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new { platform = alias }));
                TestPlatformHelper.ResolveFromEntity(BuildEntity(tsc, null)).Should().Be(1,
                    $"alias '{alias}' must route to Android/Appium (1)");
            }
        }

        /// <summary>
        /// 统一 platform 别名契约（对齐 Python is_app_case 行为翻转）：
        /// TSC platform 为非空未知值时不再吞掉 StartUrl "app://" 兜底通道——
        /// switch 落出后继续检查 StartUrl，与 Python "未知值走 app:// 兜底"一致。
        /// </summary>
        [Test]
        public void ResolveFromEntity_TscPlatformUnknownWithAppSchemeStartUrl_FallsThroughToAndroidKey()
        {
            var tsc = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new { platform = "desktop" }));
            TestPlatformHelper.ResolveFromEntity(BuildEntity(tsc, "app://main")).Should().Be(1);
        }

        /// <summary>TSC platform 非空未知值且 StartUrl 非 app:// → 0 (Web)。</summary>
        [Test]
        public void ResolveFromEntity_TscPlatformUnknownWithoutAppScheme_ReturnsWebKey()
        {
            var tsc = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new { platform = "desktop" }));
            TestPlatformHelper.ResolveFromEntity(BuildEntity(tsc, "https://example.com")).Should().Be(0);
        }

        /// <summary>
        /// MapInputPlatformToKey: 前端下拉 1/2=Android 档 → "app"，3/4=iOS 档 → "ios"，
        /// 0=Web/未指定 → null（调用方不注入）。
        /// </summary>
        [Test]
        public void MapInputPlatformToKey_MapsFrontendIntToCarrierKey()
        {
            TestPlatformHelper.MapInputPlatformToKey(1).Should().Be("app");
            TestPlatformHelper.MapInputPlatformToKey(2).Should().Be("app");
            TestPlatformHelper.MapInputPlatformToKey(3).Should().Be("ios");
            TestPlatformHelper.MapInputPlatformToKey(4).Should().Be("ios");
            TestPlatformHelper.MapInputPlatformToKey(0).Should().BeNull();
        }

        /// <summary>
        /// Harness 兜底骨架 TSC（无 platform）覆盖写入时，保留 existing 的 "platform":"app"，
        /// 且保持 incoming 的 Base64 载体形态。
        /// </summary>
        [Test]
        public void PreservePlatformOnOverwrite_SkeletonWithoutPlatform_KeepsExistingKey()
        {
            var existing = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                platform = "app",
                steps = new[] { new { step_no = 1, action = "navigate 'Outlook'", expectation = "home" } }
            }));
            var skeleton = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new
            {
                steps = new[] { new { step_no = 1, action = "navigate 'Outlook' element", expectation = "" } },
                source = "harness_standardize"
            }));

            var result = TestPlatformHelper.PreservePlatformOnOverwrite(existing, skeleton);

            SecurityHelper.IsBase64String(result).Should().BeTrue();
            TestPlatformHelper.TryGetPlatformKey(result).Should().Be("app");
            SecurityHelper.Base64Decoded(result).Should().Contain("navigate 'Outlook' element");
        }

        /// <summary>incoming 自带 platform 键时以 incoming 为准，不被 existing 覆盖。</summary>
        [Test]
        public void PreservePlatformOnOverwrite_IncomingHasPlatform_IncomingWins()
        {
            var existing = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new { platform = "app", steps = new object[0] }));
            var incoming = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new { platform = "ios", steps = new object[0] }));

            TestPlatformHelper.TryGetPlatformKey(
                TestPlatformHelper.PreservePlatformOnOverwrite(existing, incoming)).Should().Be("ios");
        }

        /// <summary>existing 无 platform 键（Web 用例）时 incoming 字节级原样返回。</summary>
        [Test]
        public void PreservePlatformOnOverwrite_ExistingWithoutPlatform_ReturnsIncomingUnchanged()
        {
            var existing = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new { steps = new object[0] }));
            var incoming = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new { steps = new object[0], source = "harness_standardize" }));

            TestPlatformHelper.PreservePlatformOnOverwrite(existing, incoming).Should().Be(incoming);
        }

        /// <summary>existing 为空（新用例）时 incoming 原样返回。</summary>
        [Test]
        public void PreservePlatformOnOverwrite_NoExisting_ReturnsIncomingUnchanged()
        {
            var incoming = SecurityHelper.Base64Encoded(JsonConvert.SerializeObject(new { steps = new object[0] }));

            TestPlatformHelper.PreservePlatformOnOverwrite(null, incoming).Should().Be(incoming);
        }
    }
}
