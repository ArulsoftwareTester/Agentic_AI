"""
Unit tests for button-label fuzzy-match self-healing (P-Fix-FuzzyButtonMatch).

Covers `_fuzzy_match_visible_button` and its wiring into `_locate_button` in
src/mcp_server/projects/testing_coworker/templates/form_template.py.tpl.

Background:
    - Test cases are LLM-generated with hallucinated short button labels
      (hint "Add" / "Save") while the real UI buttons are longer
      ("Add Account", "New Environment", "Confirm").
    - The exact-match cascade misses and the reverse probe scans form labels
      only, producing failures like:
        {"error": "Button 'Save' not found in form",
         "exploration_trail": [{"strategy": "reverse_probe_label", "found": 0,
                                "actual_label": null, "confidence": 0.0,
                                "candidates_tried": [{"strategy": "exhausted"}]}]}
    - Fix: after exact matching fails, enumerate visible buttons and accept the
      hint ONLY when it is a case-insensitive prefix/substring of EXACTLY ONE
      longer visible button text. Multiple candidates => keep the original
      failure path (never self-heal to an ambiguous target).

Test approach mirrors tests/test_button_locator_fallback.py: the template
functions are extracted via AST and compiled against fake Playwright objects,
so no real browser is needed.
"""
import ast
import asyncio
import sys
from pathlib import Path
from typing import List, Optional

import pytest

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

FORM_TPL = PROJECT_ROOT / "src" / "mcp_server" / "projects" / "testing_coworker" / "templates" / "form_template.py.tpl"

# Must stay in sync with the selector used by _fuzzy_match_visible_button
FUZZY_BUTTON_SELECTOR = ".ant-btn:visible, .ai-testing-btn:visible, .el-button:visible, button:visible"


# --- Fake Playwright objects --------------------------------------------------


class FakeButtonElement:
    """A single button element returned by FakeButtonCollection.nth(i)."""

    def __init__(self, text: str, visible: bool = True):
        self._text = text
        self._visible = visible

    async def is_visible(self, timeout: int = 1000) -> bool:
        return self._visible

    async def text_content(self) -> str:
        return self._text

    def __repr__(self):
        return f"<FakeButtonElement text={self._text!r} visible={self._visible}>"


class FakeButtonCollection:
    """Locator returned by root.locator(FUZZY_BUTTON_SELECTOR)."""

    def __init__(self, buttons: List[FakeButtonElement]):
        self._buttons = list(buttons)

    async def count(self) -> int:
        return len(self._buttons)

    def nth(self, index: int) -> FakeButtonElement:
        return self._buttons[index]


class FakeLocator:
    """Invisible fall-through locator: every count() == 0 so the exact-match
    priority chain in _locate_button keeps falling through."""

    def __init__(self, selector: str = ""):
        self._selector = selector

    @property
    def first(self) -> "FakeLocator":
        return self

    def locator(self, selector: str, **kwargs) -> "FakeLocator":
        return FakeLocator(selector)

    def get_by_role(self, role: str, name: Optional[str] = None, **kwargs) -> "FakeLocator":
        return FakeLocator(f"role={role}")

    def get_by_text(self, text: str, exact: bool = False, **kwargs) -> "FakeLocator":
        return FakeLocator(f"text={text}")

    def filter(self, **kwargs) -> "FakeLocator":
        return self

    async def count(self) -> int:
        return 0

    async def is_visible(self, timeout: int = 1000) -> bool:
        return False

    async def text_content(self) -> str:
        return ""


class FakeRoot:
    """Root scope (page or form) whose only interesting content is the list
    of visible buttons, exposed via the fuzzy enumeration selector."""

    def __init__(self, buttons: List[FakeButtonElement]):
        self._buttons = list(buttons)
        self.query_log: List[str] = []

    def locator(self, selector: str, **kwargs):
        self.query_log.append(selector)
        if selector == FUZZY_BUTTON_SELECTOR:
            return FakeButtonCollection(self._buttons)
        return FakeLocator(selector)

    def get_by_role(self, role: str, name: Optional[str] = None, **kwargs) -> FakeLocator:
        self.query_log.append(f"role={role}")
        return FakeLocator(f"role={role}")

    def get_by_text(self, text: str, exact: bool = False, **kwargs) -> FakeLocator:
        self.query_log.append(f"text={text}")
        return FakeLocator(f"text={text}")


