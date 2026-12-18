"""P-VerifySlice: AST-slicing tests for verify_runtime _assert_type dispatch.

Verifies the Phase C' AST slicing applied to verify_runtime.py.tpl in
verify_executor.py. The slicing removes non-matching _assert_type branches
from the if/elif/else dispatch chain, reducing the verify sample_code size
by ~50% while preserving behavior (each branch ends with return).

Context:
  - verify_runtime.py.tpl has a top-level dispatch (L2513-L6331):
      if _assert_type == "text": ... elif _assert_type == "visible": ... else: ...
  - 30 branches total, ~3000+ lines of dead code per verify step
  - Slicing keeps only the matching branch + else fallback
  - B22 fix (P-Fix-PageBodyValue) lives inside the "visible" branch — must
    be preserved after slicing

Evidence: case 23 Step10 verify
  - Before slicing: 634745 chars / 11521 lines (~634KB)
  - After slicing for "visible": 301980 chars / 5000 lines (~295KB)
  - Status: passed, body_text_len=2413, value_match=True
"""
import ast
import json
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from src.mcp_server.verify_engine.verify_executor import (
    _TEMPLATE_CONTENT,
    _extract_assert_type,
    _is_assert_type_test,
    _match_assert_type_test,
    _slice_verify_dispatch,
    _walk_elif_chain_to_tail,
    build_verify_executor_sample_code,
)


# ─────────────────────────────────────────────────────────────────────────────
# 1. _extract_assert_type
# ─────────────────────────────────────────────────────────────────────────────


class TestExtractAssertType:
    """Test extraction of assert_type from intent JSON."""

    def test_dict_form(self):
        """{"assertion": {"type": "visible"}} → 'visible'."""
        intent = json.dumps({"assertion": {"type": "visible"}})
        assert _extract_assert_type(intent) == "visible"

    def test_string_form(self):
        """{"assertion": "visible"} → 'visible'."""
        intent = json.dumps({"assertion": "visible"})
        assert _extract_assert_type(intent) == "visible"

    def test_empty_assertion(self):
        """{"assertion": {}} → ''."""
        intent = json.dumps({"assertion": {}})
        assert _extract_assert_type(intent) == ""

    def test_missing_assertion(self):
        """{} → ''."""
        intent = json.dumps({})
        assert _extract_assert_type(intent) == ""

    def test_invalid_json(self):
        """Invalid JSON → ''."""
        assert _extract_assert_type("not json") == ""

    def test_none_input(self):
        """None → ''."""
        assert _extract_assert_type(None) == ""

    def test_table_cell(self):
        """{"assertion": {"type": "table_cell"}} → 'table_cell'."""
        intent = json.dumps({"assertion": {"type": "table_cell"}})
        assert _extract_assert_type(intent) == "table_cell"


# ─────────────────────────────────────────────────────────────────────────────
# 2. _is_assert_type_test / _match_assert_type_test
# ─────────────────────────────────────────────────────────────────────────────


