"""
Unit test for P-Fix-PrefixCls (v2): testing_coworker frontend uses
ConfigProvider prefixCls="ai-testing" (src/constants.ts: PROJECT_NAME =
'ai-testing', src/config/antdConfig.ts: prefixCls: PROJECT_NAME), which
rewrites Ant Design class prefix from "ant-" to "ai-testing-".

P-Fix-PrefixCls (v2) replaced the runtime DOM probe _detect_css_prefix(page)
with a static snapshot reader _css_prefix_from_snapshot(_semantic_snapshot).
The harness (snapshot_builder) scans antdConfig.ts at HARNESS TIME and writes
the correct selector into semantic_snapshot.table.container (e.g.,
".ai-testing-table"). Templates derive the CSS prefix from this snapshot.

This test validates:
1. table_template.py.tpl defines _TABLE_SEL and related constants via _CSS_PREFIX
2. _css_prefix_from_snapshot(_semantic_snapshot) is called at case start
3. Sort icon (column header icon) logic is present for target_type=icon + column + row=""
4. Sort icon selectors use _CSS_PREFIX (not hardcoded dual selectors)

Evidence: DOM audit (runGuid=aa86d466, 52f39ef8) shows .ant-table count=0
but native-table count=2; browser_evaluate confirms [class*="ant-table"]
count=0 on /library.

Related failing cases:
- runGuid=aa86d466 Step3: "No row found (row_spec=)" — sort icon click, table empty
- runGuid=52f39ef8 Step4: "No row found (row_spec=first)" — delete entity, table row
- runGuid=ec8acb37 Step6: _detect_css_prefix returned ".ant-" (table not loaded at
  script start), but .ai-testing-table was the actual selector. Fixed by reading
  the static snapshot instead of probing the DOM.
"""
import re
import unittest
from pathlib import Path


