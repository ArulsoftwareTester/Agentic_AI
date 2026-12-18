"""P-Fix-PageLoads: page-level existence assertion fallback tests.

Verifies the verify_runtime.py.tpl L2854-2883 fix that adds a page-level
content fallback when visible assertion has empty label + context=page +
target_type=body + expectation mentions loads/loaded/dashboard/stable/
refreshed/remains.

Bug context:
  - case_generator emits generic intent_hint for page-level verify steps:
    {context:"page", action:"verify", target_type:"body", expected:true}
  - No label, no assertion schema -> verify_intent.py default branch (P-Fix20)
    returns {type:"visible", expected:True} but verify_runtime visible branch
    needs a label to locate an element -> _el=None -> ELEMENT_NOT_FOUND.
  - This fix adds fallback: check page body has non-empty content (not loading
    skeleton) as a proxy for "page loaded successfully".

Evidence: runGuid=2953e0aa-3e3c-4835-b22e-446e18fc7332 Step4
  Action: Verify The capability insights dashboard loads with metrics
  Error: Visibility mismatch for: (empty), expected_visible=true,
         actual_visible=false, _root_cause=ELEMENT_NOT_FOUND

Affects: 6 cases in testing_coworker share 2 unique actions
  (loads/loaded pattern):
  - "Verify The capability insights dashboard loads with metrics"
  - "Verify The dashboard data is refreshed with the latest metrics"
"""
import asyncio
import json
import sys
import textwrap
from pathlib import Path
from unittest.mock import MagicMock, AsyncMock

import pytest

PROJECT_ROOT = Path(__file__).parent.parent.parent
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


# ─────────────────────────────────────────────────────────────────────────────
# Mock page that can be configured to return different evaluate() results
# ─────────────────────────────────────────────────────────────────────────────


class _MockLocator:
    """Minimal mock locator for `page.locator("body")` fallback."""

    async def is_visible(self, timeout: int = 3000) -> bool:
        return True


class _ConfigurableMockPage:
    """Mock Playwright Page whose evaluate() returns configurable results.

    The page-level fallback in verify_runtime.py.tpl calls page.evaluate() with
    a JS script that probes body.innerText + skeleton visibility. We configure
    this mock to return:
      - long_body_text=True: body.innerText has >100 chars, no skeleton visible
      - long_body_text=False: body.innerText is empty (page still loading)
      - skeleton_visible=True: skeleton element is visible (page still loading)
      - body_text_override: explicit body text (when test needs specific content)
    """

    def __init__(
        self,
        *,
        long_body_text: bool = True,
        skeleton_visible: bool = False,
        body_text_override: str = None,
    ):
        self._long_body_text = long_body_text
        self._skeleton_visible = skeleton_visible
        self._body_text_override = body_text_override
        self._body_locator = _MockLocator()

    async def wait_for_load_state(self, state: str, timeout: int = 10000):
        return None

    def locator(self, selector: str, **kwargs):
        # Return body locator for "body" selector (the fallback sets
        # _el = page.locator("body"))
        if selector == "body":
            return self._body_locator
        return MagicMock()

    def get_by_role(self, role: str, name: str = None, **kwargs):
        return MagicMock()

    def get_by_text(self, text: str, exact: bool = False, **kwargs):
        return MagicMock()

    def get_by_label(self, text: str, exact: bool = False, **kwargs):
        return MagicMock()

    def get_by_placeholder(self, text: str, exact: bool = False, **kwargs):
        return MagicMock()

    async def evaluate(self, script: str, *args, **kwargs):
        # The fallback's JS probes BOTH body.innerText AND skeleton visibility
        # in a single evaluate call. The B22 fix changed the JS return logic to:
        #   `return (skelVisible && text.length < 100) ? '' : text;`
        # i.e. skeleton blocks ONLY when body is essentially empty (<100 chars);
        # when body already has substantial content (>=100 chars), the page is
        # considered loaded even if a residual Spin wrapper (e.g.
        # ai-testing-spin-nested-loading container) is still present.
        #
        # This mock simulates the new B22 logic by:
        # - Returning '' when skeleton_visible=True AND body text < 100 chars
        #   (page truly loading — skeleton covers empty body)
        # - Returning body text otherwise (page loaded — even if skeleton
        #   wrappers are present, body has real content)
        if "document.body" in script or "skeleton" in script:
            # Determine the body text value the JS would have read
            if self._body_text_override is not None:
                body_text = self._body_text_override
            elif not self._long_body_text:
                body_text = ""  # empty body -> page still loading
            else:
                # Realistic non-empty body text (>100 chars) to pass the
                # `len > 100` gate in the fallback
                body_text = (
                    "Testing Coworker Dashboard\n\n"
                    "Capability Insights\nMetrics Overview\n"
                    "Total Cases: 1404\nActive Suites: 21\nBatch Runs: 1\n"
                    "Recently executed runs with detailed metrics and trends."
                )
            # B22 fix: skeleton blocks ONLY when body is essentially empty
            if self._skeleton_visible and len(body_text) < 100:
                return ""  # page truly loading (skeleton + empty body)
            return body_text
        # Default: no-op
        return None

    async def wait_for_selector(self, selector: str, **kwargs):
        return MagicMock()

    @property
    def url(self) -> str:
        return "http://localhost:5173/capability-insights"

    @property
    def title(self) -> str:
        return "Testing Coworker"

    @property
    def frames(self) -> list:
        return []

    @property
    def main_frame(self) -> "_ConfigurableMockPage":
        return self