class TestAssertTypeTestMatchers:
    """Test AST test-node matchers for _assert_type comparisons."""

    def _parse_test(self, expr_str):
        """Parse a single expression string into an AST test node."""
        tree = ast.parse(expr_str, mode="eval")
        return tree.body

    def test_is_assert_type_eq(self):
        """_assert_type == 'visible' → True."""
        test = self._parse_test("_assert_type == 'visible'")
        assert _is_assert_type_test(test) is True

    def test_is_assert_type_in_tuple(self):
        """_assert_type in ('visible', 'hidden') → True."""
        test = self._parse_test("_assert_type in ('visible', 'hidden')")
        assert _is_assert_type_test(test) is True

    def test_is_assert_type_compound_and(self):
        """_assert_type == 'visible' and ... → True (first operand)."""
        test = self._parse_test("_assert_type == 'visible' and _label != ''")
        assert _is_assert_type_test(test) is True

    def test_is_not_target_type(self):
        """_target_type == 'button' → False (different variable)."""
        test = self._parse_test("_target_type == 'button'")
        assert _is_assert_type_test(test) is False

    def test_is_not_verify_type(self):
        """_verify_type == 'cell_text' → False (different variable)."""
        test = self._parse_test("_verify_type == 'cell_text'")
        assert _is_assert_type_test(test) is False

    def test_match_eq_visible(self):
        """_assert_type == 'visible' matches 'visible'."""
        test = self._parse_test("_assert_type == 'visible'")
        assert _match_assert_type_test(test, "visible") is True

    def test_match_eq_not_text(self):
        """_assert_type == 'visible' does NOT match 'text'."""
        test = self._parse_test("_assert_type == 'visible'")
        assert _match_assert_type_test(test, "text") is False

    def test_match_in_tuple_visible(self):
        """_assert_type in ('visible', 'hidden') matches 'visible'."""
        test = self._parse_test("_assert_type in ('visible', 'hidden')")
        assert _match_assert_type_test(test, "visible") is True

    def test_match_in_tuple_hidden(self):
        """_assert_type in ('visible', 'hidden') matches 'hidden'."""
        test = self._parse_test("_assert_type in ('visible', 'hidden')")
        assert _match_assert_type_test(test, "hidden") is True

    def test_match_in_tuple_not_member(self):
        """_assert_type in ('visible', 'hidden') does NOT match 'text'."""
        test = self._parse_test("_assert_type in ('visible', 'hidden')")
        assert _match_assert_type_test(test, "text") is False

    def test_match_compound_visible(self):
        """_assert_type == 'visible' and ... matches 'visible'."""
        test = self._parse_test("_assert_type == 'visible' and _label != ''")
        assert _match_assert_type_test(test, "visible") is True


# ─────────────────────────────────────────────────────────────────────────────
# 3. _slice_verify_dispatch — size reduction & correctness
# ─────────────────────────────────────────────────────────────────────────────


class TestSliceVerifyDispatchSize:
    """Test that slicing produces smaller output for all assert_types."""

    ORIG_SIZE = len(_TEMPLATE_CONTENT)

    @pytest.mark.parametrize("assert_type", [
        "visible", "text", "table_cell", "row_count", "empty",
        "color", "checked", "placeholder", "sort_order", "row_filter_match",
        "table_header", "wait_until", "url", "title", "count",
        "datetime_range", "tooltip", "highlighted", "download",
        "clickable", "cursor", "state_changed", "form_error",
        "modal_text", "toast", "selected", "required", "readonly",
        "attribute", "color_distinct", "disabled",
    ])
    def test_sliced_smaller_than_original(self, assert_type):
        """Sliced template must be smaller than original for all assert_types."""
        sliced = _slice_verify_dispatch(_TEMPLATE_CONTENT, assert_type)
        sliced_size = len(sliced)
        assert sliced_size < self.ORIG_SIZE, (
            f"assert_type={assert_type}: sliced ({sliced_size}) must be < "
            f"original ({self.ORIG_SIZE})"
        )

    @pytest.mark.parametrize("assert_type", [
        "visible", "text", "table_cell", "row_count", "empty",
    ])
    def test_sliced_at_least_40_percent_reduction(self, assert_type):
        """Sliced template must achieve at least 40% size reduction."""
        sliced = _slice_verify_dispatch(_TEMPLATE_CONTENT, assert_type)
        reduction = 1 - len(sliced) / self.ORIG_SIZE
        assert reduction >= 0.40, (
            f"assert_type={assert_type}: reduction {reduction:.1%} < 40%"
        )

    def test_visible_sliced_includes_p_fix_page_body_value(self):
        """Sliced 'visible' branch must contain the P-Fix-PageBodyValue marker
        (B22 fix). This ensures the B22 fix is preserved after slicing.
        """
        sliced = _slice_verify_dispatch(_TEMPLATE_CONTENT, "visible")
        assert "P-Fix-PageBodyValue" in sliced, (
            "B22 fix (P-Fix-PageBodyValue) must be preserved in sliced 'visible' branch"
        )

    def test_visible_sliced_excludes_text_branch(self):
        """Sliced 'visible' must NOT contain the text branch's unique marker."""
        sliced = _slice_verify_dispatch(_TEMPLATE_CONTENT, "visible")
        # The text branch has a unique comment about "Text verify requires non-empty"
        # (L2516 in the original template)
        assert "Text verify requires non-empty expected text" not in sliced, (
            "Text branch must be removed when slicing for 'visible'"
        )

    def test_text_sliced_includes_text_branch(self):
        """Sliced 'text' must contain the text branch's unique marker."""
        sliced = _slice_verify_dispatch(_TEMPLATE_CONTENT, "text")
        assert "Text verify requires non-empty expected text" in sliced, (
            "Text branch must be preserved when slicing for 'text'"
        )

    def test_text_sliced_excludes_visible_branch(self):
        """Sliced 'text' must NOT contain the visible branch's P-Fix-PageBodyValue."""
        sliced = _slice_verify_dispatch(_TEMPLATE_CONTENT, "text")
        assert "P-Fix-PageBodyValue" not in sliced, (
            "Visible branch must be removed when slicing for 'text'"
        )


