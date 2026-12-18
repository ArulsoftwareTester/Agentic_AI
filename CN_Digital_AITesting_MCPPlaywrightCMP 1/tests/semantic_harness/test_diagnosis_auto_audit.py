"""Tests for _72_diagnosis auto-trigger modules (skill auto-trigger layer).

Covers:
  - census_reliability_audit: unreliable page detection (< 20% of >= 5
    probed), route→menu label mapping, report artifact write.
  - supervision_gate_audit: over-strict check detection (single check
    rejecting > 25% of pre-gate cases), normal-gate verdict, report
    artifact write.
  - element_case_builder.census_unreliable_pages delegation (shared rule,
    no drift between the audit report and the fail-open guard).
"""
import asyncio
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(
    0,
    str(
        Path(__file__).resolve().parent.parent.parent
        / "scripts"
    ),
)

from semantic_harness._72_diagnosis.census_reliability_audit import (
    audit_census_reliability,
    compute_census_reliability,
    compute_unreliable_pages,
)
from semantic_harness._72_diagnosis.supervision_gate_audit import (
    audit_supervision_gate,
)


def _write_inventory(harness_dir: Path, pages: dict) -> None:
    harness_dir.mkdir(parents=True, exist_ok=True)
    (harness_dir / "runtime_dom_inventory.json").write_text(
        json.dumps({"pages": pages}), encoding="utf-8",
    )


def _page_elements(n: int, visible: int) -> dict:
    els = {}
    for i in range(n):
        els[f"el_{i}"] = {"visible": i < visible}
    return els


class TestCensusReliabilityAudit:
    def test_near_zero_visibility_page_is_unreliable(self, tmp_path):
        _write_inventory(
            tmp_path,
            {"ReferencePage": {"elements": _page_elements(21, 0)}},
        )
        report = compute_census_reliability(tmp_path)
        assert "ReferencePage" in report["unreliable_pages"]
        stats = report["pages"]["ReferencePage"]
        assert stats["probed"] == 21
        assert stats["visible"] == 0
        assert stats["visible_ratio"] == 0.0
        assert stats["unreliable"] is True

    def test_healthy_page_is_reliable(self, tmp_path):
        _write_inventory(
            tmp_path,
            {"DashboardPage": {"elements": _page_elements(10, 9)}},
        )
        report = compute_census_reliability(tmp_path)
        assert report["unreliable_pages"] == []
        assert report["pages"]["DashboardPage"]["unreliable"] is False

    def test_fewer_than_5_probed_is_never_unreliable(self, tmp_path):
        # < 5 elements → too little evidence to condemn the page
        _write_inventory(
            tmp_path,
            {"TinyPage": {"elements": _page_elements(3, 0)}},
        )
        report = compute_census_reliability(tmp_path)
        assert report["unreliable_pages"] == []

    def test_route_to_menu_label_mapping(self, tmp_path):
        _write_inventory(
            tmp_path,
            {"ReferencePage": {"elements": _page_elements(21, 1)}},
        )
        (tmp_path / "route_to_menu.json").write_text(
            json.dumps({
                "entries": [
                    {"page_name": "ReferencePage", "menu_label": "Reference Library"},
                ],
            }),
            encoding="utf-8",
        )
        pages = compute_unreliable_pages(tmp_path)
        # BOTH conventions are returned so callers keyed on either work.
        assert "ReferencePage" in pages
        assert "Reference Library" in pages

    def test_missing_inventory_returns_empty(self, tmp_path):
        report = compute_census_reliability(tmp_path)
        assert report["pages"] == {}
        assert report["unreliable_pages"] == []

    def test_audit_writes_report_artifact(self, tmp_path):
        _write_inventory(
            tmp_path,
            {"ReferencePage": {"elements": _page_elements(21, 0)}},
        )
        report = audit_census_reliability(tmp_path, project="dealforce")
        artifact = tmp_path / "census_reliability_report.json"
        assert artifact.is_file()
        data = json.loads(artifact.read_text(encoding="utf-8"))
        assert data["project"] == "dealforce"
        assert data["unreliable_pages"] == ["ReferencePage"]
        assert data["unreliable_count"] == 1
        assert report is not None and report["unreliable_count"] == 1

    def test_audit_never_raises_on_corrupt_inventory(self, tmp_path):
        tmp_path.mkdir(parents=True, exist_ok=True)
        (tmp_path / "runtime_dom_inventory.json").write_text(
            "{not json", encoding="utf-8",
        )
        report = audit_census_reliability(tmp_path, project="p")
        assert report is not None
        assert report["unreliable_pages"] == []


