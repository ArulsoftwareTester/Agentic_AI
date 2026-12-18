"""Unit tests for precheck URL resolution + SPA navigation policy.

Covers two 2026-09-01/02 DealForce fixes in runtime_executability_precheck:

  P-Precheck-QueryRelativeUrl — apps using query-param routing
  (``?view=historical``) previously produced malformed URLs like
  ``...?view=dashboard/?view=historical`` (base query + relative query
  concatenated), which redirected to an unexpected page and misreported
  "auth_redirect_to_login".

  P-Precheck-SpaDomContentLoaded — ``page.goto(..., wait_until=
  "networkidle")`` never settles on SPAs with permanent background
  polling (WebSocket/long-poll), so 17 cases were dropped as nav
  timeouts. The policy is now ``domcontentloaded`` everywhere.

Tests:
  1. Absolute start_url returned unchanged.
  2. Pure-query start_url replaces the base's query (no concatenation).
  3. Leading-slash start_url keeps scheme + host, replaces path.
  4. Relative path start_url joins onto the base.
  5. No base resolvable → start_url returned as-is.
  6. Regression pin: no ``wait_until="networkidle"`` in any page.goto
     call in the module source.

Usage::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m unittest semantic_harness._80_precheck.test_precheck_url_and_nav -v
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from semantic_harness._80_precheck import runtime_executability_precheck as rtp
from semantic_harness._80_precheck.runtime_executability_precheck import (
    RuntimeExecutabilityPrecheck,
)

_BASE = "https://trustproxy.oneforma2.com/apps/dealforce-test/?view=dashboard"


class TestResolveGotoUrl(unittest.TestCase):

    def setUp(self):
        self.precheck = RuntimeExecutabilityPrecheck(project="dealforce")
        # Pin the base URL so the test is independent of config.yaml.
        self._patcher = patch.object(
            RuntimeExecutabilityPrecheck, "_project_base_url",
            lambda self: _BASE,
        )
        self._patcher.start()
        self.addCleanup(self._patcher.stop)

    def test_absolute_url_unchanged(self):
        self.assertEqual(
            self.precheck._resolve_goto_url("https://example.com/page"),
            "https://example.com/page",
        )

    def test_pure_query_replaces_base_query(self):
        # The DealForce regression: ?view=historical must NOT be glued
        # onto the base's existing ?view=dashboard query.
        self.assertEqual(
            self.precheck._resolve_goto_url("?view=historical"),
            "https://trustproxy.oneforma2.com/apps/dealforce-test/?view=historical",
        )

    def test_leading_slash_replaces_path(self):
        self.assertEqual(
            self.precheck._resolve_goto_url("/rfp"),
            "https://trustproxy.oneforma2.com/rfp",
        )

    def test_relative_path_joins_base(self):
        # Relative path (no leading slash/query) is joined onto the base.
        self.assertEqual(
            self.precheck._resolve_goto_url("sub/page"),
            f"{_BASE}/sub/page",
        )

    def test_no_base_returns_as_is(self):
        with patch.object(
            RuntimeExecutabilityPrecheck, "_project_base_url",
            lambda self: "",
        ):
            self.assertEqual(
                self.precheck._resolve_goto_url("/some/path"),
                "/some/path",
            )

    def test_empty_start_url_defaults_to_home(self):
        # Empty start_url → "/home" → leading-slash resolution (scheme +
        # host + "/home", base path dropped).
        self.assertEqual(
            self.precheck._resolve_goto_url(""),
            "https://trustproxy.oneforma2.com/home",
        )


class TestSpaNavigationPolicy(unittest.TestCase):
    """Regression pin: page.goto must not wait for networkidle.

    Checked at the AST level so docstrings/comments mentioning the OLD
    policy (kept for history) don't false-positive.
    """

    @staticmethod
    def _goto_wait_until_values() -> list:
        import ast
        source = Path(rtp.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)
        values = []
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "goto"
            ):
                for kw in node.keywords:
                    if kw.arg == "wait_until" and isinstance(
                        kw.value, ast.Constant,
                    ):
                        values.append(kw.value.value)
        return values

    def test_no_networkidle_wait_in_goto_calls(self):
        values = self._goto_wait_until_values()
        self.assertNotIn(
            "networkidle", values,
            "page.goto(wait_until='networkidle') never settles on SPAs "
            "with permanent background polling — use domcontentloaded "
            "(P-Precheck-SpaDomContentLoaded)",
        )

    def test_goto_uses_domcontentloaded(self):
        values = self._goto_wait_until_values()
        self.assertTrue(
            values and all(v == "domcontentloaded" for v in values),
            f"expected all page.goto calls to use domcontentloaded, got {values}",
        )


if __name__ == "__main__":
    unittest.main()
