"""P3-CustomControlSupport regression tests (dealforce page_template fill).

Root cause (dealforce 2026-09-04, 5 NewDeal P19 precheck failures):
  the fill branch only understood input/textarea. The NewDeal intake form
  uses 3 custom-control families the probe missed:
    - shadcn/Radix select triggers  ('Client Tier *', 'Geography *',
      'Practice / Modality *' → <button role="combobox">)
    - a date input                  ('RFP Deadline *' → placeholder yyyy/mm/dd)
    - an async search combobox      ('Account / Client *' → "Search client accounts…")
  All five failed with "Input for '...' not found".

Fix (spec MCPPlaywright-Harness-Button-Chain-And-Drift-Spec P3):
  1. Label-sibling probe extended to select[1] + button[@role='combobox'][1]
     (xpath UNION, document order) + a wrapped-control fallback probing only
     the FIRST following sibling's descendants.
  2. Control-family dispatch after location:
     native <select>  → select_option(label=…)
     button[role=combobox] → click trigger → wait [role=listbox] → click option
     date input (placeholder yyyy… / type=date) → fill + Enter
     search combobox (placeholder *search*) → fill → wait options → click
     match / first option / Enter fallback.

These are source-contract tests: build the fill code through
DealforcePageExecutor and assert the generated code carries each strategy
(same pattern as TestTemplateFillStrategies in
test_p_fix_opener_vs_list_field.py — no browser required).

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    python -m pytest tests/adhoc/test_p3_custom_control_fill.py -v --tb=short
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
for p in (str(_REPO_ROOT), str(_REPO_ROOT / "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

from src.mcp_server.projects.dealforce.page_executor import (  # noqa: E402
    DealforcePageExecutor,
)


def _build_fill(label: str) -> str:
    hint = {
        "action": "fill",
        "target": {
            "type": "input",
            "semantic_locator": {"label": label},
            "value": "Tier 1",
        },
    }
    return DealforcePageExecutor.build("fill", json.dumps(hint, ensure_ascii=False))


def _build_fill_value(label: str, value) -> str:
    """Build fill code with an explicit value (P19 error-state uses '')."""
    hint = {
        "action": "fill",
        "target": {
            "type": "input",
            "semantic_locator": {"label": label},
            "value": value,
        },
    }
    return DealforcePageExecutor.build("fill", json.dumps(hint, ensure_ascii=False))


def _build_clear(label: str) -> str:
    hint = {
        "action": "clear",
        "target": {
            "type": "input",
            "semantic_locator": {"label": label},
        },
    }
    return DealforcePageExecutor.build("clear", json.dumps(hint, ensure_ascii=False))


# ─────────────────────────────────────────────────────────────────────────────
# 1. Location: sibling probe extension + wrapped fallback
# ─────────────────────────────────────────────────────────────────────────────


class TestLocationProbe:
    def test_sibling_probe_includes_native_select(self):
        code = _build_fill("client tier *")
        assert "following-sibling::select[1]" in code

    def test_sibling_probe_includes_combobox_trigger(self):
        code = _build_fill("geography *")
        assert "following-sibling::button[@role='combobox'][1]" in code

    def test_wrapped_control_fallback_probes_first_sibling_only(self):
        """'RFP Deadline *' style <label/> + <div><input/></div> — probe only
        following-sibling::*[1] descendants, never later siblings."""
        code = _build_fill("rfp deadline *")
        assert "following-sibling::*[1]//input[1]" in code
        assert "following-sibling::*[1]//button[@role='combobox'][1]" in code

    def test_existing_input_sibling_strategy_preserved(self):
        """P-Fix-LabelSiblingInput (2026-09-03) regression — plain text inputs
        still located via the sibling probe."""
        code = _build_fill("opportunity name *")
        assert "following-sibling::input[1]" in code

    def test_validated_placeholder_fallback_preserved(self):
        """P-Fix-UnvalidatedPlaceholderFallback regression marker intact."""
        code = _build_fill("search rfp name…")
        assert "P-Fix-UnvalidatedPlaceholderFallback" in code


# ─────────────────────────────────────────────────────────────────────────────
# 1b. Empty-value no-op (P19 error-state semantics, 2026-09-04 re-precheck
#     evidence: "Select option '' not found" ×3 + readonly date fill timeout)
# ─────────────────────────────────────────────────────────────────────────────


class TestEmptyValueNoop:
    def test_empty_value_custom_control_noop_branch_exists(self):
        """value='' on select/combobox/date/search controls must short-circuit
        to a passed no-op BEFORE any select_option/click/fill call."""
        code = _build_fill_value("client tier *", "")
        assert "P3-EmptyValueNoop" in code
        assert '"via": "custom_control_empty_noop"' in code

    def test_empty_noop_guards_all_four_custom_families(self):
        """The _is_custom_ctrl union covers native select, combobox trigger,
        date input, and search combobox."""
        code = _build_fill_value("rfp deadline *", "")
        assert "_is_custom_ctrl = (" in code
        for fragment in (
            '_ctrl_tag == "select"',
            "_ctrl_tag == \"button\" and _ctrl_role == \"combobox\"",
            "_is_date_input",
            "_is_search_combobox",
        ):
            assert fragment in code

    def test_plain_text_input_not_gated_by_noop(self):
        """Plain text inputs keep fill('') semantics — the noop must only
        fire for custom controls, not unconditionally on empty values."""
        code = _build_fill_value("opportunity name *", "")
        assert 'if _is_custom_ctrl and not ((_value or "")).strip():' in code


# ─────────────────────────────────────────────────────────────────────────────
# 1c. Non-empty value robustness (P3-PartialOptionMatch, P3-ReadonlyDateFallback)
# ─────────────────────────────────────────────────────────────────────────────


class TestNonEmptyValueFallbacks:
    def test_native_select_partial_match_then_first_option(self):
        """Exact select_option(label) miss → case-insensitive contains match
        → first option (mirrors the shadcn branch fallback policy)."""
        code = _build_fill("client tier *")
        assert "P3-PartialOptionMatch" in code
        assert 'select_option(index=_pick_idx)' in code

    def test_date_input_has_readonly_calendar_fallback(self):
        """fill() on the readonly date input times out waiting for editable —
        fall back to click + day-cell click with a BOUNDED fill timeout."""
        code = _build_fill("rfp deadline *")
        assert "P3-ReadonlyDateFallback" in code
        assert '_via = "date_input_calendar"' in code
        # bounded fill so the readonly failure surfaces in seconds, not 30s
        assert 'await _input.fill(_value or "", timeout=' in code


# ─────────────────────────────────────────────────────────────────────────────
# 2. Dispatch: one branch per control family
# ─────────────────────────────────────────────────────────────────────────────


class TestControlFamilyDispatch:
    def test_native_select_branch_uses_select_option(self):
        code = _build_fill("region *")
        assert "select_option(label=_value)" in code
        assert '"via": "native_select"' in code

    def test_custom_select_branch_opens_listbox(self):
        """shadcn/Radix: click trigger → wait [role='listbox'] → click option
        by text, first option as fallback."""
        code = _build_fill("client tier *")
        assert "[role='listbox']" in code
        assert "[role='option']:has-text" in code
        assert '"via": "custom_select"' in code

    def test_date_branch_fills_and_presses_enter(self):
        code = _build_fill("rfp deadline *")
        assert '"yyyy" in _ph_txt' in code
        assert '_via = "date_input"' in code
        assert 'page.keyboard.press("Enter")' in code

    def test_search_combobox_branch_clicks_option_with_fallbacks(self):
        code = _build_fill("account / client *")
        assert '"search" in _ph_txt' in code
        assert "[role='option']:visible" in code
        assert "search_combobox_option" in code
        assert "search_combobox_enter" in code

    def test_plain_input_path_unchanged(self):
        """Plain text inputs keep the original fill + before/after snapshot
        return (no via field)."""
        code = _build_fill("opportunity name *")
        assert 'await _input.fill(_value or "")' in code
        # the plain return has no "via" key
        assert '"value": _value, "captured_value": _value}' in code


# ─────────────────────────────────────────────────────────────────────────────
# 3. Regression: clear branch untouched by P3
# ─────────────────────────────────────────────────────────────────────────────


class TestClearRegression:
    def test_clear_keeps_original_sibling_probe_only(self):
        """P3 targets the fill branch; clear keeps the original
        input/textarea-only sibling probe (clearing a select trigger is not a
        supported semantic). The built ACTION_BLOCK is a standalone fragment
        (first line normalized), so assert on the fragment itself."""
        code = _build_clear("opportunity name *")
        assert "following-sibling::input[1]" in code
        # The clear fragment must NOT carry any P3 dispatch markers.
        assert "P3-CustomControlSupport" not in code
        assert "select_option(" not in code
        assert "[role='listbox']" not in code


# ─────────────────────────────────────────────────────────────────────────────
# 4. Generated code is valid Python
# ─────────────────────────────────────────────────────────────────────────────


class TestGeneratedCodeCompiles:
    def test_fill_code_compiles(self):
        """The rendered sample code (timeouts substituted) must be valid
        Python — catches f-string/quote breakage in the template edits. The
        sample code is a top-level-await fragment (the executor wraps it in an
        async def at runtime), so indent it inside an async wrapper before
        compiling."""
        code = _build_fill("client tier *")
        # {FAST_TIMEOUT}/{LOAD_TIMEOUT} are template placeholders substituted
        # at build time; verify they were all replaced.
        assert "{FAST_TIMEOUT}" not in code
        assert "{LOAD_TIMEOUT}" not in code
        indented = "\n".join(
            ("    " + line) if line.strip() else line for line in code.split("\n")
        )
        compile(f"async def _t():\n{indented}", "<dealforce-fill>", "exec")
