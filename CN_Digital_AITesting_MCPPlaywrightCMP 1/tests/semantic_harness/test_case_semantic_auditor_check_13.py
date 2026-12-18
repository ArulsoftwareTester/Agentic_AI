"""Unit tests for Check 13: Routing Coverage (case_semantic_auditor).

Coverage:
    1. Covered tuple → pass
    2. Layer 1 gap (missing context) → fail
    3. Layer 2 gap (missing action) → fail
    4. Layer 3 gap (missing target_type) → warn (non-blocking)
    5. Matrix missing → fail (not skip)
    6. Matrix missing + --skip-routing-audit → bypass with WARNING
    7. All 4 contexts present in real matrix (regression guard)
    8. context='menu' auto-pass (Bug C) — menu navigation handled by
       dedicated navigate action, not routing matrix branch
    9. context='dialog' → 'modal' alias — codebase treats them as
       equivalent (source_probe.py:65-74)

Spec: harness-alignment-with-script-externalization-and-routing
Spec: framework-status-and-roadmap-consolidation (Bug C / Requirement:
      Routing Coverage Menu Context Auto-Pass)
"""
import pytest

from semantic_harness._99_audit.case_semantic_auditor import (
    _check_13_routing_coverage,
    _set_routing_matrix,
    _ROUTING_MATRIX_CACHE,
    _ROUTING_AUDIT_SKIPPED,
)


# ── Fixtures ───────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _reset_routing_cache():
    """Reset routing matrix cache before each test (isolation)."""
    _set_routing_matrix({}, skipped=False)
    yield
    _set_routing_matrix({}, skipped=False)


def _make_step(context: str = "", action: str = "", target_type: str = "") -> dict:
    """Build a synthetic step dict with intent_hint."""
    return {
        "action": f"Test {action} {target_type}",
        "intent_hint": {
            "context": context,
            "action": action,
            "target": {"type": target_type},
        },
    }


_SYNTHETIC_MATRIX = {
    "page": {
        "click": ["button", "menu_item", "link", "tab"],
        "navigate": ["menu_item"],
        "verify": ["text", "body"],
    },
    "modal": {
        "click": ["button"],
        "fill": ["input"],
    },
    "table": {
        "click": ["button", "cell"],
        "verify": ["cell", "row"],
    },
    "form": {
        "fill": ["input", "select"],
        "submit": ["button"],
    },
}


# ── Tests ──────────────────────────────────────────────────────────────────

class TestCheck13CoveredTuple:
    """Check 13 passes when tuple is in the matrix."""

    def test_covered_tuple_passes(self):
        """(page, click, button) in matrix → pass."""
        _set_routing_matrix(_SYNTHETIC_MATRIX)
        step = _make_step(context="page", action="click", target_type="button")
        passed, msg, is_warning = _check_13_routing_coverage(step)
        assert passed is True
        assert is_warning is False
        assert msg == ""

    def test_all_4_contexts_covered(self):
        """All 4 contexts have at least one covered tuple."""
        _set_routing_matrix(_SYNTHETIC_MATRIX)
        for ctx, actions in _SYNTHETIC_MATRIX.items():
            for act, types in actions.items():
                if types:
                    step = _make_step(context=ctx, action=act, target_type=types[0])
                    passed, msg, _ = _check_13_routing_coverage(step)
                    assert passed, f"Failed for ({ctx}, {act}, {types[0]}): {msg}"

    def test_empty_target_type_passes(self):
        """Empty target_type → pass (wildcard, no Layer 3 check)."""
        _set_routing_matrix(_SYNTHETIC_MATRIX)
        step = _make_step(context="page", action="click", target_type="")
        passed, _, _ = _check_13_routing_coverage(step)
        assert passed is True


