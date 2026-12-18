"""Task 14: Unit tests for `_locate_in_card` dispatch-table behavior in
centrifuge_pricing page_template.py.tpl.

Verifies:
  1. Radio dispatch returns the correct locator (mock card with a radio button)
  2. Icon_button dispatch returns the correct locator
  3. Unknown element_type returns None (graceful fallback)
  4. count() > 0 fallback works for each type (is_visible=False but count>0)
  5. Existing switch signatures still work (no regression)

Approach: extract `_locate_in_card` AND the `ELEMENT_SIGNATURES` dict from
the .py.tpl via AST, exec them in a test namespace with a mock `page`, then
exercise the dispatch table with FakeLocator / FakePage mocks — same pattern
as test_button_locator_fallback.py.
"""
import ast
import sys
from pathlib import Path
from typing import Dict, List, Optional

import pytest

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

_TPL_PATH = (
    PROJECT_ROOT
    / "src"
    / "mcp_server"
    / "projects"
    / "centrifuge_pricing"
    / "templates"
    / "page_template.py.tpl"
)


# ---------------------------------------------------------------------------
# Test fixtures: minimal fake Playwright Locator + Page
# ---------------------------------------------------------------------------


class FakeLocator:
    """Fake Playwright Locator with configurable visibility and sub-locators.

    Tracks `count()` calls and `is_visible()` calls so tests can assert the
    count()>0 fallback path. Sub-locators are registered via `with_sub()`.
    """

    def __init__(self, selector: str = "", visible: bool = False, count_val: int = 0):
        self._selector = selector
        self._visible = visible
        self._count = count_val
        # Visible defaults to count_val>0 if not explicitly set
        if visible and count_val == 0:
            self._count = 1
        self._sub_locators: Dict[str, "FakeLocator"] = {}
        self.calls: List[str] = []

    @property
    def first(self) -> "FakeLocator":
        return self

    def with_sub(self, sub_selector: str, *, visible: bool = False, count_val: int = 0) -> "FakeLocator":
        """Register a sub-locator returned by `.locator(sub_selector)`."""
        sub = FakeLocator(sub_selector, visible=visible, count_val=count_val)
        self._sub_locators[sub_selector] = sub
        return sub

    def locator(self, selector: str, **kwargs) -> "FakeLocator":
        if selector in self._sub_locators:
            return self._sub_locators[selector]
        # Default: an invisible, count=0 locator (so dispatch falls through)
        return FakeLocator(selector, visible=False, count_val=0)

    async def is_visible(self, timeout: int = 5000) -> bool:
        self.calls.append(f"is_visible({timeout})")
        return self._visible

    async def count(self) -> int:
        self.calls.append("count()")
        return self._count

    def __repr__(self):
        return f"FakeLocator(sel={self._selector!r}, vis={self._visible}, cnt={self._count})"


class FakePage:
    """Fake Playwright Page that returns canned locators by selector."""

    def __init__(self):
        self._locator_registry: Dict[str, FakeLocator] = {}

    def register_locator(self, selector: str, *, visible: bool = False, count_val: int = 0) -> FakeLocator:
        loc = FakeLocator(selector, visible=visible, count_val=count_val)
        self._locator_registry[selector] = loc
        return loc

    def locator(self, selector: str, **kwargs) -> FakeLocator:
        if selector in self._locator_registry:
            return self._locator_registry[selector]
        return FakeLocator(selector, visible=False, count_val=0)


# ---------------------------------------------------------------------------
# Helpers: extract ELEMENT_SIGNATURES + _locate_in_card from the .py.tpl
# ---------------------------------------------------------------------------


