"""Unit tests for ``_60_generator/feedback_loop_strategy_adjuster.py``.

Spec: consistency-e2e-closure v1.3 Phase 6.5 SubTask 5.5 (case generation
strategy adjustment — mandatory, not optional).

v1.2 only emitted ``[harness][feedback-loop] avoiding pattern`` warnings
but did NOT actually change case generation strategy. v1.3 closes this
"half-closed loop" by enforcing actual strategy adjustments:
  - SKIP (failure_rate > 0.70): drop the case entirely.
  - REDUCE_DENSITY (0.50 < rate <= 0.70): drop every other case.
  - ADD_REPAIR (rate > 0.50): inject ``repair_actions`` on survivors.

Each adjustment MUST log ``[harness][feedback-loop] strategy adjusted``
so the verification grep can confirm the strategy was actually applied.

Coverage matrix:
  Scenario 1: report missing -> no-op (cases unchanged, no warnings).
  Scenario 2: report has patterns but all rates <= 0.5 -> no-op.
  Scenario 3: rate > 0.70 -> SKIP strategy + log emitted, case dropped.
  Scenario 4: 0.50 < rate <= 0.70 -> REDUCE_DENSITY (every other dropped)
              + ADD_REPAIR on survivors.
  Scenario 5: rate > 0.50 -> repair_actions injected on surviving cases.
  Scenario 6: log format contains ``strategy adjusted: <action> -> <strategy>``.
  Scenario 7: backend-shape entries (failure_category, no rate) trigger
              strategy adjustments (rate defaults to 1.0).
  Scenario 8: existing repair_actions on a case are preserved.
  Scenario 9: empty cases input -> empty output.
  Scenario 10: _case_signature skips navigate steps.
  Scenario 11: invalid JSON -> no-op (non-blocking).
  Scenario 12: boundary — rate=0.70 exactly does NOT trigger SKIP
              (strictly greater than).
  Scenario 13: boundary — rate=0.50 exactly does NOT trigger REDUCE_DENSITY
              or ADD_REPAIR (strictly greater than).
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import patch

import pytest

from semantic_harness._00_common import feedback_loop_reader
from semantic_harness._00_common.feedback_loop_reader import (
    FEEDBACK_LOOP_LOG_PREFIX,
)
from semantic_harness._60_generator import feedback_loop_strategy_adjuster
from semantic_harness._60_generator.feedback_loop_strategy_adjuster import (
    SKIP_THRESHOLD,
    REDUCE_THRESHOLD,
    STRATEGY_SKIP,
    STRATEGY_REDUCE_DENSITY,
    STRATEGY_ADD_REPAIR,
    _build_failure_rate_lookup,
    _case_signature,
    _inject_repair_actions,
    apply_failure_feedback_adjustments,
)


# ── Fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture
def fake_repo_root(tmp_path: Path) -> Path:
    """Build a fake CMP repo root with a ``notes/`` directory.

    Monkey-patches ``feedback_loop_reader._REPO_ROOT`` so
    ``load_failure_patterns(project)`` (which does NOT accept
    ``notes_root`` kwarg when called from the adjuster) finds the
    tmp_path report file. This mirrors how source_probe tests isolate
    repo-relative path resolution.
    """
    nr = tmp_path / "notes"
    nr.mkdir(parents=True, exist_ok=True)
    with patch.object(feedback_loop_reader, "_REPO_ROOT", tmp_path):
        yield tmp_path


@pytest.fixture
def captured_logs(caplog: pytest.LogCaptureFixture) -> Dict[str, List[str]]:
    """Capture log records by level.

    Returns dict with ``info`` + ``warning`` lists. The adjuster logs
    ``strategy adjusted`` lines at WARNING level (per spec verification
    grep contract).
    """
    caplog.set_level(logging.INFO)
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

    # Wire to BOTH the adjuster logger AND the reader logger — the
    # adjuster emits avoid warnings via the reader's logger.
    for logger_name in (
        "semantic_harness._60_generator.feedback_loop_strategy_adjuster",
        "semantic_harness._00_common.feedback_loop_reader",
    ):
        lg = logging.getLogger(logger_name)
        handler = _Handler(level=logging.INFO)
        lg.addHandler(handler)
    yield


def _write_report(repo_root: Path, project: str, payload: Any) -> Path:
    """Write ``failure_classification_report.json`` under the canonical path.

    Canonical path: ``<repo_root>/notes/<project>/harness/
    failure_classification_report.json`` — mirrors the backend
    ``OrchestratorResultService.WriteFailureClassificationReport`` path.
    """
    report_dir = repo_root / "notes" / project / "harness"
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / "failure_classification_report.json"
    report_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return report_path


def _build_case(
    context: str = "library/form",
    action: str = "click save",
    case_id: str = "c1",
    steps: List[Dict[str, Any]] = None,
    page: str = "Library",
    repair_actions: List[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build a minimal case dict with a navigate step + a business step.

    The business step carries the (context, action) signature the
    adjuster looks up against the failure rate table. ``repair_actions``
    can be pre-set to test the "don't overwrite" branch.
    """
    if steps is None:
        steps = [
            {
                "step_no": 1,
                "intent_hint": {
                    "context": context,
                    "action": "navigate",
                },
            },
            {
                "step_no": 2,
                "intent_hint": {
                    "context": context,
                    "action": action,
                    "target_type": "button",
                    "label": "Save",
                },
            },
        ]
    case: Dict[str, Any] = {
        "case_id": case_id,
        "page": page,
        "steps": steps,
    }
    if repair_actions is not None:
        case["repair_actions"] = repair_actions
    return case


