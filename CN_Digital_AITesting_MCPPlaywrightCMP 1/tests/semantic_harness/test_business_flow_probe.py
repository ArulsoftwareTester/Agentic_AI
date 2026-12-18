"""Unit tests for business_flow_probe.py — Phase 4 Task 18.

Covers the 8 required test cases:
  1. test_entity_to_domain_mapping  — TestCaseEntity -> A, SuiteEntity -> B, etc.
  2. test_page_to_domain_mapping     — Library -> A, TestSuite -> B, etc.
  3. test_13_domains_present         — all A-M domains in output
  4. test_case_count_estimate_positive — each domain has case_count_estimate > 0
  5. test_business_flows_raw_json_written — verify JSON output file
  6. test_missing_entity_dir_handled — graceful handling of missing dirs
  7. test_domain_l_cross_module      — cross-module workflow detection
  8. test_domain_m_exception_patterns — error handling (try/catch) detection
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from semantic_harness._10_source_probe.business_flow_probe import (
    BusinessFlow,
    DOMAIN_DEFINITIONS,
    ENTITY_PREFIX_TO_DOMAIN,
    PAGE_NAME_TO_DOMAIN,
    _probe_with_paths,
    map_class_to_domain,
    map_page_to_domain,
    scan_bll_cross_module,
    scan_bll_error_patterns,
    scan_entities,
    scan_pages,
)


# ── Fixtures: synthetic source trees ────────────────────────────────────────

# A handful of entity classes covering domains A-K
ENTITY_CS_TEMPLATE = '''using System;

namespace YiSha.Entity.AIMCPPlaywright
{{
    public class {cls} : BaseExtensionEntity
    {{
        public string Name {{ get; set; }}
    }}
}}
'''


def _make_entity_dir(tmp_path: Path, class_names) -> Path:
    """Create a synthetic entity directory with one .cs file per class."""
    entity_dir = tmp_path / "Entity"
    entity_dir.mkdir()
    for cls in class_names:
        (entity_dir / f"{cls}.cs").write_text(
            ENTITY_CS_TEMPLATE.format(cls=cls), encoding="utf-8"
        )
    return entity_dir


def _make_bll_dir(tmp_path: Path, files: dict) -> Path:
    """Create a synthetic BLL directory.

    Args:
        files: mapping of filename -> file content string.
    """
    bll_dir = tmp_path / "BLL"
    bll_dir.mkdir()
    for name, content in files.items():
        (bll_dir / name).write_text(content, encoding="utf-8")
    return bll_dir


def _make_pages_dir(tmp_path: Path, page_names) -> Path:
    """Create a synthetic FE pages directory with one subdir per page."""
    pages_dir = tmp_path / "pages"
    pages_dir.mkdir()
    for name in page_names:
        page_dir = pages_dir / name
        page_dir.mkdir()
        # Add a dummy .tsx so the directory is non-empty
        (page_dir / f"{name}.tsx").write_text(
            f"export default function {name}() {{ return null; }}",
            encoding="utf-8",
        )
    return pages_dir


@pytest.fixture
def synthetic_dirs(tmp_path: Path):
    """Create synthetic entity / BLL / pages directories for integration tests."""
    entity_dir = _make_entity_dir(tmp_path, [
        "TestCaseEntity", "TestCaseVariableEntity", "TestCaseDependencyEdgeEntity",
        "SuiteEntity", "SuitTestCaseMapEntity",
        "BatchRunEntity",
        "TerminologyEntity", "TermKnowledgeEntity",
        "IntentEntity", "IntentMappingEntity",
        "BreakingChangeEntity",
        "CapabilityGapEntity",
        "EnvironmentEntity", "AccountEntity", "ServiceAccountEntity",
    ])

    bll_dir = _make_bll_dir(tmp_path, {
        "TestCaseBLL.cs": '''using System;
namespace YiSha.Business.AIMCPPlaywright
{
    public class TestCaseBLL
    {
        private SuiteBLL suiteBLL = new SuiteBLL();
        private FileUploadBLL fileUploadBLL = new FileUploadBLL();
        public void SaveForm()
        {
            try { suiteBLL.AddCase(); }
            catch (Exception ex) { throw; }
        }
    }
}
''',
        "SuiteBLL.cs": '''using System;
namespace YiSha.Business.AIMCPPlaywright
{
    public class SuiteBLL
    {
        public void AddCase() { }
    }
}
''',
    })

    pages_dir = _make_pages_dir(tmp_path, [
        "Library", "TestSuite", "RunPass", "Terminology", "Intent",
        "Account", "Site", "Prd", "BreakingChanges", "CapabilityInsights",
    ])

    return entity_dir, bll_dir, pages_dir


# ── Test 1: entity-to-domain mapping ────────────────────────────────────────

class TestEntityToDomainMapping:
    """Verify entity class names map to the correct business domain."""

    def test_entity_to_domain_mapping(self):
        # Domain A: TestCase Lifecycle
        assert map_class_to_domain("TestCaseEntity") == "A"
        assert map_class_to_domain("TestCaseHistoryEntity") == "A"
        assert map_class_to_domain("TestCaseRunResultEntity") == "A"

        # Domain B: TestSuite Composition
        assert map_class_to_domain("SuiteEntity") == "B"
        assert map_class_to_domain("SuitTestCaseMapEntity") == "B"
        assert map_class_to_domain("SuiteDetailEntity") == "B"

        # Domain C: RunPass Execution
        assert map_class_to_domain("BatchRunEntity") == "B" or \
               map_class_to_domain("BatchRunEntity") == "C"
        assert map_class_to_domain("BatchRunEntity") == "C"
        assert map_class_to_domain("RunPassEntity") == "C"
        assert map_class_to_domain("RunHistoryEntity") == "C"

        # Domain D: Terminology
        assert map_class_to_domain("TerminologyEntity") == "D"
        assert map_class_to_domain("TermKnowledgeEntity") == "D"

        # Domain E: Intent
        assert map_class_to_domain("IntentEntity") == "E"
        assert map_class_to_domain("IntentMappingEntity") == "E"

        # Domain F: Variable (compound prefix beats TestCase)
        assert map_class_to_domain("TestCaseVariableEntity") == "F"
        assert map_class_to_domain("TestCaseVariableHistoryEntity") == "F"
        assert map_class_to_domain("VariableTraceEntity") == "F"

        # Domain G: Dependency (compound prefix beats TestCase)
        assert map_class_to_domain("TestCaseDependencyEdgeEntity") == "G"

        # Domain H: Environment
        assert map_class_to_domain("EnvironmentEntity") == "H"
        assert map_class_to_domain("SiteEntity") == "H"
        assert map_class_to_domain("AccountEntity") == "H"
        assert map_class_to_domain("ServiceAccountEntity") == "H"

        # Domain I: Prd
        assert map_class_to_domain("PrdEntity") == "I"

        # Domain J: BreakingChange
        assert map_class_to_domain("BreakingChangeEntity") == "J"

        # Domain K: CapabilityInsights
        assert map_class_to_domain("CapabilityGapEntity") == "K"
        assert map_class_to_domain("CapabilityLearnedEntity") == "K"

    def test_unmapped_entity_returns_empty(self):
        """Classes not matching any prefix return empty string."""
        assert map_class_to_domain("AIWorkFlowEntity") == ""
        assert map_class_to_domain("MCPToolEntity") == ""
        assert map_class_to_domain("ProjectEntity") == ""

    def test_bll_class_also_mapped(self):
        """BLL class names use the same prefix mapping."""
        assert map_class_to_domain("TestCaseBLL") == "A"
        assert map_class_to_domain("SuiteBLL") == "B"
        assert map_class_to_domain("BatchRunBLL") == "C"
        assert map_class_to_domain("TerminologyBLL") == "D"
        assert map_class_to_domain("IntentBLL") == "E"
        assert map_class_to_domain("BreakingChangeBLL") == "J"
        assert map_class_to_domain("CapabilityGapBLL") == "K"


# ── Test 2: page-to-domain mapping ──────────────────────────────────────────

class TestPageToDomainMapping:
    """Verify FE page directory names map to the correct business domain."""

    def test_page_to_domain_mapping(self):
        assert map_page_to_domain("Library") == "A"
        assert map_page_to_domain("TestSuite") == "B"
        assert map_page_to_domain("McpTestSuite") == "B"
        assert map_page_to_domain("RunPass") == "C"
        assert map_page_to_domain("SiteDetail") == "C"
        assert map_page_to_domain("Terminology") == "D"
        assert map_page_to_domain("Intent") == "E"
        assert map_page_to_domain("Account") == "H"
        assert map_page_to_domain("Site") == "H"
        assert map_page_to_domain("Prd") == "I"
        assert map_page_to_domain("BreakingChanges") == "J"
        assert map_page_to_domain("CapabilityInsights") == "K"

    def test_unmapped_page_returns_empty(self):
        """Pages not in the mapping return empty string."""
        assert map_page_to_domain("Home") == ""
        assert map_page_to_domain("Login") == ""
        assert map_page_to_domain("Documentation") == ""


# ── Test 3: 13 domains present ──────────────────────────────────────────────

class TestThirteenDomainsPresent:
    """Verify all 13 domains (A-M) are present in the output."""

    def test_13_domains_present(self, synthetic_dirs):
        entity_dir, bll_dir, pages_dir = synthetic_dirs
        flows = _probe_with_paths(entity_dir, bll_dir, pages_dir)

        domain_ids = {f.domain_id for f in flows}
        expected = {"A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M"}
        assert domain_ids == expected, f"Missing domains: {expected - domain_ids}"

    def test_domain_definitions_count(self):
        """DOMAIN_DEFINITIONS constant has exactly 13 entries."""
        assert len(DOMAIN_DEFINITIONS) == 13

    def test_flows_count_is_13(self, synthetic_dirs):
        entity_dir, bll_dir, pages_dir = synthetic_dirs
        flows = _probe_with_paths(entity_dir, bll_dir, pages_dir)
        assert len(flows) == 13

    def test_domain_names_match_definitions(self, synthetic_dirs):
        """Each BusinessFlow's domain_name matches DOMAIN_DEFINITIONS."""
        entity_dir, bll_dir, pages_dir = synthetic_dirs
        flows = _probe_with_paths(entity_dir, bll_dir, pages_dir)

        expected_names = {d[0]: d[1] for d in DOMAIN_DEFINITIONS}
        for f in flows:
            assert f.domain_name == expected_names[f.domain_id], \
                f"Domain {f.domain_id} name mismatch: {f.domain_name} vs {expected_names[f.domain_id]}"