# ─────────────────────────────────────────────────────────────────────────────
# 4. _slice_verify_dispatch — syntax validity
# ─────────────────────────────────────────────────────────────────────────────


class TestSliceVerifyDispatchSyntax:
    """Test that sliced templates are syntactically valid Python."""

    @pytest.mark.parametrize("assert_type", [
        "visible", "text", "table_cell", "row_count", "empty",
        "color", "checked", "placeholder", "unknown_type",
    ])
    def test_sliced_syntax_valid(self, assert_type):
        """Sliced template wrapped in async def must parse without SyntaxError."""
        sliced = _slice_verify_dispatch(_TEMPLATE_CONTENT, assert_type)
        # Wrap in async function (same as runtime execution)
        wrapped = "async def __test__():\n"
        for line in sliced.split("\n"):
            wrapped += ("    " + line) if line else ""
            wrapped += "\n"
        # Must not raise SyntaxError
        ast.parse(wrapped)

    def test_sliced_visible_contains_assert_type_dispatch(self):
        """Sliced template must still contain the _assert_type dispatch (as
        the single matching branch, not the full chain)."""
        sliced = _slice_verify_dispatch(_TEMPLATE_CONTENT, "visible")
        # The sliced dispatch should contain _assert_type reference
        assert "_assert_type" in sliced


# ─────────────────────────────────────────────────────────────────────────────
# 5. _slice_verify_dispatch — edge cases
# ─────────────────────────────────────────────────────────────────────────────


class TestSliceVerifyDispatchEdgeCases:
    """Test edge cases and defensive fallback."""

    def test_empty_assert_type_returns_original(self):
        """Empty assert_type → return original unchanged."""
        sliced = _slice_verify_dispatch(_TEMPLATE_CONTENT, "")
        assert sliced is _TEMPLATE_CONTENT

    def test_none_assert_type_returns_original(self):
        """None assert_type → return original unchanged."""
        sliced = _slice_verify_dispatch(_TEMPLATE_CONTENT, None)
        assert sliced is _TEMPLATE_CONTENT

    def test_unknown_type_falls_through_to_else(self):
        """Unknown assert_type → keep only else fallback (no matching branch).
        The else fallback at L6331 handles unsupported assert_types.
        """
        sliced = _slice_verify_dispatch(_TEMPLATE_CONTENT, "nonexistent_type")
        # Should still be smaller (all if/elif branches removed, only else kept)
        assert len(sliced) < len(_TEMPLATE_CONTENT)
        # Should contain the else fallback's content (the else branch handles
        # unknown types with a generic message)
        assert "_assert_type" in sliced  # else body references _assert_type

    def test_cache_returns_same_object(self):
        """Same assert_type twice → return cached object (same identity)."""
        first = _slice_verify_dispatch(_TEMPLATE_CONTENT, "visible")
        second = _slice_verify_dispatch(_TEMPLATE_CONTENT, "visible")
        assert first is second  # cached

    def test_different_assert_types_different_output(self):
        """Different assert_types → different sliced output."""
        visible_sliced = _slice_verify_dispatch(_TEMPLATE_CONTENT, "visible")
        text_sliced = _slice_verify_dispatch(_TEMPLATE_CONTENT, "text")
        assert visible_sliced != text_sliced