# ── Scenario 1: report missing -> no-op ────────────────────────────────────


def test_apply_adjustments_noop_when_report_missing(
    fake_repo_root: Path,
    captured_logs: Dict[str, List[str]],
) -> None:
    """No failure_classification_report.json -> cases returned unchanged."""
    cases = [_build_case(case_id="c1"), _build_case(case_id="c2")]
    result = apply_failure_feedback_adjustments(cases, "myproj")

    assert result is cases or result == cases, (
        "Expected cases returned unchanged (no report = no adjustment)."
    )
    assert len(result) == 2
    # No strategy-adjusted log when report missing.
    assert not any(
        "strategy adjusted" in line for line in captured_logs["warning"]
    ), (
        f"No strategy-adjusted warnings expected when report missing, got: "
        f"{captured_logs['warning']!r}"
    )


# ── Scenario 2: all rates <= 0.5 -> no-op ──────────────────────────────────


def test_apply_adjustments_noop_when_all_rates_below_threshold(
    fake_repo_root: Path,
    captured_logs: Dict[str, List[str]],
) -> None:
    """All patterns with failure_rate <= 0.5 -> no adjustments applied."""
    _write_report(fake_repo_root, "myproj", [
        {"context": "library/form", "action": "click save", "failure_rate": 0.1},
        {"context": "library/table", "action": "select row", "failure_rate": 0.5},
    ])
    cases = [_build_case(case_id="c1")]

    result = apply_failure_feedback_adjustments(cases, "myproj")

    assert len(result) == 1
    assert "repair_actions" not in result[0], (
        "repair_actions should NOT be injected when rate <= 0.5"
    )
    assert not any(
        "strategy adjusted" in line for line in captured_logs["warning"]
    ), (
        f"No strategy-adjusted warnings expected when all rates <= 0.5, got: "
        f"{captured_logs['warning']!r}"
    )


# ── Scenario 3: rate > 0.70 -> SKIP + log ──────────────────────────────────


def test_apply_skip_strategy_when_rate_above_0_70(
    fake_repo_root: Path,
    captured_logs: Dict[str, List[str]],
) -> None:
    """failure_rate=0.8 -> SKIP strategy, case dropped, log emitted."""
    _write_report(fake_repo_root, "myproj", [
        {"context": "library/form", "action": "click save", "failure_rate": 0.8},
    ])
    cases = [
        _build_case(case_id="c1", context="library/form", action="click save"),
        _build_case(case_id="c2", context="library/form", action="click save"),
    ]

    result = apply_failure_feedback_adjustments(cases, "myproj")

    assert len(result) == 0, (
        f"Both cases should be SKIPped (rate=0.8 > 0.70), got len={len(result)}"
    )
    assert any(
        "strategy adjusted" in line
        and STRATEGY_SKIP in line
        and "library/form" in line
        and "click save" in line
        for line in captured_logs["warning"]
    ), (
        f"Expected SKIP strategy-adjusted warning, got: "
        f"{captured_logs['warning']!r}"
    )


