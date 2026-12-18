using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// Spec: intent-aware-concurrent-scheduling (Task 1, SubTask 1.3).
    /// Verifies StepFlagClassifier.Classify maps IntentHint samples to the
    /// correct StepFlag bucket (Login/Navigate/Action/Verify).
    ///
    /// Note: there is NO Teardown/Finishing flag — Finishing is set by the
    /// orchestrator (CaseExecutionOrchestrator.EndRunAsync), not by step
    /// classification. See StepFlag XML doc comment.
    /// </summary>
    [TestFixture]
    public class StepFlagClassifierTests
    {
        [Test]
        public void Classify_Login_English()
        {
            var hint = new IntentHint { Action = "login" };
            Assert.AreEqual(StepFlag.Login, StepFlagClassifier.Classify(hint));
        }

        [Test]
        public void Classify_Login_Chinese()
        {
            var hint = new IntentHint { Action = "登录" };
            Assert.AreEqual(StepFlag.Login, StepFlagClassifier.Classify(hint));
        }

        [Test]
        public void Classify_Login_Prefix()
        {
            var hint = new IntentHint { Action = "loginByPassword" };
            Assert.AreEqual(StepFlag.Login, StepFlagClassifier.Classify(hint));
        }

        [Test]
        public void Classify_Navigate_Action()
        {
            var hint = new IntentHint { Action = "navigate" };
            Assert.AreEqual(StepFlag.Navigate, StepFlagClassifier.Classify(hint));
        }

        [Test]
        public void Classify_Navigate_WaitNavigation()
        {
            var hint = new IntentHint { Action = "click", WaitNavigation = true };
            Assert.AreEqual(StepFlag.Navigate, StepFlagClassifier.Classify(hint));
        }

        [Test]
        public void Classify_Verify()
        {
            var hint = new IntentHint { Action = "verify" };
            Assert.AreEqual(StepFlag.Verify, StepFlagClassifier.Classify(hint));
        }

        [Test]
        public void Classify_Action_Click()
        {
            var hint = new IntentHint { Action = "click" };
            Assert.AreEqual(StepFlag.Action, StepFlagClassifier.Classify(hint));
        }

        [Test]
        public void Classify_Action_Fill()
        {
            var hint = new IntentHint { Action = "fill" };
            Assert.AreEqual(StepFlag.Action, StepFlagClassifier.Classify(hint));
        }

        [Test]
        public void Classify_Action_Select()
        {
            var hint = new IntentHint { Action = "select" };
            Assert.AreEqual(StepFlag.Action, StepFlagClassifier.Classify(hint));
        }

        [Test]
        public void Classify_Null_Action()
        {
            var hint = new IntentHint { Action = null };
            Assert.AreEqual(StepFlag.Action, StepFlagClassifier.Classify(hint));
        }

        [Test]
        public void Classify_Empty_Action()
        {
            var hint = new IntentHint { Action = "" };
            Assert.AreEqual(StepFlag.Action, StepFlagClassifier.Classify(hint));
        }
    }
}
