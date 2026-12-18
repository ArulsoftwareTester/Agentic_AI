using System.Threading.Tasks;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.BusinessTest.AIMCPPlaywright.Controllers
{
    /// <summary>
    /// P2.4 — Unit tests for TestCaseCurrentRunningBLL.DeleteByRunGuid.
    ///
    /// Tests the BLL method signature and pass-through behavior.
    /// Does NOT hit the database — uses the BLL's validation short-circuit
    /// (null/empty/whitespace runGuid) which returns Tag=0 without calling Service.
    /// </summary>
    [TestFixture]
    public class CaseRunControllerTests
    {
        /// <summary>
        /// Verify DeleteByRunGuid method exists on TestCaseCurrentRunningBLL.
        /// </summary>
        [Test]
        public void Test_DeleteByRunGuid_MethodExists()
        {
            var method = typeof(TestCaseCurrentRunningBLL).GetMethod("DeleteByRunGuid");
            method.Should().NotBeNull("DeleteByRunGuid method must exist on TestCaseCurrentRunningBLL");
        }

        /// <summary>
        /// DeleteByRunGuid with null runGuid should fail validation BEFORE hitting Service/DB.
        /// We verify this by checking Tag=0 and Message contains "runGuid".
        /// </summary>
        [Test]
        public async Task Test_DeleteByRunGuid_ReturnsTag0_WhenRunGuidIsNull()
        {
            /* BLL.DeleteByRunGuid delegates to Service.DeleteByRunGuid which checks
             * runGuid.IsNullOrWhiteSpace() and returns Tag=0 before hitting Repository. */
            var bll = new TestCaseCurrentRunningBLL();

            var result = await bll.DeleteByRunGuid(null);

            result.Should().NotBeNull();
            result.Tag.Should().Be(0);
            result.Message.Should().Contain("runGuid");
        }

        [Test]
        public async Task Test_DeleteByRunGuid_ReturnsTag0_WhenRunGuidIsEmpty()
        {
            var bll = new TestCaseCurrentRunningBLL();

            var result = await bll.DeleteByRunGuid("");

            result.Should().NotBeNull();
            result.Tag.Should().Be(0);
            result.Message.Should().Contain("runGuid");
        }

        [Test]
        public async Task Test_DeleteByRunGuid_ReturnsTag0_WhenRunGuidIsWhitespace()
        {
            var bll = new TestCaseCurrentRunningBLL();

            var result = await bll.DeleteByRunGuid("   ");

            result.Should().NotBeNull();
            result.Tag.Should().Be(0);
            result.Message.Should().Contain("runGuid");
        }

        /// <summary>
        /// DeleteByRunGuid with valid GUID format should NOT short-circuit on validation
        /// (it would proceed to hit DB — we don't test that here, only that validation passes).
        ///
        /// We use a fake GUID and verify the method does NOT return the validation Tag=0.
        /// Since the test DB may not have this record, it returns Tag=1 with Data=0 (deleted 0 rows).
        /// If DB is unavailable, it returns Tag=0 with Exception message — both are acceptable
        /// as long as Message does NOT contain "runGuid 不能为空".
        /// </summary>
        [Test]
        public async Task Test_DeleteByRunGuid_DoesNotShortCircuit_WhenRunGuidIsValid()
        {
            var bll = new TestCaseCurrentRunningBLL();
            var validGuid = "test-guid-1234-5678";

            var result = await bll.DeleteByRunGuid(validGuid);

            result.Should().NotBeNull();
            /* Validation should NOT have short-circuited — either Tag=1 (DB hit, 0 rows deleted)
             * or Tag=0 with exception message (DB unavailable) */
            if (result.Tag == 0)
            {
                /* If Tag=0, it must be a DB exception, not the validation rejection */
                result.Message.Should().NotContain("不能为空");
            }
        }
    }
}
