"""
P1 Milestone 1 — IntentHint Schema Contract: full unit test suite.

Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Section 3 Phase P1 (Milestone 1).

Test matrix (organized by category, see spec Verification Checklist):
    Category A — Valid inputs (each action, each target_type, each assertion_type)
    Category B — Missing required fields (action, assertion.type)
    Category C — Unknown extra fields (forbid mode)
    Category D — Invalid Literal values (typo detection)
    Category E — Nested structures (container_anchor, semantic_locator, recorded_locator)
    Category F — Flat → nested normalization (LLM/C# compatibility)
    Category G — RecordIntentHint (immutable recorder contract)
    Category H — SchemaError structure (field/message/type)
    Category I — JSON Schema export (single source of truth)
    Category J — Round-trip / idempotency / no side effects
    Category K — Edge cases (empty, None, Chinese strings, large payloads)
    Category L — Integration with existing IntentHint JSON in DB
    Category M — DNA extension fields (dna_id / dna_params / dna_suggested_id)

Run:
    pytest tests/test_intent_models.py -v

NOTE: This file uses importlib to load intent_models.py directly to avoid the
mcp_server/__init__.py circular import. Once that circular import is resolved
(separate task, not P1), this can switch to a normal `from mcp_server.intent_models import ...`.
"""

import json
import sys
import importlib.util
from pathlib import Path

import pytest


# ─────────────────────────────────────────────────────────────────────────────
# Module loading (bypass circular import)
# ─────────────────────────────────────────────────────────────────────────────

_INTENT_MODELS_PATH = (
    Path(__file__).parent.parent / "src" / "mcp_server" / "intent_models.py"
)


