using System.Linq;
using FluentAssertions;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// Unit tests for OrchestratorEngine.PreservePositionalDescriptorsThroughStandardization
    /// (public static method) — re-injects positional descriptor fields
    /// (row_spec / column_spec / target_type) that the LLM may strip or revert
    /// to a synthetic label ("first row") during re-standardization.
    ///
    /// The method is public static, so tests call it directly (no reflection needed).
    /// JSON strings are built via JObject to avoid manual brace-counting errors.
    ///
    /// Spec: harness-executability-contract-gate/spec.md
    ///   — "row_spec survives through StandardizeTestStepsForRunStandardAsync"
    ///   — "label='first row' is rewritten to row_spec='first' at runtime"
    /// </summary>
    [TestFixture]
    public class PreservePositionalDescriptorsTests
    {
        // ── Source-preserve tests (re-inject from harness source) ──────────────

        [Test]
        public void SourcePreserve_RowSpec_ReinjectsWhenLlmStripped()
        {
            // Source (harness) has row_spec="first"; LLM output stripped it.
            var source = BuildStepsJson(BuildStep(1, new JObject
            {
                ["action"] = "click",
                ["target"] = new JObject
                {
                    ["type"] = "row",
                    ["semantic_locator"] = new JObject { ["row_spec"] = "first" },
                },
            }));
            var output = BuildStepsJson(BuildStep(1, new JObject
            {
                ["action"] = "click",
                ["target"] = new JObject
                {
                    ["semantic_locator"] = new JObject { ["label"] = "some row" },
                },
            }));

            var result = OrchestratorEngine.PreservePositionalDescriptorsThroughStandardization(output, source);

            var sem = GetStepSemanticLocator(result, 1);
            sem["row_spec"]?.Value<string>().Should().Be("first");
        }

        [Test]
        public void SourcePreserve_RowSpec_ReinjectsAndClearsPositionalLabel()
        {
            // LLM reverted structured intent to label="first row".
            var source = BuildStepsJson(BuildStep(1, new JObject
            {
                ["action"] = "click",
                ["target"] = new JObject
                {
                    ["type"] = "row",
                    ["semantic_locator"] = new JObject { ["row_spec"] = "first" },
                },
            }));
            var output = BuildStepsJson(BuildStep(1, new JObject
            {
                ["action"] = "click",
                ["target"] = new JObject
                {
                    ["semantic_locator"] = new JObject { ["label"] = "first row" },
                },
            }));

            var result = OrchestratorEngine.PreservePositionalDescriptorsThroughStandardization(output, source);

            var sem = GetStepSemanticLocator(result, 1);
            sem["row_spec"]?.Value<string>().Should().Be("first");
            sem["label"]?.Type.Should().Be(JTokenType.Null);
            GetStepTarget(result, 1)["type"]?.Value<string>().Should().Be("row");
        }

        [Test]
        public void SourcePreserve_ColumnSpec_Reinjects()
        {
            var source = BuildStepsJson(BuildStep(2, new JObject
            {
                ["action"] = "click",
                ["target"] = new JObject
                {
                    ["type"] = "column",
                    ["semantic_locator"] = new JObject { ["column_spec"] = "last" },
                },
            }));
            var output = BuildStepsJson(BuildStep(2, new JObject
            {
                ["action"] = "click",
                ["target"] = new JObject
                {
                    ["semantic_locator"] = new JObject { ["label"] = "last column" },
                },
            }));

            var result = OrchestratorEngine.PreservePositionalDescriptorsThroughStandardization(output, source);

            var sem = GetStepSemanticLocator(result, 2);
            sem["column_spec"]?.Value<string>().Should().Be("last");
            sem["label"]?.Type.Should().Be(JTokenType.Null);
        }

        [Test]
        public void SourcePreserve_TargetType_ReinjectsWhenMissing()
        {
            var source = BuildStepsJson(BuildStep(1, new JObject
            {
                ["action"] = "click",
                ["target"] = new JObject
                {
                    ["type"] = "row",
                    ["semantic_locator"] = new JObject { ["row_spec"] = "first" },
                },
            }));
            var output = BuildStepsJson(BuildStep(1, new JObject
            {
                ["action"] = "click",
                ["target"] = new JObject
                {
                    ["semantic_locator"] = new JObject { ["row_spec"] = "first" },
                },
            }));

            var result = OrchestratorEngine.PreservePositionalDescriptorsThroughStandardization(output, source);

            GetStepTarget(result, 1)["type"]?.Value<string>().Should().Be("row");
        }

        [Test]
        public void SourcePreserve_FlatRootRowSpec_Reinjects()
        {
            // Source has row_spec at flat root level (C# GetIntentHintJson format).
            var source = BuildStepsJson(BuildStep(1, new JObject
            {
                ["action"] = "click",
                ["target_type"] = "row",
                ["row_spec"] = "first",
            }));
            var output = BuildStepsJson(BuildStep(1, new JObject
            {
                ["action"] = "click",
                ["target"] = new JObject
                {
                    ["semantic_locator"] = new JObject { ["label"] = "first row" },
                },
            }));

            var result = OrchestratorEngine.PreservePositionalDescriptorsThroughStandardization(output, source);

            var sem = GetStepSemanticLocator(result, 1);
            sem["row_spec"]?.Value<string>().Should().Be("first");
        }

        // ── Label-rewrite tests (no source needed) ──────────────────────────────

        [Test]
        public void LabelRewrite_FirstRow_NoSource_RewritesToRowSpec()
        {
            // No source — pure label rewrite.
            var output = BuildStepsJson(BuildStep(1, new JObject
            {
                ["action"] = "click",
                ["target"] = new JObject
                {
                    ["semantic_locator"] = new JObject { ["label"] = "first row" },
                },
            }));

            var result = OrchestratorEngine.PreservePositionalDescriptorsThroughStandardization(output, null);

            var sem = GetStepSemanticLocator(result, 1);
            sem["row_spec"]?.Value<string>().Should().Be("first");
            sem["label"]?.Type.Should().Be(JTokenType.Null);
            GetStepTarget(result, 1)["type"]?.Value<string>().Should().Be("row");
        }

        [Test]
        public void LabelRewrite_LastColumn_NoSource_RewritesToColumnSpec()
        {
            var output = BuildStepsJson(BuildStep(1, new JObject
            {
                ["action"] = "click",
                ["target"] = new JObject
                {
                    ["semantic_locator"] = new JObject { ["label"] = "last column" },
                },
            }));

            var result = OrchestratorEngine.PreservePositionalDescriptorsThroughStandardization(output, null);

            var sem = GetStepSemanticLocator(result, 1);
            sem["column_spec"]?.Value<string>().Should().Be("last");
            GetStepTarget(result, 1)["type"]?.Value<string>().Should().Be("column");
        }

        [Test]
        public void LabelRewrite_SecondTab_RewritesToRowSpecAndTabType()
        {
            var output = BuildStepsJson(BuildStep(3, new JObject
            {
                ["action"] = "click",
                ["target"] = new JObject
                {
                    ["semantic_locator"] = new JObject { ["label"] = "second tab" },
                },
            }));

            var result = OrchestratorEngine.PreservePositionalDescriptorsThroughStandardization(output, null);

            var sem = GetStepSemanticLocator(result, 3);
            sem["row_spec"]?.Value<string>().Should().Be("second");
            GetStepTarget(result, 3)["type"]?.Value<string>().Should().Be("tab");
        }

        [Test]
        public void LabelRewrite_3rdItem_RewritesToMenuItemType()
        {
            var output = BuildStepsJson(BuildStep(1, new JObject
            {
                ["action"] = "click",
                ["target"] = new JObject
                {
                    ["semantic_locator"] = new JObject { ["label"] = "3rd item" },
                },
            }));

            var result = OrchestratorEngine.PreservePositionalDescriptorsThroughStandardization(output, null);

            var sem = GetStepSemanticLocator(result, 1);
            sem["row_spec"]?.Value<string>().Should().Be("third");
            GetStepTarget(result, 1)["type"]?.Value<string>().Should().Be("menu_item");
        }

        [Test]
        public void LabelRewrite_NumericRow_RewritesToN()
        {
            var output = BuildStepsJson(BuildStep(1, new JObject
            {
                ["action"] = "click",
                ["target"] = new JObject
                {
                    ["semantic_locator"] = new JObject { ["label"] = "6 row" },
                },
            }));

            var result = OrchestratorEngine.PreservePositionalDescriptorsThroughStandardization(output, null);

            var sem = GetStepSemanticLocator(result, 1);
            sem["row_spec"]?.Value<string>().Should().Be("N");
        }

        [Test]
        public void LabelRewrite_CaseInsensitive()
        {
            var output = BuildStepsJson(BuildStep(1, new JObject
            {
                ["action"] = "click",
                ["target"] = new JObject
                {
                    ["semantic_locator"] = new JObject { ["label"] = "First Row" },
                },
            }));

            var result = OrchestratorEngine.PreservePositionalDescriptorsThroughStandardization(output, null);

            var sem = GetStepSemanticLocator(result, 1);
            sem["row_spec"]?.Value<string>().Should().Be("first");
        }

        [Test]
        public void LabelRewrite_NonPositionalLabel_Unchanged()
        {
            // "Save" is not a positional descriptor — must be left untouched.
            var output = BuildStepsJson(BuildStep(1, new JObject
            {
                ["action"] = "click",
                ["target"] = new JObject
                {
                    ["semantic_locator"] = new JObject { ["label"] = "Save" },
                },
            }));

            var result = OrchestratorEngine.PreservePositionalDescriptorsThroughStandardization(output, null);

            var sem = GetStepSemanticLocator(result, 1);
            sem["label"]?.Value<string>().Should().Be("Save");
            sem["row_spec"]?.Should().BeNull();
        }

        [Test]
        public void LabelRewrite_LabelWithExtraText_NotRewritten()
        {
            // "first row in the table" has extra text — regex anchors at ^$
            // so this should NOT be rewritten.
            var output = BuildStepsJson(BuildStep(1, new JObject
            {
                ["action"] = "click",
                ["target"] = new JObject
                {
                    ["semantic_locator"] = new JObject { ["label"] = "first row in the table" },
                },
            }));

            var result = OrchestratorEngine.PreservePositionalDescriptorsThroughStandardization(output, null);

            var sem = GetStepSemanticLocator(result, 1);
            sem["label"]?.Value<string>().Should().Be("first row in the table");
            sem["row_spec"]?.Should().BeNull();
        }

        // ── Idempotency tests ───────────────────────────────────────────────────

        [Test]
        public void Idempotent_AlreadyStructuredRowSpec_Unchanged()
        {
            // Output already has row_spec="first" — should NOT be patched.
            var output = BuildStepsJson(BuildStep(1, new JObject
            {
                ["action"] = "click",
                ["target"] = new JObject
                {
                    ["type"] = "row",
                    ["semantic_locator"] = new JObject { ["row_spec"] = "first", ["label"] = null },
                },
            }));

            var result = OrchestratorEngine.PreservePositionalDescriptorsThroughStandardization(output, null);

            // Output unchanged (no patches needed)
            result.Should().Be(output);
        }

        [Test]
        public void Idempotent_DoubleApply_SameResult()
        {
            var output = BuildStepsJson(BuildStep(1, new JObject
            {
                ["action"] = "click",
                ["target"] = new JObject
                {
                    ["semantic_locator"] = new JObject { ["label"] = "first row" },
                },
            }));

            var once = OrchestratorEngine.PreservePositionalDescriptorsThroughStandardization(output, null);
            var twice = OrchestratorEngine.PreservePositionalDescriptorsThroughStandardization(once, null);

            // Second pass should be a no-op (already structured)
            var semOnce = GetStepSemanticLocator(once, 1);
            var semTwice = GetStepSemanticLocator(twice, 1);
            semTwice["row_spec"]?.Value<string>().Should().Be(semOnce["row_spec"]?.Value<string>());
            semTwice["label"]?.Type.Should().Be(semOnce["label"]?.Type);
        }

        [Test]
        public void Idempotent_ExistingTargetType_Preserved()
        {
            // Output has type="cell" (a verify target) + label="first row".
            // The rewrite should extract row_spec but NOT overwrite type="cell".
            var output = BuildStepsJson(BuildStep(1, new JObject
            {
                ["action"] = "verify",
                ["target"] = new JObject
                {
                    ["type"] = "cell",
                    ["semantic_locator"] = new JObject { ["label"] = "first row" },
                },
            }));

            var result = OrchestratorEngine.PreservePositionalDescriptorsThroughStandardization(output, null);

            var sem = GetStepSemanticLocator(result, 1);
            sem["row_spec"]?.Value<string>().Should().Be("first");
            sem["label"]?.Type.Should().Be(JTokenType.Null);
            GetStepTarget(result, 1)["type"]?.Value<string>().Should().Be("cell");
        }

        // ── step_no matching ────────────────────────────────────────────────────

        [Test]
        public void StepNoMismatch_OnlyMatchingStepsPatched()
        {
            // Source has step 1 with row_spec; output has step 1 + step 2.
            // Only step 1 should be patched.
            var source = BuildStepsJson(BuildStep(1, new JObject
            {
                ["action"] = "click",
                ["target"] = new JObject
                {
                    ["type"] = "row",
                    ["semantic_locator"] = new JObject { ["row_spec"] = "first" },
                },
            }));
            var output = BuildStepsJson(
                BuildStep(1, new JObject
                {
                    ["action"] = "click",
                    ["target"] = new JObject
                    {
                        ["semantic_locator"] = new JObject { ["label"] = "first row" },
                    },
                }),
                BuildStep(2, new JObject
                {
                    ["action"] = "click",
                    ["target"] = new JObject
                    {
                        ["semantic_locator"] = new JObject { ["label"] = "Save" },
                    },
                }));

            var result = OrchestratorEngine.PreservePositionalDescriptorsThroughStandardization(output, source);

            // Step 1 patched
            var sem1 = GetStepSemanticLocator(result, 1);
            sem1["row_spec"]?.Value<string>().Should().Be("first");
            // Step 2: "Save" is non-positional, label-rewrite doesn't touch it
            var sem2 = GetStepSemanticLocator(result, 2);
            sem2["label"]?.Value<string>().Should().Be("Save");
            sem2["row_spec"]?.Should().BeNull();
        }

        // ── Edge cases ───────────────────────────────────────────────────────────

        [Test]
        public void EmptyOutput_ReturnsAsIs()
        {
            var result = OrchestratorEngine.PreservePositionalDescriptorsThroughStandardization("", null);
            result.Should().Be("");
        }

        [Test]
        public void NullOutput_ReturnsAsIs()
        {
            var result = OrchestratorEngine.PreservePositionalDescriptorsThroughStandardization(null, null);
            result.Should().BeNull();
        }

        [Test]
        public void EmptyStepsArray_ReturnsAsIs()
        {
            var output = "{\"steps\":[]}";
            var result = OrchestratorEngine.PreservePositionalDescriptorsThroughStandardization(output, null);
            result.Should().Be(output);
        }

        [Test]
        public void StepWithoutIntentHint_Skipped()
        {
            var output = BuildStepsJson(BuildStep(1, null));
            var result = OrchestratorEngine.PreservePositionalDescriptorsThroughStandardization(output, null);
            // No exception, returns original
            result.Should().Be(output);
        }

        [Test]
        public void InvalidJson_ReturnsOutputUnchanged()
        {
            var result = OrchestratorEngine.PreservePositionalDescriptorsThroughStandardization("not json", null);
            // Non-fatal: returns original on parse error
            result.Should().Be("not json");
        }

        [Test]
        public void NoPositionalLabels_ReturnsOutputUnchanged()
        {
            // All labels are non-positional — no patches needed.
            var output = BuildStepsJson(BuildStep(1, new JObject
            {
                ["action"] = "click",
                ["target"] = new JObject
                {
                    ["type"] = "button",
                    ["semantic_locator"] = new JObject { ["label"] = "Save" },
                },
            }));

            var result = OrchestratorEngine.PreservePositionalDescriptorsThroughStandardization(output, null);

            result.Should().Be(output);
        }

        // ── Helpers ──────────────────────────────────────────────────────────────

        private static string BuildStepsJson(params JObject[] steps)
        {
            var arr = new JArray(steps);
            var root = new JObject { ["steps"] = arr };
            return root.ToString(Formatting.None);
        }

        private static JObject BuildStep(int stepNo, JObject intentHint)
        {
            var step = new JObject { ["step_no"] = stepNo };
            if (intentHint != null) step["intent_hint"] = intentHint;
            return step;
        }

        private static JObject GetStepSemanticLocator(string json, int stepNo)
        {
            var root = JObject.Parse(json);
            var steps = root["steps"] as JArray;
            foreach (var step in steps ?? new JArray())
            {
                if (step?["step_no"]?.Value<int>() == stepNo)
                {
                    var sem = step["intent_hint"]?["target"]?["semantic_locator"] as JObject;
                    return sem ?? new JObject();
                }
            }
            return new JObject();
        }

        private static JObject GetStepTarget(string json, int stepNo)
        {
            var root = JObject.Parse(json);
            var steps = root["steps"] as JArray;
            foreach (var step in steps ?? new JArray())
            {
                if (step?["step_no"]?.Value<int>() == stepNo)
                {
                    var target = step["intent_hint"]?["target"] as JObject;
                    return target ?? new JObject();
                }
            }
            return new JObject();
        }
    }
}
