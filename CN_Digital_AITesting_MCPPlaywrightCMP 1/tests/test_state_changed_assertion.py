"""Task 13: Unit tests for the `state_changed` assertion branch in
verify_runtime.py.tpl.

Verifies:
  1. state_changed PASSES when before.checked != after.checked
  2. state_changed FAILS when before.checked == after.checked (no change)
  3. state_changed returns a clear error when the referenced snapshot is missing
  4. state_changed supports all 5 attribute variants (checked, value, text,
     color, visible)
  5. state_changed validates that the attribute is one of the 5 allowed values

Approach: build the full verify_runtime script with `__INTENT_JSON__` and
`__STEP_VARIABLES_JSON__` placeholders replaced, wrap the entire script body
in `async def _verify_runtime(page):`, exec it, then invoke the function with
a mock page. This tests the ACTUAL template code end-to-end (no rewriting).

The state_changed branch returns early (does not touch `page` beyond the
initial wait_for_load_state which is itself try/excepted), so a minimal mock
page is sufficient.
"""
import ast
import json
import sys
import textwrap
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

_TPL_PATH = (
    PROJECT_ROOT
    / "src"
    / "mcp_server"
    / "verify_engine"
    / "templates"
    / "verify_runtime.py.tpl"
)


class _MockPage:
    """Minimal mock Playwright Page.

    The state_changed branch returns before interacting with the page (the
    initial wait_for_load_state at the top of the template is wrapped in
    try/except, so even a no-op is fine). We provide a few common methods
    just in case future branches need them.
    """

    async def wait_for_load_state(self, state: str, timeout: int = 10000):
        return None

    def locator(self, selector: str, **kwargs):
        return MagicMock()

    def get_by_role(self, role: str, name: str = None, **kwargs):
        return MagicMock()

    def get_by_text(self, text: str, exact: bool = False, **kwargs):
        return MagicMock()

    @property
    def url(self) -> str:
        return "http://localhost/test"

    @property
    def title(self) -> str:
        return "Test Page"


def _build_verify_function(intent_json: str, step_variables_json: str):
    """Build the verify_runtime script with placeholders replaced, wrap it in
    `async def _verify_runtime(page):`, compile, and return the function.

    This mirrors what build_verify_executor_sample_code does, plus the
    async-function wrapping needed to make the template (which uses top-level
    `await` and `return`) executable in unit tests.
    """
    src = _TPL_PATH.read_text(encoding="utf-8")
    safe_intent = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    safe_sv = step_variables_json.replace("\\", "\\\\").replace("'", "\\'")
    script = (
        src.replace("__INTENT_JSON__", safe_intent)
        .replace("__STEP_VARIABLES_JSON__", safe_sv)
        .replace("{FAST_TIMEOUT}", "5000")
        .replace("{LOAD_TIMEOUT}", "10000")
        .replace("{NAV_TIMEOUT}", "15000")
    )
    # Wrap the entire script body in an async function so top-level `await`
    # and `return` statements become valid.
    indented = textwrap.indent(script, "    ")
    wrapped = "async def _verify_runtime(page):\n" + indented
    namespace: dict = {}
    exec(compile(wrapped, "<verify_runtime>", "exec"), namespace)
    return namespace["_verify_runtime"]


def _build_state_changed_intent(
    ref_step: int,
    attribute: str = "checked",
) -> str:
    """Build a VerifyIntent JSON for a state_changed assertion."""
    return json.dumps({
        "action": "verify",
        "target": {
            "type": "text",
            "semantic_locator": {"context": "page", "label": ""},
            "ref_step": ref_step,
        },
        "assertion": {
            "type": "state_changed",
            "attribute": attribute,
        },
    })


def _build_step_variables_with_snapshot(
    ref_step: int,
    before: dict,
    after: dict,
) -> str:
    """Build a StepVariables JSON containing a snapshot for the given ref_step."""
    return json.dumps({
        f"step_{ref_step}_snapshot": {
            "before": before,
            "after": after,
        }
    })


@pytest.fixture(scope="module")
def mock_page():
    return _MockPage()


def _verified_detail(result: dict) -> dict:
    """Extract the assertion-specific detail dict from a verify result.

    On PASS: the detail is nested under result['verified'].
    On FAIL: the detail fields are flat at the top level of result.
    Returns the detail dict either way so tests can assert uniformly.
    """
    if result.get("status") == "passed":
        return result.get("verified") or {}
    return result


