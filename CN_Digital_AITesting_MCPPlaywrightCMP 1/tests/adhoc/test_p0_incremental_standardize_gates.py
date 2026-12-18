"""P0-IncrementalStandardizeGates tests.

Spec: eliminate-p0-root-causes-61e5e391 (P0 architecture fix).

The incremental (``--case-id``) standardize path persisted LLM output
verbatim — no P1-A consistency gate (that gate only ran in source-driven
injection), no phantom-step/coverage check — and the
``_merge_hint_with_existing`` staleness guard AMPLIFIED corruption: a garbage
verb like ``"error"`` differs from the existing verb, so the merge was skipped
and the corrupted hint won. Evidence (wave batch 16b36930): P27 cases lost
the fill+search step; TaskBoard P19 assertion payloads became the literal
string ``"error"``.

Gate coverage:
    G1 phantom-step      — hint at a step_no not in TestCaseDetail → dropped
    G2 consistency       — P1-A hint↔action gate (reuses
                           ``_validate_hint_action_consistency``)
    G3 corruption        — non-whitelist verb with a whitelisted existing
                           entry verb → dropped (existing evidence judges
                           where G2 cannot)
    G4 step coverage     — with existing DB entries, a parsed step that would
                           end up with neither a new hint nor an existing
                           entry excludes the WHOLE case from persistence
                           (the DB column never gains/loses step coverage);
                           fresh cases (no existing entries) keep partial
                           hints best-effort.

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_p0_incremental_standardize_gates.py -v --tb=short
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

# Add scripts/ to sys.path so the semantic_harness package can be imported.
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _REPO_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._65_dryrun.standardize_cache import (  # noqa: E402
    reset_standardize_cache,
)
from semantic_harness._65_dryrun.batch_standardizer import (  # noqa: E402
    _gate_incremental_hints,
    batch_standardize_cases,
)
import semantic_harness._65_dryrun.batch_standardizer as bs_module  # noqa: E402


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

CASE_ID = 42
STEPS = [
    {"case_id": CASE_ID, "step_no": 1, "action": "Click 'Save' button"},
    {"case_id": CASE_ID, "step_no": 2, "action": "Fill 'Name' input"},
]


def _hint(action: str = "click", label: str = "Save",
          target_type: str = "button") -> dict:
    """Build a minimal IntentHint dict."""
    return {
        "context": "form",
        "action": action,
        "target_type": target_type,
        "label": label,
    }


def _existing_entry(step_no: int, action: str = "click",
                    label: str = "Save") -> dict:
    """Build an existing IntentHintEntry as stored in the DB column."""
    return {
        "StepNo": step_no,
        "Action": action,
        "Target": {"action": action, "label": label, "target_type": "button"},
        "LlmFallbackEligible": False,
        "Source": "harness_standardize",
    }


def _zero_stats() -> dict:
    return {
        "hint_gate_rejected": 0,
        "unknown_step_dropped": 0,
        "corrupted_action_dropped": 0,
        "cases_step_count_guarded": 0,
    }


def _api_mocks(case_details: dict, existing_by_case: dict = None):
    """Build side_effects for requests.post / requests.get.

    Args:
        case_details: {case_id: TestCaseDetail text} for GetTestCasePageList.
        existing_by_case: {case_id: [IntentHintEntry, ...]} for GetIntentHints.
    """
    existing_by_case = existing_by_case or {}

    def post_side_effect(url, *args, **kwargs):
        resp = MagicMock()
        resp.status_code = 200
        if "/User/Login" in url or "/login" in url.lower():
            resp.json.return_value = {"Tag": 1}
        elif "GetTestCasePageList" in url:
            data = [
                {"Id": cid, "TestCaseDetail": detail}
                for cid, detail in case_details.items()
            ]
            resp.json.return_value = {"Tag": 1, "Data": data}
        else:
            # UpdateIntentHints / UpdateTestStepComplete
            resp.json.return_value = {"Tag": 1}
        return resp

    def get_side_effect(url, *args, **kwargs):
        resp = MagicMock()
        resp.status_code = 200
        if "GetIntentHints" in url:
            params = kwargs.get("params") or {}
            try:
                cid = int(params.get("caseId", 0))
            except (TypeError, ValueError):
                cid = 0
            resp.json.return_value = {
                "Tag": 1, "Data": existing_by_case.get(cid, []),
            }
        else:
            resp.json.return_value = {"Tag": 1}
        return resp

    return post_side_effect, get_side_effect


def _persist_intent_hint_posts(mock_requests) -> list:
    """Extract UpdateIntentHints POST calls from a requests mock."""
    return [
        c for c in mock_requests.post.call_args_list
        if "UpdateIntentHints" in str(c)
    ]


# ─────────────────────────────────────────────────────────────────────────────
# 1. _gate_incremental_hints unit tests
# ─────────────────────────────────────────────────────────────────────────────


class TestGateIncrementalHints:
    """Unit tests for the four incremental-mode hint gates."""

    def test_good_hints_pass_through(self):
        """Consistent hints with no existing data → unchanged, zero stats."""
        hints = {
            (CASE_ID, 1): _hint(action="click"),
            (CASE_ID, 2): _hint(action="fill", label="Name",
                                target_type="input"),
        }
        gated, case_ids, stats = _gate_incremental_hints(
            STEPS, hints, {}, [CASE_ID],
        )
        assert gated == hints
        assert case_ids == [CASE_ID]
        assert stats == _zero_stats()

    def test_phantom_step_dropped(self):
        """G1: hint at a step_no that is not in TestCaseDetail → dropped."""
        hints = {
            (CASE_ID, 1): _hint(action="click"),
            (CASE_ID, 9): _hint(action="fill", label="Phantom"),
        }
        gated, case_ids, stats = _gate_incremental_hints(
            STEPS, hints, {}, [CASE_ID],
        )
        assert (CASE_ID, 9) not in gated
        assert (CASE_ID, 1) in gated
        assert stats["unknown_step_dropped"] == 1
        assert case_ids == [CASE_ID]

    def test_consistency_violation_dropped_existing_covers(self):
        """G2: hint verb contradicts action text → dropped; existing entry
        covers the step so the case is still persisted."""
        hints = {
            (CASE_ID, 1): _hint(action="click"),
            # "Fill 'Name' input" derives {fill}; hint says click → reject.
            (CASE_ID, 2): _hint(action="click", label="Name"),
        }
        existing = {CASE_ID: {2: _existing_entry(2, action="fill")}}
        gated, case_ids, stats = _gate_incremental_hints(
            STEPS, hints, existing, [CASE_ID],
        )
        assert (CASE_ID, 2) not in gated
        assert (CASE_ID, 1) in gated
        assert stats["hint_gate_rejected"] == 1
        assert stats["cases_step_count_guarded"] == 0
        assert case_ids == [CASE_ID]

    def test_corrupted_verb_dropped_when_existing_canonical(self):
        """G3: garbage verb 'error' with a whitelisted existing verb →
        corruption dropped (the TaskBoard P19 failure mode). Both steps have
        existing entries so the case itself stays persisted."""
        hints = {(CASE_ID, 1): _hint(action="error")}
        existing = {CASE_ID: {
            1: _existing_entry(1, action="click"),
            2: _existing_entry(2, action="fill", label="Name"),
        }}
        gated, case_ids, stats = _gate_incremental_hints(
            STEPS, hints, existing, [CASE_ID],
        )
        assert (CASE_ID, 1) not in gated
        assert stats["corrupted_action_dropped"] == 1
        # Both steps remain covered by existing entries → case persisted.
        assert case_ids == [CASE_ID]

    def test_unknown_verb_kept_without_existing(self):
        """G3 needs existing evidence: a garbage verb with NO existing entry
        is kept (cannot judge — pre-gate behavior for fresh cases)."""
        hints = {(CASE_ID, 1): _hint(action="error")}
        gated, case_ids, stats = _gate_incremental_hints(
            STEPS, hints, {}, [CASE_ID],
        )
        assert (CASE_ID, 1) in gated
        assert stats["corrupted_action_dropped"] == 0
        assert case_ids == [CASE_ID]

    def test_coverage_guard_skips_case_with_existing(self):
        """G4: parsed step 2 would end up with neither a new hint nor an
        existing entry → whole case excluded from persistence."""
        hints = {(CASE_ID, 1): _hint(action="click")}
        existing = {CASE_ID: {1: _existing_entry(1, action="click")}}
        gated, case_ids, stats = _gate_incremental_hints(
            STEPS, hints, existing, [CASE_ID],
        )
        assert gated == {}
        assert case_ids == []
        assert stats["cases_step_count_guarded"] == 1

    def test_fresh_case_partial_hints_kept(self):
        """G4 only guards cases WITH existing data: a fresh case (no existing
        entries) keeps partial hints best-effort."""
        hints = {(CASE_ID, 1): _hint(action="click")}
        gated, case_ids, stats = _gate_incremental_hints(
            STEPS, hints, {}, [CASE_ID],
        )
        assert (CASE_ID, 1) in gated
        assert case_ids == [CASE_ID]
        assert stats["cases_step_count_guarded"] == 0

    def test_case_without_loaded_steps_passes_through(self):
        """A case whose steps failed to load is not judged — it stays in the
        persist list unchanged (carry-over in _persist_to_db preserves it)."""
        hints = {(CASE_ID, 1): _hint(action="click")}
        other = 43
        gated, case_ids, stats = _gate_incremental_hints(
            STEPS, hints, {}, [CASE_ID, other],
        )
        assert case_ids == [CASE_ID, other]
        assert gated == hints
        assert stats == _zero_stats()


# ─────────────────────────────────────────────────────────────────────────────
# 2. batch_standardize_cases incremental-mode integration tests
# ─────────────────────────────────────────────────────────────────────────────


class TestIncrementalGateIntegration:
    """End-to-end: LLM corruption must not reach the DB column."""

    def setup_method(self, method):
        """Reset singletons to prevent cross-test cache contamination."""
        reset_standardize_cache()
        bs_module._API_TOKEN_CACHE.clear()

    def test_corrupted_verb_dropped_column_untouched(self):
        """LLM returns action='error' for the case's only step → the gate
        drops it, no hint survives, persistence is skipped entirely and the
        DB column keeps its canonical entry (corruption never lands)."""
        post_se, get_se = _api_mocks(
            {CASE_ID: "1.Click 'Save' button"},
            existing_by_case={CASE_ID: [_existing_entry(1, action="click")]},
        )
        with patch(
            "semantic_harness._65_dryrun.batch_standardizer.requests"
        ) as mock_requests:
            mock_requests.post.side_effect = post_se
            mock_requests.get.side_effect = get_se

            llm_hints = json.dumps(
                [{"action": "error", "target_type": "button",
                  "label": "Save"}]
            )
            result = batch_standardize_cases(
                project="dealforce",
                case_ids=[CASE_ID],
                backend_api_url="http://localhost:5001",
                llm_client=type(
                    "FakeLLM", (), {
                        "endpoint": "https://fake.test",
                        "deployment": "fake",
                        "api_key": "k",
                        "is_configured": staticmethod(lambda: True),
                        "__call__": lambda self, prompt, context="": llm_hints,
                    },
                )(),
                cases_json_path="/nonexistent/generated_cases_v2.json",
            )

            assert result["corrupted_action_dropped"] == 1
            # No hint survived → NO persistence at all: the DB column keeps
            # its existing canonical entry.
            assert _persist_intent_hint_posts(mock_requests) == []
            assert result["standardized_count"] == 0

    def test_coverage_guarded_case_not_persisted(self):
        """LLM produced a hint only for step 1 of 2 and the DB column has no
        entry for step 2 → the whole case is excluded from persistence
        (column never loses step coverage)."""
        post_se, get_se = _api_mocks(
            {
                CASE_ID: "1.Click 'Save' button\n2.Fill 'Name' input",
            },
            existing_by_case={CASE_ID: [_existing_entry(1, action="click")]},
        )
        responses = [
            json.dumps([{"action": "click", "target_type": "button",
                         "label": "Save"}]),
            "",  # step 2 LLM failure → no hint
        ]

        class FakeLLM:
            endpoint = "https://fake.test"
            deployment = "fake"
            api_key = "k"

            def __init__(self):
                self._responses = list(responses)

            def is_configured(self):
                return True

            def __call__(self, prompt, context=""):
                if self._responses:
                    return self._responses.pop(0)
                return ""

        with patch(
            "semantic_harness._65_dryrun.batch_standardizer.requests"
        ) as mock_requests:
            mock_requests.post.side_effect = post_se
            mock_requests.get.side_effect = get_se

            result = batch_standardize_cases(
                project="dealforce",
                case_ids=[CASE_ID],
                backend_api_url="http://localhost:5001",
                llm_client=FakeLLM(),
                cases_json_path="/nonexistent/generated_cases_v2.json",
            )

            assert result["cases_step_count_guarded"] == 1
            assert _persist_intent_hint_posts(mock_requests) == []

    def test_gate_stats_surfaced_in_result(self):
        """All four gate counters are present in the incremental result dict."""
        post_se, get_se = _api_mocks(
            {CASE_ID: "1.Click 'Save' button"},
        )
        llm_hints = json.dumps(
            [{"action": "click", "target_type": "button", "label": "Save"}]
        )

        class FakeLLM:
            endpoint = "https://fake.test"
            deployment = "fake"
            api_key = "k"

            def is_configured(self):
                return True

            def __call__(self, prompt, context=""):
                return llm_hints

        with patch(
            "semantic_harness._65_dryrun.batch_standardizer.requests"
        ) as mock_requests:
            mock_requests.post.side_effect = post_se
            mock_requests.get.side_effect = get_se

            result = batch_standardize_cases(
                project="dealforce",
                case_ids=[CASE_ID],
                backend_api_url="http://localhost:5001",
                llm_client=FakeLLM(),
                cases_json_path="/nonexistent/generated_cases_v2.json",
            )

            for key in (
                "hint_gate_rejected",
                "unknown_step_dropped",
                "corrupted_action_dropped",
                "cases_step_count_guarded",
            ):
                assert key in result
            assert result["corrupted_action_dropped"] == 0
            assert result["standardized_count"] == 1
