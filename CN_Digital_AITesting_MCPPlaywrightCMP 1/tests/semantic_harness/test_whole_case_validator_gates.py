"""Unit tests for whole_case_validator.py threshold gates.

Covers two fixes (2026-09-02):
  1. P-Fix-LLMFallbackMetadata — Check D must NOT warn on
     llm_fallback_eligible / llm_fallback_reason routing metadata
     (consumed by C# via TestCaseEntity.IntentHints JSON +
     LlmFallbackEligible column + IntentHintBLL, NOT lost via
     GetIntentHintJson).
  2. P-Fix-CatCGate — dedicated CATEGORY_C_THRESHOLD=3 gate: cases with
     > 3 Category C (cross-step reachability: fill without prior
     form-open click) warnings on FILL steps fail even when total
     warnings <= 10. These warnings are real execution preconditions
     (17 'Save not found' batch failures all had Cat C warnings) that
     were diluted in the general warning count.
  3. P-Fix-CatCFillOnly — only FILL steps count toward the Cat C gate:
     verify steps often legitimately check always-visible content
     without any form open (2026-09-02 rerun: 58/61 Cat C rejections
     were verify-triggered), so verify-only Cat C warnings must NOT
     block import via the dedicated gate.

Check A/B are neutralized by pointing at a missing helper manifest and
an empty DNA registry path list (both checks skip silently when their
data sources are unavailable), so the gate tests exercise exactly the
warnings under test.
"""
from __future__ import annotations

import json

import pytest

from semantic_harness._65_dryrun.whole_case_validator import (
    CATEGORY_C_THRESHOLD,
    WARNING_THRESHOLD,
    _check_d_field_serialization,
    _is_form_open_action,
    validate_case,
)


# ── Helpers ─────────────────────────────────────────────────────────────────


def _fill_step(step_no: int, label: str = "Name") -> dict:
    """A fill step whose intent_hint uses only serialized fields.

    A fill step with NO prior form-open click triggers exactly one
    Category C warning (cross-step reachability).
    """
    return {
        "step_no": step_no,
        "intent_hint": {"action": "fill", "label": label},
    }


def _write_helper_manifest(tmp_path, helper_names) -> str:
    """Write a minimal helper_manifest.json; returns its path string."""
    manifest = tmp_path / "helper_manifest.json"
    manifest.write_text(
        json.dumps({"helpers": [{"name": n} for n in helper_names]}),
        encoding="utf-8",
    )
    return str(manifest)


# ── FIX 1: Check D — llm_fallback_* routing metadata ───────────────────────