class TestCheck13Layer1Gap:
    """Layer 1: context not in matrix → fail."""

    def test_layer1_gap_fails(self):
        """(sidebar, click, button) with sidebar not in matrix → fail."""
        _set_routing_matrix(_SYNTHETIC_MATRIX)
        step = _make_step(context="sidebar", action="click", target_type="button")
        passed, msg, is_warning = _check_13_routing_coverage(step)
        assert passed is False
        assert is_warning is False
        assert "Layer 1" in msg
        assert "sidebar" in msg

    def test_layer1_gap_lists_supported_contexts(self):
        """Error message includes list of supported contexts."""
        _set_routing_matrix(_SYNTHETIC_MATRIX)
        step = _make_step(context="drawer", action="click", target_type="button")
        _, msg, _ = _check_13_routing_coverage(step)
        assert "page" in msg
        assert "modal" in msg
        assert "table" in msg
        assert "form" in msg


class TestCheck13Layer2Gap:
    """Layer 2: action not in matrix[context] → fail."""

    def test_layer2_gap_fails(self):
        """(page, drag, row) with drag not in page → fail."""
        _set_routing_matrix(_SYNTHETIC_MATRIX)
        step = _make_step(context="page", action="drag", target_type="row")
        passed, msg, is_warning = _check_13_routing_coverage(step)
        assert passed is False
        assert is_warning is False
        assert "Layer 2" in msg
        assert "drag" in msg
        assert "page" in msg

    def test_layer2_gap_lists_supported_actions(self):
        """Error message includes list of supported actions for the context."""
        _set_routing_matrix(_SYNTHETIC_MATRIX)
        step = _make_step(context="table", action="drag", target_type="row")
        _, msg, _ = _check_13_routing_coverage(step)
        assert "click" in msg
        assert "verify" in msg


class TestCheck13Layer3Gap:
    """Layer 3: target_type not in matrix[context][action] → warn."""

    def test_layer3_gap_warns(self):
        """(page, click, tab) — but wait, tab IS in the matrix. Use 'slider'."""
        _set_routing_matrix(_SYNTHETIC_MATRIX)
        step = _make_step(context="page", action="click", target_type="slider")
        passed, msg, is_warning = _check_13_routing_coverage(step)
        assert passed is True
        assert is_warning is True
        assert "Layer 3" in msg
        assert "slider" in msg

    def test_layer3_gap_is_non_blocking(self):
        """Layer 3 gap returns passed=True (non-blocking)."""
        _set_routing_matrix(_SYNTHETIC_MATRIX)
        step = _make_step(context="modal", action="click", target_type="dropdown")
        passed, _, is_warning = _check_13_routing_coverage(step)
        assert passed is True
        assert is_warning is True


class TestCheck13MatrixMissing:
    """Matrix missing → fail (not skip-with-warning)."""

    def test_matrix_missing_fails(self):
        """No matrix loaded → fail with actionable message."""
        _set_routing_matrix({}, skipped=False)
        step = _make_step(context="page", action="click", target_type="button")
        passed, msg, is_warning = _check_13_routing_coverage(step)
        assert passed is False
        assert is_warning is False
        assert "missing" in msg.lower()
        assert "Stage 7.5" in msg

    def test_matrix_missing_mention_skip_flag(self):
        """Error message mentions --skip-routing-audit."""
        _set_routing_matrix({}, skipped=False)
        step = _make_step(context="page", action="click", target_type="button")
        _, msg, _ = _check_13_routing_coverage(step)
        assert "--skip-routing-audit" in msg


class TestCheck13SkipBypass:
    """--skip-routing-audit flag bypasses Check 13 with WARNING."""

    def test_skip_flag_bypasses_with_warning(self):
        """When skipped=True, Check 13 returns pass + warning."""
        _set_routing_matrix({}, skipped=True)
        step = _make_step(context="page", action="click", target_type="button")
        passed, msg, is_warning = _check_13_routing_coverage(step)
        assert passed is True
        assert is_warning is True
        assert "skipped" in msg.lower()

    def test_skip_flag_bypasses_even_with_gaps(self):
        """Skip flag bypasses even when tuple would normally fail."""
        _set_routing_matrix(_SYNTHETIC_MATRIX, skipped=True)
        step = _make_step(context="sidebar", action="drag", target_type="row")
        passed, _, is_warning = _check_13_routing_coverage(step)
        assert passed is True
        assert is_warning is True