class TestStateChangedPasses:
    """state_changed passes when before[attr] != after[attr]."""

    @pytest.mark.asyncio
    async def test_checked_changes_from_false_to_true(self, mock_page):
        """before.checked=false, after.checked=true → assertion passes."""
        intent = _build_state_changed_intent(ref_step=3, attribute="checked")
        sv = _build_step_variables_with_snapshot(
            ref_step=3,
            before={"checked": "false"},
            after={"checked": "true"},
        )
        fn = _build_verify_function(intent, sv)
        raw = await fn(mock_page)
        result = json.loads(raw)
        assert result["status"] == "passed", f"Expected passed, got: {result}"
        detail = _verified_detail(result)
        assert detail.get("assertion") == "state_changed"
        assert detail.get("changed") is True
        assert detail.get("attribute") == "checked"
        assert detail.get("before") == "false"
        assert detail.get("after") == "true"

    @pytest.mark.asyncio
    async def test_checked_changes_from_true_to_false(self, mock_page):
        """before.checked=true, after.checked=false → assertion passes."""
        intent = _build_state_changed_intent(ref_step=2, attribute="checked")
        sv = _build_step_variables_with_snapshot(
            ref_step=2,
            before={"checked": "true"},
            after={"checked": "false"},
        )
        fn = _build_verify_function(intent, sv)
        raw = await fn(mock_page)
        result = json.loads(raw)
        assert result["status"] == "passed", f"Expected passed, got: {result}"
        detail = _verified_detail(result)
        assert detail.get("changed") is True


class TestStateChangedFails:
    """state_changed fails when before[attr] == after[attr] (no change)."""

    @pytest.mark.asyncio
    async def test_checked_unchanged_both_false(self, mock_page):
        """before.checked=false, after.checked=false → fails with
        STATE_NOT_CHANGED."""
        intent = _build_state_changed_intent(ref_step=3, attribute="checked")
        sv = _build_step_variables_with_snapshot(
            ref_step=3,
            before={"checked": "false"},
            after={"checked": "false"},
        )
        fn = _build_verify_function(intent, sv)
        raw = await fn(mock_page)
        result = json.loads(raw)
        assert result["status"] == "failed", f"Expected failed, got: {result}"
        assert result.get("_root_cause") == "STATE_NOT_CHANGED"
        assert "did not change" in result.get("error", "").lower()
        assert result.get("changed") is False
        # before/after values should be echoed in the failure for diagnostics
        assert result.get("before") == "false"
        assert result.get("after") == "false"

    @pytest.mark.asyncio
    async def test_checked_unchanged_both_true(self, mock_page):
        """before.checked=true, after.checked=true → fails."""
        intent = _build_state_changed_intent(ref_step=1, attribute="checked")
        sv = _build_step_variables_with_snapshot(
            ref_step=1,
            before={"checked": "true"},
            after={"checked": "true"},
        )
        fn = _build_verify_function(intent, sv)
        raw = await fn(mock_page)
        result = json.loads(raw)
        assert result["status"] == "failed"
        assert result.get("_root_cause") == "STATE_NOT_CHANGED"


