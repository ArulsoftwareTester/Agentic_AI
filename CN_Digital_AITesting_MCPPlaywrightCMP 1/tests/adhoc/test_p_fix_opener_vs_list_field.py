"""P-Fix-OpenerVsListField + P-Fix-LabelSiblingInput regression tests.

Root cause (dealforce 2026-09-03, 75 precheck fill timeouts):
  1. Generator: the distinct_opener form-open signal is PAGE-level. List pages
     (RfpAnalyzerPage / QuoteAnalyzerView) host their search boxes on the base
     view; the injected "Click '+ New Analysis/+ New Quote' to open form" step
     React-unmounts the list view, removing the element the NEXT step fills.
     Fix: skip the 4th signal when the runtime census (test_points.json) marks
     the field visible on the base page.
  2. Template (page_template.py.tpl fill/clear): the placeholder fallback
     assigned `input[placeholder*='<label>']` WITHOUT validating it matches —
     CSS attribute matching is case-sensitive, so a lowercase label never
     matches, and fill() burned the full 30s timeout. Fix: adopt a candidate
     only when it matches AND is visible; plus a label-sibling strategy for
     Tailwind <label>+<input> pairs without for= association.

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_p_fix_opener_vs_list_field.py -v --tb=short
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _REPO_ROOT / "scripts"
for p in (str(_REPO_ROOT), str(_SCRIPTS)):
    if p not in sys.path:
        sys.path.insert(0, p)

from semantic_harness._60_generator import case_matrix_generators as cmg  # noqa: E402


from contextlib import contextmanager  # noqa: E402


@contextmanager
def _dealforce_harness_scope(monkeypatch):
    """Scope the generator + element_case_builder at the dealforce project.

    Mirrors _generate_project_boundary_cases: set_harness_project() re-points
    _HARNESS_DIR (+ busts its caches) and nav_menu_config.configure_for_project
    sets the current project for element_case_builder's opener/submit resolvers.
    """
    cmg.set_harness_project("dealforce")
    from semantic_harness._00_config import nav_menu_config
    nav_menu_config.configure_for_project("dealforce")
    # element_case_builder keeps module-level button-label caches keyed on the
    # current project — bust them so the resolvers re-read dealforce data.
    from semantic_harness._60_generator import element_case_builder as ecb
    old_create, old_submit = (
        dict(ecb._CREATE_BUTTON_PAGE_CACHE),
        dict(ecb._SUBMIT_BUTTON_PAGE_CACHE),
    )
    ecb._CREATE_BUTTON_PAGE_CACHE.clear()
    ecb._SUBMIT_BUTTON_PAGE_CACHE.clear()
    try:
        yield
    finally:
        cmg.set_harness_project("testing_coworker")
        nav_menu_config.configure_for_project("testing_coworker")
        ecb._CREATE_BUTTON_PAGE_CACHE.clear()
        ecb._CREATE_BUTTON_PAGE_CACHE.update(old_create)
        ecb._SUBMIT_BUTTON_PAGE_CACHE.clear()
        ecb._SUBMIT_BUTTON_PAGE_CACHE.update(old_submit)


# ─────────────────────────────────────────────────────────────────────────────
# 1. Generator: distinct_opener gated on census base-page visibility
# ─────────────────────────────────────────────────────────────────────────────


class TestOpenerGate:
    def test_search_box_on_list_page_gets_no_opener(self, monkeypatch):
        """RfpAnalyzerPage 'search rfp name…' is census-visible on the base
        page — the '+ New Analysis' opener step must NOT be injected (it
        unmounts the list view hosting the search box)."""
        with _dealforce_harness_scope(monkeypatch):
            assert cmg._census_field_visible_on_base_page(
                "RfpAnalyzerPage", "search rfp name…"
            ), "census should mark the RFP search box visible on the base page"
            field_meta = {
                "label": "search rfp name…",
                "field_type": "text",
                "container_anchor": "RfpAnalyzerPage",
                "container": "RfpAnalyzerPage",
                "preconditions": {},
            }
            cascade = cmg._resolve_cascade_preconditions("RfpAnalyzerPage", field_meta)
            assert cascade["needs_form_open"] is False
            assert cascade["form_open_button"] == ""
            assert "distinct_opener" not in cascade["precondition_signals"]

    def test_quote_search_box_gets_no_opener(self, monkeypatch):
        """QuoteAnalyzerView 'search quote name…' — same rationale."""
        with _dealforce_harness_scope(monkeypatch):
            assert cmg._census_field_visible_on_base_page(
                "QuoteAnalyzerView", "search quote name…"
            )
            field_meta = {
                "label": "search quote name…",
                "field_type": "text",
                "container_anchor": "QuoteAnalyzerView",
                "container": "QuoteAnalyzerView",
                "preconditions": {},
            }
            cascade = cmg._resolve_cascade_preconditions("QuoteAnalyzerView", field_meta)
            assert cascade["needs_form_open"] is False

    def test_hidden_create_form_field_keeps_opener(self, monkeypatch):
        """ReferencePage 'Title *' is census-INVISIBLE (create-form field) —
        the distinct_opener signal must still fire (P-Fix-FormOpenStage
        behavior preserved)."""
        with _dealforce_harness_scope(monkeypatch):
            assert not cmg._census_field_visible_on_base_page(
                "ReferencePage", "title *"
            ), "'Title *' should be hidden on the references base page"
            field_meta = {
                "label": "title *",
                "field_type": "text",
                "container_anchor": "ReferencePage",
                "container": "ReferencePage",
                "preconditions": {},
            }
            cascade = cmg._resolve_cascade_preconditions("ReferencePage", field_meta)
            assert cascade["needs_form_open"] is True
            assert "distinct_opener" in cascade["precondition_signals"]
            assert cascade["form_open_button"], "expected a form-open button label"

    def test_census_loader_collects_visible_labels(self, monkeypatch):
        """The loader maps page → lowercase visible labels from the census."""
        with _dealforce_harness_scope(monkeypatch):
            visible = cmg._load_census_visible_labels()
            rfp = visible.get("RfpAnalyzerPage", set())
            assert "search rfp name…" in rfp
            quote = visible.get("QuoteAnalyzerView", set())
            assert "search quote name…" in quote

    def test_missing_census_file_conservative(self, monkeypatch, tmp_path):
        """No test_points.json → loader returns {} → gate treats field as
        NOT visible → legacy behavior (4th signal can still fire)."""
        monkeypatch.setattr(cmg, "_HARNESS_DIR", tmp_path)
        monkeypatch.setattr(cmg, "_CENSUS_VISIBLE_LABELS_CACHE", None)
        assert cmg._load_census_visible_labels() == {}
        assert not cmg._census_field_visible_on_base_page(
            "RfpAnalyzerPage", "search rfp name…"
        )


# ─────────────────────────────────────────────────────────────────────────────
# 2. Template: label-sibling strategy + validated placeholder fallback
# ─────────────────────────────────────────────────────────────────────────────


class TestTemplateFillStrategies:
    def _build(self, action: str, label: str) -> str:
        from src.mcp_server.projects.dealforce.page_executor import (
            DealforcePageExecutor,
        )
        hint = {
            "action": action,
            "target": {
                "type": "input",
                "semantic_locator": {"label": label},
            },
        }
        return DealforcePageExecutor.build(action, json.dumps(hint, ensure_ascii=False))

    def test_fill_code_contains_label_sibling_strategy(self):
        code = self._build("fill", "opportunity name *")
        assert "following-sibling::input[1]" in code

    def test_fill_code_validates_placeholder_fallback(self):
        code = self._build("fill", "search rfp name…")
        # the unvalidated `if not visible → adopt anyway` pattern must be gone
        assert "P-Fix-UnvalidatedPlaceholderFallback" in code
        assert "if not await _input.is_visible(timeout=800):" not in code

    def test_clear_code_contains_label_sibling_strategy(self):
        code = self._build("clear", "opportunity name *")
        assert "following-sibling::input[1]" in code
