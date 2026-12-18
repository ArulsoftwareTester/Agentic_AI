"""Live Playwright E2E test for the 3 retained DNA elements.

Verifies that project_selector, ok_button, and table_first_row_cell can be
located and interacted with on the real Testing Coworker SPA.

Run:
    cd CN_Digital_AITesting_MCPPlaywrightCMP
    .venv\\Scripts\\python.exe tests/test_dna_retained_elements_live.py

    # Or via pytest (static consistency test only, no browser needed):
    .venv\\Scripts\\python.exe -m pytest tests/test_dna_retained_elements_live.py::test_dna_yaml_locators_match_test_constants -v

Prerequisites:
    - Backend (port 5001), Frontend (port 5173) running
    - Database has at least one suite with test cases

DNA elements under test (from testing_coworker.yaml v2.0):
    1. project_selector       — L3_dropdown_chained (multi-step, no container, dynamic text)
    2. ok_button              — L1_container_anchor (modal-scoped, needs container anchor)
    3. table_first_row_cell   — L1_container_anchor (first data row in tbody)
"""
import os
import sys
import asyncio
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from playwright.async_api import async_playwright, Page, expect

# ── Test configuration ────────────────────────────────────────────────
BASE_URL = os.environ.get("TC_BASE_URL", "http://localhost:5173")
LOGIN_URL = f"{BASE_URL}/login"
USERNAME = os.environ.get("TC_USERNAME", "admin")
PASSWORD = os.environ.get("TC_PASSWORD", "123456")

SUITE_DETAIL_URL = os.environ.get(
    "TC_SUITE_URL",
    f"{BASE_URL}/suite/Detail/1009962449266413568"
    "?projectId=1001196378115809280"
    "&suiteId=1001226313748455424"
    "&environmentId=1001196424391565312"
    "&pageSize=10",
)

# ── DNA strategy locators (mirror testing_coworker.yaml v2.0) ──────────
PROJECT_SELECTOR_TRIGGER = 'button:has(.anticon-appstore-add):has(.anticon-caret-down)'
PROJECT_SELECTOR_MENU = '[role="menu"]'

OK_BUTTON_CONTAINER = '.ant-modal-wrap:not([style*="display: none"]) .ant-modal'
OK_BUTTON_CANDIDATES = ["OK", "确定", "Confirm", "Yes", "是", "确认", "Comfirm"]

TABLE_FIRST_ROW_CONTAINER = "tbody.ant-table-tbody"


# ════════════════════════════════════════════════════════════════════════
# Helpers
# ════════════════════════════════════════════════════════════════════════
async def login(page: Page) -> None:
    """Login to Testing Coworker SPA."""
    await page.goto(LOGIN_URL, wait_until="domcontentloaded")
    await page.wait_for_selector("#login_userName", state="visible", timeout=10000)
    await page.fill("#login_userName", USERNAME)
    await page.fill("#login_password", PASSWORD)
    await page.click('form.login-form button[type="submit"]')
    await page.wait_for_function(
        "() => !window.location.pathname.includes('/login')",
        timeout=15000,
    )
    # Sidebar wait is non-fatal (mirrors production testing_coworker_login.py)
    try:
        await page.wait_for_selector("aside.ant-layout-sider, .ant-menu", state="visible", timeout=10000)
    except Exception:
        pass


class TestResult:
    """Simple test result collector for standalone script mode."""
    # Prevent pytest from collecting this class as a test suite.
    __test__ = False
    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.skipped = 0
        self.details = []

    def ok(self, name: str, detail: str = ""):
        self.passed += 1
        self.details.append(f"  PASS  {name} {detail}")

    def fail(self, name: str, detail: str = ""):
        self.failed += 1
        self.details.append(f"  FAIL  {name} {detail}")

    def skip(self, name: str, detail: str = ""):
        self.skipped += 1
        self.details.append(f"  SKIP  {name} {detail}")

    def summary(self) -> str:
        total = self.passed + self.failed + self.skipped
        lines = self.details + [
            "",
            f"{'='*60}",
            f"Results: {total} total, {self.passed} passed, {self.failed} failed, {self.skipped} skipped",
        ]
        return "\n".join(lines)


