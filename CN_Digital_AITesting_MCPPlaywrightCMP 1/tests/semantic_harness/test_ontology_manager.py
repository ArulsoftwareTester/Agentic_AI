"""Tests for ontology_manager manual-flow preservation (P71 backfill).

Covers `_detect_manual_flow_ids` (raw-YAML `# manual` scanning) and the
manual-wins rule of `_merge_cross_object_flows_with_manual`.

Regression context (2026-09-11): the section-capture regex previously required
every entry line to start with whitespace, but dealforce.ontology.yaml uses
zero-indent list entries ("- id: ..."). The capture came back EMPTY, so manual
markers were never detected on such files and re-analysis would have wiped
human-confirmed fills.
"""
from __future__ import annotations

from semantic_harness._05_ontology.ontology_manager import (
    _detect_manual_flow_ids,
    _merge_cross_object_flows_with_manual,
)
from semantic_harness._05_ontology.ontology_schema import CrossObjectFlow


ZERO_INDENT_YAML = """\
project: dealforce
cross_object_flows:

- id: alpha_to_beta
  parent_entity: Alpha
  child_entity: Beta
  parent_page: ''
  child_page: ''
- id: gamma_to_delta  # manual (human-confirmed page fill)
  parent_entity: Gamma
  child_entity: Delta
  parent_page: GammaPage
  child_page: DeltaPage

navigation: []
"""


INDENTED_YAML = """\
project: other
cross_object_flows:
  - id: alpha_to_beta
    parent_entity: Alpha
    child_entity: Beta
    # manual (human-confirmed)
    parent_page: AlphaPage
    child_page: BetaPage
  - id: gamma_to_delta
    parent_entity: Gamma
    child_entity: Delta
navigation: []
"""


class TestDetectManualFlowIds:
    def test_zero_indent_entry_with_id_line_comment(self):
        # dealforce-style zero-indent entries; marker on the id line itself.
        assert _detect_manual_flow_ids(ZERO_INDENT_YAML) == {"gamma_to_delta"}

    def test_indented_entry_with_in_block_comment(self):
        # classic indented style; marker on a field line inside the block.
        assert _detect_manual_flow_ids(INDENTED_YAML) == {"alpha_to_beta"}

    def test_no_manual_markers_yields_empty_set(self):
        raw = ZERO_INDENT_YAML.replace(
            "  # manual (human-confirmed page fill)", ""
        )
        assert _detect_manual_flow_ids(raw) == set()

    def test_section_capture_includes_zero_indent_entries(self):
        # Regression: the old regex `(?:\s.*\n)*` captured zero lines on
        # zero-indent files, silently disabling manual detection.
        import re

        m = re.search(
            r"^cross_object_flows\s*:\s*\n((?:[ \t]+.*\n|-\s.*\n|\n)*)",
            ZERO_INDENT_YAML,
            re.MULTILINE,
        )
        assert m is not None
        assert "- id: gamma_to_delta" in m.group(1)


def _flow(fid: str, parent_page: str = "") -> CrossObjectFlow:
    return CrossObjectFlow(
        id=fid,
        parent_entity=fid.split("_to_")[0],
        child_entity=fid.split("_to_")[1],
        detection_source="foreign_key",
        parent_page=parent_page,
        child_page="",
    )


class TestMergeManualWins:
    def test_manual_entry_preserved_over_auto_detection(self):
        manual = _flow("gamma_to_delta", parent_page="GammaPage")
        auto = _flow("gamma_to_delta")  # re-detection has empty pages
        merged = _merge_cross_object_flows_with_manual(
            existing_flows=[manual], new_flows=[auto], manual_flow_ids={"gamma_to_delta"}
        )
        assert [f.parent_page for f in merged] == ["GammaPage"]

    def test_unmarked_entry_replaced_by_new_detection(self):
        existing = _flow("gamma_to_delta", parent_page="StalePage")
        auto = _flow("gamma_to_delta")
        merged = _merge_cross_object_flows_with_manual(
            existing_flows=[existing], new_flows=[auto], manual_flow_ids=set()
        )
        assert [f.parent_page for f in merged] == [""]

    def test_manual_only_entry_survives_when_not_re_detected(self):
        manual = _flow("gamma_to_delta", parent_page="GammaPage")
        merged = _merge_cross_object_flows_with_manual(
            existing_flows=[manual], new_flows=[], manual_flow_ids={"gamma_to_delta"}
        )
        assert [f.id for f in merged] == ["gamma_to_delta"]