class TestCheckDFieldSerialization:
    """P-Fix-LLMFallbackMetadata: llm_fallback_* must not trigger Check D."""

    def test_llm_fallback_fields_produce_zero_d_warnings(self):
        """Steps carrying llm_fallback_eligible/llm_fallback_reason
        routing metadata produce ZERO category-D warnings."""
        steps = [
            {
                "step_no": 1,
                "intent_hint": {
                    "action": "fill",
                    "label": "Name",
                    "llm_fallback_eligible": True,
                    "llm_fallback_reason": "low_confidence",
                },
            },
            {
                "step_no": 2,
                "intent_hint": {
                    "action": "click",
                    "label": "Save",
                    "llm_fallback_eligible": False,
                    "llm_fallback_reason": "",
                },
            },
        ]
        d_warnings = [
            w for w in _check_d_field_serialization(steps)
            if w.category == "D"
        ]
        assert d_warnings == [], (
            "llm_fallback_* metadata must not produce D warnings, got: "
            f"{[w.message for w in d_warnings]}"
        )

    def test_unknown_field_still_produces_d_warning(self):
        """Regression guard: genuinely unknown fields still warn."""
        steps = [
            {
                "step_no": 1,
                "intent_hint": {"action": "fill", "foo_bar": "oops"},
            },
        ]
        d_warnings = [
            w for w in _check_d_field_serialization(steps)
            if w.category == "D"
        ]
        assert len(d_warnings) == 1
        assert "foo_bar" in d_warnings[0].message

    def test_schema_fields_produce_zero_d_warnings(self):
        """P-Fix-IntentHintSchemaSync (2026-09-21): text/title/menu_path are
        written by the standardizer at intent_hint top level and declared in
        MCP intent_hint.schema.json (target.semantic_locator). With the C#
        POCO/parser/serializer synced (OrchestratorModels.cs +
        GetIntentHintJson), a complete intent_hint must produce ZERO
        D warnings — previously 1301 D warnings (text 462 / title 427 /
        menu_path 412) mis-flagged valid cases in the flow_tms run."""
        steps = [
            {
                "step_no": 1,
                "intent_hint": {
                    "action": "click",
                    "target_type": "menu_item",
                    "label": "Project",
                    "text": "Project",
                    "title": "Sidebar",
                    "menu_path": "System->Project Management",
                },
            },
            {
                "step_no": 2,
                "intent_hint": {
                    "action": "fill",
                    "target_type": "input",
                    "label": "Name",
                    "text": "Name",
                    "title": "",
                    "menu_path": "",
                },
            },
        ]
        d_warnings = [
            w for w in _check_d_field_serialization(steps)
            if w.category == "D"
        ]
        assert d_warnings == [], (
            "schema-declared text/title/menu_path must not produce D "
            f"warnings, got: {[w.message for w in d_warnings]}"
        )

    def test_schema_field_lists_cover_poco_mirror(self):
        """Static diff safety net: every _POCO_FIELDS entry (snake_cased)
        must have a matching _SERIALIZED_FIELDS entry, so the Check D
        static diff is empty by construction."""
        from semantic_harness._65_dryrun.whole_case_validator import (
            _POCO_FIELDS,
            _SERIALIZED_FIELDS,
            _pascal_to_snake,
        )
        uncovered = [
            poco for poco in _POCO_FIELDS
            if _pascal_to_snake(poco) not in set(_SERIALIZED_FIELDS)
        ]
        assert uncovered == [], (
            f"POCO fields without serialized counterpart: {uncovered}"
        )


class TestCheckDEchoMetadataSkip:
    """P-Fix-EchoMetadata (2026-09-04): case_id / step_no echo fields must
    not trigger Check D warnings nor push cases over the WARNING_THRESHOLD.

    Evidence (2026-09-04 dealforce run): the batch standardizer echo
    protocol (P1-B) put case_id/step_no in every step's intent_hint —
    2 warnings/step × ~5 steps pushed 172/226 cases past
    WARNING_THRESHOLD=10 even though their real warnings were ≤ 5.
    """

    @staticmethod
    def _echoed_step(step_no: int, action: str = "fill",
                     label: str = "Name") -> dict:
        return {
            "step_no": step_no,
            "intent_hint": {
                "case_id": 101,
                "step_no": step_no,
                "action": action,
                "target_type": "input" if action == "fill" else "button",
                "label": label,
            },
        }

    def test_echo_fields_produce_zero_d_warnings(self):
        """Steps carrying case_id/step_no echo metadata produce ZERO
        category-D warnings (skip-list safety net)."""
        steps = [self._echoed_step(i, label=f"Field {i}") for i in range(1, 6)]
        d_warnings = [
            w for w in _check_d_field_serialization(steps)
            if w.category == "D"
        ]
        assert d_warnings == [], (
            "case_id/step_no echo metadata must not produce D warnings, "
            f"got: {[w.message for w in d_warnings]}"
        )

    def test_five_step_echoed_case_passes_gate(self):
        """Replay of the 2026-09-04 blocking scenario: a 5-step case whose
        hints carry echo fields (previously 10 D warnings → should_fail)
        now passes the threshold gate (Cat C only, ≤ 10 total)."""
        manifest = "missing_manifest.json"  # Check A skips silently
        # 2 fill + 2 verify + 1 non-form-open click = 4 Cat C warnings,
        # total 4 ≤ 10, fill-only count 2 ≤ 3 → passes.
        steps = [
            self._echoed_step(1, action="click", label="Search"),
            self._echoed_step(2, label="Field A"),
            self._echoed_step(3, label="Field B"),
            self._echoed_step(4, action="verify", label="Field A"),
            self._echoed_step(5, action="verify", label="Field B"),
        ]
        result = validate_case(steps, manifest, [], case_id="echo_case")

        cat_c_fill = sum(
            1 for w in result["warnings"]
            if w["category"] == "C" and w["message"].startswith("fill ")
        )
        d_warnings = [
            w for w in result["warnings"] if w["category"] == "D"
        ]
        assert d_warnings == []
        assert result["total_warnings"] <= WARNING_THRESHOLD
        assert cat_c_fill <= CATEGORY_C_THRESHOLD
        assert result["should_fail"] is False