# ── Test 4: case_count_estimate positive ────────────────────────────────────

class TestCaseCountEstimatePositive:
    """Every domain must have case_count_estimate > 0."""

    def test_case_count_estimate_positive(self, synthetic_dirs):
        entity_dir, bll_dir, pages_dir = synthetic_dirs
        flows = _probe_with_paths(entity_dir, bll_dir, pages_dir)

        for f in flows:
            assert f.case_count_estimate > 0, \
                f"Domain {f.domain_id} ({f.domain_name}) has case_count_estimate={f.case_count_estimate}"

    def test_domain_with_entities_has_higher_estimate(self, synthetic_dirs):
        """A domain with entities should have a higher estimate than one without."""
        entity_dir, bll_dir, pages_dir = synthetic_dirs
        flows = _probe_with_paths(entity_dir, bll_dir, pages_dir)

        by_id = {f.domain_id: f for f in flows}
        # Domain A has TestCaseEntity (entities) → estimate > 1
        assert by_id["A"].case_count_estimate > 1
        # Domain F has TestCaseVariableEntity → estimate > 1
        assert by_id["F"].case_count_estimate > 1

    def test_empty_domain_still_positive(self, tmp_path):
        """Domains with no entities/pages (e.g. G, I, L, M) still get >= 1."""
        # Empty directories — no entities, no BLL, no pages
        entity_dir = tmp_path / "EmptyEntity"
        entity_dir.mkdir()
        bll_dir = tmp_path / "EmptyBLL"
        bll_dir.mkdir()
        pages_dir = tmp_path / "EmptyPages"
        pages_dir.mkdir()

        flows = _probe_with_paths(entity_dir, bll_dir, pages_dir)
        for f in flows:
            assert f.case_count_estimate >= 1, \
                f"Domain {f.domain_id} should have >= 1, got {f.case_count_estimate}"