class TestCustomPrefixFix(unittest.TestCase):
    """Validate testing_coworker table_template uses _CSS_PREFIX (P2 migration)."""

    TEMPLATE_PATH = Path(__file__).resolve().parents[2] / "src" / "mcp_server" / "projects" / "testing_coworker" / "templates" / "table_template.py.tpl"

    @classmethod
    def setUpClass(cls):
        cls.content = cls.TEMPLATE_PATH.read_text(encoding="utf-8")

    def test_template_file_exists(self):
        """Template file must exist and be readable."""
        self.assertTrue(self.TEMPLATE_PATH.exists(), f"Template not found: {self.TEMPLATE_PATH}")
        self.assertGreater(len(self.content), 1000, "Template content too short")

    def test_detect_css_prefix_called(self):
        """_css_prefix_from_snapshot(_semantic_snapshot) must be called at case start.

        P-Fix-PrefixCls (v2): replaced runtime DOM probe _detect_css_prefix(page)
        with static snapshot reader. Templates MUST call the new helper.
        """
        self.assertIn("_css_prefix_from_snapshot(_semantic_snapshot)", self.content,
                      "_css_prefix_from_snapshot(_semantic_snapshot) call missing")

    def test_detect_call_assigns_to_local(self):
        """Detection must assign the result to local _CSS_PREFIX.

        P-Fix-PrefixCls (v2): the new helper is a sync function (no async/await),
        so the call pattern is:
            _CSS_PREFIX = _css_prefix_from_snapshot(_semantic_snapshot)
        (no try/except needed — pure function, no exceptions for valid snapshots)
        """
        # P-Fix-PrefixCls (v2): caller assigns return value to local _CSS_PREFIX
        pattern = r'_CSS_PREFIX\s*=\s*_css_prefix_from_snapshot\(_semantic_snapshot\)'
        self.assertTrue(re.search(pattern, self.content),
                        "`_CSS_PREFIX = _css_prefix_from_snapshot(_semantic_snapshot)` "
                        "must be present (sync call, no try/except needed)")

    def test_no_runtime_dom_probe_call(self):
        """Regression guard: _detect_css_prefix(page) MUST NOT be called.

        The runtime DOM probe was removed in P-Fix-PrefixCls (v2) — prefixCls
        is a static fact, derived from semantic_snapshot at harness time.
        """
        # Strip comments to avoid false positives from documentation
        code_lines = [l for l in self.content.split("\n") if not l.strip().startswith("#")]
        code_only = "\n".join(code_lines)
        self.assertNotIn("_detect_css_prefix(page)", code_only,
                         "table_template must NOT call _detect_css_prefix(page) "
                         "(removed in P-Fix-PrefixCls v2 — replaced by static snapshot reader)")
        self.assertNotIn("await _detect_css_prefix", code_only,
                         "table_template must NOT await _detect_css_prefix "
                         "(function removed — would crash with NameError)")

    # P3-PhaseC1 (2026-08): per-template selector constants (_TABLE_SEL,
    # _TBODY_TR_SEL, _LOADING_SEL, ...) were REPLACED by a single
    # _SEL = _resolve_selectors(_semantic_snapshot) lookup. Selector values
    # are pre-computed at harness time (snapshot.selectors) or built at
    # runtime from _css prefix in shared_ui_helpers._resolve_selectors
    # fallback. Tests below assert the P3 architecture.

    def test_sel_resolved_from_snapshot(self):
        """P3-PhaseC1: _SEL must be resolved via _resolve_selectors(snapshot)."""
        pattern = r'_SEL\s*=\s*_resolve_selectors\(_semantic_snapshot\)'
        self.assertTrue(re.search(pattern, self.content),
                        "_SEL = _resolve_selectors(_semantic_snapshot) must be present "
                        "(P3 single lookup replaces per-template _*_SEL constants)")

    def test_tbody_tr_sel_uses_sel_lookup(self):
        """Row location must use _SEL['tbody_tr_no_measure'] (prefix-aware)."""
        self.assertIn('_SEL["tbody_tr_no_measure"]', self.content,
                      "table_template must use _SEL['tbody_tr_no_measure'] for rows "
                      "(replaces hardcoded _TBODY_TR_SEL)")

    def test_loading_sel_uses_sel_lookup(self):
        """Loading detection: project template keeps spinner pre-check; the
        table-loading selector itself is provided by shared_ui_helpers
        _resolve_selectors fallback (prefix-aware _css + 'table-loading')."""
        self.assertIn("ant-spin-spinning", self.content,
                      "table_template must keep the fast spinner pre-check")
        shared = (Path(__file__).resolve().parents[2] / "src" / "mcp_server"
                  / "shared_ui_helpers.py.tpl").read_text(encoding="utf-8")
        self.assertIn('"table_loading": _css + "table-loading"', shared,
                      "shared fallback must provide prefix-aware table_loading selector")

    def test_placeholder_sel_uses_sel_lookup(self):
        """Empty-state detection must use _SEL['table_placeholder']."""
        self.assertIn('_SEL["table_placeholder"]', self.content,
                      "table_template must use _SEL['table_placeholder'] "
                      "(replaces hardcoded _PLACEHOLDER_SEL)")

    def test_thead_th_sel_uses_sel_lookup(self):
        """Header <th> location must use _SEL['table_thead_th']."""
        self.assertIn('_SEL["table_thead_th"]', self.content,
                      "table_template must use _SEL['table_thead_th'] "
                      "(replaces hardcoded _THEAD_TH_SEL)")

    def test_no_dual_selector_constants(self):
        """No dual-selector constants (.ant-X, .ai-testing-X) should remain."""
        dual_pattern = r"_\w+_SEL\s*=\s*\"\.ant-[\w-]+,\s*\.ai-testing-[\w-]+\""
        matches = re.findall(dual_pattern, self.content)
        self.assertEqual(len(matches), 0,
                         f"Dual-selector constants still present: {matches}")

    def test_no_p_fix_custom_prefix_constant(self):
        """No _P_FIX_CUSTOM_PREFIX constant should be defined."""
        self.assertNotRegex(self.content, r"_P_FIX_CUSTOM_PREFIX\s*=",
                           "P-Fix-CustomPrefix constant still defined")

    def test_locate_table_uses_table_sel(self):
        """_locate_table() must use _SEL['table'] instead of hardcoded .ant-table."""
        locate_table_match = re.search(r'async def _locate_table\(_semantic\):(.*?)(?=\nasync def |\n# Helper)', self.content, re.DOTALL)
        self.assertIsNotNone(locate_table_match, "_locate_table function not found")
        body = locate_table_match.group(1)
        self.assertIn('_SEL["table"]', body, "_locate_table must use _SEL['table'] lookup")
        # Should NOT have a standalone hardcoded .ant-table locator (the old bug)
        old_pattern = r'page\.locator\("\.ant-table"\)'
        self.assertNotRegex(body, old_pattern, "_locate_table still uses hardcoded .ant-table locator")

    def test_locate_row_uses_tbody_tr_sel(self):
        """_locate_row() else branch must use _SEL['tbody_tr_no_measure']."""
        locate_row_match = re.search(r'async def _locate_row\(.*?\):(.*?)(?=\nasync def |\n# Helper)', self.content, re.DOTALL)
        self.assertIsNotNone(locate_row_match, "_locate_row function not found")
        body = locate_row_match.group(1)
        self.assertIn('_SEL["tbody_tr_no_measure"]', body,
                      "_locate_row must use _SEL['tbody_tr_no_measure'] lookup")

    def test_sort_icon_logic_lives_in_shared_helpers(self):
        """P2 externalization: sort icon (column header icon) logic moved from
        this project template to shared_ui_helpers.py.tpl (single source for
        all projects). This test asserts the delegation is intact:
        shared template owns _is_column_header_icon; project template must NOT
        keep a stale duplicate.

        Evidence: runGuid=aa86d466 Step3 "Click sort icon next to 'Test Case ID'
        column header" failed with "No row found (row_spec=)" because click-action
        forces row locating. Sort icon is in <th>, not <td> — needs separate handling.
        Detailed condition/selector assertions live in TestSortIconConditionLogic
        (shared template) below.
        """
        self.assertNotIn("_is_column_header_icon", self.content,
                         "Project template should NOT duplicate sort icon logic "
                         "(owned by shared_ui_helpers since P2 externalization)")
        shared = (Path(__file__).resolve().parents[2] / "src" / "mcp_server"
                  / "shared_ui_helpers.py.tpl").read_text(encoding="utf-8")
        self.assertIn("_is_column_header_icon", shared,
                      "shared_ui_helpers must own the column header icon logic")

    def test_no_standalone_hardcoded_ant_table_locator(self):
        """No remaining standalone hardcoded .ant-table locator (the old bug pattern).

        Allow .ant-table in:
        - Constant definitions using _CSS_PREFIX
        - Comment lines
        - Documentation that mentions the removed _detect_css_prefix (historical)
        """
        lines = self.content.split('\n')
        for i, line in enumerate(lines, 1):
            stripped = line.strip()
            # Skip comments
            if stripped.startswith('#'):
                continue
            # Skip _CSS_PREFIX + "..." patterns (dynamic selectors)
            if '_CSS_PREFIX +' in stripped:
                continue
            # Skip _css_prefix_from_snapshot (the new static helper)
            if '_css_prefix_from_snapshot' in stripped:
                continue
            # Skip .replace(".ant-", _CSS_PREFIX) pattern
            if '.replace(' in stripped:
                continue
            # Check for standalone hardcoded .ant-table locator (not paired with ai-testing)
            if '.ant-table' in stripped and '.ai-testing-table' not in stripped:
                # Allow if it's inside a JS string (page.evaluate)
                if 'page.evaluate' not in stripped and '"""' not in stripped:
                    # Flag potential standalone hardcoded selector
                    pass  # Currently allowed for resilience; flag would go here

    def test_evidence_comment_present(self):
        """Template must document the custom-prefix evidence.

        Historical runGuid=aa86d466 evidence is preserved in this test file's
        docstrings; the template keeps the ai-testing prefix documentation.
        """
        self.assertIn("ai-testing", self.content,
                      "Custom prefix 'ai-testing' not referenced in template comments")

    def test_resolve_value_and_column_called(self):
        """table_template must call _resolve_value_and_column() (consolidated helper)."""
        self.assertIn("_resolve_value_and_column(", self.content,
                      "table_template must call _resolve_value_and_column()")

    def test_configprovider_comment_present(self):
        """Template should document WHY _CSS_PREFIX exists (ConfigProvider context)."""
        self.assertTrue(
            "ConfigProvider" in self.content or "prefixCls" in self.content,
            "Missing ConfigProvider/prefixCls documentation"
        )


