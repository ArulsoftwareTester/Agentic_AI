using System;
using System.IO;
using System.Linq;
using System.Reflection;
using FluentAssertions;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Unit tests for IntentHintValidator / IntentHintSchema (C# mirror of
    /// Python src/mcp_server/intent_models.py).
    ///
    /// Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Section 3 Phase P1 Milestone 2.
    ///
    /// Test categories mirror Python tests/test_intent_models.py (12 categories A-L)
    /// plus Category M (SchemaSync) which is C#-specific and verifies the const
    /// arrays match the generated intent_hint.schema.json file from the Python side.
    ///
    /// Categories:
    ///   A  ValidInputs          — each action/target_type/assertion_type parametric
    ///   B  MissingRequired      — missing action, empty dict, missing assertion.type
    ///   C  UnknownExtras         — top-level extra, nested extras, typo detection
    ///   D  InvalidLiterals       — case-sensitive, invalid enum values
    ///   E  NestedStructures      — container_anchor full/partial, ref_step
    ///   F  FlatNormalization     — flat→nested, no override, no mutation, idempotent
    ///   H  ValidationResultStruct — violations list, field names, summary
    ///   J  RoundTrip            — JSON serialize/deserialize + revalidate
    ///   K  EdgeCases            — empty, Chinese, Unicode, null vs missing, negatives
    ///   L  RealWorldExamples    — centrifuge step1, state_changed, row_filter_match
    ///   M  SchemaSync           — C# const arrays vs generated JSON Schema file
    /// </summary>
    [TestFixture]
    public class IntentHintSchemaTests
    {
        // ─────────────────────────────────────────────────────────────────────
        // Category A — ValidInputs (parametric)
        // ─────────────────────────────────────────────────────────────────────

        [Test]
        public void A_Minimal_ActionOnly_Valid()
        {
            var result = Validate("{\"action\":\"click\"}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [TestCaseSource(nameof(AllActions))]
        public void A_Each_Action_Value_Valid(string action)
        {
            var result = Validate($"{{\"action\":\"{action}\"}}");
            result.IsValid.Should().BeTrue($"action={action}: {result.GetSummary()}");
        }

        [TestCaseSource(nameof(AllTargetTypes))]
        public void A_Each_Target_Type_Value_Valid(string tt)
        {
            var result = Validate($"{{\"action\":\"click\",\"target_type\":\"{tt}\"}}");
            result.IsValid.Should().BeTrue($"target_type={tt}: {result.GetSummary()}");
        }

        [TestCaseSource(nameof(AllAssertionTypes))]
        public void A_Each_Assertion_Type_Value_Valid(string at)
        {
            var result = Validate($"{{\"action\":\"verify\",\"assertion\":{{\"type\":\"{at}\"}}}}");
            result.IsValid.Should().BeTrue($"assertion.type={at}: {result.GetSummary()}");
        }

        [TestCaseSource(nameof(AllOperators))]
        public void A_Each_Operator_Value_Valid(string op)
        {
            var result = Validate($"{{\"action\":\"verify\",\"assertion\":{{\"type\":\"text\",\"operator\":\"{op}\"}}}}");
            result.IsValid.Should().BeTrue($"operator={op}: {result.GetSummary()}");
        }

        [TestCaseSource(nameof(AllContexts))]
        public void A_Each_Context_Value_Valid(string ctx)
        {
            var result = Validate($"{{\"action\":\"click\",\"context\":\"{ctx}\"}}");
            result.IsValid.Should().BeTrue($"context={ctx}: {result.GetSummary()}");
        }

        [Test]
        public void A_Full_Nested_Shape_Valid()
        {
            var json = @"
{
  ""action"": ""click"",
  ""target"": {
    ""type"": ""button"",
    ""semantic_locator"": {
      ""context"": ""form"",
      ""label"": ""Save"",
      ""container_anchor"": { ""heading"": ""Form Section"", ""card"": ""QA"" }
    },
    ""value"": ""x""
  },
  ""assertion"": { ""type"": ""visible"", ""operator"": ""equals"" },
  ""expectation"": ""button should be visible"",
  ""highlight"": true,
  ""wait_navigation"": false
}";
            var result = Validate(json);
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        // ─────────────────────────────────────────────────────────────────────
        // Category B — MissingRequired
        // ─────────────────────────────────────────────────────────────────────

        [Test]
        public void B_Missing_Action_Reports_MissingRequired()
        {
            var result = Validate("{\"target_type\":\"button\"}");
            result.IsValid.Should().BeFalse();
            result.Violations.Should().Contain(v => v.Field == "action" && v.Type == IntentHintValidator.TypeMissingRequired);
        }

        [Test]
        public void B_Empty_Dict_Reports_MissingAction()
        {
            var result = Validate("{}");
            result.IsValid.Should().BeFalse();
            result.Violations.Should().Contain(v => v.Field == "action");
        }

        [Test]
        public void B_Assertion_Missing_Type_Reports_MissingRequired()
        {
            var result = Validate("{\"action\":\"verify\",\"assertion\":{\"operator\":\"equals\"}}");
            result.IsValid.Should().BeFalse();
            result.Violations.Should().Contain(v => v.Field == "assertion.type");
        }

        [Test]
        public void B_Target_Missing_Type_Is_Allowed()
        {
            // target.type is Optional; only action is required at root.
            var result = Validate("{\"action\":\"click\",\"target\":{\"semantic_locator\":{\"label\":\"X\"}}}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        // ─────────────────────────────────────────────────────────────────────
        // Category C — UnknownExtras (extra="forbid" equivalent)
        // ─────────────────────────────────────────────────────────────────────

        [Test]
        public void C_Top_Level_Extra_Reports_UnknownField()
        {
            var result = Validate("{\"action\":\"click\",\"unknown_field\":\"x\"}");
            result.IsValid.Should().BeFalse();
            result.Violations.Should().Contain(v => v.Field == "unknown_field" && v.Type == IntentHintValidator.TypeUnknownField);
        }

        [Test]
        public void C_Nested_Target_Extra_Reports_UnknownField()
        {
            var result = Validate("{\"action\":\"click\",\"target\":{\"type\":\"button\",\"bogus\":1}}");
            result.IsValid.Should().BeFalse();
            result.Violations.Should().Contain(v => v.Field == "target.bogus");
        }

        [Test]
        public void C_Nested_SemanticLocator_Extra_Reports_UnknownField()
        {
            var result = Validate("{\"action\":\"click\",\"target\":{\"semantic_locator\":{\"label\":\"X\",\"oops\":true}}}");
            result.IsValid.Should().BeFalse();
            result.Violations.Should().Contain(v => v.Field == "target.semantic_locator.oops");
        }

        [Test]
        public void C_Assertion_Extra_Reports_UnknownField()
        {
            var result = Validate("{\"action\":\"verify\",\"assertion\":{\"type\":\"text\",\"junk\":\"y\"}}");
            result.IsValid.Should().BeFalse();
            result.Violations.Should().Contain(v => v.Field == "assertion.junk");
        }

        [Test]
        public void C_Container_Anchor_Extra_Reports_UnknownField()
        {
            var result = Validate("{\"action\":\"click\",\"container_anchor\":{\"heading\":\"X\",\"bad_field\":\"y\"}}");
            result.IsValid.Should().BeFalse();
            result.Violations.Should().Contain(v => v.Field == "target.semantic_locator.container_anchor.bad_field");
        }

        [Test]
        public void C_Typo_Field_Name_Reports_UnknownField()
        {
            // Common typo: "actoin" instead of "action"
            var result = Validate("{\"actoin\":\"click\"}");
            result.IsValid.Should().BeFalse();
            // Should report BOTH unknown_field AND missing_required
            result.Violations.Should().Contain(v => v.Field == "actoin" && v.Type == IntentHintValidator.TypeUnknownField);
            result.Violations.Should().Contain(v => v.Field == "action" && v.Type == IntentHintValidator.TypeMissingRequired);
        }

        [Test]
        public void C_Typo_Target_Type_Reports_UnknownField()
        {
            // Common typo: "targe_type" instead of "target_type"
            var result = Validate("{\"action\":\"click\",\"targe_type\":\"button\"}");
            result.IsValid.Should().BeFalse();
            result.Violations.Should().Contain(v => v.Field == "targe_type");
        }

        // ─────────────────────────────────────────────────────────────────────
        // Category D — InvalidLiterals (case-sensitive, invalid enum)
        // ─────────────────────────────────────────────────────────────────────

        [Test]
        public void D_Invalid_Action_Reports_InvalidLiteral()
        {
            var result = Validate("{\"action\":\"clik\"}"); // typo
            result.IsValid.Should().BeFalse();
            result.Violations.Should().Contain(v => v.Field == "action" && v.Type == IntentHintValidator.TypeInvalidLiteral);
        }

        [Test]
        public void D_Action_Case_Sensitive()
        {
            var result = Validate("{\"action\":\"Click\"}"); // capital C
            result.IsValid.Should().BeFalse();
            result.Violations.Should().Contain(v => v.Field == "action" && v.Type == IntentHintValidator.TypeInvalidLiteral);
        }

        [Test]
        public void D_Invalid_Target_Type_Reports_InvalidLiteral()
        {
            var result = Validate("{\"action\":\"click\",\"target_type\":\"buton\"}");
            result.IsValid.Should().BeFalse();
            result.Violations.Should().Contain(v => v.Field == "target.type" && v.Type == IntentHintValidator.TypeInvalidLiteral);
        }

        [Test]
        public void D_Invalid_Assertion_Type_Reports_InvalidLiteral()
        {
            var result = Validate("{\"action\":\"verify\",\"assertion\":{\"type\":\"visibl\"}}");
            result.IsValid.Should().BeFalse();
            result.Violations.Should().Contain(v => v.Field == "assertion.type" && v.Type == IntentHintValidator.TypeInvalidLiteral);
        }

        [Test]
        public void D_Invalid_Context_Reports_InvalidLiteral()
        {
            var result = Validate("{\"action\":\"click\",\"context\":\"modal\"}"); // modal is not in ContextLiteral
            result.IsValid.Should().BeFalse();
            result.Violations.Should().Contain(v => v.Field == "target.semantic_locator.context");
        }

        [Test]
        public void D_Invalid_Operator_Reports_InvalidLiteral()
        {
            var result = Validate("{\"action\":\"verify\",\"assertion\":{\"type\":\"text\",\"operator\":\"equal\"}}"); // typo: equal vs equals
            result.IsValid.Should().BeFalse();
            result.Violations.Should().Contain(v => v.Field == "assertion.operator");
        }

        // ─────────────────────────────────────────────────────────────────────
        // Category E — NestedStructures
        // ─────────────────────────────────────────────────────────────────────

        [Test]
        public void E_Container_Anchor_Full()
        {
            var result = Validate(@"{
""action"":""click"",
""target"":{""semantic_locator"":{""container_anchor"":{
  ""heading"":""H"",""card"":""C"",""section"":""S"",""fieldset"":""F"",
  ""row"":""R"",""column"":""Col"",""container"":""Con""
}}}}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void E_Container_Anchor_Partial()
        {
            // Only heading is present
            var result = Validate("{\"action\":\"click\",\"container_anchor\":{\"heading\":\"QA\"}}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void E_Semantic_Locator_Full()
        {
            var result = Validate(@"{""action"":""click"",""target"":{""semantic_locator"":{
  ""context"":""table"",""label"":""Save"",""column"":""Status"",""row"":""first"",
  ""text"":""text"",""menu_path"":""Menu,Sub""
}}}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void E_Target_Value_String()
        {
            var result = Validate("{\"action\":\"fill\",\"target\":{\"type\":\"input\",\"value\":\"hello\"}}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void E_Target_Value_Integer()
        {
            var result = Validate("{\"action\":\"fill\",\"target\":{\"type\":\"input\",\"value\":42}}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void E_Target_Value_Boolean()
        {
            var result = Validate("{\"action\":\"fill\",\"target\":{\"type\":\"checkbox\",\"value\":true}}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void E_Ref_Step_Cross_Step_Reference()
        {
            var result = Validate("{\"action\":\"verify\",\"target\":{\"type\":\"checkbox\",\"ref_step\":3},\"assertion\":{\"type\":\"state_changed\",\"attribute\":\"checked\",\"ref_step\":3}}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void E_Assertion_With_All_Optional_Fields()
        {
            // Use a valid assertion type ("attribute") + valid operator ("between")
            // to exercise all optional assertion fields.
            var result = Validate(@"{""action"":""verify"",""assertion"":{
  ""type"":""attribute"",""property"":""price"",""operator"":""between"",
  ""expected"":100,""expected_values"":[""a""],""attribute"":""data-price"",
  ""ref_step"":2,""filter_scope"":""any"",""column"":""Amount"",""group_column"":""Category"",
  ""start"":""2024-01-01"",""end"":""2024-12-31"",""format"":""YYYY-MM-DD"",""timeout_seconds"":30
}}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        // ─────────────────────────────────────────────────────────────────────
        // Category F — FlatNormalization
        // ─────────────────────────────────────────────────────────────────────

        [Test]
        public void F_Flat_Target_Type_Normalized()
        {
            var result = Validate("{\"action\":\"click\",\"target_type\":\"button\"}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void F_Flat_Label_Normalized()
        {
            var result = Validate("{\"action\":\"click\",\"label\":\"Save\"}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void F_Flat_Value_Normalized()
        {
            var result = Validate("{\"action\":\"fill\",\"value\":\"x\"}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void F_Flat_Context_Normalized()
        {
            var result = Validate("{\"action\":\"click\",\"context\":\"form\"}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void F_Flat_Column_Normalized()
        {
            var result = Validate("{\"action\":\"click\",\"column\":\"Status\"}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void F_Flat_Row_Normalized()
        {
            var result = Validate("{\"action\":\"click\",\"row\":\"first\"}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void F_Flat_Container_Anchor_Normalized()
        {
            var result = Validate("{\"action\":\"click\",\"container_anchor\":{\"heading\":\"QA\"}}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void F_Flat_All_Fields_Normalized()
        {
            var result = Validate("{\"action\":\"click\",\"target_type\":\"button\",\"label\":\"Save\",\"value\":\"x\",\"context\":\"form\",\"column\":\"Actions\",\"row\":\"first\",\"container_anchor\":{\"heading\":\"Form Section\"}}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void F_Flat_Does_Not_Override_Nested()
        {
            // Both flat AND nested present: nested wins, flat is silently discarded.
            // Critical: flat field MUST be removed from root, otherwise it would
            // trigger extra="forbid" (this was a real bug in normalize_flat_to_nested
            // — both Python and C# mirror had to be fixed).
            var result = Validate(@"{""action"":""click"",""target_type"":""button"",""label"":""Flat Label"",
""target"":{""type"":""link"",""semantic_locator"":{""label"":""Nested Label""}}}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void F_Flat_Overrides_When_Nested_Missing()
        {
            var result = Validate("{\"action\":\"click\",\"target_type\":\"button\",\"label\":\"Flat Label\"}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void F_Normalize_No_Input_Mutation()
        {
            // The validator must NOT mutate the caller's JObject.
            var json = "{\"action\":\"click\",\"target_type\":\"button\",\"label\":\"Save\"}";
            var jo = JObject.Parse(json);
            var jsonBefore = jo.ToString();

            IntentHintValidator.Validate(jo);

            jo.ToString().Should().Be(jsonBefore, "validator must not mutate input");
        }

        [Test]
        public void F_Normalize_Idempotent()
        {
            // Running normalize twice on the same input produces the same output.
            var jo = JObject.Parse("{\"action\":\"click\",\"target_type\":\"button\",\"label\":\"Save\"}");
            var clone1 = (JObject)jo.DeepClone();
            var clone2 = (JObject)jo.DeepClone();

            IntentHintValidator.NormalizeFlatToNested(clone1);
            var afterFirst = clone1.ToString();
            IntentHintValidator.NormalizeFlatToNested(clone1);
            var afterSecond = clone1.ToString();

            afterFirst.Should().Be(afterSecond, "normalize should be idempotent");
            // And it should be different from the original (mutation did happen)
            afterFirst.Should().NotBe(jo.ToString(), "normalize should produce different output");
        }

        // ─────────────────────────────────────────────────────────────────────
        // Category H — ValidationResultStructure
        // ─────────────────────────────────────────────────────────────────────

        [Test]
        public void H_Result_Has_Violations_List()
        {
            var result = Validate("{\"action\":\"clik\"}");
            result.Violations.Should().NotBeEmpty();
            result.Violations.Should().BeAssignableTo<System.Collections.Generic.List<IntentHintViolation>>();
        }

        [Test]
        public void H_Result_GetSummary_Includes_Count()
        {
            // {"unknown":1} produces 2 violations:
            //   - unknown_field 'unknown'
            //   - missing_required 'action'
            var result = Validate("{\"unknown\":1}");
            var summary = result.GetSummary();
            summary.Should().Contain("2 violation(s)");
        }

        [Test]
        public void H_Result_Violation_Has_FieldName()
        {
            var result = Validate("{\"action\":\"clik\"}");
            result.Violations.Should().Contain(v => v.Field == "action");
        }

        [Test]
        public void H_Result_Valid_Has_Empty_Violations()
        {
            var result = Validate("{\"action\":\"click\"}");
            result.IsValid.Should().BeTrue();
            result.Violations.Should().BeEmpty();
        }

        [Test]
        public void H_Non_Object_Input_Reports_TypeError()
        {
            var result = IntentHintValidator.Validate("[1,2,3]");
            result.IsValid.Should().BeFalse();
            // JObject.Parse would throw — should be caught as type_error
            result.Violations.Should().Contain(v => v.Type == IntentHintValidator.TypeTypeError);
        }

        [Test]
        public void H_None_Input_Reports_MissingRequired()
        {
            var result = IntentHintValidator.Validate((string)null);
            result.IsValid.Should().BeFalse();
            result.Violations.Should().Contain(v => v.Field == "__root__");
        }

        [Test]
        public void H_Empty_String_Input_Reports_MissingRequired()
        {
            var result = IntentHintValidator.Validate("");
            result.IsValid.Should().BeFalse();
            result.Violations.Should().Contain(v => v.Field == "__root__");
        }

        [Test]
        public void H_Whitespace_Input_Reports_MissingRequired()
        {
            var result = IntentHintValidator.Validate("   ");
            result.IsValid.Should().BeFalse();
            result.Violations.Should().Contain(v => v.Field == "__root__");
        }

        [Test]
        public void H_Invalid_Json_Reports_TypeError()
        {
            var result = IntentHintValidator.Validate("not valid json {{{");
            result.IsValid.Should().BeFalse();
            result.Violations.Should().Contain(v => v.Type == IntentHintValidator.TypeTypeError);
        }

        // ─────────────────────────────────────────────────────────────────────
        // Category J — RoundTrip
        // ─────────────────────────────────────────────────────────────────────

        [Test]
        public void J_Json_Round_Trip_Preserves_Shape()
        {
            var json = "{\"action\":\"click\",\"target\":{\"type\":\"button\",\"semantic_locator\":{\"label\":\"Save\"}},\"assertion\":{\"type\":\"visible\"}}";
            var jo = JObject.Parse(json);

            var result1 = IntentHintValidator.Validate(jo);
            result1.IsValid.Should().BeTrue();

            // Serialize back and re-validate
            var json2 = jo.ToString(Newtonsoft.Json.Formatting.None);
            var result2 = IntentHintValidator.Validate(json2);
            result2.IsValid.Should().BeTrue();
        }

        [Test]
        public void J_Flat_Normalized_Then_Revalidated()
        {
            var json = "{\"action\":\"click\",\"target_type\":\"button\",\"label\":\"Save\"}";
            var jo = JObject.Parse(json);
            IntentHintValidator.NormalizeFlatToNested(jo);

            // After normalization, re-validate should still pass
            var result = IntentHintValidator.Validate(jo);
            result.IsValid.Should().BeTrue();
        }

        // ─────────────────────────────────────────────────────────────────────
        // Category K — EdgeCases
        // ─────────────────────────────────────────────────────────────────────

        [Test]
        public void K_Empty_String_Label()
        {
            var result = Validate("{\"action\":\"click\",\"label\":\"\"}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void K_Chinese_Label()
        {
            var result = Validate("{\"action\":\"click\",\"label\":\"保存\"}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void K_Chinese_Container_Anchor()
        {
            var result = Validate("{\"action\":\"click\",\"container_anchor\":{\"heading\":\"设置\"}}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void K_Unicode_Value()
        {
            var result = Validate("{\"action\":\"fill\",\"value\":\"héllo wörld 日本語\"}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void K_Large_Expected_Values_List()
        {
            var values = string.Join(",", Enumerable.Range(0, 100).Select(i => $"\"v{i}\""));
            var result = Validate($"{{\"action\":\"verify\",\"assertion\":{{\"type\":\"row_filter_match\",\"expected_values\":[{values}]}}}}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void K_Value_Null_Vs_Missing()
        {
            // null value (explicit) is allowed
            var result1 = Validate("{\"action\":\"fill\",\"target\":{\"type\":\"input\",\"value\":null}}");
            result1.IsValid.Should().BeTrue(result1.GetSummary());

            // missing value is also allowed
            var result2 = Validate("{\"action\":\"fill\",\"target\":{\"type\":\"input\"}}");
            result2.IsValid.Should().BeTrue(result2.GetSummary());
        }

        [Test]
        public void K_Zero_Step_Ref()
        {
            var result = Validate("{\"action\":\"verify\",\"target\":{\"ref_step\":0},\"assertion\":{\"type\":\"state_changed\"}}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void K_Negative_Timeout_Seconds()
        {
            // Schema does not enforce positivity; just type check (int).
            var result = Validate("{\"action\":\"verify\",\"assertion\":{\"type\":\"wait_until\",\"timeout_seconds\":-1}}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void K_Path_With_Backslashes()
        {
            var result = Validate("{\"action\":\"upload\",\"value\":\"C:\\\\Program Files\\\\app\\\\file.txt\"}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void K_Special_Characters_In_Label()
        {
            var result = Validate("{\"action\":\"click\",\"label\":\"Save & Exit (v2.0)\"}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void K_Very_Long_Label()
        {
            var longLabel = new string('a', 10000);
            var result = Validate($"{{\"action\":\"click\",\"label\":\"{longLabel}\"}}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void K_Action_Only_No_Target()
        {
            var result = Validate("{\"action\":\"navigate\"}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void K_Assertion_With_Empty_Expected_Values()
        {
            var result = Validate("{\"action\":\"verify\",\"assertion\":{\"type\":\"row_filter_match\",\"expected_values\":[]}}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void K_Assertion_Expected_Values_Single_Item()
        {
            var result = Validate("{\"action\":\"verify\",\"assertion\":{\"type\":\"row_filter_match\",\"expected_values\":[\"only_one\"]}}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        // ─────────────────────────────────────────────────────────────────────
        // Category L — RealWorldExamples
        // ─────────────────────────────────────────────────────────────────────

        [Test]
        public void L_Centrifuge_Step1_Admin_Click()
        {
            // From runGuid=cc9bc803 Step 1: Click 'Admin' button
            var result = Validate(@"{""context"":""menu"",""action"":""click"",""target_type"":""button"",""label"":""Admin"",""value"":"""",""wait_navigation"":true}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void L_Centrifuge_Step3_Qa_Card_As_Target()
        {
            // Per user memory: 'card' is a valid target_type (specific container type).
            var result = Validate("{\"action\":\"verify\",\"target_type\":\"card\",\"label\":\"QA\"}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void L_Centrifuge_Step3_Element_Inside_Qa_Card()
        {
            // Dual: container_anchor.card scopes the search for an element inside the QA card.
            var result = Validate("{\"action\":\"click\",\"target_type\":\"button\",\"label\":\"Edit\",\"container_anchor\":{\"card\":\"QA\"}}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void L_All_Container_Types_As_Target_Types()
        {
            // Per user memory: container/card/section/fieldset/row/column all coexist
            // as valid target_types.
            foreach (var tt in new[] { "container", "card", "section", "fieldset", "row", "column" })
            {
                var result = Validate($"{{\"action\":\"verify\",\"target_type\":\"{tt}\",\"label\":\"Test {tt}\"}}");
                result.IsValid.Should().BeTrue($"target_type={tt}: {result.GetSummary()}");
            }
        }

        [Test]
        public void L_State_Changed_Assertion_Real_Example()
        {
            // From OneForma Step10: state_changed assertion with ref_step
            var result = Validate(@"{""action"":""verify"",""target"":{""type"":""checkbox"",""ref_step"":3,""semantic_locator"":{""label"":""Auto-lock""}},""assertion"":{""type"":""state_changed"",""attribute"":""checked"",""ref_step"":3}}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        [Test]
        public void L_Row_Filter_Match_With_Expected_Values()
        {
            // CrossStepAutoLink injects expected_values — must survive validation
            var result = Validate("{\"action\":\"verify\",\"target\":{\"type\":\"table\"},\"assertion\":{\"type\":\"row_filter_match\",\"expected_values\":[\"test 274178\",\"RLHF\"]}}");
            result.IsValid.Should().BeTrue(result.GetSummary());
        }

        // ─────────────────────────────────────────────────────────────────────
        // Category M — SchemaSync (C#-specific: verify const arrays match
        // the canonical JSON Schema file generated by Python)
        // ─────────────────────────────────────────────────────────────────────

        /// <summary>
        /// Verifies that the C# IntentHintSchema const arrays match the canonical
        /// JSON Schema file generated by Python src/mcp_server/intent_models.py.
        ///
        /// If this test fails, the Python and C# schemas have drifted.
        /// Fix by running 'python scripts/generate_schema_artifacts.py' in
        /// CN_Digital_AITesting_MCPPlaywrightCMP (regenerates both
        /// intent_hint.schema.json and IntentHintSchema.Generated.cs from the
        /// LIVE Python intent_models.py). Note: this C# test compares two
        /// generated artifacts; the authoritative drift guard is the Python
        /// tests/test_schema_sync.py which reflects on the LIVE Python module.
        /// </summary>
        [Test]
        public void M_CSharp_Const_Arrays_Match_Python_Generated_Schema_File()
        {
            var schemaPath = FindSchemaFile();
            if (schemaPath == null)
            {
                Assert.Inconclusive(
                    "intent_hint.schema.json not found. Run 'python scripts/generate_schema_artifacts.py' " +
                    "in CN_Digital_AITesting_MCPPlaywrightCMP to generate it.");
                return;
            }

            var schemaJson = File.ReadAllText(schemaPath);
            var schema = JObject.Parse(schemaJson);
            var props = schema["properties"];

            AssertEnumMatches(props["action"], "action", IntentHintSchema.AllowedActions);
            AssertEnumMatches(props["target"]["properties"]["type"], "target.type", IntentHintSchema.AllowedTargetTypes);
            AssertEnumMatches(props["assertion"]["properties"]["type"], "assertion.type", IntentHintSchema.AllowedAssertionTypes);
            AssertEnumMatches(props["assertion"]["properties"]["operator"], "assertion.operator", IntentHintSchema.AllowedOperators);

            // semantic_locator is a $ref; resolve via $defs
            var semRef = props["target"]["properties"]["semantic_locator"]["anyOf"][0]["$ref"].Value<string>();
            var semDefName = semRef.Split('/').Last();
            var semProps = props["target"]["$defs"][semDefName]["properties"];
            AssertEnumMatches(semProps["context"], "semantic_locator.context", IntentHintSchema.AllowedContexts);
        }

        private static string FindSchemaFile()
        {
            // Search common locations relative to the test bin directory.
            // The schema file is generated at src/mcp_server/intent_hint.schema.json
            // in the Python project.
            var candidates = new[]
            {
                // From bin/Debug/net8.0 → up to repo root → into Python project
                Path.GetFullPath(Path.Combine(
                    TestContext.CurrentContext.TestDirectory,
                    "..", "..", "..", "..", "..",
                    "CN_Digital_AITesting_MCPPlaywrightCMP",
                    "src", "mcp_server", "intent_hint.schema.json")),
                // Already at repo root
                Path.GetFullPath(Path.Combine(
                    TestContext.CurrentContext.TestDirectory,
                    "..", "..", "..", "..", "..", "..",
                    "CN_Digital_AITesting_MCPPlaywrightCMP",
                    "src", "mcp_server", "intent_hint.schema.json")),
            };

            foreach (var path in candidates)
            {
                if (File.Exists(path)) return path;
            }
            return null;
        }

        private static void AssertEnumMatches(JToken schemaNode, string fieldName, string[] csharpValues)
        {
            // Python schema may wrap Optional Literal in anyOf: [{enum: [...]}, {type: null}]
            JArray enumArray = null;
            if (schemaNode["enum"] is JArray direct)
            {
                enumArray = direct;
            }
            else if (schemaNode["anyOf"] is JArray anyOf)
            {
                foreach (var branch in anyOf)
                {
                    if (branch["enum"] is JArray branchEnum)
                    {
                        enumArray = branchEnum;
                        break;
                    }
                }
            }

            enumArray.Should().NotBeNull($"field '{fieldName}' should have an enum in JSON Schema");
            var schemaValues = enumArray.Select(t => t.Value<string>()).ToList();

            // C# must contain exactly the same values (set equality, order not required)
            csharpValues.Length.Should().Be(schemaValues.Count,
                $"count mismatch for {fieldName}: C#={csharpValues.Length}, JSON Schema={schemaValues.Count}");
            foreach (var v in csharpValues)
            {
                schemaValues.Should().Contain(v, $"C# value '{v}' for {fieldName} should be in JSON Schema");
            }
        }

        // ─────────────────────────────────────────────────────────────────────
        // Helpers
        // ─────────────────────────────────────────────────────────────────────

        private static IntentHintValidationResult Validate(string json)
        {
            return IntentHintValidator.Validate(json);
        }

        private static string[] AllActions => IntentHintSchema.AllowedActions;
        private static string[] AllTargetTypes => IntentHintSchema.AllowedTargetTypes;
        private static string[] AllAssertionTypes => IntentHintSchema.AllowedAssertionTypes;
        private static string[] AllOperators => IntentHintSchema.AllowedOperators;
        private static string[] AllContexts => IntentHintSchema.AllowedContexts;
    }
}
