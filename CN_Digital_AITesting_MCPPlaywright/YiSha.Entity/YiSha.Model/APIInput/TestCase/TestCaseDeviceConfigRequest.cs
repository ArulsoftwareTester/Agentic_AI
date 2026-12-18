using System;

namespace YiSha.Model.APIInput.TestCase
{
    /// <summary>
    /// Role 级 Appium 设备路由配置 (spec: appium-device-routing-by-role-design §3.3)：
    /// request body for POST /TestCase/SaveDeviceConfig — Upsert 语义，
    /// Id=0 新建、Id&gt;0 编辑（仅覆盖业务字段）。
    /// 服务端校验（TestCaseDeviceConfigBLL.SaveForm）：RoleId trim 归一必填 ≤200、
    /// AppiumServerUrl 必填去尾斜杠、ExtraCapabilitiesJson ≤8KB 且为 JSON object、
    /// RoleId 唯一（BaseIsDelete=0 范围）——违规返回 Tag=0。
    /// </summary>
    public class SaveDeviceConfigRequest
    {
        /// <summary>0 = 新建；&gt;0 = 编辑既有配置。</summary>
        public long Id { get; set; }

        /// <summary>挂载键 = TestCaseEntity.RoleId 自由字符串（必填，保存时 trim 归一）。</summary>
        public string RoleId { get; set; }

        /// <summary>Appium server 基址（必填，含 scheme，保存时去尾斜杠）。</summary>
        public string AppiumServerUrl { get; set; }

        /// <summary>设备 udid（可空 = server 自选空闲设备）。</summary>
        public string DeviceUdid { get; set; }

        /// <summary>人类可读设备名（可空，仅注入 caps 不参与路由键）。</summary>
        public string DeviceName { get; set; }

        /// <summary>平台版本字符串（可空，如 "14"、"17.5"）。</summary>
        public string PlatformVersion { get; set; }

        /// <summary>Role 级默认包名（可空，被 case 级 StartUrl app://&lt;pkg&gt; 覆盖）。</summary>
        public string DefaultAppPackage { get; set; }

        /// <summary>Role 级自由 caps JSON object 原文（可空，≤8KB，保存时语法校验）。</summary>
        public string ExtraCapabilitiesJson { get; set; }

        /// <summary>启用状态（停用 = 路由降级回默认链）。默认 true。</summary>
        public bool IsActive { get; set; } = true;
    }

    /// <summary>Request body for POST /TestCase/DeleteDeviceConfig — 软删（BaseIsDelete=1）。</summary>
    public class DeleteDeviceConfigRequest
    {
        /// <summary>待软删的配置 Id（必填）。</summary>
        public long Id { get; set; }
    }

    /// <summary>Request body for POST /TestCase/SetDeviceConfigActive — 启用/停用切换。</summary>
    public class SetDeviceConfigActiveRequest
    {
        /// <summary>目标配置 Id（必填）。</summary>
        public long Id { get; set; }

        /// <summary>true=启用（恢复路由）；false=停用（路由降级回默认链）。</summary>
        public bool IsActive { get; set; }
    }

    /// <summary>
    /// Request body for POST /TestCase/TestDeviceConfigConnectivity — 管理页
    /// 连通性测试（spec: appium-device-routing-by-role-design §3.3/§3.4）。
    /// AppiumServerUrl 必填；DeviceUdid 可空（为空时只探测 server 存活，
    /// 不做 /sessions 占用检查）。
    /// </summary>
    public class TestDeviceConfigConnectivityRequest
    {
        /// <summary>Appium server 基址（必填，含 scheme，保存时去尾斜杠）。</summary>
        public string AppiumServerUrl { get; set; }

        /// <summary>设备 udid（可空 = 仅探测 server，不做占用检查）。</summary>
        public string DeviceUdid { get; set; }
    }
}
