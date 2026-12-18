"""Smoke test for intent_models.py — run directly to verify basic functionality."""
import sys
import importlib.util
from pathlib import Path

# Direct module load to avoid mcp_server/__init__.py circular import
spec = importlib.util.spec_from_file_location(
    "intent_models",
    Path(__file__).parent.parent / "src" / "mcp_server" / "intent_models.py",
)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def test_basic_nested():
    v = mod.validate_intent_hint({
        "action": "click",
        "target": {"type": "button", "semantic_locator": {"label": "Save", "context": "form"}}
    })
    assert v.action == "click"
    assert v.target.type == "button"
    assert v.target.semantic_locator.label == "Save"
    assert v.target.semantic_locator.context == "form"
    print("Test 1 OK: basic nested input")


def test_flat_input():
    v = mod.validate_intent_hint({
        "action": "click",
        "target_type": "button",
        "label": "Save",
        "context": "form"
    })
    assert v.target.type == "button"
    assert v.target.semantic_locator.label == "Save"
    assert v.target.semantic_locator.context == "form"
    print("Test 2 OK: flat input normalized to nested")


def test_missing_action():
    try:
        mod.validate_intent_hint({"target": {"type": "button"}})
        assert False, "Should have raised SchemaError"
    except mod.SchemaError as e:
        assert len(e.violations) == 1
        assert e.violations[0]["field"] == "action"
        print("Test 3 OK: missing action raises SchemaError with field=action")


def test_unknown_extra_field():
    try:
        mod.validate_intent_hint({"action": "click", "foobar": "x"})
        assert False, "Should have raised SchemaError"
    except mod.SchemaError as e:
        assert any(v["field"] == "foobar" for v in e.violations), f"Expected foobar violation, got: {e.violations}"
        print("Test 4 OK: unknown extra field 'foobar' raises SchemaError")


def test_invalid_action_literal():
    try:
        mod.validate_intent_hint({"action": "explode"})
        assert False, "Should have raised SchemaError"
    except mod.SchemaError as e:
        assert any("action" in v["field"] for v in e.violations)
        print("Test 5 OK: invalid action 'explode' raises SchemaError")


def test_invalid_target_type_literal():
    try:
        mod.validate_intent_hint({"action": "click", "target": {"type": "spaceship"}})
        assert False, "Should have raised SchemaError"
    except mod.SchemaError as e:
        assert any("type" in v["field"] for v in e.violations)
        print("Test 6 OK: invalid target type 'spaceship' raises SchemaError")


def test_export_schema():
    schema = mod.export_json_schema()
    assert schema["title"] == "IntentHint"
    assert "action" in schema["properties"]
    assert "enum" in schema["properties"]["action"]
    assert "click" in schema["properties"]["action"]["enum"]
    assert schema["additionalProperties"] is False
    print(f"Test 7 OK: schema export has {len(schema['properties']['action']['enum'])} action values")


def test_state_changed_assertion():
    v = mod.validate_intent_hint({
        "action": "verify",
        "target": {"type": "checkbox", "ref_step": 3},
        "assertion": {"type": "state_changed", "attribute": "checked", "ref_step": 3}
    })
    assert v.action == "verify"
    assert v.assertion.type == "state_changed"
    assert v.assertion.attribute == "checked"
    assert v.target.ref_step == 3
    print("Test 8 OK: state_changed assertion with ref_step")


def test_record_intent_hint():
    ri = mod.validate_record_intent_hint({
        "action": "click",
        "target_type": "button",
        "recorded_locator": {
            "css": "button.save-btn",
            "playwright": "page.get_by_role('button', name='Save')",
        },
        "container_anchor": {"heading": "User Profile"}
    })
    assert ri.action == "click"
    assert ri.target_type == "button"
    assert ri.recorded_locator.css == "button.save-btn"
    assert ri.container_anchor.heading == "User Profile"
    print("Test 9 OK: record_intenthint validates")


def test_record_intent_hint_unknown_extra():
    try:
        mod.validate_record_intent_hint({
            "action": "click",
            "target_type": "button",
            "extra_field": "should fail"
        })
        assert False, "Should have raised SchemaError"
    except mod.SchemaError as e:
        assert any(v["field"] == "extra_field" for v in e.violations)
        print("Test 10 OK: record_intenthint rejects unknown extra field")


