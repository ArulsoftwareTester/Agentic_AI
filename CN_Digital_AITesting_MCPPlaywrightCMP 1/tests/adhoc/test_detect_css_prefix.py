"""
Unit tests for _css_prefix_from_snapshot() in shared_ui_helpers.py.tpl.

P-Fix-PrefixCls (v2): replaced the runtime DOM probe _detect_css_prefix(page)
with a static snapshot reader. The harness (snapshot_builder) scans
antdConfig.ts prefixCls at HARNESS TIME and writes the correct selector into
semantic_snapshot.table.container (e.g., ".ai-testing-table"). Templates
derive the CSS prefix from this snapshot, NOT by probing the DOM at runtime.

This file validates:
1. _css_prefix_from_snapshot correctly parses ".ai-testing-table" -> ".ai-testing-"
2. Default ".ant-" returned for missing/malformed snapshot
3. The old _detect_css_prefix / _get_css_prefix functions are GONE (regression guard)
4. All 4 testing_coworker templates call the new helper (not the old runtime probe)

Why this matters (harness architecture):
  prefixCls is a STATIC fact defined in antdConfig.ts (ConfigProvider prop).
  Probing page DOM for .ant-table vs .ai-testing-table at case start is a
  runtime-probe-of-static-fact anti-pattern (see harness-architecture.md §11).
  The old probe also produced "late-prefix" bugs: when the table hadn't loaded
  yet at script start, _detect_css_prefix returned ".ant-" (default), and a
  cascade retry hack in _locate_table tried to fix it by re-probing later.
  Both layers are now removed — snapshot is authoritative.

Evidence: runGuid=ec8acb37 Step6 — _detect_css_prefix returned ".ant-" (table
not loaded), but .ai-testing-table was the actual selector. Fixed by reading
the static snapshot instead.
"""
import re
import unittest
from pathlib import Path

# Load shared_ui_helpers.py.tpl source
SHARED_HELPERS_PATH = (
    Path(__file__).resolve().parents[2]
    / "src" / "mcp_server" / "shared_ui_helpers.py.tpl"
)

TEMPLATES_DIR = (
    Path(__file__).resolve().parents[2]
    / "src" / "mcp_server" / "projects" / "testing_coworker" / "templates"
)


def _load_helpers_source():
    """Load shared_ui_helpers.py.tpl source and strip template placeholders."""
    content = SHARED_HELPERS_PATH.read_text(encoding="utf-8")
    content = content.replace("{FAST_TIMEOUT}", "5")
    content = content.replace("{LOAD_TIMEOUT}", "30")
    content = content.replace("{NAV_TIMEOUT}", "15")
    return content


def _extract_helpers_namespace():
    """Extract _css_prefix_from_snapshot definition from shared_ui_helpers.py.tpl.

    We exec the helper block in a fresh namespace so tests can call it directly
    without needing a Playwright page object (it's a pure function now).
    """
    source = _load_helpers_source()
    # Extract the helper block: from _CSS_PREFIX_DEFAULT through end of
    # _css_prefix_from_snapshot function (next blank line + def).
    pattern = r'(_CSS_PREFIX_DEFAULT\s*=\s*".*?"\s*\n.*?def _css_prefix_from_snapshot.*?return _CSS_PREFIX_DEFAULT)'
    match = re.search(pattern, source, re.DOTALL)
    if not match:
        raise AssertionError(
            "Could not extract _css_prefix_from_snapshot from shared_ui_helpers.py.tpl"
        )
    extracted = match.group(1)
    namespace = {}
    exec(extracted, namespace)
    return namespace


