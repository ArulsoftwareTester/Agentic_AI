"""Unit tests for business_flow_ontology.py — Phase 4 Task 20.

Covers the 8 required test cases:
  1. test_generate_ontology_from_raw        — mock raw JSON, verify YAML structure
  2. test_13_domains_in_output              — all A-M domains present
  3. test_total_case_estimate_calculated    — sum of all domain estimates
  4. test_validation_flags_missing_entities — domain with 0 entities flagged
  5. test_validation_flags_missing_pages    — domain with 0 pages flagged
  6. test_business_flows_yaml_written       — verify YAML file output
  7. test_missing_raw_json_handled          — graceful error handling
  8. test_total_below_1500_logs_warning     — doesn't fail but warns
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from semantic_harness._05_ontology.business_flow_ontology import (
    BusinessFlowOntology,
    MIN_TOTAL_CASE_ESTIMATE,
    _generate_ontology_from_raw,
    _generate_ontology_with_paths,
    business_flows_yaml_path,
    generate_business_flow_ontology,
)


# ── Fixtures: synthetic raw JSON payloads ──────────────────────────────────

def _make_domain(
    domain_id: str,
    domain_name: str,
    *,
    entities=None,
    pages=None,
    sub_domains=None,
    case_count_estimate: int = 100,
) -> dict:
    """Build a single domain dict matching business_flows_raw.json schema."""
    return {
        "domain_id": domain_id,
        "domain_name": domain_name,
        "sub_domains": sub_domains if sub_domains is not None else ["crud", "lifecycle"],
        "entities": entities if entities is not None else ["TestCaseEntity"],
        "pages": pages if pages is not None else ["Library"],
        "case_count_estimate": case_count_estimate,
    }


def _full_13_domain_raw() -> dict:
    """Build a raw payload with all 13 domains (A-M), each with entities+pages.

    Each domain has case_count_estimate such that the total >= 1500.
    """
    domains = [
        _make_domain("A", "TestCase Lifecycle", case_count_estimate=200),
        _make_domain("B", "TestSuite Composition", case_count_estimate=150),
        _make_domain("C", "RunPass Execution", case_count_estimate=150),
        _make_domain("D", "Terminology", case_count_estimate=100),
        _make_domain("E", "Intent", case_count_estimate=100),
        _make_domain("F", "Variable", case_count_estimate=100),
        _make_domain("G", "Dependency", case_count_estimate=100),
        _make_domain("H", "Environment", case_count_estimate=150),
        _make_domain("I", "Prd", case_count_estimate=80),
        _make_domain("J", "BreakingChange", case_count_estimate=120),
        _make_domain("K", "CapabilityInsights", case_count_estimate=100),
        _make_domain("L", "End-to-End", case_count_estimate=100),
        _make_domain("M", "Exception", case_count_estimate=150),
    ]
    return {
        "business_flows": domains,
        "cross_module_workflows": ["TestCaseBLL -> SuiteBLL"],
        "error_patterns": ["TestCaseBLL: 1 try, 1 catch"],
    }


@pytest.fixture
def full_raw_data():
    """Synthetic raw payload covering all 13 domains with total >= 1500."""
    return _full_13_domain_raw()


# ── Test 1: generate ontology from raw ──────────────────────────────────────

class TestGenerateOntologyFromRaw:
    """Verify the ontology is structured from raw JSON correctly."""

    def test_generate_ontology_from_raw(self, full_raw_data, tmp_path):
        ontology = _generate_ontology_from_raw(
            full_raw_data, config_dir=str(tmp_path)
        )

        # BusinessFlowOntology dataclass fields populated
        assert isinstance(ontology, BusinessFlowOntology)
        assert len(ontology.domains) == 13
        assert ontology.total_case_estimate > 0
        assert ontology.validation  # non-empty

        # Each domain has the typed schema fields
        for d in ontology.domains:
            assert "domain_id" in d
            assert "domain_name" in d
            assert "sub_domains" in d
            assert "entities" in d
            assert "pages" in d
            assert "case_count_estimate" in d
            assert isinstance(d["sub_domains"], list)
            assert isinstance(d["entities"], list)
            assert isinstance(d["pages"], list)
            assert isinstance(d["case_count_estimate"], int)

    def test_case_count_estimate_coerced_to_int(self, tmp_path):
        """case_count_estimate as string in raw JSON is coerced to int."""
        raw = {
            "business_flows": [
                _make_domain("A", "TestCase Lifecycle", case_count_estimate=200),
                {"domain_id": "B", "domain_name": "Suite", "sub_domains": [],
                 "entities": ["SuiteEntity"], "pages": ["TestSuite"],
                 "case_count_estimate": "42"},  # string
            ]
        }
        ontology = _generate_ontology_from_raw(raw, config_dir=str(tmp_path))
        by_id = {d["domain_id"]: d for d in ontology.domains}
        assert by_id["B"]["case_count_estimate"] == 42
        assert isinstance(by_id["B"]["case_count_estimate"], int)
        assert ontology.total_case_estimate == 242

    def test_cross_module_fields_ignored(self, full_raw_data, tmp_path):
        """cross_module_workflows + error_patterns are not in the YAML output."""
        ontology = _generate_ontology_from_raw(
            full_raw_data, config_dir=str(tmp_path)
        )
        yaml_dict = ontology.to_yaml_dict()
        assert "cross_module_workflows" not in yaml_dict
        assert "error_patterns" not in yaml_dict
        assert set(yaml_dict.keys()) == {
            "business_flows", "total_case_estimate", "validation"
        }


# ── Test 2: 13 domains in output ────────────────────────────────────────────

class TestThirteenDomainsInOutput:
    """All A-M domains present in the output."""

    def test_13_domains_in_output(self, full_raw_data, tmp_path):
        ontology = _generate_ontology_from_raw(
            full_raw_data, config_dir=str(tmp_path)
        )
        domain_ids = {d["domain_id"] for d in ontology.domains}
        expected = {"A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M"}
        assert domain_ids == expected, f"Missing domains: {expected - domain_ids}"

    def test_domain_count_in_validation(self, full_raw_data, tmp_path):
        ontology = _generate_ontology_from_raw(
            full_raw_data, config_dir=str(tmp_path)
        )
        assert ontology.validation["domain_count"] == 13


# ── Test 3: total case estimate calculated ──────────────────────────────────

class TestTotalCaseEstimateCalculated:
    """total_case_estimate is the sum of all domain estimates."""

    def test_total_case_estimate_calculated(self, full_raw_data, tmp_path):
        ontology = _generate_ontology_from_raw(
            full_raw_data, config_dir=str(tmp_path)
        )
        expected_total = sum(
            d["case_count_estimate"] for d in full_raw_data["business_flows"]
        )
        assert ontology.total_case_estimate == expected_total

    def test_total_meets_min_threshold(self, full_raw_data, tmp_path):
        """With the full fixture, total >= 1500 -> meets_min_total=True."""
        ontology = _generate_ontology_from_raw(
            full_raw_data, config_dir=str(tmp_path)
        )
        assert ontology.total_case_estimate >= MIN_TOTAL_CASE_ESTIMATE
        assert ontology.validation["meets_min_total"] is True


# ── Test 4: validation flags missing entities ───────────────────────────────

class TestValidationFlagsMissingEntities:
    """Domain with 0 entities is flagged in validation."""

    def test_validation_flags_missing_entities(self, tmp_path):
        raw = {
            "business_flows": [
                _make_domain("A", "TestCase Lifecycle",
                             entities=["TestCaseEntity"], pages=["Library"]),
                _make_domain("B", "TestSuite Composition",
                             entities=[], pages=["TestSuite"]),  # missing entities
                _make_domain("I", "Prd",
                             entities=[], pages=["Prd"]),  # missing entities
            ]
        }
        ontology = _generate_ontology_from_raw(raw, config_dir=str(tmp_path))

        assert ontology.validation["all_domains_have_entities"] is False
        assert "B" in ontology.validation["domains_missing_entities"]
        assert "I" in ontology.validation["domains_missing_entities"]
        assert "A" not in ontology.validation["domains_missing_entities"]

    def test_all_domains_have_entities_when_populated(self, full_raw_data, tmp_path):
        ontology = _generate_ontology_from_raw(
            full_raw_data, config_dir=str(tmp_path)
        )
        assert ontology.validation["all_domains_have_entities"] is True
        assert ontology.validation["domains_missing_entities"] == []


# ── Test 5: validation flags missing pages ──────────────────────────────────

class TestValidationFlagsMissingPages:
    """Domain with 0 pages is flagged in validation."""

    def test_validation_flags_missing_pages(self, tmp_path):
        raw = {
            "business_flows": [
                _make_domain("A", "TestCase Lifecycle",
                             entities=["TestCaseEntity"], pages=["Library"]),
                _make_domain("F", "Variable",
                             entities=["TestCaseVariableEntity"], pages=[]),  # missing pages
                _make_domain("G", "Dependency",
                             entities=["TestCaseDependencyEdge"], pages=[]),  # missing pages
            ]
        }
        ontology = _generate_ontology_from_raw(raw, config_dir=str(tmp_path))

        assert ontology.validation["all_domains_have_pages"] is False
        assert "F" in ontology.validation["domains_missing_pages"]
        assert "G" in ontology.validation["domains_missing_pages"]
        assert "A" not in ontology.validation["domains_missing_pages"]

    def test_all_domains_have_pages_when_populated(self, full_raw_data, tmp_path):
        ontology = _generate_ontology_from_raw(
            full_raw_data, config_dir=str(tmp_path)
        )
        assert ontology.validation["all_domains_have_pages"] is True
        assert ontology.validation["domains_missing_pages"] == []


# ── Test 6: business_flows.yaml written ─────────────────────────────────────

class TestBusinessFlowsYamlWritten:
    """Verify business_flows.yaml is written to config_dir."""

    def test_business_flows_yaml_written(self, full_raw_data, tmp_path):
        ontology = _generate_ontology_from_raw(
            full_raw_data, config_dir=str(tmp_path)
        )

        yaml_path = tmp_path / "business_flows.yaml"
        assert yaml_path.exists(), "business_flows.yaml was not written"

        # Parse and verify YAML structure
        loaded = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
        assert "business_flows" in loaded
        assert "total_case_estimate" in loaded
        assert "validation" in loaded
        assert len(loaded["business_flows"]) == 13
        assert loaded["total_case_estimate"] == ontology.total_case_estimate

    def test_yaml_path_resolution(self, tmp_path):
        """business_flows_yaml_path resolves under config_dir."""
        path = business_flows_yaml_path(config_dir=str(tmp_path))
        assert path == tmp_path / "business_flows.yaml"
        assert path.name == "business_flows.yaml"

    def test_yaml_consistent_with_ontology(self, full_raw_data, tmp_path):
        """YAML file content matches ontology.to_yaml_dict()."""
        ontology = _generate_ontology_from_raw(
            full_raw_data, config_dir=str(tmp_path)
        )
        yaml_path = tmp_path / "business_flows.yaml"
        loaded = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
        assert loaded == ontology.to_yaml_dict()

    def test_yaml_creates_parent_dir(self, tmp_path):
        """config_dir that doesn't exist yet is created."""
        nested = tmp_path / "nested" / "config"
        raw = {"business_flows": [_make_domain("A", "TestCase Lifecycle")]}
        _generate_ontology_from_raw(raw, config_dir=str(nested))
        assert (nested / "business_flows.yaml").exists()


