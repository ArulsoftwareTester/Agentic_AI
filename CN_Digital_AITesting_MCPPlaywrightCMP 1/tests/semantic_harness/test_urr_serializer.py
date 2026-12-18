"""Unit tests for urr_serializer.py (Phase U — spec §7, §13.20.6)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from semantic_harness._30_ast_rules.rule_schemas import BusinessRule
from semantic_harness._30_ast_rules.urr_serializer import (
    URRDocument,
    URRMetadata,
    load_urr,
    merge_ast_and_doc_rules,
    save_urr,
    to_urr,
)


# ── Test fixtures ────────────────────────────────────────────────────────────

def _make_rule(id_: str, type_: str = "validation", severity: str = "major",
               source: str = "ast", condition: str = "", action: str = "",
               source_file: str = "", doc_excerpt: str = "",
               extraction_method: str = "structured") -> BusinessRule:
    return BusinessRule(
        id=id_,
        source=source,
        source_file=source_file or f"src/{id_}.tsx",
        source_line=10,
        condition=condition or f"cond_{id_}",
        action=action or f"act_{id_}",
        type=type_,
        severity=severity,
        dependencies=[],
        precondition="",
        postcondition="",
        extraction_method=extraction_method,
        doc_excerpt=doc_excerpt,
    )


# ── URRMetadata tests ───────────────────────────────────────────────────────

class TestURRMetadata:
    def test_default_values(self):
        m = URRMetadata()
        assert m.total_rules == 0
        assert m.by_type == {}
        assert m.by_severity == {}
        assert m.by_source == {}
        assert m.doc_sources_analyzed == []

    def test_round_trip(self):
        m = URRMetadata(
            total_rules=5,
            by_type={"validation": 3, "business_logic": 2},
            by_severity={"critical": 1, "major": 4},
            by_source={"ast": 3, "doc": 2},
            doc_sources_analyzed=["docs/spec.md"],
        )
        d = m.to_dict()
        m2 = URRMetadata.from_dict(d)
        assert m2 == m

    def test_from_dict_none(self):
        m = URRMetadata.from_dict(None)
        assert m.total_rules == 0


# ── to_urr builder tests ────────────────────────────────────────────────────

class TestToURR:
    def test_empty_rules(self):
        doc = to_urr([], project="testing_coworker", source="source-driven")
        assert doc.project == "testing_coworker"
        assert doc.source == "source-driven"
        assert doc.rules == []
        assert doc.metadata.total_rules == 0
        assert doc.metadata.by_type == {}
        assert doc.metadata.by_severity == {}
        assert doc.metadata.by_source == {}

    def test_metadata_counts_by_type(self):
        rules = [
            _make_rule("R1", type_="validation", severity="critical"),
            _make_rule("R2", type_="validation", severity="major"),
            _make_rule("R3", type_="business_logic", severity="major"),
        ]
        doc = to_urr(rules, project="p", source="source-driven")
        assert doc.metadata.total_rules == 3
        assert doc.metadata.by_type == {"validation": 2, "business_logic": 1}
        assert doc.metadata.by_severity == {"critical": 1, "major": 2}

    def test_metadata_by_source_counts_ast_vs_doc(self):
        # §13.20.6: by_source tracks origin of each rule
        rules = [
            _make_rule("R1", source="ast"),
            _make_rule("R2", source="ast"),
            _make_rule("R3", source="doc"),
        ]
        doc = to_urr(rules, project="p", source="ast+doc")
        assert doc.metadata.by_source == {"ast": 2, "doc": 1}

    def test_doc_sources_analyzed_propagates(self):
        rules = [_make_rule("R1", source="doc", source_file="docs/spec.md")]
        doc = to_urr(
            rules,
            project="p",
            source="ast+doc",
            doc_sources_analyzed=["docs/spec.md", "docs/architecture.md"],
        )
        assert doc.metadata.doc_sources_analyzed == ["docs/spec.md", "docs/architecture.md"]

    def test_generated_at_is_iso8601_utc(self):
        doc = to_urr([], project="p")
        # Format: 2026-07-28T10:00:00Z
        assert doc.generated_at.endswith("Z")
        assert "T" in doc.generated_at
        # Should be parseable as ISO 8601
        from datetime import datetime
        datetime.strptime(doc.generated_at, "%Y-%m-%dT%H:%M:%SZ")


# ── save_urr / load_urr round-trip tests ────────────────────────────────────

class TestSaveLoadURR:
    def test_round_trip_preserves_all_fields(self, tmp_path: Path):
        rules = [
            _make_rule("R1", type_="validation", severity="critical",
                       doc_excerpt="Important rule"),
            _make_rule("R2", type_="business_logic", severity="major"),
        ]
        original = to_urr(rules, project="testing_coworker", source="source-driven",
                          doc_sources_analyzed=["docs/a.md"])

        out_path = tmp_path / "urr.json"
        save_urr(original, out_path)

        # File exists and is valid JSON
        assert out_path.exists()
        json.loads(out_path.read_text(encoding="utf-8"))

        # Round-trip
        loaded = load_urr(out_path)
        assert loaded.project == original.project
        assert loaded.source == original.source
        assert loaded.generated_at == original.generated_at
        assert len(loaded.rules) == len(original.rules)
        assert loaded.metadata.total_rules == original.metadata.total_rules
        assert loaded.metadata.by_type == original.metadata.by_type
        assert loaded.metadata.by_severity == original.metadata.by_severity
        assert loaded.metadata.doc_sources_analyzed == original.metadata.doc_sources_analyzed

        # Rule content preserved
        assert loaded.rules[0].id == "R1"
        assert loaded.rules[0].doc_excerpt == "Important rule"
        assert loaded.rules[1].id == "R2"

    def test_save_creates_parent_dirs(self, tmp_path: Path):
        # Parent directories should be auto-created
        out_path = tmp_path / "nested" / "deep" / "urr.json"
        doc = to_urr([], project="p")
        save_urr(doc, out_path)
        assert out_path.exists()

    def test_save_uses_utf8_with_chinese(self, tmp_path: Path):
        # ensure_ascii=False — Chinese in doc_excerpt should be readable
        rules = [_make_rule("R1", doc_excerpt="这是中文文档摘录")]
        doc = to_urr(rules, project="p")
        out_path = tmp_path / "urr.json"
        save_urr(doc, out_path)
        content = out_path.read_text(encoding="utf-8")
        assert "这是中文文档摘录" in content  # not escaped as \uXXXX


# ── merge_ast_and_doc_rules tests (spec §13.20.6) ──────────────────────────

class TestMergeAstandDocRules:
    def test_disjoint_rules_all_kept(self):
        ast_rules = [_make_rule("R1", source="ast", condition="cond_a", action="act_a")]
        doc_rules = [_make_rule("R2", source="doc", condition="cond_b", action="act_b",
                                source_file="docs/spec.md")]
        merged = merge_ast_and_doc_rules(ast_rules, doc_rules)
        assert len(merged.rules) == 2
        ids = {r.id for r in merged.rules}
        assert ids == {"R1", "R2"}

    def test_duplicate_signature_ast_wins(self):
        # Same (condition, action) — AST wins, doc rule discarded
        ast_rules = [_make_rule("R1", source="ast", condition="c", action="a")]
        doc_rules = [_make_rule("R2", source="doc", condition="c", action="a")]
        merged = merge_ast_and_doc_rules(ast_rules, doc_rules)
        assert len(merged.rules) == 1
        assert merged.rules[0].source == "ast"
        assert merged.rules[0].id == "R1"

    def test_duplicate_signature_doc_excerpt_copied_to_ast(self):
        # §13.20.6: AST wins but doc_excerpt should be copied from doc rule
        ast_rules = [_make_rule("R1", source="ast", condition="c", action="a",
                                doc_excerpt="")]
        doc_rules = [_make_rule("R2", source="doc", condition="c", action="a",
                                doc_excerpt="Important per spec")]
        merged = merge_ast_and_doc_rules(ast_rules, doc_rules)
        assert len(merged.rules) == 1
        assert merged.rules[0].source == "ast"
        assert merged.rules[0].doc_excerpt == "Important per spec"

    def test_internal_ast_dedup(self):
        # Duplicate within AST source: keep first
        ast_rules = [
            _make_rule("R1", source="ast", condition="c", action="a"),
            _make_rule("R2", source="ast", condition="c", action="a"),
        ]
        doc_rules = []
        merged = merge_ast_and_doc_rules(ast_rules, doc_rules)
        assert len(merged.rules) == 1
        assert merged.rules[0].id == "R1"

    def test_internal_doc_dedup(self):
        # Duplicate within doc source: keep first non-conflicting-with-AST
        ast_rules = []
        doc_rules = [
            _make_rule("R1", source="doc", condition="c", action="a"),
            _make_rule("R2", source="doc", condition="c", action="a"),
        ]
        merged = merge_ast_and_doc_rules(ast_rules, doc_rules)
        assert len(merged.rules) == 1
        assert merged.rules[0].id == "R1"

    def test_merged_source_label(self):
        # Merged URR source should be "ast+doc"
        ast_rules = [_make_rule("R1", source="ast")]
        doc_rules = [_make_rule("R2", source="doc", source_file="docs/s.md")]
        merged = merge_ast_and_doc_rules(ast_rules, doc_rules)
        assert merged.source == "ast+doc"

    def test_merged_metadata_by_source_reflects_originals(self):
        # Even after merge, by_source counts original attribution
        ast_rules = [
            _make_rule("R1", source="ast", condition="c1", action="a1"),
            _make_rule("R2", source="ast", condition="c2", action="a2"),
        ]
        doc_rules = [_make_rule("R3", source="doc", condition="c3", action="a3",
                                source_file="docs/s.md")]
        merged = merge_ast_and_doc_rules(ast_rules, doc_rules)
        assert merged.metadata.total_rules == 3
        assert merged.metadata.by_source == {"ast": 2, "doc": 1}

    def test_merged_doc_sources_analyzed(self):
        # doc_sources_analyzed should list all doc source_files that contributed
        ast_rules = []
        doc_rules = [
            _make_rule("R1", source="doc", source_file="docs/a.md",
                       condition="c1", action="a1"),
            _make_rule("R2", source="doc", source_file="docs/b.md",
                       condition="c2", action="a2"),
            _make_rule("R3", source="doc", source_file="docs/a.md",
                       condition="c3", action="a3"),
        ]
        merged = merge_ast_and_doc_rules(ast_rules, doc_rules)
        # Deduped + sorted
        assert merged.metadata.doc_sources_analyzed == ["docs/a.md", "docs/b.md"]

    def test_empty_inputs(self):
        merged = merge_ast_and_doc_rules([], [])
        assert len(merged.rules) == 0
        assert merged.source == "ast+doc"
        assert merged.metadata.total_rules == 0

    def test_ast_only(self):
        ast_rules = [_make_rule("R1", source="ast")]
        merged = merge_ast_and_doc_rules(ast_rules, [])
        assert len(merged.rules) == 1
        assert merged.rules[0].source == "ast"
        assert merged.metadata.by_source == {"ast": 1}
        assert merged.metadata.doc_sources_analyzed == []

    def test_doc_only(self):
        doc_rules = [_make_rule("R1", source="doc", source_file="docs/s.md")]
        merged = merge_ast_and_doc_rules([], doc_rules)
        assert len(merged.rules) == 1
        assert merged.rules[0].source == "doc"
        assert merged.metadata.by_source == {"doc": 1}
        assert merged.metadata.doc_sources_analyzed == ["docs/s.md"]


# ── URRDocument direct tests ────────────────────────────────────────────────

class TestURRDocument:
    def test_to_dict_includes_all_top_level_fields(self):
        doc = URRDocument(
            project="p",
            source="source-driven",
            generated_at="2026-07-28T00:00:00Z",
            rules=[_make_rule("R1")],
            metadata=URRMetadata(total_rules=1),
        )
        d = doc.to_dict()
        assert set(d.keys()) == {"project", "source", "generated_at", "rules", "metadata"}
        assert len(d["rules"]) == 1

    def test_from_dict_round_trip(self):
        original = to_urr([_make_rule("R1")], project="p", source="source-driven")
        d = original.to_dict()
        restored = URRDocument.from_dict(d)
        assert restored.project == original.project
        assert restored.source == original.source
        assert len(restored.rules) == len(original.rules)
        assert restored.metadata.total_rules == original.metadata.total_rules
