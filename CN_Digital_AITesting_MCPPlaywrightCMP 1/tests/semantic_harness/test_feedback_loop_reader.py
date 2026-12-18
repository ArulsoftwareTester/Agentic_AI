"""Unit tests for ``_00_common/feedback_loop_reader.py`` (Task 5 SubTask 5.3).

Verifies the L2 feedback-loop reader closes runtime -> harness feedback
rupture per spec ``consistency-e2e-closure`` v1.2 Phase 6.5:

  Scenario 1: report file missing -> ``load_failure_patterns`` returns ``[]``
              + emits ``no failure_classification_report.json found`` INFO.

  Scenario 2: report exists, no high-failure pattern (rate <= threshold)
              -> returns the list + emits ``failure_patterns_count=N`` INFO
              + emits NO ``avoiding pattern`` warning.

  Scenario 3: report exists with a pattern whose ``failure_rate=0.8``
              -> returns the list + emits ``failure_patterns_count=N`` INFO
              + emits ``avoiding pattern: <context>/<action>`` WARNING.

Bonus coverage:
  - Backend-shape entries (``failure_category`` instead of ``failure_rate``)
    trigger avoid warnings (rate defaults to 1.0 for failure records).
  - Invalid JSON returns ``[]`` (non-blocking).
  - ``find_failure_classification_report`` honors the
    ``notes/<project>/harness/`` canonical path + the fallback path.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, List

import pytest

from semantic_harness._00_common import feedback_loop_reader
from semantic_harness._00_common.feedback_loop_reader import (
    FEEDBACK_LOOP_LOG_PREFIX,
    emit_avoid_warnings,
    find_failure_classification_report,
    get_high_failure_patterns,
    load_failure_patterns,
)


# ── Fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture
def notes_root(tmp_path: Path) -> Path:
    """Build a bare ``notes/`` root under tmp_path (no project subdir yet).

    Tests create ``notes/<project>/harness/failure_classification_report.json``
    on demand to exercise each scenario. Returns the ``notes/`` directory
    so helpers can be invoked with ``notes_root=...`` (no monkey-patching
    of ``_REPO_ROOT`` needed).
    """
    nr = tmp_path / "notes"
    nr.mkdir(parents=True, exist_ok=True)
    return nr


@pytest.fixture
def captured_logs(caplog: pytest.LogCaptureFixture) -> Dict[str, List[str]]:
    """Capture log records by level. Returns dict with ``info`` + ``warning``."""
    caplog.set_level(logging.INFO, logger="semantic_harness._00_common.feedback_loop_reader")
    return {"info": [], "warning": []}


@pytest.fixture(autouse=True)
def _wire_caplog(captured_logs, caplog):  # noqa: ANN001 -- pytest fixture
    """Push each record's message into captured_logs by level."""
    records_info = captured_logs["info"]
    records_warning = captured_logs["warning"]

    class _Handler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            msg = record.getMessage()
            if record.levelno >= logging.WARNING:
                records_warning.append(msg)
            elif record.levelno >= logging.INFO:
                records_info.append(msg)

    logger = logging.getLogger("semantic_harness._00_common.feedback_loop_reader")
    handler = _Handler(level=logging.INFO)
    logger.addHandler(handler)
    yield
    logger.removeHandler(handler)


def _write_report(notes_root: Path, project: str, payload: Any) -> Path:
    """Write ``failure_classification_report.json`` under the canonical path.

    Canonical path: ``notes/<project>/harness/failure_classification_report.json``
    — matches ``OrchestratorResultService.WriteFailureClassificationReport``.
    """
    report_dir = notes_root / project / "harness"
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / "failure_classification_report.json"
    report_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return report_path


# ── Scenario 1: file missing -> [] + not-found INFO ─────────────────────────


def test_load_failure_patterns_returns_empty_when_file_missing(
    notes_root: Path,
    captured_logs: Dict[str, List[str]],
) -> None:
    """Spec scenario 1: file does not exist -> ``[]`` + not-found INFO log."""
    patterns = load_failure_patterns("myproj", notes_root=notes_root)

    assert patterns == []
    assert any(
        FEEDBACK_LOOP_LOG_PREFIX in line
        and "no failure_classification_report.json found" in line
        and "project=myproj" in line
        for line in captured_logs["info"]
    ), f"expected not-found INFO, got: {captured_logs['info']!r}"
    assert not captured_logs["warning"], (
        f"no warnings expected when file missing, got: {captured_logs['warning']!r}"
    )


def test_find_failure_classification_report_returns_none_when_missing(
    notes_root: Path,
) -> None:
    """``find_failure_classification_report`` returns ``None`` if file missing."""
    assert find_failure_classification_report("myproj", notes_root=notes_root) is None


# ── Scenario 2: report exists, no high-failure pattern ──────────────────────


def test_load_failure_patterns_logs_count_and_no_warning_when_all_low(
    notes_root: Path,
    captured_logs: Dict[str, List[str]],
) -> None:
    """Spec scenario 2: patterns exist but failure_rate <= threshold -> no avoid warnings."""
    payload = [
        {"context": "Library/Form", "action": "click Save", "failure_rate": 0.1},
        {"context": "Library/Table", "action": "select row", "failure_rate": 0.4},
    ]
    _write_report(notes_root, "myproj", payload)

    patterns = load_failure_patterns("myproj", notes_root=notes_root)

    assert len(patterns) == 2
    assert any(
        FEEDBACK_LOOP_LOG_PREFIX in line
        and "read failure_classification_report.json" in line
        and "failure_patterns_count=2" in line
        for line in captured_logs["info"]
    ), f"expected read-count INFO, got: {captured_logs['info']!r}"

    high = get_high_failure_patterns(patterns)
    assert high == [], (
        f"no high-failure patterns expected with threshold=0.5, got: {high!r}"
    )
    # Emit is a no-op for empty list — but exercise it to prove safety.
    emit_avoid_warnings(high)
    assert not captured_logs["warning"], (
        f"no avoiding warnings expected, got: {captured_logs['warning']!r}"
    )


