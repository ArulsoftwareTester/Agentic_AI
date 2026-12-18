# Sample fixture — BAD pattern: label clicks happen FIRST, resolved_url is
# checked LAST (the bug pattern observed in real page_template.py.tpl).
# Used by test_scan_resolved_url_position_fixture to assert exact line numbers.
# Keep this layout stable — tests reference line numbers explicitly.
def navigate_menu(menu_path, target=None):
    _btn = page.get_by_role("button", name="X").first
    if await _btn.count() > 0:
        await _btn.click()
    _submenu = page.get_by_text("Y").first
    await _submenu.hover(timeout=2000)
    _resolved_url = target.get("resolved_url")
    if _resolved_url:
        return True, None