# ── Scenario 4: 0.50 < rate <= 0.70 -> REDUCE_DENSITY + ADD_REPAIR ────────


def test_apply_reduce_density_and_add_repair_for_medium_failure_rate(
    fake_repo_root: Path,
    captured_logs: Dict[str, List[str]],
) -> None:
    """failure_rate=0.6 -> every other case dropped + repair_actions on survivors."""
    _write_report(fake_repo_root, "myproj", [
        {"context": "library/form", "action": "click save", "failure_rate": 0.6},
    ])
    # 4 cases with same signature -> 2 dropped (idx 1, 3), 2 survive + repaired.
    cases = [
        _build_case(case_id=f"c{i}", context="library/form", action="click save")
        for i in range(4)
    ]

    result = apply_failure_feedback_adjustments(cases, "myproj")

    assert len(result) == 2, (
        f"4 cases with rate=0.6 -> 2 dropped (REDUCE_DENSITY), 2 survive, "
        f"got len={len(result)}"
    )
    # Surviving cases should have repair_actions injected.
    for c in result:
        assert "repair_actions" in c, (
            "Surviving REDUCE_DENSITY cases should have repair_actions injected"
        )
        assert isinstance(c["repair_actions"], list)
        assert c["repair_actions"][0]["strategy"] == "rescan_for_label"

    # Both REDUCE_DENSITY and ADD_REPAIR logs should appear.
    assert any(
        STRATEGY_REDUCE_DENSITY in line and "strategy adjusted" in line
        for line in captured_logs["warning"]
    ), (
        f"Expected REDUCE_DENSITY strategy-adjusted warning, got: "
        f"{captured_logs['warning']!r}"
    )
    assert any(
        STRATEGY_ADD_REPAIR in line and "strategy adjusted" in line
        for line in captured_logs["warning"]
    ), (
        f"Expected ADD_REPAIR strategy-adjusted warning, got: "
        f"{captured_logs['warning']!r}"
    )


# ── Scenario 5: repair_actions injected structure ──────────────────────────


def test_inject_repair_actions_structure() -> None:
    """``_inject_repair_actions`` adds the expected strategy dict."""
    case: Dict[str, Any] = {"case_id": "c1"}
    _inject_repair_actions(case)
    assert "repair_actions" in case
    assert isinstance(case["repair_actions"], list)
    assert len(case["repair_actions"]) == 1
    repair = case["repair_actions"][0]
    assert repair["strategy"] == "rescan_for_label"
    assert repair["trigger"] == "locator_engine_miss"
    assert "description" in repair


# ── Scenario 6: log format verification ────────────────────────────────────


def test_strategy_adjusted_log_format(
    fake_repo_root: Path,
    captured_logs: Dict[str, List[str]],
) -> None:
    """Log line format: ``[harness][feedback-loop] strategy adjusted: <ctx>/<action> -> <strategy>``."""
    _write_report(fake_repo_root, "myproj", [
        {"context": "library/form", "action": "click save", "failure_rate": 0.8},
    ])
    cases = [_build_case(case_id="c1", context="library/form", action="click save")]

    apply_failure_feedback_adjustments(cases, "myproj")

    # Find any strategy-adjusted log line and verify format.
    adjusted_lines = [
        line for line in captured_logs["warning"]
        if "strategy adjusted" in line
    ]
    assert len(adjusted_lines) >= 1
    # Each line MUST contain the FEEDBACK_LOOP_LOG_PREFIX.
    assert all(FEEDBACK_LOOP_LOG_PREFIX in line for line in adjusted_lines), (
        f"Expected FEEDBACK_LOOP_LOG_PREFIX in every strategy-adjusted line, "
        f"got: {adjusted_lines!r}"
    )
    # Each line MUST contain the strategy name.
    assert any(STRATEGY_SKIP in line for line in adjusted_lines)


