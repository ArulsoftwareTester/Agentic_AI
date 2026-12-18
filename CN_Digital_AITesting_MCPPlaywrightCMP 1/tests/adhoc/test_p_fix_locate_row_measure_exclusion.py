"""Unit tests for P-Fix-SnapshotRowUpgrade: _locate_row defensive selector upgrade.

Background:
    testing_coworker's snapshot yaml had `table.row: ".ai-testing-table-tbody tr"`
    (a bare selector without :not() filters). Antd Table with scroll.y splits
    header/body into two <table> elements AND inserts a "measure row" at the
    top of tbody (height=0, aria-hidden=true, used for column width calculation).

    When _locate_row called page.locator(".ai-testing-table-tbody tr").first,
    the first match was the measure row → click timed out after 5s
    (Playwright can't click hidden elements).

    Symptom (runGuid=426c9551 Step3):
        "Row click failed: Locator.click: Timeout 5000ms exceeded.
         waiting for locator('.ai-testing-table-tbody tr').first
         - locator resolved to <tr aria-hidden='true'..."

Fix:
    1. testing_coworker.yaml: row selector upgraded to include
       :not(.ai-testing-table-placeholder):not(.ai-testing-table-measure-row)
    2. testing_coworker/table_template.py.tpl _locate_row: defensive upgrade
       — when snapshot's row is a bare "...-table-tbody tr" (no :not() filters),
       replace it with _TBODY_TR_NO_MEASURE_SEL (which has the filters).

Test coverage:
    1. yaml file has :not() filters in table.row (regression guard)
    2. _locate_row's selector resolution logic upgrades bare selectors
    3. _locate_row's selector resolution preserves already-filtered selectors
    4. _locate_row's selector resolution preserves non-tbody selectors
    5. _locate_row's selector resolution falls back to _TBODY_TR_NO_MEASURE_SEL
       when snapshot row is empty
"""
import os
import re
import pytest


_YAML_PATH = os.path.join(
    os.path.dirname(__file__), '..', '..',
    'config', 'scan_profiles', 'testing_coworker.yaml'
)
_YAML_PATH = os.path.normpath(_YAML_PATH)

_TPL_PATH = os.path.join(
    os.path.dirname(__file__), '..', '..',
    'src', 'mcp_server', 'projects', 'testing_coworker',
    'templates', 'table_template.py.tpl'
)
_TPL_PATH = os.path.normpath(_TPL_PATH)


def _resolve_row_selector(snap_row, tbody_tr_no_measure_sel):
    """Mirror of _locate_row's selector resolution logic (P-Fix-SnapshotRowUpgrade).

    Replicates the decision logic from
    projects/testing_coworker/templates/table_template.py.tpl so we can
    unit-test it without a live Playwright Page.

    Args:
        snap_row: The value of semantic_snapshot.table.row (str or "").
        tbody_tr_no_measure_sel: The _TBODY_TR_NO_MEASURE_SEL constant
            (passed in so the test can vary the css prefix).

    Returns:
        The resolved row selector string.
    """
    if snap_row and "table-tbody tr" in snap_row and ":not(" not in snap_row:
        return tbody_tr_no_measure_sel
    return snap_row or (tbody_tr_no_measure_sel + ", .el-table__body tr:not(.el-table__empty-row)")


class TestYamlRowSelectorUpgrade:
    """Tests for the testing_coworker.yaml row selector (regression guard)."""

    def test_yaml_exists(self):
        """Sanity check — yaml file must exist."""
        assert os.path.exists(_YAML_PATH), f"testing_coworker.yaml missing at {_YAML_PATH}"

    def test_yaml_row_has_measure_exclusion(self):
        """yaml table.row must include :not(.ai-testing-table-measure-row).

        Without this filter, .first matches antd's measure-row (height=0,
        aria-hidden=true) → click times out. See P-Fix-MeasureRowInSnapshot
        comment in the yaml.
        """
        with open(_YAML_PATH, encoding='utf-8') as f:
            content = f.read()
        # Match: row: "..." (within the table: block)
        m = re.search(r'^\s*row:\s*"([^"]+)"', content, re.MULTILINE)
        assert m, "table.row field not found in testing_coworker.yaml"
        row_sel = m.group(1)
        assert "ai-testing-table-measure-row" in row_sel, (
            "table.row must exclude .ai-testing-table-measure-row — "
            "otherwise .first matches the measure row and click times out. "
            f"Actual row selector: {row_sel}"
        )
        assert "ai-testing-table-placeholder" in row_sel, (
            "table.row must exclude .ai-testing-table-placeholder — "
            "otherwise .first matches the 'No data' placeholder row. "
            f"Actual row selector: {row_sel}"
        )

    def test_yaml_row_targets_tbody_tr(self):
        """yaml table.row must target tbody tr (not a different element)."""
        with open(_YAML_PATH, encoding='utf-8') as f:
            content = f.read()
        m = re.search(r'^\s*row:\s*"([^"]+)"', content, re.MULTILINE)
        assert m
        row_sel = m.group(1)
        assert "ai-testing-table-tbody tr" in row_sel, (
            f"row selector must target .ai-testing-table-tbody tr, got: {row_sel}"
        )


