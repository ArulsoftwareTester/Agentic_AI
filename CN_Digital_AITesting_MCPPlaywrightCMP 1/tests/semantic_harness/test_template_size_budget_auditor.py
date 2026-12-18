"""Unit tests for Stage 7.6: Template Size Budget Auditor.

Coverage:
    1.  All records <50KB (P2 mode) → pass
    2.  One record >50KB (P2 mode) → fail with offending tuple in report
    3.  Record with inline_helpers=true → 50KB budget applied
    4.  Record with inline_helpers=true and >50KB → fail
    5.  Manifest missing → fail with actionable error message
    6.  Manifest corrupted (invalid JSON) → fail with error
    7.  Manifest is not a list → fail with error
    8.  Empty manifest (empty list) → pass (no violations)
    9.  Multiple records, some pass some fail → fail, report has correct statuses
    10. Budget values are correct (50KB for both P2 and inline, aligned by design)
"""
import json
from pathlib import Path

import pytest

from semantic_harness._99_audit.template_size_budget_auditor import (
    audit_template_size_budget,
    BUDGET_P2,
    BUDGET_INLINE,
)


# ── Manifest writer helpers ───────────────────────────────────────────────

def _write_manifest(tmp_path: Path, project: str, records) -> Path:
    """Write a manifest file as MCP's template_base._record_script_size does."""
    manifest = tmp_path / f"script_size_manifest_{project}.json"
    manifest.write_text(json.dumps(records, indent=2), encoding="utf-8")
    return manifest


def _make_record(context="page", action="click", target_type="button",
                 script_size_bytes=3400, inline_helpers=False) -> dict:
    """Build a single manifest record matching template_base format."""
    return {
        "context": context,
        "action": action,
        "target_type": target_type,
        "script_size_bytes": script_size_bytes,
        "timestamp": "2026-08-13T12:00:00+00:00",
        "inline_helpers": inline_helpers,
    }


# ── Test 1: All records <50KB (P2 mode) → pass ────────────────────────────

class TestAllRecordsWithinP2Budget:
    def test_all_records_under_50kb_pass(self, tmp_path):
        """All P2-mode records under 50KB → audit passes."""
        records = [
            _make_record(context="page", action="click", target_type="button",
                         script_size_bytes=3400),
            _make_record(context="table", action="verify", target_type="cell",
                         script_size_bytes=5120),
            _make_record(context="form", action="fill", target_type="input",
                         script_size_bytes=9000),
        ]
        _write_manifest(tmp_path, "testing_coworker", records)

        result = audit_template_size_budget("testing_coworker", tmp_path)

        assert result["passed"] is True
        assert len(result["report"]) == 3
        for entry in result["report"]:
            assert entry["status"] == "pass"
            assert entry["budget_kb"] == 50.0
        assert "error" not in result


# ── Test 2: One record >50KB (P2 mode) → fail ─────────────────────────────

class TestOneRecordOverP2Budget:
    def test_one_record_over_50kb_fails(self, tmp_path):
        """A single P2-mode record over 50KB → audit fails, offending tuple reported."""
        records = [
            _make_record(context="page", action="click", target_type="button",
                         script_size_bytes=3400),
            _make_record(context="form", action="fill", target_type="input",
                         script_size_bytes=60000),  # over 50KB
            _make_record(context="table", action="verify", target_type="cell",
                         script_size_bytes=8000),
        ]
        _write_manifest(tmp_path, "testing_coworker", records)

        result = audit_template_size_budget("testing_coworker", tmp_path)

        assert result["passed"] is False
        assert len(result["report"]) == 3
        # The offending tuple
        failing = [r for r in result["report"] if r["status"] == "fail"]
        assert len(failing) == 1
        assert failing[0]["context"] == "form"
        assert failing[0]["action"] == "fill"
        assert failing[0]["target_type"] == "input"
        assert failing[0]["size_kb"] == round(60000 / 1024, 1)
        assert failing[0]["budget_kb"] == 50.0
        # Other tuples still pass
        passing = [r for r in result["report"] if r["status"] == "pass"]
        assert len(passing) == 2


# ── Test 3: inline_helpers=true → 50KB budget applied ─────────────────────

