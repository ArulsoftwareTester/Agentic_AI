"""Task 9-fix2 unit tests: wall-case outcome-assertion rewrite.

Spec role-aware-case-execution-matrix-v2 §7 — a wall case's verdict must be
the explicit negative expectation (rejection = PASS, business success =
wall_broken). The scenario templates emit write-success verifies for wall and
privileged twins alike, which produced the Task 9 batch false signals:

  - P10 fuzzy toast verify matched the 403 ERROR toast  → wall false-passed
  - P2/P3 strict positive verifies failed when the wall HELD → false-failed

`_wall_negative_steps` rewrites the wall case's outcome asserts to
data-level rejection checks. Step shapes below are copied verbatim from the
DB evidence dump notes/dealforce/harness/task9_wall_details.txt.

Run (from CN_Digital_AITesting_MCPPlaywrightCMP/):
    python -m pytest tests/adhoc/test_wall_negative_steps.py -q
"""
from __future__ import annotations

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPTS = _REPO_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from semantic_harness._60_generator import case_generator_v2 as cgv


def _s(no: int, action: str, expectation: str = "") -> dict:
    return {"step_no": no, "action": action, "expectation": expectation}


# ── P10 add (Form Submit + Verify) — evidence case 1018172109341462528 ──────
P10_STEPS = [
    _s(1, "Click header menu '⚙️Configuration'"),
    _s(2, "Fill 'AutoTest-{timestamp}' into the input field with label or placeholder 'New client option…'"),
    _s(3, "Click 'Add Option' button"),
    _s(4, "Verify a success message or toast notification is displayed confirming the submission"),
    _s(5, "Verify the success message disappears after a short delay (toast auto-dismiss)"),
]

# ── P2 edit (Update Entity) — evidence case 1018172113573515264 ─────────────
P2_STEPS = [
    _s(1, "Click header menu '⚙️Configuration'"),
    _s(2, "Click 'Edit' button on the first row"),
    _s(3, "Fill 'updated_{timestamp}' into the input field with label or placeholder 'New client option…'"),
    _s(4, "Click 'Save' button"),
    _s(5, "Verify the row's 'Value' field equals 'updated_{timestamp}'"),
    _s(6, "Verify after refreshing the page that the row's 'Value' still equals 'updated_{timestamp}'"),
]

# ── P3 delete (Delete Entity) — evidence case 1018172117147062272 ───────────
P3_STEPS = [
    _s(1, "Click header menu '⚙️Configuration'"),
    _s(2, "Verify the table shows at least 1 row containing 'AutoTest-{timestamp}'"),
    _s(3, "Click 'first row' in the 'Value' column"),
    _s(4, "Click 'Delete' button on the first row"),
    _s(5, "Verify no row containing 'AutoTest-{timestamp}' appears in the table"),
]

# ── P19 error state — evidence case 1018172111744798720 (empty fill) ────────
P19_STEPS = [
    _s(1, "Click header menu '⚙️Configuration'"),
    _s(2, "Fill '' into the input field with label or placeholder 'New client option…' (intentionally empty)"),
    _s(3, "Verify 'Add Option' button is disabled"),
    _s(4, "Verify no success message or toast notification is displayed"),
    _s(5, "Verify 'Add Option' button is visible"),
]

# ── Teams P1 fallback steps — evidence case 1018186275720663040 ─────────────
TEAMS_STEPS = [
    _s(1, "Click header menu '👥 Teams'"),
    _s(2, "Click 'Add' button"),
    _s(3, "Verify 'Add' button is visible"),
    _s(4, "Verify 'Add' is still visible"),
]


class TestWallMarker:
    def test_p10_marker_from_fill(self):
        assert cgv._wall_marker(P10_STEPS) == "AutoTest-{timestamp}"

    def test_p2_marker_is_edit_value(self):
        assert cgv._wall_marker(P2_STEPS) == "updated_{timestamp}"

    def test_p3_marker_from_row_token(self):
        assert cgv._wall_marker(P3_STEPS) == "AutoTest-{timestamp}"

    def test_p19_has_no_marker(self):
        # P19's fill value is '' and its verify steps carry no timestamp
        # token — no write marker → nothing to invert.
        assert cgv._wall_marker(P19_STEPS) is None

    def test_teams_fallback_has_no_marker(self):
        assert cgv._wall_marker(TEAMS_STEPS) is None