class TestCssPrefixFromSnapshotSource(unittest.TestCase):
    """Source-level tests: validate _css_prefix_from_snapshot is defined
    correctly in shared_ui_helpers.py.tpl (no Playwright runtime required)."""

    @classmethod
    def setUpClass(cls):
        cls.content = SHARED_HELPERS_PATH.read_text(encoding="utf-8")

    def test_helpers_file_exists(self):
        self.assertTrue(SHARED_HELPERS_PATH.exists(),
                        f"shared_ui_helpers.py.tpl not found at {SHARED_HELPERS_PATH}")

    def test_css_prefix_default_constant_defined(self):
        """_CSS_PREFIX_DEFAULT module-level constant must be defined."""
        match = re.search(r'^_CSS_PREFIX_DEFAULT\s*=\s*"(\.ant-)"', self.content, re.MULTILINE)
        self.assertIsNotNone(match, "_CSS_PREFIX_DEFAULT constant must default to '.ant-'")
        self.assertEqual(match.group(1), ".ant-")

    def test_css_prefix_from_snapshot_function_defined_as_sync(self):
        """_css_prefix_from_snapshot MUST be declared `def` (NOT async def).

        Regression guard: this is a PURE function that reads a dict — no
        Playwright page access. Making it async would force templates to await
        it, which is unnecessary and would re-introduce the async-coupling
        problem of the old _detect_css_prefix(page).
        """
        # Must match `def _css_prefix_from_snapshot(semantic_snapshot):`
        sync_match = re.search(r'^def\s+_css_prefix_from_snapshot\(semantic_snapshot\):',
                               self.content, re.MULTILINE)
        self.assertIsNotNone(sync_match,
                             "def _css_prefix_from_snapshot(semantic_snapshot): not found")

        # MUST NOT be async def (regression: was async as _detect_css_prefix)
        async_match = re.search(r'^async\s+def\s+_css_prefix_from_snapshot',
                                self.content, re.MULTILINE)
        self.assertIsNone(async_match,
                          "_css_prefix_from_snapshot MUST be sync (no page access needed)")

    def test_no_detect_css_prefix_function_defined(self):
        """Regression guard: old _detect_css_prefix(page) MUST be removed.

        This function probed the page DOM at runtime — a harness-architecture
        anti-pattern (probing a static fact at runtime). Its presence indicates
        the runtime-probe regression returned.
        """
        # Look for `def _detect_css_prefix` or `async def _detect_css_prefix`
        # as a STATEMENT (not in a comment/docstring).
        # Strip comments first (lines starting with #) to avoid false positives
        # from documentation that mentions the old name.
        code_lines = [
            line for line in self.content.split("\n")
            if not line.strip().startswith("#")
        ]
        code_only = "\n".join(code_lines)
        self.assertIsNone(
            re.search(r'^\s*(async\s+)?def\s+_detect_css_prefix\b', code_only, re.MULTILINE),
            "_detect_css_prefix(page) MUST be removed — replaced by "
            "_css_prefix_from_snapshot(semantic_snapshot). Its presence "
            "indicates the runtime-probe regression returned."
        )

    def test_no_get_css_prefix_function_defined(self):
        """Regression guard: old _get_css_prefix() MUST be removed.

        This function returned the cached _CSS_PREFIX global — but the new
        design derives prefix from snapshot per template invocation, so there
        is no global cache to query.
        """
        code_lines = [
            line for line in self.content.split("\n")
            if not line.strip().startswith("#")
        ]
        code_only = "\n".join(code_lines)
        self.assertIsNone(
            re.search(r'^\s*def\s+_get_css_prefix\b', code_only, re.MULTILINE),
            "_get_css_prefix() MUST be removed — no longer needed "
            "(prefix is derived per-invocation from snapshot, no global cache)."
        )

    def test_no_runtime_dom_probe_in_helper(self):
        """Regression guard: helper must NOT probe page DOM.

        The old _detect_css_prefix probed page.locator('.ant-table').count()
        at runtime — a runtime-probe-of-static-fact anti-pattern. The new
        helper reads semantic_snapshot dict only.
        """
        # Extract the helper body
        func_match = re.search(
            r'def\s+_css_prefix_from_snapshot\(semantic_snapshot\):(.*?)(?=\n(?:async )?def |\Z)',
            self.content,
            re.DOTALL
        )
        self.assertIsNotNone(func_match, "_css_prefix_from_snapshot body not found")
        body = func_match.group(1)
        # Body must NOT call page.locator or page.something
        self.assertNotIn("page.locator", body,
                         "_css_prefix_from_snapshot must NOT probe page DOM "
                         "(prefixCls is a static fact, read from snapshot)")
        self.assertNotIn("await page", body,
                         "_css_prefix_from_snapshot must NOT be async / await page APIs")


