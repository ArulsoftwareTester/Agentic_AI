"""Unit tests for dynamic (non-platform) CQ generation in cq_generator.

Covers the dealforce-style path: business domains derived dynamically from
static_probe_results.json (domain IDs like P1-P16, one per route page) MUST
generate project-specific CQs instead of inheriting the platform A-J seed
(_CQ_SEED), whose questions reference platform entities (TestCase/
TestSuite/...) that don't exist in external projects.
"""
from __future__ import annotations

import json

import pytest

from semantic_harness._30_probe.cq_generator import (
    _DYNAMIC_VERB_FALLBACK,
    _load_business_flows,
    _registry_pages_with_r7_elements,
    _resolve_display_page,
    _resolve_registry_page,
    apply_quality_gate,
    generate_cqs_dynamic,
)


# ── Fixtures ──────────────────────────────────────────────────────────────

ELEMENT_REGISTRY = [
    # R7-passing pages (form/button/table elements present)
    {"page": "DashboardPage", "element_type": "button"},
    {"page": "PipelinePage", "element_type": "button"},
    {"page": "RfpAnalyzerPage", "element_type": "button"},
    {"page": "RfpAnalyzerPage", "element_type": "form"},
    # R7-failing page (only table_column — not form/button/table)
    {"page": "UsersView", "element_type": "table_column"},
]

BUSINESS_FLOWS = {
    "P1": {
        "domain_id": "P1",
        "domain_name": "Dashboard",
        "sub_domains": ["overview"],
        "action_verbs": ["create"],
        "pages": ["Dashboard"],
    },
    "P2": {
        "domain_id": "P2",
        "domain_name": "Deal Pipeline",
        "sub_domains": ["stage"],
        "action_verbs": ["create"],
        "pages": ["Pipeline"],
    },
    "P7": {
        "domain_id": "P7",
        "domain_name": "RFP Analyzer",
        "sub_domains": ["upload", "tab"],
        # No valid verbs -> falls back to _DYNAMIC_VERB_FALLBACK
        "action_verbs": ["empty", "pagination", "tab"],
        "pages": ["RfpAnalyzer"],
    },
    "P15": {
        "domain_id": "P15",
        "domain_name": "Users",
        "sub_domains": ["invite"],
        "action_verbs": [],
        "pages": ["Users"],  # Registry page fails R7 -> page=""
    },
    "P9": {
        "domain_id": "P9",
        "domain_name": "Executive Summary",
        "sub_domains": ["generate"],
        "action_verbs": [],
        "pages": [],  # BE-only domain -> page=""
    },
}


# ── _registry_pages_with_r7_elements ─────────────────────────────────────

class TestRegistryPagesWithR7Elements:

    def test_marks_pages_with_button_form_table(self):
        pages = _registry_pages_with_r7_elements(ELEMENT_REGISTRY)
        assert pages["DashboardPage"] is True
        assert pages["RfpAnalyzerPage"] is True

    def test_marks_pages_without_r7_elements_false(self):
        pages = _registry_pages_with_r7_elements(ELEMENT_REGISTRY)
        assert pages["UsersView"] is False


# ── _resolve_registry_page ────────────────────────────────────────────────

class TestResolveRegistryPage:

    def test_prefix_match_resolves_page_suffix(self):
        pages = _registry_pages_with_r7_elements(ELEMENT_REGISTRY)
        # "Dashboard" (business-flow name) -> "DashboardPage" (registry name)
        assert _resolve_registry_page("Dashboard", pages) == "DashboardPage"

    def test_r7_failing_page_returns_empty(self):
        pages = _registry_pages_with_r7_elements(ELEMENT_REGISTRY)
        assert _resolve_registry_page("Users", pages) == ""

    def test_unknown_page_returns_empty(self):
        pages = _registry_pages_with_r7_elements(ELEMENT_REGISTRY)
        assert _resolve_registry_page("Nonexistent", pages) == ""

    def test_empty_input_returns_empty(self):
        assert _resolve_registry_page("", {}) == ""


# ── generate_cqs_dynamic ──────────────────────────────────────────────────