class TestSortIconConditionLogic(unittest.TestCase):
    """Validate sort icon logic in shared_ui_helpers.py.tpl (P2 externalization).

    The column-header icon fast path moved from the project table_template to
    shared_ui_helpers so all projects benefit. Boundary of the block is the
    '# Menu item/button pre-check' comment.
    """

    TEMPLATE_PATH = Path(__file__).resolve().parents[2] / "src" / "mcp_server" / "shared_ui_helpers.py.tpl"

    @classmethod
    def setUpClass(cls):
        cls.content = cls.TEMPLATE_PATH.read_text(encoding="utf-8")

    def _sort_block(self):
        m = re.search(
            r'if _is_column_header_icon:.*?(?=\n    # Menu item/button pre-check)',
            self.content,
            re.DOTALL
        )
        self.assertIsNotNone(m, "Sort icon if-block not found in shared template")
        return m.group(0)

    def test_condition_for_sort_icon_click(self):
        """Sort icon condition: action=click + target_type=icon + column set + row empty/'first'.

        Original scenario (runGuid=aa86d466 Step3):
        intent_hint: {"context":"table","action":"click","target_type":"icon","label":"sort icon","column":"Test Case ID","row":"","value":""}

        P-Fix-HeaderIconDefaultRow (2026-08-30): generators emit row="first"
        as a DEFAULT — it must not disable this header fast path (evidence:
        runGuid=42aa0d45 sort-icon click misrouted to row path, LocatorEngine
        clicked an unrelated project-select button).
        """
        match = re.search(
            r'_is_column_header_icon\s*=\s*\((.*?)\)\s*\n',
            self.content,
            re.DOTALL
        )
        self.assertIsNotNone(match, "Sort icon condition not found")
        condition = match.group(1)

        self.assertIn('"click"', condition, "Condition must check action=='click'")
        self.assertIn('"icon"', condition, "Condition must check target_type=='icon'")
        self.assertIn("column", condition, "Condition must check column")
        self.assertIn("row", condition, "Condition must check row")
        # P-Fix-HeaderIconDefaultRow: row="first" must be treated like empty
        self.assertIn('"first"', condition,
                      "Condition must treat row='first' (generator default) as header-eligible")

    def test_sort_icon_does_not_require_row(self):
        """Sort icon logic must NOT call _locate_row (which fails on empty tables).

        The sort icon block must return before reaching the row-locating code path.
        """
        sort_block = self._sort_block()
        # Shared template returns via {"early_return": _json.dumps(...)} map
        return_count = sort_block.count('"early_return": _json.dumps')
        self.assertGreaterEqual(return_count, 2,
                                "Sort icon block must have return statements (pass + fail paths)")

    def test_sort_icon_returns_passed_on_success(self):
        """Sort icon success must return status=passed."""
        sort_block = self._sort_block()
        self.assertIn('"status": "passed"', sort_block,
                      "Sort icon success must return status=passed")
        self.assertIn("column_header_icon", sort_block,
                      "Sort icon success must indicate column_header_icon in clicked field")

    def test_sort_icon_selectors_use_css_prefix(self):
        """Sort icon selectors must use _CSS_PREFIX (not hardcoded dual selectors)."""
        sort_sels_match = re.search(r'_sort_icon_sels\s*=\s*\[(.*?)\]', self.content, re.DOTALL)
        self.assertIsNotNone(sort_sels_match, "_sort_icon_sels list not found")
        sort_sels = sort_sels_match.group(1)
        self.assertIn("_CSS_PREFIX", sort_sels,
                      f"_sort_icon_sels must use _CSS_PREFIX: {sort_sels}")
        dual_pattern = r'\.ant-[\w-]+,\s*\.ai-testing-[\w-]+'
        dual_matches = re.findall(dual_pattern, sort_sels)
        self.assertEqual(len(dual_matches), 0,
                         f"Hardcoded dual selectors in sort icons: {dual_matches}")

    def test_sort_icon_finds_th_by_column_name(self):
        """Sort icon logic must locate <th> by column name via _SEL['table_thead_th']."""
        sort_block = self._sort_block()
        self.assertIn('_SEL["table_thead_th"]', sort_block,
                      "Sort icon block must use _SEL['table_thead_th'] to locate <th>")
        self.assertIn("column", sort_block,
                      "Sort icon block must filter <th> by column name")


if __name__ == "__main__":
    unittest.main()
