"""Unit tests for boundary_params.py and the boundary expansion path in
case_matrix_generators.py — Task 6 of spec
``.trae/specs/fix-boundary-case-quality-and-nonui-variants/tasks.md``.

Covers SubTasks 6.1-6.6:
  6.1 Each boundary class has exactly 12 variants; non-UI variants removed;
      every variant field is in the UI allowlist; total == 2016.
  6.2 Boundary case ``step_no`` is the raw 1,2,3 sequence (case_importer
      later prepends+shifts to render 1,2,3,4).
  6.3 Verify steps carry concrete expectations (no ``handles .* correctly``
      placeholder; every step ``expectation`` non-empty).
  6.4 ``form_submit`` is never paired with read-only scenarios; rewritten
      to ``search_filter`` instead.
  6.5 ``_validate_boundary_variants()`` raises on a non-UI field.
  6.6 ``_validate_boundary_variants()`` raises on duplicate (field,
      value_desc) pairs and on wrong per-class count.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

import pytest

from semantic_harness._60_generator.boundary_params import (
    ALLOWED_UI_FIELDS,
    BOUNDARY_VALUE_CLASSES,
    BOUNDARY_VARIANTS,
    NON_UI_FIELD_NAMES,
    _validate_boundary_variants,
    total_boundary_cases,
)
from semantic_harness._60_generator.case_matrix_generators import (
    _generate_boundary_expansion_cases,
    _get_verify_text,
    _resolve_cascade_preconditions,
)


# ── Module-scope fixtures (avoid regenerating 2016 cases per test) ────────

@pytest.fixture(scope="module")
def boundary_cases() -> List[Dict[str, Any]]:
    """Generate the 2016 boundary expansion cases once for the whole module.

    ``_generate_boundary_expansion_cases`` walks 4 tasks x 6 scenarios x 7
    classes x 12 variants; regenerating per-test would roughly 12x the
    runtime of this file.
    """
    return _generate_boundary_expansion_cases()


# ── SubTask 6.1: structural invariants of BOUNDARY_VARIANTS ───────────────

class TestBoundaryVariantsStructure:
    """Assert each class has exactly 12 variants, all fields are real UI
    fields, and no non-UI variants remain after the cleanup in Task 1."""

    def test_each_class_has_12_variants(self) -> None:
        for bclass in BOUNDARY_VALUE_CLASSES:
            assert bclass in BOUNDARY_VARIANTS, (
                f"class {bclass!r} listed in BOUNDARY_VALUE_CLASSES but "
                f"missing from BOUNDARY_VARIANTS"
            )
            assert len(BOUNDARY_VARIANTS[bclass]) == 12, (
                f"class {bclass!r} must have exactly 12 variants, "
                f"got {len(BOUNDARY_VARIANTS[bclass])}"
            )

    def test_all_seven_classes_present(self) -> None:
        # Sanity guard so a renamed/missing class is caught explicitly.
        assert set(BOUNDARY_VARIANTS.keys()) == set(BOUNDARY_VALUE_CLASSES)
        assert len(BOUNDARY_VALUE_CLASSES) == 7

    def test_no_non_ui_variants_remain(self) -> None:
        # The 9 blacklisted field names must not appear anywhere in the grid.
        non_ui_found = []
        for bclass, variants in BOUNDARY_VARIANTS.items():
            for field, value_desc in variants:
                if field in NON_UI_FIELD_NAMES:
                    non_ui_found.append((bclass, field, value_desc))
        assert not non_ui_found, (
            f"non-UI variants still present in BOUNDARY_VARIANTS: "
            f"{non_ui_found}"
        )
        # Explicit check for each removed name — catches a future rename
        # (e.g. ``base64`` → ``base64_str``) that would slip past the
        # frozenset membership check above.
        all_fields = {f for variants in BOUNDARY_VARIANTS.values()
                      for f, _ in variants}
        for forbidden in ("base64", "uuid", "json", "yaml", "nested",
                          "array", "boolean", "foreign_key", "object"):
            assert forbidden not in all_fields, (
                f"forbidden non-UI field {forbidden!r} found in grid"
            )

    def test_all_fields_in_allowlist(self) -> None:
        not_allowed = []
        for bclass, variants in BOUNDARY_VARIANTS.items():
            for field, value_desc in variants:
                if field not in ALLOWED_UI_FIELDS:
                    not_allowed.append((bclass, field, value_desc))
        assert not not_allowed, (
            f"variants with fields outside ALLOWED_UI_FIELDS: {not_allowed}"
        )

    def test_no_duplicate_pairs_within_class(self) -> None:
        for bclass, variants in BOUNDARY_VARIANTS.items():
            seen = set()
            for pair in variants:
                assert pair not in seen, (
                    f"class {bclass!r} has duplicate (field, value_desc) "
                    f"pair: {pair}"
                )
                seen.add(pair)

    def test_total_boundary_cases_2016(self) -> None:
        assert total_boundary_cases() == 2016


# ── SubTasks 6.5 & 6.6: _validate_boundary_variants() prevention layer ────

class TestValidateBoundaryVariants:
    """The fail-fast validator runs at module load; these tests call it
    against a deliberately polluted copy to prove each guard fires.

    ``_validate_boundary_variants`` reads the module-level
    ``BOUNDARY_VARIANTS`` global, so we monkeypatch
    ``boundary_params.BOUNDARY_VARIANTS`` with a mutated copy before
    invoking the validator. (The function takes no argument by design —
    the spec requires it to validate the single source of truth.)
    """

    def test_validator_raises_on_non_ui_field(self, monkeypatch) -> None:
        import semantic_harness._60_generator.boundary_params as bp

        polluted = {
            bclass: list(variants)
            for bclass, variants in bp.BOUNDARY_VARIANTS.items()
        }
        # Inject a base64 variant into a known class (keeping count at 12
        # so the count guard does not fire first and mask this assertion).
        target_class = polluted["empty_input"]
        target_class[-1] = ("base64", "test")
        monkeypatch.setattr(bp, "BOUNDARY_VARIANTS", polluted)

        with pytest.raises(ValueError) as exc_info:
            bp._validate_boundary_variants()
        msg = str(exc_info.value)
        assert "base64" in msg, (
            f"expected 'base64' in error message, got: {msg}"
        )
        # Source emits "non-UI field"; match case-insensitively so the
        # assertion stays robust against the exact capitalization chosen
        # in boundary_params.py (which we cannot modify).
        assert "non-ui" in msg.lower(), (
            f"expected 'non-UI' in error message, got: {msg}"
        )

    def test_validator_raises_on_duplicate(self, monkeypatch) -> None:
        import semantic_harness._60_generator.boundary_params as bp

        polluted = {
            bclass: list(variants)
            for bclass, variants in bp.BOUNDARY_VARIANTS.items()
        }
        # Duplicate an existing (field, value_desc) pair at the end of the
        # first class; field stays in the allowlist and count stays at 12
        # so only the duplicate guard fires.
        first_class_name = bp.BOUNDARY_VALUE_CLASSES[0]
        polluted[first_class_name][-1] = polluted[first_class_name][0]
        monkeypatch.setattr(bp, "BOUNDARY_VARIANTS", polluted)

        with pytest.raises(ValueError) as exc_info:
            bp._validate_boundary_variants()
        assert "duplicate" in str(exc_info.value).lower(), (
            f"expected 'duplicate' in error message, got: {exc_info.value}"
        )

    @pytest.mark.parametrize("bad_count", [11, 13])
    def test_validator_raises_on_wrong_count(self, monkeypatch, bad_count: int) -> None:
        import semantic_harness._60_generator.boundary_params as bp

        polluted = {
            bclass: list(variants)
            for bclass, variants in bp.BOUNDARY_VARIANTS.items()
        }
        first_class_name = bp.BOUNDARY_VALUE_CLASSES[0]
        base = list(bp.BOUNDARY_VARIANTS[first_class_name])
        # Trim or extend with allowlisted field so only the count guard
        # fires (not the allowlist or duplicate guards).
        if bad_count < len(base):
            polluted[first_class_name] = base[:bad_count]
        else:
            extra = len(base)
            while len(base) < bad_count:
                base.append(("name", f"variant {extra}"))
                extra += 1
            polluted[first_class_name] = base
        monkeypatch.setattr(bp, "BOUNDARY_VARIANTS", polluted)

        with pytest.raises(ValueError) as exc_info:
            bp._validate_boundary_variants()
        assert "12" in str(exc_info.value), (
            f"expected '12' in error message, got: {exc_info.value}"
        )

    def test_validator_passes_on_clean_module_state(self) -> None:
        # Sanity: with the real (unmodified) BOUNDARY_VARIANTS, the
        # validator must NOT raise. This both documents the contract and
        # catches a regression where the validator became a no-op.
        _validate_boundary_variants()


# ── SubTask 6.2: boundary case step_no sequence ───────────────────────────

class TestBoundaryStepSequence:
    """``_generate_boundary_expansion_cases`` must assign contiguous raw
    step_no starting at 1. Without form-open injection the sequence is
    1,2,3 (Click/Fill/Verify); WITH form-open injection (Task 9) two
    extra steps are added giving 1,2,3,4,5 (Click/FormOpen/Fill/Verify/
    FormClose). case_importer later prepends a 'Select project' step 1
    and shifts by +1, so the rendered sequence becomes 1,2,3,4 or
    1,2,3,4,5,6 respectively (the spec's Task 2 acceptance criterion)."""

    # Acceptable raw step_no sequences (before case_importer shift).
    VALID_SEQUENCES = ([1, 2, 3], [1, 2, 3, 4, 5])

    def test_boundary_step_no_sequence(self, boundary_cases) -> None:
        case = boundary_cases[0]
        steps = case["steps"]
        step_nos = [s["step_no"] for s in steps]
        assert step_nos in self.VALID_SEQUENCES, (
            f"expected raw step_no [1, 2, 3] or [1, 2, 3, 4, 5], "
            f"got {step_nos} (case_id={case.get('case_id')})"
        )

    def test_all_cases_have_valid_step_count(self, boundary_cases) -> None:
        bad = [
            c["case_id"] for c in boundary_cases
            if len(c["steps"]) not in (3, 5)
        ]
        assert not bad, (
            f"{len(bad)} cases do not have 3 or 5 steps: {bad[:5]}"
        )

    def test_all_cases_step_no_sequence_is_contiguous(self, boundary_cases) -> None:
        bad = []
        for c in boundary_cases:
            step_nos = [s["step_no"] for s in c["steps"]]
            if step_nos not in self.VALID_SEQUENCES:
                bad.append((c["case_id"], step_nos))
        assert not bad, (
            f"{len(bad)} cases have step_no not in {self.VALID_SEQUENCES}: "
            f"{bad[:5]}"
        )


# ── SubTask 6.3: concrete Verify expectations ─────────────────────────────

class TestBoundaryExpectations:
    """Verify steps must not use the generic ``handles .* correctly``
    placeholder (Task 3.4), and every step must carry a non-empty
    ``expectation`` field (Task 3.2/3.3)."""

    HANDLES_CORRECTLY_RE = re.compile(r"Verify .* handles .* correctly")

    def test_no_handles_correctly_pattern(self, boundary_cases) -> None:
        offenders: List[str] = []
        for c in boundary_cases:
            for s in c["steps"]:
                action = str(s.get("action", "") or "")
                if self.HANDLES_CORRECTLY_RE.search(action):
                    offenders.append(
                        f"{c['case_id']} step {s.get('step_no')}: {action}"
                    )
        assert not offenders, (
            f"{len(offenders)} steps match the forbidden "
            f"'Verify <field> handles <class> correctly' pattern: "
            f"{offenders[:5]}"
        )

    def test_expectation_is_concrete(self, boundary_cases) -> None:
        empty: List[str] = []
        for c in boundary_cases:
            for s in c["steps"]:
                exp = s.get("expectation")
                if exp is None or not str(exp).strip():
                    empty.append(
                        f"{c['case_id']} step {s.get('step_no')}"
                    )
        assert not empty, (
            f"{len(empty)} steps have an empty expectation: {empty[:5]}"
        )

    def test_verify_step_action_starts_with_verify(self, boundary_cases) -> None:
        # The Verify step is identified by intent == "verify" (not by a
        # fixed step_no, since Task 9 form-open injection shifts it from
        # step 3 to step 4). Its action must start with 'Verify '.
        bad: List[str] = []
        for c in boundary_cases:
            for s in c["steps"]:
                if s.get("intent") == "verify":
                    action = str(s.get("action", "") or "")
                    if not action.startswith("Verify "):
                        bad.append(f"{c['case_id']}: {action}")
        assert not bad, (
            f"{len(bad)} verify steps do not start with 'Verify ': {bad[:5]}"
        )


# ── SubTask 6.4: form_submit not paired with read-only scenarios ──────────

class TestReadOnlyScenarioRewrite:
    """Task 4: form_submit on a read-only scenario (/home, /library,
    /capability-insights) is rewritten to search_filter so the Fill step
    targets the real search box, not a non-existent form field."""

    READ_ONLY = ("/home", "/library", "/capability-insights")

    def test_form_submit_not_on_readonly_scenarios(self, boundary_cases) -> None:
        offenders: List[str] = []
        for c in boundary_cases:
            name = c.get("case_name", "")
            for ro in self.READ_ONLY:
                if name.startswith(f"[Boundary] form_submit on {ro}"):
                    offenders.append(name)
        assert not offenders, (
            f"{len(offenders)} cases pair form_submit with a read-only "
            f"scenario: {offenders[:5]}"
        )

    def test_search_filter_on_readonly_scenarios(self, boundary_cases) -> None:
        # P-Fix-BoundaryEvidenceGate (amends Task 4): /capability-insights
        # search_input elements carry NO validation evidence (validators=[],
        # error_messages=[] in element_registry.json). The evidence gate now
        # skips search-substitute boundary cases whose verify step would
        # fabricate a "validation error appears" expectation that a plain
        # search box can never produce (A1 Text-mismatch root cause).
        # Expected post-gate behavior: NO search_filter boundary cases on
        # ANY read-only scenario.
        names = {c.get("case_name", "") for c in boundary_cases}
        for ro in self.READ_ONLY:
            bad = [n for n in names if n.startswith(f"[Boundary] search_filter on {ro}")]
            assert not bad, (
                f"read-only scenario {ro} search inputs carry no validation "
                f"evidence — fabricated search_filter cases must be skipped "
                f"by the evidence gate, found: {bad[:3]}"
            )

    def test_search_substitute_targets_search_field(self, boundary_cases) -> None:
        # On read-only scenarios the rewritten Fill step must target the
        # 'search' field, not the original boundary field.
        bad: List[str] = []
        for c in boundary_cases:
            name = c.get("case_name", "")
            is_search = any(
                name.startswith(f"[Boundary] search_filter on {ro}")
                for ro in self.READ_ONLY
            )
            if not is_search:
                continue
            for s in c["steps"]:
                if s.get("step_no") == 2:  # Fill step
                    target = s.get("target", "")
                    if target != "search":
                        bad.append(f"{c['case_id']}: target={target!r}")
        assert not bad, (
            f"{len(bad)} search-substituted Fill steps do not target "
            f"'search': {bad[:5]}"
        )


# ── Task 4.4 & 4.5: _get_verify_text uses real error messages ──────────────

class TestVerifyTextErrorMessages:
    """Task 4.2/4.3: the verify step must prefer concrete error messages
    (error_messages list → validators.message → concrete observable
    fallback). The vague "Verify X handles Y correctly" template and the
    equally vague "Verify validation error appears for {boundary_class}
    boundary" must never be produced."""

    def test_verify_text_uses_error_messages(self) -> None:
        # Task 4.4: when error_messages is non-empty, the first message is
        # used verbatim as the verify expectation (e.g. a Chinese required
        # hint extracted from Form.Item `help="..."`). The returned string
        # is the observable description WITHOUT a "Verify " prefix — the
        # caller prepends "Verify " when building the step action.
        field_meta = {"error_messages": ["请输入账号名称"], "validators": []}
        verify_text = _get_verify_text(field_meta, "empty_input")
        assert verify_text == "error message '请输入账号名称' appears", (
            f"expected verify text to use the first error_messages entry; "
            f"got: {verify_text!r}"
        )

    def test_verify_text_falls_back_to_validators(self) -> None:
        # When error_messages is empty, fall back to the first validator
        # with a non-empty message (Form.Item `rules` prop). Returned
        # string is the observable (no "Verify " prefix — caller adds it).
        field_meta = {
            "error_messages": [],
            "validators": [
                {"rule": "required", "message": "Please input name"},
            ],
        }
        verify_text = _get_verify_text(field_meta, "empty_input")
        assert verify_text == "error message 'Please input name' appears", (
            f"expected verify text to fall back to validators.message; "
            f"got: {verify_text!r}"
        )

    def test_verify_text_concrete_fallback(self) -> None:
        # Task 4.5 (amended by P-Fix-BoundaryEvidenceGate): when field_meta
        # is None (element_registry.json unavailable — graceful degradation),
        # the verify text must be a concrete observable keyed by
        # boundary_class — NOT the generic "Verify X handles Y correctly"
        # template and NOT the vague "Verify validation error appears for
        # {boundary_class} boundary" placeholder. Returned string has no
        # "Verify " prefix (the caller prepends "Verify " when building the
        # step action).
        field_meta = None
        verify_text = _get_verify_text(field_meta, "empty_input")
        assert verify_text == (
            "form submission is blocked with validation error"
        ), f"expected concrete observable fallback; got: {verify_text!r}"
        # Guard against regressing to the forbidden generic templates.
        assert "handles" not in verify_text, (
            f"verify text must not use the 'handles ... correctly' "
            f"template; got: {verify_text!r}"
        )
        assert "for {boundary_class} boundary".format(
            boundary_class="empty_input"
        ) not in verify_text, (
            f"verify text must not use the vague class-name placeholder; "
            f"got: {verify_text!r}"
        )

    def test_verify_text_none_when_field_has_no_evidence(self) -> None:
        # P-Fix-BoundaryEvidenceGate: when field_meta IS present but carries
        # no usable error text (empty error_messages AND no validator with a
        # message), _get_verify_text must return None so the caller skips
        # the case. Fabricating an expectation for a field whose frontend
        # has no validation guarantees a runtime Text mismatch (A1 subtype:
        # Library boundary cases on "Test Case Name" with validators=[] and
        # error_messages=[]).
        field_meta = {
            "label": "Test Case Name",
            "error_messages": [],
            "validators": [],
        }
        verify_text = _get_verify_text(field_meta, "empty_input")
        assert verify_text is None, (
            f"field with no validation evidence must yield None (skip case); "
            f"got: {verify_text!r}"
        )

    def test_verify_text_none_when_validators_have_no_message(self) -> None:
        # P-Fix-BoundaryEvidenceGate: validators that carry only a rule but
        # no message provide no concrete error text → None (skip case).
        field_meta = {
            "label": "Phone",
            "error_messages": [],
            "validators": [{"rule": "required", "value": "", "message": ""}],
        }
        verify_text = _get_verify_text(field_meta, "empty_input")
        assert verify_text is None, (
            f"validator without message provides no evidence — expected None; "
            f"got: {verify_text!r}"
        )


# ── Task 1 (ontology-unify-cascade): requires_form_open precondition ──────

class TestRequiresFormOpenPrecondition:
    """Task 1 of spec ``ontology-unify-cascade-and-bug-breakpoint-audit``.

    The boundary generator's ``needs_form_open`` decision must fire on
    EITHER signal:
      1. ``container_anchor`` containing modal/drawer (existing behavior).
      2. ``preconditions.requires_form_open`` is True (new — closes the断点
         where the generator never consulted the precondition extracted by
         ``handler_logic_probe.py`` and stored in ``element_registry.json``).

    These tests monkeypatch ``_PAGE_FORM_FIELDS_CACHE`` so the generator
    sees a single controlled ``Account``/``name`` field, and patch
    ``_find_form_open_button`` so a form-open button is always found
    (otherwise the case would be skipped, not injected).
    """

    # page_name for /account per SCENARIO_TO_PAGE_NAME
    ACCOUNT_PAGE = "Account"
    FORM_OPEN_BUTTON = "New Account"

    @staticmethod
    def _has_form_open_step(case: Dict[str, Any]) -> bool:
        """True if any step in the case is a form-open click."""
        return any(
            "button to open form" in s.get("action", "")
            for s in case["steps"]
        )

    def _generate_with_field_meta(
        self, monkeypatch, field_meta: Dict[str, Any]
    ) -> List[Dict[str, Any]]:
        """Run the boundary generator with a single controlled field.

        Patches ``_PAGE_FORM_FIELDS_CACHE`` to ``{Account: [field_meta]}``
        and ``_find_form_open_button`` to always return the form-open
        button, then returns the generated cases that target the Account
        page. Because the cache only contains the Account/name field,
        the field-existence filter drops every other page/field combo,
        so all surviving cases are Account/name boundary cases.
        """
        import semantic_harness._60_generator.case_matrix_generators as cmg

        # P-Fix-BoundaryEvidenceGate: inject validation evidence so the
        # controlled field survives the evidence gate (these tests assert
        # form-open injection, not verify-text resolution — without
        # evidence the case would be skipped before the form-open check).
        field_meta = {
            **field_meta,
            "error_messages": field_meta.get("error_messages")
            or ["Name is required"],
        }
        monkeypatch.setattr(
            cmg, "_PAGE_FORM_FIELDS_CACHE",
            {self.ACCOUNT_PAGE: [field_meta]},
        )
        monkeypatch.setattr(
            cmg, "_find_form_open_button",
            lambda page_name: self.FORM_OPEN_BUTTON,
        )
        cases = cmg._generate_boundary_expansion_cases()
        return [
            c for c in cases
            if c.get("page_name") == self.ACCOUNT_PAGE
        ]

    def test_form_open_injected_when_requires_form_open_true(
        self, monkeypatch
    ) -> None:
        """preconditions.requires_form_open=True AND empty
        container_anchor → form-open step IS injected (the断点 fix).
        Before Task 1 this returned zero matches because the generator
        only consulted container_anchor."""
        field_meta = {
            "label": "name",
            "field_type": "text",
            "validators": [],
            "container_anchor": "",
            "preconditions": {"requires_form_open": True},
        }
        cases = self._generate_with_field_meta(monkeypatch, field_meta)
        assert cases, (
            "expected at least one Account/name boundary case with the "
            "controlled field_meta"
        )
        without_open = [
            c["case_id"] for c in cases
            if not self._has_form_open_step(c)
        ]
        assert not without_open, (
            f"{len(without_open)} Account/name cases are missing the "
            f"form-open step despite preconditions.requires_form_open=True "
            f"(container_anchor empty): {without_open[:5]}"
        )

    def test_form_open_injected_when_container_anchor_modal(
        self, monkeypatch
    ) -> None:
        """container_anchor='New Account Modal' AND preconditions={} →
        form-open step IS injected (existing behavior preserved — the
        preconditions signal is additive, not a replacement)."""
        field_meta = {
            "label": "name",
            "field_type": "text",
            "validators": [],
            "container_anchor": "New Account Modal",
            "preconditions": {},
        }
        cases = self._generate_with_field_meta(monkeypatch, field_meta)
        assert cases, (
            "expected at least one Account/name boundary case with the "
            "controlled field_meta"
        )
        without_open = [
            c["case_id"] for c in cases
            if not self._has_form_open_step(c)
        ]
        assert not without_open, (
            f"{len(without_open)} Account/name cases are missing the "
            f"form-open step despite modal container_anchor: "
            f"{without_open[:5]}"
        )

    def test_form_open_not_injected_when_both_false(
        self, monkeypatch
    ) -> None:
        """preconditions={} AND container_anchor='' → NO form-open step
        (neither signal fires). Guards against the form-open injection
        becoming unconditional."""
        field_meta = {
            "label": "name",
            "field_type": "text",
            "validators": [],
            "container_anchor": "",
            "preconditions": {},
        }
        cases = self._generate_with_field_meta(monkeypatch, field_meta)
        assert cases, (
            "expected at least one Account/name boundary case with the "
            "controlled field_meta"
        )
        with_open = [
            c["case_id"] for c in cases
            if self._has_form_open_step(c)
        ]
        assert not with_open, (
            f"{len(with_open)} Account/name cases unexpectedly got a "
            f"form-open step despite neither signal firing: "
            f"{with_open[:5]}"
        )


# ── Task 2: unified cascade resolver ─────────────────────────────────────

class TestResolveCascadePreconditions:
    """Task 2 of spec ``ontology-unify-cascade-and-bug-breakpoint-audit``.

    The unified helper ``_resolve_cascade_preconditions`` merges all cascade
    signals (container_anchor + preconditions.requires_form_open /
    requires_row_selected / requires_data_loaded) into one canonical
    descriptor. This is the "how to use" layer that fixes the
    ontology-too-shallow断点 — both Path A (scenario_router, future) and
    Path B (boundary generator, now) consult the same merged signals.
    """

    def test_returns_empty_cascade_for_none_field_meta(self) -> None:
        # When field_meta is None (field not in element_registry.json),
        # the resolver returns a safe default with no preconditions.
        cascade = _resolve_cascade_preconditions("Account", None)
        assert cascade["needs_form_open"] is False
        assert cascade["form_open_button"] == ""
        assert cascade["requires_row_selected"] is False
        assert cascade["requires_data_loaded"] is False
        assert cascade["precondition_signals"] == []

    def test_form_open_fires_on_container_anchor_only(self) -> None:
        # container_anchor contains "modal" → needs_form_open=True,
        # even when preconditions.requires_form_open is absent.
        field_meta = {
            "container_anchor": "New Account Modal",
            "preconditions": {},
        }
        cascade = _resolve_cascade_preconditions("Account", field_meta)
        assert cascade["needs_form_open"] is True
        assert "container_anchor" in cascade["precondition_signals"]
        assert "requires_form_open" not in cascade["precondition_signals"]

    def test_form_open_fires_on_precondition_only(self) -> None:
        # preconditions.requires_form_open=True → needs_form_open=True,
        # even when container_anchor is empty (the断点 fix).
        field_meta = {
            "container_anchor": "",
            "preconditions": {"requires_form_open": True},
        }
        cascade = _resolve_cascade_preconditions("Account", field_meta)
        assert cascade["needs_form_open"] is True
        assert "requires_form_open" in cascade["precondition_signals"]

    def test_both_signals_fire(self) -> None:
        # When both container_anchor and preconditions fire, both signals
        # are recorded (for traceability / logging).
        field_meta = {
            "container_anchor": "Account Drawer",
            "preconditions": {"requires_form_open": True},
        }
        cascade = _resolve_cascade_preconditions("Account", field_meta)
        assert cascade["needs_form_open"] is True
        assert "container_anchor" in cascade["precondition_signals"]
        assert "requires_form_open" in cascade["precondition_signals"]

    # ── Task 7.2: container (component name) as the third form-open signal ──

    def test_form_open_fires_on_container_only(self) -> None:
        # Task 7断点 closure: container_anchor for /account fields is the
        # Drawer TITLE "Account" (extracted by fe_probe._DRAWER_TITLE_RE),
        # which contains neither "modal" nor "drawer". But the registry's
        # `container` field is the component name "AccountFormModal" — which
        # DOES contain "modal". With the Task 7.2 fix, the generator consults
        # `container` as a third signal, so needs_form_open=True even when
        # container_anchor is empty and preconditions is empty.
        field_meta = {
            "container_anchor": "",
            "container": "AccountFormModal",
            "preconditions": {},
        }
        cascade = _resolve_cascade_preconditions("Account", field_meta)
        assert cascade["needs_form_open"] is True
        # Signal name reflects that only the component name matched (not
        # the anchor) — "container", not "container_anchor".
        assert "container" in cascade["precondition_signals"]
        assert "container_anchor" not in cascade["precondition_signals"]
        assert cascade["container"] == "accountformmodal"

    def test_form_open_not_injected_for_non_modal_container(self) -> None:
        # Negative case: container "SearchPanel" does not contain "modal"
        # or "drawer" → needs_form_open stays False. This is the /account
        # SearchPanel field case (e.g. "Account Name" search box).
        # P-Fix-OpenerVsListField: the fixture carries the REAL field label
        # so the census gate also applies — "Account Name" is census-visible
        # on the Account base page, so the page-level distinct opener
        # ("Add Account") must NOT fire either (clicking it would hide the
        # search panel the next step fills).
        field_meta = {
            "label": "Account Name",
            "container_anchor": "",
            "container": "SearchPanel",
            "preconditions": {},
        }
        cascade = _resolve_cascade_preconditions("Account", field_meta)
        assert cascade["needs_form_open"] is False
        assert cascade["precondition_signals"] == []

    def test_row_selected_and_data_loaded_exposed(self) -> None:
        # requires_row_selected and requires_data_loaded are exposed for
        # future boundary-case injection (currently unused but plumbed
        # through so the signals are not lost).
        # P-Fix-RowSelectedVsOpener: a requires_row_selected field lives in
        # a table row — the page's distinct create-form opener (TestSuite
        # "New Test Case" ≠ submit "Save") must NOT fire for it.
        field_meta = {
            "container_anchor": "",
            "preconditions": {
                "requires_row_selected": True,
                "requires_data_loaded": True,
            },
        }
        cascade = _resolve_cascade_preconditions("TestSuite", field_meta)
        assert cascade["requires_row_selected"] is True
        assert cascade["requires_data_loaded"] is True
        assert "requires_row_selected" in cascade["precondition_signals"]
        assert "requires_data_loaded" in cascade["precondition_signals"]
        # Neither of these triggers needs_form_open (different concept).
        assert cascade["needs_form_open"] is False


# ── Task 3.1: ontology-driven field pre-filter at source ─────────────────

class TestFieldTypeSourcePreFilter:
    """Task 3.1 (now generalized to Task 8.1) of spec
    ``ontology-unify-cascade-and-bug-breakpoint-audit``.

    Non-text fields (date_range, select, checkbox, radio, switch) must be
    skipped at source via ``_get_field_meta`` BEFORE step generation,
    rather than post-hoc filtered after the descriptor is expanded into
    steps. Task 8.1 generalized this pre-filter from form_submit-only to
    ALL 4 USER_TASK_TYPES and deleted the old
    ``_boundary_field_matches_page`` wrapper function.

    These tests mock ``_PAGE_FORM_FIELDS_CACHE`` so the Task 8.1 unified
    pre-filter sees a controlled ``field_type`` per page and the
    observable behavior — case kept vs. case skipped — can be asserted
    independently of the real element_registry.json contents.
    """

    def test_non_text_field_skipped_at_source(self, monkeypatch) -> None:
        """A descriptor with field='date' on /suite where the registry
        reports field_type='date_range' must produce NO boundary case —
        date_range is not in _FILLABLE_FIELD_TYPES and is rejected at
        source by the Task 3.1 pre-filter (before step generation)."""
        import semantic_harness._60_generator.case_matrix_generators as cm

        # Mock the registry cache: Site page (route /suite) has a date_range
        # field (non-fillable) alongside a text field (fillable) so we can
        # also prove the fillable sibling is kept while the date is dropped.
        # P5 root-cause fix: page_name key is "Site" (matches intent_hints),
        # NOT "TestSuite" (which is the internal /testSuite route).
        monkeypatch.setattr(cm, "_PAGE_FORM_FIELDS_CACHE", {
            "Site": [
                {
                    "label": "date",
                    "field_type": "date_range",
                    "validators": [],
                    "container_anchor": "",
                },
                {
                    "label": "name",
                    "field_type": "text",
                    "validators": [],
                    "container_anchor": "",
                },
            ],
        })

        cases = cm._generate_boundary_expansion_cases()

        # No generated case may target a "date" field on Site.
        date_cases = [
            c for c in cases
            if c["page_name"] == "Site"
            and any(s.get("target") == "date" for s in c["steps"])
        ]
        assert not date_cases, (
            f"Task 3.1 source pre-filter failed: {len(date_cases)} "
            f"boundary cases target non-fillable 'date' field on "
            f"Site: {[c['case_id'] for c in date_cases[:3]]}"
        )

    def test_text_field_generated(self, monkeypatch) -> None:
        """A descriptor with field='name' on /account where the registry
        reports field_type='text' MUST produce boundary cases — text is
        in _FILLABLE_FIELD_TYPES and passes through the Task 3.1 source
        pre-filter unchanged."""
        import semantic_harness._60_generator.case_matrix_generators as cm

        monkeypatch.setattr(cm, "_PAGE_FORM_FIELDS_CACHE", {
            "Account": [
                {
                    "label": "name",
                    "field_type": "text",
                    # P-Fix-BoundaryEvidenceGate: evidence required so the
                    # fillable field survives the verify-text gate.
                    "error_messages": ["Name is required"],
                    "validators": [],
                    "container_anchor": "",
                },
            ],
        })

        cases = cm._generate_boundary_expansion_cases()

        name_cases = [
            c for c in cases
            if c["page_name"] == "Account"
            and any(s.get("target") == "name" for s in c["steps"])
        ]
        assert name_cases, (
            "Task 3.1 source pre-filter over-filtered: expected at least "
            "one boundary case targeting fillable 'name' field on "
            "Account, got 0"
        )