# ── Test 5: business_flows_raw.json written ─────────────────────────────────

class TestBusinessFlowsRawJsonWritten:
    """Verify business_flows_raw.json is written to output_dir."""

    def test_business_flows_raw_json_written(self, synthetic_dirs, tmp_path):
        entity_dir, bll_dir, pages_dir = synthetic_dirs
        output_dir = tmp_path / "output"
        flows = _probe_with_paths(entity_dir, bll_dir, pages_dir, output_dir)

        # File exists
        json_path = output_dir / "business_flows_raw.json"
        assert json_path.exists(), "business_flows_raw.json was not written"

        # Parse and verify structure
        data = json.loads(json_path.read_text(encoding="utf-8"))
        assert "business_flows" in data
        assert "cross_module_workflows" in data
        assert "error_patterns" in data

        # business_flows has 13 entries
        assert len(data["business_flows"]) == 13

        # Each entry has required fields
        for entry in data["business_flows"]:
            assert "domain_id" in entry
            assert "domain_name" in entry
            assert "sub_domains" in entry
            assert "entities" in entry
            assert "pages" in entry
            assert "case_count_estimate" in entry

        # Domain IDs are A-M
        domain_ids = {e["domain_id"] for e in data["business_flows"]}
        assert domain_ids == {
            "A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M"
        }

    def test_json_consistent_with_returned_flows(self, synthetic_dirs, tmp_path):
        """JSON output matches the returned BusinessFlow list."""
        entity_dir, bll_dir, pages_dir = synthetic_dirs
        output_dir = tmp_path / "output"
        flows = _probe_with_paths(entity_dir, bll_dir, pages_dir, output_dir)

        json_path = output_dir / "business_flows_raw.json"
        data = json.loads(json_path.read_text(encoding="utf-8"))

        assert len(data["business_flows"]) == len(flows)
        for flow, entry in zip(flows, data["business_flows"]):
            assert flow.to_dict() == entry

    def test_no_output_dir_skips_json(self, synthetic_dirs):
        """When output_dir is None, no JSON is written (no crash)."""
        entity_dir, bll_dir, pages_dir = synthetic_dirs
        # output_dir=None (default) — should not crash
        flows = _probe_with_paths(entity_dir, bll_dir, pages_dir)
        assert len(flows) == 13


