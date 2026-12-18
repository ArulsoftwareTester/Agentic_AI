using System;
using System.Threading.Tasks;
using FluentAssertions;
using Moq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// TestCaseDeviceConfigBLL 单元测试 — Role 级 Appium 设备路由配置
    /// (spec: appium-device-routing-by-role-design §3.1-3.3)。
    ///
    /// 覆盖点：
    ///   - GetEntityByRoleId：roleId trim 归一后传给 service；空/空白短路返回 null
    ///   - GetEntityByRoleId：service 返回停用行（IsActive=false）→ null（缺省链场景②）
    ///   - SaveForm：RoleId/ServerUrl 归一（trim + 去尾斜杠）；空白 ExtraCapabilitiesJson → null
    ///   - SaveForm：重复 RoleId（BaseIsDelete=0 范围）→ InvalidOperationException，不写库
    ///   - SaveForm：ExtraCapabilitiesJson 非 JSON object（数组/畸形）→ 拒绝
    /// </summary>
    [TestFixture]
    public class TestCaseDeviceConfigBLLTests
    {
        private Mock<TestCaseDeviceConfigService> _serviceMock;
        private TestCaseDeviceConfigBLL _bll;
        private string _capturedRoleId;
        private TestCaseDeviceConfigEntity _savedEntity;

        [SetUp]
        public void Setup()
        {
            _capturedRoleId = null;
            _savedEntity = null;
            _serviceMock = new Mock<TestCaseDeviceConfigService>();

            _serviceMock
                .Setup(s => s.GetByRoleId(It.IsAny<string>()))
                .Returns<string>(roleId =>
                {
                    _capturedRoleId = roleId;
                    return Task.FromResult<TestCaseDeviceConfigEntity>(null);
                });

            _serviceMock
                .Setup(s => s.SaveForm(It.IsAny<TestCaseDeviceConfigEntity>()))
                .Returns(Task.CompletedTask)
                .Callback<TestCaseDeviceConfigEntity>(e => _savedEntity = e);

            _bll = new TestCaseDeviceConfigBLL(_serviceMock.Object);
        }

        private static TestCaseDeviceConfigEntity NewConfig(
            string roleId = "checkout_operator", string serverUrl = "http://127.0.0.1:4733")
        {
            return new TestCaseDeviceConfigEntity
            {
                Id = 0,
                RoleId = roleId,
                AppiumServerUrl = serverUrl,
                IsActive = true,
            };
        }

        // ── GetEntityByRoleId ───────────────────────────────────────────

        [Test]
        public async Task GetEntityByRoleId_TrimsRoleId()
        {
            /* 场景：roleId 带首尾空格 — BLL 必须 trim 归一后查（与 LoginMutex
             * 分组同语义：trim 后精确匹配）。service 返回启用行 → 原样透传。 */
            var active = NewConfig();
            active.IsActive = true;
            _serviceMock
                .Setup(s => s.GetByRoleId(It.IsAny<string>()))
                .Returns<string>(roleId =>
                {
                    _capturedRoleId = roleId;
                    return Task.FromResult(active);
                });

            var result = await _bll.GetEntityByRoleId("  checkout_operator  ");

            _capturedRoleId.Should().Be("checkout_operator", "roleId 必须先 trim 再查库");
            result.Should().BeSameAs(active);
        }

        [Test]
        public async Task GetEntityByRoleId_InactiveConfig_ReturnsNull()
        {
            /* 场景：配置存在但 IsActive=false — 路由降级回默认链（§6 场景②）。 */
            var inactive = NewConfig();
            inactive.IsActive = false;
            _serviceMock
                .Setup(s => s.GetByRoleId(It.IsAny<string>()))
                .Returns<string>(roleId =>
                {
                    _capturedRoleId = roleId;
                    return Task.FromResult(inactive);
                });

            var result = await _bll.GetEntityByRoleId("checkout_operator");

            result.Should().BeNull("停用配置不得参与路由");
            _capturedRoleId.Should().Be("checkout_operator");
        }

        [Test]
        public async Task GetEntityByRoleId_NullOrBlank_ReturnsNullWithoutQuery()
        {
            /* 场景：case 无 Role（RoleId 空）— 缺省链场景①，不触发查询。 */
            (await _bll.GetEntityByRoleId(null)).Should().BeNull();
            (await _bll.GetEntityByRoleId("   ")).Should().BeNull();

            _serviceMock.Verify(s => s.GetByRoleId(It.IsAny<string>()), Times.Never,
                "空 RoleId 必须短路返回 null，不查库");
        }

        [Test]
        public async Task GetEntityByRoleId_UnknownRole_ReturnsNull()
        {
            /* 场景：service 无匹配行（mock 默认返回 null）→ null。 */
            var result = await _bll.GetEntityByRoleId("no_such_role");

            result.Should().BeNull();
            _capturedRoleId.Should().Be("no_such_role");
        }

        // ── SaveForm 归一 ───────────────────────────────────────────────

        [Test]
        public async Task SaveForm_TrimsRoleIdAndServerUrl()
        {
            /* 场景：新建（Id=0）— RoleId trim、ServerUrl trim+去尾斜杠、
             * 空白 ExtraCapabilitiesJson 置 null、Id 保持未赋值交给 Service 走 Insert。 */
            var entity = NewConfig("  inventory_auditor  ", "http://127.0.0.1:4733/  ");
            entity.ExtraCapabilitiesJson = "   ";

            await _bll.SaveForm(entity);

            _savedEntity.Should().NotBeNull();
            _savedEntity.RoleId.Should().Be("inventory_auditor");
            _savedEntity.AppiumServerUrl.Should().Be("http://127.0.0.1:4733");
            _savedEntity.ExtraCapabilitiesJson.Should().BeNull("空白 ExtraCapabilitiesJson 视为未配置");
            // BLL 预先赋 Id 会让 Service 误走 Update（影响 0 行 → 乐观并发异常）
            (_savedEntity.Id ?? 0).Should().Be(0, "新建由 Service 的 Insert 分支调用 entity.Create() 赋 Id");
        }

        [Test]
        public async Task SaveForm_ValidExtraCapabilitiesObject_PassesThrough()
        {
            /* 场景：合法 JSON object 的 ExtraCapabilitiesJson 原文保留。 */
            var entity = NewConfig();
            entity.ExtraCapabilitiesJson = "{\"autoAcceptAlerts\":true}";

            await _bll.SaveForm(entity);

            _savedEntity.ExtraCapabilitiesJson.Should().Be("{\"autoAcceptAlerts\":true}");
        }

        // ── SaveForm 校验拒绝 ───────────────────────────────────────────

        [Test]
        public void SaveForm_DuplicateRoleId_ThrowsAndDoesNotSave()
        {
            /* 场景：同 RoleId 已有非软删行（不同 Id）— 新建必须拒绝（§3.3）。 */
            var existing = NewConfig();
            existing.Id = 999;
            _serviceMock
                .Setup(s => s.GetByRoleId(It.IsAny<string>()))
                .Returns<string>(roleId => Task.FromResult(existing));

            Action act = () => _bll.SaveForm(NewConfig()).GetAwaiter().GetResult();

            act.Should().Throw<InvalidOperationException>().WithMessage("*checkout_operator*");
            _savedEntity.Should().BeNull("被拒绝的保存不得写库");
        }

        [Test]
        public async Task SaveForm_SameIdEdit_Allowed()
        {
            /* 场景：编辑（Id&gt;0）且 RoleId 未变 — GetByRoleId 命中自身行，
             * 唯一性校验放行；随后走 GetEntity → 更新路径。 */
            var existing = NewConfig();
            existing.Id = 42;
            _serviceMock
                .Setup(s => s.GetByRoleId(It.IsAny<string>()))
                .Returns<string>(roleId => Task.FromResult(existing));
            _serviceMock
                .Setup(s => s.GetEntity(42))
                .Returns(() => Task.FromResult(existing));

            var edited = NewConfig();
            edited.Id = 42;
            edited.DeviceName = " Pixel_7_API_34 ";

            await _bll.SaveForm(edited);

            _savedEntity.Should().BeSameAs(existing);
            existing.DeviceName.Should().Be("Pixel_7_API_34", "编辑走现行行覆盖，业务字段 trim");
        }

        [Test]
        public void SaveForm_ArrayExtraCapabilities_Throws()
        {
            /* 场景：ExtraCapabilitiesJson 为数组 — 反序列化必须成功且为 object，
             * 否则拒绝（不下发畸形 caps 到设备，§3.3）。 */
            var entity = NewConfig();
            entity.ExtraCapabilitiesJson = "[1,2,3]";

            Action act = () => _bll.SaveForm(entity).GetAwaiter().GetResult();

            act.Should().Throw<InvalidOperationException>().WithMessage("*JSON object*");
            _savedEntity.Should().BeNull();
        }

        [Test]
        public void SaveForm_MalformedExtraCapabilities_Throws()
        {
            /* 场景：ExtraCapabilitiesJson 语法畸形 — 拒绝。 */
            var entity = NewConfig();
            entity.ExtraCapabilitiesJson = "{not valid json";

            Action act = () => _bll.SaveForm(entity).GetAwaiter().GetResult();

            act.Should().Throw<InvalidOperationException>().WithMessage("*not valid JSON*");
            _savedEntity.Should().BeNull();
        }

        [Test]
        public void SaveForm_BlankRoleId_Throws()
        {
            /* 场景：RoleId 必填（trim 后为空拒绝）。 */
            var entity = NewConfig("   ");

            Action act = () => _bll.SaveForm(entity).GetAwaiter().GetResult();

            act.Should().Throw<InvalidOperationException>().WithMessage("*RoleId is required*");
        }

        [Test]
        public void SaveForm_BlankServerUrl_Throws()
        {
            /* 场景：AppiumServerUrl 必填。 */
            var entity = NewConfig(serverUrl: "   ");

            Action act = () => _bll.SaveForm(entity).GetAwaiter().GetResult();

            act.Should().Throw<InvalidOperationException>().WithMessage("*AppiumServerUrl is required*");
        }
    }
}
