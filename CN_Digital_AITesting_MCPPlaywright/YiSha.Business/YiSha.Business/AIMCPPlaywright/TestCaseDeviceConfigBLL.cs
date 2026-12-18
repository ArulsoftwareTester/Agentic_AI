using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// TestCaseDeviceConfig 业务类 — Role 级 Appium 设备路由配置的
    /// CRUD + 校验（spec: appium-device-routing-by-role-design §3.1-3.3）。
    ///
    /// SaveForm 校验（违规抛 InvalidOperationException → Controller 返回
    /// Tag=0 拒绝，仿 RoleHandle 三件套）：
    ///   - RoleId trim 归一、必填、≤200；保存/查询统一 trim 后精确匹配（§10.1）
    ///   - AppiumServerUrl 必填、去尾斜杠归一
    ///   - ExtraCapabilitiesJson 必须 ≤ 8KB 且为合法 JSON object（§3.3：不下发畸形 caps）
    ///   - RoleId 唯一性（BaseIsDelete=0 范围，与过滤唯一索引同口径）
    ///
    /// 注意：方法标记为 virtual 以支持单元测试 mock（与 TestCaseLoginMutexChainBLL 模式一致）。
    /// </summary>
    public class TestCaseDeviceConfigBLL
    {
        /// <summary>ExtraCapabilitiesJson 上限（§10.1：intent JSON 体积有界）。</summary>
        private const int MaxExtraCapabilitiesLength = 8 * 1024;

        private readonly TestCaseDeviceConfigService _service;

        public TestCaseDeviceConfigBLL() : this(new TestCaseDeviceConfigService()) { }

        /// <summary>测试用：允许注入 mock service</summary>
        internal TestCaseDeviceConfigBLL(TestCaseDeviceConfigService service)
        {
            _service = service ?? new TestCaseDeviceConfigService();
        }

        /// <summary>
        /// 管理列表（RoleId/设备名/服务器摘要），keyword 按 RoleId 子串过滤。
        /// includeInactive=false 时仅返回启用行；软删行恒不返回。
        /// </summary>
        public virtual async Task<List<TestCaseDeviceConfigEntity>> GetList(string keyword, bool includeInactive)
        {
            return await _service.GetList(keyword?.Trim(), includeInactive);
        }

        /// <summary>单条详情（含 ExtraCapabilitiesJson 原文回显）；未知/软删 → null。</summary>
        public virtual async Task<TestCaseDeviceConfigEntity> GetEntity(long id)
        {
            return await _service.GetEntity(id);
        }

        /// <summary>
        /// 路由查询入口（Engine/Precheck 消费）：只取 IsActive=1 且 BaseIsDelete=0
        /// 的单行。roleId trim 归一后精确匹配；无配置/停用/空 RoleId → null
        /// （缺省链场景①②，调用方回落默认链）。
        /// </summary>
        public virtual async Task<TestCaseDeviceConfigEntity> GetEntityByRoleId(string roleId)
        {
            var normalized = roleId?.Trim();
            if (string.IsNullOrEmpty(normalized))
            {
                return null;
            }
            var config = await _service.GetByRoleId(normalized);
            if (config == null || !config.IsActive)
            {
                return null;
            }
            return config;
        }

        /// <summary>
        /// Upsert：Id 为空/0 新建，否则编辑（只覆盖业务字段，保留审计字段）。
        /// 归一与校验见类注释；唯一性冲突 / 校验失败抛 InvalidOperationException。
        /// </summary>
        public virtual async Task SaveForm(TestCaseDeviceConfigEntity entity)
        {
            if (entity == null)
            {
                throw new ArgumentNullException(nameof(entity));
            }

            // RoleId trim 归一 + 必填 + 长度预检（超长在写库前拒绝）
            entity.RoleId = entity.RoleId?.Trim() ?? string.Empty;
            if (entity.RoleId.Length == 0)
            {
                throw new InvalidOperationException("RoleId is required");
            }
            if (entity.RoleId.Length > 200)
            {
                throw new InvalidOperationException("RoleId must be at most 200 characters");
            }

            // AppiumServerUrl 必填 + 去尾斜杠归一（§3.1）
            entity.AppiumServerUrl = entity.AppiumServerUrl?.Trim().TrimEnd('/') ?? string.Empty;
            if (entity.AppiumServerUrl.Length == 0)
            {
                throw new InvalidOperationException("AppiumServerUrl is required");
            }
            if (entity.AppiumServerUrl.Length > 500)
            {
                throw new InvalidOperationException("AppiumServerUrl must be at most 500 characters");
            }

            ValidateExtraCapabilities(entity.ExtraCapabilitiesJson);

            // 唯一性（BaseIsDelete=0 范围 — 与过滤唯一索引 UX_TestCaseDeviceConfig_RoleId 同口径）
            var existing = await _service.GetByRoleId(entity.RoleId);
            if (existing != null && (entity.Id == null || entity.Id <= 0 || existing.Id != entity.Id))
            {
                throw new InvalidOperationException(
                    $"RoleId '{entity.RoleId}' already has a device config (id={existing.Id})");
            }

            if (entity.Id > 0)
            {
                // 编辑：加载现行行后仅覆盖业务字段（保留 BaseCreateTime/BaseCreatorId）
                var current = await _service.GetEntity(entity.Id.Value);
                if (current == null)
                {
                    throw new InvalidOperationException($"device config {entity.Id} not found");
                }
                current.RoleId = entity.RoleId;
                current.AppiumServerUrl = entity.AppiumServerUrl;
                current.DeviceUdid = entity.DeviceUdid?.Trim();
                current.DeviceName = entity.DeviceName?.Trim();
                current.PlatformVersion = entity.PlatformVersion?.Trim();
                current.DefaultAppPackage = entity.DefaultAppPackage?.Trim();
                current.ExtraCapabilitiesJson = string.IsNullOrWhiteSpace(entity.ExtraCapabilitiesJson)
                    ? null
                    : entity.ExtraCapabilitiesJson;
                current.IsActive = entity.IsActive;
                await current.Modify();
                await _service.SaveForm(current);
            }
            else
            {
                entity.DeviceUdid = entity.DeviceUdid?.Trim();
                entity.DeviceName = entity.DeviceName?.Trim();
                entity.PlatformVersion = entity.PlatformVersion?.Trim();
                entity.DefaultAppPackage = entity.DefaultAppPackage?.Trim();
                entity.ExtraCapabilitiesJson = string.IsNullOrWhiteSpace(entity.ExtraCapabilitiesJson)
                    ? null
                    : entity.ExtraCapabilitiesJson;
                // Id must stay unset: the service branches Insert/Update on Id > 0
                // and calls entity.Create() itself on the Insert branch.
                await _service.SaveForm(entity);
            }
        }

        /// <summary>
        /// 软删（BaseIsDelete=1）：Role 路由随即回落默认链；软删行释放
        /// 过滤唯一索引槽位，同名 RoleId 可复用。未找到返回 false。
        /// </summary>
        public virtual async Task<bool> DeleteForm(long id)
        {
            var current = await _service.GetEntity(id);
            if (current == null)
            {
                return false;
            }
            current.BaseIsDelete = 1;
            await current.Modify();
            await _service.SaveForm(current);
            return true;
        }

        /// <summary>
        /// 启用/停用切换（UI 停用按钮）：停用 = 路由降级回默认链（§6）。
        /// 未找到返回 false。
        /// </summary>
        public virtual async Task<bool> SetActive(long id, bool isActive)
        {
            var current = await _service.GetEntity(id);
            if (current == null)
            {
                return false;
            }
            current.IsActive = isActive;
            await current.Modify();
            await _service.SaveForm(current);
            return true;
        }

        /// <summary>
        /// ExtraCapabilitiesJson 语法校验（§3.3）：空白视为未配置；非空时
        /// 必须 ≤ 8KB、可解析、且解析结果为 JSON object（数组/标量拒绝）。
        /// </summary>
        private static void ValidateExtraCapabilities(string extraJson)
        {
            if (string.IsNullOrWhiteSpace(extraJson))
            {
                return;
            }
            if (extraJson.Length > MaxExtraCapabilitiesLength)
            {
                throw new InvalidOperationException(
                    $"ExtraCapabilitiesJson exceeds the {MaxExtraCapabilitiesLength}-character limit");
            }
            JToken token;
            try
            {
                token = JToken.Parse(extraJson);
            }
            catch (JsonReaderException ex)
            {
                throw new InvalidOperationException($"ExtraCapabilitiesJson is not valid JSON: {ex.Message}");
            }
            if (token == null || token.Type != JTokenType.Object)
            {
                throw new InvalidOperationException("ExtraCapabilitiesJson must be a JSON object");
            }
        }
    }
}
