# Sample fixture — GOOD pattern: resolved_url is checked FIRST, then label clicks.
# Used by test_scan_resolved_url_position_fixture to assert exact line numbers.
# Keep this layout stable — tests reference line numbers explicitly.
def navigate_menu(menu_path, target=None):
    _resolved_url = target.get("resolved_url")
    if _resolved_url:
        return True, None
    _btn = page.get_by_role("button", name="X").first
    await _btn.click()