# ── Scenario 7: backend-shape entries (failure_category) trigger strategy ──


def test_backend_shape_entries_trigger_strategy_adjustments(
    fake_repo_root: Path,
    captured_logs: Dict[str, List[str]],
) -> None:
    """Backend-shape entries (failure_category, no rate) trigger SKIP (rate=1.0)."""
    _write_report(fake_repo_root, "myproj", [
        {
            "case_id": "1001",
            "run_guid": "abc-123",
            "failure_category": "library/form",
            "root_cause": "click save",
            "failed_step": 3,
            "error_message": "TimeoutError: ...",
            "run_batch_guid": "batch-xyz",
            "recorded_at": "2026-08-17T12:00:00Z",
        },
    ])
    cases = [_build_case(
        case_id="c1", context="library/form", action="click save",
    )]

    result = apply_failure_feedback_adjustments(cases, "myproj")

    # Backend-shape entry has rate=1.0 > 0.70 -> SKIP
    assert len(result) == 0, (
        f"Backend-shape entry (rate=1.0) should trigger SKIP, got len={len(result)}"
    )
    assert any(
        "strategy adjusted" in line and STRATEGY_SKIP in line
        for line in captured_logs["warning"]
    )


# ── Scenario 8: existing repair_actions preserved ──────────────────────────


def test_existing_repair_actions_not_overwritten() -> None:
    """``_inject_repair_actions`` does NOT overwrite existing list."""
    existing = [{"strategy": "custom_strategy", "trigger": "manual"}]
    case: Dict[str, Any] = {"case_id": "c1", "repair_actions": existing}

    _inject_repair_actions(case)

    assert case["repair_actions"] is existing, (
        "Existing repair_actions list should be preserved (not overwritten)"
    )
    assert case["repair_actions"] == existing


# ── Scenario 9: empty cases -> empty output ────────────────────────────────


def test_empty_cases_returns_empty(
    fake_repo_root: Path,
    captured_logs: Dict[str, List[str]],
) -> None:
    """Empty cases input -> empty output (no exception)."""
    # No report needed — but write one anyway to ensure the early-exit
    # path is taken (cases empty) not the no-report path.
    _write_report(fake_repo_root, "myproj", [
        {"context": "x", "action": "y", "failure_rate": 0.9},
    ])
    result = apply_failure_feedback_adjustments([], "myproj")
    assert result == []


# ── Scenario 10: _case_signature skips navigate steps ─────────────────────


def test_case_signature_skips_navigate_steps() -> None:
    """``_case_signature`` returns the FIRST non-navigate step's (context, action)."""
    case = {
        "page": "Library",
        "steps": [
            {"intent_hint": {"context": "ignored", "action": "navigate"}},
            {"intent_hint": {"context": "library/form", "action": "click save"}},
            {"intent_hint": {"context": "ignored2", "action": "verify"}},
        ],
    }
    sig = _case_signature(case)
    assert sig == ("library/form", "click save"), (
        f"Expected ('library/form', 'click save'), got {sig!r}"
    )


def test_case_signature_falls_back_to_page_when_no_intent_hint() -> None:
    """When no steps have intent_hint, context falls back to case.page."""
    case = {"page": "Library", "steps": [{"action": "navigate"}, {"action": "click"}]}
    sig = _case_signature(case)
    # action falls back to "<unknown>" because no step has intent_hint.action
    assert sig[0] == "library"
    assert sig[1] == "<unknown>"


def test_case_signature_returns_unknown_for_empty_case() -> None:
    """Empty case dict -> ('<unknown>', '<unknown>')."""
    sig = _case_signature({})
    assert sig == ("<unknown>", "<unknown>")


# ── Scenario 11: invalid JSON -> no-op ─────────────────────────────────────


def test_invalid_json_returns_cases_unchanged(
    fake_repo_root: Path,
    captured_logs: Dict[str, List[str]],
) -> None:
    """Invalid JSON in report file -> cases returned unchanged (non-blocking)."""
    report_dir = fake_repo_root / "notes" / "myproj" / "harness"
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "failure_classification_report.json").write_text(
        "{not valid json", encoding="utf-8",
    )
    cases = [_build_case(case_id="c1")]

    result = apply_failure_feedback_adjustments(cases, "myproj")

    assert len(result) == 1
    assert "repair_actions" not in result[0]
    assert not any(
        "strategy adjusted" in line for line in captured_logs["warning"]
    )