@pytest.fixture(scope="module")
def im():
    """Load intent_models.py as a module, bypassing mcp_server/__init__.py."""
    spec = importlib.util.spec_from_file_location("intent_models", _INTENT_MODELS_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ─────────────────────────────────────────────────────────────────────────────
# Category A — Valid inputs
# ─────────────────────────────────────────────────────────────────────────────


class TestValidInputs:
    def test_mobile_runtime_context_survives_strict_validation(self, im):
        context = {
            "action": "click", "step_text": "Complete account setup",
            "expectation": "Saved confirmation is visible",
            "case_context": {"instructions": "Complete the setup wizard", "expected_result": "Account is registered"},
            "step_history": [{"step_no": 1, "status": "passed", "result": "Settings opened"}],
        }
        validated = im.validate_intent_hint(context)
        assert validated.step_text == context["step_text"]
        assert validated.expectation == context["expectation"]
        assert validated.step_history == context["step_history"]
        schema = im.export_json_schema()
        assert schema["properties"]["step_history"]["type"] == "array"

    def test_minimal_action_only(self, im):
        """Just action — all other fields optional."""
        v = im.validate_intent_hint({"action": "click"})
        assert v.action == "click"
        assert v.target is None
        assert v.assertion is None

    @pytest.mark.parametrize("action", [
        "click", "fill", "select", "verify", "navigate",
        "toggle", "scroll", "upload", "wait", "keyboard",
    ])
    def test_each_action_value(self, im, action):
        v = im.validate_intent_hint({"action": action})
        assert v.action == action

    @pytest.mark.parametrize("target_type", [
        "link", "url", "button", "icon", "input", "dropdown", "checkbox",
        "tab", "cell", "menu_item", "body", "text", "switch",
        "table", "page", "dialog", "checkbox_group", "radio",
        "field", "element", "row", "column",
    ])
    def test_each_target_type_value(self, im, target_type):
        v = im.validate_intent_hint({
            "action": "click",
            "target": {"type": target_type}
        })
        assert v.target.type == target_type

    def test_navigate_url_target_with_query_params(self, im):
        """P-Fix-UrlNavigate: 'Access page url {url}?query=...' hints must pass
        strict validation with type='url' + semantic_locator.url carrying the
        FULL URL including query params (testCaseId etc. are load-bearing).
        Evidence: A3 case 1013725493859586048 — schema rejection caused the
        hint to be rewritten to label='Intent'/link navigation, dropping
        testCaseId and loading the page without test context."""
        full_url = "http://localhost:5173/intent?testCaseId=1013725218524499968"
        v = im.validate_intent_hint({
            "action": "navigate",
            "target": {
                "type": "url",
                "semantic_locator": {"url": full_url},
                "value": full_url,
            },
            "wait_navigation": True,
            "value": full_url,
        })
        assert v.action == "navigate"
        assert v.target.type == "url"
        assert v.target.semantic_locator.url == full_url
        assert "testCaseId=1013725218524499968" in v.target.semantic_locator.url
        assert v.wait_navigation is True

    @pytest.mark.parametrize("assertion_type", [
        "text", "value", "placeholder", "attribute",
        "checked", "unchecked", "disabled", "enabled", "readonly", "required",
        "visible", "hidden",
        "color", "background_color", "color_distinct",
        "table_cell", "table_header", "row_count", "row_filter_match",
        "empty", "count", "sort_order",
        "options", "selected",
        "form_error", "field_error", "modal_text", "toast", "notification",
        "url", "title",
        "datetime_range",
        "wait_until",
        "tooltip", "highlighted", "download", "clickable", "cursor", "state_changed",
    ])
    def test_each_assertion_type_value(self, im, assertion_type):
        v = im.validate_intent_hint({
            "action": "verify",
            "assertion": {"type": assertion_type}
        })
        assert v.assertion.type == assertion_type

    def test_full_nested_shape(self, im):
        """Complete nested IntentHint with all optional fields."""
        v = im.validate_intent_hint({
            "action": "verify",
            "target": {
                "type": "cell",
                "semantic_locator": {
                    "context": "table",
                    "label": "Status",
                    "column": "Result",
                    "row": "first",
                    "text": "Passed",
                    "menu_path": "A > B > C",
                    "container_anchor": {
                        "heading": "QA Results",
                        "card": "QA Section",
                        "section": "Adjustors",
                        "fieldset": "Pricing",
                        "row": "header",
                        "column": "Status",
                        "container": "main panel",
                    },
                },
                "value": "expected",
                "ref_step": 5,
            },
            "assertion": {
                "type": "text",
                "property": "textContent",
                "operator": "equals",
                "expected": "Passed",
                "expected_values": ["Passed", "Failed"],
                "attribute": "text",
                "ref_step": 3,
                "filter_scope": "all",
                "column": "Result",
                "group_column": "Category",
                "start": "2024-01-01",
                "end": "2024-12-31",
                "format": "YYYY-MM-DD",
                "timeout_seconds": 30,
            },
            "expectation": "Status should be Passed",
            "highlight": True,
            "wait_navigation": False,
            "expected": True,
            "value": "extra value",
        })
        assert v.action == "verify"
        assert v.target.type == "cell"
        assert v.target.semantic_locator.context == "table"
        assert v.target.semantic_locator.container_anchor.heading == "QA Results"
        assert v.assertion.type == "text"
        assert v.assertion.expected_values == ["Passed", "Failed"]
        assert v.assertion.timeout_seconds == 30
        assert v.highlight is True

    def test_minimal_verify(self, im):
        """Verify with just action + assertion.type."""
        v = im.validate_intent_hint({
            "action": "verify",
            "assertion": {"type": "visible"}
        })
        assert v.action == "verify"
        assert v.assertion.type == "visible"

    def test_navigate_action(self, im):
        """Navigate often has no target.type (just URL/value)."""
        v = im.validate_intent_hint({
            "action": "navigate",
            "target": {"value": "https://example.com"}
        })
        assert v.target.value == "https://example.com"


# ─────────────────────────────────────────────────────────────────────────────
# Category B — Missing required fields
# ─────────────────────────────────────────────────────────────────────────────


class TestMissingRequired:
    def test_missing_action_raises(self, im):
        with pytest.raises(im.SchemaError) as exc:
            im.validate_intent_hint({"target": {"type": "button"}})
        assert any(v["field"] == "action" for v in exc.value.violations)

    def test_empty_dict_raises(self, im):
        with pytest.raises(im.SchemaError) as exc:
            im.validate_intent_hint({})
        assert any(v["field"] == "action" for v in exc.value.violations)

    def test_assertion_missing_type_raises(self, im):
        with pytest.raises(im.SchemaError) as exc:
            im.validate_intent_hint({
                "action": "verify",
                "assertion": {"operator": "equals"}
            })
        assert any(v["field"].endswith("type") for v in exc.value.violations)

    def test_target_missing_type_is_allowed(self, im):
        """target.type is Optional — navigate steps may omit it."""
        v = im.validate_intent_hint({
            "action": "navigate",
            "target": {"value": "https://example.com"}
        })
        assert v.target.type is None
        assert v.target.value == "https://example.com"


# ─────────────────────────────────────────────────────────────────────────────
# Category C — Unknown extra fields (forbid mode)
# ─────────────────────────────────────────────────────────────────────────────


class TestUnknownExtras:
    def test_top_level_extra_raises(self, im):
        with pytest.raises(im.SchemaError) as exc:
            im.validate_intent_hint({"action": "click", "foobar": "x"})
        assert any(v["field"] == "foobar" for v in exc.value.violations)

    def test_nested_target_extra_raises(self, im):
        with pytest.raises(im.SchemaError) as exc:
            im.validate_intent_hint({
                "action": "click",
                "target": {"type": "button", "extra_target_field": 1}
            })
        assert any("extra_target_field" in v["field"] for v in exc.value.violations)

    def test_nested_semantic_locator_extra_raises(self, im):
        with pytest.raises(im.SchemaError) as exc:
            im.validate_intent_hint({
                "action": "click",
                "target": {
                    "type": "button",
                    "semantic_locator": {"unknown_locator_field": "x"}
                }
            })
        assert any("unknown_locator_field" in v["field"] for v in exc.value.violations)

    def test_assertion_extra_raises(self, im):
        with pytest.raises(im.SchemaError) as exc:
            im.validate_intent_hint({
                "action": "verify",
                "assertion": {"type": "text", "mystery_field": True}
            })
        assert any("mystery_field" in v["field"] for v in exc.value.violations)

    def test_container_anchor_extra_raises(self, im):
        with pytest.raises(im.SchemaError) as exc:
            im.validate_intent_hint({
                "action": "click",
                "target": {
                    "type": "button",
                    "semantic_locator": {
                        "container_anchor": {"unknown_anchor_field": "x"}
                    }
                }
            })
        assert any("unknown_anchor_field" in v["field"] for v in exc.value.violations)

    def test_typo_field_name_raises(self, im):
        """Common typo: 'acton' instead of 'action' should fail with missing action."""
        with pytest.raises(im.SchemaError) as exc:
            im.validate_intent_hint({"acton": "click"})
        # Should report BOTH missing action AND unknown 'acton'
        fields = [v["field"] for v in exc.value.violations]
        assert "action" in fields
        assert "acton" in fields


# ─────────────────────────────────────────────────────────────────────────────
# Category D — Invalid Literal values (typo detection)
# ─────────────────────────────────────────────────────────────────────────────


class TestInvalidLiterals:
    def test_invalid_action_raises(self, im):
        with pytest.raises(im.SchemaError) as exc:
            im.validate_intent_hint({"action": "explode"})
        assert any("action" in v["field"] for v in exc.value.violations)

    def test_action_case_sensitive(self, im):
        """Action values are case-sensitive (Literal). 'Click' should fail."""
        with pytest.raises(im.SchemaError) as exc:
            im.validate_intent_hint({"action": "Click"})
        assert any("action" in v["field"] for v in exc.value.violations)

    def test_invalid_target_type_raises(self, im):
        with pytest.raises(im.SchemaError) as exc:
            im.validate_intent_hint({
                "action": "click",
                "target": {"type": "spaceship"}
            })
        assert any("type" in v["field"] for v in exc.value.violations)

    def test_invalid_assertion_type_raises(self, im):
        with pytest.raises(im.SchemaError) as exc:
            im.validate_intent_hint({
                "action": "verify",
                "assertion": {"type": "nonexistent_assertion"}
            })
        assert any("type" in v["field"] for v in exc.value.violations)

    def test_invalid_context_raises(self, im):
        with pytest.raises(im.SchemaError) as exc:
            im.validate_intent_hint({
                "action": "click",
                "target": {
                    "type": "button",
                    "semantic_locator": {"context": "sidebar"}
                }
            })
        assert any("context" in v["field"] for v in exc.value.violations)

    def test_invalid_operator_raises(self, im):
        with pytest.raises(im.SchemaError) as exc:
            im.validate_intent_hint({
                "action": "verify",
                "assertion": {"type": "text", "operator": "kinda_like"}
            })
        assert any("operator" in v["field"] for v in exc.value.violations)


# ─────────────────────────────────────────────────────────────────────────────
# Category E — Nested structures
# ─────────────────────────────────────────────────────────────────────────────


class TestNestedStructures:
    def test_container_anchor_full(self, im):
        v = im.validate_intent_hint({
            "action": "click",
            "target": {
                "type": "switch",
                "semantic_locator": {
                    "container_anchor": {
                        "heading": "QA Settings",
                        "card": "Risk Profile",
                        "section": "Section A",
                        "fieldset": "Group 1",
                        "row": "row 1",
                        "column": "col 1",
                        "container": "main panel",
                    }
                }
            }
        })
        anchor = v.target.semantic_locator.container_anchor
        assert anchor.heading == "QA Settings"
        assert anchor.card == "Risk Profile"
        assert anchor.section == "Section A"
        assert anchor.fieldset == "Group 1"
        assert anchor.row == "row 1"
        assert anchor.column == "col 1"
        assert anchor.container == "main panel"

    def test_container_anchor_partial(self, im):
        """Only heading is fine — other anchor fields optional."""
        v = im.validate_intent_hint({
            "action": "click",
            "target": {
                "type": "button",
                "semantic_locator": {"container_anchor": {"heading": "Just Heading"}}
            }
        })
        assert v.target.semantic_locator.container_anchor.heading == "Just Heading"
        assert v.target.semantic_locator.container_anchor.card is None

    def test_semantic_locator_full(self, im):
        v = im.validate_intent_hint({
            "action": "click",
            "target": {
                "type": "cell",
                "semantic_locator": {
                    "context": "table",
                    "label": "Save",
                    "column": "Actions",
                    "row": "first",
                    "text": "Save Now",
                    "menu_path": "File > Save",
                }
            }
        })
        sem = v.target.semantic_locator
        assert sem.context == "table"
        assert sem.label == "Save"
        assert sem.column == "Actions"
        assert sem.row == "first"
        assert sem.text == "Save Now"
        assert sem.menu_path == "File > Save"

    def test_target_value_string(self, im):
        v = im.validate_intent_hint({
            "action": "fill",
            "target": {"type": "input", "value": "test input"}
        })
        assert v.target.value == "test input"

    def test_target_value_integer(self, im):
        """target.value can be int (numeric input)."""
        v = im.validate_intent_hint({
            "action": "fill",
            "target": {"type": "input", "value": 42}
        })
        assert v.target.value == 42

    def test_target_value_boolean(self, im):
        """target.value can be bool (checkbox)."""
        v = im.validate_intent_hint({
            "action": "toggle",
            "target": {"type": "checkbox", "value": True}
        })
        assert v.target.value is True

    def test_ref_step_cross_step_reference(self, im):
        """state_changed assertion uses ref_step for cross-step snapshot."""
        v = im.validate_intent_hint({
            "action": "verify",
            "target": {"type": "checkbox", "ref_step": 3},
            "assertion": {"type": "state_changed", "attribute": "checked", "ref_step": 3}
        })
        assert v.target.ref_step == 3
        assert v.assertion.ref_step == 3
        assert v.assertion.attribute == "checked"

    def test_assertion_with_all_optional_fields(self, im):
        """Assertion with every optional field populated."""
        v = im.validate_intent_hint({
            "action": "verify",
            "assertion": {
                "type": "datetime_range",
                "property": "value",
                "operator": "between",
                "expected": "2024-01-01",
                "expected_values": ["2024-01-01", "2024-12-31"],
                "attribute": "value",
                "ref_step": 2,
                "filter_scope": "all",
                "column": "Date",
                "group_column": "Category",
                "start": "2024-01-01",
                "end": "2024-12-31",
                "format": "YYYY-MM-DD",
                "timeout_seconds": 60,
            }
        })
        a = v.assertion
        assert a.type == "datetime_range"
        assert a.expected_values == ["2024-01-01", "2024-12-31"]
        assert a.timeout_seconds == 60
        assert a.format == "YYYY-MM-DD"


# ─────────────────────────────────────────────────────────────────────────────
# Category F — Flat → nested normalization (LLM/C# compatibility)
# ─────────────────────────────────────────────────────────────────────────────


class TestFlatNormalization:
    def test_flat_target_type_normalized(self, im):
        v = im.validate_intent_hint({
            "action": "click",
            "target_type": "button"
        })
        assert v.target.type == "button"

    def test_flat_label_normalized(self, im):
        v = im.validate_intent_hint({
            "action": "click",
            "label": "Save"
        })
        assert v.target.semantic_locator.label == "Save"

    def test_flat_value_normalized(self, im):
        v = im.validate_intent_hint({
            "action": "fill",
            "value": "test input"
        })
        assert v.target.value == "test input"

    def test_flat_context_normalized(self, im):
        v = im.validate_intent_hint({
            "action": "click",
            "context": "form"
        })
        assert v.target.semantic_locator.context == "form"

    def test_flat_column_normalized(self, im):
        v = im.validate_intent_hint({
            "action": "click",
            "column": "Project Name"
        })
        assert v.target.semantic_locator.column == "Project Name"

    def test_flat_row_normalized(self, im):
        v = im.validate_intent_hint({
            "action": "click",
            "row": "first"
        })
        assert v.target.semantic_locator.row == "first"

    def test_flat_container_anchor_normalized(self, im):
        v = im.validate_intent_hint({
            "action": "click",
            "container_anchor": {"heading": "QA Section"}
        })
        assert v.target.semantic_locator.container_anchor.heading == "QA Section"

    def test_flat_all_fields_normalized(self, im):
        """Full flat form: all flat fields merged into nested."""
        v = im.validate_intent_hint({
            "action": "click",
            "target_type": "button",
            "label": "Save",
            "value": "x",
            "context": "form",
            "column": "Actions",
            "row": "first",
            "container_anchor": {"heading": "Form Section"},
        })
        assert v.target.type == "button"
        assert v.target.semantic_locator.label == "Save"
        assert v.target.value == "x"
        assert v.target.semantic_locator.context == "form"
        assert v.target.semantic_locator.column == "Actions"
        assert v.target.semantic_locator.row == "first"
        assert v.target.semantic_locator.container_anchor.heading == "Form Section"

    def test_flat_does_not_override_nested(self, im):
        """If both flat and nested present, nested wins; flat is silently discarded.

        Also: the flat field MUST be removed from root, otherwise it would
        trigger `extra="forbid"` on IntentHint. This was a real bug fixed in
        normalize_flat_to_nested (always pop, regardless of nested presence).
        """
        v = im.validate_intent_hint({
            "action": "click",
            "target_type": "button",  # flat: button
            "label": "Flat Label",     # flat: would be discarded
            "target": {
                "type": "link",        # nested: link wins (different from flat)
                "semantic_locator": {"label": "Nested Label"}
            }
        })
        # Nested wins
        assert v.target.type == "link"
        assert v.target.semantic_locator.label == "Nested Label"

    def test_flat_overrides_when_nested_missing(self, im):
        """If flat present but nested missing, flat is used (promoted to nested)."""
        v = im.validate_intent_hint({
            "action": "click",
            "target_type": "button",
            "label": "Flat Label",
        })
        assert v.target.type == "button"
        assert v.target.semantic_locator.label == "Flat Label"

    def test_normalize_no_input_mutation(self, im):
        """normalize_flat_to_nested must NOT mutate the input dict."""
        original = {"action": "click", "target_type": "button", "label": "Save"}
        original_copy = json.loads(json.dumps(original))
        im.normalize_flat_to_nested(original)
        assert original == original_copy, "Input was mutated!"

    def test_normalize_idempotent(self, im):
        """Running normalize twice should produce identical result."""
        data = {"action": "click", "target_type": "button", "label": "Save"}
        once = im.normalize_flat_to_nested(data)
        twice = im.normalize_flat_to_nested(once)
        assert once == twice


# ─────────────────────────────────────────────────────────────────────────────
# Category G — RecordIntentHint (immutable recorder contract)
# ─────────────────────────────────────────────────────────────────────────────


class TestRecordIntentHint:
    def test_minimal_record(self, im):
        ri = im.validate_record_intent_hint({"action": "click"})
        assert ri.action == "click"
        assert ri.target_type is None
        assert ri.recorded_locator is None
        assert ri.container_anchor is None

    def test_full_record(self, im):
        ri = im.validate_record_intent_hint({
            "action": "click",
            "target_type": "button",
            "recorded_locator": {
                "css": "button.save-btn",
                "playwright": "page.get_by_role('button', name='Save')",
                "xpath": "//button[@class='save-btn']",
                "text": "Save",
            },
            "container_anchor": {
                "heading": "User Profile",
                "card": "Profile Card",
            }
        })
        assert ri.target_type == "button"
        assert ri.recorded_locator.css == "button.save-btn"
        assert ri.recorded_locator.playwright == "page.get_by_role('button', name='Save')"
        assert ri.recorded_locator.xpath == "//button[@class='save-btn']"
        assert ri.recorded_locator.text == "Save"
        assert ri.container_anchor.heading == "User Profile"
        assert ri.container_anchor.card == "Profile Card"

    def test_record_missing_action_raises(self, im):
        with pytest.raises(im.SchemaError) as exc:
            im.validate_record_intent_hint({"target_type": "button"})
        assert any(v["field"] == "action" for v in exc.value.violations)

    def test_record_unknown_extra_raises(self, im):
        with pytest.raises(im.SchemaError) as exc:
            im.validate_record_intent_hint({
                "action": "click",
                "target_type": "button",
                "extra_field": "should fail"
            })
        assert any(v["field"] == "extra_field" for v in exc.value.violations)

    def test_record_invalid_action_raises(self, im):
        with pytest.raises(im.SchemaError) as exc:
            im.validate_record_intent_hint({"action": "explode"})
        assert any("action" in v["field"] for v in exc.value.violations)

    def test_record_invalid_target_type_raises(self, im):
        with pytest.raises(im.SchemaError) as exc:
            im.validate_record_intent_hint({
                "action": "click",
                "target_type": "spaceship"
            })
        assert any("target_type" in v["field"] for v in exc.value.violations)

    def test_record_invalid_locator_field_raises(self, im):
        with pytest.raises(im.SchemaError) as exc:
            im.validate_record_intent_hint({
                "action": "click",
                "recorded_locator": {"invalid_field": "x"}
            })
        assert any("invalid_field" in v["field"] for v in exc.value.violations)


# ─────────────────────────────────────────────────────────────────────────────
# Category H — SchemaError structure
# ─────────────────────────────────────────────────────────────────────────────


class TestSchemaErrorStructure:
    def test_error_has_violations_list(self, im):
        try:
            im.validate_intent_hint({"action": "click", "foobar": "x"})
        except im.SchemaError as e:
            assert isinstance(e.violations, list)
            assert len(e.violations) >= 1
            v = e.violations[0]
            assert "field" in v
            assert "message" in v
            assert "type" in v

    def test_error_message_includes_count(self, im):
        try:
            im.validate_intent_hint({"foobar1": "x", "foobar2": "y"})
        except im.SchemaError as e:
            # Should report missing action + 2 extras = 3+ violations
            assert "violation" in str(e).lower()

    def test_error_violation_field_names(self, im):
        try:
            im.validate_intent_hint({"action": "click", "extra1": 1, "extra2": 2})
        except im.SchemaError as e:
            fields = [v["field"] for v in e.violations]
            assert "extra1" in fields
            assert "extra2" in fields

    def test_error_chained_from_validation_error(self, im):
        try:
            im.validate_intent_hint({"action": "explode"})
        except im.SchemaError as e:
            assert e.__cause__ is not None
            assert "ValidationError" in type(e.__cause__).__name__

    def test_non_dict_input_error(self, im):
        with pytest.raises(im.SchemaError) as exc:
            im.validate_intent_hint("not a dict")
        assert "object" in str(exc.value).lower()

    def test_list_input_error(self, im):
        with pytest.raises(im.SchemaError) as exc:
            im.validate_intent_hint([1, 2, 3])
        assert "object" in str(exc.value).lower()

    def test_none_input_error(self, im):
        with pytest.raises(im.SchemaError) as exc:
            im.validate_intent_hint(None)
        assert "object" in str(exc.value).lower()


# ─────────────────────────────────────────────────────────────────────────────
# Category I — JSON Schema export (single source of truth)
# ─────────────────────────────────────────────────────────────────────────────


class TestSchemaExport:
    def test_export_returns_dict(self, im):
        schema = im.export_json_schema()
        assert isinstance(schema, dict)

    def test_export_has_required_metadata(self, im):
        schema = im.export_json_schema()
        assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        assert schema["title"] == "IntentHint"
        assert schema["type"] == "object"

    def test_export_action_required(self, im):
        schema = im.export_json_schema()
        assert "action" in schema["required"]
        assert schema["required"] == ["action"]

    def test_export_additional_properties_false(self, im):
        schema = im.export_json_schema()
        assert schema["additionalProperties"] is False

    def test_export_action_enum_complete(self, im):
        schema = im.export_json_schema()
        action_enum = schema["properties"]["action"]["enum"]
        # Must include all 20 action values (14 original + 4 added for
        # intent_extractor.py alignment: clear/hover/drag/submit + 6 mobile
        # Appium actions from the mobile prompt vocabulary: back/home/
        # press_keycode/long_press/deep_link/scroll_to_element)
        expected = {"click", "fill", "select", "verify", "navigate",
                    "toggle", "scroll", "upload", "wait", "keyboard",
                    "clear", "hover", "drag", "submit",
                    "back", "home", "press_keycode", "long_press",
                    "deep_link", "scroll_to_element"}
        assert set(action_enum) == expected

    def test_export_has_target_schema(self, im):
        schema = im.export_json_schema()
        assert "target" in schema["properties"]
        assert schema["properties"]["target"]["type"] == "object"

    def test_export_has_assertion_schema(self, im):
        schema = im.export_json_schema()
        assert "assertion" in schema["properties"]

    def test_write_schema_file(self, im, tmp_path):
        out = im.write_schema_file(tmp_path / "test_schema.json")
        assert out.exists()
        loaded = json.loads(out.read_text(encoding="utf-8"))
        assert loaded["title"] == "IntentHint"

    def test_export_json_serializable(self, im):
        """Schema must be JSON-serializable (for C# mirror consumption)."""
        schema = im.export_json_schema()
        serialized = json.dumps(schema)
        deserialized = json.loads(serialized)
        assert deserialized == schema


# ─────────────────────────────────────────────────────────────────────────────
# Category J — Round-trip / idempotency
# ─────────────────────────────────────────────────────────────────────────────


class TestRoundTrip:
    def test_json_round_trip_preserves_shape(self, im):
        original = {
            "action": "verify",
            "target": {"type": "cell", "semantic_locator": {"label": "Status", "context": "table"}},
            "assertion": {"type": "text", "operator": "equals", "expected": "Passed"}
        }
        v = im.validate_intent_hint(original)
        dumped = v.model_dump(exclude_none=True)
        reloaded = im.validate_intent_hint(dumped)
        assert reloaded.action == v.action
        assert reloaded.target.type == v.target.type
        assert reloaded.assertion.type == v.assertion.type

    def test_validate_then_export_then_reimport(self, im):
        """Validated model dump should round-trip through JSON."""
        original = {
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "Save"}}
        }
        v = im.validate_intent_hint(original)
        json_str = json.dumps(v.model_dump(exclude_none=True))
        reloaded_dict = json.loads(json_str)
        v2 = im.validate_intent_hint(reloaded_dict)
        assert v2.action == v.action

    def test_flat_normalized_then_revalidated(self, im):
        """Flat input normalized by validate → result should pass re-validation."""
        flat_input = {
            "action": "click",
            "target_type": "button",
            "label": "Save",
            "context": "form"
        }
        v = im.validate_intent_hint(flat_input)
        dumped = v.model_dump(exclude_none=True)
        # Re-validate the dumped form — should pass cleanly (no flat fields left)
        v2 = im.validate_intent_hint(dumped)
        assert v2.action == "click"