# ── FIX 2: Category C dedicated gate ───────────────────────────────────────


class TestCategoryCGate:
    """P-Fix-CatCGate: > 3 Cat C warnings blocks import independently
    of the total warning count."""

    def test_should_fail_with_4_cat_c_warnings(self, tmp_path):
        """4 fill steps with no prior form-open click -> 4 Cat C
        warnings -> should_fail=True even though total <= 10 and no
        Category A FAIL."""
        manifest = str(tmp_path / "missing_manifest.json")  # Check A skips
        steps = [_fill_step(i, f"Field {i}") for i in range(1, 5)]
        result = validate_case(steps, manifest, [], case_id="cat_c_4")

        cat_c = [w for w in result["warnings"] if w["category"] == "C"]
        assert len(cat_c) == 4
        assert not any(
            w["category"] == "A" and w["severity"] == "FAIL"
            for w in result["warnings"]
        )
        assert result["total_warnings"] <= WARNING_THRESHOLD
        assert result["should_fail"] is True

    def test_should_pass_with_2_cat_c_warnings(self, tmp_path):
        """2 fill steps with no prior form-open click -> 2 Cat C
        warnings (<= 3) -> should_fail=False (imported with warnings)."""
        manifest = str(tmp_path / "missing_manifest.json")
        steps = [_fill_step(i, f"Field {i}") for i in range(1, 3)]
        result = validate_case(steps, manifest, [], case_id="cat_c_2")

        cat_c = [w for w in result["warnings"] if w["category"] == "C"]
        assert len(cat_c) == 2
        assert len(cat_c) <= CATEGORY_C_THRESHOLD
        assert result["total_warnings"] <= WARNING_THRESHOLD
        assert result["should_fail"] is False

    def test_category_a_fail_still_fails_with_low_cat_c(self, tmp_path):
        """Existing behavior unchanged: a Category A FAIL (missing
        helper) blocks import even when Cat C <= 3 and total <= 10."""
        manifest = _write_helper_manifest(tmp_path, ["_registered_helper"])
        steps = [
            _fill_step(1, "Field 1"),
            _fill_step(2, "Field 2"),
            {
                # Non form-open click calling an UNREGISTERED helper ->
                # one Category A FAIL (no extra Cat C warning).
                "step_no": 3,
                "intent_hint": {"action": "click", "label": "Search"},
                "script": "_missing_helper()",
            },
        ]
        result = validate_case(steps, manifest, [], case_id="a_fail")

        a_fails = [
            w for w in result["warnings"]
            if w["category"] == "A" and w["severity"] == "FAIL"
        ]
        cat_c = [w for w in result["warnings"] if w["category"] == "C"]
        assert len(a_fails) == 1
        assert len(cat_c) <= CATEGORY_C_THRESHOLD
        assert result["total_warnings"] <= WARNING_THRESHOLD
        assert result["should_fail"] is True