# ── Scenario 3: report exists, one pattern failure_rate=0.8 -> avoid warn ──


def test_load_failure_patterns_emits_avoid_warning_when_high_failure_rate(
    notes_root: Path,
    captured_logs: Dict[str, List[str]],
) -> None:
    """Spec scenario 3: pattern with failure_rate=0.8 -> avoiding-pattern WARNING."""
    payload = [
        {"context": "Library/Form", "action": "click Save", "failure_rate": 0.1},
        {"context": "Account/Table", "action": "select first row", "failure_rate": 0.8},
    ]
    _write_report(notes_root, "myproj", payload)

    patterns = load_failure_patterns("myproj", notes_root=notes_root)

    assert len(patterns) == 2
    assert any(
        "failure_patterns_count=2" in line
        and "read failure_classification_report.json" in line
        for line in captured_logs["info"]
    ), f"expected read-count INFO, got: {captured_logs['info']!r}"

    high = get_high_failure_patterns(patterns)
    assert len(high) == 1, f"exactly one high-failure pattern expected, got: {high!r}"
    assert high[0]["context"] == "Account/Table"
    assert high[0]["action"] == "select first row"

    emit_avoid_warnings(high)
    assert any(
        FEEDBACK_LOOP_LOG_PREFIX in line
        and "avoiding pattern: Account/Table/select first row" in line
        for line in captured_logs["warning"]
    ), f"expected avoiding-pattern WARNING, got: {captured_logs['warning']!r}"


# ── Bonus: backend-shape entries (failure_category, no failure_rate) ────────


def test_backend_shape_entries_trigger_avoid_warnings(
    notes_root: Path,
    captured_logs: Dict[str, List[str]],
) -> None:
    """Backend-shape entries (no failure_rate, has failure_category) trigger warnings.

    Verifies the reader tolerates the real backend schema (entries with
    ``case_id`` / ``failure_category`` / ``root_cause`` / ``failed_step`` /
    ``error_message`` etc.) AND treats each entry as a real failure so the
    avoid warning surfaces the failure mode (rate defaults to 1.0).
    """
    payload = [
        {
            "case_id": "1001",
            "run_guid": "abc-123",
            "failure_category": "EXEC",
            "root_cause": "Step 3 failed: element not found",
            "failed_step": 3,
            "error_message": "TimeoutError: ...",
            "run_batch_guid": "batch-xyz",
            "recorded_at": "2026-08-17T12:00:00Z",
        },
    ]
    _write_report(notes_root, "myproj", payload)

    patterns = load_failure_patterns("myproj", notes_root=notes_root)
    assert len(patterns) == 1

    high = get_high_failure_patterns(patterns)
    assert len(high) == 1, (
        f"backend-shape entry should be treated as high-failure (rate=1.0), got: {high!r}"
    )

    emit_avoid_warnings(high)
    assert any(
        "avoiding pattern: EXEC/Step 3 failed: element not found" in line
        for line in captured_logs["warning"]
    ), f"expected avoiding-pattern WARNING mapping to failure_category/root_cause, got: {captured_logs['warning']!r}"


# ── Bonus: invalid JSON -> [] (non-blocking) ────────────────────────────────


def test_load_failure_patterns_returns_empty_on_invalid_json(
    notes_root: Path,
    captured_logs: Dict[str, List[str]],
) -> None:
    """Invalid JSON -> ``[]`` + warning log (non-blocking)."""
    report_dir = notes_root / "myproj" / "harness"
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "failure_classification_report.json").write_text(
        "{not valid json",
        encoding="utf-8",
    )

    patterns = load_failure_patterns("myproj", notes_root=notes_root)
    assert patterns == []
    assert any(
        FEEDBACK_LOOP_LOG_PREFIX in line and "failed to read" in line
        for line in captured_logs["warning"]
    ), f"expected failed-to-read warning, got: {captured_logs['warning']!r}"


# ── Bonus: dict-with-patterns shape tolerated ───────────────────────────────


def test_load_failure_patterns_tolerates_dict_with_patterns_key(
    notes_root: Path,
) -> None:
    """Dict shape with ``patterns`` key is unpacked (tolerates alternative schema)."""
    payload = {
        "project": "myproj",
        "patterns": [
            {"context": "X", "action": "Y", "failure_rate": 0.9},
        ],
    }
    _write_report(notes_root, "myproj", payload)

    patterns = load_failure_patterns("myproj", notes_root=notes_root)
    assert len(patterns) == 1
    high = get_high_failure_patterns(patterns)
    assert len(high) == 1


# ── Bonus: find_… honors canonical + fallback paths ────────────────────────


def test_find_failure_classification_report_honors_canonical_harness_path(
    notes_root: Path,
) -> None:
    """Canonical path ``notes/<project>/harness/…`` is found first."""
    payload = [{"context": "X", "action": "Y"}]
    canonical = _write_report(notes_root, "myproj", payload)
    found = find_failure_classification_report("myproj", notes_root=notes_root)
    assert found == canonical


def test_find_failure_classification_report_falls_back_to_project_root(
    notes_root: Path,
) -> None:
    """Fallback path ``notes/<project>/failure_classification_report.json`` is found."""
    project_dir = notes_root / "myproj"
    project_dir.mkdir(parents=True, exist_ok=True)
    fallback = project_dir / "failure_classification_report.json"
    fallback.write_text("[]", encoding="utf-8")

    found = find_failure_classification_report("myproj", notes_root=notes_root)
    assert found == fallback
