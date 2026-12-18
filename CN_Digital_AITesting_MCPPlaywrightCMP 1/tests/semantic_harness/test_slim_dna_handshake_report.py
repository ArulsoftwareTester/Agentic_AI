"""Unit tests for slim_dna_handshake_report.py.

Validates the maintenance script that rewrites an existing oversized
dna_handshake_report.json in place, replacing full script source strings
with a compact summary (script_length + sha1 + 200-char preview).

Covers:
  1. Slimming a report with full 'script' fields → compact form
  2. Idempotency — re-running on an already-slim report is a no-op
  3. Dry-run mode reports correct stats without writing
  4. Reports with no 'script' keys (already compact) are skipped
  5. Field preservation — non-script fields (context, action, error) untouched
"""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any, Dict

import pytest

from semantic_harness._65_dryrun.slim_dna_handshake_report import (
    slim_report,
    _slim_script_dict,
)


def _make_script_dict(source: str, action: str = "click") -> Dict[str, Any]:
    """Build a script_results dict in the OLD (pre-fix) format with full source."""
    return {
        "script": source,
        "context": "page",
        "action": action,
        "target_type": "button",
        "used_registered_builder": True,
        "template_gap_detected": False,
        "error": "",
    }


def _make_report_with_full_scripts() -> Dict[str, Any]:
    """Build a minimal report with 2 cases × 2 steps, full scripts embedded."""
    return {
        "total_cases": 2,
        "cases_with_scripts": 2,
        "case_results": [
            {
                "case_name": "Case A",
                "page": "Home",
                "script_results": {
                    1: _make_script_dict("print('A1')\n" * 50, action="click"),
                    2: _make_script_dict("print('A2')\n" * 50, action="verify"),
                },
            },
            {
                "case_name": "Case B",
                "page": "Library",
                "script_results": {
                    1: _make_script_dict("print('B1')\n" * 50, action="fill"),
                },
            },
        ],
    }


class TestSlimScriptDict:
    """Unit tests for _slim_script_dict — the per-step transformation."""

    def test_replaces_script_with_compact_summary(self):
        d = _make_script_dict("print('hi')\n" * 10)
        modified = _slim_script_dict(d)
        assert modified is True
        # script removed
        assert "script" not in d
        # compact summary present
        assert d["script_length"] == len("print('hi')\n" * 10)
        expected_sha1 = hashlib.sha1(
            ("print('hi')\n" * 10).encode("utf-8")
        ).hexdigest()
        assert d["script_sha1"] == expected_sha1
        assert d["script_preview"] == ("print('hi')\n" * 10)[:200]
        # non-script fields preserved
        assert d["context"] == "page"
        assert d["action"] == "click"
        assert d["target_type"] == "button"

    def test_empty_script_yields_empty_summary(self):
        d = _make_script_dict("")
        _slim_script_dict(d)
        assert d["script_length"] == 0
        assert d["script_sha1"] == ""
        assert d["script_preview"] == ""

    def test_already_compact_dict_not_modified(self):
        """Idempotency: a dict without 'script' key is not touched."""
        d = {
            "script_length": 100,
            "script_sha1": "abc",
            "script_preview": "...",
            "action": "click",
        }
        modified = _slim_script_dict(d)
        assert modified is False


class TestSlimReport:
    """End-to-end tests for slim_report() on a JSON file."""

    def test_slims_report_in_place(self, tmp_path: Path):
        """Full report is slimmed — script source replaced with summary."""
        report_data = _make_report_with_full_scripts()
        report_path = tmp_path / "dna_handshake_report.json"
        report_path.write_text(
            json.dumps(report_data, indent=2), encoding="utf-8"
        )
        original_size = report_path.stat().st_size

        stats = slim_report(report_path, dry_run=False)

        # 3 scripts slimmed (2 + 1)
        assert stats["scripts_slimmed"] == 3
        assert stats["cases_processed"] == 2
        # Size should be smaller
        assert stats["slimmed_bytes"] < original_size
        assert report_path.stat().st_size == stats["slimmed_bytes"]

        # Verify content — no 'script' key remains in any script_results
        slimmed = json.loads(report_path.read_text(encoding="utf-8"))
        for case in slimmed["case_results"]:
            for step_dict in case["script_results"].values():
                assert "script" not in step_dict
                assert "script_length" in step_dict
                assert "script_sha1" in step_dict
                assert "script_preview" in step_dict

    def test_idempotent_second_run_is_noop(self, tmp_path: Path):
        """Running slim on an already-slim report does nothing."""
        report_data = _make_report_with_full_scripts()
        report_path = tmp_path / "dna_handshake_report.json"
        report_path.write_text(
            json.dumps(report_data, indent=2), encoding="utf-8"
        )
        # First pass — slim
        slim_report(report_path, dry_run=False)
        first_pass_size = report_path.stat().st_size
        # Second pass — should be no-op (0 scripts slimmed)
        stats = slim_report(report_path, dry_run=False)
        assert stats["scripts_slimmed"] == 0
        assert report_path.stat().st_size == first_pass_size

    def test_dry_run_does_not_write(self, tmp_path: Path):
        """Dry-run mode reports stats without modifying the file."""
        report_data = _make_report_with_full_scripts()
        report_path = tmp_path / "dna_handshake_report.json"
        report_path.write_text(
            json.dumps(report_data, indent=2), encoding="utf-8"
        )
        original_size = report_path.stat().st_size
        original_content = report_path.read_text(encoding="utf-8")

        stats = slim_report(report_path, dry_run=True)

        assert stats["scripts_slimmed"] == 3
        # File NOT modified
        assert report_path.stat().st_size == original_size
        assert report_path.read_text(encoding="utf-8") == original_content

    def test_field_preservation(self, tmp_path: Path):
        """Non-script fields (context, action, target_type, error, etc.)
        are preserved unchanged after slimming."""
        report_data = _make_report_with_full_scripts()
        report_path = tmp_path / "dna_handshake_report.json"
        report_path.write_text(
            json.dumps(report_data, indent=2), encoding="utf-8"
        )
        slim_report(report_path, dry_run=False)
        slimmed = json.loads(report_path.read_text(encoding="utf-8"))
        case_a = slimmed["case_results"][0]
        # JSON serialization converts int keys (1) to strings ("1").
        # Pick the first step dict regardless of its key.
        step1 = next(iter(case_a["script_results"].values()))
        # All original non-script fields preserved
        assert step1["context"] == "page"
        assert step1["action"] == "click"
        assert step1["target_type"] == "button"
        assert step1["used_registered_builder"] is True
        assert step1["template_gap_detected"] is False
        assert step1["error"] == ""

    def test_missing_file_raises_filenotfound(self, tmp_path: Path):
        """Missing report file raises FileNotFoundError."""
        with pytest.raises(FileNotFoundError):
            slim_report(tmp_path / "nonexistent.json")

    def test_report_with_no_case_results(self, tmp_path: Path):
        """Report without 'case_results' list is handled gracefully."""
        report_path = tmp_path / "dna_handshake_report.json"
        report_path.write_text(
            json.dumps({"total_cases": 0}, indent=2), encoding="utf-8"
        )
        stats = slim_report(report_path, dry_run=False)
        assert stats["scripts_slimmed"] == 0
        assert stats["cases_processed"] == 0