# ── Test 7: missing raw JSON handled ────────────────────────────────────────

class TestMissingRawJsonHandled:
    """Graceful handling of missing business_flows_raw.json."""

    def test_missing_raw_json_handled(self, tmp_path):
        """Missing raw JSON file -> empty ontology, no exception."""
        missing_path = tmp_path / "does_not_exist.json"
        ontology = _generate_ontology_with_paths(
            missing_path, config_dir=str(tmp_path)
        )

        assert isinstance(ontology, BusinessFlowOntology)
        assert ontology.domains == []
        assert ontology.total_case_estimate == 0
        assert ontology.validation["domain_count"] == 0
        assert ontology.validation["meets_min_total"] is False
        assert "error" in ontology.validation

    def test_malformed_raw_json_handled(self, tmp_path):
        """Malformed JSON -> empty ontology, no exception."""
        bad_json_path = tmp_path / "business_flows_raw.json"
        bad_json_path.write_text("{ not valid json", encoding="utf-8")
        ontology = _generate_ontology_with_paths(
            bad_json_path, config_dir=str(tmp_path)
        )

        assert ontology.domains == []
        assert ontology.total_case_estimate == 0
        assert "error" in ontology.validation

    def test_missing_raw_json_does_not_write_yaml(self, tmp_path):
        """When raw JSON is missing, no YAML is written (nothing to write)."""
        missing_path = tmp_path / "does_not_exist.json"
        _generate_ontology_with_paths(missing_path, config_dir=str(tmp_path))
        assert not (tmp_path / "business_flows.yaml").exists()


