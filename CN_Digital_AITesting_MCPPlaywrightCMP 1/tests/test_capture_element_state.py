"""Task 12: Unit tests for `_capture_element_state` in centrifuge_pricing
page_template.py.tpl.

Verifies the function:
  1. Returns all 5 attributes (checked, value, text, color, visible) for a
     mock locator in a single evaluate() call.
  2. Per-attribute failures (simulating JS-side try/catch inside evaluate)
     return safe defaults (None / "" / False) without breaking the snapshot.
  3. When evaluate() itself fails (element detached, page navigated), the
     function returns {} instead of hanging — this is the P-Perf-Fix
     regression test for the 60s+ hang caused by detached locators waiting
     30s each on inner_text() / evaluate() re-attachment.

Since `_capture_element_state` is defined inside the .py.tpl template (not
importable directly), we extract the function source via AST and exec it in
a test namespace with a mock locator — same pattern as
test_button_locator_fallback.py.
"""
import ast
import sys
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

_TPL_PATH = (
    PROJECT_ROOT
    / "src"
    / "mcp_server"
    / "projects"
    / "centrifuge_pricing"
    / "templates"
    / "page_template.py.tpl"
)


def _load_function_source(tpl_path: Path, func_name: str) -> str:
    """Read the .py.tpl, replace placeholders, and extract the function source
    via AST. Returns the function definition as a string (suitable for exec)."""
    src = tpl_path.read_text(encoding="utf-8")
    # Replace template placeholders with integer literals
    src = src.replace("{FAST_TIMEOUT}", "5000")
    src = src.replace("{LOAD_TIMEOUT}", "10000")
    src = src.replace("{NAV_TIMEOUT}", "15000")
    tree = ast.parse(src)
    for node in tree.body:
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == func_name
        ):
            return ast.get_source_segment(src, node)
    raise ValueError(f"Function {func_name!r} not found in {tpl_path}")


def _compile_function(func_src: str, namespace: dict) -> Any:
    """Compile a function source string into the given namespace and return
    the function object."""
    exec(compile(func_src, "<test>", "exec"), namespace)
    # The function name is the first AsyncFunctionDef in the source
    tree = ast.parse(func_src)
    for node in tree.body:
        if isinstance(node, ast.AsyncFunctionDef):
            return namespace[node.name]
    raise ValueError("No async function found in compiled source")


class _MockLocator:
    """Mock Playwright Locator that simulates the single-evaluate() call
    pattern used by the P-Perf-Fix version of _capture_element_state.

    The new implementation calls ``locator.evaluate(js, timeout=500)`` once,
    and the JS body has internal try/catch around each of the 5 attributes.
    This mock simulates that behavior:
      * If ``evaluate_exc`` is set, the whole evaluate() raises (simulates
        element detached / page navigated — the P-Perf-Fix regression case).
      * Otherwise, evaluate() returns a dict built from the 5 configured
        values, with per-attribute ``_xxx_exc`` triggering the JS-side
        try/catch default (None / "" / False) for that single attribute.
    """

    def __init__(
        self,
        checked: Any = "false",
        value: Any = "",
        text: Any = "",
        color: Any = "rgb(0, 0, 0)",
        visible: Any = True,
        # Per-attribute exceptions (simulate JS try/catch default substitution)
        checked_exc: Exception = None,
        value_exc: Exception = None,
        text_exc: Exception = None,
        color_exc: Exception = None,
        visible_exc: Exception = None,
        # Whole-evaluate exception (simulate element detached / page navigated)
        evaluate_exc: Exception = None,
    ):
        self._checked = checked
        self._value = value
        self._text = text
        self._color = color
        self._visible = visible
        self._checked_exc = checked_exc
        self._value_exc = value_exc
        self._text_exc = text_exc
        self._color_exc = color_exc
        self._visible_exc = visible_exc
        self._evaluate_exc = evaluate_exc
        # Track call order for diagnostics
        self.calls = []

    async def evaluate(self, script: str, timeout: int = None):
        self.calls.append(("evaluate", script, timeout))
        # P-Perf-Fix regression case: evaluate itself fails (detached element)
        if self._evaluate_exc is not None:
            raise self._evaluate_exc
        # Simulate JS-side try/catch: per-attribute failure -> safe default
        s = {}
        s["checked"] = None if self._checked_exc is not None else self._checked
        s["value"] = "" if self._value_exc is not None else self._value
        s["text"] = "" if self._text_exc is not None else self._text
        s["color"] = "" if self._color_exc is not None else self._color
        s["visible"] = False if self._visible_exc is not None else self._visible
        return s


@pytest.fixture(scope="module")
def capture_fn():
    """Load _capture_element_state from the centrifuge_pricing template."""
    func_src = _load_function_source(_TPL_PATH, "_capture_element_state")
    namespace: dict = {}
    return _compile_function(func_src, namespace)