# --- Template function loading -------------------------------------------------


def _load_template_functions():
    """Extract _fuzzy_match_visible_button + _locate_button from the template
    and compile them into a namespace with fake dependencies injected.

    Returns (locate_button, fuzzy_match, namespace).
    """
    src = FORM_TPL.read_text(encoding="utf-8")
    src = src.replace("{FAST_TIMEOUT}", "5000")
    src = src.replace("{LOAD_TIMEOUT}", "10000")
    src = src.replace("{NAV_TIMEOUT}", "15000")

    wanted = {"_fuzzy_match_visible_button", "_locate_button"}
    segments = []
    tree = ast.parse(src)
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in wanted:
            segments.append(ast.get_source_segment(src, node))
    assert len(segments) == 2, (
        f"Expected both _fuzzy_match_visible_button and _locate_button in "
        f"{FORM_TPL}, found {len(segments)}"
    )

    async def _fake_probe_actual_label(scope, original_label, expected_context="form"):
        # Mirrors the exhausted probe from real failure logs
        return {"actual_label": None, "confidence": 0.0, "trail": [{"strategy": "exhausted"}]}

    async def _resolve_label_from_candidates_stub(*args, **kwargs):
        return args[1] if len(args) > 1 else None

    page = FakeRoot([])  # replaced per-test via ns["page"]
    ns = {
        "page": page,
        "_asyncio": asyncio,
        "_candidate_labels": [],
        "_probe_actual_label": _fake_probe_actual_label,
        "_resolve_label_from_candidates": _resolve_label_from_candidates_stub,
        "_SEL": {
            "modal_content_visible": ".ant-modal-content:visible",
            "drawer_content_visible": ".ant-drawer-content:visible",
            "popover_content_visible": ".ant-popover-content:visible",
            "button": ".ant-btn",
            "picker": ".ant-picker",
            "select": ".ant-select",
            "radio_group": ".ant-radio-group",
            "checkbox_group": ".ant-checkbox-group",
        },
    }
    exec(compile("\n\n".join(segments), "<form_template_test>", "exec"), ns)
    return ns["_locate_button"], ns["_fuzzy_match_visible_button"], ns


def _buttons(*texts: str) -> List[FakeButtonElement]:
    return [FakeButtonElement(t) for t in texts]


# --- Direct helper tests --------------------------------------------------------


