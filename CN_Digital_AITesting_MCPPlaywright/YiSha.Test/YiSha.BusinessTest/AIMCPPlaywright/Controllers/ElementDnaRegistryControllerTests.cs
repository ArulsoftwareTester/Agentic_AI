using System.Collections.Generic;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Admin.WebApi.Controllers;
using YiSha.Util.Model;

namespace YiSha.BusinessTest.AIMCPPlaywright.Controllers
{
    /// <summary>
    /// Wave 2 Task 7 — Unit tests for ElementDnaRegistryController.
    ///
    /// Verifies the fix for the ConcurrentDictionary.GetOrAdd null-throw bug:
    /// in .NET Core 3.0+, GetOrAdd with a valueFactory that returns null throws
    /// ArgumentNullException. The fix replaces GetOrAdd with TryGetValue + explicit
    /// indexer assignment, and does NOT cache null results.
    ///
    /// Spec: arch-debt-paydown-from-phase4-audit/tasks.md Task 7 SubTask 7.3
    /// </summary>
    [TestFixture]
    public class ElementDnaRegistryControllerTests
    {
        /// <summary>
        /// When the YAML file is missing for a project, List must NOT throw
        /// ArgumentNullException (the pre-fix GetOrAdd bug) and must return
        /// Tag=0 with a "not found" message.
        /// </summary>
        [Test]
        public void List_WhenYamlMissing_ReturnsTag0_DoesNotThrow()
        {
            // Arrange — use a project name guaranteed to have no YAML file.
            // NormalizeProject accepts alphanumeric + underscore + hyphen.
            var controller = new ElementDnaRegistryController();
            const string nonexistentProject = "nonexistent_project_xyz";

            // Act — must not throw ArgumentNullException (the GetOrAdd null bug).
            TData<List<Dictionary<string, object>>> result = null;
            Assert.DoesNotThrow(() =>
            {
                result = controller.List(nonexistentProject);
            }, "List must not throw when the YAML file is missing (GetOrAdd null-throw bug fix).");

            // Assert — Tag=0 "not found" (the documented API contract for missing YAML).
            result.Should().NotBeNull();
            result.Tag.Should().Be(0, "missing YAML file should return Tag=0 not-found");
            result.Message.Should().Contain("not found",
                "Message should explain that the DNA YAML was not found for the project");
            result.Data.Should().BeNullOrEmpty(
                "Data should be null or empty when the YAML file is missing");
        }

        /// <summary>
        /// Repeated calls for a missing project must remain stable (no throw, no stale
        /// cache entry). This guards the "do NOT cache null" design decision: if null
        /// were cached, the second call would return the cached null without retrying
        /// disk — which would be fine functionally, but the pre-fix GetOrAdd path
        /// threw on the FIRST call. This test ensures both first and second calls are
        /// throw-free after the fix.
        /// </summary>
        [Test]
        public void List_WhenYamlMissing_SecondCallAlsoDoesNotThrow()
        {
            var controller = new ElementDnaRegistryController();
            const string nonexistentProject = "nonexistent_project_xyz_repeat";

            // First call — loads from disk, returns null (not cached).
            var first = controller.List(nonexistentProject);
            first.Tag.Should().Be(0);

            // Second call — must also not throw (null was not cached, retries disk).
            TData<List<Dictionary<string, object>>> second = null;
            Assert.DoesNotThrow(() =>
            {
                second = controller.List(nonexistentProject);
            }, "Second call for missing project must not throw either.");
            second.Tag.Should().Be(0);
        }

        /// <summary>
        /// The Get endpoint must also not throw when the YAML file is missing.
        /// Before the fix, the Get method's DnaYamlLoader.Load call would throw
        /// ArgumentNullException due to GetOrAdd returning null.
        /// </summary>
        [Test]
        public void Get_WhenYamlMissing_ReturnsTag0_DoesNotThrow()
        {
            var controller = new ElementDnaRegistryController();
            const string nonexistentProject = "nonexistent_project_xyz_get";

            TData<Dictionary<string, object>> result = null;
            Assert.DoesNotThrow(() =>
            {
                result = controller.Get("any_element_id", nonexistentProject);
            }, "Get must not throw when the YAML file is missing.");

            result.Should().NotBeNull();
            result.Tag.Should().Be(0, "missing YAML file should return Tag=0 not-found");
            result.Message.Should().Contain("not found");
        }

        /// <summary>
        /// Get with a null/empty id must short-circuit with Tag=0 before touching the
        /// cache or disk. This is a validation guard, not the GetOrAdd bug, but it
        /// documents the expected behavior.
        /// </summary>
        [Test]
        public void Get_WithEmptyId_ReturnsTag0_WithoutLoadingYaml()
        {
            var controller = new ElementDnaRegistryController();

            var result = controller.Get("", "global");

            result.Should().NotBeNull();
            result.Tag.Should().Be(0);
            result.Message.Should().Contain("id is required");
        }

