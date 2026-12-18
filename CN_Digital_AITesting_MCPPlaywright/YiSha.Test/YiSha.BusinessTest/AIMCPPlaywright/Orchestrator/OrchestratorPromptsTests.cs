using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    [TestFixture]
    public class OrchestratorPromptsTests
    {
        [Test]
        public void StandardizeSystem_ShouldNotBeEmpty()
        {
            OrchestratorPrompts.STANDARDIZE_SYSTEM.Should().NotBeNullOrEmpty();
        }

        [Test]
        public void StandardizeSystem_ShouldContainDifyRules_LanguageEnforcement()
        {
            var prompt = OrchestratorPrompts.STANDARDIZE_SYSTEM;
            prompt.Should().Contain("\u8BED\u8A00\u5F3A\u5236");
            prompt.Should().Contain("Open");
            prompt.Should().Contain("Verify");
            prompt.Should().Contain("Check");
            prompt.Should().Contain("Validate");
            prompt.Should().Contain("Confirm");
        }

        [Test]
        public void StandardizeSystem_ShouldContainDifyRules_StructuredProcessing()
        {
            /* P3-Update: prompt 已演进，"结构化处理"等旧关键词被新规则替代。
             * 新 prompt 用"结构化的JSON格式""点击按钮""打开页面""等待页面加载完毕"
             * "拆分为原子操作""去重"等更精确的描述。 */
            var prompt = OrchestratorPrompts.STANDARDIZE_SYSTEM;
            prompt.Should().Contain("\u7ED3\u6784\u5316\u7684JSON\u683C\u5F0F", "prompt 应包含结构化 JSON 格式描述");
            prompt.Should().Contain("\u70B9\u51FB\u6309\u94AE");
            prompt.Should().Contain("\u6253\u5F00\u9875\u9762");
            prompt.Should().Contain("\u7B49\u5F85\u9875\u9762\u52A0\u8F7D\u5B8C\u6BD5");
            prompt.Should().Contain("\u62C6\u5206\u4E3A\u539F\u5B50\u64CD\u4F5C", "prompt 应包含拆分为原子操作的规则");
            prompt.Should().Contain("\u53BB\u91CD", "prompt 应包含去重规则");
        }

        [Test]
        public void StandardizeSystem_ShouldContainDifyRules_PrecisionMatching()
        {
            /* P3-Update: 旧"精确匹配"已被"保留原始元素描述符"规则替代——
             * 更强调逐字保留元素描述符，禁止语义转换。 */
            var prompt = OrchestratorPrompts.STANDARDIZE_SYSTEM;
            prompt.Should().Contain("\u4FDD\u7559\u539F\u59CB\u5143\u7D20\u63CF\u8FF0\u7B26", "prompt 应包含保留原始元素描述符规则");
            prompt.Should().Contain("\u7981\u6B62\u8BED\u4E49\u8F6C\u6362", "prompt 应禁止语义转换");
        }

        [Test]
        public void StandardizeSystem_ShouldContainDifyRules_PriorityRules()
        {
            /* P3-Update: 旧"优先级规则"已被"步骤保留规则（HIGHEST PRIORITY）"替代——
             * 更强调禁止删除/跳过/合并原始步骤。 */
            var prompt = OrchestratorPrompts.STANDARDIZE_SYSTEM;
            prompt.Should().Contain("\u6B65\u9AA4\u4FDD\u7559\u89C4\u5219", "prompt 应包含步骤保留规则");
            prompt.Should().Contain("HIGHEST PRIORITY");
            prompt.Should().Contain("\u7981\u6B62\u5220\u9664\u3001\u8DF3\u8FC7\u6216\u5408\u5E76\u4EFB\u4F55\u539F\u59CB\u6D4B\u8BD5\u6B65\u9AA4");
        }

        [Test]
        public void StandardizeSystem_ShouldContainDifyRules_FormatEnforcement()
        {
            var prompt = OrchestratorPrompts.STANDARDIZE_SYSTEM;
            prompt.Should().Contain("\u683C\u5F0F\u5F3A\u5236");
            prompt.Should().Contain("\u5355\u884CJSON");
            prompt.Should().Contain("\u65E0\u6362\u884C\u548C\u7A7A\u683C");
            prompt.Should().Contain("step_no");
            prompt.Should().Contain("action");
            prompt.Should().Contain("expectation");
        }

        [Test]
        public void StandardizeSystem_ShouldContainDifyOutputExamples_Chinese()
        {
            /* P3-Update: 中文示例包含"输入中文时"，加载描述用"等待页面加载完毕"
             * （旧"等待首页加载"已被更通用的"等待页面加载完毕"替代） */
            var prompt = OrchestratorPrompts.STANDARDIZE_SYSTEM;
            prompt.Should().Contain("\u8F93\u5165\u4E2D\u6587\u65F6");
            prompt.Should().Contain("\u7B49\u5F85\u9875\u9762\u52A0\u8F7D\u5B8C\u6BD5", "prompt 应包含等待页面加载完毕的中文描述");
        }

        [Test]
        public void StandardizeSystem_ShouldContainDifyOutputExamples_English()
        {
            var prompt = OrchestratorPrompts.STANDARDIZE_SYSTEM;
            prompt.Should().Contain("\u8F93\u5165\u82F1\u6587\u65F6");
            prompt.Should().Contain("Wait for homepage to load");
        }

        [Test]
        public void GenerateScriptSystem_ShouldNotBeEmpty()
        {
            OrchestratorScriptGenPrompt.GENERATE_SCRIPT_SYSTEM.Should().NotBeNullOrEmpty();
        }

        [Test]
        public void GenerateScriptSystem_ShouldContainInputSpecification()
        {
            var prompt = OrchestratorScriptGenPrompt.GENERATE_SCRIPT_SYSTEM;
            prompt.Should().Contain("\u8F93\u5165\u89C4\u8303");
            prompt.Should().Contain("step_no");
            prompt.Should().Contain("action");
            prompt.Should().Contain("expectation");
        }

        [Test]
        public void GenerateScriptSystem_ShouldContainSelectorStrategy()
        {
            var prompt = OrchestratorScriptGenPrompt.GENERATE_SCRIPT_SYSTEM;
            prompt.Should().Contain("\u9009\u62E9\u5668\u7B56\u7565");
            prompt.Should().Contain("CSS");
            prompt.Should().Contain("XPath");
            prompt.Should().Contain("get_by_role");
        }

        [Test]
        public void GenerateScriptSystem_ShouldContainPageLoadWaiting()
        {
            var prompt = OrchestratorScriptGenPrompt.GENERATE_SCRIPT_SYSTEM;
            prompt.Should().Contain("domcontentloaded");
            prompt.Should().Contain("wait_for_load_state");
            prompt.Should().Contain("禁止使用 networkidle");
        }

        [Test]
        public void GenerateScriptSystem_ShouldContainExceptionHandling()
        {
            var prompt = OrchestratorScriptGenPrompt.GENERATE_SCRIPT_SYSTEM;
            prompt.Should().Contain("try-except");
            prompt.Should().Contain("TimeoutError");
        }

        [Test]
        public void GenerateScriptSystem_ShouldContainSuccessReturnFormat()
        {
            var prompt = OrchestratorScriptGenPrompt.GENERATE_SCRIPT_SYSTEM;
            prompt.Should().Contain("\"status\": \"passed\"");
        }

        [Test]
        public void GenerateScriptSystem_ShouldContainFailedReturnFormat()
        {
            var prompt = OrchestratorScriptGenPrompt.GENERATE_SCRIPT_SYSTEM;
            prompt.Should().Contain("\"status\": \"failed\"");
            prompt.Should().Contain("\"error\"");
        }

        [Test]
        public void GenerateScriptSystem_ShouldContainUrlHandling_GotoDirectly()
        {
            var prompt = OrchestratorScriptGenPrompt.GENERATE_SCRIPT_SYSTEM;
            prompt.Should().Contain("page.goto");
        }

        [Test]
        public void GenerateScriptSystem_ShouldContainLocatorStrictnessRules()
        {
            var prompt = OrchestratorScriptGenPrompt.GENERATE_SCRIPT_SYSTEM;
            prompt.Should().Contain("\u5B9A\u4F4D\u5668\u4E25\u683C\u6027");
        }

        [Test]
        public void GenerateScriptSystem_ShouldForbidMarkdownBlock()
        {
            var prompt = OrchestratorScriptGenPrompt.GENERATE_SCRIPT_SYSTEM;
            prompt.Should().Contain("\u7981\u6B62\u8F93\u51FA\u4EFB\u4F55Markdown");
        }

        [Test]
        public void GenerateScriptSystem_ShouldContainTestIndependenceRule()
        {
            var prompt = OrchestratorScriptGenPrompt.GENERATE_SCRIPT_SYSTEM;
            prompt.Should().Contain("\u6D4B\u8BD5\u7528\u4F8B\u72EC\u7ACB\u6027");
        }

        [Test]
        public void GenerateScriptSystem_ShouldContainPreviousFailureReference()
        {
            var prompt = OrchestratorScriptGenPrompt.GENERATE_SCRIPT_SYSTEM;
            prompt.Should().Contain("\u4E0A\u4E00\u6B21\u5931\u8D25\u4FE1\u606F");
            prompt.Should().Contain("\u907F\u514D\u91CD\u590D\u76F8\u540C\u5931\u8D25\u539F\u56E0");
        }

        /// <summary>
        /// v6.0 P2: prompt 应包含 Input Modes section（区分 Mode 1 首次标准化 vs Mode 2 重新标准化）
        /// </summary>
        [Test]
        public void StandardizeSystem_ShouldContainInputModesSection()
        {
            var prompt = OrchestratorPrompts.STANDARDIZE_SYSTEM;
            prompt.Should().Contain("Input Modes", "prompt 应包含 Input Modes section");
            prompt.Should().Contain("Mode 1", "prompt 应包含 Mode 1 描述");
            prompt.Should().Contain("Mode 2", "prompt 应包含 Mode 2 描述");
        }

        [Test]
        public void StandardizeSystem_ShouldContainMode1_FirstStandardizationRules()
        {
            var prompt = OrchestratorPrompts.STANDARDIZE_SYSTEM;
            prompt.Should().Contain("First Standardization", "Mode 1 应命名为 First Standardization");
            prompt.Should().Contain("Run From Start", "Mode 1 应关联 Run From Start 场景");
        }

        [Test]
        public void StandardizeSystem_ShouldContainMode2_ReStandardizationRules()
        {
            var prompt = OrchestratorPrompts.STANDARDIZE_SYSTEM;
            prompt.Should().Contain("Re-Standardization", "Mode 2 应命名为 Re-Standardization");
            prompt.Should().Contain("Run Standard", "Mode 2 应关联 Run Standard 场景");
            /* Mode 2 核心约束：只重新生成 intent_hint，不改 action/expectation/step_no */
            prompt.Should().Contain("\u4EC5\u91CD\u65B0\u751F\u6210 intent_hint", "Mode 2 应强调只重新生成 intent_hint");
            prompt.Should().Contain("\u7981\u6B62\u62C6\u5206\u6216\u5408\u5E76\u6B65\u9AA4", "Mode 2 应禁止拆分/合并步骤");
            prompt.Should().Contain("\u7981\u6B62\u6539\u5199 action \u6587\u672C", "Mode 2 应禁止改写 action 文本");
            prompt.Should().Contain("\u7981\u6B62\u6539\u5199 expectation \u6587\u672C", "Mode 2 应禁止改写 expectation 文本");
        }

        [Test]
        public void StandardizeSystem_ShouldContainModeDetectionRules()
        {
            var prompt = OrchestratorPrompts.STANDARDIZE_SYSTEM;
            prompt.Should().Contain("\u6A21\u5F0F\u5224\u65AD\u89C4\u5219", "prompt 应包含模式判断规则");
            /* 判断规则：input 有 intent_hint → Mode 2；无 intent_hint → Mode 1 */
            prompt.Should().Contain("intent_hint \u5B57\u6BB5\u4E14\u975E\u7A7A", "应描述 Mode 2 的判断条件");
            prompt.Should().Contain("intent_hint \u5B57\u6BB5\uFF0C\u6216 intent_hint \u4E3A\u7A7A", "应描述 Mode 1 的判断条件");
        }
    }
}