class TestCheck13EmptyFields:
    """Edge cases: empty context/action/target_type."""

    def test_empty_context_passes(self):
        """Empty context → pass (no Layer 1 check, can't classify)."""
        _set_routing_matrix(_SYNTHETIC_MATRIX)
        step = _make_step(context="", action="click", target_type="button")
        passed, _, _ = _check_13_routing_coverage(step)
        assert passed is True

    def test_empty_action_passes(self):
        """Empty action → pass (no Layer 2 check, can't classify)."""
        _set_routing_matrix(_SYNTHETIC_MATRIX)
        step = _make_step(context="page", action="", target_type="button")
        passed, _, _ = _check_13_routing_coverage(step)
        assert passed is True


class TestCheck13MenuContextAutoPass:
    """Bug C fix: context='menu' auto-passes Layer 1.

    `menu` is a first-class context in the intent_hint schema
    (element_case_builder.py emits context='menu' for menu navigation).
    Menu navigation is handled by a dedicated `navigate` action and does
    NOT route through the IntentDirect routing matrix — so Check 13 must
    NOT flag it as a Layer 1 "context 'menu' not supported" gap.

    Spec: framework-status-and-roadmap-consolidation (Bug C / Requirement:
          Routing Coverage Menu Context Auto-Pass)
    """

    def test_menu_navigate_passes_without_menu_in_matrix(self):
        """The core Bug C scenario: matrix has page/modal/table/form but
        NO 'menu' key, yet a (menu, navigate, menu_item) step must pass."""
        # _SYNTHETIC_MATRIX has no 'menu' context — this is the real-world
        # shape that triggered "Layer 1 gap: context 'menu' not supported"
        _set_routing_matrix(_SYNTHETIC_MATRIX)
        step = _make_step(context="menu", action="navigate", target_type="menu_item")
        passed, msg, is_warning = _check_13_routing_coverage(step)
        assert passed is True
        assert is_warning is True
        # Must NOT be reported as a Layer 1 gap
        assert "Layer 1" not in msg
        assert "not supported" not in msg
        # Must mention the menu auto-pass rationale
        assert "menu" in msg.lower()
        assert "auto-pass" in msg.lower()

    def test_menu_auto_pass_returns_warning_not_failure(self):
        """Menu auto-pass is recorded as a WARNING (non-blocking), not a
        gap/failure — so the step is not counted as a routing coverage gap."""
        _set_routing_matrix(_SYNTHETIC_MATRIX)
        step = _make_step(context="menu", action="navigate", target_type="menu_item")
        passed, msg, is_warning = _check_13_routing_coverage(step)
        assert passed is True
        assert is_warning is True
        assert msg  # non-empty — auto-pass is recorded for audit trail

    def test_menu_auto_pass_gates_on_context_only(self):
        """Auto-pass fires for ANY action under context='menu', not just
        navigate — because the gate is the menu context (menu navigation
        does not use the routing matrix), not the action verb."""
        _set_routing_matrix(_SYNTHETIC_MATRIX)
        for act in ("navigate", "click", "select", ""):
            step = _make_step(context="menu", action=act, target_type="menu_item")
            passed, _, is_warning = _check_13_routing_coverage(step)
            assert passed is True, f"menu context should auto-pass for action={act!r}"
            assert is_warning is True

    def test_menu_auto_pass_with_empty_target_type(self):
        """Menu step with no target_type still auto-passes (target_type
        is irrelevant once context='menu' is recognized)."""
        _set_routing_matrix(_SYNTHETIC_MATRIX)
        step = _make_step(context="menu", action="navigate", target_type="")
        passed, _, is_warning = _check_13_routing_coverage(step)
        assert passed is True
        assert is_warning is True

    def test_menu_auto_pass_even_when_matrix_lacks_menu_key(self):
        """Explicitly assert matrix does not contain 'menu' — proving the
        pass is from the auto-pass branch, not a matrix lookup."""
        matrix_without_menu = {k: v for k, v in _SYNTHETIC_MATRIX.items() if k != "menu"}
        assert "menu" not in matrix_without_menu  # precondition
        _set_routing_matrix(matrix_without_menu)
        step = _make_step(context="menu", action="navigate", target_type="menu_item")
        passed, _, is_warning = _check_13_routing_coverage(step)
        assert passed is True
        assert is_warning is True

    def test_menu_auto_pass_with_empty_matrix_still_fails_matrix_missing(self):
        """If the matrix is ENTIRELY missing (Stage 7.5 didn't run), menu
        context does NOT auto-pass — the matrix-missing failure takes
        precedence (menu auto-pass only applies when a matrix exists but
        lacks the 'menu' key)."""
        _set_routing_matrix({}, skipped=False)
        step = _make_step(context="menu", action="navigate", target_type="menu_item")
        passed, msg, is_warning = _check_13_routing_coverage(step)
        assert passed is False
        assert is_warning is False
        assert "missing" in msg.lower()
        assert "Stage 7.5" in msg

    def test_menu_auto_pass_bypassed_by_skip_flag(self):
        """--skip-routing-audit takes precedence over menu auto-pass
        (skip is checked first and returns its own warning)."""
        _set_routing_matrix(_SYNTHETIC_MATRIX, skipped=True)
        step = _make_step(context="menu", action="navigate", target_type="menu_item")
        passed, msg, is_warning = _check_13_routing_coverage(step)
        assert passed is True
        assert is_warning is True
        assert "skipped" in msg.lower()
        # Skip warning, not the menu auto-pass message
        assert "auto-pass" not in msg.lower()


