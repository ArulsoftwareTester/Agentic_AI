using System;
using Newtonsoft.Json.Linq;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Util;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// TestPlatformHelper - 测试平台（web/app/ios）路由解析与 TSC JSON 顶层 "platform" 键读写
    ///
    /// 【设计目的】UI 手工创建/编辑 App 用例时 platform 此前在 C# API 边界即丢失，执行时
    /// OrchestratorEngine.ResolveTestPlatform 只能兜底到 0（Web/Playwright），导致用例被
    /// 错误路由。本类将 platform 的解析与注入逻辑收敛为单一来源（零 DB 加列，载体为
    /// TestStepComplete JSON 顶层 "platform" 键，与 Python harness 载体约定一致）。
    /// 【核心功能】- ResolveFromEntity: 双通道解析路由平台（TSC platform 字段 > StartUrl app:// 兜底）
    ///             - MapInputPlatformToKey: 前端 platform int (0-4) → TSC 载体键值
    ///             - TryGetPlatformKey / PreservePlatformKey: 各 TSC 重写点的键保留
    /// 【使用场景】- OrchestratorEngine 路由派生；TestCaseController 创建/更新注入；
    ///              TestStepSaveMergeHelper / WriteBackBLL / SyncVariablesFromSteps 重写保留
    /// </summary>
    public static class TestPlatformHelper
    {
        /// <summary>
        /// 从 TestCaseEntity 解析路由平台。P-Appium-PlatformRoute:
        /// 0=Web/Playwright, 1=Android/Appium, 2=iOS/Appium。
        /// 与 Python is_app_case() 双通道检测一致：优先 TestStepComplete JSON 顶层 "platform"
        /// 字符串（"ios"→2；"app"/"android"/"mobile"→1；"web"→0），其次 StartUrl "app://"
        /// 前缀兜底→1。未知/缺失 → 0 (Web)。全 try/catch 包裹，永不抛出。
        /// </summary>
        public static int ResolveFromEntity(TestCaseEntity tc)
        {
            if (tc == null) return 0;

            /* Primary: top-level "platform" in TestStepComplete JSON. TSC is stored
             * Base64-encoded by harness case_importer (build_test_step_complete), so
             * decode first — same IsBase64String/Base64Decoded pattern as the P4
             * validation block. Plain-JSON TSC (post-standardize) parses directly. */
            try
            {
                var tsc = tc.TestStepComplete;
                if (!string.IsNullOrEmpty(tsc))
                {
                    var json = SecurityHelper.IsBase64String(tsc)
                        ? SecurityHelper.Base64Decoded(tsc)
                        : tsc;
                    var parsed = JObject.Parse(json);
                    var platform = (parsed["platform"]?.ToString() ?? "").Trim().ToLowerInvariant();
                    switch (platform)
                    {
                        case "ios":
                            return 2;
                        case "app":
                        case "android":
                        case "mobile": /* is_app_case() app alias */
                            return 1;
                        case "web":
                            return 0;
                    }
                }
            }
            catch (Exception ex)
            {
                LogHelper.Warn(
                    "[TestPlatformHelper-ResolveFromEntity] failed to read TestStepComplete " +
                    $"platform field (non-fatal): {ex.Message}");
            }

            /* Fallback: StartUrl "app://" prefix (is_app_case fallback channel). */
            var startUrl = tc.StartUrl;
            if (!string.IsNullOrEmpty(startUrl)
                && startUrl.StartsWith("app://", StringComparison.OrdinalIgnoreCase))
            {
                return 1;
            }

            return 0;
        }

        /// <summary>
        /// 前端传入的 platform int 映射为 TSC JSON 顶层 "platform" 键值。
        /// 语义约定：0=Web/未指定（返回 null，调用方不注入），1/2=Android App（"app"），
        /// 3/4=iOS（"ios"）。与 OrchestratorEngine 路由枚举（0=Web, 1=Android, 2=iOS）对齐，
        /// 前端 1-4 为 UI 下拉粒度（Android/iOS 各两档），归并为载体两值。
        /// </summary>
        public static string MapInputPlatformToKey(int platform)
        {
            switch (platform)
            {
                case 1:
                case 2:
                    return "app";
                case 3:
                case 4:
                    return "ios";
                default:
                    return null;
            }
        }

        /// <summary>
        /// 读取 TSC（Base64 或明文 JSON）顶层 "platform" 键值（原样返回，不改变大小写）。
        /// TSC 为 null/空/非 JSON 或键不存在时返回 null。永不抛出。
        /// </summary>
        public static string TryGetPlatformKey(string tsc)
        {
            if (string.IsNullOrWhiteSpace(tsc))
                return null;
            try
            {
                var json = SecurityHelper.IsBase64String(tsc)
                    ? SecurityHelper.Base64Decoded(tsc)
                    : tsc;
                var value = JObject.Parse(json)["platform"]?.ToString();
                return string.IsNullOrWhiteSpace(value) ? null : value;
            }
            catch
            {
                return null;
            }
        }

        /// <summary>
        /// 判断 existing TSC（Base64 或明文 JSON）解码后根是否含顶层 "platform" 键。
        /// 判定口径与 PreservePlatformKey 的注入前提严格一致：仅检查 JToken 存在性，
        /// 不看值（"platform":null/"" 均算有键）。供字符串载体重写点
        /// （WriteBackBLL.PreservePlatformOnWriteBack）在无键时直接短路返回 incoming
        /// 原串，避免对 incoming 做 parse→serialize 往返。
        /// sourceTsc 为 null/空/非 JSON 时返回 false（该形态下 PreservePlatformKey 本就静默跳过）。
        /// 永不抛出。
        /// </summary>
        public static bool HasPlatformKey(string sourceTsc)
        {
            if (string.IsNullOrWhiteSpace(sourceTsc))
                return false;
            try
            {
                var json = SecurityHelper.IsBase64String(sourceTsc)
                    ? SecurityHelper.Base64Decoded(sourceTsc)
                    : sourceTsc;
                return JObject.Parse(json)["platform"] != null;
            }
            catch
            {
                /* 非 JSON 载体 → 无键（与 PreservePlatformKey 的静默跳过一致） */
                return false;
            }
        }

        /// <summary>
        /// TSC 重写点的 platform 键保留（字符串载体重载）：若 sourceTsc 解码后含顶层
        /// "platform" 键且 target 根不含该键，则复制到 target（仅此键，不扩大到其他顶层键）。
        /// target 已有 platform 键时以 target（incoming）优先，不覆盖。
        /// sourceTsc 为 null/空/非 JSON 时静默跳过。永不抛出。
        /// </summary>
        public static void PreservePlatformKey(string sourceTsc, JObject target)
        {
            if (target == null || string.IsNullOrWhiteSpace(sourceTsc))
                return;
            try
            {
                var json = SecurityHelper.IsBase64String(sourceTsc)
                    ? SecurityHelper.Base64Decoded(sourceTsc)
                    : sourceTsc;
                PreservePlatformKey(JObject.Parse(json), target);
            }
            catch
            {
                /* source 非 JSON 载体 → 安全跳过，不影响重写主流程 */
            }
        }

        /// <summary>
        /// 整体覆盖 TSC 前的平台键保留（字符串进、字符串出，保持 incoming 的 Base64/明文形态）。
        /// existing 含顶层 "platform" 键且 incoming 根不含时注入；existing 无键时原样返回
        /// incoming（字节级不变）；incoming 非 JSON 载体时原样返回。永不抛出。
        /// </summary>
        public static string PreservePlatformOnOverwrite(string existingTsc, string incomingTsc)
        {
            if (string.IsNullOrWhiteSpace(existingTsc) || string.IsNullOrWhiteSpace(incomingTsc))
                return incomingTsc;
            if (!HasPlatformKey(existingTsc))
                return incomingTsc;
            try
            {
                bool isBase64 = SecurityHelper.IsBase64String(incomingTsc);
                var json = isBase64 ? SecurityHelper.Base64Decoded(incomingTsc) : incomingTsc;
                var targetRoot = JObject.Parse(json);
                PreservePlatformKey(existingTsc, targetRoot);
                var updatedJson = targetRoot.ToString(Newtonsoft.Json.Formatting.None);
                return isBase64 ? SecurityHelper.Base64Encoded(updatedJson) : updatedJson;
            }
            catch
            {
                return incomingTsc;
            }
        }

        /// <summary>
        /// TSC 重写点的 platform 键保留（JObject 载体重载，供已解析根的调用方避免二次解析）：
        /// source 含顶层 "platform" 键且 target 不含时复制到 target（仅此键）。
        /// target 已有则以 target（incoming）优先，不覆盖。
        /// </summary>
        public static void PreservePlatformKey(JObject source, JObject target)
        {
            if (source == null || target == null)
                return;
            if (target.Property("platform") != null)
                return; /* incoming 已有 → incoming 优先 */

            var sourcePlatform = source["platform"];
            if (sourcePlatform == null)
                return;

            target["platform"] = sourcePlatform.DeepClone();
        }
    }
}