class TestGenerateCqsDynamic:

    def test_generates_project_specific_questions(self):
        cqs = generate_cqs_dynamic(BUSINESS_FLOWS, ELEMENT_REGISTRY)
        questions = [cq["question"] for cq in cqs]
        # DealForce domain names — NOT platform entities
        assert any("Dashboard" in q for q in questions)
        assert any("Deal Pipeline" in q for q in questions)
        assert any("RFP Analyzer" in q for q in questions)
        # No platform leakage
        platform_terms = ("TestCase", "TestSuite", "RunPass", "variable")
        for q in questions:
            for term in platform_terms:
                assert term not in q

    def test_verb_fallback_when_no_valid_verbs(self):
        cqs = generate_cqs_dynamic(BUSINESS_FLOWS, ELEMENT_REGISTRY)
        p7 = [cq for cq in cqs if cq["domain_id"] == "P7"]
        assert len(p7) == len(_DYNAMIC_VERB_FALLBACK)
        assert {cq["scenario"] for cq in p7} == set(_DYNAMIC_VERB_FALLBACK)

    def test_domain_verbs_used_when_valid(self):
        cqs = generate_cqs_dynamic(BUSINESS_FLOWS, ELEMENT_REGISTRY)
        p1 = [cq for cq in cqs if cq["domain_id"] == "P1"]
        assert len(p1) == 1
        assert p1[0]["scenario"] == "create"
        assert p1[0]["question"] == "Can I create a Dashboard?"

    def test_page_resolved_to_registry_name(self):
        cqs = generate_cqs_dynamic(BUSINESS_FLOWS, ELEMENT_REGISTRY)
        p1 = [cq for cq in cqs if cq["domain_id"] == "P1"]
        assert p1[0]["page"] == "DashboardPage"

    def test_page_empty_when_r7_fails(self):
        cqs = generate_cqs_dynamic(BUSINESS_FLOWS, ELEMENT_REGISTRY)
        p15 = [cq for cq in cqs if cq["domain_id"] == "P15"]
        assert p15 and all(cq["page"] == "" for cq in p15)

    def test_page_empty_for_be_only_domain(self):
        cqs = generate_cqs_dynamic(BUSINESS_FLOWS, ELEMENT_REGISTRY)
        p9 = [cq for cq in cqs if cq["domain_id"] == "P9"]
        assert p9 and all(cq["page"] == "" for cq in p9)

    def test_plural_domain_omits_article(self):
        cqs = generate_cqs_dynamic(BUSINESS_FLOWS, ELEMENT_REGISTRY)
        p15 = [cq for cq in cqs if cq["domain_id"] == "P15"]
        assert p15[0]["question"] == "Can I create Users?"

    def test_search_uses_search_for_phrasing(self):
        cqs = generate_cqs_dynamic(BUSINESS_FLOWS, ELEMENT_REGISTRY)
        p7 = [cq for cq in cqs if cq["domain_id"] == "P7"]
        search_cqs = [cq for cq in p7 if cq["scenario"] == "search"]
        assert search_cqs[0]["question"] == "Can I search for RFP Analyzer?"

    def test_cq_ids_prefixed_with_domain_id(self):
        cqs = generate_cqs_dynamic(BUSINESS_FLOWS, ELEMENT_REGISTRY)
        for cq in cqs:
            assert cq["cq_id"].startswith(cq["domain_id"])
            assert cq["domain_name"]
            assert cq["related_case_ids"] == []


# ── Quality gate on dynamic CQs ───────────────────────────────────────────

class TestDynamicCqQualityGate:

    def test_all_dynamic_cqs_pass_r1_r5(self):
        cqs = generate_cqs_dynamic(BUSINESS_FLOWS, ELEMENT_REGISTRY)
        accepted, rejected = apply_quality_gate(cqs)
        assert rejected == []
        assert len(accepted) == len(cqs)

    def test_dynamic_cqs_are_unique(self):
        cqs = generate_cqs_dynamic(BUSINESS_FLOWS, ELEMENT_REGISTRY)
        questions = [cq["question"] for cq in cqs]
        assert len(questions) == len(set(questions))


# ── _load_business_flows domain filtering ─────────────────────────────────

