"""P-Fix-ExecutabilityContractGate: positional descriptor normalization tests.

Regression evidence (runGuid=597af1e2 / 4736082d, 2026-08-08):
  - harness (element_case_builder._build_rewritten_target) extracts positional
    words like "first row" into structured row_spec="first" + label=None.
  - But LLM standardize (Run From Start) regenerates intent_hint from raw NL
    and emits label="first row" (a synthetic phrase with no DOM text match).
  - MCP normalize_flat_to_nested did NOT map flat row_spec/column_spec → nested
    target.semantic_locator, so C#-injected flat fields were silently dropped.
  - Result: table executor read row_spec=None → defaulted to "first" → wrong
    row clicked OR "Element is outside of the viewport" / "No row found".

Fix (3 layers):
  1. Python normalize_flat_to_nested: map flat row_spec/column_spec → nested.
  2. Python normalize_positional_descriptor: rewrite "first row" label →
     row_spec="first" + label=None + target.type="row" (idempotent).
  3. C# PreservePositionalDescriptorsThroughStandardization: re-inject
     row_spec/column_spec/target_type that LLM stripped (covered by C# tests).

This test file covers layers 1 + 2 + validate_intent_hint integration.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest


# ─── Module loading (bypass circular import, mirrors test_intent_models.py) ─

_INTENT_MODELS_PATH = (
    Path(__file__).parent.parent.parent / "src" / "mcp_server" / "intent_models.py"
)


@pytest.fixture(scope="module")
def im():
    """Load intent_models.py as a module, bypassing mcp_server/__init__.py."""
    spec = importlib.util.spec_from_file_location("intent_models", _INTENT_MODELS_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ─── normalize_flat_to_nested: row_spec / column_spec mapping ─────────────────


class TestNormalizeFlatToNestedRowSpecColumnSpec:
    """Layer 1: flat row_spec/column_spec → nested target.semantic_locator."""

    def test_flat_row_spec_maps_to_nested(self, im):
        """Flat top-level row_spec moves to target.semantic_locator.row_spec."""
        data = {
            "action": "click",
            "target_type": "row",
            "row_spec": "first",
        }
        result = im.normalize_flat_to_nested(data)
        assert result["target"]["semantic_locator"]["row_spec"] == "first"
        assert "row_spec" not in result  # removed from root

    def test_flat_column_spec_maps_to_nested(self, im):
        """Flat top-level column_spec moves to target.semantic_locator.column_spec."""
        data = {
            "action": "click",
            "target_type": "column",
            "column_spec": "last",
        }
        result = im.normalize_flat_to_nested(data)
        assert result["target"]["semantic_locator"]["column_spec"] == "last"
        assert "column_spec" not in result

    def test_nested_row_spec_preserved_when_flat_absent(self, im):
        """Nested row_spec is preserved when no flat row_spec is present."""
        data = {
            "action": "click",
            "target": {
                "type": "row",
                "semantic_locator": {"row_spec": "second"},
            },
        }
        result = im.normalize_flat_to_nested(data)
        assert result["target"]["semantic_locator"]["row_spec"] == "second"

    def test_nested_wins_when_both_flat_and_nested_present(self, im):
        """Nested row_spec wins when both flat and nested are present (nested wins)."""
        data = {
            "action": "click",
            "row_spec": "first",  # flat
            "target": {
                "type": "row",
                "semantic_locator": {"row_spec": "last"},  # nested wins
            },
        }
        result = im.normalize_flat_to_nested(data)
        assert result["target"]["semantic_locator"]["row_spec"] == "last"
        assert "row_spec" not in result  # flat removed from root

    def test_flat_row_spec_N_value(self, im):
        """Flat row_spec='N' (numeric catch-all) maps correctly."""
        data = {"action": "click", "row_spec": "N"}
        result = im.normalize_flat_to_nested(data)
        assert result["target"]["semantic_locator"]["row_spec"] == "N"

    def test_no_target_block_creates_one(self, im):
        """Flat row_spec creates target.semantic_locator when target is absent."""
        data = {"action": "click", "row_spec": "first"}
        result = im.normalize_flat_to_nested(data)
        assert "target" in result
        assert result["target"]["semantic_locator"]["row_spec"] == "first"


# ─── normalize_positional_descriptor: label → row_spec rewrite ────────────────


class TestNormalizePositionalDescriptor:
    """Layer 2: rewrite positional-phrase labels into structured fields."""

    def test_first_row_rewritten_to_row_spec(self, im):
        """'first row' label → row_spec='first', label=None, target.type='row'."""
        data = {
            "action": "click",
            "target": {
                "type": None,
                "semantic_locator": {"label": "first row"},
            },
        }
        result = im.normalize_positional_descriptor(data)
        sem = result["target"]["semantic_locator"]
        assert sem["row_spec"] == "first"
        assert sem["label"] is None
        assert result["target"]["type"] == "row"

    def test_last_row_rewritten(self, im):
        """'last row' → row_spec='last'."""
        data = {
            "action": "click",
            "target": {
                "semantic_locator": {"label": "last row"},
            },
        }
        result = im.normalize_positional_descriptor(data)
        assert result["target"]["semantic_locator"]["row_spec"] == "last"
        assert result["target"]["semantic_locator"]["label"] is None
        assert result["target"]["type"] == "row"

    def test_second_row_rewritten(self, im):
        """'second row' → row_spec='second'."""
        data = {
            "action": "click",
            "target": {"semantic_locator": {"label": "second row"}},
        }
        result = im.normalize_positional_descriptor(data)
        assert result["target"]["semantic_locator"]["row_spec"] == "second"

    @pytest.mark.parametrize("ordinal,expected", [
        ("first", "first"), ("second", "second"), ("third", "third"),
        ("fourth", "fourth"), ("fifth", "fifth"), ("last", "last"),
        ("1st", "first"), ("2nd", "second"), ("3rd", "third"),
        ("4th", "fourth"), ("5th", "fifth"),
    ])
    def test_all_ordinal_row_values(self, im, ordinal, expected):
        """All schema-allowed ordinal words rewrite correctly."""
        data = {
            "action": "click",
            "target": {"semantic_locator": {"label": f"{ordinal} row"}},
        }
        result = im.normalize_positional_descriptor(data)
        assert result["target"]["semantic_locator"]["row_spec"] == expected

    def test_numeric_row_rewritten_to_N(self, im):
        """'6 row' → row_spec='N' (schema catch-all for numeric positions)."""
        data = {
            "action": "click",
            "target": {"semantic_locator": {"label": "6 row"}},
        }
        result = im.normalize_positional_descriptor(data)
        assert result["target"]["semantic_locator"]["row_spec"] == "N"

    def test_last_column_rewritten(self, im):
        """'last column' → column_spec='last', target.type='column'."""
        data = {
            "action": "click",
            "target": {"semantic_locator": {"label": "last column"}},
        }
        result = im.normalize_positional_descriptor(data)
        sem = result["target"]["semantic_locator"]
        assert sem["column_spec"] == "last"
        assert sem["label"] is None
        assert result["target"]["type"] == "column"

    def test_second_tab_rewritten(self, im):
        """'second tab' → row_spec='second' (tabs reuse row_spec), type='tab'."""
        data = {
            "action": "click",
            "target": {"semantic_locator": {"label": "second tab"}},
        }
        result = im.normalize_positional_descriptor(data)
        assert result["target"]["semantic_locator"]["row_spec"] == "second"
        assert result["target"]["type"] == "tab"

    def test_3rd_item_rewritten_to_menu_item(self, im):
        """'3rd item' → row_spec='third', type='menu_item'."""
        data = {
            "action": "click",
            "target": {"semantic_locator": {"label": "3rd item"}},
        }
        result = im.normalize_positional_descriptor(data)
        assert result["target"]["semantic_locator"]["row_spec"] == "third"
        assert result["target"]["type"] == "menu_item"

    def test_case_insensitive_label(self, im):
        """'First Row' (capitalized) rewrites correctly (regex is IGNORECASE)."""
        data = {
            "action": "click",
            "target": {"semantic_locator": {"label": "First Row"}},
        }
        result = im.normalize_positional_descriptor(data)
        assert result["target"]["semantic_locator"]["row_spec"] == "first"

    def test_non_positional_label_untouched(self, im):
        """A normal label like 'Save' is not rewritten."""
        data = {
            "action": "click",
            "target": {"semantic_locator": {"label": "Save"}},
        }
        result = im.normalize_positional_descriptor(data)
        assert result["target"]["semantic_locator"]["label"] == "Save"
        assert "row_spec" not in result["target"]["semantic_locator"]

    def test_label_with_extra_text_not_rewritten(self, im):
        """'first row in the table' (extra text) is NOT a positional descriptor.

        The regex anchors at start (^) and end ($), so only exact 'first row'
        matches. This prevents false positives on labels that happen to start
        with a positional word.
        """
        data = {
            "action": "click",
            "target": {"semantic_locator": {"label": "first row in the table"}},
        }
        result = im.normalize_positional_descriptor(data)
        assert result["target"]["semantic_locator"]["label"] == "first row in the table"
        assert "row_spec" not in result["target"]["semantic_locator"]

    def test_empty_label_untouched(self, im):
        """Empty or None label is not rewritten."""
        data = {
            "action": "click",
            "target": {"semantic_locator": {"label": None}},
        }
        result = im.normalize_positional_descriptor(data)
        assert result["target"]["semantic_locator"]["label"] is None

    def test_no_semantic_locator_untouched(self, im):
        """IntentHint without semantic_locator is returned unchanged."""
        data = {"action": "click", "target": {"type": "button"}}
        result = im.normalize_positional_descriptor(data)
        assert result == data

    def test_no_target_untouched(self, im):
        """IntentHint without target is returned unchanged."""
        data = {"action": "click"}
        result = im.normalize_positional_descriptor(data)
        assert result == data

    def test_not_dict_returned_as_is(self, im):
        """Non-dict input is returned unchanged."""
        assert im.normalize_positional_descriptor("not a dict") == "not a dict"
        assert im.normalize_positional_descriptor(None) is None

    # ── Idempotency ──

    def test_idempotent_already_structured_row_spec(self, im):
        """When row_spec is already set, label is NOT cleared (idempotent).

        This is the critical idempotency guarantee: harness-generated intent_hint
        with row_spec="first" + label=None must not be double-processed.
        """
        data = {
            "action": "click",
            "target": {
                "type": "row",
                "semantic_locator": {"row_spec": "first", "label": None},
            },
        }
        result = im.normalize_positional_descriptor(data)
        # row_spec unchanged, no error
        assert result["target"]["semantic_locator"]["row_spec"] == "first"
        assert result["target"]["semantic_locator"]["label"] is None

    def test_idempotent_already_structured_column_spec(self, im):
        """When column_spec is already set, label is NOT cleared (idempotent)."""
        data = {
            "action": "click",
            "target": {
                "type": "column",
                "semantic_locator": {"column_spec": "last", "label": None},
            },
        }
        result = im.normalize_positional_descriptor(data)
        assert result["target"]["semantic_locator"]["column_spec"] == "last"

    def test_double_apply_is_safe(self, im):
        """Applying normalize_positional_descriptor twice yields the same result."""
        data = {
            "action": "click",
            "target": {"semantic_locator": {"label": "first row"}},
        }
        once = im.normalize_positional_descriptor(data)
        twice = im.normalize_positional_descriptor(once)
        assert twice == once

    def test_existing_target_type_preserved(self, im):
        """When target.type is already set, it is NOT overwritten."""
        data = {
            "action": "verify",
            "target": {
                "type": "cell",
                "semantic_locator": {"label": "first row"},
            },
        }
        result = im.normalize_positional_descriptor(data)
        # row_spec extracted, but type='cell' preserved (nested wins)
        assert result["target"]["semantic_locator"]["row_spec"] == "first"
        assert result["target"]["semantic_locator"]["label"] is None
        assert result["target"]["type"] == "cell"

    def test_input_not_mutated(self, im):
        """normalize_positional_descriptor is a PURE function — input unchanged."""
        data = {
            "action": "click",
            "target": {"semantic_locator": {"label": "first row"}},
        }
        original = json.loads(json.dumps(data))
        im.normalize_positional_descriptor(data)
        assert data == original


# ─── validate_intent_hint: integration (flat + positional + schema) ─────────


class TestValidateIntentHintPositionalIntegration:
    """Layer 1+2 integration: validate_intent_hint runs both normalizers."""

    def test_flat_row_spec_validates(self, im):
        """Flat row_spec + target_type validates through full pipeline."""
        v = im.validate_intent_hint({
            "action": "click",
            "target_type": "row",
            "row_spec": "first",
        })
        assert v.action == "click"
        assert v.target.type == "row"
        assert v.target.semantic_locator.row_spec == "first"

    def test_label_first_row_validates_to_row_spec(self, im):
        """label='first row' rewrites to row_spec='first' during validation."""
        v = im.validate_intent_hint({
            "action": "click",
            "target": {
                "semantic_locator": {"label": "first row"},
            },
        })
        assert v.target.type == "row"
        assert v.target.semantic_locator.row_spec == "first"
        assert v.target.semantic_locator.label is None

    def test_label_last_column_validates(self, im):
        """label='last column' rewrites to column_spec='last'."""
        v = im.validate_intent_hint({
            "action": "click",
            "target": {"semantic_locator": {"label": "last column"}},
        })
        assert v.target.type == "column"
        assert v.target.semantic_locator.column_spec == "last"
        assert v.target.semantic_locator.label is None

    def test_invalid_row_spec_value_rejected(self, im):
        """Invalid row_spec value 'firt' (typo) is rejected by Pydantic Literal."""
        with pytest.raises(im.SchemaError):
            im.validate_intent_hint({
                "action": "click",
                "target": {
                    "type": "row",
                    "semantic_locator": {"row_spec": "firt"},
                },
            })

    def test_invalid_column_spec_value_rejected(self, im):
        """Invalid column_spec value 'middle' is rejected (only first/last/N)."""
        with pytest.raises(im.SchemaError):
            im.validate_intent_hint({
                "action": "click",
                "target": {
                    "type": "column",
                    "semantic_locator": {"column_spec": "middle"},
                },
            })

    def test_numeric_row_label_rewrites_to_N(self, im):
        """label='6 row' → row_spec='N' (schema catch-all)."""
        v = im.validate_intent_hint({
            "action": "click",
            "target": {"semantic_locator": {"label": "6 row"}},
        })
        assert v.target.semantic_locator.row_spec == "N"
        assert v.target.type == "row"