# ─────────────────────────────────────────────────────────────────────────────
# Category K — Edge cases
# ─────────────────────────────────────────────────────────────────────────────


class TestEdgeCases:
    def test_empty_string_label(self, im):
        """Empty string is a valid label (not None)."""
        v = im.validate_intent_hint({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": ""}}
        })
        assert v.target.semantic_locator.label == ""

    def test_chinese_label(self, im):
        """Chinese characters in label (OneForma project uses Chinese UI)."""
        v = im.validate_intent_hint({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "保存按钮"}}
        })
        assert v.target.semantic_locator.label == "保存按钮"

    def test_chinese_container_anchor(self, im):
        v = im.validate_intent_hint({
            "action": "click",
            "target": {
                "type": "button",
                "semantic_locator": {
                    "container_anchor": {"heading": "用户设置"}
                }
            }
        })
        assert v.target.semantic_locator.container_anchor.heading == "用户设置"

    def test_unicode_value(self, im):
        v = im.validate_intent_hint({
            "action": "fill",
            "target": {"type": "input", "value": "ñoño ünïcödé"}
        })
        assert v.target.value == "ñoño ünïcödé"

    def test_large_expected_values_list(self, im):
        """Stress: 100 expected_values should validate fine."""
        values = [f"value_{i}" for i in range(100)]
        v = im.validate_intent_hint({
            "action": "verify",
            "assertion": {"type": "row_filter_match", "expected_values": values}
        })
        assert len(v.assertion.expected_values) == 100

    def test_deeply_nested_container_anchor(self, im):
        v = im.validate_intent_hint({
            "action": "click",
            "target": {
                "type": "button",
                "semantic_locator": {
                    "container_anchor": {
                        "heading": "L1",
                        "card": "L2",
                        "section": "L3",
                        "fieldset": "L4",
                        "row": "L5",
                        "column": "L6",
                        "container": "L7",
                    }
                }
            }
        })
        # All 7 anchor fields populated
        anchor = v.target.semantic_locator.container_anchor
        assert anchor.heading == "L1"
        assert anchor.container == "L7"

    def test_value_null_vs_missing(self, im):
        """null value vs missing value — both should be accepted (Optional)."""
        v1 = im.validate_intent_hint({"action": "fill", "target": {"type": "input", "value": None}})
        assert v1.target.value is None

        v2 = im.validate_intent_hint({"action": "fill", "target": {"type": "input"}})
        assert v2.target.value is None

    def test_zero_step_ref(self, im):
        """ref_step=0 should validate (though semantically odd)."""
        v = im.validate_intent_hint({
            "action": "verify",
            "target": {"ref_step": 0},
            "assertion": {"type": "state_changed", "attribute": "checked"}
        })
        assert v.target.ref_step == 0

    def test_negative_timeout_seconds(self, im):
        """Negative timeout is not explicitly forbidden by schema (could add validator later)."""
        v = im.validate_intent_hint({
            "action": "verify",
            "assertion": {"type": "wait_until", "timeout_seconds": -1}
        })
        assert v.assertion.timeout_seconds == -1

    def test_path_with_backslashes(self, im):
        """Windows file path as value — common in upload steps."""
        v = im.validate_intent_hint({
            "action": "upload",
            "target": {"type": "input", "value": "D:\\EDGE\\AI\\codenew\\file.txt"}
        })
        assert v.target.value == "D:\\EDGE\\AI\\codenew\\file.txt"

    def test_special_characters_in_label(self, im):
        """Special regex chars in label (should be treated as literal)."""
        v = im.validate_intent_hint({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "[Save] (v1.2) {draft}"}}
        })
        assert v.target.semantic_locator.label == "[Save] (v1.2) {draft}"

    def test_very_long_label(self, im):
        """Stress: very long label string."""
        long_label = "A" * 10000
        v = im.validate_intent_hint({
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": long_label}}
        })
        assert len(v.target.semantic_locator.label) == 10000

    def test_action_only_no_target(self, im):
        """Some actions (like 'wait') may not need a target."""
        v = im.validate_intent_hint({"action": "wait"})
        assert v.action == "wait"
        assert v.target is None

    def test_assertion_with_empty_expected_values(self, im):
        """Empty list is valid (length 0)."""
        v = im.validate_intent_hint({
            "action": "verify",
            "assertion": {"type": "row_filter_match", "expected_values": []}
        })
        assert v.assertion.expected_values == []

    def test_assertion_expected_values_single_item(self, im):
        """Single-item list (most common case)."""
        v = im.validate_intent_hint({
            "action": "verify",
            "assertion": {"type": "text", "expected_values": ["only one"]}
        })
        assert v.assertion.expected_values == ["only one"]