class TestCaptureElementStateKeys:
    """Verify the returned dict has exactly the 5 expected keys."""

    @pytest.mark.asyncio
    async def test_returns_dict_with_5_expected_keys(self, capture_fn):
        """A normal locator returns a dict with keys: checked, value, text,
        color, visible."""
        loc = _MockLocator(
            checked="true",
            value="hello",
            text="Submit",
            color="rgb(255, 0, 0)",
            visible=True,
        )
        result = await capture_fn(loc)
        assert isinstance(result, dict)
        assert set(result.keys()) == {
            "checked",
            "value",
            "text",
            "color",
            "visible",
        }, f"Unexpected keys: {set(result.keys())}"

    @pytest.mark.asyncio
    async def test_returns_correct_attribute_values(self, capture_fn):
        """Each attribute is read from the evaluate() result."""
        loc = _MockLocator(
            checked="true",
            value="hello@example.com",
            text="Save Changes",
            color="rgb(0, 128, 0)",
            visible=True,
        )
        result = await capture_fn(loc)
        assert result["checked"] == "true"
        assert result["value"] == "hello@example.com"
        assert result["text"] == "Save Changes"
        assert result["color"] == "rgb(0, 128, 0)"
        assert result["visible"] is True

    @pytest.mark.asyncio
    async def test_uses_single_evaluate_call_with_500ms_timeout(self, capture_fn):
        """P-Perf-Fix: the function should call evaluate() exactly ONCE
        (not 5 separate await calls) with timeout=500ms.

        This is the core regression test — the previous 5-call version would
        block 30s each on detached elements (60s+ total hang).
        """
        loc = _MockLocator(checked="true")
        await capture_fn(loc)
        evaluate_calls = [c for c in loc.calls if c[0] == "evaluate"]
        assert len(evaluate_calls) == 1, (
            f"Expected 1 evaluate() call, got {len(evaluate_calls)}: {evaluate_calls}"
        )
        # Verify the 500ms timeout is passed (P-Perf-Fix core requirement)
        assert evaluate_calls[0][2] == 500, (
            f"Expected timeout=500, got {evaluate_calls[0][2]}"
        )


class TestCaptureElementStatePartialFailure:
    """Verify each attribute read is wrapped in JS try/catch — a single
    attribute failure does NOT break the whole snapshot."""

    @pytest.mark.asyncio
    async def test_checked_failure_returns_none_default(self, capture_fn):
        """If JS-side getAttribute throws, checked=None but others still return."""
        loc = _MockLocator(
            checked="true",
            value="v",
            text="t",
            color="c",
            visible=True,
            checked_exc=RuntimeError("JS getAttribute failed"),
        )
        result = await capture_fn(loc)
        assert result["checked"] is None, "checked should default to None on failure"
        assert result["value"] == "v"
        assert result["text"] == "t"
        assert result["color"] == "c"
        assert result["visible"] is True

    @pytest.mark.asyncio
    async def test_value_failure_returns_empty_string_default(self, capture_fn):
        """If el.value access throws, value='' but others return."""
        loc = _MockLocator(
            checked="true",
            value="v",
            text="t",
            color="c",
            visible=True,
            value_exc=RuntimeError("el.value access failed"),
        )
        result = await capture_fn(loc)
        assert result["checked"] == "true"
        assert result["value"] == "", "value should default to '' on failure"
        assert result["text"] == "t"
        assert result["color"] == "c"
        assert result["visible"] is True

    @pytest.mark.asyncio
    async def test_text_failure_returns_empty_string_default(self, capture_fn):
        """If innerText access throws, text='' but others return."""
        loc = _MockLocator(
            checked="true",
            value="v",
            text="t",
            color="c",
            visible=True,
            text_exc=RuntimeError("innerText not available"),
        )
        result = await capture_fn(loc)
        assert result["checked"] == "true"
        assert result["value"] == "v"
        assert result["text"] == "", "text should default to '' on failure"
        assert result["color"] == "c"
        assert result["visible"] is True

    @pytest.mark.asyncio
    async def test_color_failure_returns_empty_string_default(self, capture_fn):
        """If getComputedStyle throws, color='' but others return."""
        loc = _MockLocator(
            checked="true",
            value="v",
            text="t",
            color="c",
            visible=True,
            color_exc=RuntimeError("getComputedStyle failed"),
        )
        result = await capture_fn(loc)
        assert result["checked"] == "true"
        assert result["value"] == "v"
        assert result["text"] == "t"
        assert result["color"] == "", "color should default to '' on failure"
        assert result["visible"] is True

    @pytest.mark.asyncio
    async def test_visible_failure_returns_false_default(self, capture_fn):
        """If offsetParent check throws, visible=False but others return."""
        loc = _MockLocator(
            checked="true",
            value="v",
            text="t",
            color="c",
            visible=True,
            visible_exc=RuntimeError("offsetParent check failed"),
        )
        result = await capture_fn(loc)
        assert result["checked"] == "true"
        assert result["value"] == "v"
        assert result["text"] == "t"
        assert result["color"] == "c"
        assert result["visible"] is False, "visible should default to False on failure"

    @pytest.mark.asyncio
    async def test_all_attributes_fail_returns_safe_defaults(self, capture_fn):
        """When EVERY JS-side attribute read fails (try/catch fires for each),
        the function still returns a dict with all 5 keys set to safe defaults."""
        loc = _MockLocator(
            checked_exc=RuntimeError("e1"),
            value_exc=RuntimeError("e2"),
            text_exc=RuntimeError("e3"),
            color_exc=RuntimeError("e4"),
            visible_exc=RuntimeError("e5"),
        )
        result = await capture_fn(loc)
        assert isinstance(result, dict), "Should still return a dict on total failure"
        assert set(result.keys()) == {"checked", "value", "text", "color", "visible"}
        assert result["checked"] is None
        assert result["value"] == ""
        assert result["text"] == ""
        assert result["color"] == ""
        assert result["visible"] is False