# ── Test 8: total below 1500 logs warning ───────────────────────────────────

class TestTotalBelow1500LogsWarning:
    """total_case_estimate < 1500 logs WARNING but does not fail."""

    def test_total_below_1500_logs_warning(self, tmp_path, caplog):
        """Below-threshold total logs a WARNING and sets meets_min_total=False."""
        # 2 domains with low estimates -> total = 20 (< 1500)
        raw = {
            "business_flows": [
                _make_domain("A", "TestCase Lifecycle", case_count_estimate=10),
                _make_domain("B", "TestSuite Composition", case_count_estimate=10),
            ]
        }
        with caplog.at_level(
            logging.WARNING,
            logger="semantic_harness._05_ontology.business_flow_ontology",
        ):
            ontology = _generate_ontology_from_raw(raw, config_dir=str(tmp_path))

        # Does NOT raise — ontology is still returned
        assert isinstance(ontology, BusinessFlowOntology)
        assert ontology.total_case_estimate == 20
        assert ontology.validation["meets_min_total"] is False

        # WARNING was logged mentioning the threshold
        warning_messages = [
            r.message for r in caplog.records if r.levelname == "WARNING"
        ]
        assert any(
            "below the minimum threshold" in m and str(MIN_TOTAL_CASE_ESTIMATE) in m
            for m in warning_messages
        ), f"Expected threshold WARNING, got: {warning_messages}"

    def test_total_below_1500_yaml_still_written(self, tmp_path):
        """YAML is still written even when total is below threshold."""
        raw = {
            "business_flows": [
                _make_domain("A", "TestCase Lifecycle", case_count_estimate=10),
            ]
        }
        ontology = _generate_ontology_from_raw(raw, config_dir=str(tmp_path))
        yaml_path = tmp_path / "business_flows.yaml"
        assert yaml_path.exists()
        loaded = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
        assert loaded["total_case_estimate"] == 10
        assert loaded["validation"]["meets_min_total"] is False

    def test_total_exactly_1500_meets_min(self, tmp_path):
        """total == 1500 is the boundary -> meets_min_total=True (no warning)."""
        raw = {
            "business_flows": [
                _make_domain("A", "TestCase Lifecycle", case_count_estimate=1500),
            ]
        }
        ontology = _generate_ontology_from_raw(raw, config_dir=str(tmp_path))
        assert ontology.total_case_estimate == 1500
        assert ontology.validation["meets_min_total"] is True

    def test_missing_entities_also_logs_warning(self, tmp_path, caplog):
        """Domain missing entities logs a per-domain WARNING (SubTask 20.4)."""
        raw = {
            "business_flows": [
                _make_domain("A", "TestCase Lifecycle",
                             entities=[], pages=["Library"]),  # missing entities
            ]
        }
        with caplog.at_level(
            logging.WARNING,
            logger="semantic_harness._05_ontology.business_flow_ontology",
        ):
            _generate_ontology_from_raw(raw, config_dir=str(tmp_path))
        warning_messages = [
            r.message for r in caplog.records if r.levelname == "WARNING"
        ]
        assert any("0 entities" in m for m in warning_messages), \
            f"Expected '0 entities' WARNING, got: {warning_messages}"