class TestCssPrefixFromSnapshotBehavior(unittest.TestCase):
    """Behavioral tests: exec the helper and validate parsing logic."""

    @classmethod
    def setUpClass(cls):
        cls.ns = _extract_helpers_namespace()

    @property
    def _parse(self):
        """Access _css_prefix_from_snapshot via ns."""
        return self.ns["_css_prefix_from_snapshot"]

    def test_ai_testing_prefix_from_table_container(self):
        """Scenario 1: table.container=".ai-testing-table" -> ".ai-testing-".

        This is the testing_coworker case (prefixCls="ai-testing").
        """
        snapshot = {"table": {"container": ".ai-testing-table"}}
        self.assertEqual(self._parse(snapshot), ".ai-testing-")

    def test_ant_prefix_from_table_container(self):
        """Scenario 2: table.container=".ant-table" -> ".ant-" (default Ant Design)."""
        snapshot = {"table": {"container": ".ant-table"}}
        self.assertEqual(self._parse(snapshot), ".ant-")

    def test_default_when_snapshot_is_empty(self):
        """Scenario 3: empty snapshot -> ".ant-" (safe fallback)."""
        self.assertEqual(self._parse({}), ".ant-")

    def test_default_when_snapshot_is_none(self):
        """Scenario 4: None snapshot -> ".ant-" (safe fallback, no exception)."""
        self.assertEqual(self._parse(None), ".ant-")

    def test_default_when_table_missing(self):
        """Scenario 5: snapshot without "table" key -> ".ant-"."""
        snapshot = {"form": {"container": ".ant-form"}}
        self.assertEqual(self._parse(snapshot), ".ant-")

    def test_default_when_container_missing(self):
        """Scenario 6: table dict without "container" key -> ".ant-'-\"."""
        snapshot = {"table": {"row": ".ant-table-row"}}
        self.assertEqual(self._parse(snapshot), ".ant-")

    def test_default_when_container_is_bare_html(self):
        """Scenario 7: container="table" (bare HTML, no prefix) -> ".ant-".

        This handles the case where harness hasn't generated the correct
        selector yet (placeholder value). Template falls back to default
        .ant- rather than crashing.
        """
        snapshot = {"table": {"container": "table"}}
        self.assertEqual(self._parse(snapshot), ".ant-")

    def test_el_prefix_from_table_container(self):
        """Scenario 8: table.container=".el-table" -> ".el-" (Element UI).

        Although testing_coworker uses antd, this validates the regex is
        generic enough to handle other frameworks (future-proofing).
        """
        snapshot = {"table": {"container": ".el-table"}}
        self.assertEqual(self._parse(snapshot), ".el-")

    def test_multi_dash_prefix_supported(self):
        """Scenario 9: prefix with multiple dashes (e.g., .my-custom-ui-table).

        The regex must handle prefixes containing dashes themselves
        (e.g., a hypothetical "my-custom-ui" prefixCls).
        """
        snapshot = {"table": {"container": ".my-custom-ui-table"}}
        self.assertEqual(self._parse(snapshot), ".my-custom-ui-")

    def test_idempotent_multiple_calls(self):
        """Multiple calls with the same snapshot must return consistent results."""
        snapshot = {"table": {"container": ".ai-testing-table"}}
        r1 = self._parse(snapshot)
        r2 = self._parse(snapshot)
        r3 = self._parse(snapshot)
        self.assertEqual(r1, r2)
        self.assertEqual(r2, r3)
        self.assertEqual(r1, ".ai-testing-")

    def test_does_not_mutate_snapshot(self):
        """Helper must NOT mutate the input snapshot dict (pure function)."""
        snapshot = {"table": {"container": ".ai-testing-table"}}
        original = {"table": {"container": ".ai-testing-table"}}
        self._parse(snapshot)
        self.assertEqual(snapshot, original,
                         "_css_prefix_from_snapshot must NOT mutate input snapshot")

    def test_returned_prefix_always_ends_with_dash(self):
        """All returned prefixes must end with "-" (for safe concatenation).

        Templates do: _CSS_PREFIX + "table" -> ".ai-testing-table".
        If the prefix didn't end with "-", concatenation would produce
        ".ai-testingtable" (broken selector).
        """
        cases = [
            ({"table": {"container": ".ai-testing-table"}}, ".ai-testing-"),
            ({"table": {"container": ".ant-table"}}, ".ant-"),
            ({"table": {"container": ".el-table"}}, ".el-"),
            ({}, ".ant-"),  # default
            (None, ".ant-"),  # None
        ]
        for snapshot, expected in cases:
            result = self._parse(snapshot)
            self.assertTrue(result.endswith("-"),
                            f"Prefix must end with '-': got {result!r} for snapshot {snapshot!r}")
            self.assertEqual(result, expected)