# ════════════════════════════════════════════════════════════════════════
# Test 1: project_selector — L3_dropdown_chained
# ════════════════════════════════════════════════════════════════════════
async def test_project_selector(page: Page, r: TestResult):
    """DNA #1: project_selector trigger visible, dropdown opens, can select."""
    name = "project_selector"
    await page.goto(f"{BASE_URL}/home", wait_until="domcontentloaded")
    await page.wait_for_selector("header", state="visible", timeout=10000)

    # 1a: trigger visible
    trigger = page.locator(PROJECT_SELECTOR_TRIGGER).first
    try:
        await expect(trigger).to_be_visible(timeout=10000)
        r.ok(f"{name}.trigger_visible")
    except Exception as e:
        r.fail(f"{name}.trigger_visible", str(e)[:100])
        return

    # 1b: dropdown opens on click
    await trigger.click()
    menu = page.locator(PROJECT_SELECTOR_MENU)
    try:
        await expect(menu).to_be_visible(timeout=5000)
        menu_items = page.locator(f'{PROJECT_SELECTOR_MENU} [role="menuitem"]')
        count = await menu_items.count()
        if count > 0:
            r.ok(f"{name}.dropdown_opens", f"({count} items)")
        else:
            r.fail(f"{name}.dropdown_opens", "no menu items found")
    except Exception as e:
        r.fail(f"{name}.dropdown_opens", str(e)[:100])
        return

    # 1c: can select first item (non-destructive)
    first_item = page.locator(f'{PROJECT_SELECTOR_MENU} [role="menuitem"]').first
    await first_item.click()
    try:
        await expect(menu).to_be_hidden(timeout=5000)
        r.ok(f"{name}.select_item", "(menu closed)")
    except Exception as e:
        r.fail(f"{name}.select_item", str(e)[:100])


# ════════════════════════════════════════════════════════════════════════
# Test 2: table_first_row_cell — L1_container_anchor (positional)
# ════════════════════════════════════════════════════════════════════════
async def test_table_first_row(page: Page, r: TestResult):
    """DNA #3: table first row exists and is visible."""
    name = "table_first_row_cell"
    # Navigate to suite list page (always has a table after login).
    # The suite detail page requires project selection in SPA state,
    # which is complex to set up in headless mode. The suite list page
    # is sufficient to verify the DNA table_first_row_cell locator strategy.
    suite_list_url = f"{BASE_URL}/suite?projectId=1001196378115809280&environmentId=1001196424391565312&suiteId=1001226313748455424&page=1"
    await page.goto(suite_list_url, wait_until="networkidle")

    tbody = page.locator(TABLE_FIRST_ROW_CONTAINER)
    try:
        await expect(tbody).to_be_visible(timeout=20000)
    except Exception as e:
        # Check if this is an auth issue (SPA didn't render authenticated content)
        current_url = page.url
        token = await page.evaluate("window.localStorage.getItem('LOCALSTORAGE_USER')")
        if not token or token == "null":
            r.skip(
                f"{name}.container_visible",
                "(SPA auth token missing — run with TC_HEADLESS=0 and login manually)"
            )
        else:
            r.fail(f"{name}.container_visible", f"URL={current_url}, token present but no table")
        return

    rows = tbody.locator('tr[role="row"]')
    count = await rows.count()
    if count > 0:
        r.ok(f"{name}.rows_exist", f"({count} rows)")
    else:
        r.fail(f"{name}.rows_exist", "no data rows")
        return

    # First row visible
    first_row = rows.first
    try:
        await expect(first_row).to_be_visible(timeout=5000)
        r.ok(f"{name}.first_row_visible")
    except Exception as e:
        r.fail(f"{name}.first_row_visible", str(e)[:100])


# ════════════════════════════════════════════════════════════════════════
# Test 3: ok_button — L1_container_anchor (modal-scoped)
# ════════════════════════════════════════════════════════════════════════
async def test_ok_button(page: Page, r: TestResult):
    """DNA #2: OK button locatable within a modal; stale modals excluded."""
    name = "ok_button"

    # 3a: no active modal on page load (stale modal exclusion)
    suite_list_url = f"{BASE_URL}/suite?projectId=1001196378115809280&environmentId=1001196424391565312&suiteId=1001226313748455424&page=1"
    await page.goto(suite_list_url, wait_until="networkidle")
    try:
        await page.wait_for_selector(TABLE_FIRST_ROW_CONTAINER, state="visible", timeout=15000)
    except Exception as e:
        token = await page.evaluate("window.localStorage.getItem('LOCALSTORAGE_USER')")
        if not token or token == "null":
            r.skip(f"{name}.page_load", "(SPA auth token missing — same as table test)")
        else:
            r.fail(f"{name}.page_load", f"tbody not found: {str(e)[:80]}")
        return

    active_modals = page.locator(OK_BUTTON_CONTAINER)
    initial_count = await active_modals.count()
    if initial_count == 0:
        r.ok(f"{name}.no_stale_modals")
    else:
        r.fail(f"{name}.no_stale_modals", f"found {initial_count} active modals")

    # 3b: find a modal trigger in the first row
    first_row = page.locator(f'{TABLE_FIRST_ROW_CONTAINER} tr[role="row"]').first
    action_buttons = first_row.locator(
        'button:has-text("Complete"), '
        'button:has-text("Reset"), '
        'button:has-text("Delete"), '
        'button:has-text("Edit"), '
        'button:has-text("Detail")'
    )
    btn_count = await action_buttons.count()
    if btn_count == 0:
        r.skip(f"{name}.in_modal", "no action button found in first row")
        return

    await action_buttons.first.click()

    # Wait for modal to appear
    try:
        await page.wait_for_selector(
            '.ant-modal-wrap:not([style*="display: none"])',
            state="visible",
            timeout=5000,
        )
    except Exception:
        r.skip(f"{name}.in_modal", "action button did not open a modal")
        return

    # Locate OK button within active modal container
    modal_container = page.locator(OK_BUTTON_CONTAINER)
    await expect(modal_container).to_be_visible(timeout=5000)

    ok_button_found = False
    for label in OK_BUTTON_CANDIDATES:
        ok_btn = modal_container.locator(f'button:has-text("{label}")')
        count = await ok_btn.count()
        if count > 0:
            ok_button_found = True
            await expect(ok_btn.first).to_be_visible(timeout=2000)
            r.ok(f"{name}.in_modal", f"(label='{label}')")

            # Close safely
            cancel_btn = modal_container.locator('button:has-text("Cancel"), button:has-text("取消")')
            cancel_count = await cancel_btn.count()
            if cancel_count > 0:
                await cancel_btn.first.click()
            else:
                await page.keyboard.press("Escape")
            break

    if not ok_button_found:
        r.fail(f"{name}.in_modal", f"none of {OK_BUTTON_CANDIDATES} found")