# ── Integration: generate_business_flow_ontology via ProjectConfig ──────────

class TestGenerateBusinessFlowOntologyIntegration:
    """End-to-end test of generate_business_flow_ontology with ProjectConfig.

    Writes a synthetic business_flows_raw.json into a temp output_dir, patches
    ProjectConfig.load to return a config pointing at it, and verifies the
    public entry point writes business_flows.yaml to config_dir.
    """

    def test_generate_business_flow_ontology_end_to_end(
        self, full_raw_data, tmp_path, monkeypatch
    ):
        """Public entry reads raw JSON from output_dir, writes YAML to config_dir."""
        # Arrange: write synthetic raw JSON to a fake output_dir
        output_dir = tmp_path / "harness"
        output_dir.mkdir()
        raw_json_path = output_dir / "business_flows_raw.json"
        raw_json_path.write_text(
            json.dumps(full_raw_data, indent=2), encoding="utf-8"
        )

        config_dir = tmp_path / "config" / "scan_profiles"

        # Patch ProjectConfig.load to return a config with our output_dir.
        # SimpleNamespace avoids the class-body scoping trap where a class
        # attribute assignment cannot reference an enclosing function local.
        fake_config = SimpleNamespace(output_dir=output_dir)

        def _fake_load(project_name, base_dir=None):
            return fake_config

        monkeypatch.setattr(
            "semantic_harness._00_config.project_config.ProjectConfig.load",
            _fake_load,
        )

        # Act
        ontology = generate_business_flow_ontology(
            "testing_coworker", config_dir=str(config_dir)
        )

        # Assert
        assert len(ontology.domains) == 13
        assert (config_dir / "business_flows.yaml").exists()

    def test_generate_business_flow_ontology_missing_raw(
        self, tmp_path, monkeypatch
    ):
        """Public entry returns empty ontology when raw JSON is missing."""
        output_dir = tmp_path / "harness"  # empty — no raw JSON
        output_dir.mkdir()
        config_dir = tmp_path / "config"

        fake_config = SimpleNamespace(output_dir=output_dir)

        def _fake_load(project_name, base_dir=None):
            return fake_config

        monkeypatch.setattr(
            "semantic_harness._00_config.project_config.ProjectConfig.load",
            _fake_load,
        )

        ontology = generate_business_flow_ontology(
            "testing_coworker", config_dir=str(config_dir)
        )
        assert ontology.domains == []
        assert ontology.validation["domain_count"] == 0
        assert "error" in ontology.validation