class TestCheck13MenuContextRegression:
    """Regression guard: non-menu contexts still behave as before after
    the menu auto-pass branch was added (Bug C fix must not weaken
    Layer 1/2/3 checks for page/modal/table/form)."""

    def test_non_menu_unknown_context_still_fails_layer1(self):
        """A non-menu context absent from the matrix (e.g. 'sidebar')
        still fails Layer 1 — menu is the ONLY auto-passed context."""
        _set_routing_matrix(_SYNTHETIC_MATRIX)
        step = _make_step(context="sidebar", action="click", target_type="button")
        passed, msg, is_warning = _check_13_routing_coverage(step)
        assert passed is False
        assert is_warning is False
        assert "Layer 1" in msg
        assert "sidebar" in msg

    def test_supported_contexts_unchanged(self):
        """All 4 supported contexts (page/modal/table/form) still pass for
        their covered tuples — the menu branch did not alter the matrix
        lookup path for non-menu contexts."""
        _set_routing_matrix(_SYNTHETIC_MATRIX)
        for ctx, actions in _SYNTHETIC_MATRIX.items():
            for act, types in actions.items():
                if types:
                    step = _make_step(context=ctx, action=act, target_type=types[0])
                    passed, msg, _ = _check_13_routing_coverage(step)
                    assert passed, f"Regression: ({ctx},{act},{types[0]}) failed: {msg}"

    def test_layer2_gap_still_fails_for_supported_context(self):
        """Layer 2 gap (missing action in a supported context) still
        fails — menu auto-pass did not weaken Layer 2 enforcement."""
        _set_routing_matrix(_SYNTHETIC_MATRIX)
        step = _make_step(context="page", action="drag", target_type="row")
        passed, msg, is_warning = _check_13_routing_coverage(step)
        assert passed is False
        assert is_warning is False
        assert "Layer 2" in msg