# ════════════════════════════════════════════════════════════════════════
# Test 4: YAML ↔ locator consistency (static, no browser)
# ════════════════════════════════════════════════════════════════════════
def test_dna_yaml_locators_match_test_constants(r: TestResult):
    """Verify locator constants match the DNA YAML."""
    import yaml

    name = "yaml_consistency"
    yaml_path = (
        PROJECT_ROOT / "scripts" / "semantic_harness" / "_00_config"
        / "element_dna" / "testing_coworker.yaml"
    )
    with open(yaml_path, encoding="utf-8") as f:
        doc = yaml.safe_load(f)

    elements = {e["id"]: e for e in doc["elements"]}

    checks = [
        ("project_selector" in elements, "project_selector missing from YAML"),
        ("ok_button" in elements, "ok_button missing from YAML"),
        ("table_first_row_cell" in elements, "table_first_row_cell missing from YAML"),
        (len(elements) == 3, f"expected 3 elements, got {len(elements)}: {list(elements.keys())}"),
    ]

    # project_selector strategy
    if "project_selector" in elements:
        ps = elements["project_selector"]["localization_strategies"][0]
        ps_p = ps["params"]
        checks += [
            (ps["strategy_ref"] == "L3_dropdown_chained", "ps strategy_ref mismatch"),
            (ps_p["trigger_selector"] == PROJECT_SELECTOR_TRIGGER, "ps trigger_selector mismatch"),
            (ps_p["menu_selector"] == PROJECT_SELECTOR_MENU, "ps menu_selector mismatch"),
        ]

    # ok_button strategy
    if "ok_button" in elements:
        ok = elements["ok_button"]["localization_strategies"][0]
        ok_p = ok["params"]
        checks += [
            (ok["strategy_ref"] == "L1_container_anchor", "ok strategy_ref mismatch"),
            (ok_p["container_selector"] == OK_BUTTON_CONTAINER, "ok container_selector mismatch"),
            (set(ok_p.get("candidate_labels", [])) == set(OK_BUTTON_CANDIDATES), "ok candidate_labels mismatch"),
        ]

    # table_first_row_cell strategy
    if "table_first_row_cell" in elements:
        tfr = elements["table_first_row_cell"]["localization_strategies"][0]
        tfr_p = tfr["params"]
        checks += [
            (tfr["strategy_ref"] == "L1_container_anchor", "tfr strategy_ref mismatch"),
            (tfr_p["container_selector"] == TABLE_FIRST_ROW_CONTAINER, "tfr container_selector mismatch"),
            (tfr_p.get("positional") == "first", "tfr positional != 'first'"),
        ]

    failed = [msg for cond, msg in checks if not cond]
    if failed:
        r.fail(name, "; ".join(failed))
    else:
        r.ok(name, "(all 3 elements + strategies match)")


# ════════════════════════════════════════════════════════════════════════
# Main runner
# ════════════════════════════════════════════════════════════════════════
async def main():
    print("=" * 60)
    print("DNA Retained Elements — Live Playwright E2E Test")
    print("=" * 60)

    r = TestResult()

    # Static consistency test (no browser needed)
    test_dna_yaml_locators_match_test_constants(r)

    # Live browser tests
    headless = os.environ.get("TC_HEADLESS", "1") != "0"
    print(f"\nLaunching browser (headless={headless})...")
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=headless)
        context = await browser.new_context(
            viewport={"width": 1440, "height": 900},
            locale="en-US",
        )
        page = await context.new_page()

        print("Logging in...")
        await login(page)
        print(f"Logged in. URL: {page.url}")

        # Test 1: project_selector — this also selects the project in SPA
        # global state, which is required for suite detail page to render.
        print("\nRunning tests...")
        await test_project_selector(page, r)

        # Tests 2 & 3: must run AFTER project_selector test, because the SPA
        # needs a project to be selected in global state before the suite
        # detail page renders its table content.
        await test_table_first_row(page, r)
        await test_ok_button(page, r)

        await context.close()
        await browser.close()

    print()
    print(r.summary())


if __name__ == "__main__":
    asyncio.run(main())