class TestGuardedPageClassification:
    """Guarded pages (client-side access guard) vs unreliable probe evidence.

    Dealforce DictionaryPage (2026-09-14 guard hardening): the deployed app
    renders "No access to Configuration" instead of the page UI for the
    test account — inputs=0, tables=0, all registered elements absent. The
    census records ``guarded: true`` on the page record and the audit must
    classify it as a truthful zero, NOT as unreliable probe evidence.
    """

    def test_guarded_page_is_not_unreliable(self, tmp_path):
        _write_inventory(
            tmp_path,
            {"DictionaryPage": {
                "guarded": True,
                "guard_title": "No access to Configuration",
                "elements": _page_elements(15, 0),
            }},
        )
        report = compute_census_reliability(tmp_path)
        stats = report["pages"]["DictionaryPage"]
        assert stats["guarded"] is True
        assert stats["unreliable"] is False
        assert report["unreliable_pages"] == []
        assert report["guarded_pages"] == ["DictionaryPage"]

    def test_unguarded_low_visibility_page_stays_unreliable(self, tmp_path):
        # Without the guarded flag the near-zero heuristic still fires.
        _write_inventory(
            tmp_path,
            {"MysteryPage": {"elements": _page_elements(10, 0)}},
        )
        report = compute_census_reliability(tmp_path)
        assert report["pages"]["MysteryPage"]["unreliable"] is True
        assert report["pages"]["MysteryPage"]["guarded"] is False
        assert report["unreliable_pages"] == ["MysteryPage"]
        assert report["guarded_pages"] == []

    def test_guarded_page_without_elements_still_reported(self, tmp_path):
        # A guard screen has no page UI — even with zero probed elements
        # the page must appear in the report (as guarded, never unreliable).
        _write_inventory(
            tmp_path,
            {"DictionaryPage": {"guarded": True, "elements": {}}},
        )
        report = compute_census_reliability(tmp_path)
        assert report["guarded_pages"] == ["DictionaryPage"]
        assert report["pages"]["DictionaryPage"]["unreliable"] is False

    def test_guarded_menu_label_mapping(self, tmp_path):
        # Both route name AND menu label are returned so callers keyed on
        # either convention can membership-test (same as unreliable pages).
        _write_inventory(
            tmp_path,
            {"DictionaryPage": {"guarded": True, "elements": {}}},
        )
        (tmp_path / "route_to_menu.json").write_text(
            json.dumps({
                "entries": [
                    {"page_name": "DictionaryPage",
                     "menu_label": "⚙️Configuration"},
                ],
            }),
            encoding="utf-8",
        )
        excluded = compute_unreliable_pages(tmp_path)
        assert "DictionaryPage" in excluded
        assert "⚙️Configuration" in excluded

    def test_compute_unreliable_pages_unions_guarded(self, tmp_path):
        _write_inventory(
            tmp_path,
            {
                "LowPage": {"elements": _page_elements(10, 0)},
                "GuardedPage": {"guarded": True, "elements": {}},
            },
        )
        excluded = compute_unreliable_pages(tmp_path)
        assert excluded == {"LowPage", "GuardedPage"}

    def test_audit_report_carries_guarded_fields(self, tmp_path):
        _write_inventory(
            tmp_path,
            {"DictionaryPage": {"guarded": True, "elements": {}}},
        )
        report = audit_census_reliability(tmp_path, project="dealforce")
        artifact = tmp_path / "census_reliability_report.json"
        data = json.loads(artifact.read_text(encoding="utf-8"))
        assert data["guarded_pages"] == ["DictionaryPage"]
        assert data["guarded_count"] == 1
        assert data["unreliable_count"] == 0
        assert report is not None and report["guarded_count"] == 1


class TestCensusGuardScreenDetection:
    """census_probe._detect_guard_screen — text-presence detection logic."""

    @staticmethod
    def _fake_page(body_text: str):
        class _FakeLocator:
            async def inner_text(self, timeout=None):
                return body_text

        class _FakePage:
            def locator(self, selector):
                return _FakeLocator()

        return _FakePage()

    def _guard_map(self):
        return {"DictionaryPage": {"guard_title": "No access to Configuration"}}

    def test_guard_detected_when_title_in_body(self):
        from semantic_harness._12_runtime_probe.census_probe import (
            _detect_guard_screen,
        )
        page = self._fake_page(
            "sidebar | No access to Configuration | Go back")
        result = asyncio.run(_detect_guard_screen(
            page, "DictionaryPage", self._guard_map()))
        assert result == {"guarded": True,
                          "guard_title": "No access to Configuration"}

    def test_no_guard_when_title_absent(self):
        from semantic_harness._12_runtime_probe.census_probe import (
            _detect_guard_screen,
        )
        page = self._fake_page("TaskBoards | Track and manage presales tasks")
        result = asyncio.run(_detect_guard_screen(
            page, "DictionaryPage", self._guard_map()))
        assert result == {}

    def test_no_guard_when_page_not_in_map(self):
        from semantic_harness._12_runtime_probe.census_probe import (
            _detect_guard_screen,
        )
        page = self._fake_page("No access to Configuration")
        result = asyncio.run(_detect_guard_screen(
            page, "TaskBoardPage", self._guard_map()))
        assert result == {}