class TestFuzzyMatchVisibleButton:
    """Direct tests of _fuzzy_match_visible_button matching rules."""

    def _fuzzy(self):
        _, fuzzy, _ = _load_template_functions()
        return fuzzy

    @pytest.mark.asyncio
    async def test_unique_prefix_hit(self):
        """(a) 'Add' is a prefix of exactly one longer button -> match."""
        fuzzy = self._fuzzy()
        root = FakeRoot(_buttons("Delete", "Add Account"))
        trail = []
        result = await fuzzy(root, "Add", trail=trail)
        assert result is not None
        assert await result.text_content() == "Add Account"
        assert trail == [{
            "strategy": "fuzzy_match",
            "found": 1,
            "actual_label": "Add Account",
            "hint_label": "Add",
        }]

    @pytest.mark.asyncio
    async def test_multiple_candidates_rejected(self):
        """(b) 'Save' is a substring of two buttons ("Save As", "Save All")
        -> ambiguous, no match (exact "Save" would have matched earlier)."""
        fuzzy = self._fuzzy()
        root = FakeRoot(_buttons("Save As", "Save All"))
        trail = []
        result = await fuzzy(root, "Save", trail=trail)
        assert result is None
        assert trail == [], "Ambiguous candidates must not append a fuzzy_match entry"

    @pytest.mark.asyncio
    async def test_case_insensitive_match(self):
        """(c) 'add' matches "Add Account" case-insensitively."""
        fuzzy = self._fuzzy()
        root = FakeRoot(_buttons("Delete", "Add Account"))
        trail = []
        result = await fuzzy(root, "add", trail=trail)
        assert result is not None
        assert await result.text_content() == "Add Account"
        assert trail[0]["actual_label"] == "Add Account"
        assert trail[0]["hint_label"] == "add"

    @pytest.mark.asyncio
    async def test_no_match(self):
        """(d) 'Confirm' matches nothing -> None, empty trail."""
        fuzzy = self._fuzzy()
        root = FakeRoot(_buttons("Delete", "Add Account"))
        trail = []
        result = await fuzzy(root, "Confirm", trail=trail)
        assert result is None
        assert trail == []

    @pytest.mark.asyncio
    async def test_substring_non_prefix_match(self):
        """'Account' is a substring (not prefix) of exactly one button -> match."""
        fuzzy = self._fuzzy()
        root = FakeRoot(_buttons("Delete", "Add Account"))
        result = await fuzzy(root, "Account", trail=[])
        assert result is not None
        assert await result.text_content() == "Add Account"

    @pytest.mark.asyncio
    async def test_same_length_case_only_difference_rejected(self):
        """'add' vs "Add" — visible text is NOT longer than the hint, so even a
        case-only difference must not fuzzy-match (exact matching owns that)."""
        fuzzy = self._fuzzy()
        root = FakeRoot(_buttons("Add"))
        trail = []
        result = await fuzzy(root, "add", trail=trail)
        assert result is None
        assert trail == []

    @pytest.mark.asyncio
    async def test_hint_containing_text_rejected(self):
        """'Add Account Now' (hint longer than "Add Account") must NOT match —
        only hint ⊂ text is allowed, never text ⊂ hint."""
        fuzzy = self._fuzzy()
        root = FakeRoot(_buttons("Add Account"))
        result = await fuzzy(root, "Add Account Now", trail=[])
        assert result is None

    @pytest.mark.asyncio
    async def test_empty_hint_returns_none(self):
        fuzzy = self._fuzzy()
        root = FakeRoot(_buttons("Add Account"))
        assert await fuzzy(root, "", trail=[]) is None
        assert await fuzzy(root, None, trail=[]) is None

    @pytest.mark.asyncio
    async def test_trail_none_is_safe(self):
        """trail=None (recursive retry_with_actual_label call path) must not raise."""
        fuzzy = self._fuzzy()
        root = FakeRoot(_buttons("Delete", "Add Account"))
        result = await fuzzy(root, "Add", trail=None)
        assert result is not None


# --- Integration through _locate_button -----------------------------------------