class TestCategoryCFillOnlyGate:
    """P-Fix-CatCFillOnly: verify-step Cat C warnings must NOT count
    toward the dedicated CATEGORY_C_THRESHOLD gate."""

    @staticmethod
    def _verify_step(step_no: int, label: str = "Name") -> dict:
        """A verify step with NO prior form-open click — triggers one
        Cat C warning, but verify steps legitimately check always-visible
        content, so it must not feed the dedicated gate."""
        return {
            "step_no": step_no,
            "intent_hint": {"action": "verify", "label": label},
        }

    def test_verify_only_cat_c_does_not_block(self, tmp_path):
        """4 verify steps (> CATEGORY_C_THRESHOLD) with no form-open ->
        4 Cat C warnings but should_fail=False (verify-only warnings are
        excluded from the fill-only dedicated gate)."""
        manifest = str(tmp_path / "missing_manifest.json")  # Check A skips
        steps = [self._verify_step(i, f"Field {i}") for i in range(1, 5)]
        result = validate_case(steps, manifest, [], case_id="verify_only")

        cat_c = [w for w in result["warnings"] if w["category"] == "C"]
        assert len(cat_c) == 4  # warnings still recorded...
        assert len(cat_c) > CATEGORY_C_THRESHOLD
        assert result["total_warnings"] <= WARNING_THRESHOLD
        assert result["should_fail"] is False  # ...but do not block

    def test_mixed_fill_exceeding_threshold_still_blocks(self, tmp_path):
        """4 verify + 4 fill steps (no form-open) -> 8 Cat C warnings,
        fill-only count (4) > threshold -> should_fail=True. Proves the
        gate still fires on real fill preconditions while verify noise
        is ignored."""
        manifest = str(tmp_path / "missing_manifest.json")
        steps = [self._verify_step(i, f"VField {i}") for i in range(1, 5)]
        steps += [_fill_step(i, f"Field {i}") for i in range(5, 9)]
        result = validate_case(steps, manifest, [], case_id="mixed")

        cat_c = [w for w in result["warnings"] if w["category"] == "C"]
        fill_c = [w for w in cat_c if w["message"].startswith("fill ")]
        assert len(cat_c) == 8
        assert len(fill_c) == 4
        assert result["should_fail"] is True


class TestFormOpenFirstWord:
    """P-Fix-FormOpenFirstWord (2026-09-04): a click whose label's FIRST
    WORD is a form-open verb ("New Deal", "Add Option", "Create User")
    opens the form — the previous exact-match check missed it and dropped
    18 valid P10 cases at the Cat C gate (every fill step warned "no prior
    form-open click" after the case navigated via menu click "New Deal"
    straight into the intake form)."""

    # ── _is_form_open_action unit level ────────────────────────────────────

    @pytest.mark.parametrize(
        "label",
        ["New", "new", "New Deal", "Add Option", "Create User", "Edit Profile"],
    )
    def test_first_word_matches(self, label):
        hint = {"action": "click", "label": label}
        assert _is_form_open_action(hint) is True

    @pytest.mark.parametrize(
        "label",
        ["Search", "Cancel", "Additional Info", "Addresses", "Editor"],
    )
    def test_non_form_open_labels_do_not_match(self, label):
        """Substring near-misses must NOT match (first-word equality only)."""
        hint = {"action": "click", "label": label}
        assert _is_form_open_action(hint) is False

    def test_cjk_prefix_matches(self):
        """CJK labels have no space-separated words — prefix carries the
        first-word semantics ("新建用户" starts with "新建")."""
        assert _is_form_open_action(
            {"action": "click", "label": "新建用户"}
        ) is True
        assert _is_form_open_action(
            {"action": "click", "label": "新增记录"}
        ) is True

    def test_non_click_action_never_matches(self):
        assert _is_form_open_action(
            {"action": "fill", "label": "New Deal"}
        ) is False

    def test_nested_target_label_shape(self):
        """Nested intent_hint shape (target.label) is supported."""
        hint = {
            "action": "click",
            "target": {"type": "menu", "label": "New Deal"},
        }
        assert _is_form_open_action(hint) is True

    # ── validate_case integration level (dealforce P10 shape) ─────────────

    def test_p10_shape_menu_click_new_deal_satisfies_form_open(self, tmp_path):
        """dealforce P10 shape: menu click 'New Deal' then 9 fills + verify
        — must produce ZERO Cat C warnings (previously 9-11 -> gate drop)."""
        manifest = str(tmp_path / "missing_manifest.json")
        steps = [
            {
                "step_no": 1,
                "intent_hint": {
                    "action": "click",
                    "target": {"type": "menu", "label": "New Deal"},
                },
            },
        ]
        steps += [_fill_step(i, f"Field {i}") for i in range(2, 11)]
        steps.append({
            "step_no": 11,
            "intent_hint": {"action": "verify", "label": "toast"},
        })
        result = validate_case(steps, manifest, [], case_id="p10_shape")

        cat_c = [w for w in result["warnings"] if w["category"] == "C"]
        assert cat_c == []
        assert result["should_fail"] is False