# ─────────────────────────────────────────────────────────────────────────────
# 6. Integration: build_verify_executor_sample_code
# ─────────────────────────────────────────────────────────────────────────────


class TestBuildVerifyExecutorSampleCodeIntegration:
    """Test that build_verify_executor_sample_code applies slicing end-to-end."""

    def _make_intent(self, assert_type):
        return json.dumps({
            "assertion": {"type": assert_type},
            "expectation": "test",
            "value": "test",
        })

    def test_visible_intent_produces_smaller_sample(self):
        """build_verify_executor_sample_code with visible intent → smaller
        sample_code than the full template."""
        intent = self._make_intent("visible")
        sample = build_verify_executor_sample_code(intent)
        assert len(sample) < len(_TEMPLATE_CONTENT), (
            f"Sliced sample ({len(sample)}) must be < template ({len(_TEMPLATE_CONTENT)})"
        )

    def test_visible_intent_preserves_p_fix_page_body_value(self):
        """build_verify_executor_sample_code with visible intent → sample
        contains P-Fix-PageBodyValue marker (B22 fix)."""
        intent = self._make_intent("visible")
        sample = build_verify_executor_sample_code(intent)
        assert "P-Fix-PageBodyValue" in sample

    def test_text_intent_removes_visible_branch(self):
        """build_verify_executor_sample_code with text intent → sample
        does NOT contain P-Fix-PageBodyValue (visible branch removed)."""
        intent = self._make_intent("text")
        sample = build_verify_executor_sample_code(intent)
        assert "P-Fix-PageBodyValue" not in sample

    def test_empty_intent_returns_full_template(self):
        """Empty assert_type intent → full template (no slicing).
        Placeholder replacement still happens (changes size slightly),
        but the full _assert_type dispatch chain must be intact.
        """
        intent = json.dumps({"assertion": {}})  # no type
        sample = build_verify_executor_sample_code(intent)
        # No slicing: the text branch (first in chain) must still be present
        assert "Text verify requires non-empty expected text" in sample, (
            "Empty assert_type must NOT trigger slicing — text branch (first "
            "in the dispatch chain) must still be present in the output"
        )
        # And the visible branch (P-Fix-PageBodyValue) must also be present
        assert "P-Fix-PageBodyValue" in sample, (
            "Empty assert_type must NOT trigger slicing — visible branch must "
            "still be present"
        )

    def test_placeholders_replaced(self):
        """build_verify_executor_sample_code replaces __INTENT_JSON__."""
        intent = self._make_intent("visible")
        sample = build_verify_executor_sample_code(intent)
        assert "__INTENT_JSON__" not in sample
        assert "visible" in sample  # intent content appears

    def test_fast_timeout_replaced(self):
        """build_verify_executor_sample_code replaces {FAST_TIMEOUT}.

        Uses assert_type="value" because the "visible" branch has no
        {FAST_TIMEOUT} placeholder — all {FAST_TIMEOUT} usages are
        either inside top-level helpers (stripped by _strip_verify_helpers
        under P-VerifyExternalize) or inside non-visible dispatch branches
        (sliced away by _slice_verify_dispatch). The "value" branch keeps
        {FAST_TIMEOUT} at L3564/L3569, so the replacement → 5000 is
        observable in the final sample. {LOAD_TIMEOUT} (test below) uses
        "visible" because it appears in top-level code (L129) that
        survives both slicing and helper stripping.
        """
        intent = self._make_intent("value")
        sample = build_verify_executor_sample_code(intent)
        assert "{FAST_TIMEOUT}" not in sample
        assert "5000" in sample

    def test_load_timeout_replaced(self):
        """build_verify_executor_sample_code replaces {LOAD_TIMEOUT}."""
        intent = self._make_intent("visible")
        sample = build_verify_executor_sample_code(intent)
        assert "{LOAD_TIMEOUT}" not in sample
        assert "10000" in sample