class TestLocateButtonFuzzyFallback:
    """Verify the fuzzy fallback is wired into _locate_button AFTER the exact
    cascade and reverse probe, with a traceable exploration_trail entry."""

    def _setup(self, buttons: List[FakeButtonElement]):
        locate, fuzzy, ns = _load_template_functions()
        root = FakeRoot(buttons)
        ns["page"] = root  # form_type="page" -> _root = page
        return locate, root

    @pytest.mark.asyncio
    async def test_prefix_hint_heals_to_longer_button(self):
        """(a) hint 'Add' among ["Delete", "Add Account"] -> returns the
        "Add Account" button with a fuzzy_match trail entry."""
        locate, root = self._setup(_buttons("Delete", "Add Account"))
        trail = []
        result = await locate("page", root, "Add", trail=trail)
        assert result is not None, "Fuzzy fallback should heal 'Add' -> 'Add Account'"
        assert await result.text_content() == "Add Account"

        fuzzy_entries = [e for e in trail if e.get("strategy") == "fuzzy_match"]
        assert len(fuzzy_entries) == 1, f"Expected exactly one fuzzy_match entry: {trail}"
        assert fuzzy_entries[0] == {
            "strategy": "fuzzy_match",
            "found": 1,
            "actual_label": "Add Account",
            "hint_label": "Add",
        }
        # Traceability: the exhausted reverse probe must still precede fuzzy_match
        probe_idx = next(i for i, e in enumerate(trail) if e.get("strategy") == "reverse_probe_label")
        fuzzy_idx = trail.index(fuzzy_entries[0])
        assert probe_idx < fuzzy_idx, (
            f"reverse_probe_label (found=0) must be recorded before fuzzy_match: {trail}"
        )

    @pytest.mark.asyncio
    async def test_ambiguous_candidates_keep_failure_path(self):
        """(b) hint 'Save' with buttons ["Save As", "Save All"] -> ambiguous,
        _locate_button returns None (original failure path preserved)."""
        locate, root = self._setup(_buttons("Save As", "Save All"))
        trail = []
        result = await locate("page", root, "Save", trail=trail)
        assert result is None, "Ambiguous fuzzy candidates must NOT self-heal"
        assert not any(e.get("strategy") == "fuzzy_match" for e in trail), (
            f"No fuzzy_match entry expected on ambiguity: {trail}"
        )
        # Original failure trail (reverse probe exhausted) still intact
        assert any(e.get("strategy") == "reverse_probe_label" and e.get("found") == 0 for e in trail)

    @pytest.mark.asyncio
    async def test_case_insensitive_hint_heals(self):
        """(c) hint 'add' -> "Add Account" via case-insensitive prefix match."""
        locate, root = self._setup(_buttons("Delete", "Add Account"))
        trail = []
        result = await locate("page", root, "add", trail=trail)
        assert result is not None
        assert await result.text_content() == "Add Account"
        fuzzy_entries = [e for e in trail if e.get("strategy") == "fuzzy_match"]
        assert fuzzy_entries[0]["actual_label"] == "Add Account"
        assert fuzzy_entries[0]["hint_label"] == "add"

    @pytest.mark.asyncio
    async def test_no_candidate_returns_none(self):
        """(d) hint 'Confirm' among ["Delete", "Add Account"] -> None."""
        locate, root = self._setup(_buttons("Delete", "Add Account"))
        trail = []
        result = await locate("page", root, "Confirm", trail=trail)
        assert result is None
        assert not any(e.get("strategy") == "fuzzy_match" for e in trail)

    @pytest.mark.asyncio
    async def test_form_scoped_root_also_fuzzy_matches(self):
        """form_type="form" scopes _root to the form — fuzzy enumeration runs
        against the form's visible buttons (click path tries form first)."""
        locate, root = self._setup(_buttons("New Environment"))
        trail = []
        result = await locate("form", root, "New", trail=trail)
        assert result is not None
        assert await result.text_content() == "New Environment"
        assert any(e.get("strategy") == "fuzzy_match" for e in trail)

    @pytest.mark.asyncio
    async def test_no_buttons_on_page_returns_none(self):
        """Empty page -> fuzzy finds nothing, failure path unchanged."""
        locate, root = self._setup([])
        trail = []
        result = await locate("page", root, "Add", trail=trail)
        assert result is None
        assert not any(e.get("strategy") == "fuzzy_match" for e in trail)


# --- Source contract -------------------------------------------------------------


class TestSourceContract:
    """Guard the template source so the fix cannot be silently removed."""

    def test_locate_button_calls_fuzzy_helper_after_reverse_probe(self):
        src = FORM_TPL.read_text(encoding="utf-8")
        probe_pos = src.find('"strategy": "reverse_probe_label"')
        fuzzy_call_pos = src.find("await _fuzzy_match_visible_button(_root, button_text, trail=trail)")
        assert probe_pos > 0, "reverse_probe_label strategy missing from template"
        assert fuzzy_call_pos > 0, "_locate_button must call _fuzzy_match_visible_button"
        assert fuzzy_call_pos > probe_pos, "fuzzy fallback must run AFTER the reverse probe"

    def test_fuzzy_helper_appends_trail_entry(self):
        src = FORM_TPL.read_text(encoding="utf-8")
        assert '"strategy": "fuzzy_match"' in src
        assert '"hint_label": _hint' in src
        assert '"actual_label": _actual_text' in src

    def test_fuzzy_selector_enumerates_visible_buttons(self):
        src = FORM_TPL.read_text(encoding="utf-8")
        assert FUZZY_BUTTON_SELECTOR in src, (
            "Fuzzy enumeration selector changed — update FUZZY_BUTTON_SELECTOR in this test"
        )


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
