"""Unit tests for cq_llm_augment — 3 LLM augmentation approaches.

Tests verify:
1. All 3 approaches gracefully degrade when LLM is not configured (no-op).
2. Reference approach parses LLM output into candidate CQs.
3. Review approach parses LLM verdicts (PASS/SUGGEST_ENHANCEMENT/REJECT).
4. Feedback approach parses LLM pattern clusters.
5. Report writers produce valid JSON files.
6. LLM is always in the outer loop — rule engine retains final say.
"""
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# Ensure scripts/ is on sys.path (same as conftest.py)
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _PROJECT_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._30_probe.cq_llm_augment import (
    augment_cq_candidates_reference,
    review_cq_cases,
    analyze_cq_failures_feedback,
    CqFeedbackResult,
    write_review_report,
    write_feedback_report,
)


# ── Fixtures ────────────────────────────────────────────────────────────


@pytest.fixture
def mock_llm_configured():
    """Mock AzureOpenAIClient that reports as configured."""
    client = MagicMock()
    client.is_configured.return_value = True
    return client


@pytest.fixture
def mock_llm_not_configured():
    """Mock AzureOpenAIClient that reports as NOT configured."""
    client = MagicMock()
    client.is_configured.return_value = False
    return client


@pytest.fixture
def sample_cq_inventory():
    return [
        {"cq_id": "A1", "question": "Can I create a TestCase?", "domain_id": "A"},
        {"cq_id": "A2", "question": "Can I edit an existing TestCase?", "domain_id": "A"},
    ]


@pytest.fixture
def sample_cq_cases():
    return [
        {
            "case_name": "CQ-A1-P1-happy",
            "cq_id": "A1",
            "steps": [
                {"intent": "Navigate to Library", "action": "navigate"},
                {"intent": "Click Create TestCase button", "action": "click"},
                {"intent": "Fill form and submit", "action": "fill"},
                {"intent": "Verify TestCase created", "action": "verify"},
            ],
        },
        {
            "case_name": "CQ-A2-P1-happy",
            "cq_id": "A2",
            "steps": [
                {"intent": "Navigate to Library", "action": "navigate"},
                {"intent": "Click edit on a TestCase", "action": "click"},
                {"intent": "Modify fields and save", "action": "fill"},
                {"intent": "Verify TestCase updated", "action": "verify"},
            ],
        },
    ]


@pytest.fixture
def sample_failed_cases():
    return [
        {
            "case_name": "CQ-A1-P1-happy",
            "cq_id": "A1",
            "intent": "Can I create a TestCase?",
            "selector": "button#create",
            "steps": [{"intent": "Click Create TestCase button", "action": "click"}],
            "error_message": "Element 'Create TestCase button' not found",
            "failed_step_intent": "Click Create TestCase button",
            "exec_log": "ElementNotFound: button#create not in DOM after 30s",
            "dom_snapshot": "<div class='toolbar'></div>",
        },
        {
            "case_name": "CQ-A2-P1-happy",
            "cq_id": "A2",
            "intent": "Can I edit an existing TestCase?",
            "selector": "a.edit",
            "steps": [{"intent": "Click edit on a TestCase", "action": "click"}],
            "error_message": "Element 'edit' link not found",
            "failed_step_intent": "Click edit on a TestCase",
            "exec_log": "ElementNotInteractable: a.edit is disabled (no row selected)",
            "dom_snapshot": "<a class='edit' disabled>Edit</a>",
        },
    ]


# ── Approach 1: Reference ───────────────────────────────────────────────


