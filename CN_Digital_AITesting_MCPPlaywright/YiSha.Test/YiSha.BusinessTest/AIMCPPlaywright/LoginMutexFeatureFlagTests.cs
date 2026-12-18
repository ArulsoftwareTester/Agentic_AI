using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// LoginMutex Feature Flag（Spec P5）单元测试。
    /// 覆盖 Suite 级覆盖全局配置的决策矩阵。
    ///
    /// 决策矩阵：
    /// | globalEnabled | suiteOverride | result | 场景           |
    /// |---------------|---------------|--------|----------------|
    /// | false         | null          | false  | 现有行为       |
    /// | true          | null          | true   | 全量启用       |
    /// | false         | true          | true   | 灰度验证       |
    /// | true          | false         | false  | 紧急回滚单Suite|
    /// </summary>
    [TestFixture]
    public class LoginMutexFeatureFlagTests
    {
        #region 1. Suite 级 null — 跟随全局

        [Test]
        public void Resolve_GlobalFalse_SuiteNull_ReturnsFalse()
        {
            // 现有默认行为：全局禁用时，所有 Suite 跟随禁用
            var result = TestCaseEnqueueService.ResolveLoginMutexEnabled(
                globalEnabled: false, suiteOverride: null);

            result.Should().BeFalse("全局禁用 + Suite 无配置 → 跟随全局");
        }

        [Test]
        public void Resolve_GlobalTrue_SuiteNull_ReturnsTrue()
        {
            // 全量启用：全局启用时，未配置的 Suite 跟随启用
            var result = TestCaseEnqueueService.ResolveLoginMutexEnabled(
                globalEnabled: true, suiteOverride: null);

            result.Should().BeTrue("全局启用 + Suite 无配置 → 跟随全局");
        }

        #endregion

        #region 2. Suite 级强制启用（灰度发布）

        [Test]
        public void Resolve_GlobalFalse_SuiteTrue_ReturnsTrue()
        {
            // 灰度发布核心用例：全局未启用，但单个 Suite 强制启用以验证
            var result = TestCaseEnqueueService.ResolveLoginMutexEnabled(
                globalEnabled: false, suiteOverride: true);

            result.Should().BeTrue("全局禁用 + Suite 强制启用 → 灰度验证");
        }

        #endregion

        #region 3. Suite 级强制禁用（紧急回滚）

        [Test]
        public void Resolve_GlobalTrue_SuiteFalse_ReturnsFalse()
        {
            // 紧急回滚：全局启用后某 Suite 出问题，单 Suite 强制禁用
            var result = TestCaseEnqueueService.ResolveLoginMutexEnabled(
                globalEnabled: true, suiteOverride: false);

            result.Should().BeFalse("全局启用 + Suite 强制禁用 → 紧急回滚");
        }

        #endregion

        #region 4. 边界 — 全局启用 + Suite 强制启用（冗余但合法）

        [Test]
        public void Resolve_GlobalTrue_SuiteTrue_ReturnsTrue()
        {
            // 冗余配置：全局已启用，Suite 显式也启用（结果一致，不影响行为）
            var result = TestCaseEnqueueService.ResolveLoginMutexEnabled(
                globalEnabled: true, suiteOverride: true);

            result.Should().BeTrue("全局启用 + Suite 显式启用 → 保持启用");
        }

        [Test]
        public void Resolve_GlobalFalse_SuiteFalse_ReturnsFalse()
        {
            // 冗余配置：全局已禁用，Suite 显式也禁用（结果一致）
            var result = TestCaseEnqueueService.ResolveLoginMutexEnabled(
                globalEnabled: false, suiteOverride: false);

            result.Should().BeFalse("全局禁用 + Suite 显式禁用 → 保持禁用");
        }

        #endregion

        #region 5. Spec P5 验证矩阵覆盖

        /// <summary>
        /// Spec P5 Verification 清单：
        /// - [x] 全局 false + Suite null → 禁用（现有行为）
        /// - [x] 全局 true + Suite null → 启用
        /// - [x] 全局 false + Suite true → 启用（灰度）
        /// - [x] 全局 true + Suite false → 禁用（回滚）
        /// </summary>
        [Test]
        public void Resolve_AllSpecP5VerificationMatrix_Passes()
        {
            // Spec P5 验证矩阵全量覆盖
            var cases = new[]
            {
                (globalEnabled: false, suiteOverride: (bool?)null, expected: false, desc: "现有行为"),
                (globalEnabled: true,  suiteOverride: (bool?)null, expected: true,  desc: "全量启用"),
                (globalEnabled: false, suiteOverride: (bool?)true,  expected: true,  desc: "灰度验证"),
                (globalEnabled: true,  suiteOverride: (bool?)false, expected: false, desc: "紧急回滚"),
            };

            foreach (var c in cases)
            {
                var result = TestCaseEnqueueService.ResolveLoginMutexEnabled(
                    c.globalEnabled, c.suiteOverride);
                result.Should().Be(c.expected, $"场景={c.desc}: global={c.globalEnabled}, suite={c.suiteOverride}");
            }
        }

        #endregion
    }
}
