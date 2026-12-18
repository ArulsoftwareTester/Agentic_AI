using System;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using YiSha.Business.AIMCPPlaywright;
using Xunit;

namespace YiSha.Business.Tests.AIMCPPlaywright
{
    /// <summary>
    /// Unit tests for <see cref="RepairQueueEvidenceService"/> (spec:
    /// repair-cases-only-pipeline-drop-gates, subtask 5.3 — "human consumer").
    ///
    /// <see cref="RepairQueueEvidenceService.GetEntriesForCase"/> mixes file IO
    /// + ProjectBLL lookup, so the DB-touching path is covered here through its
    /// private pure helpers (reflection) + guard clauses that return an empty
    /// JArray before any IO happens. The DB-backed end-to-end path is verified
    /// manually via the GetTestcase API (Tag=1 + PrecheckRepairEntries).
    /// </summary>
    public class RepairQueueEvidenceServiceTests
    {
        /// <summary>
        /// Parse JSON the way production does (GetEntriesForCase uses
        /// DateParseHandling.None) so ISO timestamps stay raw strings.
        /// </summary>
        private static JObject ParseNoDates(string json)
        {
            using var reader = new JsonTextReader(new StringReader(json))
            {
                DateParseHandling = DateParseHandling.None
            };
            return JObject.Load(reader);
        }

        private static JObject InvokeNormalizeEntry(JObject raw)
        {
            var method = typeof(RepairQueueEvidenceService).GetMethod(
                "NormalizeEntry", BindingFlags.NonPublic | BindingFlags.Static);
            Assert.NotNull(method);
            return (JObject)method.Invoke(null, new object[] { raw });
        }

        private static IEnumerable<JToken> InvokeCollectRawEntries(JObject root)
        {
            var method = typeof(RepairQueueEvidenceService).GetMethod(
                "CollectRawEntries", BindingFlags.NonPublic | BindingFlags.Static);
            Assert.NotNull(method);
            return (IEnumerable<JToken>)method.Invoke(null, new object[] { root });
        }

        #region GetEntriesForCase guard clauses (no IO before these pass)

        [Theory]
        [InlineData(0)]
        [InlineData(-5)]
        public void GetEntriesForCase_NonPositiveProjectId_ReturnsEmpty(long projectId)
        {
            var result = RepairQueueEvidenceService.GetEntriesForCase(projectId, "Case A");
            Assert.NotNull(result);
            Assert.Empty(result);
        }

        [Theory]
        [InlineData(null)]
        [InlineData("")]
        [InlineData("   ")]
        public void GetEntriesForCase_BlankCaseName_ReturnsEmpty(string caseName)
        {
            var result = RepairQueueEvidenceService.GetEntriesForCase(7, caseName);
            Assert.NotNull(result);
            Assert.Empty(result);
        }

        #endregion

        #region CollectRawEntries — current vs legacy queue shapes

        [Fact]
        public void CollectRawEntries_CurrentShape_PrefersEntriesArray()
        {
            var root = ParseNoDates(@"
            {
              ""entries"": [ { ""case_id"": ""A"" } ],
              ""flagged_cases"": [ { ""case_id"": ""A"", ""reason"": ""legacy"" } ]
            }");

            var collected = new List<JToken>(InvokeCollectRawEntries(root));

            Assert.Single(collected);
            Assert.Equal("A", ((JObject)collected[0]).Value<string>("case_id"));
            Assert.Null(((JObject)collected[0]).Value<string>("reason"));
        }

        [Fact]
        public void CollectRawEntries_LegacyShape_FallsBackToFlaggedCases()
        {
            var root = ParseNoDates(@"
            {
              ""flagged_cases"": [ { ""case_id"": ""B"", ""reason"": ""precheck failed"" } ]
            }");

            var collected = new List<JToken>(InvokeCollectRawEntries(root));

            Assert.Single(collected);
            Assert.Equal("precheck failed", ((JObject)collected[0]).Value<string>("reason"));
        }

        [Fact]
        public void CollectRawEntries_EmptyQueue_ReturnsNoEntries()
        {
            var root = new JObject();

            var collected = new List<JToken>(InvokeCollectRawEntries(root));

            Assert.Empty(collected);
        }

        #endregion

        #region NormalizeEntry — display contract

        [Fact]
        public void NormalizeEntry_CurrentEntry_KeepsStructuredFields()
        {
            var raw = ParseNoDates(@"
            {
              ""case_id"": ""Case A"",
              ""stage"": ""precheck"",
              ""step_no"": 3,
              ""root_cause"": ""registry stale"",
              ""evidence"": { ""type"": ""static"", ""file"": ""x.cs"", ""lines"": ""10-20"" },
              ""suggested_fix"": ""re-run census"",
              ""fixable"": ""yes"",
              ""last_verified"": ""2026-09-21T10:00:00""
            }");

            var normalized = InvokeNormalizeEntry(raw);

            Assert.Equal("precheck", normalized.Value<string>("stage"));
            Assert.Equal(3, normalized.Value<int?>("step_no"));
            Assert.Equal("registry stale", normalized.Value<string>("root_cause"));
            Assert.Equal("static", normalized["evidence"].Value<string>("type"));
            Assert.Equal("re-run census", normalized.Value<string>("suggested_fix"));
            Assert.Equal("yes", normalized.Value<string>("fixable"));
            Assert.Equal("2026-09-21T10:00:00", normalized.Value<string>("last_verified"));
            // case_id is identity, not display payload — must not leak into the row.
            Assert.Null(normalized["case_id"]);
        }

        [Fact]
        public void NormalizeEntry_LegacyReasonRow_MapsToImportPostprocessStage()
        {
            var raw = ParseNoDates(@"{ ""case_id"": ""Case B"", ""reason"": ""flagged at import"" }");

            var normalized = InvokeNormalizeEntry(raw);

            Assert.Equal("import_postprocess", normalized.Value<string>("stage"));
            Assert.Equal(0, normalized.Value<int?>("step_no"));
            Assert.Equal("flagged at import", normalized.Value<string>("root_cause"));
            Assert.Null(normalized["evidence"]);
            Assert.Null(normalized["suggested_fix"]);
        }

        [Fact]
        public void NormalizeEntry_ObjectSuggestedFix_IsCoercedToJsonString()
        {
            var raw = ParseNoDates(@"
            {
              ""stage"": ""precheck"",
              ""suggested_fix"": { ""action"": ""re_record"", ""case"": ""X"" }
            }");

            var normalized = InvokeNormalizeEntry(raw);

            var fix = normalized.Value<string>("suggested_fix");
            Assert.Contains("re_record", fix);
            Assert.True(fix.StartsWith("{") && fix.EndsWith("}"));
        }

        [Fact]
        public void NormalizeEntry_MultiEvidenceArray_KeepsFirstObjectOnly()
        {
            var raw = ParseNoDates(@"
            {
              ""stage"": ""precheck"",
              ""evidence"": [
                { ""type"": ""static"", ""file"": ""a.cs"" },
                { ""type"": ""probe"", ""probe"": ""p1"" }
              ]
            }");

            var normalized = InvokeNormalizeEntry(raw);

            Assert.Equal("a.cs", normalized["evidence"].Value<string>("file"));
            Assert.Null(normalized["evidence"].Value<string>("probe"));
        }

        [Fact]
        public void NormalizeEntry_MissingStage_DefaultsToImportPostprocess()
        {
            var raw = ParseNoDates(@"{ ""root_cause"": ""unknown"" }");

            var normalized = InvokeNormalizeEntry(raw);

            Assert.Equal("import_postprocess", normalized.Value<string>("stage"));
        }

        #endregion
    }
}