class TestStateChangedMissingSnapshot:
    """state_changed returns a clear error when the snapshot is missing."""

    @pytest.mark.asyncio
    async def test_snapshot_key_absent(self, mock_page):
        """When step_<N>_snapshot is absent from StepVariables → fails with
        SNAPSHOT_NOT_FOUND."""
        intent = _build_state_changed_intent(ref_step=5, attribute="checked")
        # StepVariables has no step_5_snapshot key
        sv = json.dumps({"other_var": "x"})
        fn = _build_verify_function(intent, sv)
        raw = await fn(mock_page)
        result = json.loads(raw)
        assert result["status"] == "failed"
        assert result.get("_root_cause") == "SNAPSHOT_NOT_FOUND"
        assert "snapshot not found" in result.get("error", "").lower()
        assert result.get("snapshot_key") == "step_5_snapshot"
        assert result.get("ref_step") == 5

    @pytest.mark.asyncio
    async def test_snapshot_is_empty_dict(self, mock_page):
        """When step_<N>_snapshot is an empty dict → fails with
        SNAPSHOT_NOT_FOUND (treated as missing)."""
        intent = _build_state_changed_intent(ref_step=3, attribute="checked")
        sv = json.dumps({"step_3_snapshot": {}})
        fn = _build_verify_function(intent, sv)
        raw = await fn(mock_page)
        result = json.loads(raw)
        assert result["status"] == "failed"
        assert result.get("_root_cause") == "SNAPSHOT_NOT_FOUND"

    @pytest.mark.asyncio
    async def test_snapshot_is_not_a_dict(self, mock_page):
        """When step_<N>_snapshot is a string (corrupted) → fails with
        SNAPSHOT_NOT_FOUND."""
        intent = _build_state_changed_intent(ref_step=3, attribute="checked")
        sv = json.dumps({"step_3_snapshot": "not a dict"})
        fn = _build_verify_function(intent, sv)
        raw = await fn(mock_page)
        result = json.loads(raw)
        assert result["status"] == "failed"
        assert result.get("_root_cause") == "SNAPSHOT_NOT_FOUND"

    @pytest.mark.asyncio
    async def test_step_variables_empty(self, mock_page):
        """When StepVariables is empty ({}) → fails with SNAPSHOT_NOT_FOUND."""
        intent = _build_state_changed_intent(ref_step=1, attribute="checked")
        sv = json.dumps({})
        fn = _build_verify_function(intent, sv)
        raw = await fn(mock_page)
        result = json.loads(raw)
        assert result["status"] == "failed"
        assert result.get("_root_cause") == "SNAPSHOT_NOT_FOUND"


class TestStateChangedAttributeVariants:
    """state_changed supports all 5 attribute variants."""

    @pytest.mark.asyncio
    async def test_value_attribute(self, mock_page):
        """attribute='value' compares before.value vs after.value."""
        intent = _build_state_changed_intent(ref_step=1, attribute="value")
        sv = _build_step_variables_with_snapshot(
            ref_step=1,
            before={"value": "old@example.com"},
            after={"value": "new@example.com"},
        )
        fn = _build_verify_function(intent, sv)
        raw = await fn(mock_page)
        result = json.loads(raw)
        assert result["status"] == "passed"
        detail = _verified_detail(result)
        assert detail.get("attribute") == "value"
        assert detail.get("before") == "old@example.com"
        assert detail.get("after") == "new@example.com"
        assert detail.get("changed") is True

    @pytest.mark.asyncio
    async def test_text_attribute(self, mock_page):
        """attribute='text' compares before.text vs after.text."""
        intent = _build_state_changed_intent(ref_step=2, attribute="text")
        sv = _build_step_variables_with_snapshot(
            ref_step=2,
            before={"text": "Save"},
            after={"text": "Saved!"},
        )
        fn = _build_verify_function(intent, sv)
        raw = await fn(mock_page)
        result = json.loads(raw)
        assert result["status"] == "passed"
        detail = _verified_detail(result)
        assert detail.get("attribute") == "text"
        assert detail.get("changed") is True

    @pytest.mark.asyncio
    async def test_color_attribute(self, mock_page):
        """attribute='color' compares before.color vs after.color."""
        intent = _build_state_changed_intent(ref_step=3, attribute="color")
        sv = _build_step_variables_with_snapshot(
            ref_step=3,
            before={"color": "rgb(255, 0, 0)"},
            after={"color": "rgb(0, 128, 0)"},
        )
        fn = _build_verify_function(intent, sv)
        raw = await fn(mock_page)
        result = json.loads(raw)
        assert result["status"] == "passed"
        detail = _verified_detail(result)
        assert detail.get("attribute") == "color"
        assert detail.get("changed") is True

    @pytest.mark.asyncio
    async def test_visible_attribute(self, mock_page):
        """attribute='visible' compares before.visible vs after.visible."""
        intent = _build_state_changed_intent(ref_step=4, attribute="visible")
        sv = _build_step_variables_with_snapshot(
            ref_step=4,
            before={"visible": True},
            after={"visible": False},
        )
        fn = _build_verify_function(intent, sv)
        raw = await fn(mock_page)
        result = json.loads(raw)
        assert result["status"] == "passed"
        detail = _verified_detail(result)
        assert detail.get("attribute") == "visible"
        assert detail.get("changed") is True

    @pytest.mark.asyncio
    async def test_checked_attribute(self, mock_page):
        """attribute='checked' compares before.checked vs after.checked."""
        intent = _build_state_changed_intent(ref_step=5, attribute="checked")
        sv = _build_step_variables_with_snapshot(
            ref_step=5,
            before={"checked": "false"},
            after={"checked": "true"},
        )
        fn = _build_verify_function(intent, sv)
        raw = await fn(mock_page)
        result = json.loads(raw)
        assert result["status"] == "passed"
        detail = _verified_detail(result)
        assert detail.get("attribute") == "checked"
        assert detail.get("changed") is True