# ─────────────────────────────────────────────────────────────────────────────
# Category L — Integration with existing IntentHint JSON in DB
# ─────────────────────────────────────────────────────────────────────────────


class TestRealWorldExamples:
    """Test against actual IntentHint JSON shapes found in production runs."""

    def test_centrifuge_step1_admin_click(self, im):
        """From runGuid=cc9bc803 Step 1: Click 'Admin' button."""
        v = im.validate_intent_hint({
            "context": "menu",
            "action": "click",
            "target_type": "button",
            "label": "Admin",
            "value": "",
            "wait_navigation": True,
        })
        assert v.action == "click"
        assert v.target.type == "button"
        assert v.target.semantic_locator.label == "Admin"
        assert v.target.semantic_locator.context == "menu"
        assert v.wait_navigation is True

    def test_centrifuge_step3_locate_qa_card_as_target(self, im):
        """Locate QA category card — card as the target_type itself.

        Per user semantic convention (memory):
          - `container` is the generic default target_type when specific type is unknown
          - `card` / `section` / `fieldset` / `row` / `column` are specific types that
            coexist with `container` (not replacements)
        So `target.type=card` is a valid shape for 'verify the QA card is visible'.
        """
        v = im.validate_intent_hint({
            "action": "verify",
            "target_type": "card",
            "label": "QA",
        })
        assert v.action == "verify"
        assert v.target.type == "card"
        assert v.target.semantic_locator.label == "QA"

    def test_centrifuge_step3_locate_element_inside_qa_card(self, im):
        """Locate an element INSIDE the QA card — container_anchor.card.

        This is the dual of `target.type=card`: when the card is the CONTAINER
        (not the target itself), use `container_anchor.card` to scope the search.
        """
        v = im.validate_intent_hint({
            "action": "click",
            "target_type": "button",
            "label": "Edit",
            "container_anchor": {"card": "QA"},
        })
        assert v.target.type == "button"
        assert v.target.semantic_locator.label == "Edit"
        assert v.target.semantic_locator.container_anchor.card == "QA"

    def test_container_as_generic_target_type(self, im):
        """`container` is the generic default target_type for unknown container shapes."""
        v = im.validate_intent_hint({
            "action": "verify",
            "target_type": "container",
            "label": "Main Panel",
        })
        assert v.target.type == "container"
        assert v.target.semantic_locator.label == "Main Panel"

    def test_all_container_types_as_target_types(self, im):
        """Per user memory: container/card/section/fieldset/row/column all coexist
        as valid target_types. Parametric check that all 6 work.
        """
        for tt in ("container", "card", "section", "fieldset", "row", "column"):
            v = im.validate_intent_hint({
                "action": "verify",
                "target_type": tt,
                "label": f"Test {tt}",
            })
            assert v.target.type == tt

    def test_state_changed_assertion_real_example(self, im):
        """From OneForma Step10: state_changed assertion with ref_step."""
        v = im.validate_intent_hint({
            "action": "verify",
            "target": {
                "type": "checkbox",
                "ref_step": 3,
                "semantic_locator": {"label": "Auto-lock"}
            },
            "assertion": {
                "type": "state_changed",
                "attribute": "checked",
                "ref_step": 3,
            }
        })
        assert v.assertion.type == "state_changed"
        assert v.assertion.attribute == "checked"
        assert v.target.ref_step == 3

    def test_row_filter_match_with_expected_values(self, im):
        """CrossStepAutoLink injects expected_values — must survive validation."""
        v = im.validate_intent_hint({
            "action": "verify",
            "target": {"type": "table"},
            "assertion": {
                "type": "row_filter_match",
                "expected_values": ["test 274178", "RLHF"],
            }
        })
        assert v.assertion.expected_values == ["test 274178", "RLHF"]