def _extract_template_pieces(tpl_path: Path) -> str:
    """Extract the ELEMENT_SIGNATURES assignment and _locate_in_card function
    from the centrifuge_pricing page_template.py.tpl.

    Returns a single source string containing both, with placeholders
    ({FAST_TIMEOUT}) replaced, suitable for exec().
    """
    src = tpl_path.read_text(encoding="utf-8")
    src = src.replace("{FAST_TIMEOUT}", "5000")
    src = src.replace("{LOAD_TIMEOUT}", "10000")
    src = src.replace("{NAV_TIMEOUT}", "15000")
    tree = ast.parse(src)
    pieces: List[str] = []
    for node in tree.body:
        # ELEMENT_SIGNATURES = {...}
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "ELEMENT_SIGNATURES":
                    pieces.append(ast.get_source_segment(src, node))
                    break
        # async def _locate_in_card(...): ...
        if isinstance(node, ast.AsyncFunctionDef) and node.name == "_locate_in_card":
            pieces.append(ast.get_source_segment(src, node))
    if not pieces:
        raise ValueError("Could not find ELEMENT_SIGNATURES or _locate_in_card in template")
    return "\n\n\n".join(pieces)


def _make_locate_in_card(page: FakePage):
    """Compile the template pieces with a fake `page` injected and return
    the _locate_in_card async function."""
    src = _extract_template_pieces(_TPL_PATH)
    namespace: dict = {"page": page}
    exec(compile(src, "<test_locate_in_card>", "exec"), namespace)
    if "_locate_in_card" not in namespace:
        raise ValueError("_locate_in_card not defined after exec")
    if "ELEMENT_SIGNATURES" not in namespace:
        raise ValueError("ELEMENT_SIGNATURES not defined after exec")
    return namespace["_locate_in_card"], namespace["ELEMENT_SIGNATURES"]


# ---------------------------------------------------------------------------
# Test cases
# ---------------------------------------------------------------------------


class TestElementSignaturesTable:
    """Verify the ELEMENT_SIGNATURES dispatch table covers all 5 types
    mandated by the spec (Task 7 / Phase 1)."""

    def test_signatures_dict_has_all_5_control_types(self):
        """ELEMENT_SIGNATURES must have entries for switch, radio, checkbox,
        icon_button, slider (Phase 1 shadcn signatures)."""
        _, sigs = _make_locate_in_card(FakePage())
        expected = {"switch", "radio", "checkbox", "icon_button", "slider"}
        assert set(sigs.keys()) >= expected, (
            f"Missing signatures: {expected - set(sigs.keys())}; "
            f"got: {set(sigs.keys())}"
        )

    def test_each_signature_is_non_empty_list(self):
        """Each entry must be a non-empty list of CSS selector strings."""
        _, sigs = _make_locate_in_card(FakePage())
        for element_type, selectors in sigs.items():
            assert isinstance(selectors, list), f"{element_type}: must be a list"
            assert len(selectors) > 0, f"{element_type}: signature list is empty"
            for sel in selectors:
                assert isinstance(sel, str), f"{element_type}: selector {sel!r} must be str"

    def test_switch_signature_includes_shadcn_peer_pattern(self):
        """Switch must include the shadcn Switch CSS signature
        (button.peer.h-6.w-11) — this is the original Plan-B signature."""
        _, sigs = _make_locate_in_card(FakePage())
        switch_sigs = sigs["switch"]
        assert any("peer.h-6.w-11" in s.replace(" ", "") for s in switch_sigs), (
            f"shadcn Switch signature (button.peer.h-6.w-11) missing from switch: {switch_sigs}"
        )

    def test_radio_signature_includes_role_radio(self):
        """Radio must include `button[role="radio"]` (WAI-ARIA radio)."""
        _, sigs = _make_locate_in_card(FakePage())
        radio_sigs = sigs["radio"]
        assert any('role="radio"' in s or "role='radio'" in s for s in radio_sigs), (
            f"WAI-ARIA radio signature missing: {radio_sigs}"
        )

    def test_icon_button_signature_includes_lucide(self):
        """Icon_button must include `button:has(svg.lucide)` (shadcn icon
        button with lucide icon)."""
        _, sigs = _make_locate_in_card(FakePage())
        icon_sigs = sigs["icon_button"]
        assert any("svg.lucide" in s for s in icon_sigs), (
            f"lucide icon signature missing: {icon_sigs}"
        )


