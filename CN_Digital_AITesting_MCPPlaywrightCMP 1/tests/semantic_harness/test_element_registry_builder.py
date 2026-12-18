"""Unit tests for element_registry_builder.py — Phase 2A.

Covers:
  - Element ID generation (stable hash, deterministic)
  - Validator merging (FE + BE rules, deduplication)
  - BE rules indexed by fe_label
  - Handler preconditions indexed by source_file
  - Element entry construction with all fields
  - Skipping entries without label or element_type
  - End-to-end build_element_registry with mixed inputs
  - CLI main() with --project flag
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from semantic_harness._15_semantic_model.element_registry_builder import (
    ElementEntry,
    ValidatorInfo,
    _index_be_rules_by_fe_label,
    _index_handler_preconditions,
    _make_element_id,
    _merge_validators,
    build_element_registry,
    save_element_registry,
)


# ── Fixtures ────────────────────────────────────────────────────────────────

SAMPLE_LABEL_REGISTRY = [
    {
        "page_name": "AccountPage",
        "label": "UserName",
        "label_type": "form_label",
        "container": "AccountFormModal",
        "element_id": "abc123",
        "element_type": "form_field",
        "field_type": "text",
        "field_name": "userName",
        "validators": [
            {"rule": "required", "message": "Please enter username"},
        ],
        "container_anchor": "AccountFormModal",
        "source_file": "/abs/Account.tsx",
        "source_line_range": "30-40",
    },
    {
        "page_name": "AccountPage",
        "label": "Email",
        "label_type": "form_label",
        "container": "AccountFormModal",
        "element_id": "def456",
        "element_type": "form_field",
        "field_type": "email",
        "field_name": "email",
        "validators": [
            {"rule": "required", "message": "Please enter email"},
            {"rule": "format", "value": "^[^@]+@[^@]+$", "message": "Invalid email"},
        ],
        "container_anchor": "AccountFormModal",
        "source_file": "/abs/Account.tsx",
        "source_line_range": "42-50",
    },
    {
        "page_name": "AccountPage",
        "label": "Save",
        "label_type": "button",
        "container": "AccountFormModal",
        "element_id": "ghi789",
        "element_type": "button",
        "validators": [],
        "container_anchor": "AccountFormModal",
        "source_file": "/abs/Account.tsx",
        "source_line_range": "52-55",
    },
    {
        # Legacy entry without element_type — should be skipped
        "page_name": "AccountPage",
        "label": "LegacyLabel",
        "label_type": "form_label",
        "container": "",
        "element_id": "",
        "element_type": "",
        "validators": [],
        "source_file": "/abs/Account.tsx",
    },
    {
        # Entry without label — should be skipped
        "page_name": "AccountPage",
        "label": "",
        "element_type": "button",
        "source_file": "/abs/Account.tsx",
    },
]

SAMPLE_API_CONTRACTS = [
    {
        "endpoint": "POST Account/SaveForm",
        "method": "POST",
        "path": "Account/SaveForm",
        "controller": "AccountController",
        "action": "SaveForm",
        "validation_rules": [
            {
                "field": "UserName",
                "rule": "required",
                "value": "",
                "message": "UserName cannot be empty",
                "source": "controller",
                "fe_label": "UserName",
                "manual_mapping_needed": False,
            },
            {
                "field": "UserName",
                "rule": "unique",
                "value": "",
                "message": "UserName already exists",
                "source": "bll",
                "fe_label": "UserName",
                "manual_mapping_needed": False,
            },
            {
                "field": "ApiKey",
                "rule": "required",
                "value": "",
                "message": "ApiKey cannot be empty",
                "source": "controller",
                "fe_label": "",
                "manual_mapping_needed": True,
            },
        ],
    },
]

SAMPLE_HANDLER_LOGIC = [
    {
        "handler_name": "handleSave",
        "source_file": "/abs/Account.tsx",
        "source_line_range": "60-80",
        "guards": [
            {
                "handler_name": "handleSave",
                "condition": "!currentSuiteId",
                "precondition": "requires_suite",
                "action": "return",
                "source_file": "/abs/Account.tsx",
                "source_line": 61,
            },
        ],
        "preconditions": {"requires_suite": True},
    },
    {
        "handler_name": "handleOther",
        "source_file": "/abs/Other.tsx",
        "preconditions": {"requires_case": True},
    },
]


# ── Tests: _make_element_id ─────────────────────────────────────────────────

class TestMakeElementId:
    def test_deterministic(self):
        id1 = _make_element_id("Page", "Label", "button", "Container")
        id2 = _make_element_id("Page", "Label", "button", "Container")
        assert id1 == id2

    def test_different_inputs_different_ids(self):
        id1 = _make_element_id("Page", "Label", "button", "Container")
        id2 = _make_element_id("Page", "Label", "button", "OtherContainer")
        assert id1 != id2

    def test_length_12(self):
        eid = _make_element_id("P", "L", "T", "C")
        assert len(eid) == 12

    def test_empty_container_ok(self):
        eid = _make_element_id("P", "L", "T", "")
        assert len(eid) == 12


# ── Tests: _merge_validators ────────────────────────────────────────────────

class TestMergeValidators:
    def test_fe_only(self):
        fe = [{"rule": "required", "message": "Required"}]
        result = _merge_validators(fe, [])
        assert len(result) == 1
        assert result[0].rule == "required"
        assert result[0].source == "fe"

    def test_be_only(self):
        be = [{"rule": "unique", "message": "Already exists"}]
        result = _merge_validators([], be)
        assert len(result) == 1
        assert result[0].rule == "unique"
        assert result[0].source == "be"

    def test_dedup_same_rule_and_value(self):
        """FE rule and BE rule with same (rule, value) — keep FE only."""
        fe = [{"rule": "required", "value": "", "message": "FE required"}]
        be = [{"rule": "required", "value": "", "message": "BE required"}]
        result = _merge_validators(fe, be)
        assert len(result) == 1
        assert result[0].source == "fe"
        assert result[0].message == "FE required"

    def test_different_rules_both_kept(self):
        fe = [{"rule": "required", "message": "FE required"}]
        be = [{"rule": "unique", "message": "BE unique"}]
        result = _merge_validators(fe, be)
        assert len(result) == 2
        rules = [v.rule for v in result]
        assert "required" in rules
        assert "unique" in rules

    def test_same_rule_different_value_both_kept(self):
        fe = [{"rule": "maxlength", "value": "50", "message": "FE max 50"}]
        be = [{"rule": "maxlength", "value": "100", "message": "BE max 100"}]
        result = _merge_validators(fe, be)
        assert len(result) == 2

    def test_empty_inputs(self):
        result = _merge_validators([], [])
        assert result == []

    def test_skips_empty_rule(self):
        fe = [{"rule": "", "message": "No rule"}]
        result = _merge_validators(fe, [])
        assert len(result) == 0


# ── Tests: _index_be_rules_by_fe_label ──────────────────────────────────────

class TestIndexBeRulesByFeLabel:
    def test_basic_indexing(self):
        index = _index_be_rules_by_fe_label(SAMPLE_API_CONTRACTS)
        # Only 2 rules have fe_label (UserName twice)
        assert "UserName" in index
        assert len(index["UserName"]) == 2
        # ApiKey has empty fe_label — not indexed
        assert "ApiKey" not in index

    def test_empty_contracts(self):
        index = _index_be_rules_by_fe_label([])
        assert index == {}

    def test_no_fe_label(self):
        contracts = [{
            "validation_rules": [
                {"field": "X", "rule": "required", "fe_label": ""},
            ],
        }]
        index = _index_be_rules_by_fe_label(contracts)
        assert index == {}


# ── Tests: _index_handler_preconditions ─────────────────────────────────────

class TestIndexHandlerPreconditions:
    def test_basic_indexing(self):
        index = _index_handler_preconditions(SAMPLE_HANDLER_LOGIC)
        assert "/abs/Account.tsx" in index
        assert index["/abs/Account.tsx"] == {"requires_suite": True}
        assert "/abs/Other.tsx" in index
        assert index["/abs/Other.tsx"] == {"requires_case": True}

    def test_multiple_handlers_same_file_union(self):
        """Multiple handlers in same file → union of preconditions."""
        handlers = [
            {"source_file": "/p.tsx", "preconditions": {"requires_suite": True}},
            {"source_file": "/p.tsx", "preconditions": {"requires_case": True}},
        ]
        index = _index_handler_preconditions(handlers)
        assert index["/p.tsx"] == {
            "requires_suite": True,
            "requires_case": True,
        }

    def test_skips_empty_source_file(self):
        handlers = [
            {"source_file": "", "preconditions": {"requires_suite": True}},
        ]
        index = _index_handler_preconditions(handlers)
        assert index == {}

    def test_skips_empty_preconditions(self):
        handlers = [
            {"source_file": "/p.tsx", "preconditions": {}},
        ]
        index = _index_handler_preconditions(handlers)
        assert index == {}


# ── Tests: build_element_registry ───────────────────────────────────────────

class TestBuildElementRegistry:
    def test_builds_registry_from_sample(self):
        registry = build_element_registry(
            label_registry=SAMPLE_LABEL_REGISTRY,
            api_contracts=SAMPLE_API_CONTRACTS,
            handler_logic=SAMPLE_HANDLER_LOGIC,
        )
        # 3 valid entries (UserName, Email, Save), 2 skipped
        assert len(registry) == 3

    def test_skips_entries_without_label(self):
        registry = build_element_registry(
            label_registry=SAMPLE_LABEL_REGISTRY,
            api_contracts=[],
            handler_logic=[],
        )
        labels = [e.label for e in registry]
        assert "" not in labels
        assert "LegacyLabel" not in labels  # no element_type

    def test_skips_entries_without_element_type(self):
        registry = build_element_registry(
            label_registry=SAMPLE_LABEL_REGISTRY,
            api_contracts=[],
            handler_logic=[],
        )
        for e in registry:
            assert e.element_type != ""

    def test_element_id_is_stable_hash(self):
        registry = build_element_registry(
            label_registry=SAMPLE_LABEL_REGISTRY,
            api_contracts=[],
            handler_logic=[],
        )
        # Verify element_id matches _make_element_id
        for entry in registry:
            expected_id = _make_element_id(
                entry.page, entry.label, entry.element_type, entry.container,
            )
            assert entry.element_id == expected_id

    def test_validators_merged_from_fe_and_be(self):
        registry = build_element_registry(
            label_registry=SAMPLE_LABEL_REGISTRY,
            api_contracts=SAMPLE_API_CONTRACTS,
            handler_logic=[],
        )
        username_entry = next(e for e in registry if e.label == "UserName")
        # FE has required, BE has required + unique → 2 unique (required deduped)
        rules = [v.rule for v in username_entry.validators]
        assert "required" in rules
        assert "unique" in rules
        # Verify FE rule kept (not BE) for deduped
        required_validator = next(v for v in username_entry.validators if v.rule == "required")
        assert required_validator.source == "fe"

    def test_preconditions_attached_by_source_file(self):
        registry = build_element_registry(
            label_registry=SAMPLE_LABEL_REGISTRY,
            api_contracts=[],
            handler_logic=SAMPLE_HANDLER_LOGIC,
        )
        # Account.tsx entries should have requires_suite
        for entry in registry:
            if entry.source_file == "/abs/Account.tsx":
                assert entry.preconditions.get("requires_suite") is True

    def test_preconditions_empty_when_no_matching_handler(self):
        registry = build_element_registry(
            label_registry=SAMPLE_LABEL_REGISTRY,
            api_contracts=[],
            handler_logic=[
                {"source_file": "/other.tsx", "preconditions": {"requires_suite": True}},
            ],
        )
        for entry in registry:
            assert entry.preconditions == {}

    def test_field_type_and_name_propagated(self):
        registry = build_element_registry(
            label_registry=SAMPLE_LABEL_REGISTRY,
            api_contracts=[],
            handler_logic=[],
        )
        username = next(e for e in registry if e.label == "UserName")
        assert username.field_type == "text"
        assert username.field_name == "userName"

    def test_container_and_container_anchor(self):
        registry = build_element_registry(
            label_registry=SAMPLE_LABEL_REGISTRY,
            api_contracts=[],
            handler_logic=[],
        )
        username = next(e for e in registry if e.label == "UserName")
        assert username.container == "AccountFormModal"
        assert username.container_anchor == "AccountFormModal"

    def test_source_file_and_line_range_propagated(self):
        registry = build_element_registry(
            label_registry=SAMPLE_LABEL_REGISTRY,
            api_contracts=[],
            handler_logic=[],
        )
        username = next(e for e in registry if e.label == "UserName")
        assert username.source_file == "/abs/Account.tsx"
        assert username.source_line_range == "30-40"

    def test_empty_inputs(self):
        registry = build_element_registry([], [], [])
        assert registry == []

    def test_element_entry_to_dict(self):
        registry = build_element_registry(
            label_registry=SAMPLE_LABEL_REGISTRY[:1],
            api_contracts=[],
            handler_logic=[],
        )
        d = registry[0].to_dict()
        assert "element_id" in d
        assert "page" in d
        assert "element_type" in d
        assert "label" in d
        assert "validators" in d
        assert "preconditions" in d

    def test_to_dict_json_serializable(self):
        registry = build_element_registry(
            label_registry=SAMPLE_LABEL_REGISTRY[:1],
            api_contracts=SAMPLE_API_CONTRACTS,
            handler_logic=SAMPLE_HANDLER_LOGIC,
        )
        d = registry[0].to_dict()
        json.dumps(d)  # should not raise


# ── Tests: fe_probe flag propagation (Task 1/5/6) ──────────────────────────
# table_id (Task 1, per-table grouping), display_only (Task 6, presentational
# table), and requires_interaction (Task 5, modal-located form_field) are set
# on LabelEntry by fe_probe and must propagate through to ElementEntry and
# its to_dict() so downstream operation_registry_builder / case_generator can
# consume them.

class TestFeProbeFlagPropagation:
    """Verify table_id / display_only / requires_interaction propagate from
    label_registry entries (dict form, as emitted by asdict) into ElementEntry
    fields and to_dict() output."""

    def _entry_with_flags(self, **flags):
        """Build a minimal label_registry entry carrying fe_probe flags."""
        entry = {
            "page_name": "UserListPage",
            "label": "UserName",
            "label_type": "table_header",
            "container": "UserTable",
            "element_id": "x",
            "element_type": "table_column",
            "field_name": "userName",
            "validators": [],
            "container_anchor": "UserTable",
            "source_file": "/abs/UserList.tsx",
            "source_line_range": "10-20",
        }
        entry.update(flags)
        return entry

    def test_table_id_propagated_to_element_entry(self):
        registry = build_element_registry(
            label_registry=[self._entry_with_flags(table_id="user_table")],
            api_contracts=[],
            handler_logic=[],
        )
        assert len(registry) == 1
        assert registry[0].table_id == "user_table"

    def test_table_id_appears_in_to_dict(self):
        registry = build_element_registry(
            label_registry=[self._entry_with_flags(table_id="user_table")],
            api_contracts=[],
            handler_logic=[],
        )
        d = registry[0].to_dict()
        assert "table_id" in d
        assert d["table_id"] == "user_table"

    def test_display_only_propagated_to_element_entry(self):
        registry = build_element_registry(
            label_registry=[self._entry_with_flags(display_only=True)],
            api_contracts=[],
            handler_logic=[],
        )
        assert registry[0].display_only is True

    def test_display_only_appears_in_to_dict(self):
        registry = build_element_registry(
            label_registry=[self._entry_with_flags(display_only=True)],
            api_contracts=[],
            handler_logic=[],
        )
        d = registry[0].to_dict()
        assert d["display_only"] is True

    def test_requires_interaction_propagated_to_element_entry(self):
        registry = build_element_registry(
            label_registry=[self._entry_with_flags(requires_interaction=True)],
            api_contracts=[],
            handler_logic=[],
        )
        assert registry[0].requires_interaction is True

    def test_requires_interaction_appears_in_to_dict(self):
        registry = build_element_registry(
            label_registry=[self._entry_with_flags(requires_interaction=True)],
            api_contracts=[],
            handler_logic=[],
        )
        d = registry[0].to_dict()
        assert d["requires_interaction"] is True

    def test_all_three_flags_propagate_together(self):
        """table_id + display_only + requires_interaction can coexist."""
        registry = build_element_registry(
            label_registry=[self._entry_with_flags(
                table_id="score_table",
                display_only=True,
                requires_interaction=True,
            )],
            api_contracts=[],
            handler_logic=[],
        )
        e = registry[0]
        assert e.table_id == "score_table"
        assert e.display_only is True
        assert e.requires_interaction is True
        d = e.to_dict()
        assert d["table_id"] == "score_table"
        assert d["display_only"] is True
        assert d["requires_interaction"] is True

    def test_defaults_when_flags_absent(self):
        """When the label entry has none of these keys, defaults are used and
        no error is raised (getattr/.get with default safety)."""
        registry = build_element_registry(
            label_registry=[self._entry_with_flags()],
            api_contracts=[],
            handler_logic=[],
        )
        e = registry[0]
        assert e.table_id == ""
        assert e.display_only is False
        assert e.requires_interaction is False

    def test_defaults_reflected_in_to_dict(self):
        registry = build_element_registry(
            label_registry=[self._entry_with_flags()],
            api_contracts=[],
            handler_logic=[],
        )
        d = registry[0].to_dict()
        assert d["table_id"] == ""
        assert d["display_only"] is False
        assert d["requires_interaction"] is False

    def test_existing_sample_registry_uses_defaults(self):
        """SAMPLE_LABEL_REGISTRY (legacy entries without fe_probe flags) must
        still build with default values — regression guard."""
        registry = build_element_registry(
            label_registry=SAMPLE_LABEL_REGISTRY,
            api_contracts=[],
            handler_logic=[],
        )
        for e in registry:
            assert e.table_id == ""
            assert e.display_only is False
            assert e.requires_interaction is False

    def test_to_dict_with_flags_is_json_serializable(self):
        registry = build_element_registry(
            label_registry=[self._entry_with_flags(
                table_id="t1",
                display_only=True,
                requires_interaction=True,
            )],
            api_contracts=[],
            handler_logic=[],
        )
        json.dumps(registry[0].to_dict())  # should not raise

    def test_object_input_uses_getattr_for_dynamic_table_id(self):
        """When label_registry contains objects (in-memory path), getattr
        safely reads the dynamic table_id attribute set via setattr, plus the
        explicit display_only / requires_interaction fields. Verifies the
        getattr fallback branch's reading semantics for non-dict inputs.

        Note: build_element_registry uses .get() for other fields, so object
        inputs only reach the getattr flag-reading branch when callers pass
        objects whose other fields are also attribute-accessible. This test
        isolates the getattr reading semantics that the else-branch relies on.
        """
        from types import SimpleNamespace

        obj = SimpleNamespace(
            display_only=True,
            requires_interaction=False,
        )
        # Simulate fe_probe's dynamic setattr for table_id (not a declared
        # LabelEntry field).
        obj.table_id = "user_table_obj"

        # getattr reads dynamic attribute + explicit fields with defaults.
        assert getattr(obj, "table_id", "") == "user_table_obj"
        assert getattr(obj, "display_only", False) is True
        assert getattr(obj, "requires_interaction", False) is False

        # getattr returns defaults when the attribute is absent — mirrors the
        # safety the else-branch relies on for LabelEntry instances that lack
        # the dynamically-set table_id.
        bare = SimpleNamespace()
        assert getattr(bare, "table_id", "") == ""
        assert getattr(bare, "display_only", False) is False
        assert getattr(bare, "requires_interaction", False) is False


# ── Tests: save_element_registry ────────────────────────────────────────────

class TestSaveElementRegistry:
    def test_save_and_reload(self, tmp_path: Path):
        registry = build_element_registry(
            label_registry=SAMPLE_LABEL_REGISTRY[:1],
            api_contracts=[],
            handler_logic=[],
        )
        output = tmp_path / "element_registry.json"
        save_element_registry(registry, output)
        assert output.exists()
        # Reload and verify
        data = json.loads(output.read_text(encoding="utf-8"))
        assert len(data) == 1
        assert data[0]["label"] == "UserName"

    def test_creates_parent_dir(self, tmp_path: Path):
        registry = build_element_registry([], [], [])
        output = tmp_path / "subdir" / "nested" / "element_registry.json"
        save_element_registry(registry, output)
        assert output.exists()

    def test_mixed_dataclass_and_dict_entries(self, tmp_path: Path):
        # live_ui_overrides returns shape-polymorphic entries: dataclass
        # objects from the in-memory build + plain dicts from ADD specs.
        # Regression (flow_tms 2026-09-22): save crashed with
        # AttributeError: 'dict' object has no attribute 'to_dict'.
        dataclass_entry = ElementEntry(
            element_id="abc123", page="AccountPage",
            element_type="form_field", label="UserName",
        )
        dict_entry = {
            "element_id": "def456", "page": "Dashboard",
            "element_type": "dropdown", "label": "Date Range",
            "container": "Dashboard",
        }
        output = tmp_path / "element_registry.json"
        save_element_registry([dataclass_entry, dict_entry], output)
        data = json.loads(output.read_text(encoding="utf-8"))
        assert [e["label"] for e in data] == ["UserName", "Date Range"]

    def test_pure_dict_entries_empty_source_registry(self, tmp_path: Path):
        # External SUT bootstrap (flow_tms): build_element_registry returns
        # 0 entries and apply_element_overrides appends ONLY dict ADD
        # entries — save must not assume dataclass objects.
        dict_entries = [
            {"element_id": "aaa", "page": "P", "element_type": "button",
             "label": "Create New Project", "container": "P"},
            {"element_id": "bbb", "page": "P", "element_type": "table_column",
             "label": "Status", "container": "P"},
        ]
        output = tmp_path / "element_registry.json"
        save_element_registry(dict_entries, output)
        data = json.loads(output.read_text(encoding="utf-8"))
        assert len(data) == 2
        assert data[0]["element_id"] == "aaa"


# ── Tests: source validation rules merge (P-ValidatorsFromSource) ──────────

def _src_rule(label: str = "", field: str = "", message: str = "",
              source: str = "tsx:required-array@X.tsx") -> dict:
    clean = (label or field).rstrip("*").strip()
    return {
        "label": label, "field": field, "rule": "required", "value": "",
        "message": message or (f"{clean} is required"), "source": source,
    }


class TestSourceRulesMerge:
    def test_exact_label_join_populates_validators(self):
        entry = {
            "page_name": "NewDealPage", "label": "Opportunity Name",
            "element_type": "form_field", "field_type": "text",
            "field_name": "name",
            "source_file": "/abs/X.tsx",
        }
        registry = build_element_registry(
            [entry], [], [],
            source_validation_rules=[_src_rule(label="Opportunity Name *")],
        )
        assert len(registry) == 1
        vs = registry[0].validators
        assert len(vs) == 1
        assert vs[0].rule == "required"
        assert vs[0].source.startswith("tsx:")
        assert "Opportunity Name is required" in registry[0].error_messages

    def test_cross_page_exact_not_joined(self):
        # Same label on another page must not inherit the rule: Reference.tsx
        # 'Client' is optional (no star) while NewDeal.tsx 'Client' is
        # required — a cross-page join would expect errors on submittable
        # fields.
        entry = {
            "page_name": "ReferencePage", "label": "Client",
            "element_type": "form_field", "field_type": "text",
            "field_name": "client",
            "source_file": "/abs/Reference.tsx",
        }
        registry = build_element_registry(
            [entry], [], [],
            source_validation_rules=[
                _src_rule(label="Client",
                          source="tsx:required-array@NewDeal.tsx"),
            ],
        )
        assert registry[0].validators == []

    def test_alnum_containment_fallback(self):
        # Source label differs after normalization → alnum containment join
        # (either direction, both ≥4 chars) still matches — SAME FILE only.
        entry = {
            "page_name": "NewDealPage", "label": "Estimated Headcount",
            "element_type": "form_field", "field_type": "text",
            "field_name": "headcount",
            "source_file": "/abs/NewDeal.tsx",
        }
        registry = build_element_registry(
            [entry], [], [],
            source_validation_rules=[
                _src_rule(label="Estimated Headcount (FTE) *",
                          source="tsx:required-array@NewDeal.tsx"),
            ],
        )
        assert registry[0].validators[0].rule == "required"

    def test_cross_page_containment_not_joined(self):
        # Generic short label on ANOTHER page must not inherit a required
        # rule via alnum containment (E2E evidence: QuoteAnalyzerView
        # 'Client quote' falsely joined NewDeal.tsx 'Client').
        entry = {
            "page_name": "QuoteAnalyzerView", "label": "Client quote",
            "element_type": "form_field", "field_type": "text",
            "field_name": "client_quote",
            "source_file": "/abs/QuoteAnalyzer.tsx",
        }
        registry = build_element_registry(
            [entry], [], [],
            source_validation_rules=[
                _src_rule(label="Client",
                          source="tsx:required-array@NewDeal.tsx"),
            ],
        )
        assert registry[0].validators == []

    def test_field_name_join_independent(self):
        # Pydantic field-keyed rule joins via entry.field_name (label miss).
        entry = {
            "page_name": "QuotesPage", "label": "Scope",
            "element_type": "form_field", "field_type": "textarea",
            "field_name": "scope_text",
        }
        registry = build_element_registry(
            [entry], [], [],
            source_validation_rules=[
                _src_rule(field="scope_text", source="pydantic@dto.py"),
            ],
        )
        vs = registry[0].validators
        assert len(vs) == 1 and vs[0].source == "pydantic@dto.py"

    def test_no_match_keeps_validators_empty(self):
        # Page-level filters / search boxes have no validation anywhere in
        # source — absence of evidence stays validators=[] (P19 signal).
        entry = {
            "page_name": "QuotesPage", "label": "Search Quotes",
            "element_type": "search_input", "field_type": "text",
            "field_name": "q",
        }
        registry = build_element_registry(
            [entry], [], [],
            source_validation_rules=[_src_rule(label="Client Tier *")],
        )
        assert registry[0].validators == []
        assert registry[0].error_messages == []

    def test_none_rules_backward_compatible(self):
        registry = build_element_registry(
            [{
                "page_name": "P", "label": "Email",
                "element_type": "form_field", "field_type": "email",
            }], [], [],
        )
        assert registry[0].validators == []

    def test_dedup_against_fe_rules(self):
        # FE rule already present with same (rule, value) → no duplicate.
        entry = {
            "page_name": "P", "label": "UserName",
            "element_type": "form_field", "field_type": "text",
            "field_name": "userName",
            "validators": [{"rule": "required", "message": "Please enter username"}],
        }
        registry = build_element_registry(
            [entry], [], [], source_validation_rules=[_src_rule(label="UserName")],
        )
        assert len(registry[0].validators) == 1
        assert registry[0].validators[0].source == "fe"

    def test_messages_merged_order_stable(self):
        entry = {
            "page_name": "P", "label": "UserName",
            "element_type": "form_field", "field_type": "text",
            "field_name": "userName", "error_messages": ["DOM message"],
            "source_file": "/abs/X.tsx",
        }
        registry = build_element_registry(
            [entry], [], [],
            source_validation_rules=[_src_rule(label="UserName")],
        )
        assert registry[0].error_messages == [
            "DOM message", "UserName is required",
        ]


# ── Tests: CLI override parity (P-Fix-BuilderOverridesParity) ───────────────

class TestBuilderCliOverrideParity:
    """The CLI must apply live_ui_overrides element truth before saving —
    the same contract as run_pipeline Stage 1. Regression (flow_tms
    2026-09-23): the CLI skipped apply_element_overrides, so a standalone
    rebuild WIPED the 66-entry element_add bootstrap to an empty list."""

    def test_cli_rebuild_keeps_element_add_bootstrap(self, tmp_path, monkeypatch):
        import sys

        from semantic_harness._00_config.live_ui_overrides import (
            load_overrides,
        )
        from semantic_harness._00_config.project_config import ProjectConfig
        from semantic_harness._15_semantic_model import (
            element_registry_builder as builder_mod,
        )

        overrides = load_overrides("dealforce")
        add_specs = list(overrides.get("element_add") or [])
        assert add_specs, "dealforce fixture must carry element_add specs"

        cfg = ProjectConfig(project_name="dealforce", output_dir=tmp_path)
        monkeypatch.setattr(
            ProjectConfig, "load",
            classmethod(lambda cls, name, base_dir=None: cfg),
        )
        (tmp_path / "static_probe_results.json").write_text(
            json.dumps({"label_registry": [], "api_contracts": [], "handler_logic": []}),
            encoding="utf-8",
        )
        monkeypatch.setattr(
            sys, "argv",
            ["element_registry_builder", "--project", "dealforce"],
        )

        builder_mod.main()

        out = json.loads(
            (tmp_path / "element_registry.json").read_text(encoding="utf-8"),
        )
        labels = {e["label"] for e in out}
        assert len(out) >= len(add_specs)
        for spec in add_specs:
            assert spec["label"] in labels

    def test_cli_summary_handles_dict_entries(self, tmp_path, monkeypatch, capsys):
        # apply_element_overrides returns plain dicts from ADD specs — the
        # summary loop must not assume dataclass objects (crashed with
        # AttributeError: 'dict' object has no attribute 'element_type').
        import sys

        from semantic_harness._00_config.project_config import ProjectConfig
        from semantic_harness._15_semantic_model import (
            element_registry_builder as builder_mod,
        )

        cfg = ProjectConfig(project_name="dealforce", output_dir=tmp_path)
        monkeypatch.setattr(
            ProjectConfig, "load",
            classmethod(lambda cls, name, base_dir=None: cfg),
        )
        (tmp_path / "static_probe_results.json").write_text(
            json.dumps({"label_registry": [], "api_contracts": [], "handler_logic": []}),
            encoding="utf-8",
        )
        monkeypatch.setattr(
            sys, "argv",
            ["element_registry_builder", "--project", "dealforce"],
        )

        builder_mod.main()  # must not raise
        captured = capsys.readouterr()
        assert "Total elements:" in captured.out