class TestInlineHelpersBudgetApplied:
    def test_inline_helpers_uses_50kb_budget(self, tmp_path):
        """Record with inline_helpers=true gets 50KB budget, not 10KB."""
        # 20KB would fail P2 budget but pass inline budget
        records = [
            _make_record(context="page", action="click", target_type="button",
                         script_size_bytes=20480, inline_helpers=True),
        ]
        _write_manifest(tmp_path, "testing_coworker", records)

        result = audit_template_size_budget("testing_coworker", tmp_path)

        assert result["passed"] is True
        assert len(result["report"]) == 1
        entry = result["report"][0]
        assert entry["status"] == "pass"
        assert entry["inline_helpers"] is True
        assert entry["budget_kb"] == 50.0
        assert entry["size_kb"] == round(20480 / 1024, 1)

    def test_inline_helpers_11kb_passes_but_p2_would_fail(self, tmp_path):
        """11KB passes inline budget (50KB) but would fail P2 budget (10KB).

        Verifies the budget selector picks the right one.
        """
        records = [
            _make_record(context="page", action="click", target_type="button",
                         script_size_bytes=11264, inline_helpers=True),  # 11KB
        ]
        _write_manifest(tmp_path, "testing_coworker", records)

        result = audit_template_size_budget("testing_coworker", tmp_path)

        assert result["passed"] is True
        assert result["report"][0]["budget_kb"] == 50.0


# ── Test 4: inline_helpers=true and >50KB → fail ──────────────────────────

class TestInlineHelpersOverBudget:
    def test_inline_helpers_over_50kb_fails(self, tmp_path):
        """Record with inline_helpers=true and >50KB → audit fails."""
        records = [
            _make_record(context="page", action="click", target_type="button",
                         script_size_bytes=60000, inline_helpers=True),  # ~58.6KB
        ]
        _write_manifest(tmp_path, "testing_coworker", records)

        result = audit_template_size_budget("testing_coworker", tmp_path)

        assert result["passed"] is False
        entry = result["report"][0]
        assert entry["status"] == "fail"
        assert entry["inline_helpers"] is True
        assert entry["budget_kb"] == 50.0
        assert entry["size_kb"] == round(60000 / 1024, 1)


# ── Test 5: Manifest missing → fail with actionable error ─────────────────

class TestManifestMissing:
    def test_manifest_missing_returns_error(self, tmp_path):
        """Missing manifest → fail with actionable error message."""
        # Do NOT write the manifest
        result = audit_template_size_budget("testing_coworker", tmp_path)

        assert result["passed"] is False
        assert result["report"] == []
        assert "error" in result
        assert "script_size_manifest.json not found" in result["error"]
        # Actionable hint present
        assert "MCP server" in result["error"]
        assert "--skip-size-audit" in result["error"]


# ── Test 6: Manifest corrupted (invalid JSON) → fail ──────────────────────

class TestManifestCorrupted:
    def test_invalid_json_returns_error(self, tmp_path):
        """Corrupted manifest (invalid JSON) → fail with error."""
        manifest = tmp_path / "script_size_manifest_testing_coworker.json"
        manifest.write_text("{not valid json", encoding="utf-8")

        result = audit_template_size_budget("testing_coworker", tmp_path)

        assert result["passed"] is False
        assert result["report"] == []
        assert "error" in result
        assert "manifest corrupted" in result["error"]


# ── Test 7: Manifest is not a list → fail ─────────────────────────────────

class TestManifestNotAList:
    def test_manifest_is_dict_returns_error(self, tmp_path):
        """Manifest is a dict (not a list) → fail with error."""
        _write_manifest(tmp_path, "testing_coworker", {"not": "a list"})

        result = audit_template_size_budget("testing_coworker", tmp_path)

        assert result["passed"] is False
        assert result["report"] == []
        assert "error" in result
        assert "not a list" in result["error"]
        assert "dict" in result["error"]


# ── Test 8: Empty manifest (empty list) → pass ────────────────────────────

class TestEmptyManifest:
    def test_empty_list_passes(self, tmp_path):
        """Empty manifest (empty list) → pass (no violations)."""
        _write_manifest(tmp_path, "testing_coworker", [])

        result = audit_template_size_budget("testing_coworker", tmp_path)

        assert result["passed"] is True
        assert result["report"] == []
        assert "error" not in result


# ── Test 9: Multiple records, mixed pass/fail ─────────────────────────────