# ─────────────────────────────────────────────────────────────────────────────
# Category M — DNA extension fields (dna_id / dna_params / dna_suggested_id)
# ─────────────────────────────────────────────────────────────────────────────


class TestDnaExtensionFields:
    """DNA (Dynamic Navigational Anchor) extension fields on SemanticLocator.

    Spec: dna-handshake-rescope-and-cascade-discovery (P0 Task 3).

    These fields are injected by case_importer._enrich_with_dna_id (Python)
    and must be preserved by StandardizeTestStepsForRunStandardAsync (C#)
    across intent_hint regeneration. Declaring them in the schema lets the
    C# standardizer's JObject.Parse keep them, eliminating the need for
    the C# ReinjectDnaFields regex workaround.
    """

    def test_dna_id_only_valid(self, im):
        """SemanticLocator accepts dna_id as a standalone field."""
        loc = im.SemanticLocator(dna_id="project_selector")
        assert loc.dna_id == "project_selector"
        assert loc.dna_params is None
        assert loc.dna_suggested_id is None

    def test_dna_id_with_dna_params_valid(self, im):
        """SemanticLocator accepts dna_id + dna_params together."""
        loc = im.SemanticLocator(
            dna_id="project_selector",
            dna_params={"project_name": "X"},
        )
        assert loc.dna_id == "project_selector"
        assert loc.dna_params == {"project_name": "X"}

    def test_dna_suggested_id_only_valid(self, im):
        """SemanticLocator accepts dna_suggested_id standalone.

        dna_suggested_id is the low-confidence DNA reference (dna_confidence
        0.5-0.7). Currently unused by runtime (only confidence >0.7 is in
        the DNA Registry), but kept in schema for future handshook controls.
        """
        loc = im.SemanticLocator(dna_suggested_id="some_id")
        assert loc.dna_suggested_id == "some_id"
        assert loc.dna_id is None
        assert loc.dna_params is None

    def test_dna_id_default_none(self, im):
        """dna_id defaults to None when not provided."""
        loc = im.SemanticLocator()
        assert loc.dna_id is None
        assert loc.dna_params is None
        assert loc.dna_suggested_id is None

    def test_dna_params_arbitrary_dict_valid(self, im):
        """dna_params accepts any dict shape (variable per DNA entry)."""
        loc = im.SemanticLocator(
            dna_id="header_dropdown_hover",
            dna_params={
                "parent_label": "Docs",
                "item_label": "Documentation",
            },
        )
        assert loc.dna_params["parent_label"] == "Docs"
        assert loc.dna_params["item_label"] == "Documentation"

    def test_unknown_field_still_raises(self, im):
        """Regression guard: extra='forbid' still rejects truly unknown fields.

        Only the 3 declared DNA fields are now allowed; other unknown fields
        must still raise ValidationError.
        """
        from pydantic import ValidationError as PydanticValidationError
        with pytest.raises(PydanticValidationError):
            im.SemanticLocator(unknown_field="X")

    def test_unknown_dna_field_name_raises(self, im):
        """Regression guard: typos in DNA field names must still raise.

        E.g., 'dna_param' (singular) or 'dna_ids' (plural) are NOT the
        declared fields and must be rejected by extra='forbid'.
        """
        from pydantic import ValidationError as PydanticValidationError
        with pytest.raises(PydanticValidationError):
            im.SemanticLocator(dna_param={"k": "v"})
        with pytest.raises(PydanticValidationError):
            im.SemanticLocator(dna_ids="project_selector")

    def test_validate_intent_hint_accepts_nested_dna_id(self, im):
        """validate_intent_hint accepts nested intent with
        target.semantic_locator.dna_id set.

        This is the integration path: case_importer injects DNA fields into
        intent_hint; after flat→nested normalization they live inside
        target.semantic_locator. The validator must accept this shape.
        """
        v = im.validate_intent_hint({
            "action": "click",
            "target": {
                "type": "button",
                "semantic_locator": {
                    "label": "Test Suite",
                    "dna_id": "header_menu_button",
                    "dna_params": {"menu_label": "Test Suite"},
                },
            },
        })
        assert v.action == "click"
        assert v.target.type == "button"
        assert v.target.semantic_locator.label == "Test Suite"
        assert v.target.semantic_locator.dna_id == "header_menu_button"
        assert v.target.semantic_locator.dna_params == {"menu_label": "Test Suite"}

    def test_validate_intent_hint_accepts_dna_suggested_id(self, im):
        """validate_intent_hint accepts dna_suggested_id in nested form."""
        v = im.validate_intent_hint({
            "action": "click",
            "target": {
                "type": "button",
                "semantic_locator": {
                    "label": "Save",
                    "dna_suggested_id": "low_confidence_candidate",
                },
            },
        })
        assert v.target.semantic_locator.dna_suggested_id == "low_confidence_candidate"

    def test_dna_fields_optional_in_validate_intent_hint(self, im):
        """Steps without DNA fields still validate (all 3 are Optional)."""
        v = im.validate_intent_hint({
            "action": "click",
            "target": {
                "type": "button",
                "semantic_locator": {"label": "Save"},
            },
        })
        assert v.target.semantic_locator.dna_id is None
        assert v.target.semantic_locator.dna_params is None
        assert v.target.semantic_locator.dna_suggested_id is None

    def test_dna_fields_round_trip(self, im):
        """DNA fields survive model_dump → re-validate round trip."""
        original = {
            "action": "click",
            "target": {
                "type": "button",
                "semantic_locator": {
                    "label": "Remove",
                    "dna_id": "table_action_button",
                    "dna_params": {"button_label": "Remove"},
                },
            },
        }
        v = im.validate_intent_hint(original)
        dumped = v.model_dump(exclude_none=True)
        # DNA fields must be present in the dumped form
        assert dumped["target"]["semantic_locator"]["dna_id"] == "table_action_button"
        assert dumped["target"]["semantic_locator"]["dna_params"] == {"button_label": "Remove"}
        # Re-validate the dumped form — must pass cleanly
        v2 = im.validate_intent_hint(dumped)
        assert v2.target.semantic_locator.dna_id == "table_action_button"
        assert v2.target.semantic_locator.dna_params == {"button_label": "Remove"}


