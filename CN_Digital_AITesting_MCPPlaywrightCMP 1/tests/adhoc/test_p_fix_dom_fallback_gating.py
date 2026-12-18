"""P-Fix-DomFallbackOnlyWhenNoCrossStep: VerifyEngine DOM fallback gating test.

Regression evidence (centrifuge_pricing, runGuid=f70235ca, 2026-07-23):
  - C# CrossStepAutoLink excluded "test" from expected_values (search-class label)
  - expected_values = [50, Data Collection, 99, 101, test1aa]  (correct, no "test")
  - But Python verify_runtime.py.tpl had UNCONDITIONAL DOM fallback that read
    search input value from DOM → "test" re-added to filter_tokens
  - filter_tokens = [50, Data Collection, 99, 101, test1aa, test]  (wrong!)
  - Row doesn't contain "test" → "Filter mismatch: 1 of 1 rows do not match"

Fix:
  - DOM fallback (search-box + filter-dropdown value reading) is now gated by
    `if not _cross_step_values:` — only runs when backend didn't inject
    expected_values
  - When expected_values is present, DOM search-box values are NOT added to
    filter_tokens (they are search filters, not record-field values)

This test mirrors the verify_runtime.py.tpl filter_tokens construction logic
to verify the gating behavior.
"""
from __future__ import annotations

import pytest
from typing import List, Optional


# ─── Mirror the verify_runtime.py.tpl filter_tokens construction ─────────
# Source of truth: verify_runtime.py.tpl L2592-2682
# This mirror is kept in sync with the template.

def build_filter_tokens(
    expected: Optional[list | str],
    cross_step_values: Optional[list],
    dom_tokens: Optional[list],
) -> List[str]:
    """Mirror of verify_runtime.py.tpl filter_tokens construction.

    Args:
        expected: _expected field from assertion (list or comma-separated string)
        cross_step_values: expected_values injected by backend CrossStepAutoLink
        dom_tokens: values read from DOM search-box + filter-dropdown

    Returns:
        Final filter_tokens list used for row matching
    """
    # L2592-2596: Build initial _filter_tokens from _expected
    filter_tokens: List[str] = []
    if isinstance(expected, list):
        filter_tokens = [str(t) for t in expected if t]
    elif isinstance(expected, str) and expected:
        filter_tokens = [t.strip() for t in expected.split(",") if t.strip()]

    # L2602-2624: CrossStepAutoLink — when expected_values present, discard
    # _expected-derived tokens and use only expected_values
    csv = cross_step_values or []
    if isinstance(csv, list) and csv:
        filter_tokens = []
        for v in csv:
            v = str(v).strip()
            if v and v not in filter_tokens:
                filter_tokens.append(v)

    # L2632-2633: MultiValueExists — when no cross_step_values but multiple
    # filter_tokens from _expected, treat as cross_step_values
    if not csv and len(filter_tokens) > 1:
        csv = list(filter_tokens)

    # L2636-2682: P-Fix-DomFallbackOnlyWhenNoCrossStep — DOM fallback gated
    # ONLY runs when _cross_step_values is empty
    if not csv:
        if dom_tokens and isinstance(dom_tokens, list):
            for t in dom_tokens:
                t = str(t).strip()
                if t and t not in filter_tokens:
                    filter_tokens.append(t)

    return filter_tokens


# ─── P-Fix-DomFallbackOnlyWhenNoCrossStep: gating tests ──────────────────

class TestDomFallbackGatedByCrossStepValues:
    """DOM fallback must NOT run when _cross_step_values is non-empty."""

    def test_cross_step_values_present_dom_ignored(self):
        """When expected_values is present, DOM search-box value must NOT be added."""
        # Simulates runGuid=f70235ca Step12:
        # C# excluded "test" → expected_values=[50, Data Collection, 99, 101, test1aa]
        # DOM search input still has "test" (Step3 search input)
        result = build_filter_tokens(
            expected=None,
            cross_step_values=["50", "Data Collection", "99", "101", "test1aa"],
            dom_tokens=["test"],  # DOM search-box value
        )

        assert "test" not in result, (
            "DOM search-box value 'test' must NOT be in filter_tokens when "
            "cross_step_values is present. It is a search filter, not a "
            "record-field value."
        )
        assert "test1aa" in result, "Real record value must be present"
        assert "50" in result, "Real record value must be present"

    def test_cross_step_values_empty_dom_used(self):
        """When expected_values is empty, DOM fallback must run (backward compat)."""
        result = build_filter_tokens(
            expected=None,
            cross_step_values=[],
            dom_tokens=["test"],
        )

        assert "test" in result, (
            "DOM fallback must run when cross_step_values is empty "
            "(backward compat with non-cross-step verify)"
        )

    def test_cross_step_values_none_dom_used(self):
        """When expected_values is None, DOM fallback must run."""
        result = build_filter_tokens(
            expected=None,
            cross_step_values=None,
            dom_tokens=["active", "running"],
        )

        assert "active" in result
        assert "running" in result

    def test_cross_step_values_present_multiple_dom_ignored(self):
        """Multiple DOM values must all be ignored when cross_step_values present."""
        result = build_filter_tokens(
            expected=None,
            cross_step_values=["AD1", "test1aa"],
            dom_tokens=["test", "active", "running", "filter_val"],
        )

        for dom_val in ["test", "active", "running", "filter_val"]:
            assert dom_val not in result, (
                f"DOM value '{dom_val}' must NOT be in filter_tokens when "
                "cross_step_values is present"
            )
        assert "AD1" in result
        assert "test1aa" in result


