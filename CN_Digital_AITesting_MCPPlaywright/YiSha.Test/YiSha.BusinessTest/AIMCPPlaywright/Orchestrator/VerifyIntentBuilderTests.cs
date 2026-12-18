using System.Collections.Generic;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright.Orchestrator;
using YiSha.Entity.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    [TestFixture]
    public class VerifyIntentBuilderTests
    {
        [Test]
        public void Build_VerifyTextStep_ShouldReturnVerifyIntentJson()
        {
            var step = new TestStep
            {
                StepNo = 1,
                Action = "Verify",
                Expectation = "Verify the '+ Add User' button is visible"
            };
            var json = VerifyIntentBuilder.Build(step);
            json.Should().NotBeNullOrEmpty();
            json.Should().Contain("\"action\":\"verify\"");
            json.Should().Contain("\"highlight\":true");
        }

        [Test]
        public void Build_ClickStep_ShouldReturnNull()
        {
            var step = new TestStep
            {
                StepNo = 1,
                Action = "Click Submit",
                Expectation = "Submit form"
            };
            VerifyIntentBuilder.Build(step).Should().BeNull();
        }

        [Test]
        public void Build_WithIntentHint_ShouldIncludeColumnAndRow()
        {
            var step = new TestStep
            {
                StepNo = 2,
                Action = "Verify",
                Expectation = "Verify cell value is Alice",
                IntentHint = "{\"context\":\"table\",\"action\":\"verify\",\"target_type\":\"cell\",\"column\":\"Name\",\"row\":\"first\",\"value\":\"Alice\"}"
            };
            var json = VerifyIntentBuilder.Build(step, step.IntentHint);
            json.Should().Contain("\"column\":\"Name\"");
            json.Should().Contain("\"row\":\"first\"");
        }

        [Test]
        public void Build_TableCellVerify_LabelMisplacedAsColumn_ShouldMapToSemanticColumn()
        {
            var step = new TestStep
            {
                StepNo = 11,
                Action = "验证表格首行 Import Status 列的值为 Completed",
                Expectation = "",
                IntentHint = "{\"context\":\"table\",\"action\":\"verify\",\"target_type\":\"cell\",\"label\":\"Import Status\",\"row\":\"first\",\"value\":\"Completed\",\"expected\":true}"
            };
            var json = VerifyIntentBuilder.Build(step, step.IntentHint);
            json.Should().Contain("\"column\":\"Import Status\"");
            json.Should().NotContain("\"label\":\"Import Status\"");
        }

        [Test]
        public void ExtractTableColumnName_BareChineseColumn_ShouldReturnColumnName()
        {
            VerifyIntentBuilder.ExtractTableColumnName("验证表格首行 Import Status 列的值为 Completed")
                .Should().Be("Import Status");
        }

        [Test]
        public void ExtractTableColumnName_QuotedColumnNoWhitespace_ShouldReturnColumnName()
        {
            // Bug A: row keyword immediately followed by a quoted column name with NO whitespace
            // between them. The afterRow regex must use \s* (zero-or-more) instead of \s+
            // (one-or-more) so this case is not skipped.
            VerifyIntentBuilder.ExtractTableColumnName("首行'Import Status'列")
                .Should().Be("Import Status");
        }

        [Test]
        public void ExtractTableColumnName_QuotedColumnWithWhitespace_ShouldReturnColumnName()
        {
            // Backward compatibility: whitespace between row keyword and column name must
            // still match after switching \s+ to \s*.
            VerifyIntentBuilder.ExtractTableColumnName("首行 'Import Status' 列")
                .Should().Be("Import Status");
        }

        [Test]
        public void ExtractTableColumnName_EnglishFirstRowKeyword_ShouldReturnColumnName()
        {
            // The afterRow alternation also accepts the English "first row" keyword.
            // This confirms the \s* fix applies uniformly across all alternation branches.
            VerifyIntentBuilder.ExtractTableColumnName("first row 'Import Status' 列")
                .Should().Be("Import Status");
        }

        [Test]
        public void Build_ExpectationRed_ShouldOverrideStaleHintValueGreen()
        {
            var step = new TestStep
            {
                StepNo = 3,
                Action = "Verify",
                Expectation = "Verify active services display an 'Active' status badge red color",
                IntentHint = "{\"context\":\"table\",\"action\":\"verify\",\"target_type\":\"badge\",\"label\":\"Active\",\"value\":\"green\",\"expected\":true}"
            };
            var json = VerifyIntentBuilder.Build(step, step.IntentHint);
            json.Should().Contain("\"expected\":\"red\"");
            json.Should().NotContain("\"expected\":\"green\"");
        }

        [Test]
        public void Build_ExpectationWithoutColor_ShouldFallbackToHintValue()
        {
            var step = new TestStep
            {
                StepNo = 3,
                Action = "Verify",
                Expectation = "Verify active services display an 'Active' status badge",
                IntentHint = "{\"context\":\"table\",\"action\":\"verify\",\"target_type\":\"badge\",\"label\":\"Active\",\"value\":\"green\",\"expected\":true}"
            };
            var json = VerifyIntentBuilder.Build(step, step.IntentHint);
            json.Should().Contain("\"expected\":\"green\"");
        }

        [Test]
        public void ExtractTableColumnName_CJKQuotedColumnNoWhitespace_ShouldReturnColumnName()
        {
            // P-Fix-CJKQuotes: step actions authored in Chinese use CJK quote chars
            // ‘ (U+2018) and ’ (U+2019) instead of ASCII ' (U+0027). The previous
            // regex character class ['""] only matched ASCII quotes, so the CJK quotes
            // were captured as part of the column name → column="‘Import Status’"
            // → "Cell not found: column=‘Import Status’". This test confirms the fix
            // strips CJK quotes and returns the bare column name.
            VerifyIntentBuilder.ExtractTableColumnName("验证表格首行‘Import Status’列显示‘In Progress’")
                .Should().Be("Import Status");
        }

        [Test]
        public void ExtractTableColumnName_CJKDoubleQuotedColumn_ShouldReturnColumnName()
        {
            // CJK double quotes “ (U+201C) and ” (U+201D) must also be stripped.
            VerifyIntentBuilder.ExtractTableColumnName("验证表格首行“Import Status”列显示“In Progress”")
                .Should().Be("Import Status");
        }

        [Test]
        public void Build_TableCellVerify_NoIntentHint_ShouldExtractColumnFromActionText()
        {
            // P-Fix-ContextOrder: when IntentHint is ABSENT (e.g. cleared by a Save before
            // the buildSaveStep fix), context must be inferred from verifyText keywords
            // (表格/列/首行) BEFORE ApplyTableVerifySemanticSchema runs. Previously the
            // context inference happened AFTER the schema apply, so the schema check
            // (context == "table") failed early and column was never extracted →
            // VerifyEngine received column="" → "Cell not found: column=".
            // Also uses CJK quotes ‘ ’ to validate the P-Fix-CJKQuotes regex fix.
            var step = new TestStep
            {
                StepNo = 10,
                Action = "验证表格首行‘Import Status’列显示‘In Progress’",
                Expectation = "",
                IntentHint = null
            };
            var json = VerifyIntentBuilder.Build(step, null);
            json.Should().NotBeNull();
            json.Should().Contain("\"column\":\"Import Status\"");
            json.Should().Contain("\"row\":\"first\"");
        }

        [Test]
        public void Build_VerifyTextInActionColumn_ShouldParseRedColor()
        {
            var step = new TestStep
            {
                StepNo = 3,
                Action = "Verify active services display an 'Active' status badge red color",
                Expectation = "",
                IntentHint = "{\"context\":\"table\",\"action\":\"verify\",\"target_type\":\"badge\",\"label\":\"Active\",\"value\":\"green\",\"expected\":true}"
            };
            var json = VerifyIntentBuilder.Build(step, step.IntentHint);
            json.Should().Contain("\"expected\":\"red\"");
        }

        // ── P0-A1: wait_until assertion type tests ──

        [Test]
        public void Build_WaitAction_TableContext_ShouldRouteToWaitUntil()
        {
            // P0-A1: "等待表格首行'Import Status'列显示'Completed'" must route to
            // assertion.type="wait_until" (NOT "table_cell"), because IsWaitAction=true
            // and context=table. The expected text is "Completed" (text after 显示).
            var step = new TestStep
            {
                StepNo = 11,
                Action = "等待表格首行'Import Status'列显示'Completed'",
                Expectation = "",
                IntentHint = null
            };
            var json = VerifyIntentBuilder.Build(step, null);
            json.Should().NotBeNull();
            json.Should().Contain("\"type\":\"wait_until\"");
            json.Should().Contain("\"expected\":\"Completed\"");
            json.Should().Contain("\"timeout_seconds\":30");
            json.Should().Contain("\"column\":\"Import Status\"");
            json.Should().Contain("\"row\":\"first\"");
            // Must NOT be "table_cell" — that's for one-shot verify, not polling wait
            json.Should().NotContain("\"type\":\"table_cell\"");
        }

        [Test]
        public void Build_VerifyAction_TableContext_ShouldRouteToTableCell_NotWaitUntil()
        {
            // "验证..." (starts with 验证, not 等待) must still use "table_cell" assertion,
            // NOT "wait_until". IsWaitAction returns false for actions starting with 验证.
            var step = new TestStep
            {
                StepNo = 10,
                Action = "验证表格首行'Import Status'列显示'In Progress'",
                Expectation = "",
                IntentHint = null
            };
            var json = VerifyIntentBuilder.Build(step, null);
            json.Should().NotBeNull();
            // Should NOT contain wait_until — that's only for 等待/wait actions
            json.Should().NotContain("\"type\":\"wait_until\"");
        }

        [Test]
        public void Build_WaitAction_CJKQuotes_ShouldExtractExpectedText()
        {
            // CJK quotes ‘ ’ should also work for wait_until expected text extraction.
            var step = new TestStep
            {
                StepNo = 11,
                Action = "等待表格首行‘Import Status’列显示‘Completed’",
                Expectation = "",
                IntentHint = null
            };
            var json = VerifyIntentBuilder.Build(step, null);
            json.Should().NotBeNull();
            json.Should().Contain("\"type\":\"wait_until\"");
            json.Should().Contain("\"expected\":\"Completed\"");
            json.Should().Contain("\"column\":\"Import Status\"");
        }

        [Test]
        public void Build_WaitAction_PageContext_ShouldNotRouteToWaitUntil()
        {
            // When context is NOT "table" (e.g., page-level wait), wait_until should
            // NOT be set — falls through to other assertion types or default "text".
            var step = new TestStep
            {
                StepNo = 5,
                Action = "等待页面显示Success消息",
                Expectation = "",
                IntentHint = null
            };
            var json = VerifyIntentBuilder.Build(step, null);
            // If json is null, the step bypassed VerifyEngine (acceptable — page-level
            // wait may be handled differently). If not null, it should NOT be wait_until
            // because context is "page" not "table".
            if (json != null)
            {
                json.Should().NotContain("\"type\":\"wait_until\"");
            }
        }

        [Test]
        public void Build_CrossStepAutoLink_AppearsInTable_ShouldInjectExpectedValues()
        {
            // P-CrossStepAutoLink: "Verify new combination appears in table" + prior step values
            // should auto-inject expected_values array into assertion for cross-step verification.
            var step = new TestStep
            {
                StepNo = 10,
                Action = "Verify the new combination appears in the combinations table",
                Expectation = "new combination appears in the combinations table"
            };
            var stepVars = new System.Collections.Generic.Dictionary<string, string>
            {
                { "step_4", "AD1" },
                { "step_5", "test" },
                { "step_6", "100" }
            };
            var json = VerifyIntentBuilder.Build(step, null, stepVars);
            json.Should().NotBeNull();
            json.Should().Contain("\"expected_values\"");
            json.Should().Contain("\"AD1\"");
            json.Should().Contain("\"test\"");
            json.Should().Contain("\"100\"");
            json.Should().Contain("\"type\":\"row_filter_match\"");
        }

        [Test]
        public void Build_CrossStepAutoLink_NonTableVerify_ShouldNotInject()
        {
            // Non-table "appears" verify should NOT trigger cross-step auto-link.
            var step = new TestStep
            {
                StepNo = 5,
                Action = "Verify the success notification appears",
                Expectation = "success notification appears"
            };
            var stepVars = new System.Collections.Generic.Dictionary<string, string>
            {
                { "step_2", "E2E" }
            };
            var json = VerifyIntentBuilder.Build(step, null, stepVars);
            json.Should().NotContain("\"expected_values\"");
        }

        [Test]
        public void Build_CrossStepAutoLink_NoStepVariables_ShouldNotInject()
        {
            // "appears in table" but no prior step values → should not inject empty expected_values.
            var step = new TestStep
            {
                StepNo = 10,
                Action = "Verify the new combination appears in the combinations table",
                Expectation = "new combination appears in the combinations table"
            };
            var json = VerifyIntentBuilder.Build(step, null, null);
            // No StepVariables → no expected_values injection
            if (json != null)
            {
                json.Should().NotContain("\"expected_values\"");
            }
        }

        // ─── P-Fix-SearchNoiseFilter: CrossStepAutoLink must exclude search/filter labels ───
        // Regression evidence (centrifuge_pricing, runGuid=f70235ca, 2026-07-23):
        //   Step 3 "Fill 'test' into 'search' input" pollutes expected_values with "test"
        //   → VerifyEngine checks new row contains "test" → filter mismatch.
        // Fix: InjectCrossStepValues accepts stepVariableLabels and excludes
        //      labels containing search/filter/find/query.

        [Test]
        public void Build_CrossStepAutoLink_SearchLabel_ExcludedFromExpectedValues()
        {
            var step = new TestStep
            {
                StepNo = 12,
                Action = "Verify",
                Expectation = "Verify the newly created record appears in [Services] card"
            };
            var stepVariables = new Dictionary<string, string>
            {
                { "step_3", "test" },
                { "step_5", "50" },
                { "step_10", "test1aa" }
            };
            var stepVariableActions = new Dictionary<string, string>
            {
                { "step_3", "fill" },
                { "step_5", "fill" },
                { "step_10", "fill" }
            };
            var stepVariableLabels = new Dictionary<string, string>
            {
                { "step_3", "search" },
                { "step_5", "Base Margin Percentage" },
                { "step_10", "Service Name *" }
            };

            var json = VerifyIntentBuilder.Build(step, null, stepVariables, stepVariableActions, stepVariableLabels);

            json.Should().NotBeNull();
            json.Should().Contain("\"expected_values\"");
            json.Should().NotContain("\"test\"", "search-input value 'test' must be excluded");
            json.Should().Contain("\"50\"");
            json.Should().Contain("\"test1aa\"");
        }

        [Test]
        public void Build_CrossStepAutoLink_FilterLabel_ExcludedFromExpectedValues()
        {
            var step = new TestStep
            {
                StepNo = 8,
                Action = "Verify",
                Expectation = "Verify the record appears in table"
            };
            var stepVariables = new Dictionary<string, string>
            {
                { "step_2", "active" },
                { "step_4", "AD1" }
            };
            var stepVariableActions = new Dictionary<string, string>
            {
                { "step_2", "fill" },
                { "step_4", "fill" }
            };
            var stepVariableLabels = new Dictionary<string, string>
            {
                { "step_2", "Filter Input" },
                { "step_4", "Name" }
            };

            var json = VerifyIntentBuilder.Build(step, null, stepVariables, stepVariableActions, stepVariableLabels);

            json.Should().NotBeNull();
            json.Should().Contain("\"expected_values\"");
            json.Should().NotContain("\"active\"", "filter-input value must be excluded");
            json.Should().Contain("\"AD1\"");
        }

        [Test]
        public void Build_CrossStepAutoLink_FindLabel_ExcludedFromExpectedValues()
        {
            var step = new TestStep
            {
                StepNo = 5,
                Action = "Verify",
                Expectation = "Verify the newly created record appears"
            };
            var stepVariables = new Dictionary<string, string>
            {
                { "step_1", "John" },
                { "step_3", "Manager" }
            };
            var stepVariableActions = new Dictionary<string, string>
            {
                { "step_1", "fill" },
                { "step_3", "fill" }
            };
            var stepVariableLabels = new Dictionary<string, string>
            {
                { "step_1", "Find by name" },
                { "step_3", "Title" }
            };

            var json = VerifyIntentBuilder.Build(step, null, stepVariables, stepVariableActions, stepVariableLabels);

            json.Should().NotBeNull();
            json.Should().Contain("\"expected_values\"");
            json.Should().NotContain("\"John\"", "find-input value must be excluded");
            json.Should().Contain("\"Manager\"");
        }

        [Test]
        public void Build_CrossStepAutoLink_QueryLabel_ExcludedFromExpectedValues()
        {
            var step = new TestStep
            {
                StepNo = 5,
                Action = "Verify",
                Expectation = "Verify the record exists in table"
            };
            var stepVariables = new Dictionary<string, string>
            {
                { "step_1", "test" },
                { "step_2", "result" }
            };
            var stepVariableActions = new Dictionary<string, string>
            {
                { "step_1", "fill" },
                { "step_2", "fill" }
            };
            var stepVariableLabels = new Dictionary<string, string>
            {
                { "step_1", "Query box" },
                { "step_2", "Output" }
            };

            var json = VerifyIntentBuilder.Build(step, null, stepVariables, stepVariableActions, stepVariableLabels);

            json.Should().NotBeNull();
            json.Should().Contain("\"expected_values\"");
            json.Should().NotContain("\"test\"", "query-input value must be excluded");
            json.Should().Contain("\"result\"");
        }

        [Test]
        public void Build_CrossStepAutoLink_SearchLabel_CaseInsensitive_Excluded()
        {
            var step = new TestStep
            {
                StepNo = 5,
                Action = "Verify",
                Expectation = "Verify the record appears"
            };
            var stepVariables = new Dictionary<string, string>
            {
                { "step_1", "val1" },
                { "step_2", "val2" }
            };
            var stepVariableActions = new Dictionary<string, string>
            {
                { "step_1", "fill" },
                { "step_2", "fill" }
            };
            var stepVariableLabels = new Dictionary<string, string>
            {
                { "step_1", "SEARCH" },
                { "step_2", "Name" }
            };

            var json = VerifyIntentBuilder.Build(step, null, stepVariables, stepVariableActions, stepVariableLabels);

            json.Should().NotBeNull();
            json.Should().Contain("\"expected_values\"");
            json.Should().NotContain("\"val1\"", "uppercase SEARCH label must be excluded");
            json.Should().Contain("\"val2\"");
        }

        [Test]
        public void Build_CrossStepAutoLink_SearchLabel_SubstringMatch_Excluded()
        {
            var step = new TestStep
            {
                StepNo = 5,
                Action = "Verify",
                Expectation = "Verify the record appears in table"
            };
            var stepVariables = new Dictionary<string, string>
            {
                { "step_1", "abc" },         // search label -> excluded
                { "step_2", "real_value" }   // normal label -> included
            };
            var stepVariableActions = new Dictionary<string, string>
            {
                { "step_1", "fill" },
                { "step_2", "fill" }
            };
            var stepVariableLabels = new Dictionary<string, string>
            {
                { "step_1", "Global Search Bar" },
                { "step_2", "Name" }
            };

            var json = VerifyIntentBuilder.Build(step, null, stepVariables, stepVariableActions, stepVariableLabels);

            json.Should().NotBeNull();
            json.Should().Contain("\"expected_values\"");
            json.Should().Contain("\"real_value\"");
            json.Should().NotContain("\"abc\"", "substring 'search' in label must trigger exclusion");
        }

        [Test]
        public void Build_CrossStepAutoLink_NullLabels_BackwardCompat_IncludesAll()
        {
            var step = new TestStep
            {
                StepNo = 5,
                Action = "Verify",
                Expectation = "Verify the newly created record appears"
            };
            var stepVariables = new Dictionary<string, string>
            {
                { "step_3", "test" },
                { "step_5", "50" }
            };
            var stepVariableActions = new Dictionary<string, string>
            {
                { "step_3", "fill" },
                { "step_5", "fill" }
            };

            var json = VerifyIntentBuilder.Build(step, null, stepVariables, stepVariableActions, null);

            json.Should().NotBeNull();
            json.Should().Contain("\"expected_values\"");
            json.Should().Contain("\"test\"", "when labels is null, all input-class values must be included");
            json.Should().Contain("\"50\"");
        }

        [Test]
        public void Build_CrossStepAutoLink_EmptyLabelString_IncludesValue()
        {
            var step = new TestStep
            {
                StepNo = 5,
                Action = "Verify",
                Expectation = "Verify the record appears"
            };
            var stepVariables = new Dictionary<string, string>
            {
                { "step_1", "val1" }
            };
            var stepVariableActions = new Dictionary<string, string>
            {
                { "step_1", "fill" }
            };
            var stepVariableLabels = new Dictionary<string, string>
            {
                { "step_1", "" }
            };

            var json = VerifyIntentBuilder.Build(step, null, stepVariables, stepVariableActions, stepVariableLabels);

            json.Should().NotBeNull();
            json.Should().Contain("\"expected_values\"");
            json.Should().Contain("\"val1\"", "empty string label must include the value");
        }

        [Test]
        public void Build_CrossStepAutoLink_MissingLabelEntry_IncludesValue()
        {
            var step = new TestStep
            {
                StepNo = 5,
                Action = "Verify",
                Expectation = "Verify the record appears"
            };
            var stepVariables = new Dictionary<string, string>
            {
                { "step_1", "val1" },
                { "step_2", "val2" }
            };
            var stepVariableActions = new Dictionary<string, string>
            {
                { "step_1", "fill" },
                { "step_2", "fill" }
            };
            var stepVariableLabels = new Dictionary<string, string>
            {
                { "step_1", "search" }
            };

            var json = VerifyIntentBuilder.Build(step, null, stepVariables, stepVariableActions, stepVariableLabels);

            json.Should().NotBeNull();
            json.Should().Contain("\"expected_values\"");
            json.Should().NotContain("\"val1\"", "step with search label must be excluded");
            json.Should().Contain("\"val2\"", "step without label entry must be included (fallback)");
        }

        [Test]
        public void Build_CrossStepAutoLink_MultipleSearchSteps_AllExcluded()
        {
            var step = new TestStep
            {
                StepNo = 12,
                Action = "Verify",
                Expectation = "Verify the newly created record appears"
            };
            var stepVariables = new Dictionary<string, string>
            {
                { "step_1", "search_val" },
                { "step_2", "filter_val" },
                { "step_3", "find_val" },
                { "step_4", "real_field" }
            };
            var stepVariableActions = new Dictionary<string, string>
            {
                { "step_1", "fill" },
                { "step_2", "fill" },
                { "step_3", "fill" },
                { "step_4", "fill" }
            };
            var stepVariableLabels = new Dictionary<string, string>
            {
                { "step_1", "Search Box" },
                { "step_2", "Filter Input" },
                { "step_3", "Find Field" },
                { "step_4", "Service Name" }
            };

            var json = VerifyIntentBuilder.Build(step, null, stepVariables, stepVariableActions, stepVariableLabels);

            json.Should().NotBeNull();
            json.Should().Contain("\"expected_values\"");
            json.Should().NotContain("\"search_val\"");
            json.Should().NotContain("\"filter_val\"");
            json.Should().NotContain("\"find_val\"");
            json.Should().Contain("\"real_field\"");
        }

        [Test]
        public void Build_CrossStepAutoLink_SelectActionWithSearchLabel_Excluded()
        {
            var step = new TestStep
            {
                StepNo = 5,
                Action = "Verify",
                Expectation = "Verify the record appears"
            };
            var stepVariables = new Dictionary<string, string>
            {
                { "step_1", "all" },
                { "step_2", "active" }
            };
            var stepVariableActions = new Dictionary<string, string>
            {
                { "step_1", "select" },
                { "step_2", "select" }
            };
            var stepVariableLabels = new Dictionary<string, string>
            {
                { "step_1", "Search Filter dropdown" },
                { "step_2", "Status" }
            };

            var json = VerifyIntentBuilder.Build(step, null, stepVariables, stepVariableActions, stepVariableLabels);

            json.Should().NotBeNull();
            json.Should().Contain("\"expected_values\"");
            json.Should().NotContain("\"all\"", "search-label select must be excluded");
            json.Should().Contain("\"active\"");
        }

        [Test]
        public void Build_CrossStepAutoLink_NonSearchLabel_NotExcluded()
        {
            var step = new TestStep
            {
                StepNo = 5,
                Action = "Verify",
                Expectation = "Verify the record appears"
            };
            var stepVariables = new Dictionary<string, string>
            {
                { "step_1", "test1aa" }
            };
            var stepVariableActions = new Dictionary<string, string>
            {
                { "step_1", "fill" }
            };
            var stepVariableLabels = new Dictionary<string, string>
            {
                { "step_1", "Service Name" }
            };

            var json = VerifyIntentBuilder.Build(step, null, stepVariables, stepVariableActions, stepVariableLabels);

            json.Should().NotBeNull();
            json.Should().Contain("\"expected_values\"");
            json.Should().Contain("\"test1aa\"", "non-search label must be included");
        }

        // ── P-Fix-SameLabelLastWins tests ──
        // When the same input field is filled multiple times (e.g., Step7 fill 99, Step8 fill 101
        // on "Base Max Transactions/Hour"), only the LAST value should be kept as expected_value
        // because HTML input semantics: later fill overwrites earlier value in the input box.
        // Evidence: runGuid=2c7e87d6 Step12 — both 99 and 101 entered expected_values but row
        // only shows 101 (99 was overwritten) → filter mismatch on "99" → verify failed.

        [Test]
        public void Build_CrossStepAutoLink_SameLabelTwice_LastValueKept()
        {
            // Step7 fill 99, Step8 fill 101 on same label "Base Max Transactions/Hour".
            // Only 101 should be in expected_values (99 was overwritten in the input box).
            var step = new TestStep
            {
                StepNo = 12,
                Action = "Verify",
                Expectation = "Verify the newly created record appears in table"
            };
            var stepVariables = new Dictionary<string, string>
            {
                { "step_5", "50" },
                { "step_7", "99" },
                { "step_8", "101" },
                { "step_10", "test1aa" }
            };
            var stepVariableActions = new Dictionary<string, string>
            {
                { "step_5", "fill" },
                { "step_7", "fill" },
                { "step_8", "fill" },
                { "step_10", "fill" }
            };
            var stepVariableLabels = new Dictionary<string, string>
            {
                { "step_5", "Base Margin Percentage" },
                { "step_7", "Base Max Transactions/Hour" },
                { "step_8", "Base Max Transactions/Hour" },
                { "step_10", "Service Name" }
            };

            var json = VerifyIntentBuilder.Build(step, null, stepVariables, stepVariableActions, stepVariableLabels);

            json.Should().NotBeNull();
            json.Should().Contain("\"expected_values\"");
            json.Should().Contain("\"101\"", "last value for same label must be kept");
            json.Should().NotContain("\"99\"", "earlier value for same label must be dropped (overwritten)");
            json.Should().Contain("\"50\"");
            json.Should().Contain("\"test1aa\"");
        }

        [Test]
        public void Build_CrossStepAutoLink_SameLabelThreeTimes_LastValueKept()
        {
            // Step1 fill "draft", Step2 fill "final", Step3 fill "final2" on same label "Title".
            // Only "final2" should be kept.
            var step = new TestStep
            {
                StepNo = 5,
                Action = "Verify",
                Expectation = "Verify the record appears"
            };
            var stepVariables = new Dictionary<string, string>
            {
                { "step_1", "draft" },
                { "step_2", "final" },
                { "step_3", "final2" },
                { "step_4", "other" }
            };
            var stepVariableActions = new Dictionary<string, string>
            {
                { "step_1", "fill" },
                { "step_2", "fill" },
                { "step_3", "fill" },
                { "step_4", "fill" }
            };
            var stepVariableLabels = new Dictionary<string, string>
            {
                { "step_1", "Title" },
                { "step_2", "Title" },
                { "step_3", "Title" },
                { "step_4", "Description" }
            };

            var json = VerifyIntentBuilder.Build(step, null, stepVariables, stepVariableActions, stepVariableLabels);

            json.Should().NotBeNull();
            json.Should().Contain("\"expected_values\"");
            json.Should().Contain("\"final2\"", "last value for triple-filled label must be kept");
            json.Should().NotContain("\"draft\"");
            json.Should().NotContain("\"final\"", "the quote-enclosed 'final' is the dropped middle value");
            json.Should().Contain("\"other\"", "different label must still be included");
        }

        [Test]
        public void Build_CrossStepAutoLink_SameLabelDifferentCase_LastValueKept()
        {
            // Label matching should be case-insensitive: "Email" and "email" are the same field.
            var step = new TestStep
            {
                StepNo = 5,
                Action = "Verify",
                Expectation = "Verify the record appears"
            };
            var stepVariables = new Dictionary<string, string>
            {
                { "step_1", "old@test.com" },
                { "step_2", "new@test.com" }
            };
            var stepVariableActions = new Dictionary<string, string>
            {
                { "step_1", "fill" },
                { "step_2", "fill" }
            };
            var stepVariableLabels = new Dictionary<string, string>
            {
                { "step_1", "Email" },
                { "step_2", "email" }
            };

            var json = VerifyIntentBuilder.Build(step, null, stepVariables, stepVariableActions, stepVariableLabels);

            json.Should().NotBeNull();
            json.Should().Contain("\"expected_values\"");
            json.Should().Contain("\"new@test.com\"", "last value must be kept (case-insensitive label match)");
            json.Should().NotContain("\"old@test.com\"", "earlier value must be dropped");
        }

        [Test]
        public void Build_CrossStepAutoLink_SameValueSameLabel_OnlyOneKept()
        {
            // Same value filled twice on same label — only one entry in expected_values (dedup).
            var step = new TestStep
            {
                StepNo = 5,
                Action = "Verify",
                Expectation = "Verify the record appears"
            };
            var stepVariables = new Dictionary<string, string>
            {
                { "step_1", "abc" },
                { "step_2", "abc" },
                { "step_3", "xyz" }
            };
            var stepVariableActions = new Dictionary<string, string>
            {
                { "step_1", "fill" },
                { "step_2", "fill" },
                { "step_3", "fill" }
            };
            var stepVariableLabels = new Dictionary<string, string>
            {
                { "step_1", "Name" },
                { "step_2", "Name" },
                { "step_3", "Code" }
            };

            var json = VerifyIntentBuilder.Build(step, null, stepVariables, stepVariableActions, stepVariableLabels);

            json.Should().NotBeNull();
            json.Should().Contain("\"expected_values\"");
            json.Should().Contain("\"abc\"");
            json.Should().Contain("\"xyz\"");
            // "abc" should appear only once (dedup), but we don't count occurrences in the JSON string.
        }

        [Test]
        public void Build_CrossStepAutoLink_NullLabels_SameLabelLogicSkipped()
        {
            // When stepVariableLabels is null, the SameLabelLastWins logic must be skipped
            // entirely (backward compatible) — all input-class values are kept.
            var step = new TestStep
            {
                StepNo = 5,
                Action = "Verify",
                Expectation = "Verify the record appears"
            };
            var stepVariables = new Dictionary<string, string>
            {
                { "step_1", "v1" },
                { "step_2", "v2" },
                { "step_3", "v3" }
            };
            var stepVariableActions = new Dictionary<string, string>
            {
                { "step_1", "fill" },
                { "step_2", "fill" },
                { "step_3", "fill" }
            };

            var json = VerifyIntentBuilder.Build(step, null, stepVariables, stepVariableActions, null);

            json.Should().NotBeNull();
            json.Should().Contain("\"expected_values\"");
            json.Should().Contain("\"v1\"");
            json.Should().Contain("\"v2\"");
            json.Should().Contain("\"v3\"", "null labels must keep all values (backward compat)");
        }

        [Test]
        public void Build_CrossStepAutoLink_SelectThenFillSameLabel_LastValueKept()
        {
            // Mixed action types (select then fill) on same label — last value wins regardless
            // of action type, because the UI input box shows the last value.
            var step = new TestStep
            {
                StepNo = 5,
                Action = "Verify",
                Expectation = "Verify the record appears"
            };
            var stepVariables = new Dictionary<string, string>
            {
                { "step_1", "option_a" },
                { "step_2", "manual_text" },
                { "step_3", "keep_this" }
            };
            var stepVariableActions = new Dictionary<string, string>
            {
                { "step_1", "select" },
                { "step_2", "fill" },
                { "step_3", "fill" }
            };
            var stepVariableLabels = new Dictionary<string, string>
            {
                { "step_1", "Category" },
                { "step_2", "Category" },
                { "step_3", "Other Field" }
            };

            var json = VerifyIntentBuilder.Build(step, null, stepVariables, stepVariableActions, stepVariableLabels);

            json.Should().NotBeNull();
            json.Should().Contain("\"expected_values\"");
            json.Should().Contain("\"manual_text\"", "last value for same label must be kept");
            json.Should().NotContain("\"option_a\"", "earlier select value must be dropped");
            json.Should().Contain("\"keep_this\"", "different label must be included");
        }

        // ── P-Fix-ContainerAnchorForward: container_anchor forwarding tests ──

        [Test]
        public void Build_WithContainerAnchor_CamelCase_ShouldForwardToSemanticLocator()
        {
            // P-Fix-ContainerAnchorForward: container_anchor must be forwarded from
            // IntentHint to target.semantic_locator.container_anchor so verify_runtime.py.tpl
            // can disambiguate multi-table pages (e.g., centrifuge_pricing has Adjustors +
            // Service Details tables on the same page).
            // Evidence: runGuid=ea9ef6cd Step7 — IntentHintParser extracted container_anchor
            // but VerifyIntentBuilder dropped it → MCP scanned Adjustors table (11 rows)
            // instead of Service Details table.
            var step = new TestStep
            {
                StepNo = 7,
                Action = "Verify ['test'437371] in [Service Details]",
                Expectation = "",
                IntentHint = "{\"context\":\"table\",\"action\":\"verify\",\"target_type\":\"row\",\"value\":\"'test'437371\",\"container_anchor\":{\"heading\":\"Service Details\",\"container_type\":\"container\"},\"expected\":true}"
            };
            var json = VerifyIntentBuilder.Build(step, step.IntentHint);
            json.Should().NotBeNull();
            json.Should().Contain("\"container_anchor\"");
            json.Should().Contain("\"heading\":\"Service Details\"");
            json.Should().Contain("\"container_type\":\"container\"");
        }

        [Test]
        public void Build_WithContainerAnchor_PascalCaseSubFields_ShouldNormalizeToCamelCase()
        {
            // P-Fix-ContainerAnchorForward: when container_anchor comes from TestCaseEntity
            // (Run Standard mode), sub-fields are PascalCase (Heading/Container_type).
            // VerifyIntentBuilder must normalize them to camelCase (heading/container_type)
            // so verify_runtime.py.tpl's `_container_anchor.get("heading")` works.
            // Evidence: runGuid=68853db4 Step7 — container_anchor={"Heading":"Service Details",
            // "Container_type":"container"} was forwarded but _container_heading was empty
            // because .get("heading") missed "Heading".
            var step = new TestStep
            {
                StepNo = 7,
                Action = "Verify ['test'744505] in [Service Details]",
                Expectation = "",
                IntentHint = "{\"context\":\"table\",\"action\":\"verify\",\"target_type\":\"row\",\"value\":\"'test'744505\",\"container_anchor\":{\"Heading\":\"Service Details\",\"Container_type\":\"container\"},\"expected\":true}"
            };
            var json = VerifyIntentBuilder.Build(step, step.IntentHint);
            json.Should().NotBeNull();
            json.Should().Contain("\"container_anchor\"");
            json.Should().Contain("\"heading\":\"Service Details\"",
                "PascalCase 'Heading' must be normalized to camelCase 'heading'");
            json.Should().Contain("\"container_type\":\"container\"",
                "PascalCase 'Container_type' must be normalized to camelCase 'container_type'");
            // Must NOT contain PascalCase keys
            json.Should().NotContain("\"Heading\":");
            json.Should().NotContain("\"Container_type\":");
        }

        [Test]
        public void Build_WithContainerAnchor_NestedInTargetSemanticLocator_ShouldForward()
        {
            // container_anchor may live at target.semantic_locator.container_anchor
            // (recorded format from nl_converter). IntentHintParser extracts it from
            // multiple locations; VerifyIntentBuilder must forward regardless of source.
            var step = new TestStep
            {
                StepNo = 7,
                Action = "Verify ['test'123456] in [Service Details]",
                Expectation = "",
                IntentHint = "{\"context\":\"table\",\"action\":\"verify\",\"target_type\":\"row\",\"target\":{\"semantic_locator\":{\"container_anchor\":{\"heading\":\"Service Details\",\"container_type\":\"container\"}}},\"value\":\"'test'123456\",\"expected\":true}"
            };
            var json = VerifyIntentBuilder.Build(step, step.IntentHint);
            json.Should().NotBeNull();
            json.Should().Contain("\"heading\":\"Service Details\"");
        }

        [Test]
        public void Build_WithoutContainerAnchor_ShouldNotIncludeContainerAnchorField()
        {
            // When IntentHint has no container_anchor, the output JSON must NOT contain
            // an empty container_anchor field (defensive — avoid sending null/empty
            // fields that could confuse downstream parsing).
            var step = new TestStep
            {
                StepNo = 7,
                Action = "Verify the page title is 'Home'",
                Expectation = "",
                IntentHint = "{\"context\":\"page\",\"action\":\"verify\",\"target_type\":\"title\",\"label\":\"Home\",\"expected\":true}"
            };
            var json = VerifyIntentBuilder.Build(step, step.IntentHint);
            json.Should().NotBeNull();
            json.Should().NotContain("\"container_anchor\"");
        }

        // ── P-Fix-ContainerAnchorForward: edge cases ──

        [Test]
        public void Build_WithContainerAnchor_MultiplePascalCaseFields_ShouldNormalizeAll()
        {
            // Multiple PascalCase sub-fields must ALL be normalized to camelCase.
            // The heading_tag field is PascalCase "Heading_tag" in TestCaseEntity form.
            var step = new TestStep
            {
                StepNo = 7,
                Action = "Verify ['test'111] in [Service Details]",
                Expectation = "",
                IntentHint = "{\"context\":\"table\",\"action\":\"verify\",\"target_type\":\"row\",\"value\":\"'test'111\",\"container_anchor\":{\"Heading\":\"Service Details\",\"Container_type\":\"container\",\"Heading_tag\":\"h3\"},\"expected\":true}"
            };
            var json = VerifyIntentBuilder.Build(step, step.IntentHint);
            json.Should().NotBeNull();
            json.Should().Contain("\"heading\":\"Service Details\"");
            json.Should().Contain("\"container_type\":\"container\"");
            json.Should().Contain("\"heading_tag\":\"h3\"");
            // Must NOT contain any PascalCase keys
            json.Should().NotContain("\"Heading\":");
            json.Should().NotContain("\"Container_type\":");
            json.Should().NotContain("\"Heading_tag\":");
        }

        [Test]
        public void Build_WithContainerAnchor_AlreadyCamelCase_ShouldNotDuplicate()
        {
            // When sub-fields are already camelCase, normalization should be idempotent
            // (no duplicate keys, no changes).
            var step = new TestStep
            {
                StepNo = 7,
                Action = "Verify ['test'222] in [Service Details]",
                Expectation = "",
                IntentHint = "{\"context\":\"table\",\"action\":\"verify\",\"target_type\":\"row\",\"value\":\"'test'222\",\"container_anchor\":{\"heading\":\"Service Details\",\"container_type\":\"container\"},\"expected\":true}"
            };
            var json = VerifyIntentBuilder.Build(step, step.IntentHint);
            json.Should().NotBeNull();
            json.Should().Contain("\"heading\":\"Service Details\"");
            json.Should().Contain("\"container_type\":\"container\"");
            // No PascalCase keys should appear
            json.Should().NotContain("\"Heading\":");
        }

        [Test]
        public void Build_WithContainerAnchor_InvalidJson_ShouldNotCrash()
        {
            // When ContainerAnchor is not valid JSON, VerifyIntentBuilder must not
            // crash — it should fall back to storing the raw string (defensive).
            var step = new TestStep
            {
                StepNo = 7,
                Action = "Verify ['test'333] in [Service Details]",
                Expectation = "",
                IntentHint = "{\"context\":\"table\",\"action\":\"verify\",\"target_type\":\"row\",\"value\":\"'test'333\",\"container_anchor\":\"not-valid-json\",\"expected\":true}"
            };
            // IntentHintParser will try to parse "not-valid-json" as JObject →
            // catch block stores it as-is. VerifyIntentBuilder should handle this
            // gracefully without throwing.
            var json = VerifyIntentBuilder.Build(step, step.IntentHint);
            // Whether container_anchor is present or not, the build should not crash
            json.Should().NotBeNull();
        }

        [Test]
        public void Build_WithContainerAnchor_EmptyHeading_ShouldForwardAnyway()
        {
            // When container_anchor has no heading (e.g., only container_type),
            // it should still be forwarded — verify_runtime handles empty heading
            // gracefully (falls back to first table). This test ensures we don't
            // filter out container_anchor based on sub-field content.
            var step = new TestStep
            {
                StepNo = 7,
                Action = "Verify ['test'444] in [Some Section]",
                Expectation = "",
                IntentHint = "{\"context\":\"table\",\"action\":\"verify\",\"target_type\":\"row\",\"value\":\"'test'444\",\"container_anchor\":{\"container_type\":\"card\"},\"expected\":true}"
            };
            var json = VerifyIntentBuilder.Build(step, step.IntentHint);
            json.Should().NotBeNull();
            json.Should().Contain("\"container_anchor\"");
            json.Should().Contain("\"container_type\":\"card\"");
        }

        [Test]
        public void Build_WithContainerAnchor_OneFormaProject_ShouldForward()
        {
            // Cross-project: oneforma "Verify 'E2E' in [User List]" should also
            // forward container_anchor. This is not centrifuge_pricing-specific.
            var step = new TestStep
            {
                StepNo = 10,
                Action = "Verify 'E2E' in [User List]",
                Expectation = "",
                IntentHint = "{\"context\":\"table\",\"action\":\"verify\",\"target_type\":\"row\",\"value\":\"E2E\",\"container_anchor\":{\"heading\":\"User List\",\"container_type\":\"container\"},\"expected\":true}"
            };
            var json = VerifyIntentBuilder.Build(step, step.IntentHint);
            json.Should().NotBeNull();
            json.Should().Contain("\"heading\":\"User List\"");
        }

        [Test]
        public void Build_WithContainerAnchor_FlowProject_ShouldForward()
        {
            // Cross-project: flow "Verify ['test'123] in [Process List]"
            var step = new TestStep
            {
                StepNo = 8,
                Action = "Verify ['test'123] in [Process List]",
                Expectation = "",
                IntentHint = "{\"context\":\"table\",\"action\":\"verify\",\"target_type\":\"row\",\"value\":\"'test'123\",\"container_anchor\":{\"heading\":\"Process List\",\"container_type\":\"container\"},\"expected\":true}"
            };
            var json = VerifyIntentBuilder.Build(step, step.IntentHint);
            json.Should().NotBeNull();
            json.Should().Contain("\"heading\":\"Process List\"");
        }

        [Test]
        public void Build_WithContainerAnchor_UpsProject_ShouldForward()
        {
            // Cross-project: ups "Verify ['test'456] in [Rate Card]"
            var step = new TestStep
            {
                StepNo = 9,
                Action = "Verify ['test'456] in [Rate Card]",
                Expectation = "",
                IntentHint = "{\"context\":\"table\",\"action\":\"verify\",\"target_type\":\"row\",\"value\":\"'test'456\",\"container_anchor\":{\"heading\":\"Rate Card\",\"container_type\":\"container\"},\"expected\":true}"
            };
            var json = VerifyIntentBuilder.Build(step, step.IntentHint);
            json.Should().NotBeNull();
            json.Should().Contain("\"heading\":\"Rate Card\"");
        }

        [Test]
        public void Build_WithContainerAnchor_IntuneProject_ShouldForward()
        {
            // Cross-project: intune "Verify ['test'789] in [Device List]"
            var step = new TestStep
            {
                StepNo = 6,
                Action = "Verify ['test'789] in [Device List]",
                Expectation = "",
                IntentHint = "{\"context\":\"table\",\"action\":\"verify\",\"target_type\":\"row\",\"value\":\"'test'789\",\"container_anchor\":{\"heading\":\"Device List\",\"container_type\":\"container\"},\"expected\":true}"
            };
            var json = VerifyIntentBuilder.Build(step, step.IntentHint);
            json.Should().NotBeNull();
            json.Should().Contain("\"heading\":\"Device List\"");
        }
    }
}