# ── Test 6: missing entity dir handled ──────────────────────────────────────

class TestMissingEntityDirHandled:
    """Graceful handling of missing directories."""

    def test_missing_entity_dir_handled(self, tmp_path):
        """Missing entity directory → no crash, empty entities for all domains."""
        entity_dir = tmp_path / "NonExistent"
        bll_dir = _make_bll_dir(tmp_path, {})
        pages_dir = _make_pages_dir(tmp_path, ["Library"])

        # Should not raise
        flows = _probe_with_paths(entity_dir, bll_dir, pages_dir)

        # All 13 domains present
        assert len(flows) == 13
        # No entities in any domain (entity dir was missing)
        for f in flows:
            assert f.entities == [], \
                f"Domain {f.domain_id} should have no entities, got {f.entities}"

    def test_missing_bll_dir_handled(self, tmp_path):
        """Missing BLL directory → no crash, empty L/M workflow lists."""
        entity_dir = _make_entity_dir(tmp_path, ["TestCaseEntity"])
        bll_dir = tmp_path / "NonExistentBLL"
        pages_dir = _make_pages_dir(tmp_path, ["Library"])

        flows = _probe_with_paths(entity_dir, bll_dir, pages_dir)
        assert len(flows) == 13
        # Domain L and M still have case_count_estimate >= 1
        by_id = {f.domain_id: f for f in flows}
        assert by_id["L"].case_count_estimate >= 1
        assert by_id["M"].case_count_estimate >= 1

    def test_missing_pages_dir_handled(self, tmp_path):
        """Missing pages directory → no crash, empty pages for all domains."""
        entity_dir = _make_entity_dir(tmp_path, ["TestCaseEntity"])
        bll_dir = _make_bll_dir(tmp_path, {})
        pages_dir = tmp_path / "NonExistentPages"

        flows = _probe_with_paths(entity_dir, bll_dir, pages_dir)
        assert len(flows) == 13
        for f in flows:
            assert f.pages == []

    def test_scan_entities_missing_dir(self, tmp_path):
        """scan_entities returns empty dict for missing dir."""
        result = scan_entities(tmp_path / "DoesNotExist")
        assert result == {}

    def test_scan_pages_missing_dir(self, tmp_path):
        """scan_pages returns empty dict for missing dir."""
        result = scan_pages(tmp_path / "DoesNotExist")
        assert result == {}


