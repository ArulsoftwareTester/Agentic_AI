using System;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// HealRouter rule-chain order guard tests (Wave 3 Task 11.3).
    ///
    /// HealRouter.ClassifyInternal uses a sequential if-elif chain where rule
    /// order determines priority. These tests guard the load-bearing priority
    /// constraints: if someone reorders the chain (or refactors to
    /// List&lt;HealRule&gt; in Task 10), the behavioral contract must be preserved.
    ///
    /// Two kinds of guards:
    ///   1. **Behavioral** — call Classify() with crafted signals and assert
    ///      the strategy. These survive refactors (if-elif → List&lt;HealRule&gt;)
    ///      as long as the semantic priority is preserved.
    ///   2. **Structural** — reflection-based check for GetRuleNames() (added
    ///      by Task 10 refactor). If the method exists, assert the rule name
    ///      order. If not yet implemented, the test is ignored.
    ///
    /// NOTE: Do NOT modify HealRouter.cs to make these tests pass. The tests
    /// guard existing behavior. If behavior intentionally changes, update the
    /// expected values here.
    /// </summary>
    [TestFixture]
    public class HealRouterRuleOrderTests
    {
        // ═══════════════════════════════════════════════════════════════════
        // Part 1: Behavioral priority guards (the real contract)
        // ═══════════════════════════════════════════════════════════════════

        // ── FailFast (outer Classify) before all ClassifyInternal rules ──────

        /// <summary>
        /// Cascaded failure (P3-B3) must return FailFast BEFORE any
        /// ClassifyInternal rule is evaluated. Even if the signal would
        /// normally trigger Rule 2 (AntSelect closed → AutoHealScript), the
        /// cascaded-failure check in the outer Classify wrapper must win.
        /// </summary>
        [Test]
        public void CascadedFailure_BeforeAntSelectRule_ReturnsFailFast()
        {
            /* Signal has AntSelect closed → Rule 2 would return AutoHealScript.
             * But caseContext shows cascaded failure (URL unchanged from
             * prior NVR warning) → FailFast must win. */
            var signal = new HealSignal
            {
                AntSelectCount = 3,
                AntSelectDropdownOpenCount = 0,
            };
            var caseContext = new CaseExecutionContext
            {
                LastNavWarningStepNo = 5,
                LastNavWarningUrlBefore = "https://app.example.com/page-a",
                CurrentUrl = "https://app.example.com/page-a",
            };

            var strategy = HealRouter.Classify(
                signal, "Verify table shows results", "not visible",
                intentHint: null, caseContext: caseContext);

            strategy.Should().Be(HealStrategy.FailFast,
                "cascaded failure must be checked before Rule 2 (AntSelect closed). " +
                "Step N-1 had NVR warning and URL is unchanged — retrying Step N " +
                "is pointless.");
        }

        /// <summary>
        /// Cascaded failure must return FailFast even when Rule 1 (modal +
        /// generic button) would normally return LmslReRoute.
        /// </summary>
        [Test]
        public void CascadedFailure_BeforeModalButtonRule_ReturnsFailFast()
        {
            var signal = new HealSignal
            {
                HasModal = true,
                ModalButtons = new List<string> { "Confirm", "Cancel" },
                FormButtons = new List<string>(),
            };
            var caseContext = new CaseExecutionContext
            {
                LastNavWarningStepNo = 3,
                LastNavWarningUrlBefore = "https://app.example.com/old",
                CurrentUrl = "https://app.example.com/old",
            };

            var strategy = HealRouter.Classify(
                signal, "Click Confirm button", "timeout",
                intentHint: null, caseContext: caseContext);

            strategy.Should().Be(HealStrategy.FailFast,
                "cascaded failure must be checked before Rule 1 (modal + generic button).");
        }

        // ── Rule 1.6 (no table found) before Rule 2 (AntSelect) ─────────────

        /// <summary>
        /// Rule 1.6 ("no table found" → DefaultRetry) MUST be checked before
        /// Rule 2 (AntSelect closed → AutoHealScript).
        ///
        /// Scenario: Step6 "verify table shows columns" fails with "No table
        /// found on page". HealSignal shows AntSelect=2/0 (dropdown closed).
        /// Without Rule 1.6 priority, Rule 2 would return AutoHealScript
        /// (dropdown preamble) — but dropdown preamble cannot fix "no table".
        /// Correct strategy: DefaultRetry (LLM regenerates script).
        /// </summary>
        [Test]
        public void Rule16_NoTableFound_BeforeRule2_AntSelectClosed()
        {
            var signal = new HealSignal
            {
                AntSelectCount = 2,
                AntSelectDropdownOpenCount = 0,  /* Rule 2 would trigger */
                TableCount = 0,
            };

            var strategy = HealRouter.Classify(
                signal, "Verify table shows Language,Term,Status columns",
                "No table found on page");

            strategy.Should().Be(HealStrategy.DefaultRetry,
                "Rule 1.6 (no table found) must be checked before Rule 2 (AntSelect closed). " +
                "Dropdown preamble cannot fix a missing table — need LLM regeneration.");
        }

        // ── Rule 1 (modal + generic button) before Rule 8 (not-found fallback) ──

        /// <summary>
        /// Rule 1 (modal + generic button in modal, not in form → LmslReRoute)
        /// MUST be checked before Rule 8 (not-visible/not-found fallback).
        ///
        /// Scenario: HasModal + Confirm in modal + "not visible" error.
        /// Rule 1 matches first (button is in modal, not in form) → LmslReRoute.
        /// Without Rule 1 priority, Rule 8's not-visible branch would also
        /// consider LmslReRoute but with different reasoning path.
        /// </summary>
        [Test]
        public void Rule1_ModalButtonInModal_BeforeRule8_NotVisibleFallback()
        {
            var signal = new HealSignal
            {
                HasModal = true,
                ModalButtons = new List<string> { "Confirm", "Cancel" },
                HasForm = false,
                FormButtons = new List<string>(),
            };

            var strategy = HealRouter.Classify(
                signal, "Click Confirm button", "not visible");

            strategy.Should().Be(HealStrategy.LmslReRoute,
                "Rule 1 (modal + Confirm in modal) must match before Rule 8 fallback. " +
                "Button is in modal, not in form → re-route to modal context.");
        }

        // ── Rule 1.5 verify → CorrectType (before LmslReRoute) ──────────────

        /// <summary>
        /// Rule 1.5 (ModalBlockedVerify): when modal is open + verify action +
        /// visibility error, the strategy must be CorrectType (change context
        /// table→modal), NOT LmslReRoute (which would close the modal and lose
        /// the target).
        ///
        /// P1-Fix-Step14: verify targets (radio/checkbox) may be inside the
        /// modal. Closing the modal via LmslReRoute would hide the target.
        /// CorrectType keeps the modal open and fixes the context.
        ///
        /// NOTE: the action text must NOT contain "check", "button", "fill",
        /// "select" etc. — otherwise IsFormAction/IsButtonAction/IsSelectAction
        /// returns true and the ModalBlockedVerify rule is skipped (those
        /// conditions are negated in the predicate).
        /// </summary>
        [Test]
        public void Rule15_VerifyInModal_ReturnsCorrectType_NotLmslReRoute()
        {
            var signal = new HealSignal
            {
                HasModal = true,
                ModalButtons = new List<string> { "Save", "Cancel" },
                FormButtons = new List<string>(),
            };

            var strategy = HealRouter.Classify(
                signal, "Verify the radio state",
                "not visible");

            strategy.Should().Be(HealStrategy.CorrectType,
                "ModalBlockedVerify: verify + modal open + not-visible → CorrectType " +
                "(keep modal open, fix context=table→modal). LmslReRoute would close " +
                "modal and lose the verify target.");
        }

        // ── Rule 9 (checkbox/switch not found + recommended-item) before Rule 8 ──

        /// <summary>
        /// Rule 9: "checkbox not found" + recommended-item count > 0 →
        /// CorrectType. MUST be checked before Rule 8 (not-found fallback).
        ///
        /// Scenario: LLM misidentified target_type as checkbox, but DOM has
        /// recommended-item cards. Rule 9 corrects type=checkbox→card.
        /// Without Rule 9 priority, Rule 8 would return LmslReRoute or
        /// DefaultRetry, missing the type correction.
        /// </summary>
        [Test]
        public void Rule9_CheckboxNotFoundWithRecommendedItem_BeforeRule8()
        {
            var signal = new HealSignal
            {
                HasModal = false,
                RecommendedItemCount = 2,
            };

            var strategy = HealRouter.Classify(
                signal, "Verify Audio Acceleration is checked",
                "Checkbox 'Audio Acceleration' not found in form");

            strategy.Should().Be(HealStrategy.CorrectType,
                "Rule 9: checkbox not found + recommended-item exists → CorrectType " +
                "(type=checkbox is wrong, should be card). Must be checked before " +
                "Rule 8 not-found fallback.");
        }

        /// <summary>
        /// Rule 9 variant: "switch not found" + recommended-item → CorrectType.
        /// </summary>
        [Test]
        public void Rule9_SwitchNotFoundWithRecommendedItem_BeforeRule8()
        {
            var signal = new HealSignal
            {
                HasModal = false,
                RecommendedItemCount = 3,
            };

            var strategy = HealRouter.Classify(
                signal, "Verify Auto-refresh switch is on",
                "Switch 'Auto-refresh' not found");

            strategy.Should().Be(HealStrategy.CorrectType,
                "Rule 9: switch not found + recommended-item → CorrectType.");
        }

        // ── P2-IntentHint (radio/checkbox in modal) before Rule 1 ───────────

        /// <summary>
        /// P2-IntentHint structural check: when IntentHint.TargetType is
        /// radio/checkbox and modal is open → CorrectType. This MUST be
        /// checked BEFORE Rule 1 (modal + generic button).
        ///
        /// Without this priority, a verify step with TargetType=radio inside
        /// a modal would be misrouted by Rule 1's button check.
        /// </summary>
        [Test]
        public void P2IntentHint_RadioInModal_BeforeRule1()
        {
            var signal = new HealSignal
            {
                HasModal = true,
                ModalButtons = new List<string> { "Save", "Cancel" },
                FormButtons = new List<string>(),
            };
            var hint = new IntentHint
            {
                TargetType = "radio",
                Action = "verify",
            };

            var strategy = HealRouter.Classify(
                signal, "Verify radio button state", "not found",
                intentHint: hint);

            strategy.Should().Be(HealStrategy.CorrectType,
                "P2-IntentHint: radio in modal → CorrectType (structural), " +
                "must be checked before Rule 1 (modal + generic button).");
        }

        /// <summary>
        /// P2-IntentHint: checkbox in modal → CorrectType.
        /// </summary>
        [Test]
        public void P2IntentHint_CheckboxInModal_BeforeRule1()
        {
            var signal = new HealSignal
            {
                HasModal = true,
                ModalButtons = new List<string> { "OK" },
                FormButtons = new List<string>(),
            };
            var hint = new IntentHint
            {
                TargetType = "checkbox",
                Action = "verify",
            };

            var strategy = HealRouter.Classify(
                signal, "Verify checkbox state", "not found",
                intentHint: hint);

            strategy.Should().Be(HealStrategy.CorrectType,
                "P2-IntentHint: checkbox in modal → CorrectType (structural).");
        }

        // ── Rule 1.6 before Rules 4/5 (skeleton/spinner) ────────────────────

        /// <summary>
        /// Rule 1.6 (no table found) must be checked before Rule 4 (skeleton)
        /// and Rule 5 (spinner). A skeleton/spinner visible signal does not
        /// mean the table will appear — if the error says "no table found",
        /// DefaultRetry is the correct strategy.
        /// </summary>
        [Test]
        public void Rule16_NoTableFound_BeforeRule4_Skeleton()
        {
            var signal = new HealSignal
            {
                SkeletonCount = 3,
                TableCount = 0,
            };

            var strategy = HealRouter.Classify(
                signal, "Verify table content", "No table found on page");

            strategy.Should().Be(HealStrategy.DefaultRetry,
                "Rule 1.6 (no table found) must be checked before Rule 4 (skeleton). " +
                "Skeleton doesn't help if the table genuinely doesn't exist.");
        }

        // ── Default fallback (no rule matches) ──────────────────────────────

        /// <summary>
        /// When no rule matches, the default strategy is DefaultRetry.
        /// </summary>
        [Test]
        public void NoRuleMatches_ReturnsDefaultRetry()
        {
            var signal = new HealSignal
            {
                HasModal = false,
                AntSelectCount = 0,
                ElSelectCount = 0,
                SkeletonCount = 0,
                SpinnerCount = 0,
                TableCount = 1,
                RecommendedItemCount = 0,
            };

            var strategy = HealRouter.Classify(
                signal, "Click some button", "unexpected error");

            strategy.Should().Be(HealStrategy.DefaultRetry,
                "No rule matched → default fallback is DefaultRetry.");
        }

        // ── Null signal → DefaultRetry (before all rules) ───────────────────

        /// <summary>
        /// Null signal must return DefaultRetry before any rule is evaluated.
        /// </summary>
        [Test]
        public void NullSignal_ReturnsDefaultRetry()
        {
            var strategy = HealRouter.Classify(
                null, "Click button", "timeout");

            strategy.Should().Be(HealStrategy.DefaultRetry,
                "Null signal → cannot classify → DefaultRetry (first check in chain).");
        }

        // ═══════════════════════════════════════════════════════════════════
        // Part 2: Structural order guard (GetRuleNames reflection)
        // ═══════════════════════════════════════════════════════════════════

        /// <summary>
        /// Expected rule names in priority order, matching the refactored
        /// List&lt;HealRule&gt; in HealRouter.cs (Task 10).
        ///
        /// This list is used by the GetRuleNames reflection test below.
        /// If rules are added/removed/reordered, this test will fail and force
        /// the developer to update the expected order.
        /// </summary>
        private static readonly string[] ExpectedRuleOrder =
        {
            "CascadedFailure",                    // priority 10: P3-B3 FailFast
            "NullSignal",                         // priority 20: signal == null
            "IntentHintRadioCheckboxInModal",     // priority 30: P2-IntentHint radio/checkbox
            "ModalGenericButtonNotInForm",        // priority 40: Rule 1 modal + generic button
            "ModalBlockedVerify",                 // priority 50: Rule 1.5a verify + modal
            "ModalBlockedNonVerify",              // priority 60: Rule 1.5b non-verify + modal
            "TableNotFound",                      // priority 70: Rule 1.6 no table found
            "AntSelectClosed",                    // priority 80: Rule 2 AntDesign dropdown
            "ElSelectClosed",                     // priority 90: Rule 3 ElementPlus dropdown
            "SkeletonVisible",                    // priority 100: Rule 4 skeleton
            "SpinnerVisible",                     // priority 110: Rule 5 spinner
            "NavigateTargetNotFound",             // priority 120: Rule 6 navigate + menu
            "TableActionNoTable",                 // priority 130: Rule 7 table_* + no table
            "CheckboxNotFoundWithRecommendedItem",// priority 140: Rule 9a checkbox→card
            "SwitchNotFoundWithRecommendedItem",  // priority 150: Rule 9b switch→card
            "NotFoundWithModalAndGenericButton",  // priority 160: Rule 8 not-found fallback
            "Default",                            // priority 9999: default fallback
        };

        /// <summary>
        /// If HealRouter exposes a GetRuleNames() method (planned by Task 10
        /// refactor to List&lt;HealRule&gt;), validate that the rule name order
        /// matches ExpectedRuleOrder. If the method does not exist yet, the
        /// test is ignored — it will activate automatically once Task 10 adds
        /// the method.
        ///
        /// This test does NOT modify HealRouter.cs. It uses reflection to
        /// detect the method at runtime.
        /// </summary>
        [Test]
        public void GetRuleNames_IfPresent_MatchesExpectedOrder()
        {
            var method = typeof(HealRouter).GetMethod(
                "GetRuleNames",
                BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static);

            if (method == null)
            {
                Assert.Ignore(
                    "HealRouter.GetRuleNames() not yet implemented. " +
                    "This test will activate automatically when Task 10 " +
                    "refactors HealRouter to List<HealRule> and exposes " +
                    "GetRuleNames(). Until then, behavioral tests above " +
                    "guard the rule priority contract.");
                return;
            }

            var result = method.Invoke(null, null);
            var actualOrder = ((IEnumerable<string>)result).ToList();

            actualOrder.Should().Equal(ExpectedRuleOrder,
                "HealRouter rule order must not change silently. " +
                "If you intentionally reordered rules, update ExpectedRuleOrder " +
                "in HealRouterRuleOrderTests.cs.");
        }

        /// <summary>
        /// Expected rule count must match when GetRuleNames is available.
        /// This is a weaker guard that catches additions/removals even if
        /// names are slightly different.
        /// </summary>
        [Test]
        public void GetRuleNames_IfPresent_HasExpectedCount()
        {
            var method = typeof(HealRouter).GetMethod(
                "GetRuleNames",
                BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static);

            if (method == null)
            {
                Assert.Ignore(
                    "HealRouter.GetRuleNames() not yet implemented (Task 10 pending).");
                return;
            }

            var result = method.Invoke(null, null);
            var actualOrder = ((IEnumerable<string>)result).ToList();

            actualOrder.Count.Should().Be(ExpectedRuleOrder.Length,
                "Rule count changed. Expected {0} rules, got {1}. " +
                "Update ExpectedRuleOrder if this is intentional.",
                ExpectedRuleOrder.Length, actualOrder.Count);
        }
    }
}