class TestWallNegativeSteps:
    def test_p10_toast_success_becomes_negative_row_check(self):
        out = cgv._wall_negative_steps(P10_STEPS)
        actions = [s["action"] for s in out]
        assert (
            "Verify no row containing 'AutoTest-{timestamp}' appears in the table"
            in actions
        )
        # Fuzzy toast success verify must be gone.
        assert not any("success message or toast notification" in a for a in actions)

    def test_p10_toast_disappear_step_dropped(self):
        out = cgv._wall_negative_steps(P10_STEPS)
        assert not any("success message disappears" in s["action"] for s in out)
        # P10: 5 steps − 1 dropped = 4, renumbered 1..4 without gaps.
        assert [s["step_no"] for s in out] == [1, 2, 3, 4]

    def test_p2_row_equals_becomes_negative_row_check(self):
        out = cgv._wall_negative_steps(P2_STEPS)
        actions = [s["action"] for s in out]
        assert (
            "Verify no row containing 'updated_{timestamp}' appears in the table"
            in actions
        )
        assert not any("field equals" in a for a in actions)

    def test_p2_refresh_step_dropped(self):
        out = cgv._wall_negative_steps(P2_STEPS)
        assert not any("after refreshing the page" in s["action"] for s in out)
        # P2: 6 steps − 1 dropped = 5, renumbered 1..5 without gaps.
        assert [s["step_no"] for s in out] == [1, 2, 3, 4, 5]

    def test_p3_absence_assertion_flips_to_row_survives(self):
        out = cgv._wall_negative_steps(P3_STEPS)
        actions = [s["action"] for s in out]
        # The original step 5 asserted the PRIVILEGED outcome (row gone);
        # the wall rewrite must flip it to row-survives (delete rejected).
        assert actions[-1] == (
            "Verify the table shows at least 1 row containing 'AutoTest-{timestamp}'"
        )
        assert not any(
            a.startswith("Verify no row containing") for a in actions
        ), "P3 wall must not keep the positive-delete absence assertion"
        assert [s["step_no"] for s in out] == [1, 2, 3, 4, 5]

    def test_p19_unchanged(self):
        out = cgv._wall_negative_steps(P19_STEPS)
        assert out == P19_STEPS

    def test_teams_fallback_unchanged(self):
        out = cgv._wall_negative_steps(TEAMS_STEPS)
        assert out == TEAMS_STEPS

    def test_input_steps_not_mutated(self):
        import copy

        original = copy.deepcopy(P10_STEPS)
        cgv._wall_negative_steps(P10_STEPS)
        assert P10_STEPS == original

    def test_replacement_texts_match_runtime_keyword_contracts(self):
        """Both generated texts must hit the runtime recognition paths proven
        by DB evidence (Task 9 batch, case 1018172117147062272):

          - "Verify no row containing 'X' appears in the table" →
            harness_standardize emits {expected: false, target.text=X}
            (expected=false existence inversion); normalize_verify_intent's
            keyword inference tags it assertion_semantics=negative ("no row").
          - "Verify the table shows at least 1 row containing 'X'" → the
            generation-time parser rule (scenario_templates, row_count
            gte_1) fires, as it did for the P3 pre-condition step.
        """
        from semantic_harness._50_scenarios import scenario_templates

        neg_actions = [
            s["action"] for s in cgv._wall_negative_steps(P10_STEPS)
            if "no row containing" in s["action"]
        ]
        assert neg_actions, "P10 rewrite must emit the negative row check"
        for a in neg_actions:
            assert "no row" in a.lower(), (
                f"negative check must carry the 'no row' runtime keyword: {a!r}"
            )

        # P3 flip → row-survives text must hit the EXISTING gte_1 rule.
        p3_out = cgv._wall_negative_steps(P3_STEPS)
        hint = scenario_templates._derive_intent_hint_from_action(p3_out[-1]["action"])
        assert hint is not None, "row-survives text must hit the gte_1 parser rule"
        assert hint["assertion"] == {"operator": "row_count", "expected": "gte_1"}
        assert hint["value"] == "AutoTest-{timestamp}"


class TestBuildCaseDictGate:
    """The rewrite must fire for wall cases ONLY — the privileged twin keeps
    the original positive steps (the write SHOULD land under its role)."""

    def _build(self, params):
        return cgv._build_case_dict(
            "DictionaryPage", "P10", [dict(s) for s in P10_STEPS], params
        )

    def test_wall_case_steps_rewritten(self, monkeypatch):
        monkeypatch.setattr(cgv, "is_read_only_page", lambda page: True)
        assert "P10" in cgv.WRITE_SCENARIO_SIDS
        case = self._build(params={})
        assert case["role_handle"] == "role_wall"
        actions = [s["action"] for s in case["steps"]]
        assert any(
            a.startswith("Verify no row containing") for a in actions
        ), "wall case must carry the negative row check"

    def test_privileged_twin_keeps_positive_steps(self, monkeypatch):
        monkeypatch.setattr(cgv, "is_read_only_page", lambda page: True)
        case = self._build(params={"privileged_role": "Admin"})
        assert case["role_handle"] == "role_privileged"
        actions = [s["action"] for s in case["steps"]]
        assert any(
            "success message or toast notification" in a for a in actions
        ), "privileged twin must keep the original write-success verify"
        assert not any(
            a.startswith("Verify no row containing") for a in actions
        )

    def test_writable_page_case_untouched(self, monkeypatch):
        monkeypatch.setattr(cgv, "is_read_only_page", lambda page: False)
        case = self._build(params={})
        assert case["role_handle"] == ""
        actions = [s["action"] for s in case["steps"]]
        assert any(
            "success message or toast notification" in a for a in actions
        )
