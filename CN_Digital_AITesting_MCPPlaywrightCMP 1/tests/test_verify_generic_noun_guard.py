"""P-Guard-GenericNounSearchText: unit tests for the generic-noun verify guard.

Bug (live evidence, batches 9a6615ed + 7d832e33):
  A verify step arrives with a GENERIC PLACEHOLDER noun as its resolved search
  text (e.g. standardizer mangled the fallback text "the field accepts the
  boundary input or a validation error is displayed" into
  {"target_type":"field","label":"field"}; another hint had no target at all).
  The verify engine resolved _search_text="field" and ran a get_by_text("field")
  search -> {"status":"failed","error":"Text not found: field",
  "_root_cause":"ELEMENT_NOT_FOUND"} — 19/21 boundary cases failed spuriously.

Fix under test:
  1. verify_runtime.py.tpl (text branch, P-Guard-GenericNounSearchText): when
     the resolved search text is a generic placeholder noun — matched as a
     WHOLE phrase, case-insensitive, after stripping a leading article — the
     engine must NOT run the element/text search. It degrades to a page-state
     check (body responsive, no blank/crash state) and returns a structured
     soft-pass (same shape as the P11 toast soft-pass: status=passed + note +
     inferred_success). If the body is NOT responsive it fails with
     CONTENT_NOT_FOUND (never the misleading "Text not found: <noun>").
  2. verify_intent._merge_verify_text (P-Guard-GenericNoun): when the intent
     has NO target identity (no label/value), prefer parsing the EXPECTATION
     text over the ACTION text — unless the action text carries a quoted
     concrete label (quote = concrete-target signal, legacy behavior kept).

Test approach: build the full verify_runtime script (placeholders replaced),
wrap it in `async def _verify_runtime(page):`, exec it and invoke it with a
mock page (same approach as test_state_changed_assertion.py) — this tests the
ACTUAL template code end-to-end.
"""
import json
import sys
import textwrap
from pathlib import Path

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


class _LocatorMock:
    """Mock Playwright Locator: count() == 0 (nothing found)."""

    async def count(self):
        return 0

    def filter(self, *args, **kwargs):
        return self

    @property
    def first(self):
        return _ElementMock()

    async def is_visible(self, timeout=5000):
        return False


class _ElementMock:
    async def is_visible(self, timeout=5000):
        return False

    async def text_content(self):
        return ""

    async def inner_text(self):
        return ""

    async def input_value(self):
        return ""


class _MockPage:
    """Mock page for the text-branch tests.

    - `evaluate` returns the configured body text (used by the guard's
      page-state check).
    - All locator factories return _LocatorMock (count 0) so the legacy
      text-search path (concrete-label test) runs to its natural
      "Text not found" failure without touching a real browser.
    """

    def __init__(self, body_text: str = "Dashboard content for page-state check"):
        self._body_text = body_text
        self.frames = []

    async def wait_for_load_state(self, state: str, timeout: int = 10000):
        return None

    async def evaluate(self, script, *args):
        return self._body_text

    def locator(self, selector: str, **kwargs):
        return _LocatorMock()

    def get_by_text(self, text, exact: bool = False, **kwargs):
        return _LocatorMock()

    def get_by_placeholder(self, text, exact: bool = False, **kwargs):
        # P-Fix-VerifyPlaceholderTarget added a placeholder-candidate probe
        # ahead of the text search in the template. Return an empty locator
        # (same doctrine as the other factories) so the probe finds nothing
        # and the path under test still falls through to the text search.
        return _LocatorMock()

    def get_by_role(self, role, name=None, **kwargs):
        return _LocatorMock()


def _build_verify_function(intent_json: str):
    """Build the verify_runtime script and wrap it into a callable(page)."""
    src = _TPL_PATH.read_text(encoding="utf-8")
    safe_intent = intent_json.replace("\\", "\\\\").replace("'", "\\'")
    script = (
        src.replace("__INTENT_JSON__", safe_intent)
        .replace("__STEP_VARIABLES_JSON__", "{}")
        .replace("__SEMANTIC_SNAPSHOT_JSON__", "{}")
        .replace("{FAST_TIMEOUT}", "5000")
        .replace("{LOAD_TIMEOUT}", "10000")
        .replace("{NAV_TIMEOUT}", "15000")
    )
    indented = textwrap.indent(script, "    ")
    wrapped = "async def _verify_runtime(page):\n" + indented
    namespace: dict = {}
    exec(compile(wrapped, "<verify_runtime>", "exec"), namespace)
    return namespace["_verify_runtime"]


