using FluentAssertions;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Unit tests for IntentHintParser.Parse — fault-tolerant JSON parsing
    /// of IntentHint strings, with focus on RecordedLocator and ContainerAnchor
    /// dual-path extraction (top-level vs nested target.semantic_locator).
    ///
    /// Spec: recorder-selector-first-location/spec.md "Recorded Locator in IntentHint"
    ///   — IntentHintParser must extract recorded_locator from both:
    ///     1. target.semantic_locator.recorded_locator (recorded format from nl_converter)
    ///     2. recorded_locator (top-level, EAD-injected or FastPath format)
    /// </summary>
    [TestFixture]
    public class IntentHintParserTests
    {
        // ---- Null / empty / invalid input ----

        [Test]
        public void Parse_NullInput_ReturnsNull()
        {
            IntentHintParser.Parse(null).Should().BeNull();
        }

        [Test]
        public void Parse_EmptyString_ReturnsNull()
        {
            IntentHintParser.Parse("").Should().BeNull();
        }

        [Test]
        public void Parse_WhitespaceOnly_ReturnsNull()
        {
            IntentHintParser.Parse("   ").Should().BeNull();
        }

        [Test]
        public void Parse_InvalidJson_ReturnsNull()
        {
            IntentHintParser.Parse("not valid json {{{").Should().BeNull();
        }

        // ---- Basic fields ----

        [Test]
        public void Parse_BasicFields_ExtractsContextActionTargetTypeLabelValue()
        {
            var json = "{\"context\":\"form\",\"action\":\"click\",\"target_type\":\"button\",\"label\":\"Submit\",\"value\":\"\"}";
            var hint = IntentHintParser.Parse(json);

            hint.Should().NotBeNull();
            hint.Context.Should().Be("form");
            hint.Action.Should().Be("click");
            hint.TargetType.Should().Be("button");
            hint.Label.Should().Be("Submit");
            hint.Value.Should().Be("");
        }

        [Test]
        public void Parse_PressKeycode_ReadsKeycodeAndMetastate()
        {
            var json = "{\"context\":\"page\",\"action\":\"press_keycode\",\"target_type\":\"element\","
                     + "\"label\":\"Ctrl+C\",\"keycode\":31,\"metastate\":4096}";
            var hint = IntentHintParser.Parse(json);

            hint.Should().NotBeNull();
            hint.Action.Should().Be("press_keycode");
            hint.Keycode.Should().Be(31);
            hint.Metastate.Should().Be(4096);
        }

        [Test]
        public void Parse_PressKeycode_NumericStringKeycode_IsAccepted()
        {
            var hint = IntentHintParser.Parse("{\"action\":\"press_keycode\",\"keycode\":\"29\",\"metastate\":\"4096\"}");

            hint.Should().NotBeNull();
            hint.Keycode.Should().Be(29);
            hint.Metastate.Should().Be(4096);
        }

        [Test]
        public void Parse_MalformedKeycode_IgnoredWithoutDroppingHint()
        {
            var hint = IntentHintParser.Parse("{\"action\":\"press_keycode\",\"label\":\"Ctrl+C\",\"keycode\":\"ctrl\"}");

            hint.Should().NotBeNull("a bad optional field must not null out the whole hint");
            hint.Label.Should().Be("Ctrl+C");
            hint.Keycode.Should().BeNull();
            hint.Metastate.Should().BeNull();
        }

        [Test]
        public void Parse_NonKeyHint_LeavesKeycodeAndMetastateNull()
        {
            var hint = IntentHintParser.Parse("{\"action\":\"click\",\"label\":\"New mail\"}");

            hint.Keycode.Should().BeNull();
            hint.Metastate.Should().BeNull();
        }

        [Test]
        public void Parse_MobileLocatorObjectValue_KeepsLocatorAndLeavesValueNull()
        {
            var json = "{\"context\":\"app\",\"action\":\"navigate\",\"target_type\":\"element\","
                     + "\"target\":{\"type\":\"element\",\"value\":{\"strategy\":\"accessibility_id\",\"value\":\"Outlook\"},"
                     + "\"semantic_locator\":{\"label\":\"Outlook\"}},"
                     + "\"label\":\"Outlook\",\"wait_navigation\":true,\"expected\":\"the 'Outlook' element exists\","
                     + "\"value\":{\"strategy\":\"accessibility_id\",\"value\":\"Outlook\"}}";
            var hint = IntentHintParser.Parse(json);

            hint.Should().NotBeNull();
            hint.Action.Should().Be("navigate");
            hint.Label.Should().Be("Outlook");
            hint.Value.Should().BeNull();
            hint.ValueLocator.Should().NotBeNull();
            hint.ValueLocator["strategy"].Value<string>().Should().Be("accessibility_id");
            hint.ValueLocator["value"].Value<string>().Should().Be("Outlook");
        }

        [Test]
        public void Parse_MobileLocatorOnlyInNestedTarget_KeepsLocator()
        {
            var json = "{\"action\":\"click\",\"target\":{\"type\":\"element\","
                     + "\"value\":{\"strategy\":\"class_name\",\"value\":\"android.widget.Button\"}}}";
            var hint = IntentHintParser.Parse(json);

            hint.Should().NotBeNull();
            hint.Value.Should().BeNull();
            hint.ValueLocator["strategy"].Value<string>().Should().Be("class_name");
        }

        [Test]
        public void Parse_StringValue_LeavesLocatorNull()
        {
            var hint = IntentHintParser.Parse("{\"action\":\"fill\",\"label\":\"Name\",\"value\":\"abc\"}");

            hint.Value.Should().Be("abc");
            hint.ValueLocator.Should().BeNull();
        }

        [Test]
        public void Parse_TableFields_ExtractsColumnAndRow()
        {
            var json = "{\"context\":\"table\",\"action\":\"click\",\"target_type\":\"cell\",\"column\":\"Status\",\"row\":\"first\"}";
            var hint = IntentHintParser.Parse(json);

            hint.Should().NotBeNull();
            hint.Column.Should().Be("Status");
            hint.Row.Should().Be("first");
        }

        [Test]
        public void Parse_NumericAndBoolFields_ExtractsCorrectly()
        {
            var json = "{\"inherits_label_from\":3,\"wait_navigation\":true,\"expected\":false}";
            var hint = IntentHintParser.Parse(json);

            hint.Should().NotBeNull();
            hint.InheritsLabelFrom.Should().Be(3);
            hint.WaitNavigation.Should().BeTrue();
            hint.Expected.Should().BeFalse();
        }

        [Test]
        public void Parse_MissingOptionalFields_ReturnsNullForThoseFields()
        {
            var json = "{\"action\":\"click\"}";
            var hint = IntentHintParser.Parse(json);

            hint.Should().NotBeNull();
            hint.Action.Should().Be("click");
            hint.Context.Should().BeNull();
            hint.Label.Should().BeNull();
            hint.InheritsLabelFrom.Should().BeNull();
            hint.ContainerAnchor.Should().BeNull();
            hint.RecordedLocator.Should().BeNull();
        }

        // ---- P-Fix-NestedContext: context nested-schema fallback ----

        [Test]
        public void Parse_NestedContext_TargetSemanticLocator_Extracted()
        {
            // P-Fix-NestedContext: recorder/inline intent_hint payloads nest
            // context inside target.semantic_locator (MCP StructuredIntent
            // shape). Evidence: runGuid=9cffe008 Step1 — hint had
            // target.semantic_locator.context="menu" but Context parsed as
            // null → IntentDirect missing_field → LLM fallback.
            var json = "{\"action\":\"select\",\"target\":{\"type\":\"menu_item\",\"label\":\"Testing Coworker\",\"semantic_locator\":{\"context\":\"menu\",\"label\":\"Testing Coworker\"},\"value\":\"Testing Coworker\"}}";
            var hint = IntentHintParser.Parse(json);

            hint.Should().NotBeNull();
            hint.Context.Should().Be("menu");
            hint.Action.Should().Be("select");
            hint.TargetType.Should().Be("menu_item");
            hint.Label.Should().Be("Testing Coworker");
        }

        [Test]
        public void Parse_NestedContext_TargetContext_Extracted()
        {
            var json = "{\"action\":\"click\",\"target\":{\"type\":\"button\",\"context\":\"modal\"}}";
            var hint = IntentHintParser.Parse(json);

            hint.Should().NotBeNull();
            hint.Context.Should().Be("modal");
        }

        [Test]
        public void Parse_NestedContext_PascalCaseTargetSemanticLocator_Extracted()
        {
            var json = "{\"Action\":\"fill\",\"Target\":{\"Type\":\"input\",\"SemanticLocator\":{\"Context\":\"form\"}}}";
            var hint = IntentHintParser.Parse(json);

            hint.Should().NotBeNull();
            hint.Context.Should().Be("form");
        }

        [Test]
        public void Parse_NestedContext_TopLevelTakesPrecedenceOverNested()
        {
            // ?? returns left side if not null: top-level context wins when
            // both flat and nested forms are present.
            var json = "{\"context\":\"table\",\"target\":{\"semantic_locator\":{\"context\":\"modal\"}}}";
            var hint = IntentHintParser.Parse(json);

            hint.Should().NotBeNull();
            hint.Context.Should().Be("table");
        }

        // ---- ContainerAnchor extraction (dual-path) ----

        [Test]
        public void Parse_ContainerAnchor_TopLevel_ExtractsAsCompactJson()
        {
            var json = "{\"action\":\"click\",\"container_anchor\":{\"heading\":\"QA\",\"card_selector\":\"div.card:has(h3)\"}}";
            var hint = IntentHintParser.Parse(json);

            hint.Should().NotBeNull();
            hint.ContainerAnchor.Should().NotBeNullOrEmpty();
            // Verify the stored value is compact JSON
            var anchor = JObject.Parse(hint.ContainerAnchor);
            anchor["heading"].Value<string>().Should().Be("QA");
            anchor["card_selector"].Value<string>().Should().Be("div.card:has(h3)");
        }

        [Test]
        public void Parse_ContainerAnchor_NestedSemanticLocator_ExtractsAsCompactJson()
        {
            var json = "{\"action\":\"toggle\",\"target\":{\"semantic_locator\":{\"container_anchor\":{\"heading\":\"Settings\",\"heading_tag\":\"h4\"}}}}";
            var hint = IntentHintParser.Parse(json);

            hint.Should().NotBeNull();
            hint.ContainerAnchor.Should().NotBeNullOrEmpty();
            var anchor = JObject.Parse(hint.ContainerAnchor);
            anchor["heading"].Value<string>().Should().Be("Settings");
            anchor["heading_tag"].Value<string>().Should().Be("h4");
        }

        [Test]
        public void Parse_ContainerAnchor_NestedTakesPrecedenceOverTopLevel()
        {
            // ?? returns left side if not null: nested path is checked first,
            // so when both exist, nested wins.
            var json = "{\"container_anchor\":{\"heading\":\"TopLevel\"},\"target\":{\"semantic_locator\":{\"container_anchor\":{\"heading\":\"Nested\"}}}}";
            var hint = IntentHintParser.Parse(json);

            hint.Should().NotBeNull();
            var anchor = JObject.Parse(hint.ContainerAnchor);
            anchor["heading"].Value<string>().Should().Be("Nested");
        }

        // ---- RecordedLocator extraction (dual-path) ----

        [Test]
        public void Parse_RecordedLocator_TopLevel_ExtractsAsCompactJson()
        {
            var json = "{\"action\":\"click\",\"recorded_locator\":{\"css_selector\":\"button.save\",\"ordinal_index\":2}}";
            var hint = IntentHintParser.Parse(json);

            hint.Should().NotBeNull();
            hint.RecordedLocator.Should().NotBeNullOrEmpty();
            var rl = JObject.Parse(hint.RecordedLocator);
            rl["css_selector"].Value<string>().Should().Be("button.save");
            rl["ordinal_index"].Value<int>().Should().Be(2);
        }

        [Test]
        public void Parse_RecordedLocator_NestedSemanticLocator_ExtractsAsCompactJson()
        {
            var json = "{\"action\":\"click\",\"target\":{\"semantic_locator\":{\"recorded_locator\":{\"css_selector\":\"#submit\",\"depth_path\":\"main>div>button\",\"composite_key\":\"button|btn|1|QA\"}}}}";
            var hint = IntentHintParser.Parse(json);

            hint.Should().NotBeNull();
            hint.RecordedLocator.Should().NotBeNullOrEmpty();
            var rl = JObject.Parse(hint.RecordedLocator);
            rl["css_selector"].Value<string>().Should().Be("#submit");
            rl["depth_path"].Value<string>().Should().Be("main>div>button");
            rl["composite_key"].Value<string>().Should().Be("button|btn|1|QA");
        }

        [Test]
        public void Parse_RecordedLocator_NestedTakesPrecedenceOverTopLevel()
        {
            // ?? returns left side if not null: nested path is checked first,
            // so when both exist, nested wins.
            var json = "{\"recorded_locator\":{\"css_selector\":\"button.top\"},\"target\":{\"semantic_locator\":{\"recorded_locator\":{\"css_selector\":\"button.nested\"}}}}";
            var hint = IntentHintParser.Parse(json);

            hint.Should().NotBeNull();
            var rl = JObject.Parse(hint.RecordedLocator);
            rl["css_selector"].Value<string>().Should().Be("button.nested");
        }

        // ---- Both ContainerAnchor and RecordedLocator ----

        [Test]
        public void Parse_BothAnchors_NestedPath_ExtractsBoth()
        {
            var json = "{\"action\":\"toggle\",\"target\":{\"semantic_locator\":{\"container_anchor\":{\"heading\":\"QA\"},\"recorded_locator\":{\"css_selector\":\"button.toggle\"}}}}";
            var hint = IntentHintParser.Parse(json);

            hint.Should().NotBeNull();
            hint.ContainerAnchor.Should().NotBeNullOrEmpty();
            hint.RecordedLocator.Should().NotBeNullOrEmpty();

            var anchor = JObject.Parse(hint.ContainerAnchor);
            anchor["heading"].Value<string>().Should().Be("QA");

            var rl = JObject.Parse(hint.RecordedLocator);
            rl["css_selector"].Value<string>().Should().Be("button.toggle");
        }

        [Test]
        public void Parse_BothAnchors_TopLevel_ExtractsBoth()
        {
            var json = "{\"action\":\"click\",\"container_anchor\":{\"heading\":\"H\"},\"recorded_locator\":{\"css_selector\":\"btn\"}}";
            var hint = IntentHintParser.Parse(json);

            hint.Should().NotBeNull();
            hint.ContainerAnchor.Should().NotBeNullOrEmpty();
            hint.RecordedLocator.Should().NotBeNullOrEmpty();
        }

        [Test]
        public void Parse_BothAnchors_MixedPaths_ExtractsBoth()
        {
            // container_anchor top-level, recorded_locator nested
            var json = "{\"action\":\"click\",\"container_anchor\":{\"heading\":\"Top\"},\"target\":{\"semantic_locator\":{\"recorded_locator\":{\"css_selector\":\"btn.nested\"}}}}";
            var hint = IntentHintParser.Parse(json);

            hint.Should().NotBeNull();
            var anchor = JObject.Parse(hint.ContainerAnchor);
            anchor["heading"].Value<string>().Should().Be("Top");

            var rl = JObject.Parse(hint.RecordedLocator);
            rl["css_selector"].Value<string>().Should().Be("btn.nested");
        }

        [Test]
        public void Parse_NoAnchors_BothFieldsNull()
        {
            var json = "{\"action\":\"navigate\",\"target_type\":\"body\"}";
            var hint = IntentHintParser.Parse(json);

            hint.Should().NotBeNull();
            hint.ContainerAnchor.Should().BeNull();
            hint.RecordedLocator.Should().BeNull();
        }

        // ---- ContainerAnchor / RecordedLocator stored as compact JSON ----

        [Test]
        public void Parse_ContainerAnchor_StoredAsCompactJsonNoWhitespace()
        {
            var json = "{\"container_anchor\":{\"heading\":\"QA\",\"card_selector\":\"div.x\"}}";
            var hint = IntentHintParser.Parse(json);

            // Formatting.None produces compact JSON without spaces
            hint.ContainerAnchor.Should().NotContain(" ");
            hint.ContainerAnchor.Should().StartWith("{");
            hint.ContainerAnchor.Should().EndWith("}");
        }

        [Test]
        public void Parse_RecordedLocator_StoredAsCompactJsonNoWhitespace()
        {
            var json = "{\"recorded_locator\":{\"css_selector\":\"btn\",\"ordinal_index\":1}}";
            var hint = IntentHintParser.Parse(json);

            hint.RecordedLocator.Should().NotContain(" ");
            hint.RecordedLocator.Should().StartWith("{");
            hint.RecordedLocator.Should().EndWith("}");
        }

        // ---- Round-trip via TestStep.ParsedIntentHint ----

        [Test]
        public void TestStep_ParsedIntentHint_ParsesRecordedLocatorFromIntentHint()
        {
            var intentHintJson = "{\"action\":\"click\",\"recorded_locator\":{\"css_selector\":\"button#go\",\"ordinal_index\":0}}";
            var step = new TestStep { StepNo = 1, Action = "Click Go", IntentHint = intentHintJson };

            var parsed = step.ParsedIntentHint;

            parsed.Should().NotBeNull();
            parsed.RecordedLocator.Should().NotBeNullOrEmpty();
            var rl = JObject.Parse(parsed.RecordedLocator);
            rl["css_selector"].Value<string>().Should().Be("button#go");
        }

        [Test]
        public void TestStep_ParsedIntentHint_EmptyIntentHint_ReturnsNull()
        {
            var step = new TestStep { StepNo = 1, Action = "Click", IntentHint = "" };
            step.ParsedIntentHint.Should().BeNull();
        }
    }
}
