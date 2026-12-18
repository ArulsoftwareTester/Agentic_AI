using System.ComponentModel.DataAnnotations;
using System.ComponentModel.DataAnnotations.Schema;

namespace YiSha.Entity.AIMCPPlaywright
{
    /// <summary>
    /// TestCaseDeviceConfig — Role-level Appium device routing config
    /// (spec: appium-device-routing-by-role-design §3.1).
    ///
    /// Mounts an Appium server + device (udid family + default app package) onto a
    /// TestCase RoleId. RoleId is the SAME free string as TestCaseEntity.RoleId
    /// (not a SysRole FK) — the same string LoginMutex grouping groups cases by.
    ///
    /// Routing contract: OrchestratorEngine looks the config up per case via
    /// GetEntityByRoleId (active rows only: IsActive=1 AND BaseIsDelete=0);
    /// no config / inactive → the case falls back to the default chain
    /// (process-level env vars) with byte-identical behavior.
    ///
    /// Uniqueness: filtered unique index UX_TestCaseDeviceConfig_RoleId on
    /// (RoleId) WHERE BaseIsDelete = 0 — soft-deleted rows free the RoleId for
    /// reuse. Enforced in BLL SaveForm and by the DB index.
    /// </summary>
    [Table("TestCaseDeviceConfig")]
    public class TestCaseDeviceConfigEntity : BaseExtensionEntity
    {
        /// <summary>
        /// Mount key = TestCaseEntity.RoleId free string. Stored trimmed;
        /// exact-match (case-sensitive), same semantics as LoginMutex grouping.
        /// </summary>
        [MaxLength(200)]
        public string RoleId { get; set; }

        /// <summary>
        /// Appium server base URL incl. scheme, no trailing slash
        /// (e.g. http://127.0.0.1:4733). Overrides APPIUM_SERVER_URL env.
        /// </summary>
        [MaxLength(500)]
        public string AppiumServerUrl { get; set; }

        /// <summary>
        /// Device udid (adb devices / iOS udid). Null = Appium server picks a
        /// free device (routing still effective at the server dimension).
        /// </summary>
        [MaxLength(100)]
        public string DeviceUdid { get; set; }

        /// <summary>
        /// Human-readable device name (avd name / iPhone name). Injected into
        /// caps only — NOT part of the routing key.
        /// </summary>
        [MaxLength(100)]
        public string DeviceName { get; set; }

        /// <summary>
        /// Platform version as string (e.g. "14", "17.5" — Appium accepts string).
        /// </summary>
        [MaxLength(50)]
        public string PlatformVersion { get; set; }

        /// <summary>
        /// Role-level default app package. Overridden by case-level StartUrl
        /// "app://&lt;pkg&gt;" (case &gt; Role &gt; hardcoded android-debug.apk).
        /// </summary>
        [MaxLength(200)]
        public string DefaultAppPackage { get; set; }

        /// <summary>
        /// Role-level free caps as a JSON object (string). Highest merge priority
        /// below case-level intent capabilities. Syntax-validated as a JSON object
        /// (≤ 8KB) by SaveDeviceConfig; NOT shipped malformed to devices.
        /// </summary>
        [Column(TypeName = "nvarchar(max)")]
        public string ExtraCapabilitiesJson { get; set; }

        /// <summary>
        /// Inactive config = routing degrades to the default chain
        /// (GetEntityByRoleId returns null for inactive rows).
        /// </summary>
        public bool IsActive { get; set; } = true;
    }
}