def _generic_noun_intent(search_text: str) -> str:
    """Intent whose resolved text-branch search text is a placeholder noun.

    Mirrors the live mangled standardizer output (batch 9a6615ed:
    {"target_type":"field","label":"field"} normalized to assertion
    type=text expected=<noun>).
    """
    return json.dumps({
        "action": "verify",
        "project": "dealforce",
        "target": {
            "type": "text",
            "semantic_locator": {"context": "page", "label": search_text, "text": search_text},
        },
        "assertion": {
            "type": "text",
            "property": "textContent",
            "operator": "contains",
            "expected": search_text,
        },
    })


def _concrete_label_intent() -> str:
    """Intent with a CONCRETE label — must keep the normal search path."""
    return json.dumps({
        "action": "verify",
        "project": "dealforce",
        "target": {
            "type": "text",
            "semantic_locator": {"context": "page", "label": "Opportunity Name *", "text": "Opportunity Name *"},
        },
        "assertion": {
            "type": "text",
            "property": "textContent",
            "operator": "contains",
            "expected": "Opportunity Name *",
        },
    })


class TestGenericNounGuardSoftPass:
    """(a) Generic-noun search text -> NO element/text search, soft result."""

    @pytest.mark.asyncio
    async def test_generic_noun_field_soft_passes(self):
        fn = _build_verify_function(_generic_noun_intent("field"))
        raw = await fn(_MockPage())
        result = json.loads(raw)
        assert result["status"] == "passed", f"Expected soft-pass, got: {result}"
        assert result.get("via") == "generic_noun_guard"
        assert result.get("_root_cause") is None
        assert "note" in result and "placeholder noun" in result["note"]
        assert "Text not found" not in raw
        assert result.get("inferred_success") is True

    @pytest.mark.asyncio
    async def test_no_target_generic_label_does_not_yield_element_not_found(self):
        # The no-target hint variant: label carries the generic noun, expected
        # falls back to it — the exact live "Text not found: field" shape.
        intent = json.dumps({
            "action": "verify",
            "project": "dealforce",
            "target": {"type": "text", "semantic_locator": {"context": "page", "label": "field"}},
            "assertion": {"type": "text"},
        })
        fn = _build_verify_function(intent)
        raw = await fn(_MockPage())
        result = json.loads(raw)
        assert result["status"] == "passed", f"Expected soft-pass, got: {result}"
        assert "ELEMENT_NOT_FOUND" not in raw
        assert "Text not found" not in raw

    @pytest.mark.asyncio
    async def test_blank_body_fails_without_placeholder_search(self):
        # Page-state check fails (blank body) -> structured failure, and the
        # misleading "Text not found: <noun>" must NOT be emitted.
        fn = _build_verify_function(_generic_noun_intent("field"))
        raw = await fn(_MockPage(body_text="   "))
        result = json.loads(raw)
        assert result["status"] == "failed"
        assert result.get("_root_cause") == "CONTENT_NOT_FOUND"
        assert "not responsive" in result.get("error", "")
        assert "Text not found" not in raw