# ─────────────────────────────────────────────────────────────────────────────
# Category N — llm_fallback_eligible flag (Task 1 marker-driven LLM fallback)
# ─────────────────────────────────────────────────────────────────────────────


class TestLlmFallbackEligible:
    """llm_fallback_eligible flag on IntentHint (root-level, not SemanticLocator).

    Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 1).

    This flag controls whether IntentDirect failure on a step may fall back
    to LLM (RouteViaLlmAsync) at runtime. Default False (90% of steps never
    invoke LLM). Set to True by harness standardize (Task 2) or user UI toggle.
    """

    def test_default_is_false(self, im):
        """Flag defaults to False when not provided."""
        v = im.validate_intent_hint({"action": "click"})
        assert v.llm_fallback_eligible is False

    def test_explicit_true_accepted(self, im):
        """Flag accepts True — step is eligible for LLM fallback."""
        v = im.validate_intent_hint({
            "action": "click",
            "llm_fallback_eligible": True,
        })
        assert v.llm_fallback_eligible is True

    def test_explicit_false_accepted(self, im):
        """Flag accepts explicit False (same as default)."""
        v = im.validate_intent_hint({
            "action": "click",
            "llm_fallback_eligible": False,
        })
        assert v.llm_fallback_eligible is False

    def test_field_in_json_schema_export(self, im):
        """Flag must appear in export_json_schema() properties."""
        schema = im.export_json_schema()
        assert "llm_fallback_eligible" in schema["properties"]
        prop = schema["properties"]["llm_fallback_eligible"]
        assert prop["type"] == "boolean"
        assert prop["default"] is False

    def test_round_trip_preserves_true(self, im):
        """Flag survives model_dump → re-validate round trip (True case)."""
        original = {
            "action": "verify",
            "llm_fallback_eligible": True,
        }
        v = im.validate_intent_hint(original)
        dumped = v.model_dump(exclude_none=True)
        assert dumped["llm_fallback_eligible"] is True
        v2 = im.validate_intent_hint(dumped)
        assert v2.llm_fallback_eligible is True

    def test_round_trip_preserves_false(self, im):
        """Flag survives model_dump → re-validate round trip (False case)."""
        original = {
            "action": "click",
            "llm_fallback_eligible": False,
        }
        v = im.validate_intent_hint(original)
        dumped = v.model_dump(exclude_none=True)
        # exclude_none=True keeps False (it's not None), but model_dump
        # includes explicit False. Verify it's there or defaults correctly.
        v2 = im.validate_intent_hint(dumped)
        assert v2.llm_fallback_eligible is False

    def test_json_serialization_db_round_trip(self, im):
        """Flag survives JSON serialization (DB storage → reload path).

        IntentHint JSON is stored in TestCaseEntity.IntentHints (nvarchar max).
        The C# IntentHintLoader reads it and propagates
        IntentHintEntry.LlmFallbackEligible to TestStep.LlmFallbackEligible.
        This test verifies the Python-side JSON round trip is lossless.
        """
        original = {
            "action": "navigate",
            "target": {"type": "menu_item"},
            "llm_fallback_eligible": True,
        }
        json_str = json.dumps(original)
        reloaded = json.loads(json_str)
        v = im.validate_intent_hint(reloaded)
        assert v.llm_fallback_eligible is True

    def test_not_in_required_fields(self, im):
        """Flag is optional (not in required list) — default False."""
        schema = im.export_json_schema()
        assert "llm_fallback_eligible" not in schema.get("required", [])
        # Only action is required
        assert schema["required"] == ["action"]

    def test_strict_mode_accepts_field(self, im):
        """extra='forbid' must NOT reject llm_fallback_eligible.

        Regression guard: if the field were removed from the model but
        kept in DB JSON, extra='forbid' would raise ValidationError.
        This test ensures the field declaration stays in sync with DB data.
        """
        # This should NOT raise
        v = im.validate_intent_hint({
            "action": "click",
            "llm_fallback_eligible": True,
        })
        assert v.llm_fallback_eligible is True
