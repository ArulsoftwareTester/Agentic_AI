"""IntentHint contract single-source sync test.

Spec: repair-cases-only-pipeline-drop-gates — "IntentHint 字段契约单一来源".

The MCP ``intent_hint.schema.json`` is the ONLY declared source for hint-level
IntentHint fields. The Python validator's ``_SERIALIZED_FIELDS`` (mirroring the
C# ``GetIntentHintJson`` output keys) is a derived mirror. This test asserts
the schema ⊆ mirror invariant so the two sides can never drift independently:
when a field is added to the schema's SemanticLocator and it is NOT picked up
by the C# parser/serializer + Python ``_SERIALIZED_FIELDS``, this test fails
at coding time (instead of producing 1000+ D-class run-time warnings like the
text/title/menu_path loss in the 2026-09-21 flow_tms run, Evidence #1).
"""
from __future__ import annotations

import json
from pathlib import Path

from semantic_harness._65_dryrun.whole_case_validator import _SERIALIZED_FIELDS

# Schema location: CMP repo root / src / mcp_server / intent_hint.schema.json.
_SCHEMA_PATH = (
    Path(__file__).resolve().parents[2]
    / "src" / "mcp_server" / "intent_hint.schema.json"
)

# Documented schema→serializer key equivalences. These are NOT drift: the
# schema declares the nested semantic_locator field, while the flat C#
# serializer emits the canonical counterpart key instead.
#   url -> resolved_url: the flat round-trip carries the resolver-injected
#   canonical URL; a flat "url" key is not part of the serializer contract.
_SCHEMA_FIELD_ALIASES = {
    "url": "resolved_url",
}


def _hint_level_schema_fields() -> set:
    """Extract hint-level fields from intent_hint.schema.json.

    Hint-level = the SemanticLocator $defs properties (context / label /
    text / menu_path / title / ...), i.e. the fields the standardizer writes
    and MCP normalize_flat_to_nested consumes.
    """
    schema = json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))
    # NOTE: in this schema the $defs block is nested under
    # properties.target (not at the document root).
    defs = (
        schema.get("$defs")
        or schema.get("properties", {}).get("target", {}).get("$defs")
        or {}
    )
    locator = defs["SemanticLocator"]
    return set(locator["properties"].keys())


class TestIntentHintContractSync:
    """Schema declared fields must stay a subset of the serializer mirror."""

    def test_schema_file_exists(self):
        assert _SCHEMA_PATH.is_file(), (
            f"intent_hint.schema.json not found at {_SCHEMA_PATH}"
        )

    def test_schema_hint_fields_subset_of_serialized_fields(self):
        """Every hint-level field declared in intent_hint.schema.json must be
        present in _SERIALIZED_FIELDS (directly or via a documented alias) —
        otherwise the C# GetIntentHintJson round-trip silently drops it."""
        schema_fields = _hint_level_schema_fields()
        assert schema_fields, "SemanticLocator properties must not be empty"

        serialized = set(_SERIALIZED_FIELDS)
        missing = sorted(
            field for field in schema_fields
            if field not in serialized
            and _SCHEMA_FIELD_ALIASES.get(field) not in serialized
        )
        assert missing == [], (
            f"intent_hint.schema.json declares hint-level fields missing from "
            f"_SERIALIZED_FIELDS: {missing}. Sync the C# IntentHint POCO/"
            f"IntentHintParser/GetIntentHintJson AND _SERIALIZED_FIELDS "
            f"(or add a documented alias in _SCHEMA_FIELD_ALIASES)."
        )

    def test_schema_drift_trio_is_covered(self):
        """Evidence #1 regression pin: the exact trio that leaked in the
        2026-09-21 flow_tms run (text 462 / title 427 / menu_path 412 D
        warnings) must stay covered by the serializer mirror."""
        schema_fields = _hint_level_schema_fields()
        for field in ("text", "title", "menu_path"):
            assert field in schema_fields, (
                f"'{field}' disappeared from intent_hint.schema.json — update "
                f"this pin if the schema intentionally dropped it"
            )
            assert field in set(_SERIALIZED_FIELDS), (
                f"'{field}' is schema-declared but not in _SERIALIZED_FIELDS"
            )