class TestRadioDispatch:
    """Test case 1: Radio dispatch returns correct locator."""

    @pytest.mark.asyncio
    async def test_radio_returns_visible_radio_button(self):
        """When card contains a visible button[role="radio"], dispatch
        returns it."""
        page = FakePage()
        card = page.register_locator("div.card:has(h3:has-text('QA'))", visible=True, count_val=1)
        radio_sel = 'button[role="radio"]'
        radio_loc = card.with_sub(radio_sel, visible=True, count_val=1)
        fn, _ = _make_locate_in_card(page)

        result = await fn("div.card:has(h3:has-text('QA'))", "radio")
        assert result is radio_loc, f"Expected radio locator, got {result}"

    @pytest.mark.asyncio
    async def test_radio_falls_through_first_signature_to_second(self):
        """If the first radio signature (button[role="radio"]) is invisible,
        the dispatch tries the second signature (button.peer.h-4.w-4)."""
        page = FakePage()
        card = page.register_locator("div.card", visible=True, count_val=1)
        # First signature: invisible, count=0 (fall through)
        card.with_sub('button[role="radio"]', visible=False, count_val=0)
        # Second signature: visible
        second_loc = card.with_sub("button.peer.h-4.w-4", visible=True, count_val=1)
        fn, _ = _make_locate_in_card(page)

        result = await fn("div.card", "radio")
        assert result is second_loc, f"Expected second-signature radio, got {result}"


class TestIconButtonDispatch:
    """Test case 2: Icon_button dispatch returns correct locator."""

    @pytest.mark.asyncio
    async def test_icon_button_returns_visible_lucide_button(self):
        """When card contains a visible button:has(svg.lucide), dispatch
        returns it."""
        page = FakePage()
        card = page.register_locator("div.card:has(h2:has-text('Actions'))", visible=True, count_val=1)
        icon_sel = "button:has(svg.lucide)"
        icon_loc = card.with_sub(icon_sel, visible=True, count_val=1)
        fn, _ = _make_locate_in_card(page)

        result = await fn("div.card:has(h2:has-text('Actions'))", "icon_button")
        assert result is icon_loc, f"Expected icon_button locator, got {result}"

    @pytest.mark.asyncio
    async def test_icon_button_falls_back_to_svg_only_button(self):
        """If button:has(svg.lucide) is invisible, fall back to
        button:has(svg):not(:has(text))."""
        page = FakePage()
        card = page.register_locator("div.card", visible=True, count_val=1)
        card.with_sub("button:has(svg.lucide)", visible=False, count_val=0)
        fallback_sel = "button:has(svg):not(:has(text))"
        fallback_loc = card.with_sub(fallback_sel, visible=True, count_val=1)
        fn, _ = _make_locate_in_card(page)

        result = await fn("div.card", "icon_button")
        assert result is fallback_loc, f"Expected fallback icon_button, got {result}"


class TestUnknownElementTypeReturnsNone:
    """Test case 3: Unknown element_type returns None (graceful fallback)."""

    @pytest.mark.asyncio
    async def test_unknown_element_type_returns_none(self):
        """When element_type is not in ELEMENT_SIGNATURES (e.g., 'tab'),
        _locate_in_card returns None — no KeyError."""
        page = FakePage()
        card = page.register_locator("div.card", visible=True, count_val=1)
        fn, _ = _make_locate_in_card(page)

        result = await fn("div.card", "tab")  # 'tab' not in ELEMENT_SIGNATURES
        assert result is None, f"Unknown element_type should return None, got {result}"

    @pytest.mark.asyncio
    async def test_unknown_element_type_does_not_raise(self):
        """Calling _locate_in_card with a random element_type must not raise
        — the dispatch table returns [] for unknown keys."""
        page = FakePage()
        page.register_locator("div.card", visible=True, count_val=1)
        fn, _ = _make_locate_in_card(page)

        # Should not raise
        for unknown in ("tab", "link", "dropdown", "nonexistent_type"):
            result = await fn("div.card", unknown)
            assert result is None

    @pytest.mark.asyncio
    async def test_empty_string_element_type_returns_none(self):
        """Empty string element_type returns None (defensive)."""
        page = FakePage()
        page.register_locator("div.card", visible=True, count_val=1)
        fn, _ = _make_locate_in_card(page)
        result = await fn("div.card", "")
        assert result is None


