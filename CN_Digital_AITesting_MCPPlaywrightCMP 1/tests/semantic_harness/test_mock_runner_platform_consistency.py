"""Unit tests for mock_runner.py platform consistency checks — v1.3 / v1.4.

Covers the platform consistency enhancements added to ``run_case``:
  1. Field completeness (v1.3): ``intent_hint.dna_id`` references must resolve
     in the element DNA registry (otherwise the case will fail at runtime).
  2. DB transmission simulation (v1.3): critical fields (notably ``dna_id``)
     must survive a JSON serialize / deserialize round-trip (mimics
     case_importer → DB → backend retrieval).
  3. Execution path consistency (v1.3): steps with ``dna_id`` take the 5a
     path (DNA execution — considered passed in mock when the dna_id is
     valid); steps without ``dna_id`` take the 5c path (normal mock
     simulation).
  4. DNA strategy chain validation (v1.4): the strategy chain referenced by
     ``dna_id`` must be structurally valid (required params present,
     custom_steps well-formed, v1.2 custom_steps position limit). Mirrors
     the real 5a path — if the strategy cannot be executed, the real
     execution would also fail at this step.

The DNA registry is mocked via ``unittest.mock.patch`` so tests are
deterministic and do not depend on the contents of the global / project
YAML files.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest

from semantic_harness._65_dryrun.mock_runner import (
    MockRunResult,
    _check_db_transmission,
    _check_field_completeness,
    _dna_registry_lookup,
    _validate_dna_strategy_chain,
    run_case,
)


# ── Shared test data ──────────────────────────────────────────────────────

# A complete, valid DNA record mirroring the real project_selector entry
# in global.yaml. Used by tests that need the 5a path to succeed.
VALID_PROJECT_SELECTOR_RECORD = {
    "id": "project_selector",
    "description": "Project switcher dropdown in header",
    "localization_strategies": [
        {
            "id": "primary",
            "strategy_ref": "L3_dropdown_chained",
            "params": {
                "trigger_selector": 'button:has([class*="anticon-appstore"])',
                "menu_selector": '[role="menu"]',
                "item_selector": 'get_by_role("menuitem", name="{project_name}")',
            },
        },
        {
            "id": "fallback_custom_positional",
            "custom_steps": [
                {"action": "click", "target": "header button:nth-child(1)"},
                {"action": "wait_for", "target": '[role="menu"]', "state": "visible"},
                {"action": "click",
                 "target": 'get_by_role("menuitem", name="{project_name}")'},
            ],
        },
    ],
}

# A minimal valid DNA record with a single L1 strategy (no custom_steps).
VALID_SIMPLE_DNA_RECORD = {
    "id": "some_dna",
    "localization_strategies": [
        {
            "id": "primary",
            "strategy_ref": "L1_container_anchor",
            "params": {"container_selector": "header"},
        },
    ],
}


# ── Fixtures ───────────────────────────────────────────────────────────────

@pytest.fixture
def sample_element_registry():
    """Minimal element registry used by the 5c mock path."""
    return [
        {"element_id": "e1", "page": "AccountPage", "label": "UserName",
         "element_type": "form_field", "field_type": "text"},
        {"element_id": "e2", "page": "AccountPage", "label": "Save",
         "element_type": "button"},
    ]


@pytest.fixture
def registry_available():
    """Patch _dna_registry_lookup to simulate an importable registry.

    Returns a dict-like fixture where tests can register dna_id → record
    mappings. Unregistered ids return ``None`` (not in registry).
    """
    registry: dict = {}

    def _fake_lookup(dna_id: str, project: str = ""):
        return registry.get(dna_id)

    with patch(
        "semantic_harness._65_dryrun.mock_runner._dna_registry_lookup",
        side_effect=_fake_lookup,
    ):
        # Also patch the lazy import inside _check_field_completeness so the
        # "registry unavailable" branch is never taken when this fixture is
        # active. We patch the module's lookup function directly.
        with patch(
            "semantic_harness._15_semantic_model.element_dna_registry.lookup",
            side_effect=_fake_lookup,
        ):
            yield registry


# ── _dna_registry_lookup unit tests ────────────────────────────────────────

class TestDnaRegistryLookup:

    def test_empty_dna_id_returns_none(self):
        assert _dna_registry_lookup("") is None

    def test_returns_record_when_registry_has_id(self, registry_available):
        registry_available["project_selector"] = {"id": "project_selector"}
        record = _dna_registry_lookup("project_selector")
        assert record == {"id": "project_selector"}

    def test_returns_none_when_id_not_in_registry(self, registry_available):
        record = _dna_registry_lookup("missing_id")
        assert record is None


# ── _check_field_completeness ──────────────────────────────────────────────

class TestCheckFieldCompleteness:

    def test_no_dna_id_steps_pass(self):
        case = {
            "steps": [
                {"step_no": 1, "action": "Click 'Save'"},
                {"step_no": 2, "action": "Fill 'val' into 'UserName'"},
            ]
        }
        passed, step, cause = _check_field_completeness(case, "")
        assert passed is True
        assert step == 0
        assert cause == ""

    def test_valid_dna_id_passes(self, registry_available):
        registry_available["project_selector"] = {"id": "project_selector"}
        case = {
            "steps": [
                {"step_no": 1, "action": "Switch to project 'X'",
                 "intent_hint": {"dna_id": "project_selector"}},
            ]
        }
        passed, step, cause = _check_field_completeness(case, "")
        assert passed is True

    def test_invalid_dna_id_fails(self, registry_available):
        case = {
            "steps": [
                {"step_no": 1, "action": "Switch project",
                 "intent_hint": {"dna_id": "nonexistent_id"}},
            ]
        }
        passed, step, cause = _check_field_completeness(case, "")
        assert passed is False
        assert step == 1
        assert "not in registry" in cause
        assert "nonexistent_id" in cause

    def test_first_invalid_dna_id_reported(self, registry_available):
        registry_available["good_id"] = {"id": "good_id"}
        case = {
            "steps": [
                {"step_no": 1, "action": "Step 1",
                 "intent_hint": {"dna_id": "good_id"}},
                {"step_no": 2, "action": "Step 2",
                 "intent_hint": {"dna_id": "bad_id"}},
                {"step_no": 3, "action": "Step 3",
                 "intent_hint": {"dna_id": "another_bad_id"}},
            ]
        }
        passed, step, cause = _check_field_completeness(case, "")
        assert passed is False
        assert step == 2
        assert "bad_id" in cause

    def test_intent_hint_not_dict_skipped(self):
        case = {
            "steps": [
                {"step_no": 1, "action": "Click 'Save'",
                 "intent_hint": "not-a-dict"},
            ]
        }
        passed, _, _ = _check_field_completeness(case, "")
        assert passed is True

    def test_missing_intent_hint_skipped(self):
        case = {"steps": [{"step_no": 1, "action": "Click 'Save'"}]}
        passed, _, _ = _check_field_completeness(case, "")
        assert passed is True


# ── _check_db_transmission ─────────────────────────────────────────────────

class TestCheckDbTransmission:

    def test_serializable_step_passes(self):
        case = {
            "steps": [
                {"step_no": 1, "action": "Click 'Save'",
                 "intent_hint": {"dna_id": "project_selector"}},
            ]
        }
        passed, step, cause = _check_db_transmission(case)
        assert passed is True
        assert step == 0
        assert cause == ""

    def test_dna_id_preserved_through_roundtrip(self):
        case = {
            "steps": [
                {"step_no": 1, "action": "Switch project",
                 "intent_hint": {
                     "dna_id": "project_selector",
                     "action": "click",
                     "target": {"type": "button"},
                 }},
            ]
        }
        passed, _, _ = _check_db_transmission(case)
        assert passed is True

    def test_non_serializable_field_fails(self):
        # A set is not JSON-serializable
        case = {
            "steps": [
                {"step_no": 1, "action": "Click 'Save'",
                 "intent_hint": {"bad_field": {1, 2, 3}}},
            ]
        }
        passed, step, cause = _check_db_transmission(case)
        assert passed is False
        assert step == 1
        assert "serialization failed" in cause.lower()

    def test_first_failing_step_reported(self):
        case = {
            "steps": [
                {"step_no": 1, "action": "OK",
                 "intent_hint": {"dna_id": "ok"}},
                {"step_no": 2, "action": "Bad",
                 "intent_hint": {"bad": {1, 2, 3}}},
            ]
        }
        passed, step, _ = _check_db_transmission(case)
        assert passed is False
        assert step == 2

    def test_empty_steps_passes(self):
        passed, _, _ = _check_db_transmission({"steps": []})
        assert passed is True


# ── run_case: execution path consistency (5a vs 5c) ────────────────────────

class TestExecutionPathConsistency:

    def test_step_with_dna_id_takes_5a_path(self, registry_available, sample_element_registry):
        registry_available["project_selector"] = VALID_PROJECT_SELECTOR_RECORD
        case = {
            "case_name": "dna_case",
            "page": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Switch project",
                 "intent_hint": {"dna_id": "project_selector"}},
            ],
        }
        result = run_case(case, sample_element_registry, project="")
        assert result.passed is True
        assert len(result.step_traces) == 1
        trace = result.step_traces[0]
        assert trace.passed is True
        assert trace.virtual_dom_snapshot.get("execution_path") == "5a_dna"
        assert trace.virtual_dom_snapshot.get("dna_id") == "project_selector"

    def test_step_without_dna_id_takes_5c_path(self, sample_element_registry):
        case = {
            "case_name": "normal_case",
            "page": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Click 'Save' button"},
            ],
        }
        result = run_case(case, sample_element_registry)
        assert result.passed is True
        assert len(result.step_traces) == 1
        trace = result.step_traces[0]
        assert trace.virtual_dom_snapshot.get("execution_path") == "5c_mock"
        assert "dna_id" not in trace.virtual_dom_snapshot

    def test_mixed_steps_5a_and_5c(self, registry_available, sample_element_registry):
        registry_available["project_selector"] = VALID_PROJECT_SELECTOR_RECORD
        case = {
            "case_name": "mixed_case",
            "page": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Switch project",
                 "intent_hint": {"dna_id": "project_selector"}},
                {"step_no": 2, "action": "Fill 'val' into 'UserName'"},
                {"step_no": 3, "action": "Click 'Save' button"},
            ],
        }
        result = run_case(case, sample_element_registry, project="")
        assert result.passed is True
        assert len(result.step_traces) == 3
        assert result.step_traces[0].virtual_dom_snapshot["execution_path"] == "5a_dna"
        assert result.step_traces[1].virtual_dom_snapshot["execution_path"] == "5c_mock"
        assert result.step_traces[2].virtual_dom_snapshot["execution_path"] == "5c_mock"

    def test_5a_step_skips_virtual_dom_simulation(self, registry_available, sample_element_registry):
        """A 5a step references a non-existent element but should still pass
        because the DNA path bypasses the virtual DOM lookup."""
        registry_available["some_dna"] = VALID_SIMPLE_DNA_RECORD
        case = {
            "case_name": "bypass_case",
            "page": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Click 'NonExistentButton'",
                 "intent_hint": {"dna_id": "some_dna"}},
            ],
        }
        result = run_case(case, sample_element_registry, project="")
        assert result.passed is True
        assert result.step_traces[0].passed is True

    def test_5c_step_failure_stops_simulation(self, sample_element_registry):
        """A failing 5c step stops the simulation (mimics real execution)."""
        case = {
            "case_name": "fail_5c",
            "page": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Click 'NonExistent'"},
                {"step_no": 2, "action": "Click 'Save'"},
            ],
        }
        result = run_case(case, sample_element_registry)
        assert result.passed is False
        assert result.failed_step == 1
        assert len(result.step_traces) == 1


# ── run_case: field completeness integration ───────────────────────────────

class TestRunCaseFieldCompleteness:

    def test_invalid_dna_id_fails_before_simulation(
        self, registry_available, sample_element_registry
    ):
        case = {
            "case_name": "bad_dna",
            "page": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Switch project",
                 "intent_hint": {"dna_id": "missing_id"}},
            ],
        }
        result = run_case(case, sample_element_registry, project="")
        assert result.passed is False
        assert result.failed_step == 1
        assert "not in registry" in result.root_cause
        # No step traces — failed during pre-execution check
        assert result.step_traces == []

    def test_valid_dna_id_does_not_block_normal_steps(
        self, registry_available, sample_element_registry
    ):
        registry_available["project_selector"] = VALID_PROJECT_SELECTOR_RECORD
        case = {
            "case_name": "valid_dna",
            "page": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Switch project",
                 "intent_hint": {"dna_id": "project_selector"}},
                {"step_no": 2, "action": "Fill 'val' into 'UserName'"},
                {"step_no": 3, "action": "Click 'Save' button"},
            ],
        }
        result = run_case(case, sample_element_registry, project="")
        assert result.passed is True
        assert len(result.step_traces) == 3


# ── run_case: DB transmission integration ──────────────────────────────────

class TestRunCaseDbTransmission:

    def test_non_serializable_step_fails_before_simulation(
        self, sample_element_registry
    ):
        case = {
            "case_name": "bad_serial",
            "page": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Click 'Save'",
                 "intent_hint": {"bad": {1, 2, 3}}},
            ],
        }
        result = run_case(case, sample_element_registry)
        assert result.passed is False
        assert result.failed_step == 1
        assert "serialization failed" in result.root_cause.lower()
        assert result.step_traces == []

    def test_serializable_dna_id_passes_db_check(
        self, registry_available, sample_element_registry
    ):
        registry_available["project_selector"] = VALID_PROJECT_SELECTOR_RECORD
        case = {
            "case_name": "ok_serial",
            "page": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Switch project",
                 "intent_hint": {
                     "dna_id": "project_selector",
                     "action": "click",
                     "target": {"type": "button"},
                 }},
            ],
        }
        result = run_case(case, sample_element_registry, project="")
        assert result.passed is True


# ── Backward compatibility ─────────────────────────────────────────────────

class TestBackwardCompatibility:

    def test_run_case_two_args_still_works(self, sample_element_registry):
        """Existing callers (dry_run_engine.py) pass only case + registry.
        The new optional params must not break this signature."""
        case = {
            "case_name": "legacy",
            "page": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Click 'Save' button"},
            ],
        }
        result = run_case(case, sample_element_registry)
        assert isinstance(result, MockRunResult)
        assert result.passed is True

    def test_run_case_with_project_kwarg(self, sample_element_registry):
        case = {
            "case_name": "with_project",
            "page": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Click 'Save' button"},
            ],
        }
        result = run_case(case, sample_element_registry, project="testing_coworker")
        assert isinstance(result, MockRunResult)
        assert result.passed is True

    def test_run_case_with_intent_hints_kwarg(self, sample_element_registry):
        case = {
            "case_name": "with_hints",
            "page": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Click 'Save' button"},
            ],
        }
        result = run_case(
            case,
            sample_element_registry,
            intent_hints_by_page={"AccountPage": []},
        )
        assert isinstance(result, MockRunResult)
        assert result.passed is True


# ── Registry unavailable (ImportError) graceful degradation ────────────────

class TestRegistryUnavailable:

    def test_dna_lookup_returns_none_when_module_missing(self):
        """When the registry module cannot be imported, _dna_registry_lookup
        returns None (rather than raising)."""
        with patch(
            "semantic_harness._65_dryrun.mock_runner._dna_registry_lookup",
            return_value=None,
        ):
            # Also patch the inner import inside _check_field_completeness
            # to simulate ImportError
            import sys
            original = sys.modules.get(
                "semantic_harness._15_semantic_model.element_dna_registry"
            )
            # Force the import to fail by setting to None
            sys.modules[
                "semantic_harness._15_semantic_model.element_dna_registry"
            ] = None  # type: ignore
            try:
                case = {
                    "steps": [
                        {"step_no": 1, "action": "Switch",
                         "intent_hint": {"dna_id": "any_id"}},
                    ]
                }
                passed, _, _ = _check_field_completeness(case, "")
                # When registry is unavailable, check is skipped (passes)
                assert passed is True
            finally:
                if original is not None:
                    sys.modules[
                        "semantic_harness._15_semantic_model.element_dna_registry"
                    ] = original
                else:
                    sys.modules.pop(
                        "semantic_harness._15_semantic_model.element_dna_registry",
                        None,
                    )


# ── _validate_dna_strategy_chain (v1.4 — harness consistency) ─────────────

class TestValidateDnaStrategyChain:
    """Unit tests for the v1.4 DNA strategy chain configuration validator.

    Mirrors the real 5a path: if the strategy chain cannot be executed
    (missing required params, malformed custom_steps, v1.2 position limit
    violation), the mock run must surface the gap BEFORE browser execution.
    """

    def test_empty_dna_id_skipped(self):
        """An empty dna_id short-circuits to passed (no validation needed)."""
        passed, cause = _validate_dna_strategy_chain("", "")
        assert passed is True
        assert cause == ""

    def test_valid_record_passes(self, registry_available):
        registry_available["project_selector"] = VALID_PROJECT_SELECTOR_RECORD
        passed, cause = _validate_dna_strategy_chain("project_selector", "")
        assert passed is True
        assert cause == ""

    def test_valid_simple_record_passes(self, registry_available):
        registry_available["some_dna"] = VALID_SIMPLE_DNA_RECORD
        passed, cause = _validate_dna_strategy_chain("some_dna", "")
        assert passed is True
        assert cause == ""

    def test_dna_not_in_registry_fails(self, registry_available):
        passed, cause = _validate_dna_strategy_chain("missing_id", "")
        assert passed is False
        assert "not in registry" in cause
        assert "missing_id" in cause

    def test_no_localization_strategies_fails(self, registry_available):
        registry_available["empty_dna"] = {"id": "empty_dna"}
        passed, cause = _validate_dna_strategy_chain("empty_dna", "")
        assert passed is False
        assert "no localization_strategies" in cause

    def test_empty_localization_strategies_fails(self, registry_available):
        registry_available["empty_strats"] = {
            "id": "empty_strats",
            "localization_strategies": [],
        }
        passed, cause = _validate_dna_strategy_chain("empty_strats", "")
        assert passed is False
        assert "no localization_strategies" in cause

    def test_strategy_missing_id_fails(self, registry_available):
        registry_available["bad_id"] = {
            "id": "bad_id",
            "localization_strategies": [
                {"strategy_ref": "L1_container_anchor",
                 "params": {"container_selector": "header"}},
            ],
        }
        passed, cause = _validate_dna_strategy_chain("bad_id", "")
        assert passed is False
        assert "missing 'id'" in cause

    def test_duplicate_strategy_id_fails(self, registry_available):
        registry_available["dup_id"] = {
            "id": "dup_id",
            "localization_strategies": [
                {"id": "primary", "strategy_ref": "L1_container_anchor",
                 "params": {"container_selector": "header"}},
                {"id": "primary", "strategy_ref": "L2_text_pattern",
                 "params": {"target_text_pattern": "foo"}},
            ],
        }
        passed, cause = _validate_dna_strategy_chain("dup_id", "")
        assert passed is False
        assert "duplicate strategy id" in cause

    def test_strategy_missing_both_forms_fails(self, registry_available):
        registry_available["no_form"] = {
            "id": "no_form",
            "localization_strategies": [
                {"id": "primary", "params": {"foo": "bar"}},
            ],
        }
        passed, cause = _validate_dna_strategy_chain("no_form", "")
        assert passed is False
        assert "must have 'strategy_ref' or 'custom_steps'" in cause

    def test_strategy_ref_missing_required_params_fails(self, registry_available):
        """L3_dropdown_chained requires trigger_selector, menu_selector,
        item_selector. Missing any one must fail."""
        registry_available["l3_missing"] = {
            "id": "l3_missing",
            "localization_strategies": [
                {"id": "primary", "strategy_ref": "L3_dropdown_chained",
                 "params": {"trigger_selector": "button"}},
            ],
        }
        passed, cause = _validate_dna_strategy_chain("l3_missing", "")
        assert passed is False
        assert "missing required params" in cause
        assert "menu_selector" in cause
        assert "item_selector" in cause

    def test_strategy_ref_empty_string_fails(self, registry_available):
        registry_available["empty_ref"] = {
            "id": "empty_ref",
            "localization_strategies": [
                {"id": "primary", "strategy_ref": "", "params": {}},
            ],
        }
        passed, cause = _validate_dna_strategy_chain("empty_ref", "")
        assert passed is False
        assert "empty 'strategy_ref'" in cause

    def test_unknown_strategy_ref_with_empty_params_fails(self, registry_available):
        """Unknown strategy_ref falls back to loose check: params must be
        non-empty."""
        registry_available["unknown_ref"] = {
            "id": "unknown_ref",
            "localization_strategies": [
                {"id": "primary", "strategy_ref": "L99_unknown", "params": {}},
            ],
        }
        passed, cause = _validate_dna_strategy_chain("unknown_ref", "")
        assert passed is False
        assert "empty params" in cause

    def test_unknown_strategy_ref_with_params_passes(self, registry_available):
        """Unknown strategy_ref with non-empty params passes (loose check)."""
        registry_available["unknown_ok"] = {
            "id": "unknown_ok",
            "localization_strategies": [
                {"id": "primary", "strategy_ref": "L99_unknown",
                 "params": {"custom_field": "value"}},
            ],
        }
        passed, cause = _validate_dna_strategy_chain("unknown_ok", "")
        assert passed is True

    def test_custom_steps_missing_action_fails(self, registry_available):
        registry_available["no_action"] = {
            "id": "no_action",
            "localization_strategies": [
                {"id": "primary", "custom_steps": [
                    {"target": "button"},
                ]},
            ],
        }
        passed, cause = _validate_dna_strategy_chain("no_action", "")
        assert passed is False
        assert "missing 'action'" in cause

    def test_custom_steps_missing_target_fails(self, registry_available):
        registry_available["no_target"] = {
            "id": "no_target",
            "localization_strategies": [
                {"id": "primary", "custom_steps": [
                    {"action": "click"},
                ]},
            ],
        }
        passed, cause = _validate_dna_strategy_chain("no_target", "")
        assert passed is False
        assert "missing 'target'" in cause

    def test_custom_steps_unknown_action_fails(self, registry_available):
        registry_available["bad_action"] = {
            "id": "bad_action",
            "localization_strategies": [
                {"id": "primary", "custom_steps": [
                    {"action": "double_click", "target": "button"},
                ]},
            ],
        }
        passed, cause = _validate_dna_strategy_chain("bad_action", "")
        assert passed is False
        assert "unknown action" in cause
        assert "double_click" in cause

    def test_custom_steps_empty_list_fails(self, registry_available):
        registry_available["empty_steps"] = {
            "id": "empty_steps",
            "localization_strategies": [
                {"id": "primary", "custom_steps": []},
            ],
        }
        passed, cause = _validate_dna_strategy_chain("empty_steps", "")
        assert passed is False
        assert "empty custom_steps" in cause

    def test_custom_steps_not_last_fails(self, registry_available):
        """v1.2 limit: custom_steps must be the LAST fallback."""
        registry_available["not_last"] = {
            "id": "not_last",
            "localization_strategies": [
                {"id": "custom_first", "custom_steps": [
                    {"action": "click", "target": "button"},
                ]},
                {"id": "ref_after", "strategy_ref": "L1_container_anchor",
                 "params": {"container_selector": "header"}},
            ],
        }
        passed, cause = _validate_dna_strategy_chain("not_last", "")
        assert passed is False
        assert "must be last fallback" in cause

    def test_multiple_custom_steps_fails(self, registry_available):
        """v1.2 limit: at most 1 custom_steps strategy. With 2 custom_steps,
        the first one is not last → triggers 'must be last fallback' (the
        'at most 1' check is a safety net for the edge case where both
        custom_steps happen to be at the last position, which is impossible
        with 2+ strategies). Either way, the chain must be rejected."""
        registry_available["multi_custom"] = {
            "id": "multi_custom",
            "localization_strategies": [
                {"id": "custom1", "custom_steps": [
                    {"action": "click", "target": "button1"},
                ]},
                {"id": "custom2", "custom_steps": [
                    {"action": "click", "target": "button2"},
                ]},
            ],
        }
        passed, cause = _validate_dna_strategy_chain("multi_custom", "")
        assert passed is False
        # The first custom_steps (position 0) is not last → "must be last
        # fallback" fires first. The "at most 1" check is a safety net that
        # only triggers when all custom_steps are at the last position
        # (impossible with 2+ strategies).
        assert "custom_steps" in cause
        assert "must be last fallback" in cause

    def test_registry_unavailable_skipped(self):
        """When the registry module cannot be imported, validation is
        skipped (same skip rule as _check_field_completeness)."""
        import sys
        original = sys.modules.get(
            "semantic_harness._15_semantic_model.element_dna_registry"
        )
        sys.modules[
            "semantic_harness._15_semantic_model.element_dna_registry"
        ] = None  # type: ignore
        try:
            passed, cause = _validate_dna_strategy_chain("any_id", "")
            assert passed is True
            assert cause == ""
        finally:
            if original is not None:
                sys.modules[
                    "semantic_harness._15_semantic_model.element_dna_registry"
                ] = original
            else:
                sys.modules.pop(
                    "semantic_harness._15_semantic_model.element_dna_registry",
                    None,
                )


# ── run_case: strategy chain validation integration (v1.4) ─────────────────

class TestRunCaseStrategyChainValidation:
    """Integration tests: run_case surfaces strategy chain config gaps as
    step failures (5a_dna_config_invalid path)."""

    def test_invalid_strategy_chain_fails_step(
        self, registry_available, sample_element_registry
    ):
        """A step with a dna_id whose strategy chain is misconfigured must
        fail with a clear root_cause (harness consistency: real execution
        would also fail)."""
        registry_available["bad_dna"] = {
            "id": "bad_dna",
            "localization_strategies": [
                {"id": "primary", "strategy_ref": "L3_dropdown_chained",
                 "params": {"trigger_selector": "button"}},  # missing menu/item
            ],
        }
        case = {
            "case_name": "bad_chain",
            "page": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Switch project",
                 "intent_hint": {"dna_id": "bad_dna"}},
            ],
        }
        result = run_case(case, sample_element_registry, project="")
        assert result.passed is False
        assert result.failed_step == 1
        assert "missing required params" in result.root_cause
        assert len(result.step_traces) == 1
        trace = result.step_traces[0]
        assert trace.passed is False
        assert trace.virtual_dom_snapshot["execution_path"] == "5a_dna_config_invalid"
        assert trace.virtual_dom_snapshot["dna_id"] == "bad_dna"
        assert "degradation_reason" in trace.virtual_dom_snapshot

    def test_valid_strategy_chain_passes_step(
        self, registry_available, sample_element_registry
    ):
        """A step with a valid strategy chain takes the 5a_dna path and
        passes."""
        registry_available["project_selector"] = VALID_PROJECT_SELECTOR_RECORD
        case = {
            "case_name": "good_chain",
            "page": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Switch project",
                 "intent_hint": {"dna_id": "project_selector"}},
                {"step_no": 2, "action": "Click 'Save' button"},
            ],
        }
        result = run_case(case, sample_element_registry, project="")
        assert result.passed is True
        assert len(result.step_traces) == 2
        assert result.step_traces[0].virtual_dom_snapshot["execution_path"] == "5a_dna"
        assert result.step_traces[1].virtual_dom_snapshot["execution_path"] == "5c_mock"

    def test_invalid_chain_stops_subsequent_steps(
        self, registry_available, sample_element_registry
    ):
        """An invalid strategy chain at step N must stop simulation (mimics
        real execution stop-on-failure)."""
        registry_available["bad_dna"] = {
            "id": "bad_dna",
            "localization_strategies": [],  # empty → invalid
        }
        case = {
            "case_name": "stop_on_bad_chain",
            "page": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Click 'Save' button"},
                {"step_no": 2, "action": "Switch project",
                 "intent_hint": {"dna_id": "bad_dna"}},
                {"step_no": 3, "action": "Click 'Save' button"},
            ],
        }
        result = run_case(case, sample_element_registry, project="")
        assert result.passed is False
        assert result.failed_step == 2
        # Step 3 is NOT simulated (stop on failure)
        assert len(result.step_traces) == 2


# ── run_case: 5b/5d path coverage (v1.4 — harness consistency) ──────────────

class TestRunCase5b5dPaths:
    """Integration tests for the 5b (dna_suggested_id) and 5d (draft trial)
    degradation paths. Mirrors the real structured_intent_executor logic:
    5b tries normal path first, then degrades to 5d draft trial on failure."""

    def test_5b_normal_success_when_suggested_id_present(
        self, registry_available, sample_element_registry
    ):
        """5b path: dna_suggested_id present, normal path succeeds → 5b_normal_success
        (no need for 5d draft trial)."""
        registry_available["draft_dna"] = VALID_SIMPLE_DNA_RECORD
        case = {
            "case_name": "5b_normal_ok",
            "page": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Fill 'val' into 'UserName'",
                 "intent_hint": {"dna_suggested_id": "draft_dna"}},
            ],
        }
        result = run_case(case, sample_element_registry, project="")
        assert result.passed is True
        assert len(result.step_traces) == 1
        trace = result.step_traces[0]
        assert trace.passed is True
        assert trace.virtual_dom_snapshot["execution_path"] == "5b_normal_success"
        assert trace.virtual_dom_snapshot["dna_suggested_id"] == "draft_dna"

    def test_5b_normal_fail_5d_draft_success(
        self, registry_available, sample_element_registry
    ):
        """5b path: normal path fails (element not in registry) → 5d draft trial
        with valid strategy chain → 5d_draft_trial_success."""
        registry_available["draft_dna"] = VALID_SIMPLE_DNA_RECORD
        case = {
            "case_name": "5b_fail_5d_ok",
            "page": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Click 'NonExistentButton'",
                 "intent_hint": {"dna_suggested_id": "draft_dna"}},
            ],
        }
        result = run_case(case, sample_element_registry, project="")
        assert result.passed is True
        assert len(result.step_traces) == 1
        trace = result.step_traces[0]
        assert trace.passed is True
        assert trace.virtual_dom_snapshot["execution_path"] == "5d_draft_trial_success"
        assert trace.virtual_dom_snapshot["dna_suggested_id"] == "draft_dna"
        # normal_path_failure should be recorded for diagnostics
        assert "normal_path_failure" in trace.virtual_dom_snapshot

    def test_5b_normal_fail_5d_draft_also_fails(
        self, registry_available, sample_element_registry
    ):
        """5b path: normal path fails → 5d draft trial with INVALID strategy
        chain → 5d_draft_trial_failed (both paths fail → step fails)."""
        registry_available["bad_draft"] = {
            "id": "bad_draft",
            "localization_strategies": [],  # empty → invalid
        }
        case = {
            "case_name": "5b_fail_5d_fail",
            "page": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Click 'NonExistentButton'",
                 "intent_hint": {"dna_suggested_id": "bad_draft"}},
            ],
        }
        result = run_case(case, sample_element_registry, project="")
        assert result.passed is False
        assert result.failed_step == 1
        trace = result.step_traces[0]
        assert trace.passed is False
        assert trace.virtual_dom_snapshot["execution_path"] == "5d_draft_trial_failed"
        assert "5b normal path failed" in trace.root_cause
        assert "5d draft trial strategy chain invalid" in trace.root_cause

    def test_5b_normal_fail_5d_draft_not_in_registry(
        self, registry_available, sample_element_registry
    ):
        """5b path: normal path fails → 5d draft trial with suggested_id NOT in
        registry → 5d_draft_trial_failed."""
        case = {
            "case_name": "5b_fail_5d_missing",
            "page": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Click 'NonExistentButton'",
                 "intent_hint": {"dna_suggested_id": "nonexistent_draft"}},
            ],
        }
        result = run_case(case, sample_element_registry, project="")
        assert result.passed is False
        assert result.failed_step == 1
        trace = result.step_traces[0]
        assert trace.virtual_dom_snapshot["execution_path"] == "5d_draft_trial_failed"

    def test_dna_id_takes_priority_over_suggested_id(
        self, registry_available, sample_element_registry
    ):
        """When both dna_id and dna_suggested_id are present, dna_id wins (5a
        path). 5b is only for steps with dna_suggested_id but NO dna_id."""
        registry_available["project_selector"] = VALID_PROJECT_SELECTOR_RECORD
        registry_available["draft_dna"] = VALID_SIMPLE_DNA_RECORD
        case = {
            "case_name": "both_ids",
            "page": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Switch project",
                 "intent_hint": {
                     "dna_id": "project_selector",
                     "dna_suggested_id": "draft_dna",
                 }},
            ],
        }
        result = run_case(case, sample_element_registry, project="")
        assert result.passed is True
        trace = result.step_traces[0]
        # Should take 5a path (dna_id), NOT 5b path (dna_suggested_id)
        assert trace.virtual_dom_snapshot["execution_path"] == "5a_dna"
        assert trace.virtual_dom_snapshot["dna_id"] == "project_selector"

    def test_5b_mixed_with_5c_steps(
        self, registry_available, sample_element_registry
    ):
        """A case with 5b step followed by 5c steps should all pass when 5b
        normal path succeeds."""
        registry_available["draft_dna"] = VALID_SIMPLE_DNA_RECORD
        case = {
            "case_name": "5b_then_5c",
            "page": "AccountPage",
            "steps": [
                {"step_no": 1, "action": "Fill 'val' into 'UserName'",
                 "intent_hint": {"dna_suggested_id": "draft_dna"}},
                {"step_no": 2, "action": "Click 'Save' button"},
            ],
        }
        result = run_case(case, sample_element_registry, project="")
        assert result.passed is True
        assert len(result.step_traces) == 2
        assert result.step_traces[0].virtual_dom_snapshot["execution_path"] == "5b_normal_success"
        assert result.step_traces[1].virtual_dom_snapshot["execution_path"] == "5c_mock"
