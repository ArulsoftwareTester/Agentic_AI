"""P-Fix-InjectIndexMisalign: source-driven standardize hint-injection tests.

Spec context:
    In source-driven mode, batch_standardize_cases builds StepRefs from
    ``normal_cases`` (the boundary-FILTERED list, 1-based index) but used to
    inject the LLM hints into the FULL ``cases`` list. Every case preceding a
    skipped boundary case shifted the injection target by one — cross-
    contaminating boundary cases with hints belonging to other cases (e.g.
    drag hints from CoverageCheck probes landing on "Click header menu"
    steps → precheck KeyError "action 'drag' not in ACTION_BLOCKS").

Regression tests:
    1. Boundary-first misalignment: boundary case must keep its generator
       intent_hint; the normal case must receive ITS OWN LLM hint.
    2. Reference-sharing: normal_cases entries are the same dict objects as
       cases entries, so injection into normal_cases is visible in cases.
    3. Multi-boundary offset: N boundary cases shift injection by N — all
       normal cases must still land on their own steps.

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_p_fix_inject_index_misalign.py -v --tb=short
"""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _REPO_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._65_dryrun.batch_standardizer import (  # noqa: E402
    batch_standardize_cases,
)
from semantic_harness._65_dryrun.batch_standardizer import (  # noqa: E402
    _build_step_refs_from_cases,
    _inject_intent_hints_into_cases,
)


def _boundary_case(name: str) -> dict:
    return {
        "case_name": name,
        "template_type": "boundary",
        "source": "boundary_expansion",
        "steps": [
            {"step_no": 1, "action": "Click header menu 'New Deal'",
             "intent_hint": {"action": "click", "target_type": "button", "label": "New Deal"}},
            {"step_no": 2, "action": "Fill 'crm id' with boundary value: empty string",
             "intent_hint": {"action": "fill", "target_type": "input", "label": "crm id"}},
        ],
    }


def _normal_case(name: str, action: str) -> dict:
    return {
        "case_name": name,
        "template_type": "smoke",
        "steps": [
            {"step_no": 1, "action": action,
             "intent_hint": {"action": "click", "target_type": "button", "label": "old"}},
        ],
    }


def _fake_result_for(steps, hints_by_action):
    """Build a BatchResult-like object whose intent_hints map
    (case_id, step_no) → hint, mirroring standardize_steps dispatch."""
    from semantic_harness._65_dryrun.batch_standardizer import BatchResult
    hints = {}
    for i, step in enumerate(steps, start=1):
        hints[(step["case_id"], step["step_no"])] = dict(hints_by_action[step["action"]])
    return BatchResult(
        intent_hints=hints,
        total_steps=len(steps),
        cached_count=0,
        llm_call_count=1,
        failed_count=0,
    )


def _run_source_driven(cases, tmp_path, hints_by_action):
    """Run batch_standardize_cases in source-driven mode with a mocked
    BatchStandardizer whose standardize_steps returns per-action hints."""
    cases_json = tmp_path / "generated_cases_v2.json"
    import json as _json
    cases_json.write_text(_json.dumps({"cases": cases}), encoding="utf-8")

    steps = _build_step_refs_from_cases(
        [c for c in cases if c.get("template_type") != "boundary"]
    )

    def fake_standardize_steps(step_refs, single_case=False):
        return _fake_result_for(step_refs, hints_by_action)

    with patch(
        "semantic_harness._65_dryrun.batch_standardizer.BatchStandardizer"
    ) as MockStd:
        instance = MockStd.return_value
        instance.standardize_steps.side_effect = fake_standardize_steps
        result = batch_standardize_cases(
            project="dealforce",
            case_ids=[],
            backend_api_url="http://localhost:5001",
            cases_json_path=str(cases_json),
        )
    return result


def test_boundary_first_keeps_own_hint_and_normal_gets_own_hint(tmp_path):
    """Boundary case at index 0 must NOT receive the normal case's hint."""
    boundary = _boundary_case("[Boundary] form on NewDealPage - empty_input #1")
    normal = _normal_case("Deals - Create Entity (P1)", "Drag the row to position 5")

    hints_by_action = {
        "Drag the row to position 5": {"action": "drag", "target_type": "row", "value": "position 5"},
    }
    result = _run_source_driven([boundary, normal], tmp_path, hints_by_action)
    out = result["standardized_cases"]

    # The boundary case keeps its generator-issued click/fill hints.
    b = next(c for c in out if c["case_name"].startswith("[Boundary]"))
    assert b["steps"][0]["intent_hint"]["action"] == "click", (
        "boundary case step1 was cross-contaminated with another case's hint "
        "(the pre-fix bug: LLM hint for the normal case landed here)"
    )
    assert b["steps"][1]["intent_hint"]["action"] == "fill"

    # The normal case receives ITS OWN drag hint.
    n = next(c for c in out if not c["case_name"].startswith("[Boundary]"))
    assert n["steps"][0]["intent_hint"]["action"] == "drag"
    assert n["steps"][0]["intent_hint"]["value"] == "position 5"


def test_reference_sharing_normal_cases_are_same_objects():
    """normal_cases entries must be the same dict objects as cases entries —
    the injection-into-normal_cases fix relies on shared references so the
    boundary cases remain in the output list, unmodified."""
    cases = [_boundary_case("b"), _normal_case("n", "Click 'Save'")]
    normal_cases = [c for c in cases if c.get("template_type") != "boundary"]
    assert normal_cases[0] is cases[1], (
        "normal_cases must hold references, not copies — otherwise boundary "
        "cases would be dropped from the standardized output"
    )


def test_multi_boundary_offset_all_normal_cases_aligned(tmp_path):
    """3 boundary cases shift the index by up to 3 — every normal case must
    still receive its own hint (pre-fix, case N's hint landed on case N-1)."""
    boundaries = [
        _boundary_case(f"[Boundary] b{i}") for i in range(3)
    ]
    normals = [
        _normal_case(f"normal-{i}", f"Click 'Button {i}'") for i in range(3)
    ]
    hints_by_action = {
        f"Click 'Button {i}'": {"action": "click", "target_type": "button", "label": f"Button {i}"}
        for i in range(3)
    }
    result = _run_source_driven(boundaries + normals, tmp_path, hints_by_action)
    out = result["standardized_cases"]

    for i in range(3):
        n = next(c for c in out if c["case_name"] == f"normal-{i}")
        assert n["steps"][0]["intent_hint"]["label"] == f"Button {i}", (
            f"normal-{i} received another case's hint (index misalignment)"
        )
    for b in [c for c in out if c["case_name"].startswith("[Boundary]")]:
        assert b["steps"][0]["intent_hint"]["action"] == "click"
        assert b["steps"][1]["intent_hint"]["action"] == "fill"


def test_inject_helper_uses_same_index_semantics():
    """Direct unit test of the helper pair: refs built from list X must be
    injected into list X (same indexing domain)."""
    cases = [_boundary_case("b"), _normal_case("n", "Click 'Go'")]
    normal_cases = [c for c in cases if c.get("template_type") != "boundary"]
    refs = _build_step_refs_from_cases(normal_cases)
    assert refs[0]["case_id"] == 1, "refs are indexed over normal_cases"

    hints = {(1, 1): {"action": "click", "label": "Go"}}
    _inject_intent_hints_into_cases(normal_cases, hints)
    # Via shared references, the full list sees the update on the normal case…
    assert cases[1]["steps"][0]["intent_hint"]["label"] == "Go"
    # …and the boundary case is untouched.
    assert cases[0]["steps"][0]["intent_hint"]["label"] == "New Deal"