class TestReferenceApproach:
    """Tests for augment_cq_candidates_reference()."""

    def test_returns_empty_when_llm_not_configured(self, mock_llm_not_configured):
        """When LLM is not configured, return empty list (no-op fallback)."""
        result = augment_cq_candidates_reference(
            [], "PRD text", llm_client=mock_llm_not_configured
        )
        assert result == []

    def test_parses_llm_output_into_candidates(self, mock_llm_configured):
        """LLM output (one question per line) is parsed into CQ candidates."""
        mock_llm_configured.return_value = """Can I clone a TestCase?
Can I archive a TestCase?
Can I restore an archived TestCase?"""
        result = augment_cq_candidates_reference(
            [{"question": "Can I create a TestCase?"}],
            "PRD text",
            llm_client=mock_llm_configured,
        )
        assert len(result) == 3
        assert result[0]["question"] == "Can I clone a TestCase?"
        assert result[0]["source"] == "llm_reference"
        assert result[0]["domain_id"] == "LLM"

    def test_deduplicates_against_existing_cqs(self, mock_llm_configured):
        """LLM candidates that duplicate existing CQs are filtered out."""
        mock_llm_configured.return_value = """Can I create a TestCase?
Can I clone a TestCase?"""
        result = augment_cq_candidates_reference(
            [{"question": "Can I create a TestCase?"}],
            "PRD text",
            llm_client=mock_llm_configured,
        )
        assert len(result) == 1
        assert result[0]["question"] == "Can I clone a TestCase?"

    def test_filters_by_length(self, mock_llm_configured):
        """Candidates outside 10-100 char range are filtered."""
        # "Hi?" is only 3 chars — below the 10-char minimum
        short_cq = "Hi?"
        # Build a question exceeding 100 chars
        long_cq = "Can I " + "x" * 100 + "?"
        mock_llm_configured.return_value = f"{short_cq}\n{long_cq}"
        result = augment_cq_candidates_reference(
            [], "PRD text", llm_client=mock_llm_configured
        )
        assert len(result) == 0

    def test_strips_numbering(self, mock_llm_configured):
        """Leading numbers/bullets are stripped from LLM output."""
        mock_llm_configured.return_value = """1. Can I clone a TestCase?
2. Can I archive a TestCase?"""
        result = augment_cq_candidates_reference(
            [], "PRD text", llm_client=mock_llm_configured
        )
        assert len(result) == 2
        assert result[0]["question"] == "Can I clone a TestCase?"

    def test_llm_failure_returns_empty(self, mock_llm_configured):
        """When LLM raises exception, return empty list (never crashes)."""
        mock_llm_configured.side_effect = Exception("API timeout")
        result = augment_cq_candidates_reference(
            [], "PRD text", llm_client=mock_llm_configured
        )
        assert result == []


# ── Approach 2: Review ──────────────────────────────────────────────────


class TestReviewApproach:
    """Tests for review_cq_cases()."""

    def test_returns_skipped_when_llm_not_configured(
        self, mock_llm_not_configured, sample_cq_cases, sample_cq_inventory
    ):
        """When LLM is not configured, return skipped report."""
        result = review_cq_cases(
            sample_cq_cases, sample_cq_inventory, llm_client=mock_llm_not_configured
        )
        assert result.get("skipped") is True
        assert result["total_reviewed"] == 0

    def test_parses_verdicts(self, mock_llm_configured, sample_cq_cases, sample_cq_inventory):
        """LLM verdicts (PASS/SUGGEST_ENHANCEMENT/REJECT) are parsed correctly."""
        mock_llm_configured.return_value = """Case 1: PASS - steps cover create flow
Case 2: SUGGEST_ENHANCEMENT - missing cancel verification"""
        result = review_cq_cases(
            sample_cq_cases, sample_cq_inventory, llm_client=mock_llm_configured
        )
        assert result["total_reviewed"] == 2
        assert result["pass_count"] == 1
        assert result["suggest_enhancement_count"] == 1
        assert len(result["suggestions"]) == 1
        assert result["suggestions"][0]["verdict"] == "SUGGEST_ENHANCEMENT"

    def test_llm_failure_returns_partial_report(
        self, mock_llm_configured, sample_cq_cases, sample_cq_inventory
    ):
        """When LLM raises exception, return partial report (never crashes)."""
        mock_llm_configured.side_effect = Exception("API error")
        result = review_cq_cases(
            sample_cq_cases, sample_cq_inventory, llm_client=mock_llm_configured
        )
        assert result["total_reviewed"] == 0
        # Should not crash — just have empty counts

    def test_does_not_modify_original_cases(
        self, mock_llm_configured, sample_cq_cases, sample_cq_inventory
    ):
        """Review approach must NOT modify the original cases (outer loop)."""
        original_steps = [s["intent"] for s in sample_cq_cases[0]["steps"]]
        mock_llm_configured.return_value = "Case 1: REJECT - wrong steps"
        review_cq_cases(
            sample_cq_cases, sample_cq_inventory, llm_client=mock_llm_configured
        )
        # Verify cases are unchanged
        assert [s["intent"] for s in sample_cq_cases[0]["steps"]] == original_steps