# ── Test 7: Domain L cross-module detection ─────────────────────────────────

class TestDomainLCrossModule:
    """Verify cross-module workflow detection (Domain L)."""

    def test_domain_l_cross_module(self, synthetic_dirs, tmp_path):
        """TestCaseBLL references SuiteBLL → cross-module workflow detected."""
        entity_dir, bll_dir, pages_dir = synthetic_dirs
        output_dir = tmp_path / "output"
        flows = _probe_with_paths(entity_dir, bll_dir, pages_dir, output_dir)

        by_id = {f.domain_id: f for f in flows}
        # Domain L has case_count_estimate > 1 (at least 1 cross-module workflow)
        assert by_id["L"].case_count_estimate > 1, \
            f"Domain L estimate should reflect cross-module workflows, got {by_id['L'].case_count_estimate}"

        # JSON output contains the workflow
        data = json.loads((output_dir / "business_flows_raw.json").read_text(encoding="utf-8"))
        assert len(data["cross_module_workflows"]) > 0
        # TestCaseBLL (domain A) -> SuiteBLL (domain B) should be present
        workflow_strs = data["cross_module_workflows"]
        assert any("TestCaseBLL" in w and "SuiteBLL" in w for w in workflow_strs), \
            f"Expected TestCaseBLL -> SuiteBLL in {workflow_strs}"

    def test_scan_bll_cross_module_direct(self, tmp_path):
        """Direct test of scan_bll_cross_module with synthetic BLL files."""
        bll_dir = _make_bll_dir(tmp_path, {
            "TestCaseBLL.cs": '''namespace Test
{
    public class TestCaseBLL
    {
        private SuiteBLL suiteBLL = new SuiteBLL();
        private IntentBLL intentBLL = new IntentBLL();
    }
}
''',
            "SuiteBLL.cs": '''namespace Test
{
    public class SuiteBLL
    {
        // no cross-module refs
    }
}
''',
            "IntentBLL.cs": '''namespace Test
{
    public class IntentBLL
    {
        private TestCaseBLL testCaseBLL = new TestCaseBLL();
    }
}
''',
        })

        workflows = scan_bll_cross_module(bll_dir)
        # TestCaseBLL -> SuiteBLL (A -> B), TestCaseBLL -> IntentBLL (A -> E),
        # IntentBLL -> TestCaseBLL (E -> A)
        assert len(workflows) >= 3
        assert "TestCaseBLL -> SuiteBLL" in workflows
        assert "TestCaseBLL -> IntentBLL" in workflows
        assert "IntentBLL -> TestCaseBLL" in workflows

    def test_no_cross_module_when_same_domain(self, tmp_path):
        """BLL references within the same domain are not cross-module."""
        bll_dir = _make_bll_dir(tmp_path, {
            "TestCaseBLL.cs": '''namespace Test
{
    public class TestCaseBLL
    {
        private TestCaseHistoryBLL historyBLL = new TestCaseHistoryBLL();
    }
}
''',
            "TestCaseHistoryBLL.cs": '''namespace Test
{
    public class TestCaseHistoryBLL { }
}
''',
        })
        # Both TestCaseBLL and TestCaseHistoryBLL → domain A (same domain)
        workflows = scan_bll_cross_module(bll_dir)
        assert workflows == []

    def test_cross_module_skips_self_reference(self, tmp_path):
        """Self-references (same class name) are not counted."""
        bll_dir = _make_bll_dir(tmp_path, {
            "TestCaseBLL.cs": '''namespace Test
{
    public class TestCaseBLL
    {
        // Self-reference in a comment or string should not count
        private TestCaseBLL self;
    }
}
''',
        })
        workflows = scan_bll_cross_module(bll_dir)
        assert workflows == []

    def test_cross_module_skips_unmapped_bll(self, tmp_path):
        """BLL classes not mapping to any domain are skipped."""
        bll_dir = _make_bll_dir(tmp_path, {
            "AIWorkFlowBLL.cs": '''namespace Test
{
    public class AIWorkFlowBLL
    {
        private TestCaseBLL testCaseBLL = new TestCaseBLL();
    }
}
''',
            "TestCaseBLL.cs": '''namespace Test
{
    public class TestCaseBLL { }
}
''',
        })
        # AIWorkFlowBLL doesn't map to any domain → no workflow from it
        workflows = scan_bll_cross_module(bll_dir)
        assert workflows == []