class TestSupervisionGateAudit:
    @staticmethod
    def _gate_report(checks):
        return {"checks": checks}

    def test_over_strict_check_is_flagged(self, tmp_path):
        # Incident replay: Check 7 rejected 97/221 (44%) — must be flagged.
        report = audit_supervision_gate(
            output_dir=tmp_path,
            pre_gate_count=221,
            report_dict=self._gate_report([
                {
                    "check_name": "check_7_english_only",
                    "passed": False,
                    "severity": "reject",
                    "failed_cases": [f"case_{i} (non-ascii)" for i in range(97)],
                },
                {
                    "check_name": "check_4_min_step_count",
                    "passed": True,
                    "severity": "reject",
                    "failed_cases": [],
                },
            ]),
            rejected_cases=[{"case_name": f"case_{i}"} for i in range(97)],
            project="dealforce",
        )
        assert report["audit_verdict"] == "over_strict_suspected"
        assert "check_7_english_only" in report["suspect_checks"]
        stats = next(
            c for c in report["checks"] if c["check"] == "check_7_english_only"
        )
        assert stats["potential_over_strict"] is True
        assert stats["reject_rate"] > 0.25
        assert report["rejected_count"] == 97
        assert report["total_loss_rate"] > 0.4

    def test_absolute_threshold_flags_high_volume(self, tmp_path):
        # 30/200 = 15% (below rate threshold) but >= 30 absolute cases.
        report = audit_supervision_gate(
            output_dir=tmp_path,
            pre_gate_count=200,
            report_dict=self._gate_report([
                {
                    "check_name": "check_x",
                    "passed": False,
                    "severity": "reject",
                    "failed_cases": [f"case_{i}" for i in range(30)],
                },
            ]),
        )
        assert report["audit_verdict"] == "over_strict_suspected"

    def test_normal_gate_passes_audit(self, tmp_path):
        report = audit_supervision_gate(
            output_dir=tmp_path,
            pre_gate_count=221,
            report_dict=self._gate_report([
                {
                    "check_name": "check_4_min_step_count",
                    "passed": False,
                    "severity": "reject",
                    "failed_cases": [f"case_{i}" for i in range(3)],
                },
            ]),
            rejected_cases=[{"case_name": f"case_{i}"} for i in range(3)],
        )
        assert report["audit_verdict"] == "normal"
        assert report["suspect_checks"] == []

    def test_warn_severity_checks_are_ignored(self, tmp_path):
        report = audit_supervision_gate(
            output_dir=tmp_path,
            pre_gate_count=100,
            report_dict=self._gate_report([
                {
                    "check_name": "check_11_page_coverage",
                    "passed": False,
                    "severity": "warn",
                    "failed_cases": [f"case_{i}" for i in range(80)],
                },
            ]),
        )
        assert report["audit_verdict"] == "normal"

    def test_report_artifact_written(self, tmp_path):
        audit_supervision_gate(
            output_dir=tmp_path,
            pre_gate_count=10,
            report_dict=self._gate_report([]),
        )
        artifact = tmp_path / "supervision_gate_audit.json"
        assert artifact.is_file()
        data = json.loads(artifact.read_text(encoding="utf-8"))
        assert data["pre_gate_count"] == 10

    def test_none_report_dict_returns_none(self, tmp_path):
        assert audit_supervision_gate(tmp_path, 10, None) is None


class TestCensusGuardDelegation:
    def test_element_case_builder_delegates_to_shared_rule(self, tmp_path, monkeypatch):
        """The fail-open guard and the audit report share ONE rule."""
        from semantic_harness._60_generator import element_case_builder

        harness_root = (
            Path(element_case_builder.__file__).resolve()
            .parent.parent.parent.parent / "notes"
        )
        project = "_test_delegation_proj"
        harness_dir = harness_root / project / "harness"
        _write_inventory(
            harness_dir,
            {"ReferencePage": {"elements": _page_elements(21, 0)}},
        )
        try:
            monkeypatch.setattr(
                element_case_builder, "_CENSUS_UNRELIABLE_PAGES_CACHE", {},
            )
            guard_pages = element_case_builder.census_unreliable_pages(project)
            audit_pages = set(compute_unreliable_pages(harness_dir))
            assert guard_pages == audit_pages
            assert "ReferencePage" in guard_pages
        finally:
            import shutil

            shutil.rmtree(harness_root / project, ignore_errors=True)