def _build_verify_function(intent_json: str, step_variables_json: str = "{}"):
    """Build the verify_runtime script with placeholders replaced, wrap it in
    `async def _verify_runtime(page):`, compile, and return the function.

    Mirrors test_verify_assertion_p3._build_verify_function.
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
    indented = textwrap.indent(script, "    ")
    wrapped = "async def _verify_runtime(page):\n" + indented
    namespace: dict = {}
    exec(compile(wrapped, "<verify_runtime>", "exec"), namespace)
    return namespace["_verify_runtime"]


def _normalize_intent(raw_intent: dict, expectation: str = "") -> str:
    """Run normalize_verify_intent on the raw case intent_hint (flat form)
    and return the JSON string to inject into verify_runtime.

    This mirrors the real dispatch path: verify_dispatch.prepare_verify_intent
    calls normalize_verify_intent before building the sample_code. Without this
    step, the raw case intent_hint (no `assertion` field) would default to
    assertion.type="text" in verify_runtime, not exercising the visible branch.
    """
    from src.mcp_server.verify_engine.verify_intent import normalize_verify_intent

    normalized = normalize_verify_intent(raw_intent, expectation=expectation)
    return json.dumps(normalized, ensure_ascii=False)


def _run_verify(raw_intent: dict, page, expectation: str = "") -> dict:
    """Normalize intent, build verify function, run it, return parsed result."""
    intent_json = _normalize_intent(raw_intent, expectation=expectation)
    verify_fn = _build_verify_function(intent_json)
    raw = asyncio.run(verify_fn(page))
    if isinstance(raw, str):
        return json.loads(raw)
    return raw


# ─────────────────────────────────────────────────────────────────────────────
# Test 1: page-level "loads with metrics" assertion — fallback passes when
#         body has content
# ─────────────────────────────────────────────────────────────────────────────


class TestPageLoadsFallbackPasses:
    """When verify step is a page-level existence assertion (no label,
    expectation mentions 'loads'/'dashboard'), and page body has non-empty
    content (no skeleton visible), the verify should PASS via the fallback.
    """

    @pytest.mark.parametrize(
        "expectation_text",
        [
            # Real cases from testing_coworker (6 cases share these 2 actions)
            "The capability insights dashboard loads with metrics",
            "The dashboard data is refreshed with the latest metrics",
            # Other page-level existence patterns covered by the fallback
            "The page remains stable and does not crash",
            "页面加载完成",
        ],
    )
    def test_fallback_passes_when_body_has_content(self, expectation_text):
        """Page-level existence assertion passes when body has content."""
        # Raw intent_hint as emitted by case_generator (flat form, no assertion)
        raw_intent = {
            "action": "verify",
            "context": "page",
            "target_type": "body",
            "expected": True,
        }
        page = _ConfigurableMockPage(long_body_text=True, skeleton_visible=False)
        result = _run_verify(raw_intent, page, expectation=expectation_text)
        assert result.get("status") == "passed", (
            f"Page-level existence assertion should PASS via fallback when "
            f"body has content. expectation={expectation_text!r}, result={result}"
        )


# ─────────────────────────────────────────────────────────────────────────────
# Test 2: page-level assertion — fallback fails when body is empty (loading)
# ─────────────────────────────────────────────────────────────────────────────


class TestPageLoadsFallbackFailsWhenLoading:
    """When page body is empty or skeleton is visible (page still loading),
    the fallback should NOT pass — original ELEMENT_NOT_FOUND behavior preserved.
    """

    def test_fallback_fails_when_body_empty(self):
        """When body.innerText is empty, fallback does not pass."""
        raw_intent = {
            "action": "verify",
            "context": "page",
            "target_type": "body",
            "expected": True,
        }
        page = _ConfigurableMockPage(long_body_text=False, skeleton_visible=False)
        result = _run_verify(
            raw_intent, page,
            expectation="The capability insights dashboard loads with metrics",
        )
        assert result.get("status") == "failed", (
            f"Page-level assertion should FAIL when body is empty (loading). "
            f"result={result}"
        )
        assert result.get("_root_cause") == "ELEMENT_NOT_FOUND", (
            f"Should preserve ELEMENT_NOT_FOUND root cause when fallback fails. "
            f"result={result}"
        )

    def test_fallback_fails_when_skeleton_visible_and_body_empty(self):
        """B22 fix: when skeleton is visible AND body is genuinely empty
        (<100 chars), fallback must FAIL — page is truly loading.

        Before B22 fix, this test was named `test_fallback_fails_when_skeleton_visible`
        and used `long_body_text=True, skeleton_visible=True`. Under the old JS
        logic `return skelVisible ? '' : text`, skeleton visible forced empty
        return regardless of body content. B22 fix changed the logic to
        `return (skelVisible && text.length < 100) ? '' : text` — skeleton only
        blocks when body is essentially empty. So to test the legitimate
        loading case (skeleton + empty body), we now use long_body_text=False.
        """
        raw_intent = {
            "action": "verify",
            "context": "page",
            "target_type": "body",
            "expected": True,
        }
        # Body empty + skeleton visible = page truly loading
        page = _ConfigurableMockPage(
            long_body_text=False,
            skeleton_visible=True,
        )
        result = _run_verify(
            raw_intent, page,
            expectation="The dashboard data is refreshed with the latest metrics",
        )
        assert result.get("status") == "failed", (
            f"Page-level assertion should FAIL when skeleton is visible AND "
            f"body is empty (page truly loading). result={result}"
        )


# ─────────────────────────────────────────────────────────────────────────────
# Test 3: fallback does NOT trigger when assertion has a label (regression)
# ─────────────────────────────────────────────────────────────────────────────


class TestPageLoadsFallbackDoesNotTriggerForLabeledAssertion:
    """The fallback must only trigger for label-less page-level existence
    assertions. When the assertion has a label (e.g., "Verify 'Search' is
    visible"), the fallback should NOT override the normal visible-check path.
    """

    def test_labeled_visible_assertion_does_not_use_page_loads_fallback(self):
        """A visible assertion with a real label should NOT match the page-level
        fallback condition (target_type would be 'button' or 'input', not 'body')."""
        raw_intent = {
            "action": "verify",
            "target": {
                "type": "button",
                "semantic_locator": {"label": "Search"},
            },
            "context": "page",
            "target_type": "button",
            "expected": True,
        }
        # Use a page where body has content but no 'Search' button exists
        page = _ConfigurableMockPage(long_body_text=True, skeleton_visible=False)
        result = _run_verify(raw_intent, page, expectation="Verify 'Search' is visible")
        # The assertion should fail (button not found) — NOT pass via fallback
        assert result.get("status") == "failed", (
            f"Labeled visible assertion should NOT use page-level fallback. "
            f"result={result}"
        )

    def test_text_assertion_does_not_use_page_loads_fallback(self):
        """A text-contains assertion should not be affected by the page-level
        fallback (which only applies to visible/hidden assertions).

        NOTE: with no real Status element on the page, normalize_verify_intent
        may fall back to visible assertion (P-Fix20 default branch). The
        regression guard here is: the assertion should NOT pass via the
        page-level fallback because target_type="text" (not "body").
        """
        raw_intent = {
            "action": "verify",
            "target": {
                "type": "text",
                "semantic_locator": {"label": "Status"},
            },
            "assertion": {
                "type": "text",
                "operator": "contains",
                "expected": "Active",
            },
            "context": "page",
            "target_type": "text",
            "expected": "Active",
        }
        page = _ConfigurableMockPage(long_body_text=True, skeleton_visible=False)
        result = _run_verify(raw_intent, page, expectation="Verify status contains Active")
        # Text assertion should fail (text not found) — NOT pass via fallback
        # because target_type="text" (not "body"), so the page-level fallback
        # condition (_target_type == "body") does not match.
        assert result.get("status") == "failed", (
            f"Text assertion should NOT use page-level fallback. result={result}"
        )


# ─────────────────────────────────────────────────────────────────────────────
# Test 4: fallback does NOT trigger when context != page (regression)
# ─────────────────────────────────────────────────────────────────────────────


class TestPageLoadsFallbackContextGuard:
    """The fallback condition requires context='page'. When context is modal/
    dialog/menu, the fallback should NOT trigger (those contexts have their own
    dialog/menu fallbacks that take precedence).
    """

    @pytest.mark.parametrize("context", ["modal", "dialog", "menu", "form"])
    def test_non_page_context_does_not_trigger_fallback(self, context):
        """A visible assertion in modal/dialog/menu/form context should not
        trigger the page-level fallback even if expectation mentions 'loads'."""
        raw_intent = {
            "action": "verify",
            "context": context,
            "target_type": "body",
            "expected": True,
        }
        page = _ConfigurableMockPage(long_body_text=True, skeleton_visible=False)
        result = _run_verify(
            raw_intent, page,
            expectation="The dialog loads with confirmation message",
        )
        # Should not pass via page-level fallback (context != page)
        assert result.get("status") == "failed", (
            f"Non-page context ({context}) should NOT trigger page-level fallback. "
            f"result={result}"
        )


# ─────────────────────────────────────────────────────────────────────────────
# Test 5: Template source contract — fallback code is present
# ─────────────────────────────────────────────────────────────────────────────


class TestPageBodyValueFallback:
    """P-Fix-PageBodyValue: when target_type=body + _value is set, the fallback
    verifies body text contains the value (case-insensitive) instead of just
    checking body > 100 chars.

    Bug context:
      - Case step "Verify Capability insights are displayed for the run" has
        intent_hint value="Capability insights" but no element label.
      - Old P-Fix-PageLoads only triggered when expectation mentioned
        loads/loaded/dashboard/etc. "displayed" was not in the keyword list.
      - Even with keyword match, the old fallback only checked body had
        >100 chars — it ignored _value entirely.
      - Result: "Visibility mismatch for: " (empty label), ELEMENT_NOT_FOUND.

    Evidence: runGuid=ad6fce51 Step10
      Action: Verify Capability insights are displayed for the run
      intent_hint: {context:page, action:verify, target_type:body,
                    value:"Capability insights", expected:true}
      Error: Visibility mismatch for: (empty), _root_cause=ELEMENT_NOT_FOUND

    Affects: testing_coworker case 23 Step 10.
    """

    def test_value_based_fallback_passes_when_body_contains_value(self):
        """Verify with _value='Capability insights' should PASS when body text
        contains 'Capability Insights' (case-insensitive)."""
        raw_intent = {
            "action": "verify",
            "context": "page",
            "target_type": "body",
            "value": "Capability insights",
            "expected": True,
        }
        # Body text contains "Capability Insights" (capital I)
        page = _ConfigurableMockPage(
            body_text_override=(
                "Testing Coworker\n\nCapability Insights\n"
                "Metrics Overview\nTotal Cases: 1404\nActive Suites: 21"
            )
        )
        result = _run_verify(
            raw_intent, page,
            expectation="Capability insights are displayed for the run",
        )
        assert result.get("status") == "passed", (
            f"Value-based fallback should PASS when body contains value text "
            f"(case-insensitive). result={result}"
        )

    def test_value_based_fallback_fails_when_body_lacks_value(self):
        """Verify with _value='Capability insights' should FAIL when body text
        does NOT contain that text — preserving ELEMENT_NOT_FOUND semantics."""
        raw_intent = {
            "action": "verify",
            "context": "page",
            "target_type": "body",
            "value": "Capability insights",
            "expected": True,
        }
        # Body has content but does NOT contain "Capability insights"
        page = _ConfigurableMockPage(
            body_text_override=(
                "Testing Coworker Dashboard\n\n"
                "Some other page content that is longer than 100 chars "
                "to ensure the body-length gate would pass, but does not "
                "contain the expected value text anywhere in the body."
            )
        )
        result = _run_verify(
            raw_intent, page,
            expectation="Capability insights are displayed for the run",
        )
        assert result.get("status") == "failed", (
            f"Value-based fallback should FAIL when body lacks value text. "
            f"result={result}"
        )
        assert result.get("_root_cause") == "ELEMENT_NOT_FOUND", (
            f"Should preserve ELEMENT_NOT_FOUND root cause when value text is "
            f"absent from body. result={result}"
        )

    def test_value_based_fallback_passes_when_skeleton_visible_with_content(self):
        """B22 fix: when body has real content (>=100 chars) AND a skeleton
        wrapper element is present (e.g. ai-testing-spin-nested-loading
        container), the fallback should PASS — the Spin wrapper is residual
        (page already loaded), not blocking content.

        Before B22 fix: the JS returned `skelVisible ? '' : text` — skeleton
        wrapper's large bounding rect (1352x1178) triggered skelVisible=true,
        so body evaluate returned '' → value-based check failed with
        body_text_len=0. This caused case 23 Step10 to fail even though the
        body actually had 2341 chars containing 'Capability Insights'.

        Evidence: runGuid=ad6fce51 Step10
          Body text actually: 2413 chars, contains 'Capability Insights'
          ai-testing-spin-spinning count: 0 (no actual spinner)
          ai-testing-spin-nested-loading + ai-testing-spin-container: 2 (residual wrappers)
          Old result: body_text_len=0 → no match → fail
          New result: body_text_len=2413 → value_match=True → PASS
        """
        raw_intent = {
            "action": "verify",
            "context": "page",
            "target_type": "body",
            "value": "Capability insights",
            "expected": True,
        }
        # Skeleton visible=True simulates the residual ai-testing-spin wrapper
        # elements being detected. With B22 fix, body has content (>100 chars)
        # so evaluate returns body text (not '').
        page = _ConfigurableMockPage(
            long_body_text=True,
            skeleton_visible=True,
            body_text_override=(
                "TC\nTesting Coworker\nTesting Coworker\nHome\n"
                "Test Case Library\nTest Suite\nEnvironment & Account\n"
                "Docs\nCLI\nTODO\nCapability Insights\nEnterprise user\nadmin\n"
                " Capability Insights\nSedimented semantic definition results: "
                "learned capabilities, discovered gaps, recording config."
            ),
        )
        result = _run_verify(
            raw_intent, page,
            expectation="Capability insights are displayed for the run",
        )
        assert result.get("status") == "passed", (
            f"B22 fix: value-based fallback should PASS when body has content "
            f"(>=100 chars) even if a residual Spin wrapper element is present. "
            f"result={result}"
        )

    def test_value_based_fallback_fails_when_skeleton_visible_and_body_empty(self):
        """B22 regression guard: when body is genuinely empty (<100 chars) AND
        a real loading skeleton is visible (not just a residual Spin wrapper),
        the fallback must still FAIL — the page is truly loading.

        This preserves the original P-Fix-PageLoads behavior for the
        legitimate loading case (skeleton spinner + empty body).
        """
        raw_intent = {
            "action": "verify",
            "context": "page",
            "target_type": "body",
            "value": "Capability insights",
            "expected": True,
        }
        # body empty + skeleton visible = page truly loading
        page = _ConfigurableMockPage(
            long_body_text=False,
            skeleton_visible=True,
        )
        result = _run_verify(
            raw_intent, page,
            expectation="Capability insights are displayed for the run",
        )
        assert result.get("status") == "failed", (
            f"B22 regression: when body is genuinely empty + skeleton visible, "
            f"fallback should FAIL (page truly loading). result={result}"
        )

    def test_displayed_keyword_triggers_fallback_even_without_value(self):
        """The 'displayed' keyword alone (without _value) should trigger the
        body > 100 chars fallback (P-Fix-PageLoads original behavior)."""
        raw_intent = {
            "action": "verify",
            "context": "page",
            "target_type": "body",
            "expected": True,
        }
        page = _ConfigurableMockPage(long_body_text=True, skeleton_visible=False)
        result = _run_verify(
            raw_intent, page,
            expectation="The data is displayed for the current run",
        )
        assert result.get("status") == "passed", (
            f"'displayed' keyword should trigger fallback (body > 100 chars) "
            f"even without _value. result={result}"
        )


# ─────────────────────────────────────────────────────────────────────────────
# Test 6: Template source contract — fallback code is present
# ─────────────────────────────────────────────────────────────────────────────


class TestTemplateSourceContract:
    """Verify the fallback code is actually present in the template source.

    This guards against accidental removal of the P-Fix-PageLoads block during
    future refactoring.
    """

    def test_template_contains_page_loads_fallback_block(self):
        """The template must contain the P-Fix-PageLoads fallback block."""
        src = _TPL_PATH.read_text(encoding="utf-8")
        # The fix identifier (searchable in source)
        assert "P-Fix-PageLoads" in src, (
            "P-Fix-PageLoads block marker not found in verify_runtime.py.tpl"
        )
        # The fallback condition keywords
        assert "_target_type == \"body\"" in src, (
            "Fallback condition (target_type == body) not found"
        )
        assert "loads" in src and "loaded" in src, (
            "Keyword guard (loads/loaded) not found in fallback"
        )
        assert "dashboard" in src, (
            "Keyword guard (dashboard) not found in fallback"
        )
        # P-Fix-PageBodyValue: 'displayed' keyword + value-based text check
        assert "displayed" in src, (
            "Keyword guard (displayed) not found in fallback"
        )
        assert "P-Fix-PageBodyValue" in src, (
            "P-Fix-PageBodyValue block marker not found — value-based text "
            "check (when _value is set, body must contain value text) is missing."
        )
        assert "_value.lower() in _body_text.lower()" in src, (
            "Value-based case-insensitive text check not found in fallback"
        )
        # The skeleton probe
        assert "skeleton" in src, (
            "Skeleton probe not found in fallback (must detect loading state)"
        )
        # The body content threshold
        assert "100" in src, (
            "Body content length threshold (100) not found in fallback"
        )
        # B22 fix: skeleton blocks ONLY when body is essentially empty (<100 chars).
        # The new JS return logic: `return (skelVisible && text.length < 100) ? '' : text;`
        # Guard against regression to the old `return skelVisible ? '' : text;` which
        # caused residual antd Spin wrappers (ai-testing-spin-nested-loading) to
        # block body content reading even when the page was fully loaded.
        assert "skelVisible && text.length < 100" in src, (
            "B22 fix: skeleton blocking gate (skelVisible && text.length < 100) "
            "not found in fallback JS — regression to old `skelVisible ? '' : text` "
            "would break page-level verify when residual Spin wrappers exist."
        )
        # B22 fix: comment block documenting the antd Spin wrapper issue
        assert "ai-testing-spin-nested-loading" in src, (
            "B22 fix: documentation comment about ai-testing-spin-nested-loading "
            "container wrapper not found — guards against accidental removal of "
            "the comment explaining why the <100 gate was added."
        )

    def test_fallback_block_is_inside_visible_branch(self):
        """The fallback must be inside the visible/hidden assertion branch
        (after _want_visible is set, before the pass/fail decision)."""
        src = _TPL_PATH.read_text(encoding="utf-8")
        want_visible_idx = src.find("_want_visible = _assert_type == \"visible\"")
        fix_idx = src.find("P-Fix-PageLoads")
        pass_idx = src.find("# P-Fix: when expecting NOT visible")

        assert want_visible_idx > 0, "_want_visible assignment not found"
        assert fix_idx > want_visible_idx, (
            "P-Fix-PageLoads must come AFTER _want_visible assignment"
        )
        assert pass_idx > fix_idx, (
            "P-Fix-PageLoads must come BEFORE the pass/fail decision"
        )


# ─────────────────────────────────────────────────────────────────────────────
# Test 7: B22 fix — residual Spin wrapper must not block body content reading
# ─────────────────────────────────────────────────────────────────────────────


class TestB22ResidualSpinWrapperDoesNotBlockContent:
    """B22 fix: residual antd Spin wrapper classes (ai-testing-spin-nested-loading,
    ai-testing-spin-container, ant-spin-nested-loading, ant-spin-container) exist
    in the DOM even when no spinner is actively rotating. These wrappers have
    large bounding rects (e.g. 1352x1178) and triggered skelVisible=true under
    the old `return skelVisible ? '' : text;` logic, causing body_text_len=0
    even though body actually had 2341 chars of real content.

    B22 fix changes the JS return to `return (skelVisible && text.length < 100) ? '' : text;`
    so skeleton blocks ONLY when body is essentially empty (<100 chars).

    Bug evidence: runGuid=ad6fce51 Step10 "Verify Capability insights are
    displayed for the run"
      - body actually: 2341 chars, contains "Capability Insights"
      - ai-testing-spin-spinning (real spinner): 0
      - ai-testing-spin-nested-loading + ai-testing-spin-container (wrappers): 2
      - Old result: body_text_len=0 → no match → fail
      - New result: body_text_len=2413 → value_match=True → PASS

    Affects: testing_coworker case 23 Step 10 (full case 10-step pass after fix).
    """

    def test_b22_residual_spin_wrapper_with_body_content_passes(self):
        """B22 fix: when body has real content (>=100 chars) AND a residual
        Spin wrapper (skeleton_visible=True simulating the wrapper's large
        bounding rect) is present, the value-based fallback should PASS.
        """
        raw_intent = {
            "action": "verify",
            "context": "page",
            "target_type": "body",
            "value": "Capability insights",
            "expected": True,
        }
        # skeleton_visible=True simulates the residual ai-testing-spin wrapper
        # being detected by the skelVisible check. body_text_override has
        # >100 chars of real page content (including "Capability Insights").
        page = _ConfigurableMockPage(
            long_body_text=True,
            skeleton_visible=True,
            body_text_override=(
                "TC\nTesting Coworker\nTesting Coworker\nHome\n"
                "Test Case Library\nTest Suite\nEnvironment & Account\n"
                "Docs\nCLI\nTODO\nCapability Insights\nEnterprise user\nadmin\n"
                " Capability Insights\nSedimented semantic definition results: "
                "learned capabilities, discovered gaps, recording config.\n"
                "Project:\nAll Projects\n Learned Capabilities\n Discovered Gaps\n"
            ),
        )
        result = _run_verify(
            raw_intent, page,
            expectation="Capability insights are displayed for the run",
        )
        assert result.get("status") == "passed", (
            f"B22 fix: residual Spin wrapper must NOT block fallback when body "
            f"has real content. result={result}"
        )

    def test_b22_real_loading_skeleton_with_empty_body_fails(self):
        """B22 regression guard: a real loading skeleton (not just a Spin
        wrapper) WITH an empty body (<100 chars) must still FAIL — the page
        is genuinely loading and there's no content to verify against.
        """
        raw_intent = {
            "action": "verify",
            "context": "page",
            "target_type": "body",
            "value": "Capability insights",
            "expected": True,
        }
        # body empty + skeleton visible = real loading state
        page = _ConfigurableMockPage(
            long_body_text=False,
            skeleton_visible=True,
        )
        result = _run_verify(
            raw_intent, page,
            expectation="Capability insights are displayed for the run",
        )
        assert result.get("status") == "failed", (
            f"B22 regression: real loading skeleton + empty body must still "
            f"FAIL (page truly loading). result={result}"
        )

    def test_b22_no_skeleton_with_body_content_passes(self):
        """B22 regression guard: when no skeleton is visible and body has
        content, the fallback should PASS (normal loaded page). This is the
        happy-path scenario unaffected by B22 but must keep working.
        """
        raw_intent = {
            "action": "verify",
            "context": "page",
            "target_type": "body",
            "value": "Capability insights",
            "expected": True,
        }
        page = _ConfigurableMockPage(
            long_body_text=True,
            skeleton_visible=False,
        )
        result = _run_verify(
            raw_intent, page,
            expectation="Capability insights are displayed for the run",
        )
        assert result.get("status") == "passed", (
            f"B22 regression: no skeleton + body content should still PASS. "
            f"result={result}"
        )

    def test_b22_no_skeleton_with_empty_body_fails(self):
        """B22 regression guard: when no skeleton is visible AND body is empty,
        fallback must FAIL — there's no content and no loading indicator,
        meaning the page genuinely has no expected content.
        """
        raw_intent = {
            "action": "verify",
            "context": "page",
            "target_type": "body",
            "value": "Capability insights",
            "expected": True,
        }
        page = _ConfigurableMockPage(
            long_body_text=False,
            skeleton_visible=False,
        )
        result = _run_verify(
            raw_intent, page,
            expectation="Capability insights are displayed for the run",
        )
        assert result.get("status") == "failed", (
            f"B22 regression: no skeleton + empty body should FAIL. "
            f"result={result}"
        )

    def test_b22_threshold_boundary_body_exactly_100_chars(self):
        """B22 boundary: body with exactly 100 chars is NOT blocked by skeleton
        (the gate is `text.length < 100`, so 100 chars is the boundary value).
        At 100 chars, body is considered loaded even if skeleton is visible.
        """
        raw_intent = {
            "action": "verify",
            "context": "page",
            "target_type": "body",
            "value": "Capability insights",
            "expected": True,
        }
        # Body with exactly 100 chars (including "Capability insights")
        body_100_chars = "X" * 50 + "Capability insights" + "X" * 31  # 50+20+30 = 100
        assert len(body_100_chars) == 100, (
            f"Test setup error: body should be exactly 100 chars, got "
            f"{len(body_100_chars)}"
        )
        page = _ConfigurableMockPage(
            long_body_text=False,  # don't use default long body
            skeleton_visible=True,
            body_text_override=body_100_chars,
        )
        result = _run_verify(
            raw_intent, page,
            expectation="Capability insights are displayed for the run",
        )
        # At 100 chars, B22 gate (text.length < 100) is False → body returned → PASS
        assert result.get("status") == "passed", (
            f"B22 boundary: body with exactly 100 chars should PASS (gate is "
            f"text.length < 100, so 100 is NOT blocked). result={result}"
        )

    def test_b22_threshold_boundary_body_99_chars_blocked(self):
        """B22 boundary: body with 99 chars (< 100) IS blocked by skeleton
        — the gate `text.length < 100` is True at 99 chars.
        """
        raw_intent = {
            "action": "verify",
            "context": "page",
            "target_type": "body",
            "value": "Cap",
            "expected": True,
        }
        # Body with 99 chars (including "Cap" so value would match if body returned)
        body_99_chars = "X" * 50 + "Cap" + "X" * 46  # 50+3+46 = 99
        assert len(body_99_chars) == 99, (
            f"Test setup error: body should be exactly 99 chars, got "
            f"{len(body_99_chars)}"
        )
        page = _ConfigurableMockPage(
            long_body_text=False,
            skeleton_visible=True,
            body_text_override=body_99_chars,
        )
        result = _run_verify(
            raw_intent, page,
            expectation="Cap are displayed for the run",
        )
        # At 99 chars, B22 gate is True → skeleton blocks → '' returned → FAIL
        assert result.get("status") == "failed", (
            f"B22 boundary: body with 99 chars + skeleton visible should FAIL "
            f"(gate text.length < 100 is True at 99). result={result}"
        )