class TestCountFallback:
    """Test case 4: count() > 0 fallback works for each type.

    The function uses is_visible() first, then count()>0 as a fallback
    (mirrors the is_visible-misjudgment fix in _locate_page_button).
    """

    @pytest.mark.asyncio
    async def test_switch_count_fallback_when_is_visible_false(self):
        """Switch: when is_visible=False but count()>0, return the locator
        (is_visible false-negative on position:fixed containers)."""
        page = FakePage()
        card = page.register_locator("div.card", visible=True, count_val=1)
        switch_sel = "button.peer.h-6.w-11"
        # is_visible=False but count=1 → count fallback should fire
        switch_loc = card.with_sub(switch_sel, visible=False, count_val=1)
        fn, _ = _make_locate_in_card(page)

        result = await fn("div.card", "switch")
        assert result is switch_loc, (
            f"count()>0 fallback should return switch locator, got {result}"
        )
        # Verify both is_visible and count were called on the switch locator
        assert any("is_visible(" in c for c in switch_loc.calls), "is_visible was not called"
        assert any("count()" in c for c in switch_loc.calls), "count() fallback was not called"

    @pytest.mark.asyncio
    async def test_radio_count_fallback_when_is_visible_false(self):
        """Radio: count()>0 fallback fires when is_visible=False."""
        page = FakePage()
        card = page.register_locator("div.card", visible=True, count_val=1)
        radio_sel = 'button[role="radio"]'
        radio_loc = card.with_sub(radio_sel, visible=False, count_val=1)
        fn, _ = _make_locate_in_card(page)

        result = await fn("div.card", "radio")
        assert result is radio_loc
        assert any("count()" in c for c in radio_loc.calls)

    @pytest.mark.asyncio
    async def test_icon_button_count_fallback_when_is_visible_false(self):
        """Icon_button: count()>0 fallback fires when is_visible=False."""
        page = FakePage()
        card = page.register_locator("div.card", visible=True, count_val=1)
        icon_sel = "button:has(svg.lucide)"
        icon_loc = card.with_sub(icon_sel, visible=False, count_val=1)
        fn, _ = _make_locate_in_card(page)

        result = await fn("div.card", "icon_button")
        assert result is icon_loc
        assert any("count()" in c for c in icon_loc.calls)

    @pytest.mark.asyncio
    async def test_checkbox_count_fallback_when_is_visible_false(self):
        """Checkbox: count()>0 fallback fires when is_visible=False."""
        page = FakePage()
        card = page.register_locator("div.card", visible=True, count_val=1)
        cb_sel = 'button[role="checkbox"]'
        cb_loc = card.with_sub(cb_sel, visible=False, count_val=1)
        fn, _ = _make_locate_in_card(page)

        result = await fn("div.card", "checkbox")
        assert result is cb_loc
        assert any("count()" in c for c in cb_loc.calls)

    @pytest.mark.asyncio
    async def test_slider_count_fallback_when_is_visible_false(self):
        """Slider: count()>0 fallback fires when is_visible=False."""
        page = FakePage()
        card = page.register_locator("div.card", visible=True, count_val=1)
        slider_sel = 'span[role="slider"]'
        slider_loc = card.with_sub(slider_sel, visible=False, count_val=1)
        fn, _ = _make_locate_in_card(page)

        result = await fn("div.card", "slider")
        assert result is slider_loc
        assert any("count()" in c for c in slider_loc.calls)

    @pytest.mark.asyncio
    async def test_count_zero_does_not_fallback(self):
        """When is_visible=False AND count=0, the locator is NOT returned
        (dispatch tries the next signature)."""
        page = FakePage()
        card = page.register_locator("div.card", visible=True, count_val=1)
        # First sig: invisible + count=0 (fall through)
        card.with_sub("button.peer.h-6.w-11", visible=False, count_val=0)
        # Second sig: visible
        second_loc = card.with_sub('button[role="switch"]', visible=True, count_val=1)
        fn, _ = _make_locate_in_card(page)

        result = await fn("div.card", "switch")
        assert result is second_loc, (
            "Should fall through to next signature when is_visible=False AND count=0"
        )