class TestLocateRowSelectorResolution:
    """Tests for _locate_row's selector resolution logic (P-Fix-SnapshotRowUpgrade)."""

    TBODY_SEL = ".ai-testing-table-tbody tr:not(.ai-testing-table-placeholder):not(.ai-testing-table-measure-row)"

    def test_bare_tbody_tr_selector_upgraded(self):
        """Bare '.ai-testing-table-tbody tr' (no :not() filters) → upgraded.

        This is the bug scenario from runGuid=426c9551 Step3:
        snapshot had row='.ai-testing-table-tbody tr' → .first matched
        the measure row → click timed out.
        """
        snap_row = ".ai-testing-table-tbody tr"
        result = _resolve_row_selector(snap_row, self.TBODY_SEL)
        assert result == self.TBODY_SEL, (
            "Bare '...-table-tbody tr' selector must be upgraded to "
            "_TBODY_TR_NO_MEASURE_SEL so measure/placeholder rows are excluded."
        )
        # Critical: the upgraded selector must have the :not() filters
        assert ":not(" in result
        assert "ai-testing-table-measure-row" in result
        assert "ai-testing-table-placeholder" in result

    def test_already_filtered_selector_preserved(self):
        """Selector with :not() filters → kept as-is (no double upgrade)."""
        snap_row = ".ai-testing-table-tbody tr:not(.ai-testing-table-placeholder):not(.ai-testing-table-measure-row)"
        result = _resolve_row_selector(snap_row, self.TBODY_SEL)
        assert result == snap_row, (
            "Selector that already has :not() filters must be preserved as-is."
        )

    def test_different_table_row_selector_preserved(self):
        """Non-tbody selector (e.g., '.ai-testing-table-row') → preserved.

        Some snapshots use .ai-testing-table-row (a row class) instead of
        tbody tr. The defensive upgrade only triggers on 'table-tbody tr'
        patterns, so other selectors are preserved unchanged.
        """
        snap_row = ".ai-testing-table-row"
        result = _resolve_row_selector(snap_row, self.TBODY_SEL)
        assert result == snap_row, (
            "Non-tbody selectors must be preserved as-is."
        )

    def test_empty_snapshot_row_falls_back_to_default(self):
        """Empty snapshot row → falls back to _TBODY_TR_NO_MEASURE_SEL + el-table fallback."""
        snap_row = ""
        result = _resolve_row_selector(snap_row, self.TBODY_SEL)
        assert self.TBODY_SEL in result, (
            "Empty snapshot row must fall back to _TBODY_TR_NO_MEASURE_SEL."
        )
        assert ".el-table__body tr:not(.el-table__empty-row)" in result, (
            "Empty snapshot row must also include el-table fallback."
        )

    def test_none_snapshot_row_falls_back_to_default(self):
        """None snapshot row → same as empty (falls back to default)."""
        snap_row = None
        result = _resolve_row_selector(snap_row or "", self.TBODY_SEL)
        assert self.TBODY_SEL in result

    def test_bare_ant_prefix_tbody_tr_upgraded(self):
        """Bare '.ant-table-tbody tr' (legacy projects) → upgraded.

        The defensive logic must work for ANY css_prefix, not just ai-testing.
        """
        ant_tbody_sel = ".ant-table-tbody tr:not(.ant-table-placeholder):not(.ant-table-measure-row)"
        snap_row = ".ant-table-tbody tr"
        result = _resolve_row_selector(snap_row, ant_tbody_sel)
        assert result == ant_tbody_sel
        assert "ant-table-measure-row" in result
        assert "ant-table-placeholder" in result

    def test_bare_el_prefix_tbody_tr_upgraded(self):
        """Bare '.el-table-tbody tr' → upgraded (Element Plus projects)."""
        el_tbody_sel = ".el-table-tbody tr:not(.el-table-placeholder):not(.el-table-measure-row)"
        snap_row = ".el-table-tbody tr"
        result = _resolve_row_selector(snap_row, el_tbody_sel)
        assert result == el_tbody_sel

    def test_selector_with_partial_not_filter_preserved(self):
        """Selector with partial :not() filter → preserved (don't double-upgrade).

        If snapshot already has :not(.ai-testing-table-placeholder) but NOT
        :not(.ai-testing-table-measure-row), we DON'T upgrade — the caller
        is responsible for ensuring their selector is complete. Upgrading
        partially-filtered selectors would create confusing behavior.
        """
        snap_row = ".ai-testing-table-tbody tr:not(.ai-testing-table-placeholder)"
        result = _resolve_row_selector(snap_row, self.TBODY_SEL)
        assert result == snap_row, (
            "Selector with any :not() filter is preserved as-is — "
            "the defensive upgrade only triggers on bare selectors with NO filters."
        )


class TestTemplateDefensiveLogicPresent:
    """Tests that the defensive upgrade logic is present in the template file."""

    def test_template_has_snapshot_row_upgrade_logic(self):
        """table_template.py.tpl must contain the defensive upgrade logic.

        This is a regression guard — if someone refactors _locate_row and
        accidentally removes the upgrade logic, this test will catch it.
        """
        with open(_TPL_PATH, encoding='utf-8') as f:
            content = f.read()

        # The defensive upgrade condition must be present
        assert "table-tbody tr" in content, (
            "Template must check for 'table-tbody tr' pattern to detect bare selectors."
        )
        assert ":not(" in content, (
            "Template must check for ':not(' absence to detect bare selectors."
        )
        assert "_TBODY_TR_NO_MEASURE_SEL" in content or '_SEL["tbody_tr_no_measure"]' in content, (
            "Template must reference _TBODY_TR_NO_MEASURE_SEL or _SEL['tbody_tr_no_measure'] "
            "as the upgraded selector."
        )

    def test_template_has_p_fix_marker(self):
        """Template must have the P-Fix-SnapshotRowUpgrade marker comment.

        This helps future developers find the fix and understand its context.
        """
        with open(_TPL_PATH, encoding='utf-8') as f:
            content = f.read()
        assert "P-Fix-SnapshotRowUpgrade" in content, (
            "Template must have P-Fix-SnapshotRowUpgrade marker comment "
            "documenting the defensive upgrade logic."
        )


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
