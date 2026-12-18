"""P-NavUrlWait unit tests: navigate-intent URL-change wait before after-snapshot.

Evidence base: 4x P17 "Click header menu 'Test Suite'" cases failed Step2 with
NAV_URL_UNCHANGED in the 7-way concurrent batch (2026-08-30 09:03-09:04) while
the same case passes single-run — async SPA route change landed after the
after-snapshot sampled the OLD url.
"""
import re
import unittest
from pathlib import Path

PM = Path(__file__).resolve().parents[2] / "src" / "playwright_server" / "playwright_manager.py"


class TestNavUrlWait(unittest.TestCase):
    """Validate P-NavUrlWait block in playwright_manager.py (source-level assertions)."""

    @classmethod
    def setUpClass(cls):
        cls.content = PM.read_text(encoding="utf-8")

    def test_nav_url_wait_block_exists(self):
        """P-NavUrlWait block present before after-snapshot capture."""
        self.assertIn("P-NavUrlWait", self.content)
        idx_wait = self.content.find("_NAV_URL_WAIT_TIMEOUT_S")
        idx_snapshot = self.content.find(
            "_l1_snapshot_after = await self._side_effect_detector.capture_snapshot"
        )
        self.assertGreater(idx_wait, -1, "timeout constant not found")
        self.assertGreater(idx_snapshot, -1, "after-snapshot capture not found")
        self.assertLess(
            idx_wait, idx_snapshot,
            "URL wait must run BEFORE the after-snapshot is captured"
        )

    def test_timeout_is_5s_named_constant(self):
        """Bounded wait uses named constant 5.0s (not magic number inline)."""
        self.assertRegex(
            self.content,
            r"_NAV_URL_WAIT_TIMEOUT_S\s*=\s*5\.0",
            "named constant _NAV_URL_WAIT_TIMEOUT_S = 5.0 required"
        )

    def test_poll_interval_0_5s(self):
        """Poll interval is 0.5s, consistent with existing wait loops."""
        self.assertRegex(
            self.content,
            r"await asyncio\.sleep\(0\.5\)",
            "0.5s poll interval expected in the nav wait loop"
        )

    def test_navigate_intent_detection_covers_menu_keyword(self):
        """Menu clicks detected via hint_action==navigate OR action text containing 'menu'."""
        self.assertIn('_l1_hint_action_for_wait == "navigate"', self.content)
        self.assertIn('"menu" in _l1_step_action_fast', self.content)

    def test_spa_inpage_exclusion(self):
        """tab/pagination/accordion/switch excluded (URL unchanged is normal)."""
        self.assertIn(
            '_l1_spa_inpage_kw = ("tab", "pagination", "accordion", "switch")',
            self.content
        )

    def test_wait_loop_breaks_on_url_change(self):
        """Loop exits as soon as URL leaves url_before (no fixed sleep)."""
        wait_block_match = re.search(
            r"_NAV_URL_WAIT_TIMEOUT_S[\s\S]{0,1200}?break",
            self.content
        )
        self.assertIsNotNone(wait_block_match, "wait loop must have a break on URL change")

    def test_actual_wait_duration_logged(self):
        """Actual wait elapsed is logged for tuning."""
        self.assertIn("elapsed={_nav_wait_elapsed:.1f}s", self.content)


if __name__ == "__main__":
    unittest.main()