class TestCheck13DialogContextAlias:
    """context='dialog' is normalized to 'modal' before Layer 1.

    The codebase treats `dialog` and `modal` as equivalent
    (source_probe.py:65-74 uses `dialog` as the snapshot key for modals;
    pattern_selector.py:160 checks `type in ("dialog", "modal")`). The
    standardize LLM may emit context='dialog' for confirmation-dialog
    steps (e.g., "Click 'OK' button" in a delete-confirm dialog). The
    routing matrix uses `modal`, so `dialog` is aliased to `modal` and
    then flows through the normal Layer 1/2/3 checks — NOT auto-passed
    like `menu` (dialog uses a regular `click` action, not a dedicated
    action like `navigate`).

    Real-world trigger (runId=d205f3d91b2f): 2 cases had
    "Layer 1 gap: context 'dialog' not supported" — these are the
    delete-confirm dialog "Click 'OK' button" steps.
    """

    def test_dialog_click_passes_via_modal_alias(self):
        """The real-world scenario: dialog + click + empty target (the
        "Click 'OK' button" delete-confirm step) passes because dialog is
        aliased to modal, which has a `click` action in the matrix."""
        _set_routing_matrix(_SYNTHETIC_MATRIX)
        step = _make_step(context="dialog", action="click", target_type="")
        passed, msg, is_warning = _check_13_routing_coverage(step)
        assert passed is True
        # NOT a warning — dialog is routed through modal, not auto-passed.
        # It passes cleanly through Layer 1/2/3 like a regular modal step.
        assert is_warning is False
        assert msg == ""

    def test_dialog_click_with_button_target_passes(self):
        """dialog + click + button → passes (button is in modal.click)."""
        _set_routing_matrix(_SYNTHETIC_MATRIX)
        step = _make_step(context="dialog", action="click", target_type="button")
        passed, _, is_warning = _check_13_routing_coverage(step)
        assert passed is True
        assert is_warning is False

    def test_dialog_routes_through_modal_not_autopass(self):
        """dialog is NOT auto-passed (unlike menu) — it is routed through
        the modal matrix branch. Proof: a dialog step with an action NOT
        in modal's actions STILL FAILS Layer 2. If dialog were auto-passed,
        this would pass."""
        _set_routing_matrix(_SYNTHETIC_MATRIX)
        # 'drag' is not in modal's actions (modal has click, fill only)
        step = _make_step(context="dialog", action="drag", target_type="row")
        passed, msg, is_warning = _check_13_routing_coverage(step)
        assert passed is False
        assert is_warning is False
        # Error reports the NORMALIZED context (modal), proving the alias
        # routed the step through the modal branch.
        assert "Layer 2" in msg
        assert "modal" in msg
        assert "drag" in msg

    def test_dialog_fails_layer1_when_modal_absent(self):
        """If the matrix has NO 'modal' key, dialog fails Layer 1 (after
        normalization to modal) — proving dialog maps to modal, not to
        an auto-pass. This distinguishes dialog (alias) from menu (auto-pass:
        menu passes even without a 'menu' key in the matrix)."""
        matrix_no_modal = {k: v for k, v in _SYNTHETIC_MATRIX.items() if k != "modal"}
        assert "modal" not in matrix_no_modal  # precondition
        _set_routing_matrix(matrix_no_modal)
        step = _make_step(context="dialog", action="click", target_type="button")
        passed, msg, is_warning = _check_13_routing_coverage(step)
        assert passed is False
        assert is_warning is False
        assert "Layer 1" in msg
        # Reports normalized context 'modal' (not 'dialog')
        assert "modal" in msg

    def test_dialog_with_empty_matrix_still_fails_matrix_missing(self):
        """matrix-missing failure takes precedence over dialog→modal
        normalization (Stage 7.5 must run first)."""
        _set_routing_matrix({}, skipped=False)
        step = _make_step(context="dialog", action="click", target_type="button")
        passed, msg, is_warning = _check_13_routing_coverage(step)
        assert passed is False
        assert "missing" in msg.lower()
        assert "Stage 7.5" in msg

    def test_dialog_bypassed_by_skip_flag(self):
        """--skip-routing-audit takes precedence over dialog→modal alias."""
        _set_routing_matrix(_SYNTHETIC_MATRIX, skipped=True)
        step = _make_step(context="dialog", action="click", target_type="")
        passed, msg, is_warning = _check_13_routing_coverage(step)
        assert passed is True
        assert is_warning is True
        assert "skipped" in msg.lower()

    def test_real_matrix_shape_modal_click_empty(self):
        """The REAL routing matrix has modal.click = [] (empty
        target_types). A dialog step with empty target must still pass
        (Layer 3 skipped when target is empty, even if supported_types
        is also empty). This matches the production matrix shape."""
        real_shape_matrix = {
            "page": {"click": ["button"]},
            "modal": {"click": []},   # empty target_types — real shape
            "table": {"click": ["cell"]},
            "form": {"fill": []},
        }
        _set_routing_matrix(real_shape_matrix)
        # The exact real-world step: "Click 'OK' button", target={}
        step = _make_step(context="dialog", action="click", target_type="")
        passed, _, is_warning = _check_13_routing_coverage(step)
        assert passed is True
        assert is_warning is False
