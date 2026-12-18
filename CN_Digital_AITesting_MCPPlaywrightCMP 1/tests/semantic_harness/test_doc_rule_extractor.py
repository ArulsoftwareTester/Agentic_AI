"""Unit tests for Phase Doc (documentation rule extraction).

Covers spec §13.20.4 (discovery), §13.20.3 (3-stage algorithm),
§13.20.3a (sampling), §13.20.6 (merge with AST).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import List

import pytest

from semantic_harness._20_doc_probe.doc_discovery import (
    DocDiscoveryResult,
    find_requirement_docs,
)
from semantic_harness._20_doc_probe.doc_parser import (
    parse_headings,
    parse_markdown,
    parse_tables,
    parse_list_blocks,
    parse_code_blocks,
)
from semantic_harness._20_doc_probe.doc_rule_extractor import (
    ReExtractionRequired,
    SamplingReport,
    _compute_sampling_report,
    extract_doc_rules,
    extract_tables_as_rules,
    extract_lists_as_rules,
    extract_code_blocks_as_rules,
    llm_extract_rules_from_paragraphs,
    verify_llm_rules_by_sampling,
    _RuleCounter,
)
from semantic_harness._30_ast_rules.rule_schemas import BusinessRule, RuleType, RuleSeverity
from semantic_harness._30_ast_rules.urr_serializer import (
    merge_ast_and_doc_rules,
    to_urr,
    save_urr,
    load_urr,
)


# ── Fixtures ────────────────────────────────────────────────────────────────

@pytest.fixture
def sample_project(tmp_path: Path) -> Path:
    """Create a sample project tree with various .md files."""
    # docs/ folder — included
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "architecture.md").write_text(
        "# Architecture\n\n## Overview\nThis is the system architecture.\n\n"
        "## Rules\n"
        "| Condition | Action |\n"
        "|-----------|--------|\n"
        "| if user is admin | show admin panel |\n"
        "| if user is guest | show login page |\n"
        "\n## Validation Rules\n"
        "1. Email MUST contain @\n"
        "2. Password SHALL be at least 8 characters\n"
        "3. Username must not be empty\n",
        encoding="utf-8",
    )

    # Filename keyword match — included
    (tmp_path / "business-rules.md").write_text(
        "# Business Rules\n\n"
        "When user submits form, validate all fields.\n"
        "If validation fails, display error message.\n",
        encoding="utf-8",
    )

    # README-only — excluded
    (tmp_path / "README.md").write_text(
        "# My Project\n\nA short description.\n",
        encoding="utf-8",
    )

    # CHANGELOG — excluded
    (tmp_path / "CHANGELOG.md").write_text(
        "# Changelog\n\n## v1.0.0\n- Initial release\n",
        encoding="utf-8",
    )

    # node_modules — excluded
    nm = tmp_path / "node_modules" / "lib"
    nm.mkdir(parents=True)
    (nm / "internal.md").write_text("# Internal\n\nstuff\n" * 60, encoding="utf-8")

    # Long file with normative keywords — included
    (tmp_path / "workflow.md").write_text(
        "# Workflow\n\n" +
        "Step description here.\n" * 50 +
        "\nWhen the user clicks submit, the form MUST be validated.\n",
        encoding="utf-8",
    )

    # Auto-generated — excluded
    (tmp_path / "auto-generated.md").write_text(
        "<!-- This file was auto-generated. Do not edit. -->\n"
        "# API Reference\n\n" + "line\n" * 60,
        encoding="utf-8",
    )

    return tmp_path


# ── Dc1: doc_discovery.py tests ─────────────────────────────────────────────

class TestDocDiscovery:
    def test_finds_docs_folder_md(self, sample_project: Path):
        result = find_requirement_docs(sample_project)
        paths = result.included_paths()
        assert any("docs" in p.replace("\\", "/").lower() for p in paths), \
            "docs/ folder .md file should be included"

    def test_filename_keyword_match(self, sample_project: Path):
        result = find_requirement_docs(sample_project)
        paths = result.included_paths()
        assert any("business-rules.md" in p for p in paths), \
            "Filename with 'business' keyword should be included"

    def test_excludes_readme_only(self, sample_project: Path):
        result = find_requirement_docs(sample_project)
        excluded = [e for e in result.entries if "README.md" in e.path]
        assert excluded, "README.md should be in entries"
        assert not excluded[0].included, "README.md should be excluded"

    def test_excludes_changelog(self, sample_project: Path):
        result = find_requirement_docs(sample_project)
        # CHANGELOG.md is in _EXCLUDED_FILENAMES — skipped entirely
        # (does not appear in entries at all)
        changelog_entries = [e for e in result.entries if "CHANGELOG.md" in e.path]
        assert len(changelog_entries) == 0, \
            "CHANGELOG.md should be skipped entirely (in _EXCLUDED_FILENAMES)"

    def test_excludes_node_modules(self, sample_project: Path):
        result = find_requirement_docs(sample_project)
        # Match path separator to avoid false positive from test dir names
        # (e.g. pytest's "test_excludes_node_modules0" folder)
        nm_entries = [
            e for e in result.entries
            if "\\node_modules\\" in e.path or "/node_modules/" in e.path
        ]
        assert not nm_entries, "node_modules/ files should not appear at all"

    def test_excludes_auto_generated(self, sample_project: Path):
        result = find_requirement_docs(sample_project)
        auto_entries = [e for e in result.entries if "auto-generated.md" in e.path]
        assert auto_entries, "auto-generated.md should be in entries"
        assert not auto_entries[0].included, "auto-generated should be excluded"

    def test_includes_long_with_keywords(self, sample_project: Path):
        result = find_requirement_docs(sample_project)
        paths = result.included_paths()
        # workflow.md matches by content keyword (must/shall/if/when/validate)
        assert any("workflow.md" in p for p in paths), \
            "Long file with normative keywords should be included"

    def test_save_index_json(self, sample_project: Path, tmp_path: Path):
        result = find_requirement_docs(sample_project)
        out = tmp_path / "index.json"
        result.save(out)
        data = json.loads(out.read_text(encoding="utf-8"))
        assert data["project_src_path"] == str(sample_project)
        assert data["total_scanned"] > 0
        assert data["total_included"] > 0
        assert data["total_excluded"] > 0

    def test_nonexistent_path(self, tmp_path: Path):
        result = find_requirement_docs(tmp_path / "does_not_exist")
        assert result.total_scanned == 0
        assert result.total_included == 0


# ── Dc2: doc_parser.py tests ─────────────────────────────────────────────────

class TestDocParser:
    def test_parse_headings(self):
        text = "# Title\n\n## Section 1\n\ntext\n\n### Subsection\n\nmore\n"
        headings = parse_headings(text)
        assert len(headings) == 3
        assert headings[0].level == 1 and headings[0].text == "Title"
        assert headings[1].level == 2 and headings[1].text == "Section 1"
        assert headings[2].level == 3 and headings[2].text == "Subsection"

    def test_parse_tables(self):
        text = (
            "| Condition | Action |\n"
            "|-----------|--------|\n"
            "| if x      | do y   |\n"
            "| if z      | do w   |\n"
        )
        tables = parse_tables(text)
        assert len(tables) == 1
        assert tables[0].headers == ["Condition", "Action"]
        assert len(tables[0].rows) == 2
        assert tables[0].rows[0] == ["if x", "do y"]

    def test_parse_list_blocks_numbered(self):
        text = (
            "Rules:\n\n"
            "1. First rule must be enforced\n"
            "2. Second rule shall validate input\n"
            "3. Third rule\n"
        )
        blocks = parse_list_blocks(text)
        assert len(blocks) == 1
        assert blocks[0].ordered is True
        assert len(blocks[0].items) == 3
        assert "First rule" in blocks[0].items[0].text

    def test_parse_list_blocks_bulleted(self):
        text = (
            "Bullets:\n\n"
            "- Item one\n"
            "- Item two\n"
            "* Item three\n"
        )
        blocks = parse_list_blocks(text)
        assert len(blocks) >= 1
        # Bullets may be one block or multiple depending on marker change
        total_items = sum(len(b.items) for b in blocks)
        assert total_items == 3

    def test_parse_code_blocks(self):
        text = (
            "Example:\n\n"
            "```python\n"
            "if x > 0:\n"
            "    print('positive')\n"
            "```\n"
        )
        blocks = parse_code_blocks(text)
        assert len(blocks) == 1
        assert blocks[0].lang == "python"
        assert "if x > 0" in blocks[0].content

    def test_parse_code_blocks_no_lang(self):
        text = "```\ncode here\n```\n"
        blocks = parse_code_blocks(text)
        assert len(blocks) == 1
        assert blocks[0].lang == ""

    def test_parse_markdown_full(self):
        text = (
            "# Title\n\n"
            "## Table Section\n\n"
            "| col1 | col2 |\n"
            "|------|------|\n"
            "| a    | b    |\n"
            "\n## List Section\n\n"
            "1. First item\n"
            "2. Second item\n"
            "\n## Code Section\n\n"
            "```js\nif (x) { y(); }\n```\n"
        )
        parsed = parse_markdown(text)
        assert len(parsed.headings) == 4
        assert len(parsed.tables) == 1
        assert len(parsed.list_blocks) == 1
        assert len(parsed.code_blocks) == 1


# ── Dc3: doc_rule_extractor.py tests ─────────────────────────────────────────

class TestTableRuleExtraction:
    def test_table_with_rule_headers(self):
        text = (
            "## Rules\n\n"
            "| Condition | Action |\n"
            "|-----------|--------|\n"
            "| if user is admin | show admin panel |\n"
            "| if user is guest | redirect to login |\n"
        )
        parsed = parse_markdown(text)
        counter = _RuleCounter()
        rules = extract_tables_as_rules(
            parsed.tables, "test.md", parsed.headings, counter
        )
        assert len(rules) == 2
        assert rules[0].condition == "if user is admin"
        assert rules[0].action == "show admin panel"
        assert rules[0].source == "doc"
        assert rules[0].source_section == "Rules"
        assert rules[0].extraction_method == "structured"
        # Type classification: API_GUARD (admin keyword)
        assert rules[0].type in {
            RuleType.API_GUARD.value, RuleType.STATE_TRANSITION.value
        }

    def test_table_without_rule_keywords_skipped(self):
        text = (
            "## Data\n\n"
            "| Name | Age |\n"
            "|------|-----|\n"
            "| Alice | 30 |\n"
        )
        parsed = parse_markdown(text)
        counter = _RuleCounter()
        rules = extract_tables_as_rules(
            parsed.tables, "test.md", parsed.headings, counter
        )
        assert len(rules) == 0, "Non-rule tables should be skipped"


class TestListRuleExtraction:
    def test_numbered_list_with_must(self):
        text = (
            "## Rules\n\n"
            "1. Email MUST contain @\n"
            "2. Password SHALL be at least 8 characters\n"
        )
        parsed = parse_markdown(text)
        counter = _RuleCounter()
        rules = extract_lists_as_rules(
            parsed.list_blocks, "test.md", parsed.headings, counter
        )
        assert len(rules) == 2
        # Should split on MUST/SHALL
        assert "@" in rules[0].action or "@" in rules[0].condition
        assert rules[0].source == "doc"
        assert rules[0].extraction_method == "structured"

    def test_list_without_normative_skipped(self):
        text = (
            "## Items\n\n"
            "- Apple\n"
            "- Banana\n"
            "- Cherry\n"
        )
        parsed = parse_markdown(text)
        counter = _RuleCounter()
        rules = extract_lists_as_rules(
            parsed.list_blocks, "test.md", parsed.headings, counter
        )
        assert len(rules) == 0


class TestCodeBlockRuleExtraction:
    def test_code_block_with_if(self):
        text = (
            "## Example\n\n"
            "```python\n"
            "if user.role == 'admin':\n"
            "    show_admin_panel()\n"
            "```\n"
        )
        parsed = parse_markdown(text)
        counter = _RuleCounter()
        rules = extract_code_blocks_as_rules(
            parsed.code_blocks, "test.md", parsed.headings, counter
        )
        assert len(rules) == 1
        assert "user.role" in rules[0].condition
        assert "show_admin_panel" in rules[0].action

    def test_code_block_without_if_skipped(self):
        text = (
            "```\nprint('hello')\n```\n"
        )
        parsed = parse_markdown(text)
        counter = _RuleCounter()
        rules = extract_code_blocks_as_rules(
            parsed.code_blocks, "test.md", parsed.headings, counter
        )
        assert len(rules) == 0


class TestLLMExtraction:
    def test_llm_callable_invoked(self):
        # NOTE: llm_extract_rules_from_paragraphs skips when combined text < 50 chars
        paragraphs = [
            "This is a paragraph about business rules. "
            "It describes the validation logic for user authentication."
        ]
        headings = []
        counter = _RuleCounter()

        call_log = []
        def mock_llm(text: str, md_file: str) -> List[dict]:
            call_log.append((text, md_file))
            return [{
                "condition": "user is logged in",
                "action": "show dashboard",
                "type_hint": "state_transition",
                "severity_hint": "major",
                "doc_excerpt": "When user is logged in, show dashboard.",
                "source_line": 1,
            }]

        rules = llm_extract_rules_from_paragraphs(
            paragraphs, "test.md", headings, counter, mock_llm
        )
        assert len(rules) == 1
        assert rules[0].condition == "user is logged in"
        assert rules[0].action == "show dashboard"
        assert rules[0].extraction_method == "llm"
        assert rules[0].type == "state_transition"
        assert rules[0].severity == "major"
        assert len(call_log) == 1

    def test_llm_callable_empty_response(self):
        paragraphs = [
            "This is a sufficiently long paragraph to pass the 50 char threshold."
        ]
        counter = _RuleCounter()
        rules = llm_extract_rules_from_paragraphs(
            paragraphs, "test.md", [], counter,
            lambda t, m: []
        )
        assert len(rules) == 0

    def test_llm_callable_exception_logged(self):
        paragraphs = [
            "This is a sufficiently long paragraph to pass the 50 char threshold."
        ]
        counter = _RuleCounter()
        def bad_llm(text, md_file):
            raise RuntimeError("LLM failed")
        rules = llm_extract_rules_from_paragraphs(
            paragraphs, "test.md", [], counter, bad_llm
        )
        assert len(rules) == 0

    def test_llm_rule_invalid_type_falls_back_to_heuristic(self):
        paragraphs = [
            "This is a sufficiently long paragraph to pass the 50 char threshold."
        ]
        counter = _RuleCounter()
        def mock_llm(text, md_file):
            return [{
                "condition": "user.role == 'admin'",
                "action": "show admin panel",
                "type_hint": "INVALID_TYPE",
                "severity_hint": "INVALID_SEV",
            }]
        rules = llm_extract_rules_from_paragraphs(
            paragraphs, "test.md", [], counter, mock_llm
        )
        assert len(rules) == 1
        assert rules[0].type in {t.value for t in RuleType}
        assert rules[0].severity in {s.value for s in RuleSeverity}


# ── Stage 3 sampling tests ─────────────────────────────────────────────────

class TestSamplingVerification:
    def _make_llm_rules(self, n: int) -> List[BusinessRule]:
        return [
            BusinessRule(
                id=f"R-D-{i:03d}",
                source="doc",
                source_file="test.md",
                condition=f"cond_{i}",
                action=f"act_{i}",
                type=RuleType.BUSINESS_LOGIC.value,
                severity=RuleSeverity.MAJOR.value,
                extraction_method="llm",
            )
            for i in range(n)
        ]

    def test_no_llm_rules_skipped(self):
        rules = [
            BusinessRule(
                id="R-D-001", source="doc", source_file="t.md",
                condition="c", action="a",
                type=RuleType.BUSINESS_LOGIC.value,
                severity=RuleSeverity.MAJOR.value,
                extraction_method="structured",
            )
        ]
        report = verify_llm_rules_by_sampling(rules)
        assert report.skipped is True
        assert report.action == "skipped"

    def test_sample_size_min_5(self):
        # 30 LLM rules → 10% = 3, but min is 5
        rules = self._make_llm_rules(30)
        report = _compute_sampling_report(rules)
        assert report.sampled == 5

    def test_sample_size_max_20(self):
        # 1000 LLM rules → 10% = 100, but max is 20
        rules = self._make_llm_rules(1000)
        report = _compute_sampling_report(rules)
        assert report.sampled == 20

    def test_sample_size_10_percent(self):
        # 150 LLM rules → 10% = 15
        rules = self._make_llm_rules(150)
        report = _compute_sampling_report(rules)
        assert report.sampled == 15

    def test_accuracy_above_threshold_accepts(self):
        rules = self._make_llm_rules(20)
        # review_fn returns True for all → 100% accuracy
        report = _compute_sampling_report(
            rules, review_fn=lambda r: True, accuracy_threshold=0.80,
        )
        assert report.action == "accept"
        assert report.accuracy == 1.0
        assert report.passed == report.reviewed

    def test_accuracy_below_threshold_re_extracts(self):
        rules = self._make_llm_rules(20)
        # review_fn returns False for all → 0% accuracy
        with pytest.raises(ReExtractionRequired) as exc_info:
            verify_llm_rules_by_sampling(
                rules, review_fn=lambda r: False, accuracy_threshold=0.80,
            )
        assert "Re-Extract" in str(exc_info.value) or "threshold" in str(exc_info.value)

    def test_compute_report_does_not_raise(self):
        rules = self._make_llm_rules(20)
        report = _compute_sampling_report(
            rules, review_fn=lambda r: False, accuracy_threshold=0.80,
        )
        assert report.action == "re-extract"
        assert report.accuracy == 0.0

    def test_structured_rules_not_sampled(self):
        rules = [
            BusinessRule(
                id=f"R-S-{i:03d}", source="doc", source_file="t.md",
                condition=f"c{i}", action=f"a{i}",
                type=RuleType.BUSINESS_LOGIC.value,
                severity=RuleSeverity.MAJOR.value,
                extraction_method="structured",
            )
            for i in range(50)
        ]
        report = _compute_sampling_report(rules)
        assert report.skipped is True

    def test_mixed_structured_and_llm(self):
        rules = [
            BusinessRule(
                id="R-S-001", source="doc", source_file="t.md",
                condition="c", action="a",
                type=RuleType.BUSINESS_LOGIC.value,
                severity=RuleSeverity.MAJOR.value,
                extraction_method="structured",
            ),
            *self._make_llm_rules(10),
        ]
        report = _compute_sampling_report(rules)
        assert report.skipped is False
        assert report.total_llm_rules == 10
        assert report.sampled == 5  # min 5

    def test_manual_review_all_pass(self):
        # review_fn=None → Phase 1 manual mode, all marked pending_review
        rules = self._make_llm_rules(10)
        report = _compute_sampling_report(rules, review_fn=None)
        assert report.action == "accept"  # all assumed pass in manual mode
        assert report.reviewed == 5
        assert report.passed == 5
        assert all(p["status"] == "pending_review" for p in report.per_rule)

    def test_deterministic_with_seed(self):
        import random
        rules = self._make_llm_rules(20)
        rng1 = random.Random(42)
        rng2 = random.Random(42)
        r1 = _compute_sampling_report(rules, rng=rng1)
        r2 = _compute_sampling_report(rules, rng=rng2)
        assert r1.sampled_rule_ids == r2.sampled_rule_ids


# ── Dc4: Merge tests ──────────────────────────────────────────────────────────

class TestMergeAstAndDoc:
    def test_merge_dedup_same_condition_action(self):
        ast_rules = [
            BusinessRule(
                id="R-A-001", source="ast", source_file="App.tsx",
                condition="user.role == 'admin'", action="show_admin_panel()",
                type=RuleType.API_GUARD.value, severity=RuleSeverity.CRITICAL.value,
            ),
        ]
        doc_rules = [
            BusinessRule(
                id="R-D-001", source="doc", source_file="rules.md",
                condition="user.role == 'admin'", action="show_admin_panel()",
                type=RuleType.BUSINESS_LOGIC.value, severity=RuleSeverity.MAJOR.value,
                doc_excerpt="Admin users see the admin panel.",
            ),
        ]
        merged = merge_ast_and_doc_rules(ast_rules, doc_rules)
        assert len(merged.rules) == 1
        # AST wins
        assert merged.rules[0].id == "R-A-001"
        # doc_excerpt preserved from doc rule
        assert merged.rules[0].doc_excerpt == "Admin users see the admin panel."
        assert merged.source == "ast+doc"

    def test_merge_distinct_rules_kept(self):
        ast_rules = [
            BusinessRule(
                id="R-A-001", source="ast", source_file="App.tsx",
                condition="x == 1", action="do_x()",
                type=RuleType.BUSINESS_LOGIC.value, severity=RuleSeverity.MAJOR.value,
            ),
        ]
        doc_rules = [
            BusinessRule(
                id="R-D-001", source="doc", source_file="rules.md",
                condition="y == 2", action="do_y()",
                type=RuleType.VALIDATION.value, severity=RuleSeverity.MAJOR.value,
                doc_excerpt="Rule Y",
            ),
        ]
        merged = merge_ast_and_doc_rules(ast_rules, doc_rules)
        assert len(merged.rules) == 2

    def test_merge_metadata_by_source(self):
        ast_rules = [
            BusinessRule(
                id="R-A-001", source="ast", source_file="App.tsx",
                condition="c1", action="a1",
                type=RuleType.BUSINESS_LOGIC.value, severity=RuleSeverity.MAJOR.value,
            ),
        ]
        doc_rules = [
            BusinessRule(
                id="R-D-001", source="doc", source_file="rules.md",
                condition="c2", action="a2",
                type=RuleType.VALIDATION.value, severity=RuleSeverity.MAJOR.value,
            ),
        ]
        merged = merge_ast_and_doc_rules(ast_rules, doc_rules)
        assert merged.metadata.by_source.get("ast") == 1
        assert merged.metadata.by_source.get("doc") == 1
        assert "rules.md" in merged.metadata.doc_sources_analyzed

    def test_merge_no_doc_rules(self):
        ast_rules = [
            BusinessRule(
                id="R-A-001", source="ast", source_file="App.tsx",
                condition="c1", action="a1",
                type=RuleType.BUSINESS_LOGIC.value, severity=RuleSeverity.MAJOR.value,
            ),
        ]
        merged = merge_ast_and_doc_rules(ast_rules, [])
        assert len(merged.rules) == 1
        assert merged.metadata.by_source.get("doc", 0) == 0


# ── Dc5: End-to-end tests ────────────────────────────────────────────────────

class TestEndToEnd:
    def test_extract_doc_rules_from_sample_project(self, sample_project: Path):
        rules, report, discovery = extract_doc_rules(
            sample_project,
            llm_callable=lambda t, m: [{
                "condition": "user submits form",
                "action": "validate all fields",
                "type_hint": "validation",
                "severity_hint": "major",
                "doc_excerpt": "When user submits form, validate all fields.",
            }],
        )
        assert len(rules) > 0
        # Should have both structured and LLM rules
        methods = {r.extraction_method for r in rules}
        assert "structured" in methods
        assert "llm" in methods

        # Sampling report should not be skipped (LLM rules exist)
        assert report.skipped is False
        assert report.action == "accept"

    def test_extract_doc_rules_no_docs(self, tmp_path: Path):
        # Empty project — no docs at all
        (tmp_path / "code.py").write_text("# not a doc", encoding="utf-8")
        rules, report, discovery = extract_doc_rules(tmp_path)
        assert len(rules) == 0
        assert report.skipped is True

    def test_extract_doc_rules_writes_outputs(self, sample_project: Path, tmp_path: Path):
        out_dir = tmp_path / "output"
        out_dir.mkdir()
        rules, report, discovery = extract_doc_rules(
            sample_project, output_dir=out_dir,
        )
        assert (out_dir / "doc_sources_index.json").exists()
        assert (out_dir / "doc_rule_sampling_report.json").exists()

    def test_re_extraction_required_on_low_accuracy(self, sample_project: Path):
        # Mock LLM that produces many rules, and review_fn that rejects all
        def mock_llm(text, md_file):
            return [
                {
                    "condition": f"condition_{i}",
                    "action": f"action_{i}",
                    "type_hint": "business_logic",
                    "severity_hint": "major",
                    "doc_excerpt": f"rule {i}",
                }
                for i in range(30)
            ]
        with pytest.raises(ReExtractionRequired):
            extract_doc_rules(
                sample_project,
                llm_callable=mock_llm,
                review_fn=lambda r: False,  # reject all
            )