class TestTemplatesUseStaticSnapshotPrefix(unittest.TestCase):
    """Validate all 4 testing_coworker templates call _css_prefix_from_snapshot
    (the static helper) instead of the removed _detect_css_prefix(page)
    (the runtime DOM probe).
    """

    @classmethod
    def setUpClass(cls):
        cls.templates = {
            "table": (TEMPLATES_DIR / "table_template.py.tpl").read_text(encoding="utf-8"),
            "form": (TEMPLATES_DIR / "form_template.py.tpl").read_text(encoding="utf-8"),
            "page": (TEMPLATES_DIR / "page_template.py.tpl").read_text(encoding="utf-8"),
            "modal": (TEMPLATES_DIR / "modal_template.py.tpl").read_text(encoding="utf-8"),
        }

    def _strip_comments(self, content):
        """Strip comment lines to avoid false positives from documentation."""
        lines = [line for line in content.split("\n") if not line.strip().startswith("#")]
        return "\n".join(lines)

    def test_all_templates_call_static_helper(self):
        """Each template MUST call _css_prefix_from_snapshot(_semantic_snapshot).

        Regression guard: ensures templates derive CSS prefix from the static
        snapshot, NOT from runtime DOM probing.
        """
        for name, content in self.templates.items():
            code = self._strip_comments(content)
            self.assertIn(
                "_css_prefix_from_snapshot(_semantic_snapshot)",
                code,
                f"{name}_template.py.tpl must call _css_prefix_from_snapshot(_semantic_snapshot)"
            )

    def test_no_template_calls_runtime_probe(self):
        """No template MUST call _detect_css_prefix(page) (removed function).

        Regression guard: if a template still calls the old runtime probe,
        the function no longer exists and the template will crash at runtime
        with NameError.
        """
        for name, content in self.templates.items():
            code = self._strip_comments(content)
            # Look for executable call (not in comment/docstring)
            self.assertNotIn(
                "_detect_css_prefix(page)",
                code,
                f"{name}_template.py.tpl still calls _detect_css_prefix(page) "
                "(function removed — would crash with NameError at runtime)"
            )
            self.assertNotIn(
                "await _detect_css_prefix",
                code,
                f"{name}_template.py.tpl still awaits _detect_css_prefix "
                "(function removed — would crash with NameError at runtime)"
            )

    def test_no_template_calls_get_css_prefix(self):
        """No template MUST call _get_css_prefix() (removed function)."""
        for name, content in self.templates.items():
            code = self._strip_comments(content)
            self.assertNotIn(
                "_get_css_prefix()",
                code,
                f"{name}_template.py.tpl still calls _get_css_prefix() "
                "(function removed — would crash with NameError at runtime)"
            )

    def test_templates_log_snapshot_source(self):
        """Each template should log "[CSS-Prefix] From snapshot:" for diagnostics.

        This helps debug: when a case fails, the log shows which prefix was
        derived from the snapshot (vs. the old "Detected prefix:" which was
        the runtime probe's log).
        """
        for name, content in self.templates.items():
            self.assertIn(
                "From snapshot",
                content,
                f"{name}_template.py.tpl must log 'From snapshot' for diagnostics"
            )