# ── Test 8: Domain M exception patterns ─────────────────────────────────────

class TestDomainMExceptionPatterns:
    """Verify error handling pattern detection (Domain M)."""

    def test_domain_m_exception_patterns(self, synthetic_dirs, tmp_path):
        """TestCaseBLL.cs has try/catch → Domain M has error patterns."""
        entity_dir, bll_dir, pages_dir = synthetic_dirs
        output_dir = tmp_path / "output"
        flows = _probe_with_paths(entity_dir, bll_dir, pages_dir, output_dir)

        by_id = {f.domain_id: f for f in flows}
        # Domain M has case_count_estimate > 1 (at least 1 error pattern)
        assert by_id["M"].case_count_estimate > 1, \
            f"Domain M estimate should reflect error patterns, got {by_id['M'].case_count_estimate}"

        # JSON output contains the error pattern
        data = json.loads((output_dir / "business_flows_raw.json").read_text(encoding="utf-8"))
        assert len(data["error_patterns"]) > 0
        # TestCaseBLL has try/catch in the fixture
        pattern_strs = data["error_patterns"]
        assert any("TestCaseBLL" in p for p in pattern_strs), \
            f"Expected TestCaseBLL in error patterns, got {pattern_strs}"

    def test_scan_bll_error_patterns_direct(self, tmp_path):
        """Direct test of scan_bll_error_patterns with try/catch."""
        bll_dir = _make_bll_dir(tmp_path, {
            "TestCaseBLL.cs": '''namespace Test
{
    public class TestCaseBLL
    {
        public void Save()
        {
            try { DoWork(); }
            catch (Exception ex) { Log(ex); }
        }
    }
}
''',
            "SuiteBLL.cs": '''namespace Test
{
    public class SuiteBLL
    {
        // No try/catch here
        public void Add() { }
    }
}
''',
        })
        patterns = scan_bll_error_patterns(bll_dir)
        # Only TestCaseBLL has try/catch
        assert len(patterns) == 1
        assert "TestCaseBLL" in patterns[0]
        assert "try" in patterns[0]
        assert "catch" in patterns[0]

    def test_no_error_patterns_when_no_try_catch(self, tmp_path):
        """BLL files without try/catch → empty patterns list."""
        bll_dir = _make_bll_dir(tmp_path, {
            "SuiteBLL.cs": '''namespace Test
{
    public class SuiteBLL
    {
        public void Add() { }
    }
}
''',
        })
        patterns = scan_bll_error_patterns(bll_dir)
        assert patterns == []

    def test_multiple_try_catch_counted(self, tmp_path):
        """Multiple try/catch blocks in one file are all counted."""
        bll_dir = _make_bll_dir(tmp_path, {
            "BatchRunBLL.cs": '''namespace Test
{
    public class BatchRunBLL
    {
        public void Run()
        {
            try { Step1(); }
            catch (Exception ex) { }
            try { Step2(); }
            catch (Exception ex) { }
            try { Step3(); }
            catch (Exception ex) { }
        }
    }
}
''',
        })
        patterns = scan_bll_error_patterns(bll_dir)
        assert len(patterns) == 1
        assert "3 try" in patterns[0]
        assert "3 catch" in patterns[0]