class TestDomFallbackDedupStillWorks:
    """When DOM fallback runs, deduplication must still work."""

    def test_dom_dedup_with_expected(self):
        """DOM fallback deduplicates against existing filter_tokens."""
        result = build_filter_tokens(
            expected="AD1",
            cross_step_values=[],
            dom_tokens=["AD1", "test"],  # AD1 already in filter_tokens from expected
        )

        # AD1 should appear only once (dedup)
        assert result.count("AD1") == 1
        # test from DOM should be added (no cross_step_values)
        assert "test" in result

    def test_dom_dedup_within_itself(self):
        """DOM fallback deduplicates within its own tokens."""
        result = build_filter_tokens(
            expected=None,
            cross_step_values=[],
            dom_tokens=["test", "test", "active", "active"],
        )

        assert result.count("test") == 1
        assert result.count("active") == 1


class TestCrossStepValuesDiscardExpected:
    """When cross_step_values present, _expected-derived tokens are discarded."""

    def test_expected_discarded_when_cross_step_present(self):
        """_expected tokens must be discarded when cross_step_values is present.

        This is the P-ChainedLocator-Only behavior: expected_values from real
        DOM captures are authoritative, _expected from LLM paraphrasing is not.
        """
        result = build_filter_tokens(
            expected=["new combination", "appears"],  # LLM paraphrased
            cross_step_values=["AD1", "test1aa", "897208"],  # Real data
            dom_tokens=["test"],  # Should be ignored (cross_step present)
        )

        assert "new combination" not in result, "Paraphrased _expected must be discarded"
        assert "appears" not in result, "Paraphrased _expected must be discarded"
        assert "test" not in result, "DOM value must be ignored"
        assert "AD1" in result
        assert "test1aa" in result
        assert "897208" in result

    def test_expected_used_when_no_cross_step(self):
        """_expected tokens used when no cross_step_values (backward compat)."""
        result = build_filter_tokens(
            expected=["AD1", "test1aa"],
            cross_step_values=[],
            dom_tokens=[],
        )

        assert "AD1" in result
        assert "test1aa" in result


class TestMultiValueExistsSemantics:
    """MultiValueExists: when no cross_step but multiple _expected tokens."""

    def test_multi_expected_treated_as_cross_step(self):
        """When no cross_step_values but multiple _expected tokens, treat as cross_step.

        This means DOM fallback should NOT run (because the multi-value _expected
        was promoted to cross_step_values on L2632-2633).
        """
        result = build_filter_tokens(
            expected="AD1, test1aa, 897208",  # comma-separated multi-value
            cross_step_values=[],
            dom_tokens=["test"],  # Should be ignored (multi-value promoted to cross_step)
        )

        assert "AD1" in result
        assert "test1aa" in result
        assert "897208" in result
        # DOM fallback should NOT run because multi-value was promoted to cross_step
        assert "test" not in result, (
            "DOM value must be ignored when multi-value _expected was promoted "
            "to cross_step_values (MultiValueExists semantics)"
        )

    def test_single_expected_not_promoted(self):
        """Single _expected token is NOT promoted to cross_step_values.

        DOM fallback should still run.
        """
        result = build_filter_tokens(
            expected="AD1",
            cross_step_values=[],
            dom_tokens=["test"],
        )

        assert "AD1" in result
        assert "test" in result, "DOM fallback must run for single _expected token"


# ─── Regression: real-world scenario from runGuid=f70235ca ──────────────

class TestRealWorldScenarioF70235ca:
    """Exact scenario from runGuid=f70235ca Step12 failure."""

    def test_full_scenario_no_test_in_filter_tokens(self):
        """Full scenario: C# excludes search value, Python must also exclude DOM value."""
        # C# VerifyIntentBuilder excluded "test" (label="search")
        # expected_values = [50, Data Collection, 99, 101, test1aa]
        # DOM search input still has "test" from Step3

        result = build_filter_tokens(
            expected=None,  # No _expected from assertion
            cross_step_values=["50", "Data Collection", "99", "101", "test1aa"],
            dom_tokens=["test"],  # DOM search-box value
        )

        # filter_tokens must NOT contain "test"
        assert "test" not in result, (
            "BUG: 'test' from DOM search-box leaked into filter_tokens. "
            "This is the exact regression from runGuid=f70235ca Step12."
        )
        # filter_tokens must contain all real record values
        for v in ["50", "Data Collection", "99", "101", "test1aa"]:
            assert v in result, f"Real record value '{v}' must be in filter_tokens"

        # The row "test1aa | 50 | Data Collection | 99 | 101" would match
        # because all filter_tokens are present in the row text


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