class TestTableTemplateLocateTableSimplified(unittest.TestCase):
    """Validate _locate_table in table_template.py.tpl was simplified to
    remove the late-prefix retry hack and multi-selector cascade.

    P-Fix-PrefixCls (v2) removed:
      - nonlocal _CSS_PREFIX late-prefix update (no longer needed, prefix is static)
      - .ai-testing-table explicit retry hack (root cause fixed at source)
      - 6-element multi-selector cascade (replaced with single bare <table>)
      - 2s wait + retry hack (root cause eliminated)
    """

    @classmethod
    def setUpClass(cls):
        cls.content = (TEMPLATES_DIR / "table_template.py.tpl").read_text(encoding="utf-8")

    def _extract_locate_table_body(self):
        match = re.search(
            r'async\s+def\s+_locate_table\(\):(.*?)(?=\nasync\s+def\s+|\n# Helper)',
            self.content,
            re.DOTALL
        )
        self.assertIsNotNone(match, "_locate_table function not found")
        return match.group(1)

    def test_no_nonlocal_css_prefix(self):
        """_locate_table MUST NOT have `nonlocal _CSS_PREFIX` declaration.

        The old code declared nonlocal to update _CSS_PREFIX mid-execution
        when the late-prefix retry hack found .ai-testing-table. With the
        static snapshot, _CSS_PREFIX is set ONCE at script start and never
        changes.
        """
        body = self._extract_locate_table_body()
        self.assertNotRegex(
            body, r'nonlocal\s+_CSS_PREFIX',
            "_locate_table must NOT use 'nonlocal _CSS_PREFIX' — "
            "_CSS_PREFIX is now static (derived from snapshot at script start)"
        )

    def test_no_ai_testing_table_explicit_retry(self):
        """_locate_table MUST NOT have an explicit .ai-testing-table retry block.

        The old code had a defensive retry that probed .ai-testing-table
        directly when _TABLE_SEL (wrongly ".ant-table") found 0. With the
        static snapshot, _TABLE_SEL IS ".ai-testing-table" already, so this
        retry is redundant.
        """
        body = self._extract_locate_table_body()
        # Allow .ai-testing-table in COMMENTS but not as a page.locator arg
        code_lines = [l for l in body.split("\n") if not l.strip().startswith("#")]
        code_only = "\n".join(code_lines)
        # Look for page.locator(".ai-testing-table") as an executable statement
        self.assertNotRegex(
            code_only, r'page\.locator\(\s*"\.ai-testing-table"\s*\)',
            "_locate_table must NOT probe .ai-testing-table explicitly — "
            "_TABLE_SEL is already .ai-testing-table (from snapshot)"
        )

    def test_no_multi_selector_cascade(self):
        """_locate_table MUST NOT have the 6-element multi-selector cascade.

        Old code: _table_selectors = ["table", "[role='table']", ".el-table__body", ...]
                  for _tsel in _table_selectors: ...
        Replaced with: single bare <table> fallback (last-resort).
        """
        body = self._extract_locate_table_body()
        self.assertNotIn(
            "_table_selectors",
            body,
            "_locate_table must NOT have _table_selectors multi-selector cascade "
            "(replaced with single bare <table> last-resort fallback)"
        )

    def test_no_2s_wait_retry(self):
        """_locate_table MUST NOT have the 2s sleep + retry hack.

        Old code: await _asyncio.sleep(2); retry .ai-testing-table + .ant-table
        Root cause (late-prefix) is eliminated, so retry is unnecessary.
        """
        body = self._extract_locate_table_body()
        self.assertNotIn(
            "_asyncio.sleep(2)",
            body,
            "_locate_table must NOT have 2s sleep + retry hack "
            "(root cause eliminated — _CSS_PREFIX is correct from snapshot)"
        )

    def test_locate_table_has_snapshot_first_path(self):
        """_locate_table MUST have snapshot-first path (P1 Fast-path)."""
        body = self._extract_locate_table_body()
        self.assertIn("_semantic_snapshot", body,
                      "_locate_table must read _semantic_snapshot first")
        self.assertIn("_snap_table", body,
                      "_locate_table must extract _snap_table from snapshot")

    def test_locate_table_has_minimal_fallbacks(self):
        """_locate_table MAY have minimal defensive fallbacks (pro-list-table,
        ant-table via _TABLE_SEL, el-table, vxe-table, bare <table>).

        These are CHEAP (single .count() call each) and provide resilience
        for shared pages that may use different table frameworks. They are
        NOT runtime probes of static facts (they probe for actual page content).
        """
        body = self._extract_locate_table_body()
        # Each fallback should be a single try/except + count check, not a cascade
        self.assertIn("_TABLE_SEL", body, "_locate_table must use _TABLE_SEL")
        self.assertIn('"table"', body, "_locate_table must have bare <table> last-resort")


class TestResolveValueAndColumn(unittest.TestCase):
    """Validate _resolve_value_and_column priority logic (smoke test — full
    coverage in test_p_fix_custom_prefix_table.py).
    """

    @classmethod
    def setUpClass(cls):
        # Load full helpers source (need _resolve_value_and_column which is
        # outside the prefix block extracted by _extract_helpers_namespace)
        source = _load_helpers_source()
        namespace = {}
        exec(source, namespace)
        cls.func = staticmethod(namespace["_resolve_value_and_column"])

    def test_explicit_value_takes_priority(self):
        """Explicit value from intent/target takes priority over label."""
        intent = {"value": "explicit_value"}
        semantic = {"label": "some_label"}
        value, column = self.func(intent, semantic, "table", "cell", "")
        self.assertEqual(value, "explicit_value")
        self.assertEqual(column, "")


if __name__ == "__main__":
    unittest.main()
