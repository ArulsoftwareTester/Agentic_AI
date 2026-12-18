"""P-Task12: Chicken-and-egg fix unit tests.

Spec: Task 12 — Backend API returns TestStepComplete when IntentHints NULL +
BatchStandardizer handles NULL cases + prompt file loading + knowledge injection.

Test coverage:
    1. _load_standardize_prompt (Task 12.3): non-empty return, caching,
       context placeholder replacement, knowledge injection, inline fallback.
    2. _load_project_knowledge (Task 12.9): caching, API failure, network
       error, no data, success.
    3. _load_case_steps_from_api (Task 12.2): NULL IntentHints, synthesized
       entries, non-dict skipping, network error isolation.
    4. _reconstruct_action_text (Task 12.2): Target=null returns Action
       as-is, verb+label combination.
    5. BatchStandardizer with project+api_base (Task 12.9): constructor
       stores fields, prompt builder passes them through.
    6. _persist_to_db (Task 12.4+12.6, unify-harness-update-flow Task 1):
       grouping by case_id, sorting by StepNo, API failure isolation,
       LlmFallbackEligible field.

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_p_task12_chicken_egg_fix.py -v --tb=short
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# Add scripts/ to sys.path so the semantic_harness package can be imported.
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _REPO_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._65_dryrun.batch_standardizer import (  # noqa: E402
    BatchStandardizer,
    _INLINE_STANDARDIZE_PROMPT_FALLBACK,
    _load_case_steps_from_api,
    _load_project_knowledge,
    _load_standardize_prompt,
    _persist_to_db,
    _reconstruct_action_text,
)
from semantic_harness._65_dryrun.standardize_cache import (  # noqa: E402
    StandardizeCache,
)
import semantic_harness._65_dryrun.batch_standardizer as _bs_module  # noqa: E402


# ─────────────────────────────────────────────────────────────────────────────
# Fixtures: cache isolation
# ─────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def reset_prompt_cache():
    """Reset _STANDARDIZE_PROMPT_CACHE before the test and restore it after."""
    saved = _bs_module._STANDARDIZE_PROMPT_CACHE
    _bs_module._STANDARDIZE_PROMPT_CACHE = None
    yield
    _bs_module._STANDARDIZE_PROMPT_CACHE = saved


@pytest.fixture
def reset_knowledge_cache():
    """Clear _knowledge_cache before the test and restore it after."""
    saved = dict(_bs_module._knowledge_cache)
    _bs_module._knowledge_cache.clear()
    yield
    _bs_module._knowledge_cache.clear()
    _bs_module._knowledge_cache.update(saved)


def _mock_requests(success_payload=None, *, status_code=200):
    """Build a patched `requests` module mock with RequestException set.

    The mock's `get` returns a response with the given payload and status.
    """
    mock_requests = MagicMock()
    mock_requests.RequestException = Exception
    mock_requests.exceptions.RequestException = Exception
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = ""
    resp.json.return_value = success_payload or {}
    mock_requests.get.return_value = resp
    return mock_requests


# ─────────────────────────────────────────────────────────────────────────────
# Test Group 1: _load_standardize_prompt (Task 12.3)
# ─────────────────────────────────────────────────────────────────────────────


def test_load_standardize_prompt_returns_nonempty_string(reset_prompt_cache):
    """_load_standardize_prompt() returns a non-empty string."""
    result = _load_standardize_prompt()
    assert isinstance(result, str)
    assert len(result) > 0


def test_load_standardize_prompt_caches_result(reset_prompt_cache):
    """Calling twice returns the same cached string; _STANDARDIZE_PROMPT_CACHE is populated."""
    result1 = _load_standardize_prompt()
    # After the first call, the module-level cache must be populated.
    assert _bs_module._STANDARDIZE_PROMPT_CACHE is not None
    result2 = _load_standardize_prompt()
    assert result1 == result2


def test_load_standardize_prompt_replaces_context_placeholder(reset_prompt_cache):
    """When no project/api_base provided, {{#context#}} is replaced (with empty string)."""
    fake_prompt = "SYSTEM PROMPT\n{{#context#}}\nEND"
    with patch.object(_bs_module, "_load_raw_standardize_prompt", return_value=fake_prompt), \
         patch.object(_bs_module, "_load_project_knowledge") as mock_knowledge:
        result = _load_standardize_prompt()
    assert "{{#context#}}" not in result
    assert "SYSTEM PROMPT" in result
    assert "END" in result
    # When project is empty, _load_project_knowledge must NOT be called.
    assert mock_knowledge.call_count == 0


def test_load_standardize_prompt_with_knowledge_injection(reset_prompt_cache):
    """When project+api_base provided, _load_project_knowledge is called and knowledge replaces {{#context#}}."""
    fake_prompt = "SYSTEM PROMPT\n{{#context#}}\nEND"
    fake_knowledge = "PROJECT KNOWLEDGE TEXT"
    with patch.object(_bs_module, "_load_raw_standardize_prompt", return_value=fake_prompt), \
         patch.object(_bs_module, "_load_project_knowledge", return_value=fake_knowledge) as mock_knowledge:
        result = _load_standardize_prompt(project="test", api_base="http://localhost:5001")
    assert "{{#context#}}" not in result
    assert "PROJECT KNOWLEDGE TEXT" in result
    # _load_project_knowledge was called with the project and api_base.
    mock_knowledge.assert_called_once_with("test", "http://localhost:5001")


def test_load_standardize_prompt_fallback_to_inline(reset_prompt_cache):
    """When prompt file not found (raw returns inline fallback), _load_standardize_prompt returns it as-is.

    The inline fallback has no {{#context#}} placeholder, so no knowledge
    injection is attempted — the prompt is returned unchanged.
    """
    with patch.object(_bs_module, "_load_raw_standardize_prompt", return_value=_INLINE_STANDARDIZE_PROMPT_FALLBACK):
        result = _load_standardize_prompt(project="test", api_base="http://localhost:5001")
    assert result == _INLINE_STANDARDIZE_PROMPT_FALLBACK


# ─────────────────────────────────────────────────────────────────────────────
# Test Group 2: _load_project_knowledge (Task 12.9)
# ─────────────────────────────────────────────────────────────────────────────


def test_load_project_knowledge_caches_result(reset_knowledge_cache):
    """Calling twice with same project returns cached value (API called once)."""
    mock_requests = _mock_requests(success_payload={"Tag": 1, "Data": "knowledge text"})
    with patch.object(_bs_module, "requests", mock_requests):
        result1 = _load_project_knowledge("test", "http://localhost:5001")
        result2 = _load_project_knowledge("test", "http://localhost:5001")
    assert result1 == "knowledge text"
    assert result2 == "knowledge text"
    # API was called only once (second call used cache).
    assert mock_requests.get.call_count == 1


def test_load_project_knowledge_returns_empty_on_api_failure(reset_knowledge_cache):
    """When API returns non-200, returns empty string."""
    mock_requests = _mock_requests(
        success_payload={"Message": "error"}, status_code=500,
    )
    with patch.object(_bs_module, "requests", mock_requests):
        result = _load_project_knowledge("test", "http://localhost:5001")
    assert result == ""


def test_load_project_knowledge_returns_empty_on_network_error(reset_knowledge_cache):
    """When requests.get raises, returns empty string."""
    mock_requests = MagicMock()
    mock_requests.RequestException = Exception
    mock_requests.exceptions = MagicMock(RequestException=Exception)
    mock_requests.get.side_effect = Exception("connection refused")
    with patch.object(_bs_module, "requests", mock_requests):
        result = _load_project_knowledge("test", "http://localhost:5001")
    assert result == ""


def test_load_project_knowledge_returns_empty_when_no_data(reset_knowledge_cache):
    """When API returns Data='' or Data=null, returns empty string."""
    # Sub-test 1: Data is an empty string.
    mock_requests_empty = _mock_requests(success_payload={"Tag": 1, "Data": ""})
    with patch.object(_bs_module, "requests", mock_requests_empty):
        result_empty = _load_project_knowledge("test_empty", "http://localhost:5001")
    assert result_empty == ""

    # Clear cache so the next sub-test hits the API.
    _bs_module._knowledge_cache.clear()

    # Sub-test 2: Data is null (None).
    mock_requests_null = _mock_requests(success_payload={"Tag": 1, "Data": None})
    with patch.object(_bs_module, "requests", mock_requests_null):
        result_null = _load_project_knowledge("test_null", "http://localhost:5001")
    assert result_null == ""


def test_load_project_knowledge_returns_text_on_success(reset_knowledge_cache):
    """When API returns Data='knowledge text', returns the text."""
    mock_requests = _mock_requests(success_payload={"Tag": 1, "Data": "knowledge text"})
    with patch.object(_bs_module, "requests", mock_requests):
        result = _load_project_knowledge("test", "http://localhost:5001")
    assert result == "knowledge text"


# ─────────────────────────────────────────────────────────────────────────────
# Test Group 3: _load_case_steps_from_api (Task 12.2)
# ─────────────────────────────────────────────────────────────────────────────


def test_load_case_steps_handles_null_intent_hints():
    """When API returns Data=null (legacy case), the case is skipped (empty list)."""
    mock_requests = _mock_requests(success_payload={"Tag": 1, "Data": None})
    with patch.object(_bs_module, "requests", mock_requests):
        steps = _load_case_steps_from_api([1], "http://localhost:5001")
    assert steps == []


def test_load_case_steps_handles_synthesized_entries():
    """When API returns Data with Target=null entries, _reconstruct_action_text returns Action as-is."""
    mock_requests = _mock_requests(success_payload={
        "Tag": 1,
        "Data": [
            {"StepNo": 1, "Action": "Click 'Login' button", "Target": None},
            {"StepNo": 2, "Action": "Fill 'Username' input with value 'admin'", "Target": None},
        ],
    })
    with patch.object(_bs_module, "requests", mock_requests):
        steps = _load_case_steps_from_api([1], "http://localhost:5001")
    assert len(steps) == 2
    assert steps[0]["action"] == "Click 'Login' button"
    assert steps[0]["step_no"] == 1
    assert steps[0]["case_id"] == 1
    assert steps[1]["action"] == "Fill 'Username' input with value 'admin'"
    assert steps[1]["step_no"] == 2


def test_load_case_steps_skips_non_dict_entries():
    """Non-dict entries in Data list are skipped."""
    mock_requests = _mock_requests(success_payload={
        "Tag": 1,
        "Data": [
            "not a dict",
            42,
            None,
            {"StepNo": 1, "Action": "click", "Target": {"type": "button", "semantic_locator": {"label": "Save"}}},
        ],
    })
    with patch.object(_bs_module, "requests", mock_requests):
        steps = _load_case_steps_from_api([1], "http://localhost:5001")
    assert len(steps) == 1
    assert steps[0]["action"] == "click 'Save' button"


def test_load_case_steps_handles_api_network_error():
    """Network error on one case doesn't block others."""
    success_resp = MagicMock()
    success_resp.status_code = 200
    success_resp.text = ""
    success_resp.json.return_value = {
        "Tag": 1,
        "Data": [
            {"StepNo": 1, "Action": "click", "Target": {"type": "button", "semantic_locator": {"label": "Save"}}},
        ],
    }
    mock_requests = MagicMock()
    mock_requests.RequestException = Exception
    mock_requests.exceptions = MagicMock(RequestException=Exception)
    # First call (case 1) raises, second call (case 2) succeeds.
    mock_requests.get.side_effect = [Exception("connection refused"), success_resp]
    with patch.object(_bs_module, "requests", mock_requests):
        steps = _load_case_steps_from_api([1, 2], "http://localhost:5001")
    # Only case 2's steps are loaded.
    assert len(steps) == 1
    assert steps[0]["case_id"] == 2


# ─────────────────────────────────────────────────────────────────────────────
# Test Group 4: _reconstruct_action_text (Task 12.2)
# ─────────────────────────────────────────────────────────────────────────────


def test_reconstruct_action_text_returns_verb_when_target_null():
    """When Target is null, returns Action as-is (full action text from TestStepComplete)."""
    entry = {"StepNo": 1, "Action": "Click 'Login' button", "Target": None}
    result = _reconstruct_action_text(entry)
    assert result == "Click 'Login' button"


def test_reconstruct_action_text_combines_verb_and_label():
    """When Target has semantic_locator.label, returns 'verb 'label' type'."""
    entry = {
        "Action": "click",
        "Target": {
            "type": "button",
            "semantic_locator": {"label": "Save"},
        },
    }
    result = _reconstruct_action_text(entry)
    assert "click" in result
    assert "'Save'" in result
    assert "button" in result
    assert result == "click 'Save' button"


# ─────────────────────────────────────────────────────────────────────────────
# Test Group 5: BatchStandardizer with project+api_base (Task 12.9)
# ─────────────────────────────────────────────────────────────────────────────


def test_batch_standardizer_accepts_project_and_api_base():
    """BatchStandardizer(project=..., api_base=...) stores _project and _api_base."""
    std = BatchStandardizer(
        llm_client=MagicMock(),
        cache=StandardizeCache(),
        project="test",
        api_base="http://localhost:5001",
    )
    assert std._project == "test"
    assert std._api_base == "http://localhost:5001"


def test_batch_standardizer_passes_project_to_prompt():
    """_build_batch_prompt and _build_single_prompt pass self._project and self._api_base to _load_standardize_prompt."""
    std = BatchStandardizer(
        llm_client=MagicMock(),
        cache=StandardizeCache(),
        project="test",
        api_base="http://localhost:5001",
    )
    step = {"case_id": 1, "step_no": 1, "action": "Click 'Save' button"}
    with patch.object(_bs_module, "_load_standardize_prompt", return_value="FAKE PROMPT") as mock_prompt:
        std._build_batch_prompt([step])
        std._build_single_prompt(step)
    # Both prompt-building methods must call _load_standardize_prompt with
    # (project, api_base) as positional args.
    assert mock_prompt.call_count == 2
    for call_obj in mock_prompt.call_args_list:
        args, kwargs = call_obj
        if args:
            assert args[0] == "test"
            assert args[1] == "http://localhost:5001"
        else:
            assert kwargs.get("project") == "test"
            assert kwargs.get("api_base") == "http://localhost:5001"


# ─────────────────────────────────────────────────────────────────────────────
# Test Group 6: _persist_to_db (Task 12.4+12.6, unify-harness-update-flow Task 1)
# ─────────────────────────────────────────────────────────────────────────────


def _make_hint(action="click", label="Save", llm_fallback_eligible=False):
    """Build a minimal IntentHint dict for persist tests."""
    return {
        "action": action,
        "target_type": "button",
        "label": label,
        "llm_fallback_eligible": llm_fallback_eligible,
    }


def _intent_hints_post_calls(mock_requests):
    """Filter mock_requests.post calls to only the UpdateIntentHints endpoint.

    _persist_to_db makes two POSTs per successful case (UpdateIntentHints +
    UpdateTestStepComplete). These tests focus on the IntentHints grouping /
    sorting / fields, so we filter to just the UpdateIntentHints calls.
    """
    return [
        call_obj for call_obj in mock_requests.post.call_args_list
        if "UpdateIntentHints" in str(call_obj)
    ]


def test_persist_groups_by_case_id():
    """Entries with different case_ids are grouped correctly (one POST per case)."""
    hints = {
        (1, 1): _make_hint(label="Save"),
        (2, 1): _make_hint(label="Delete"),
    }
    mock_requests = MagicMock()
    mock_requests.RequestException = Exception
    mock_requests.exceptions = MagicMock(RequestException=Exception)
    success_resp = MagicMock()
    success_resp.status_code = 200
    success_resp.json.return_value = {"Tag": 1}
    mock_requests.post.return_value = success_resp
    with patch.object(_bs_module, "requests", mock_requests):
        counts = _persist_to_db([1, 2], hints, "http://localhost:5001")
    # Both IntentHints + TSC persisted for each case.
    assert counts["intent_hints_persisted"] == 2
    assert counts["tsc_persisted"] == 2
    # Each case → 1 UpdateIntentHints POST + 1 UpdateTestStepComplete POST = 4.
    intent_calls = _intent_hints_post_calls(mock_requests)
    assert len(intent_calls) == 2
    # Each UpdateIntentHints POST must target the correct case_id.
    call_case_ids = [
        call_obj.kwargs.get("params", {}).get("caseId")
        for call_obj in intent_calls
    ]
    assert set(call_case_ids) == {1, 2}
    # Each UpdateIntentHints POST body must contain exactly 1 entry (grouped).
    for call_obj in intent_calls:
        body = call_obj.kwargs.get("json", {})
        entries = json.loads(body["IntentHints"])
        assert len(entries) == 1


def test_persist_sorts_by_step_no():
    """Entries within a case are sorted by StepNo in the persisted JSON."""
    hints = {
        (1, 3): _make_hint(label="Third"),
        (1, 1): _make_hint(label="First"),
        (1, 2): _make_hint(label="Second"),
    }
    mock_requests = MagicMock()
    mock_requests.RequestException = Exception
    mock_requests.exceptions = MagicMock(RequestException=Exception)
    success_resp = MagicMock()
    success_resp.status_code = 200
    success_resp.json.return_value = {"Tag": 1}
    mock_requests.post.return_value = success_resp
    with patch.object(_bs_module, "requests", mock_requests):
        _persist_to_db([1], hints, "http://localhost:5001")
    # Extract the IntentHints JSON from the UpdateIntentHints POST body.
    intent_calls = _intent_hints_post_calls(mock_requests)
    assert len(intent_calls) == 1
    body = intent_calls[0].kwargs.get("json", {})
    entries = json.loads(body["IntentHints"])
    step_nos = [e["StepNo"] for e in entries]
    assert step_nos == [1, 2, 3]


def test_persist_handles_api_failure():
    """API failure on one case doesn't block others."""
    hints = {
        (1, 1): _make_hint(label="Save"),
        (2, 1): _make_hint(label="Delete"),
    }
    success_resp = MagicMock()
    success_resp.status_code = 200
    success_resp.json.return_value = {"Tag": 1}
    mock_requests = MagicMock()
    mock_requests.RequestException = Exception
    mock_requests.exceptions = MagicMock(RequestException=Exception)
    # Case 1's UpdateIntentHints POST raises; case 1 is skipped (no TSC POST).
    # Case 2's UpdateIntentHints + UpdateTestStepComplete both succeed.
    mock_requests.post.side_effect = [
        Exception("connection refused"),  # case 1 UpdateIntentHints
        success_resp,  # case 2 UpdateIntentHints
        success_resp,  # case 2 UpdateTestStepComplete
    ]
    with patch.object(_bs_module, "requests", mock_requests):
        counts = _persist_to_db([1, 2], hints, "http://localhost:5001")
    assert counts["intent_hints_persisted"] == 1  # Only case 2 succeeded.
    assert counts["tsc_persisted"] == 1


def test_persist_includes_llm_fallback_eligible():
    """The LlmFallbackEligible field is included in the persisted JSON."""
    hints = {
        (1, 1): _make_hint(label="Save", llm_fallback_eligible=True),
    }
    mock_requests = MagicMock()
    mock_requests.RequestException = Exception
    mock_requests.exceptions = MagicMock(RequestException=Exception)
    success_resp = MagicMock()
    success_resp.status_code = 200
    success_resp.json.return_value = {"Tag": 1}
    mock_requests.post.return_value = success_resp
    with patch.object(_bs_module, "requests", mock_requests):
        _persist_to_db([1], hints, "http://localhost:5001")
    intent_calls = _intent_hints_post_calls(mock_requests)
    assert len(intent_calls) == 1
    body = intent_calls[0].kwargs.get("json", {})
    entries = json.loads(body["IntentHints"])
    assert len(entries) == 1
    assert entries[0]["LlmFallbackEligible"] is True