class TestSwitchNoRegression:
    """Test case 5: Existing switch signatures still work (no regression)."""

    @pytest.mark.asyncio
    async def test_switch_returns_shadcn_peer_signature(self):
        """Switch dispatch must still return the shadcn Switch
        (button.peer.h-6.w-11) — the original Plan-B signature."""
        page = FakePage()
        card = page.register_locator(
            "div.rounded-lg:has(h3:has-text('QA'))", visible=True, count_val=1,
        )
        switch_sel = "button.peer.h-6.w-11"
        switch_loc = card.with_sub(switch_sel, visible=True, count_val=1)
        fn, _ = _make_locate_in_card(page)

        result = await fn("div.rounded-lg:has(h3:has-text('QA'))", "switch")
        assert result is switch_loc

    @pytest.mark.asyncio
    async def test_switch_returns_role_switch_signature(self):
        """Switch dispatch must also support the WAI-ARIA
        button[role='switch'] signature (priority 2)."""
        page = FakePage()
        card = page.register_locator("div.card", visible=True, count_val=1)
        # First sig invisible → fall through to role=switch
        card.with_sub("button.peer.h-6.w-11", visible=False, count_val=0)
        role_sel = 'button[role="switch"]'
        role_loc = card.with_sub(role_sel, visible=True, count_val=1)
        fn, _ = _make_locate_in_card(page)

        result = await fn("div.card", "switch")
        assert result is role_loc

    @pytest.mark.asyncio
    async def test_switch_with_qa_heading_card_selector(self):
        """Plan-B end-to-end: card_selector 'div.rounded-lg:has(h3:has-text(\"QA\"))'
        with a switch inside → returns the switch locator (no regression
        from the original Plan-B scenario)."""
        page = FakePage()
        card_selector = 'div.rounded-lg:has(h3:has-text("QA"))'
        card = page.register_locator(card_selector, visible=True, count_val=1)
        switch_loc = card.with_sub("button.peer.h-6.w-11", visible=True, count_val=1)
        fn, _ = _make_locate_in_card(page)

        result = await fn(card_selector, "switch", "QA")
        assert result is switch_loc


class TestEdgeCases:
    """Edge cases: empty card_selector, missing card, etc."""

    @pytest.mark.asyncio
    async def test_empty_card_selector_returns_none(self):
        """When card_selector is empty, returns None immediately."""
        page = FakePage()
        fn, _ = _make_locate_in_card(page)
        result = await fn("", "switch")
        assert result is None

    @pytest.mark.asyncio
    async def test_none_card_selector_returns_none(self):
        """When card_selector is None, returns None (falsy check)."""
        page = FakePage()
        fn, _ = _make_locate_in_card(page)
        result = await fn(None, "switch")
        assert result is None

    @pytest.mark.asyncio
    async def test_card_not_visible_and_count_zero_returns_none(self):
        """When the card itself is invisible AND has count=0, returns None
        (card not present on page)."""
        page = FakePage()
        page.register_locator("div.card", visible=False, count_val=0)
        fn, _ = _make_locate_in_card(page)
        result = await fn("div.card", "switch")
        assert result is None

    @pytest.mark.asyncio
    async def test_card_invisible_but_count_positive_proceeds(self):
        """When card is_visible=False but count>0 (is_visible false-negative
        on position:fixed containers), dispatch STILL proceeds to look for
        the target element inside the card."""
        page = FakePage()
        # Card invisible but count=1 → count fallback fires, dispatch proceeds
        card = page.register_locator("div.card", visible=False, count_val=1)
        switch_loc = card.with_sub("button.peer.h-6.w-11", visible=True, count_val=1)
        fn, _ = _make_locate_in_card(page)

        result = await fn("div.card", "switch")
        assert result is switch_loc, (
            "Card is_visible false-negative should not block dispatch"
        )

    @pytest.mark.asyncio
    async def test_no_matching_signature_returns_none(self):
        """When the card is visible but no signature matches (all invisible,
        all count=0), returns None."""
        page = FakePage()
        card = page.register_locator("div.card", visible=True, count_val=1)
        # All switch signatures invisible + count=0
        for sig in ["button.peer.h-6.w-11", 'button[role="switch"]', "button.peer.rounded-full"]:
            card.with_sub(sig, visible=False, count_val=0)
        fn, _ = _make_locate_in_card(page)

        result = await fn("div.card", "switch")
        assert result is None


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
