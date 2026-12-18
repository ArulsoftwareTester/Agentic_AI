"""B4 — Single Source of Truth: RebuilderProjection schema + consumer tests.

Verifies:
1. RebuilderProjection schema has all diagnostic fields with defaults.
2. Ontology.rebuilder_projection defaults to empty (zero regression).
3. cq_to_scenario_mapper._load_ontology prefers ontology.yaml's
   rebuilder_projection.domains when non-empty (B4 unified source).
4. _load_ontology falls back to ontology_rebuilt.json when yaml has no
   domains (legacy/standalone backward compat).
"""
import json
import sys
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

_SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._05_ontology.ontology_schema import (
    Ontology,
    RebuilderProjection,
)


# ── Schema tests ────────────────────────────────────────────────────────────


class TestRebuilderProjectionSchema:
    """RebuilderProjection model field defaults + types."""

    def test_default_empty_projection(self):
        rp = RebuilderProjection()
        assert rp.fake_mappings == []
        assert rp.unmapped_routes == []
        assert rp.domain_route_coverage == {}
        assert rp.summary == {}
        assert rp.domains == []

    def test_projection_with_data(self):
        rp = RebuilderProjection(
            fake_mappings=[{"entity": "X", "reason": "page_not_found"}],
            unmapped_routes=["/orphan"],
            domain_route_coverage={"Library": ["Library"]},
            summary={"total_routes": 35},
            domains=[{"name": "Library", "valid": True}],
        )
        assert len(rp.fake_mappings) == 1
        assert rp.unmapped_routes == ["/orphan"]
        assert rp.domain_route_coverage == {"Library": ["Library"]}
        assert rp.summary["total_routes"] == 35
        assert len(rp.domains) == 1


class TestOntologyRebuilderProjection:
    """Ontology BaseModel has rebuilder_projection field with default."""

    def test_ontology_has_rebuilder_projection_default(self):
        ont = Ontology(project="test")
        assert hasattr(ont, "rebuilder_projection")
        assert isinstance(ont.rebuilder_projection, RebuilderProjection)
        # Default is empty — zero regression for existing yaml files.
        assert ont.rebuilder_projection.domains == []

    def test_ontology_rebuilder_projection_assignable(self):
        ont = Ontology(project="test")
        ont.rebuilder_projection = RebuilderProjection(
            fake_mappings=[{"e": "X"}], domains=[{"name": "D"}]
        )
        assert len(ont.rebuilder_projection.fake_mappings) == 1
        assert len(ont.rebuilder_projection.domains) == 1


# ── Consumer (cq_to_scenario_mapper) tests ─────────────────────────────────


class TestCqMapperReadsUnifiedSource:
    """_load_ontology prefers ontology.yaml rebuilder_projection over JSON."""

    def setup_method(self):
        """Reset the module-level cache before each test."""
        from semantic_harness._50_scenarios import cq_to_scenario_mapper
        cq_to_scenario_mapper._ONTOLOGY_CACHE = None

    def test_prefers_yaml_projection_when_domains_present(self):
        """When ontology.yaml has rebuilder_projection.domains, use it."""
        from semantic_harness._50_scenarios import cq_to_scenario_mapper

        mock_ont = MagicMock()
        mock_ont.rebuilder_projection.domains = [{"name": "Library", "valid": True}]
        mock_ont.rebuilder_projection.fake_mappings = [{"entity": "X"}]
        mock_ont.rebuilder_projection.unmapped_routes = ["/orphan"]
        mock_ont.rebuilder_projection.summary = {"total_routes": 10}
        mock_ont.rebuilder_projection.domain_route_coverage = {}

        with patch(
            "semantic_harness._05_ontology.ontology_manager.load_ontology",
            return_value=mock_ont,
        ):
            result = cq_to_scenario_mapper._load_ontology("test_project")

        assert len(result["domains"]) == 1
        assert result["domains"][0]["name"] == "Library"
        assert len(result["fake_mappings"]) == 1
        assert result["unmapped_routes"] == ["/orphan"]

    def test_falls_back_to_json_when_yaml_domains_empty(self):
        """When ontology.yaml has no domains, fall back to JSON."""
        from semantic_harness._50_scenarios import cq_to_scenario_mapper

        mock_ont = MagicMock()
        mock_ont.rebuilder_projection.domains = []  # Empty → fall back

        # Also patch _harness_dir to point at a temp dir with a fake JSON.
        fake_json_data = {"domains": [{"name": "FromJSON"}]}

        with patch(
            "semantic_harness._05_ontology.ontology_manager.load_ontology",
            return_value=mock_ont,
        ), patch.object(
            cq_to_scenario_mapper, "_harness_dir"
        ) as mock_dir:
            # Create a temp JSON file for fallback.
            import tempfile
            tmp = Path(tempfile.mkdtemp())
            (tmp / "ontology_rebuilt.json").write_text(
                json.dumps(fake_json_data), encoding="utf-8"
            )
            mock_dir.return_value = tmp

            result = cq_to_scenario_mapper._load_ontology("test_project")

        assert len(result["domains"]) == 1
        assert result["domains"][0]["name"] == "FromJSON"

    def test_falls_back_to_json_when_yaml_load_fails(self):
        """When load_ontology raises, fall back to JSON gracefully."""
        from semantic_harness._50_scenarios import cq_to_scenario_mapper

        with patch(
            "semantic_harness._05_ontology.ontology_manager.load_ontology",
            side_effect=Exception("boom"),
        ), patch.object(
            cq_to_scenario_mapper, "_harness_dir"
        ) as mock_dir:
            fake_json_data = {"domains": [{"name": "Fallback"}]}
            import tempfile
            tmp = Path(tempfile.mkdtemp())
            (tmp / "ontology_rebuilt.json").write_text(
                json.dumps(fake_json_data), encoding="utf-8"
            )
            mock_dir.return_value = tmp

            result = cq_to_scenario_mapper._load_ontology("test_project")

        assert result["domains"][0]["name"] == "Fallback"
