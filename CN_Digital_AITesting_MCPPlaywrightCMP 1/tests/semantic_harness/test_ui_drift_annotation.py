"""P5-UiDrift unit tests — RuntimeExecutabilityPrecheck._annotate_ui_drift.

Spec: MCPPlaywright-Harness-Button-Chain-And-Drift-Spec P5.

The annotation compares each step's IntentHint target label against the
project's live_ui_overrides element_remap / element_remove tables and stamps
``ui_drift_status`` ("clean" | "drifted" | "not_checked") + ``ui_drift_detail``
on the precheck result. It must NEVER change the precheck verdict and NEVER
raise (any internal failure degrades to not_checked).

Tests use the REAL dealforce override data (data/dealforce.json — the project
that motivated the feature) so the fixtures double as a regression guard on
the data shape itself.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

from semantic_harness._80_precheck.runtime_executability_precheck import (  # noqa: E402
    RuntimeExecutabilityPrecheck,
)

_PROJECT = "dealforce"


def _make_case(
    page_name: str, labels: List[str], case_name: str = "tc",
) -> Dict[str, Any]:
    """Build a minimal precheck case dict with one fill step per label."""
    steps = [
        {
            "step_no": i + 1,
            "action": "fill",
            "intent_hint": {"target": {"label": label}},
        }
        for i, label in enumerate(labels)
    ]
    return {"case_name": case_name, "page_name": page_name, "steps": steps}


@pytest.fixture()
def precheck() -> RuntimeExecutabilityPrecheck:
    return RuntimeExecutabilityPrecheck(project=_PROJECT, depth=4)


# ── Verdict stamps ───────────────────────────────────────────────────────────


def test_drifted_via_remap(precheck):
    """Step referencing a remap KEY (stale source label) → drifted."""
    case = _make_case(
        "ReferencePage", ["＋ New Case", "+ New Reference", "Status"],
    )
    result = precheck._annotate_ui_drift(
        {"case_name": case["case_name"], "precheck_result": "failed"}, case,
    )
    assert result["ui_drift_status"] == "drifted"
    assert "'+ New Reference' → '＋ New Case'" in result["ui_drift_detail"]
    assert "renamed in live UI" in result["ui_drift_detail"]
    # 'Status' is a removed label — both notes appear in one detail string.
    assert "'Status'" in result["ui_drift_detail"]
    assert "removed from live UI" in result["ui_drift_detail"]


def test_drifted_via_remove_only(precheck):
    """Steps whose only stale reference is a removed label → drifted."""
    case = _make_case("ReferencePage", ["＋ New Case", "Status"])
    result = precheck._annotate_ui_drift(
        {"case_name": case["case_name"], "precheck_result": "passed"}, case,
    )
    assert result["ui_drift_status"] == "drifted"
    assert "step 2: 'Status' (removed from live UI)" == result["ui_drift_detail"]


def test_clean_when_labels_are_live(precheck):
    """Steps using live (post-remap) labels on an overrides page → clean."""
    case = _make_case(
        "NewDealPage",
        ["Opportunity Name *", "Account / Client *", "RFP Deadline *"],
    )
    result = precheck._annotate_ui_drift(
        {"case_name": case["case_name"], "precheck_result": "passed"}, case,
    )
    assert result["ui_drift_status"] == "clean"
    assert result["ui_drift_detail"] is None


def test_not_checked_when_page_has_no_element_overrides(precheck):
    """Page with only nav knowledge (no remap/remove) → not_checked."""
    # TeamsView has a nav_menu entry but NO element_remap/element_remove —
    # QuoteAnalyzerView gained element_remove entries on 2026-09-04 (P4:
    # '+ New Quote' became a file-upload analyzer) so it can no longer
    # serve as the no-overrides example.
    case = _make_case("TeamsView", ["＋ New", "Invite Member"])
    result = precheck._annotate_ui_drift(
        {"case_name": case["case_name"], "precheck_result": "passed"}, case,
    )
    assert result["ui_drift_status"] == "not_checked"
    assert result["ui_drift_detail"] is None


def test_quote_internal_cost_marked_drifted(precheck):
    """P4 regression: '+ New Quote' is a file-upload analyzer live — cases
    filling 'internal cost' (the dead form field) must be marked drifted."""
    case = _make_case(
        "QuoteAnalyzerView",
        ["💰 Estimate & Quote", "+ New Quote", "internal cost"],
    )
    result = precheck._annotate_ui_drift(
        {"case_name": case["case_name"], "precheck_result": "failed"}, case,
    )
    assert result["ui_drift_status"] == "drifted"
    assert (
        "step 3: 'internal cost' (removed from live UI)"
        in result["ui_drift_detail"]
    )


def test_not_checked_when_page_unknown(precheck):
    """A page_name that resolves to no overrides key → not_checked."""
    case = _make_case("NoSuchPageAnywhere", ["+ New Reference"])
    result = precheck._annotate_ui_drift(
        {"case_name": case["case_name"], "precheck_result": "passed"}, case,
    )
    assert result["ui_drift_status"] == "not_checked"


def test_not_checked_when_page_name_empty(precheck):
    """Cases without a page_name cannot be judged → not_checked."""
    case = _make_case("", ["+ New Reference"])
    result = precheck._annotate_ui_drift(
        {"case_name": case["case_name"], "precheck_result": "passed"}, case,
    )
    assert result["ui_drift_status"] == "not_checked"


# ── Page-key resolution (DB display name vs registry key) ───────────────────


def test_page_key_resolution_registry_key(precheck):
    """Raw registry key resolves to itself."""
    keys = {"NewDealPage", "ReferencePage"}
    assert precheck._resolve_override_page_key("NewDealPage", keys) == "NewDealPage"


def test_page_key_resolution_display_name(precheck):
    """DB display label "New Deal" resolves to the registry key NewDealPage.

    Both forms were observed in the 2026-09-04 dealforce batch (suite batch
    rows carry page_name="New Deal", generated cases carry "NewDealPage").
    """
    keys = {"NewDealPage", "ReferencePage"}
    assert precheck._resolve_override_page_key("New Deal", keys) == "NewDealPage"


def test_page_key_resolution_view_suffix(precheck):
    """"Quote Analyzer" resolves to QuoteAnalyzerView via suffix-normalization."""
    keys = {"QuoteAnalyzerView"}
    assert (
        precheck._resolve_override_page_key("Quote Analyzer", keys)
        == "QuoteAnalyzerView"
    )


def test_drift_uses_display_name_cases(precheck):
    """End-to-end: a DB case with page_name="New Deal" still gets judged."""
    # "RFP Deadline" (no asterisk) is a NewDealPage remap KEY.
    case = _make_case("New Deal", ["RFP Deadline"])
    result = precheck._annotate_ui_drift(
        {"case_name": case["case_name"], "precheck_result": "failed"}, case,
    )
    assert result["ui_drift_status"] == "drifted"
    assert "'RFP Deadline' → 'RFP Deadline *'" in result["ui_drift_detail"]


# ── Safety properties ────────────────────────────────────────────────────────


def test_annotation_never_changes_verdict(precheck):
    """A drifted case keeps its original precheck_result untouched."""
    case = _make_case("ReferencePage", ["+ New Reference"])
    result = precheck._annotate_ui_drift(
        {"case_name": case["case_name"], "precheck_result": "passed"}, case,
    )
    assert result["precheck_result"] == "passed"
    assert result["ui_drift_status"] == "drifted"


def test_load_overrides_failure_degrades_to_not_checked(monkeypatch):
    """load_overrides raising → not_checked, never an exception."""
    import semantic_harness._00_config.live_ui_overrides as luo

    def _boom(project: str) -> Dict[str, Any]:
        raise RuntimeError("data file corrupted")

    monkeypatch.setattr(luo, "load_overrides", _boom)
    precheck = RuntimeExecutabilityPrecheck(project=_PROJECT, depth=4)
    case = _make_case("ReferencePage", ["+ New Reference"])
    result = precheck._annotate_ui_drift(
        {"case_name": case["case_name"], "precheck_result": "passed"}, case,
    )
    assert result["ui_drift_status"] == "not_checked"
    assert result["ui_drift_detail"] is None


def test_depth_limits_drift_scan(precheck):
    """A stale label on a step BEYOND self.depth is out of scope → clean.

    Only the steps the precheck actually executes (1..depth) are compared —
    a case cannot be flagged drifted for a step that never ran.
    """
    labels = ["＋ New Case"] * 4 + ["+ New Reference"]  # step 5 > depth 4
    case = _make_case("ReferencePage", labels)
    result = precheck._annotate_ui_drift(
        {"case_name": case["case_name"], "precheck_result": "passed"}, case,
    )
    assert result["ui_drift_status"] == "clean"


def test_detail_capped_at_500_chars(precheck):
    """UiDriftDetail is NVARCHAR(500) — long drift evidence is truncated."""
    # 10 steps each referencing a distinct removed label on RfpAnalyzerPage.
    removed = [
        "Total Volume", "Timeline (weeks)", "Locales/Regions", "Languages",
        "Primary Type", "Complexity", "Execution Modality (Critical for Cost!)",
        "Hours per Participant", "Participants per Session",
        "Max Hours per Locale",
    ]
    case = _make_case("RfpAnalyzerPage", removed)
    result = precheck._annotate_ui_drift(
        {"case_name": case["case_name"], "precheck_result": "failed"}, case,
    )
    assert result["ui_drift_status"] == "drifted"
    assert len(result["ui_drift_detail"]) <= 500
    # The earliest steps are the ones kept after truncation.
    assert "step 1: 'Total Volume'" in result["ui_drift_detail"]


def test_label_falls_back_to_text(precheck):
    """IntentHint targets carrying 'text' instead of 'label' are matched."""
    case = {
        "case_name": "tc",
        "page_name": "ReferencePage",
        "steps": [
            {
                "step_no": 1,
                "action": "click",
                "intent_hint": {"target": {"text": "+ New Reference"}},
            },
        ],
    }
    result = precheck._annotate_ui_drift(
        {"case_name": "tc", "precheck_result": "passed"}, case,
    )
    assert result["ui_drift_status"] == "drifted"


def test_steps_without_intent_hint_are_skipped(precheck):
    """Steps with no/invalid intent_hint cannot be judged — skipped safely."""
    case = {
        "case_name": "tc",
        "page_name": "ReferencePage",
        "steps": [
            {"step_no": 1, "action": "navigate"},  # no intent_hint
            {"step_no": 2, "action": "fill", "intent_hint": "not-a-dict"},
        ],
    }
    result = precheck._annotate_ui_drift(
        {"case_name": "tc", "precheck_result": "passed"}, case,
    )
    assert result["ui_drift_status"] == "clean"
