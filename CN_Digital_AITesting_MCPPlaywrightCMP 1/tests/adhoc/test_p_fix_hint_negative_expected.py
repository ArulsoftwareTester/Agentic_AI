"""P-Fix-HintNegativeExpected — intent_hint structured negation routing.

Evidence: flow_tms Phase 2 batch-1 triage (triage_ledger_20260923.md, family
F2) — Disable Vendor-2/-3 verify steps carry the negation ONLY as
intent_hint {"target_type": "dropdown", "value": "VendorA", "expected":
false} while the `expectation` field is empty. _infer_assertion_from_expectation
sees the empty text, finds no negative keyword, and defaults to the
`selected` route → "No selected value in dropdown" false failure.

Fix: normalize_verify_intent routes to options/not_contains directly from
the hint signal (raw.expected is False + dropdown-family target_type +
non-empty value), while keeping disabled/enabled phrasing on the
_infer path (P-Fix-DropdownOptionState owns that route).
"""
import pytest


def _normalize(raw, expectation=""):
    from src.mcp_server.verify_engine.verify_intent import normalize_verify_intent
    return normalize_verify_intent(raw, expectation=expectation)


class TestHintNegativeExpected:
    def test_f2_exact_shape_routes_to_options_not_contains(self):
        """Exact batch-1 F2 intent_hint shape: expected=false, empty expectation."""
        raw = {
            "action": "verify",
            "context": "form",
            "target_type": "dropdown",
            "label": "Vendor",
            "value": "VendorA",
            "expected": False,
            "llm_fallback_eligible": False,
            "project": "flow_tms",
        }
        result = _normalize(raw, expectation="")
        assertion = result["assertion"]
        assert assertion["type"] == "options", (
            f"hint expected=false on dropdown must route to options, got {assertion['type']!r}"
        )
        assert assertion["operator"] == "not_contains"
        assert assertion["expected"] == "VendorA"

    def test_select_alias_also_routes(self):
        raw = {
            "action": "verify",
            "target_type": "select",
            "label": "Role",
            "value": "Vendor PM",
            "expected": False,
        }
        result = _normalize(raw, expectation="")
        assertion = result["assertion"]
        assert assertion["type"] == "options"
        assert assertion["operator"] == "not_contains"
        assert assertion["expected"] == "Vendor PM"

    def test_disabled_intent_not_preempted_by_hint(self):
        """P-Fix-DropdownOptionState route must win when the expectation text
        states an option-state check (禁用), even with hint expected=false."""
        raw = {
            "action": "verify",
            "target_type": "dropdown",
            "label": "Vendor",
            "value": "VendorA",
            "expected": False,
        }
        result = _normalize(
            raw, expectation="验证'Vendor'下拉列表中'VendorA'选项已禁用"
        )
        assertion = result["assertion"]
        assert assertion["type"] == "disabled", (
            f"disabled phrasing must keep the disabled route, got {assertion['type']!r}"
        )

    def test_positive_hint_does_not_route_to_not_contains(self):
        """Without the hint signal (expected missing), routing is unchanged."""
        raw = {
            "action": "verify",
            "target_type": "dropdown",
            "label": "Vendor",
            "value": "VendorA",
        }
        result = _normalize(raw, expectation="")
        assertion = result["assertion"]
        assert not (
            assertion["type"] == "options"
            and assertion.get("operator") == "not_contains"
        ), "absent expected hint must not trigger the negative-options route"

    def test_expected_true_does_not_route_to_not_contains(self):
        raw = {
            "action": "verify",
            "target_type": "dropdown",
            "label": "Vendor",
            "value": "VendorA",
            "expected": True,
        }
        result = _normalize(raw, expectation="")
        assertion = result["assertion"]
        assert not (
            assertion["type"] == "options"
            and assertion.get("operator") == "not_contains"
        ), "expected=true must not trigger the negative-options route"

    def test_empty_value_does_not_route_to_not_contains(self):
        raw = {
            "action": "verify",
            "target_type": "dropdown",
            "label": "Vendor",
            "value": "",
            "expected": False,
        }
        result = _normalize(raw, expectation="")
        assertion = result["assertion"]
        assert not (
            assertion["type"] == "options"
            and assertion.get("operator") == "not_contains"
        ), "empty value gives the assertion nothing to exclude — keep _infer route"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