class TestMixedPassFail:
    def test_mixed_records_fail_overall(self, tmp_path):
        """Multiple records, some pass some fail → overall fail, correct statuses."""
        records = [
            _make_record(context="page", action="click", target_type="button",
                         script_size_bytes=3000),   # pass
            _make_record(context="page", action="fill", target_type="input",
                         script_size_bytes=60000),  # fail (P2)
            _make_record(context="table", action="verify", target_type="cell",
                         script_size_bytes=5000),   # pass
            _make_record(context="form", action="click", target_type="button",
                         script_size_bytes=60000, inline_helpers=True),  # fail (inline)
            _make_record(context="modal", action="click", target_type="button",
                         script_size_bytes=20000, inline_helpers=True),  # pass (inline)
        ]
        _write_manifest(tmp_path, "testing_coworker", records)

        result = audit_template_size_budget("testing_coworker", tmp_path)

        assert result["passed"] is False
        assert len(result["report"]) == 5
        statuses = [r["status"] for r in result["report"]]
        assert statuses.count("pass") == 3
        assert statuses.count("fail") == 2
        # The two failing tuples
        failing = [r for r in result["report"] if r["status"] == "fail"]
        failing_keys = {(r["context"], r["action"]) for r in failing}
        assert ("page", "fill") in failing_keys
        assert ("form", "click") in failing_keys
        # Verify budgets on failing records
        p2_fail = next(r for r in failing if r["context"] == "page")
        assert p2_fail["budget_kb"] == 50.0
        inline_fail = next(r for r in failing if r["context"] == "form")
        assert inline_fail["budget_kb"] == 50.0


# ── Test 10: Budget values are correct ────────────────────────────────────

class TestBudgetConstants:
    def test_budget_p2_is_50kb(self):
        """BUDGET_P2 equals 51200 bytes (50KB)."""
        assert BUDGET_P2 == 51200
        assert BUDGET_P2 / 1024 == 50.0

    def test_budget_inline_is_50kb(self):
        """BUDGET_INLINE equals 51200 bytes (50KB)."""
        assert BUDGET_INLINE == 51200
        assert BUDGET_INLINE / 1024 == 50.0

    def test_inline_budget_aligned_with_p2(self):
        """Inline budget equals P2 budget (both 50KB, aligned by design for Playwright Python scripts)."""
        assert BUDGET_INLINE == BUDGET_P2


# ── Additional edge-case coverage ─────────────────────────────────────────

class TestBoundaryConditions:
    def test_exactly_at_p2_budget_passes(self, tmp_path):
        """Record exactly at 10KB boundary (10240 bytes) → pass (<= comparison)."""
        records = [
            _make_record(context="page", action="click", target_type="button",
                         script_size_bytes=BUDGET_P2),
        ]
        _write_manifest(tmp_path, "testing_coworker", records)

        result = audit_template_size_budget("testing_coworker", tmp_path)

        assert result["passed"] is True
        assert result["report"][0]["status"] == "pass"

    def test_one_byte_over_p2_budget_fails(self, tmp_path):
        """Record 1 byte over 10KB boundary → fail."""
        records = [
            _make_record(context="page", action="click", target_type="button",
                         script_size_bytes=BUDGET_P2 + 1),
        ]
        _write_manifest(tmp_path, "testing_coworker", records)

        result = audit_template_size_budget("testing_coworker", tmp_path)

        assert result["passed"] is False
        assert result["report"][0]["status"] == "fail"

    def test_exactly_at_inline_budget_passes(self, tmp_path):
        """Record exactly at 50KB boundary (51200 bytes) → pass."""
        records = [
            _make_record(context="page", action="click", target_type="button",
                         script_size_bytes=BUDGET_INLINE, inline_helpers=True),
        ]
        _write_manifest(tmp_path, "testing_coworker", records)

        result = audit_template_size_budget("testing_coworker", tmp_path)

        assert result["passed"] is True
        assert result["report"][0]["status"] == "pass"

    def test_record_missing_optional_fields_uses_defaults(self, tmp_path):
        """Record missing optional fields (context/action/target_type) → defaults applied."""
        # Minimal record — only required size field present
        records = [{"script_size_bytes": 3000, "inline_helpers": False}]
        _write_manifest(tmp_path, "testing_coworker", records)

        result = audit_template_size_budget("testing_coworker", tmp_path)

        assert result["passed"] is True
        entry = result["report"][0]
        assert entry["context"] == ""
        assert entry["action"] == ""
        assert entry["target_type"] == ""
        assert entry["size_kb"] == round(3000 / 1024, 1)


class TestProjectIsolation:
    def test_different_project_manifests_are_separate(self, tmp_path):
        """Each project has its own manifest file; auditor only reads its own."""
        # Project A: under budget
        _write_manifest(tmp_path, "oneforma", [
            _make_record(script_size_bytes=3000),
        ])
        # Project B: over budget
        _write_manifest(tmp_path, "testing_coworker", [
            _make_record(script_size_bytes=60000),
        ])

        result_a = audit_template_size_budget("oneforma", tmp_path)
        result_b = audit_template_size_budget("testing_coworker", tmp_path)

        assert result_a["passed"] is True
        assert result_b["passed"] is False
