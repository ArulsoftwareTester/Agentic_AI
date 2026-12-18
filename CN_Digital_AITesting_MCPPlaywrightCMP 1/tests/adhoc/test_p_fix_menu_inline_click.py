"""P-Fix-MenuInlineClick template tests (2026-09-24).

Evidence: flow SUT (flow_tms) sidebar is an AntD INLINE menu. Census probe
(census_probe.py MENU_ITEM_SELECTORS note, 61/61 confirmed): group triggers
are ``li.ant-menu-submenu`` / ``.ant-menu-submenu-title`` and leaf items
(``li.ant-menu-item``) render INVISIBLE until the trigger is CLICKED — hover
does not expand inline menus. The old ``_navigate_menu`` submenu-expansion
loop only hovered each trigger, so the candidate leaf visibility check always
saw zero visible items and the navigation ended with
"Menu item '...' not found in path '...'".

Fix under test: the flow page template's ``_navigate_menu`` submenu loop
clicks each trigger first (inline expansion) and falls back to hover
(element-ui flyout menus keep working).
"""
from pathlib import Path

TEMPLATE_PATH = (
    Path(__file__).resolve().parents[2]
    / "src" / "mcp_server" / "projects" / "flow" / "templates"
    / "page_template.py.tpl"
)


def _navigate_menu_body() -> str:
    """Return the source of the _navigate_menu helper from the template."""
    src = TEMPLATE_PATH.read_text(encoding="utf-8")
    start = src.find("async def _navigate_menu(")
    assert start != -1, "_navigate_menu helper not found in flow page template"
    # Body ends at the next top-level "async def" or "# Main execution" marker.
    end_markers = [
        src.find("\nasync def ", start + 1),
        src.find("\n# Main execution", start + 1),
    ]
    ends = [e for e in end_markers if e != -1]
    assert ends, "no end marker found after _navigate_menu"
    return src[start:min(ends)]


class TestSubmenuClickFirstExpansion:
    """The submenu-expansion loop must CLICK triggers before/instead of hover."""

    def test_fix_marker_present(self):
        assert "P-Fix-MenuInlineClick" in _navigate_menu_body()

    def test_submenu_triggers_selector_set(self):
        body = _navigate_menu_body()
        assert ".ant-menu-submenu-title" in body
        assert ".el-submenu__title" in body

    def test_click_precedes_hover_in_submenu_loop(self):
        body = _navigate_menu_body()
        # Within the _all_submenus loop, the click attempt must come before
        # the hover fallback.
        loop_start = body.find("_all_submenus = await page.locator(")
        assert loop_start != -1, "submenu expansion loop not found"
        loop_src = body[loop_start:]
        click_pos = loop_src.find("await _sm.click(")
        hover_pos = loop_src.find("await _sm.hover(")
        assert click_pos != -1, "submenu loop never clicks triggers (inline menus need click)"
        assert hover_pos != -1, "hover fallback missing (element-ui flyout support)"
        assert click_pos < hover_pos, "click must be attempted BEFORE hover fallback"

    def test_leaf_visibility_check_after_expansion(self):
        body = _navigate_menu_body()
        loop_start = body.find("_all_submenus = await page.locator(")
        loop_src = body[loop_start:]
        expand_pos = loop_src.find("await _sm.click(")
        vis_pos = loop_src.find("is_visible(timeout=1000)")
        assert vis_pos != -1, "leaf visibility check missing"
        assert expand_pos < vis_pos, "leaf visibility must be checked AFTER expansion"
