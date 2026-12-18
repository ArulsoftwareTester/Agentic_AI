"""P-Fix-TargetLevelFlatFields + P-Fix-BoundaryFillHint regression tests.

Root cause (dealforce 2026-09-03, 69/69 boundary cases failed precheck
step 1 with "Button '' not found"):
  1. The generator's boundary expansion emits hints like
     {"action": "click", "target": {"type": "menu", "label": "New Deal"}} —
     label at the TARGET level. Runtime templates read
     target.semantic_locator.label → '' → "Button '' not found". Also
     Target's schema is extra="forbid" so the stray field breaks strict
     validation. Fix: normalize_flat_to_nested promotes target-level flat
     locator fields (label/text/title) into semantic_locator.
  2. Boundary fill actions use "Fill 'label' with boundary value: <desc>"
     — a single quoted group. derive_intent_hint's two-group _FILL_RE
     missed it and fell through to the default {"action": "click"} with no
     target. Fix: single-group fallback returns action=fill with the label.

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_p_fix_target_level_flat_fields.py -v --tb=short
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _REPO_ROOT / "scripts"
for p in (str(_REPO_ROOT), str(_SCRIPTS)):
    if p not in sys.path:
        sys.path.insert(0, p)

from src.mcp_server.intent_models import (  # noqa: E402
    IntentHint,
    normalize_flat_to_nested,
)
from semantic_harness._48_action_handlers.helpers.step_builder import (  # noqa: E402
    derive_intent_hint,
)


# ─────────────────────────────────────────────────────────────────────────────
# normalize_flat_to_nested: target-level flat fields
# ─────────────────────────────────────────────────────────────────────────────


class TestTargetLevelFlatFields:
    def test_target_label_promoted_to_semantic_locator(self):
        """The exact boundary-case nav hint shape must become template-readable."""
        hint = {"action": "click", "target": {"type": "menu", "label": "New Deal"}}
        out = normalize_flat_to_nested(hint)
        tgt = out["target"]
        assert tgt.get("semantic_locator", {}).get("label") == "New Deal"
        # stray field removed so Target(extra="forbid") accepts it
        assert "label" not in tgt

    def test_target_text_and_title_also_promoted(self):
        hint = {"action": "click", "target": {"type": "button", "text": "Go", "title": "Submit"}}
        out = normalize_flat_to_nested(hint)
        sem = out["target"]["semantic_locator"]
        assert sem.get("text") == "Go"
        assert sem.get("title") == "Submit"
        assert "text" not in out["target"]
        assert "title" not in out["target"]

    def test_nested_semantic_locator_wins_over_target_level(self):
        """Nested wins semantics: existing semantic_locator.label is preserved."""
        hint = {
            "action": "click",
            "target": {
                "type": "button",
                "label": "wrong",
                "semantic_locator": {"label": "right"},
            },
        }
        out = normalize_flat_to_nested(hint)
        assert out["target"]["semantic_locator"]["label"] == "right"
        assert "label" not in out["target"]

    def test_idempotent(self):
        """Running normalize twice must not change the result."""
        hint = {"action": "click", "target": {"type": "menu", "label": "New Deal"}}
        once = normalize_flat_to_nested(hint)
        twice = normalize_flat_to_nested(once)
        assert twice == once

    def test_promoted_hint_passes_strict_schema(self):
        """Post-normalize hint must validate against IntentHint (extra=forbid)."""
        hint = {"action": "click", "target": {"type": "menu", "label": "New Deal"}}
        out = normalize_flat_to_nested(hint)
        model = IntentHint(**out)  # raises on extra fields
        assert model.target is not None
        assert model.target.semantic_locator is not None
        assert model.target.semantic_locator.label == "New Deal"

    def test_root_level_flat_fields_still_work(self):
        """Existing root-level flat conversion must not regress."""
        hint = {"action": "click", "target_type": "button", "label": "Save"}
        out = normalize_flat_to_nested(hint)
        assert out["target"]["type"] == "button"
        assert out["target"]["semantic_locator"]["label"] == "Save"
        assert "label" not in out
        assert "target_type" not in out

    def test_already_nested_untouched(self):
        hint = {
            "action": "click",
            "target": {"type": "button", "semantic_locator": {"label": "OK"}},
        }
        out = normalize_flat_to_nested(hint)
        assert out["target"]["semantic_locator"]["label"] == "OK"
        assert "label" not in out["target"]


# ─────────────────────────────────────────────────────────────────────────────
# derive_intent_hint: single-quoted-group fill fallback
# ─────────────────────────────────────────────────────────────────────────────


class TestBoundaryFillHint:
    def test_boundary_fill_single_quoted_group(self):
        """Boundary fill text must derive action=fill with the field label."""
        hint = derive_intent_hint(
            "Fill 'opportunity name *' with boundary value: empty string"
        )
        assert hint["action"] == "fill"
        assert hint["target"]["label"] == "opportunity name *"
        assert hint["target"]["type"] == "input"

    def test_boundary_fill_special_chars(self):
        hint = derive_intent_hint(
            "Fill 'crm id' with boundary value: control characters"
        )
        assert hint["action"] == "fill"
        assert hint["target"]["label"] == "crm id"

    def test_two_group_fill_format_not_regressed(self):
        """Legacy two-group fill keeps label/value mapping."""
        hint = derive_intent_hint("Fill 'John' into 'Name' field")
        assert hint["action"] == "fill"
        assert hint["target"]["label"] == "Name"
        assert hint["value"] == "John"

    def test_derived_boundary_fill_hint_survives_normalize(self):
        """The derived hint (target-level label) must normalize correctly."""
        hint = derive_intent_hint(
            "Fill 'opportunity name *' with boundary value: empty string"
        )
        out = normalize_flat_to_nested(hint)
        # target-level label promoted for template readability
        assert out["target"]["semantic_locator"]["label"] == "opportunity name *"
        assert "label" not in out["target"]
        IntentHint(**out)  # strict schema accepts


# ─────────────────────────────────────────────────────────────────────────────
# _derive_intent_hint_from_action (scenario_templates): the case-generation
# safety net used by _ensure_intent_hint_for_all_steps (save_cases). This is
# the path that WROTE the degenerate {"action": "click"} hints into
# generated_cases_v2*.json — the step_builder fix alone did not cover it.
# ─────────────────────────────────────────────────────────────────────────────


class TestBoundaryFillHintScenarioTemplates:
    def test_boundary_fill_derives_fill_action(self):
        """The generator safety net must derive action=fill + field label."""
        from semantic_harness._50_scenarios.scenario_templates import (
            _derive_intent_hint_from_action,
        )

        hint = _derive_intent_hint_from_action(
            "Fill 'opportunity name *' with boundary value: empty string"
        )
        assert hint["action"] == "fill", (
            "pre-fix this fell to the default {'action': 'click'} — the stored "
            "hint carried no target and the batch run clicked an empty label "
            "(\"Button '' not found\")"
        )
        assert hint["target"]["label"] == "opportunity name *"
        assert hint["target"]["type"] == "input"

    def test_boundary_fill_search_substitute(self):
        from semantic_harness._50_scenarios.scenario_templates import (
            _derive_intent_hint_from_action,
        )

        hint = _derive_intent_hint_from_action(
            "Fill 'search' with boundary value: empty search query"
        )
        assert hint["action"] == "fill"
        assert hint["target"]["label"] == "search"

    def test_existing_fill_patterns_not_regressed(self):
        """Legacy two-group fills keep label/value mapping."""
        from semantic_harness._50_scenarios.scenario_templates import (
            _derive_intent_hint_from_action,
        )

        hint = _derive_intent_hint_from_action(
            "Fill 'hello' into the input field with label or placeholder 'Name'"
        )
        assert hint["action"] == "fill"
        assert hint["target"]["label"] == "Name"
        assert hint["value"] == "hello"

        hint = _derive_intent_hint_from_action(
            "Fill 'abc' into the 'Search' search field"
        )
        assert hint["action"] == "fill"
        assert hint["target"]["type"] == "search_input"
        assert hint["target"]["label"] == "Search"

    def test_derived_boundary_fill_hint_survives_normalize(self):
        """Derived hint (target-level label) normalizes for template reads."""
        from semantic_harness._50_scenarios.scenario_templates import (
            _derive_intent_hint_from_action,
        )

        hint = _derive_intent_hint_from_action(
            "Fill 'crm id' with boundary value: negative number"
        )
        out = normalize_flat_to_nested(hint)
        assert out["target"]["semantic_locator"]["label"] == "crm id"
        assert "label" not in out["target"]
        IntentHint(**out)  # strict schema accepts


# ─────────────────────────────────────────────────────────────────────────────
# End-to-end: the exact failing shape from the 2026-09-03 dealforce batch
# ─────────────────────────────────────────────────────────────────────────────


class TestDealforceIncidentReplay:
    def test_boundary_nav_step_replay(self):
        """Step-1 hint from the failing batch: click+menu+target.label."""
        hint = {
            "action": "click",
            "target": {"type": "menu", "label": "New Deal"},
        }
        out = normalize_flat_to_nested(hint)
        # page_template.py.tpl reads _target.semantic_locator.label
        tpl_label = (
            out.get("target", {}).get("semantic_locator", {}).get("label", "")
        )
        assert tpl_label == "New Deal", (
            "template would read empty label → Button '' not found"
        )

    def test_boundary_fill_step_replay(self):
        """Step-2 action text from the failing batch derives a fill hint."""
        hint = derive_intent_hint(
            "Fill 'opportunity name *' with boundary value: empty string"
        )
        assert hint["action"] == "fill", (
            "pre-fix this fell to default {'action': 'click'} with no target"
        )

    def test_precheck_degenerate_hint_fallback(self):
        """Precheck must re-derive a degenerate click hint from action text.

        Historical boundary fill steps carry {"action": "click"} (no target).
        The precheck fallback re-derives from the action text so the step
        executes as a fill with the field label instead of a label-less
        click ("Button '' not found").
        """
        from semantic_harness._80_precheck.runtime_executability_precheck import (
            _default_build_step_sample_code,
        )

        step = {
            "step_no": 2,
            "action": "Fill 'opportunity name *' with boundary value: empty string",
            "intent_hint": {"action": "click"},  # degenerate historical hint
        }
        code = _default_build_step_sample_code(step, "dealforce")
        # The built code must embed the re-derived fill intent with the label
        assert '"fill"' in code or "'fill'" in code, (
            "expected re-derived fill action in built sample code"
        )
        assert "opportunity name *" in code

    def test_precheck_degenerate_hint_kept_when_rederive_has_no_locator(self):
        """Conservative fallback: keep original hint when re-derivation
        cannot produce a locator (e.g. Verify text — no quoted target)."""
        from semantic_harness._80_precheck.runtime_executability_precheck import (
            _default_build_step_sample_code,
        )

        step = {
            "step_no": 3,
            "action": "Verify some free text with no quoted target",
            "intent_hint": {"action": "click"},
        }
        # Must not raise; original click hint kept (build still succeeds —
        # click is a valid ACTION_BLOCK).
        code = _default_build_step_sample_code(step, "dealforce")
        assert code