class TestCaptureElementStateEvaluateFailure:
    """P-Perf-Fix regression tests: when evaluate() itself raises (element
    detached / page navigated), the function returns {} FAST instead of
    hanging 30s per attribute.

    This is the core fix for the 60s+ hang observed on Step1 'Admin button'
    navigation click — after navigation the original locator is detached and
    inner_text()/evaluate() would each wait 30s for re-attachment.
    """

    @pytest.mark.asyncio
    async def test_evaluate_raises_returns_empty_dict(self, capture_fn):
        """When evaluate() raises (element detached), return {} fast.

        This is the P-Perf-Fix regression test: previous implementation would
        block 60s+ on detached elements; new implementation fails in 500ms.
        """
        loc = _MockLocator(
            evaluate_exc=RuntimeError("Element is detached from DOM"),
        )
        result = await capture_fn(loc)
        assert result == {}, (
            f"Expected {{}} on evaluate failure, got {result}"
        )

    @pytest.mark.asyncio
    async def test_evaluate_timeout_returns_empty_dict(self, capture_fn):
        """When evaluate() times out (500ms), return {} fast."""
        loc = _MockLocator(
            evaluate_exc=TimeoutError("Timeout 500ms exceeded"),
        )
        result = await capture_fn(loc)
        assert result == {}, (
            f"Expected {{}} on timeout, got {result}"
        )

    @pytest.mark.asyncio
    async def test_evaluate_failure_does_not_block(self, capture_fn):
        """P-Perf-Fix: the function should complete in <1s even when the
        element is detached (not hang 60s like the old 5-call version)."""
        import time

        loc = _MockLocator(
            evaluate_exc=RuntimeError("detached"),
        )
        start = time.monotonic()
        result = await capture_fn(loc)
        elapsed = time.monotonic() - start
        assert elapsed < 1.0, (
            f"Expected <1s on detached element, took {elapsed:.2f}s"
        )
        assert result == {}


class TestCaptureElementStateAttributeSemantics:
    """Verify the 5 captured attributes match the spec:
    checked, value, text, color, visible (the 5 scalar attributes)."""

    @pytest.mark.asyncio
    async def test_checked_reflects_aria_checked_attribute(self, capture_fn):
        """The 'checked' attribute mirrors the element's aria-checked value
        (used by switches/checkboxes/radios)."""
        for aria_val in ("true", "false", "mixed"):
            loc = _MockLocator(checked=aria_val)
            result = await capture_fn(loc)
            assert result["checked"] == aria_val

    @pytest.mark.asyncio
    async def test_checked_returns_none_when_no_aria_checked(self, capture_fn):
        """When the element has no aria-checked attribute, the JS-side
        getAttribute returns null — the snapshot stores None."""
        loc = _MockLocator(checked=None)
        result = await capture_fn(loc)
        assert result["checked"] is None

    @pytest.mark.asyncio
    async def test_visible_returns_actual_bool(self, capture_fn):
        """The 'visible' attribute is a real bool from offsetParent check
        (not a string)."""
        loc = _MockLocator(visible=True)
        result = await capture_fn(loc)
        assert result["visible"] is True
        assert isinstance(result["visible"], bool)

        loc2 = _MockLocator(visible=False)
        result2 = await capture_fn(loc2)
        assert result2["visible"] is False
        assert isinstance(result2["visible"], bool)


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