        /// <summary>
        /// NormalizeProject rejects invalid characters (path traversal protection).
        /// The List method catches the InvalidOperationException and returns Tag=0
        /// with the validation message — it does NOT propagate the exception to the caller.
        /// This verifies the validation still works after the refactor (LoadFromDisk now
        /// receives the normalized name).
        /// </summary>
        [Test]
        public void List_WithInvalidProjectName_ReturnsTag0_WithValidationMessage()
        {
            var controller = new ElementDnaRegistryController();

            // "../" is rejected by NormalizeProject to prevent path traversal.
            // The List method's try-catch converts the exception to a Tag=0 response.
            var result = controller.List("../etc/passwd");

            result.Should().NotBeNull();
            result.Tag.Should().Be(0, "invalid project name should return Tag=0");
            result.Message.Should().Contain("Invalid project name",
                "Message should explain that the project name contains invalid characters");
        }

        /// <summary>
        /// The Reload endpoint must clear the cache without throwing and return
        /// a success message. This verifies the cache-clear path still works
        /// after the GetOrAdd → TryGetValue refactor.
        /// </summary>
        [Test]
        public void Reload_ClearsCache_WithoutThrowing()
        {
            var controller = new ElementDnaRegistryController();

            TData result = null;
            Assert.DoesNotThrow(() =>
            {
                result = controller.Reload();
            }, "Reload must not throw.");

            result.Should().NotBeNull();
            result.Tag.Should().Be(1, "Reload should succeed");
            result.Message.Should().Contain("cleared");
        }

        /// <summary>
        /// Load the real testing_coworker.yaml and verify that nested fields
        /// (dom_signature, localization_strategies) survive the YamlDotNet
        /// → Dictionary&lt;string, object&gt; → JSON round-trip with their
        /// snake_case keys intact. This guards against a regression where the
        /// frontend DNA detail modal shows "No DOM signature" / "No strategies"
        /// for entries that DO have them in the YAML.
        /// </summary>
        [Test]
        public void List_RealYaml_PreservesNestedSnakeCaseFields()
        {
            // Force a fresh load (clear any cached entry from other tests).
            new ElementDnaRegistryController().Reload();

            var controller = new ElementDnaRegistryController();
            TData<List<Dictionary<string, object>>> result = null;
            Assert.DoesNotThrow(() => result = controller.List("testing_coworker"),
                "List must not throw for the real testing_coworker YAML.");

            // If the YAML file is not reachable from the test runner's working
            // directory (path resolution walks up looking for the CMP marker dir),
            // skip rather than fail — this is an environment issue, not a code bug.
            if (result.Tag == 0 && result.Message != null && result.Message.Contains("not found"))
            {
                Assert.Ignore(
                    "testing_coworker.yaml not reachable from test runner CWD — " +
                    "run from repo root or set DNA_REPO_ROOT. Skipping.");
                return;
            }

            result.Tag.Should().Be(1, "real YAML should load successfully");
            result.Data.Should().NotBeNullOrEmpty("testing_coworker.yaml has 25+ elements");

            // Pick the first element with a dom_signature (skip DNA entries that
            // legitimately lack one — e.g., project_selector uses dna_id instead).
            Dictionary<string, object> elementWithDomSig = null;
            foreach (var el in result.Data)
            {
                if (el.TryGetValue("dom_signature", out var domVal) && domVal != null)
                {
                    elementWithDomSig = el;
                    break;
                }
            }
            elementWithDomSig.Should().NotBeNull(
                "at least one element should have a dom_signature in testing_coworker.yaml");

            // Verify the nested dict survived NormalizeYamlObject as Dictionary<string, object>
            // (not Dictionary<object, object>, which would serialize with object keys and
            // break the frontend's element.dom_signature access).
            var domSig = elementWithDomSig["dom_signature"];
            domSig.Should().BeOfType<Dictionary<string, object>>(
                "NormalizeYamlObject must convert nested YAML mappings to Dictionary<string, object> " +
                "so Newtonsoft.Json emits snake_case keys that the frontend can read");

            var domSigDict = (Dictionary<string, object>)domSig;
            domSigDict.Should().ContainKey("trigger_pattern",
                "dom_signature must preserve its trigger_pattern key");

            // Verify localization_strategies is a List<object> of Dictionary<string, object>
            elementWithDomSig.Should().ContainKey("localization_strategies",
                "element should have localization_strategies");
            var strategies = elementWithDomSig["localization_strategies"];
            strategies.Should().BeOfType<List<object>>(
                "NormalizeYamlObject must convert YAML sequences to List<object>");

            var strategiesList = (List<object>)strategies;
            strategiesList.Should().NotBeEmpty("test_suite_menu has 1 strategy");
            strategiesList[0].Should().BeOfType<Dictionary<string, object>>(
                "strategy items must be Dictionary<string, object> for JSON serialization");

            // Verify confidence is a numeric type (double), not string — YamlDotNet's
            // default DeserializerBuilder parses 0.9 as double. A regression here would
            // cause the frontend renderConfidence(v) to receive a string, which previously
            // crashed with "v.toFixed is not a function".
            elementWithDomSig.Should().ContainKey("confidence");
            var confidence = elementWithDomSig["confidence"];
            confidence.Should().BeOfType<double>(
                "YamlDotNet must parse '0.9' as double, not string — " +
                "frontend renderConfidence expects a number for toFixed()");
        }
    }
}
