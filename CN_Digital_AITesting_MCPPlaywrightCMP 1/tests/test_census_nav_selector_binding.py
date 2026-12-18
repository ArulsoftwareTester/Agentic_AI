"""Source-contract tests: census nav menu selector binding fix.

P-Fix-MenuSelectorListBinding + P-Fix-NavUrlSettle (2026-09-23, spec
assess-harness-strategic-goal-gap Task 2.1).

Root causes fixed in scripts/semantic_harness/_12_runtime_probe/census_probe.py:
  1. Appending ``:has-text("X")`` to the MENU_ITEM_SELECTORS comma list bound
     the pseudo to the LAST compound selector only (.nav-item), leaving
     .ant-menu-item/.MuiMenuItem-root unfiltered — .first always resolved to
     the first sidebar item ("Dashboard") regardless of the requested page.
     Every census navigation silently landed on the dashboard and all element
     visibility came back 0 (flow_tms rounds 1-2: 0/66 visible).
  2. The post-click URL was captured before the SPA router committed the
     route (round-3 evidence: every record held the previous page's route).

These tests are source-contract tests (same style as test_hover_action_support)
— they verify the fix stays in place and prevent regression.
"""
from pathlib import Path

CENSUS_SOURCE = (
    Path(__file__).resolve().parents[1]
    / "scripts" / "semantic_harness" / "_12_runtime_probe" / "census_probe.py"
).read_text(encoding="utf-8")


class TestMenuSelectorBindingFix:
    """The selector-list + :has-text() bug must never come back."""

    def test_no_has_text_appended_to_selector_list(self):
        assert 'MENU_ITEM_SELECTORS}:has-text' not in CENSUS_SOURCE, (
            "census_probe.py appends :has-text() to the MENU_ITEM_SELECTORS "
            "comma list again — the pseudo only binds to the last compound "
            "selector, so .first picks the first sidebar item for every page"
        )

    def test_menu_item_by_text_helper_exists(self):
        assert "def _menu_item_by_text(" in CENSUS_SOURCE, (
            "_menu_item_by_text helper missing — nav clicks must go through "
            "locator.filter(has_text=...) which applies to every selector in "
            "the MENU_ITEM_SELECTORS list"
        )

    def test_helper_uses_filter_has_text(self):
        helper_start = CENSUS_SOURCE.index("def _menu_item_by_text(")
        helper_body = CENSUS_SOURCE[helper_start:CENSUS_SOURCE.index(
            "async def", helper_start
        )]
        assert ".filter(has_text=" in helper_body
        assert "page.locator(MENU_ITEM_SELECTORS)" in helper_body

    def test_navigate_via_menu_routes_through_helper(self):
        # parent hover, dropdown child click, top-level click — 3 call sites.
        assert CENSUS_SOURCE.count("_menu_item_by_text(page,") >= 3


class TestNavUrlSettle:
    """Post-click URL capture must wait for the SPA router to commit."""

    def test_strategy1_waits_for_url_change(self):
        strategy1_start = CENSUS_SOURCE.index(
            "# Strategy 1: nav menu click (top-level or dropdown child)."
        )
        strategy1_body = CENSUS_SOURCE[
            strategy1_start:CENSUS_SOURCE.index("# Strategy 2:", strategy1_start)
        ]
        assert "wait_for_url" in strategy1_body, (
            "strategy 1 captures page.url without waiting for the SPA router "
            "to commit the route — URLs lag one page behind"
        )
        assert "P-Fix-NavUrlSettle" in strategy1_body
