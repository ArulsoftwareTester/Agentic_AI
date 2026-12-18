#!/usr/bin/env python
"""P-Fix-MenuResolvedUrlAtImport (2026-09-14) unit tests.

Regression: the guard canary (4/4 P71-Guard cases) failed Step1 with
"Tab/menu '⚙️Configuration' not found" because the persisted hints carried
NO resolved_url — the runtime URL fast-path (P-Fix-ClickMenuResolvedUrl)
never fired and the label click hit a sidebar button the deployed app had
removed. The standardizer now sweeps every persisted hint through
IntentResolver so BOTH import routes (full pipeline + incremental DB)
persist resolver-complete hints.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from semantic_harness._00_config import nav_menu_config  # noqa: E402
from semantic_harness._65_dryrun.batch_standardizer import (  # noqa: E402
    _inject_resolved_urls,
)

PROJECT = "dealforce"


def _flat_menu_hint(label: str) -> dict:
    """The exact persisted shape the guard canary hints had (2026-09-14)."""
    return {
        "StepNo": 1,
        "Action": "navigate",
        "Target": {
            "context": "menu",
            "action": "navigate",
            "target_type": "menu_item",
            "label": label,
            "value": label,
            "wait_navigation": True,
            "llm_fallback_eligible": False,
            "standardizer_version": 2,
        },
        "LlmFallbackEligible": False,
        "Source": "harness_standardize",
    }


class TestInjectResolvedUrls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        nav_menu_config.configure_for_project(PROJECT)

    def test_flat_menu_hint_gains_resolved_url(self):
        entry = _flat_menu_hint("⚙️Configuration")
        by_case = {1: [entry]}
        n = _inject_resolved_urls(by_case, PROJECT)
        self.assertEqual(n, 1)
        self.assertEqual(entry["Target"]["resolved_url"], "?view=dictionary")
        self.assertEqual(
            entry["Target"]["resolved_menu_path"], "⚙️Configuration")

    def test_all_four_guard_labels_resolve(self):
        expected = {
            "👤 Users": "?view=users",
            "👥 Teams": "?view=teams",
            "🛡️ Roles & Permissions": "?view=roles",
            "⚙️Configuration": "?view=dictionary",
        }
        entries = [_flat_menu_hint(lbl) for lbl in expected]
        by_case = {i: [e] for i, e in enumerate(entries, start=1)}
        n = _inject_resolved_urls(by_case, PROJECT)
        self.assertEqual(n, len(expected))
        for entry in entries:
            lbl = entry["Target"]["value"]
            self.assertEqual(entry["Target"]["resolved_url"], expected[lbl])

    def test_non_menu_hint_untouched(self):
        entry = {
            "StepNo": 2,
            "Action": "verify",
            "Target": {
                "context": "page", "action": "verify",
                "target_type": "text", "label": "No access to Users",
                "value": "No access to Users", "expected": True,
            },
        }
        by_case = {1: [entry]}
        n = _inject_resolved_urls(by_case, PROJECT)
        self.assertEqual(n, 0)
        self.assertNotIn("resolved_url", entry["Target"])

    def test_idempotent_second_pass_noop(self):
        entry = _flat_menu_hint("👥 Teams")
        by_case = {1: [entry]}
        self.assertEqual(_inject_resolved_urls(by_case, PROJECT), 1)
        self.assertEqual(_inject_resolved_urls(by_case, PROJECT), 0)

    def test_unknown_label_left_unchanged(self):
        entry = _flat_menu_hint("🔮 Not A Real Menu")
        by_case = {1: [entry]}
        n = _inject_resolved_urls(by_case, PROJECT)
        self.assertEqual(n, 0)
        self.assertNotIn("resolved_url", entry["Target"])

    def test_non_dict_target_skipped(self):
        by_case = {1: [{"StepNo": 1, "Action": "navigate", "Target": None}]}
        self.assertEqual(_inject_resolved_urls(by_case, PROJECT), 0)

    def test_platform_project_still_resolves(self):
        """configure_for_project inside the sweep must not break the
        platform project's own menus."""
        nav_menu_config.configure_for_project("testing_coworker")
        entry = {
            "StepNo": 1, "Action": "navigate",
            "Target": {"action": "navigate", "target_type": "menu_item",
                       "label": "Test Suite", "value": "Test Suite"},
        }
        by_case = {1: [entry]}
        n = _inject_resolved_urls(by_case, "testing_coworker")
        self.assertEqual(n, 1)
        self.assertEqual(entry["Target"]["resolved_url"], "/suite")
        # restore dealforce scope for other tests in this process
        nav_menu_config.configure_for_project(PROJECT)


if __name__ == "__main__":
    unittest.main(verbosity=2)