# ── Scenario 12: boundary — rate=0.70 does NOT trigger SKIP ────────────────


def test_skip_threshold_boundary(
    fake_repo_root: Path,
    captured_logs: Dict[str, List[str]],
) -> None:
    """rate=SKIP_THRESHOLD exactly (0.70) does NOT trigger SKIP.

    Spec: SKIP when ``rate > SKIP_THRESHOLD`` (strictly greater than).
    """
    _write_report(fake_repo_root, "myproj", [
        {"context": "library/form", "action": "click save",
         "failure_rate": SKIP_THRESHOLD},  # 0.70 exactly
    ])
    cases = [_build_case(
        case_id="c1", context="library/form", action="click save",
    )]

    result = apply_failure_feedback_adjustments(cases, "myproj")

    # rate=0.70 NOT > 0.70 -> SKIP NOT triggered.
    # But 0.50 < 0.70 -> REDUCE_DENSITY + ADD_REPAIR on the surviving case.
    assert len(result) == 1, (
        f"rate=0.70 should NOT trigger SKIP (boundary: strictly greater than), "
        f"got len={len(result)}"
    )
    assert not any(
        STRATEGY_SKIP in line and "strategy adjusted" in line
        for line in captured_logs["warning"]
    ), "rate=0.70 should NOT trigger SKIP (boundary check)"


# ── Scenario 13: boundary — rate=0.50 does NOT trigger REDUCE/REPAIR ──────


def test_reduce_threshold_boundary(
    fake_repo_root: Path,
    captured_logs: Dict[str, List[str]],
) -> None:
    """rate=REDUCE_THRESHOLD exactly (0.50) does NOT trigger REDUCE_DENSITY or ADD_REPAIR.

    Spec: REDUCE_DENSITY / ADD_REPAIR when ``rate > REDUCE_THRESHOLD``
    (strictly greater than 0.50).
    """
    _write_report(fake_repo_root, "myproj", [
        {"context": "library/form", "action": "click save",
         "failure_rate": REDUCE_THRESHOLD},  # 0.50 exactly
    ])
    cases = [_build_case(
        case_id="c1", context="library/form", action="click save",
    )]

    result = apply_failure_feedback_adjustments(cases, "myproj")

    assert len(result) == 1
    assert "repair_actions" not in result[0], (
        "rate=0.50 should NOT trigger ADD_REPAIR (boundary check)"
    )
    assert not any(
        "strategy adjusted" in line for line in captured_logs["warning"]
    ), "rate=0.50 should NOT trigger any strategy adjustment (boundary check)"


# ── Bonus: _build_failure_rate_lookup MAX aggregation ──────────────────────


def test_build_failure_rate_lookup_takes_max_for_duplicate_signatures() -> None:
    """Duplicate (context, action) signatures -> MAX failure_rate wins."""
    patterns = [
        {"context": "X", "action": "Y", "failure_rate": 0.3},
        {"context": "X", "action": "Y", "failure_rate": 0.8},
        {"context": "X", "action": "Y", "failure_rate": 0.5},
    ]
    lookup = _build_failure_rate_lookup(patterns)
    assert lookup[("x", "y")] == 0.8, (
        f"MAX aggregation should give 0.8, got {lookup[('x', 'y')]!r}"
    )


def test_build_failure_rate_lookup_handles_backend_shape() -> None:
    """Backend-shape entries (failure_category, no rate) get rate=1.0."""
    patterns = [
        {"failure_category": "EXEC", "root_cause": "step failed"},
    ]
    lookup = _build_failure_rate_lookup(patterns)
    assert lookup[("exec", "step failed")] == 1.0


def test_build_failure_rate_lookup_normalizes_case() -> None:
    """Signatures are normalized to lowercase for matching."""
    patterns = [
        {"context": "Library/Form", "action": "Click Save", "failure_rate": 0.8},
    ]
    lookup = _build_failure_rate_lookup(patterns)
    assert ("library/form", "click save") in lookup