class TestLoadBusinessFlows:

    def test_all_domains_returned_when_no_filter(self, tmp_path, monkeypatch):
        from semantic_harness._30_probe import cq_generator as cg
        flows_file = tmp_path / "business_flows_raw.json"
        flows_file.write_text(json.dumps({
            "business_flows": [
                {"domain_id": "P1", "domain_name": "Dashboard"},
                {"domain_id": "A", "domain_name": "TestCase Lifecycle"},
            ],
        }), encoding="utf-8")
        monkeypatch.setattr(cg, "_REPO_ROOT", tmp_path.parent)
        # Simulate notes/{project}/harness/ layout
        (tmp_path.parent / "notes" / "proj" / "harness").mkdir(parents=True)
        (tmp_path.parent / "notes" / "proj" / "harness"
         / "business_flows_raw.json").write_text(
            json.dumps({
                "business_flows": [
                    {"domain_id": "P1", "domain_name": "Dashboard"},
                    {"domain_id": "P2", "domain_name": "Deal Pipeline"},
                    {"domain_id": "K", "domain_name": "CapabilityInsights"},
                ],
            }), encoding="utf-8",
        )
        flows = cg._load_business_flows("proj")
        assert set(flows) == {"P1", "P2", "K"}

    def test_domain_ids_filter_applied(self, tmp_path, monkeypatch):
        from semantic_harness._30_probe import cq_generator as cg
        root = tmp_path
        (root / "notes" / "proj" / "harness").mkdir(parents=True)
        (root / "notes" / "proj" / "harness" / "business_flows_raw.json").write_text(
            json.dumps({
                "business_flows": [
                    {"domain_id": "A", "domain_name": "TestCase Lifecycle"},
                    {"domain_id": "K", "domain_name": "CapabilityInsights"},
                    {"domain_id": "P1", "domain_name": "Dashboard"},
                ],
            }), encoding="utf-8",
        )
        monkeypatch.setattr(cg, "_REPO_ROOT", root)
        flows = cg._load_business_flows("proj", domain_ids=["A", "B", "J"])
        assert set(flows) == {"A"}

    def test_missing_file_returns_empty(self, tmp_path, monkeypatch):
        from semantic_harness._30_probe import cq_generator as cg
        monkeypatch.setattr(cg, "_REPO_ROOT", tmp_path)
        assert cg._load_business_flows("no_such_project") == {}


# ── Task 4: display-page fallback chain (_resolve_display_page) ───────────
# spec add-dual-mode-principle-and-fix-harness-data Task 4: the DISPLAY page
# gets a 3-tier fallback (alias → containment → domain first page) while the
# R7 gate keeps using the original _resolve_registry_page result.

class TestResolveDisplayPage:

    def test_tier1_alias_maps_drifted_name_to_live_label(self):
        # "Document Translation" was renamed to "Text Content Localization"
        # on the live sidebar (flow_tms nav_menu_aliases) — the alias table
        # bridges the drifted business-flow name to the new registry page.
        aliases = {"documenttranslation": "Text Content Localization"}
        pages = {"Text Content Localization": True}
        assert _resolve_display_page(
            "Document Translation", pages, "", nav_aliases=aliases,
        ) == "Text Content Localization"

    def test_tier2_loose_containment_ignores_r7_flag(self):
        # The display chain never consults R7 element presence (r7_ok=False).
        pages = {"UsersView": False}
        assert _resolve_display_page("Users", pages, "") == "UsersView"

    def test_tier3_domain_first_page_fallback(self):
        assert _resolve_display_page("Nonexistent", {}, "Dashboard") == "Dashboard"

    def test_all_tiers_fail_returns_empty(self):
        assert _resolve_display_page("Nonexistent", {}, "") == ""

    def test_empty_domain_page_returns_empty(self):
        assert _resolve_display_page("", {"Dashboard": True}, "Dashboard") == ""


class TestDynamicPageDisplayDecoupling:
    """Task 4: the gate ``page`` keeps the original resolution; the fallback
    lands in the transient ``page_display`` so run()'s post-gate promotion
    can never shift the rejected / R7-exempt sets."""

    def test_r7_failing_domain_keeps_gate_page_and_gets_display_fallback(self):
        cqs = generate_cqs_dynamic(BUSINESS_FLOWS, ELEMENT_REGISTRY)
        p15 = [cq for cq in cqs if cq["domain_id"] == "P15"]
        assert p15 and all(cq["page"] == "" for cq in p15)
        assert all(cq["page_display"] == "UsersView" for cq in p15)

    def test_be_only_domain_has_empty_display_fallback(self):
        cqs = generate_cqs_dynamic(BUSINESS_FLOWS, ELEMENT_REGISTRY)
        p9 = [cq for cq in cqs if cq["domain_id"] == "P9"]
        assert p9 and all(
            cq["page"] == "" and cq["page_display"] == "" for cq in p9
        )

    def test_r7_passing_domain_display_equals_gate_page(self):
        cqs = generate_cqs_dynamic(BUSINESS_FLOWS, ELEMENT_REGISTRY)
        p1 = [cq for cq in cqs if cq["domain_id"] == "P1"]
        assert p1[0]["page"] == "DashboardPage"
        assert p1[0]["page_display"] == "DashboardPage"