# ── FIX 4: Inline form stamp ───────────────────────────────────────────────


class TestInlineFormStamp:
    """P-Fix-InlineFormStamp (2026-09-12): the P10/P59 templates stamp
    fill steps with ``form_inline=True`` when the form is INLINE by
    construction (opener == submit — fields always visible on the bare
    page, e.g. NewDealPage). Stamped fills must NOT count toward the
    CATEGORY_C_THRESHOLD gate.

    Evidence: dealforce New Deal P10 case pre-fills 9 required inline
    fields with no prior form-open click → 9 Cat C warnings → case
    rejected; 19 valid cases lost in the full-profile rerun.
    """

    @staticmethod
    def _inline_fill(step_no: int, label: str = "Name") -> dict:
        step = _fill_step(step_no, label)
        step["form_inline"] = True
        return step

    def test_stamped_inline_fills_produce_zero_cat_c(self, tmp_path):
        """9 stamped inline fills + submit click → ZERO Cat C warnings,
        should_fail=False (replay of the New Deal P10 rejection)."""
        manifest = str(tmp_path / "missing_manifest.json")  # Check A skips
        steps = [self._inline_fill(i, f"Field {i}") for i in range(1, 10)]
        steps.append({
            "step_no": 10,
            "intent_hint": {"action": "click", "label": "Create"},
        })
        result = validate_case(steps, manifest, [], case_id="p10_inline")

        cat_c = [w for w in result["warnings"] if w["category"] == "C"]
        assert cat_c == [], (
            f"stamped inline fills must not warn, got: {[w['message'] for w in cat_c]}"
        )
        assert result["should_fail"] is False

    def test_unstamped_fills_still_breach_gate(self, tmp_path):
        """Control: the same 9-fill shape WITHOUT the stamp still breaches
        CATEGORY_C_THRESHOLD — the stamp is doing the work, not a gate change."""
        manifest = str(tmp_path / "missing_manifest.json")
        steps = [_fill_step(i, f"Field {i}") for i in range(1, 10)]
        result = validate_case(steps, manifest, [], case_id="p10_unstamped")

        cat_c = [w for w in result["warnings"] if w["category"] == "C"]
        assert len(cat_c) == 9
        assert result["should_fail"] is True

    def test_stamp_on_verify_does_not_skip(self, tmp_path):
        """Only FILL steps honor the stamp — a verify step without prior
        form-open still warns (verify targets are not pre-filled forms)."""
        manifest = str(tmp_path / "missing_manifest.json")
        steps = [{
            "step_no": 1,
            "intent_hint": {"action": "verify", "label": "Header"},
            "form_inline": True,
        }]
        result = validate_case(steps, manifest, [], case_id="verify_stamp")

        cat_c = [w for w in result["warnings"] if w["category"] == "C"]
        assert len(cat_c) == 1