# ── Test: scan_entities integration ─────────────────────────────────────────

class TestScanEntities:
    """Verify scan_entities maps .cs files to domains correctly."""

    def test_scan_entities_returns_domain_dict(self, tmp_path):
        """scan_entities returns dict mapping domain_id → class names."""
        entity_dir = _make_entity_dir(tmp_path, [
            "TestCaseEntity", "SuiteEntity", "IntentEntity",
        ])
        result = scan_entities(entity_dir)
        assert "A" in result
        assert "B" in result
        assert "E" in result
        assert "TestCaseEntity" in result["A"]
        assert "SuiteEntity" in result["B"]
        assert "IntentEntity" in result["E"]

    def test_scan_entities_skips_unmapped(self, tmp_path):
        """Entities not matching any prefix are skipped."""
        entity_dir = _make_entity_dir(tmp_path, [
            "TestCaseEntity", "AIWorkFlowEntity",
        ])
        result = scan_entities(entity_dir)
        assert "A" in result
        assert "TestCaseEntity" in result["A"]
        # AIWorkFlowEntity doesn't map to any domain
        for domain_classes in result.values():
            assert "AIWorkFlowEntity" not in domain_classes

    def test_scan_entities_empty_dir(self, tmp_path):
        """Empty entity directory → empty dict."""
        entity_dir = tmp_path / "Empty"
        entity_dir.mkdir()
        result = scan_entities(entity_dir)
        assert result == {}


# ── Test: scan_pages integration ────────────────────────────────────────────

class TestScanPages:
    """Verify scan_pages maps page directories to domains correctly."""

    def test_scan_pages_returns_domain_dict(self, tmp_path):
        """scan_pages returns dict mapping domain_id → page names."""
        pages_dir = _make_pages_dir(tmp_path, ["Library", "TestSuite", "Intent"])
        result = scan_pages(pages_dir)
        assert "A" in result
        assert "B" in result
        assert "E" in result
        assert "Library" in result["A"]
        assert "TestSuite" in result["B"]
        assert "Intent" in result["E"]

    def test_scan_pages_skips_unmapped(self, tmp_path):
        """Pages not in PAGE_NAME_TO_DOMAIN are skipped."""
        pages_dir = _make_pages_dir(tmp_path, ["Library", "Home", "Login"])
        result = scan_pages(pages_dir)
        assert "A" in result
        assert "Library" in result["A"]
        # Home and Login are not in the mapping
        for domain_pages in result.values():
            assert "Home" not in domain_pages
            assert "Login" not in domain_pages

    def test_scan_pages_skips_files(self, tmp_path):
        """Non-directory files in pages dir are skipped."""
        pages_dir = tmp_path / "pages"
        pages_dir.mkdir()
        (pages_dir / "README.md").write_text("not a page", encoding="utf-8")
        (pages_dir / "Library").mkdir()
        result = scan_pages(pages_dir)
        assert "A" in result
        assert result["A"] == ["Library"]