# ── Approach 3: Feedback ────────────────────────────────────────────────


class TestFeedbackApproach:
    """Tests for analyze_cq_failures_feedback() (per-CQ diagnosis)."""

    def test_returns_empty_when_llm_not_configured(
        self, mock_llm_not_configured, sample_failed_cases
    ):
        """When LLM is not configured, return empty list (no-op fallback)."""
        result = analyze_cq_failures_feedback(
            sample_failed_cases, llm_client=mock_llm_not_configured
        )
        assert result == []

    def test_parses_failure_reasons(
        self, mock_llm_configured, sample_failed_cases
    ):
        """LLM per-CQ failure_reason + suggestions are parsed correctly."""
        mock_llm_configured.return_value = json.dumps([
            {"cq_id": "A1", "failure_reason": "stale_selector",
             "suggestions": ["update selector to 'button[data-testid=create]'"],
             "confidence": "high"},
            {"cq_id": "A2", "failure_reason": "missing_precondition",
             "suggestions": ["add precondition: select a row before edit"],
             "confidence": "medium"},
        ])
        result = analyze_cq_failures_feedback(
            sample_failed_cases,
            llm_client=mock_llm_configured,
            rate_limiter=MagicMock(),
        )
        assert len(result) == 2
        assert all(isinstance(r, CqFeedbackResult) for r in result)
        by_id = {r.cq_id: r for r in result}
        assert by_id["A1"].failure_reason == "stale_selector"
        assert by_id["A1"].confidence == "high"
        assert by_id["A2"].failure_reason == "missing_precondition"
        assert "precondition" in by_id["A2"].suggestions[0]
        assert all(r.llm_inferred is True for r in result)

    def test_llm_failure_returns_empty(
        self, mock_llm_configured, sample_failed_cases
    ):
        """When LLM raises exception, return empty list (never crashes)."""
        mock_llm_configured.side_effect = Exception("API error")
        result = analyze_cq_failures_feedback(
            sample_failed_cases,
            llm_client=mock_llm_configured,
            rate_limiter=MagicMock(),
        )
        assert result == []


# ── Report writers ──────────────────────────────────────────────────────


class TestReportWriters:
    """Tests for write_review_report() and write_feedback_report()."""

    def test_write_review_report(self, tmp_path):
        """Review report is written as valid JSON."""
        report = {
            "total_reviewed": 5,
            "pass_count": 3,
            "suggest_enhancement_count": 2,
            "reject_count": 0,
            "suggestions": [],
        }
        path = write_review_report(report, tmp_path)
        assert path is not None
        assert path.exists()
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["total_reviewed"] == 5

    def test_write_feedback_report(self, tmp_path):
        """Feedback report is written as valid JSON."""
        report = {
            "total_failures": 10,
            "pattern_clusters": [{"pattern": "timeout", "count": 5}],
        }
        path = write_feedback_report(report, tmp_path)
        assert path is not None
        assert path.exists()
        data = json.loads(path.read_text(encoding="utf-8"))
        assert data["total_failures"] == 10