class TestGenericNounGuardList:
    """(c) Guard list is whole-phrase, case-insensitive, article-insensitive."""

    @pytest.mark.parametrize(
        "search_text",
        [
            "field", "Field", "FIELD",
            "the field", "The Field",
            "input", "the input",
            "value", "the value", "the Value",
            "element", "the element",
            "form field", "Form Field",
            "  field  ", "  the input  ",
            "a field", "an element",
        ],
    )
    @pytest.mark.asyncio
    async def test_guard_list_variants_soft_pass(self, search_text):
        fn = _build_verify_function(_generic_noun_intent(search_text))
        raw = await fn(_MockPage())
        result = json.loads(raw)
        assert result["status"] == "passed", (
            f"search_text={search_text!r} should soft-pass, got: {result}"
        )
        assert result.get("via") == "generic_noun_guard"
        assert "Text not found" not in raw

    @pytest.mark.asyncio
    async def test_generic_noun_inside_sentence_not_guarded(self):
        # Whole-phrase match only: a sentence containing the noun must NOT be
        # guarded (it is a legitimate expectation text to search for).
        fn = _build_verify_function(_generic_noun_intent("the field is required"))
        raw = await fn(_MockPage())
        result = json.loads(raw)
        # Falls through to the normal search path -> Text not found on the mock.
        assert result["status"] == "failed"
        assert result.get("_root_cause") == "ELEMENT_NOT_FOUND"
        assert result.get("error") == "Text not found: the field is required"


class TestConcreteLabelUnchanged:
    """(b) Concrete labels keep the normal search path (search still runs)."""

    @pytest.mark.asyncio
    async def test_concrete_label_still_searches(self):
        fn = _build_verify_function(_concrete_label_intent())
        raw = await fn(_MockPage())
        result = json.loads(raw)
        # The search runs and (on the empty mock page) fails as before —
        # proving the concrete path was NOT intercepted by the guard.
        assert result["status"] == "failed"
        assert result.get("error") == "Text not found: Opportunity Name *"
        assert result.get("_root_cause") == "ELEMENT_NOT_FOUND"
        assert result.get("via") != "generic_noun_guard"


class TestMergeVerifyTextResolutionOrder:
    """Resolution order: no target -> prefer EXPECTATION text over ACTION text."""

    @pytest.fixture(scope="class")
    def verify_intent(self):
        from src.mcp_server.verify_engine.verify_intent import _merge_verify_text
        return _merge_verify_text

    def test_no_target_prefers_expectation(self, verify_intent):
        raw = {
            "action": "verify",
            "step_action": "Verify the field accepts the boundary input or a validation error is displayed",
        }
        expectation = "the field accepts the boundary input or a validation error is displayed"
        assert verify_intent(raw, expectation) == expectation

    def test_no_target_with_quoted_action_keeps_action(self, verify_intent):
        # Quoted label in the action text = concrete-target signal; legacy
        # action-first behavior must be preserved (thousands of cases).
        raw = {
            "action": "verify",
            "step_action": "Verify 'Opportunity Name *' is displayed",
        }
        expectation = "Opportunity Name is displayed"
        assert verify_intent(raw, expectation) == "Verify 'Opportunity Name *' is displayed"

    def test_target_present_keeps_legacy_action_first(self, verify_intent):
        raw = {
            "action": "verify",
            "step_action": "Verify the 'Gross Margin (%)' value is shown",
            "target": {"semantic_locator": {"label": "Gross Margin (%)"}},
        }
        expectation = "value is shown"
        # exp ⊂ action + target present -> action (unchanged legacy behavior).
        assert verify_intent(raw, expectation) == "Verify the 'Gross Margin (%)' value is shown"

    def test_expectation_only_unchanged(self, verify_intent):
        raw = {"action": "verify"}
        assert verify_intent(raw, "page displays the report") == "page displays the report"

    def test_action_only_unchanged(self, verify_intent):
        raw = {"action": "verify", "step_action": "Verify the report is displayed"}
        assert verify_intent(raw, "") == "Verify the report is displayed"


class TestNormalizationProducesGuardableIntent:
    """The mangled hint (standardizer preset assertion type=text) normalizes to
    text/expected=<noun> — the exact input that produced the live
    "Text not found: field" failures and that the runtime guard catches."""

    def test_mangled_hint_normalizes_to_generic_text_search(self):
        from src.mcp_server.verify_engine.verify_dispatch import prepare_verify_intent
        out = prepare_verify_intent(json.dumps({
            "action": "verify",
            "project": "dealforce",
            "target_type": "field",
            "label": "field",
            "assertion": {"type": "text"},
        }))
        assert out["assertion"]["type"] == "text"
        assert out["assertion"]["expected"] == "field"