def test_container_anchor():
    v = mod.validate_intent_hint({
        "action": "click",
        "target": {
            "type": "switch",
            "semantic_locator": {
                "container_anchor": {"heading": "QA Settings", "card": "Risk Profile"}
            }
        }
    })
    assert v.target.semantic_locator.container_anchor.heading == "QA Settings"
    assert v.target.semantic_locator.container_anchor.card == "Risk Profile"
    print("Test 11 OK: container_anchor with heading + card")


def test_assertion_expected_values():
    v = mod.validate_intent_hint({
        "action": "verify",
        "target": {"type": "cell"},
        "assertion": {
            "type": "row_filter_match",
            "expected_values": ["test 274178", "RLHF"],
        }
    })
    assert v.assertion.expected_values == ["test 274178", "RLHF"]
    print("Test 12 OK: assertion.expected_values list preserved")


def test_normalize_no_side_effects():
    """normalize_flat_to_nested should not mutate input."""
    original = {"action": "click", "target_type": "button", "label": "Save"}
    original_copy = dict(original)
    mod.normalize_flat_to_nested(original)
    assert original == original_copy, "normalize_flat_to_nested mutated input!"
    print("Test 13 OK: normalize_flat_to_nested does not mutate input")


def test_non_dict_input():
    try:
        mod.validate_intent_hint("not a dict")
        assert False
    except mod.SchemaError as e:
        assert "object" in str(e).lower() or "dict" in str(e).lower()
        print("Test 14 OK: non-dict input raises SchemaError")


def test_all_action_values():
    """Every action value in the Literal should validate."""
    for action in mod.ActionLiteral.__args__:
        v = mod.validate_intent_hint({"action": action})
        assert v.action == action
    print(f"Test 15 OK: all {len(mod.ActionLiteral.__args__)} action values validate")


def test_all_assertion_types():
    """Every assertion type in the Literal should validate."""
    for at in mod.AssertionTypeLiteral.__args__:
        v = mod.validate_intent_hint({
            "action": "verify",
            "assertion": {"type": at}
        })
        assert v.assertion.type == at
    print(f"Test 16 OK: all {len(mod.AssertionTypeLiteral.__args__)} assertion types validate")


def test_round_trip_json():
    """JSON dump → load → equal (Pydantic round-trip)."""
    import json as _json
    original = {
        "action": "verify",
        "target": {"type": "cell", "semantic_locator": {"label": "Status", "context": "table"}},
        "assertion": {"type": "text", "operator": "equals", "expected": "Passed"}
    }
    v = mod.validate_intent_hint(original)
    dumped = v.model_dump(exclude_none=True)
    reloaded = mod.validate_intent_hint(dumped)
    assert reloaded.action == v.action
    assert reloaded.target.type == v.target.type
    assert reloaded.assertion.type == v.assertion.type
    print("Test 17 OK: JSON round-trip preserves shape")


def test_missing_required_field_in_assertion():
    """Assertion requires `type` field."""
    try:
        mod.validate_intent_hint({
            "action": "verify",
            "assertion": {"operator": "equals"}  # missing type
        })
        assert False
    except mod.SchemaError as e:
        assert any("type" in v["field"] for v in e.violations)
        print("Test 18 OK: assertion missing 'type' raises SchemaError")


def test_normalize_flat_to_nested_idempotent():
    """Running normalize twice should be idempotent (no double-wrap)."""
    data = {"action": "click", "target_type": "button", "label": "Save"}
    once = mod.normalize_flat_to_nested(data)
    twice = mod.normalize_flat_to_nested(once)
    assert once == twice, f"Non-idempotent: {once} vs {twice}"
    print("Test 19 OK: normalize_flat_to_nested is idempotent")


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    passed = 0
    failed = 0
    for t in tests:
        try:
            t()
            passed += 1
        except Exception as e:
            failed += 1
            print(f"FAIL {t.__name__}: {type(e).__name__}: {e}")
    print(f"\n{'=' * 60}")
    print(f"Result: {passed}/{passed + failed} passed")
    if failed:
        sys.exit(1)