class TestStateChangedAttributeValidation:
    """state_changed validates that the attribute is one of the 5 allowed."""

    @pytest.mark.asyncio
    async def test_invalid_attribute_rejected(self, mock_page):
        """attribute='enabled' (not in allowed set) → fails with
        ASSERTION_INVALID."""
        intent = _build_state_changed_intent(ref_step=1, attribute="enabled")
        sv = _build_step_variables_with_snapshot(
            ref_step=1,
            before={"checked": "false"},
            after={"checked": "true"},
        )
        fn = _build_verify_function(intent, sv)
        raw = await fn(mock_page)
        result = json.loads(raw)
        assert result["status"] == "failed"
        assert result.get("_root_cause") == "ASSERTION_INVALID"
        assert "enabled" in result.get("error", "")
        assert result.get("attribute") == "enabled"

    @pytest.mark.asyncio
    async def test_invalid_attribute_disabled_rejected(self, mock_page):
        """attribute='disabled' (not in allowed set) → fails."""
        intent = _build_state_changed_intent(ref_step=1, attribute="disabled")
        sv = _build_step_variables_with_snapshot(
            ref_step=1,
            before={}, after={},
        )
        fn = _build_verify_function(intent, sv)
        raw = await fn(mock_page)
        result = json.loads(raw)
        assert result["status"] == "failed"
        assert result.get("_root_cause") == "ASSERTION_INVALID"


class TestStateChangedRefStepValidation:
    """state_changed validates the ref_step field."""

    @pytest.mark.asyncio
    async def test_missing_ref_step(self, mock_page):
        """When ref_step is absent from target → fails with ASSERTION_INVALID."""
        # Build an intent WITHOUT ref_step in target
        intent = json.dumps({
            "action": "verify",
            "target": {
                "type": "text",
                "semantic_locator": {"context": "page", "label": ""},
                # ref_step intentionally missing
            },
            "assertion": {
                "type": "state_changed",
                "attribute": "checked",
            },
        })
        sv = json.dumps({"step_3_snapshot": {"before": {}, "after": {}}})
        fn = _build_verify_function(intent, sv)
        raw = await fn(mock_page)
        result = json.loads(raw)
        assert result["status"] == "failed"
        assert result.get("_root_cause") == "ASSERTION_INVALID"
        assert "ref_step" in result.get("error", "").lower()

    @pytest.mark.asyncio
    async def test_ref_step_non_integer_string(self, mock_page):
        """When ref_step is a non-numeric string → fails with ASSERTION_INVALID."""
        intent = json.dumps({
            "action": "verify",
            "target": {
                "type": "text",
                "semantic_locator": {"context": "page", "label": ""},
                "ref_step": "abc",
            },
            "assertion": {
                "type": "state_changed",
                "attribute": "checked",
            },
        })
        sv = json.dumps({"step_3_snapshot": {"before": {}, "after": {}}})
        fn = _build_verify_function(intent, sv)
        raw = await fn(mock_page)
        result = json.loads(raw)
        assert result["status"] == "failed"
        assert result.get("_root_cause") == "ASSERTION_INVALID"
        assert "integer" in result.get("error", "").lower()

    @pytest.mark.asyncio
    async def test_ref_step_string_integer_accepted(self, mock_page):
        """When ref_step is a numeric string like '3' → accepted (int() works)."""
        intent = json.dumps({
            "action": "verify",
            "target": {
                "type": "text",
                "semantic_locator": {"context": "page", "label": ""},
                "ref_step": "3",  # string but numeric
            },
            "assertion": {
                "type": "state_changed",
                "attribute": "checked",
            },
        })
        sv = _build_step_variables_with_snapshot(
            ref_step=3,
            before={"checked": "false"},
            after={"checked": "true"},
        )
        fn = _build_verify_function(intent, sv)
        raw = await fn(mock_page)
        result = json.loads(raw)
        # Should pass — int("3") works
        assert result["status"] == "passed", f"Numeric string ref_step should work: {result}"
        detail = _verified_detail(result)
        assert detail.get("ref_step") == 3


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
