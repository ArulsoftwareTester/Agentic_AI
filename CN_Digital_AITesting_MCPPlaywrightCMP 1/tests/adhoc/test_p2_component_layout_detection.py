"""Unit tests for P2-ComponentLayout: detect_component_layout + stamp_component_layout.

Validates that source_probe / snapshot_builder correctly detect antd
component-library layout quirks from .tsx source files and stamp them
onto the semantic snapshot.

Background (harness-runtime-executability-precheck spec, Task 11+12):
  Today's batch run exposed the "Cell not found: column=Extension Secret"
  failure: antd Table with ``scroll.y`` splits into a header <table> (with
  <thead>, 0 rows) and a body <table> (with rows, no <thead>). The harness's
  static scan had no idea this layout existed; runtime _locate_cell only
  learned the truth after a failure (P-Fix-SplitTableCell fallback).

  This fix adds a ``component_layout`` field to ``semantic_snapshot.table``
  (and ``.tabs``) that is auto-detected at harness scan time. When set to
  ``"antd_split_table"``, verify_runtime._locate_cell short-circuits to the
  ancestor-walk fast path BEFORE the empty-headers check fails — turning
  today's fallback into a fast path.

Test coverage:
  - detect_component_layout() with fixture .tsx files:
      - <Table scroll={{ y: 400 }}> → "antd_split_table"
      - <Tabs wrap={false}> → "tabs_no_wrap"
      - <Table virtual> → "virtualized_table"
      - components={{ VxeTable }} → "virtualized_table"
      - no layout markers → None
  - Idempotency: detect_component_layout() returns the same value on repeat calls
  - stamp_component_layout() idempotency: existing non-null value is not overwritten
  - stamp_component_layout() unknown container_type returns False
  - build_snapshot() includes component_layout in the table dict
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

# Add project root to path so we can import semantic_harness
PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))

from semantic_harness._65_dryrun.snapshot_builder import (
    build_snapshot,
    detect_component_layout,
)
from semantic_harness._30_probe.source_probe import stamp_component_layout


# ---------------------------------------------------------------------------
# Fixture builders — write a .tsx file with a specific layout marker
# ---------------------------------------------------------------------------


def _write_tsx(tmpdir: Path, name: str, content: str) -> str:
    """Write a .tsx fixture file under tmpdir and return its absolute path."""
    fixture = tmpdir / name
    fixture.parent.mkdir(parents=True, exist_ok=True)
    fixture.write_text(content, encoding="utf-8")
    return str(fixture)


_TABLE_SCROLL_Y_FIXTURE = """\
import React from 'react';
import { Table } from 'antd';
import type { ColumnsType } from 'antd/es/table';

const columns: ColumnsType<Data> = [
  { title: 'Name', dataIndex: 'name' },
  { title: 'Extension Secret', dataIndex: 'secret' },
];

export const AccountTable: React.FC<{ data: Data[] }> = ({ data }) => (
  <Table
    columns={columns}
    dataSource={data}
    rowKey="id"
    scroll={{ y: 400 }}
  />
);
"""

_TABS_WRAP_FALSE_FIXTURE = """\
import React from 'react';
import { Tabs } from 'antd';

export const SettingsTabs: React.FC = () => (
  <Tabs wrap={false} items={[
    { key: 'general', label: 'General', children: <div>General</div> },
    { key: 'advanced', label: 'Advanced', children: <div>Advanced</div> },
  ]} />
);
"""

_TABLE_VIRTUAL_FIXTURE = """\
import React from 'react';
import { Table } from 'antd';

export const VirtualDataTable: React.FC<{ data: Row[] }> = ({ data }) => (
  <Table
    virtual
    columns={columns}
    dataSource={data}
    pagination={false}
  />
);
"""

_VXE_TABLE_FIXTURE = """\
import React from 'react';
import { VxeTable, VxeColumn } from 'vxe-table';

export const VxeGrid: React.FC<{ rows: Row[] }> = ({ rows }) => (
  <VxeTable data={rows}>
    <VxeColumn field="name" title="Name" />
    <VxeColumn field="secret" title="Extension Secret" />
  </VxeTable>
);
"""

_NO_LAYOUT_FIXTURE = """\
import React from 'react';
import { Table } from 'antd';

export const PlainTable: React.FC<{ data: Row[] }> = ({ data }) => (
  <Table
    columns={columns}
    dataSource={data}
    rowKey="id"
  />
);
"""

# Fixture that contains BOTH scroll.y AND virtual — scroll.y wins (antd_split_table)
_TABLE_SCROLL_AND_VIRTUAL_FIXTURE = """\
import React from 'react';
import { Table } from 'antd';

export const SplitVirtualTable: React.FC<{ data: Row[] }> = ({ data }) => (
  <Table
    virtual
    columns={columns}
    dataSource={data}
    scroll={{ y: 800 }}
  />
);
"""


# ---------------------------------------------------------------------------
# detect_component_layout — table container_type
# ---------------------------------------------------------------------------


class TestDetectTableSplitTable(unittest.TestCase):
    """Detect antd_split_table from <Table scroll={{ y: N }}>.</Table>"""

    def test_scroll_y_400_detected(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            src = _write_tsx(Path(tmpdir), "AccountTable.tsx", _TABLE_SCROLL_Y_FIXTURE)
            result = detect_component_layout([src], "table")
            self.assertEqual(result, "antd_split_table")

    def test_scroll_y_with_extra_spaces(self):
        """Regex tolerates Prettier formatting variations (spaces around :)."""
        with tempfile.TemporaryDirectory() as tmpdir:
            src = _write_tsx(
                Path(tmpdir),
                "Spacing.tsx",
                "export const X = () => <Table scroll={{ y : 500 }} />;",
            )
            result = detect_component_layout([src], "table")
            self.assertEqual(result, "antd_split_table")


class TestDetectTableVirtualized(unittest.TestCase):
    """Detect virtualized_table from <Table virtual> or VxeTable."""

    def test_table_virtual_prop_detected(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            src = _write_tsx(Path(tmpdir), "Virtual.tsx", _TABLE_VIRTUAL_FIXTURE)
            result = detect_component_layout([src], "table")
            self.assertEqual(result, "virtualized_table")

    def test_vxe_table_detected(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            src = _write_tsx(Path(tmpdir), "Vxe.tsx", _VXE_TABLE_FIXTURE)
            result = detect_component_layout([src], "table")
            self.assertEqual(result, "virtualized_table")

    def test_scroll_y_takes_precedence_over_virtual(self):
        """When BOTH scroll.y AND virtual are present, scroll.y wins.

        Rationale: antd_split_table is the more impactful stamp (it unblocks
        _locate_cell immediately via the ancestor-walk fast path). A virtual
        table with scroll.y is still a split table at the DOM level.
        """
        with tempfile.TemporaryDirectory() as tmpdir:
            src = _write_tsx(
                Path(tmpdir), "SplitVirtual.tsx", _TABLE_SCROLL_AND_VIRTUAL_FIXTURE
            )
            result = detect_component_layout([src], "table")
            self.assertEqual(result, "antd_split_table")


# ---------------------------------------------------------------------------
# detect_component_layout — tab_list container_type
# ---------------------------------------------------------------------------


class TestDetectTabsNoWrap(unittest.TestCase):
    """Detect tabs_no_wrap from <Tabs wrap={false}>."""

    def test_wrap_false_detected(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            src = _write_tsx(Path(tmpdir), "Tabs.tsx", _TABS_WRAP_FALSE_FIXTURE)
            result = detect_component_layout([src], "tab_list")
            self.assertEqual(result, "tabs_no_wrap")

    def test_wrap_true_not_detected(self):
        """wrap={true} (or omitted) is the default — no layout quirk."""
        with tempfile.TemporaryDirectory() as tmpdir:
            src = _write_tsx(
                Path(tmpdir),
                "TabsDefault.tsx",
                "import { Tabs } from 'antd';\nexport const X = () => <Tabs items={[]} />;",
            )
            result = detect_component_layout([src], "tab_list")
            self.assertIsNone(result)


# ---------------------------------------------------------------------------
# detect_component_layout — no layout markers
# ---------------------------------------------------------------------------


class TestDetectNoLayout(unittest.TestCase):
    """No layout markers → None."""

    def test_plain_table_returns_none(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            src = _write_tsx(Path(tmpdir), "Plain.tsx", _NO_LAYOUT_FIXTURE)
            result = detect_component_layout([src], "table")
            self.assertIsNone(result)

    def test_empty_source_files_returns_none(self):
        self.assertIsNone(detect_component_layout([], "table"))
        self.assertIsNone(detect_component_layout([""], "table"))

    def test_nonexistent_file_returns_none(self):
        self.assertIsNone(
            detect_component_layout(["/nonexistent/file.tsx"], "table")
        )

    def test_unknown_container_type_returns_none(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            src = _write_tsx(Path(tmpdir), "Account.tsx", _TABLE_SCROLL_Y_FIXTURE)
            result = detect_component_layout([src], "form")
            self.assertIsNone(result)


# ---------------------------------------------------------------------------
# Idempotency
# ---------------------------------------------------------------------------


class TestDetectIdempotency(unittest.TestCase):
    """detect_component_layout is a pure read — same input → same output."""

    def test_repeated_calls_return_same_value(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            src = _write_tsx(Path(tmpdir), "Account.tsx", _TABLE_SCROLL_Y_FIXTURE)
            first = detect_component_layout([src], "table")
            second = detect_component_layout([src], "table")
            third = detect_component_layout([src], "table")
            self.assertEqual(first, second)
            self.assertEqual(second, third)
            self.assertEqual(first, "antd_split_table")


# ---------------------------------------------------------------------------
# build_snapshot — component_layout field present in table dict
# ---------------------------------------------------------------------------


class TestBuildSnapshotIncludesComponentLayout(unittest.TestCase):
    """build_snapshot() must include component_layout in table + tabs dicts."""

    def test_build_snapshot_table_has_component_layout_key(self):
        """Even when no layout is detected, the key must be present (None)."""
        with tempfile.TemporaryDirectory() as tmpdir:
            src = _write_tsx(Path(tmpdir), "Plain.tsx", _NO_LAYOUT_FIXTURE)
            element_registry = [{"source_file": src, "page": "Test"}]
            result = build_snapshot(element_registry, project="test_project")
            self.assertIn("table", result.snapshot)
            self.assertIn("component_layout", result.snapshot["table"])
            self.assertIsNone(result.snapshot["table"]["component_layout"])

    def test_build_snapshot_table_with_split_table(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            src = _write_tsx(Path(tmpdir), "Split.tsx", _TABLE_SCROLL_Y_FIXTURE)
            element_registry = [{"source_file": src, "page": "Account"}]
            result = build_snapshot(element_registry, project="test_project")
            self.assertEqual(
                result.snapshot["table"]["component_layout"],
                "antd_split_table",
            )

    def test_build_snapshot_tabs_has_component_layout_key(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            src = _write_tsx(Path(tmpdir), "Plain.tsx", _NO_LAYOUT_FIXTURE)
            element_registry = [{"source_file": src, "page": "Test"}]
            result = build_snapshot(element_registry, project="test_project")
            self.assertIn("tabs", result.snapshot)
            self.assertIn("component_layout", result.snapshot["tabs"])

    def test_build_snapshot_tabs_with_no_wrap(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            src = _write_tsx(Path(tmpdir), "Tabs.tsx", _TABS_WRAP_FALSE_FIXTURE)
            element_registry = [{"source_file": src, "page": "Settings"}]
            result = build_snapshot(element_registry, project="test_project")
            self.assertEqual(
                result.snapshot["tabs"]["component_layout"],
                "tabs_no_wrap",
            )


# ---------------------------------------------------------------------------
# stamp_component_layout — idempotency + edge cases
# ---------------------------------------------------------------------------


class TestStampComponentLayoutIdempotency(unittest.TestCase):
    """stamp_component_layout must not overwrite existing non-null values."""

    def test_unknown_container_type_returns_false(self):
        result = stamp_component_layout("Account", "form")
        self.assertFalse(result)

    def test_page_not_found_returns_false(self):
        """When _locate_page returns None, stamping returns False (no crash)."""
        with patch(
            "semantic_harness._30_probe.source_probe._locate_page", return_value=None
        ):
            result = stamp_component_layout("NonexistentPage", "table")
            self.assertFalse(result)

    def test_existing_non_null_value_not_overwritten(self):
        """If snapshot already has component_layout='antd_split_table',
        re-scanning is a no-op (returns True without overwriting)."""
        with tempfile.TemporaryDirectory() as tmpdir:
            notes_dir = Path(tmpdir) / "test_project" / "harness"
            notes_dir.mkdir(parents=True)
            snapshot_path = notes_dir / "snapshot.json"
            # Pre-existing snapshot with component_layout already set
            snapshot_path.write_text(
                json.dumps({
                    "project": "test_project",
                    "snapshot": {
                        "table": {
                            "container": ".ai-testing-table",
                            "component_layout": "antd_split_table",
                        }
                    },
                }),
                encoding="utf-8",
            )
            src = _write_tsx(
                notes_dir.parent, "Plain.tsx", _NO_LAYOUT_FIXTURE
            )

            # Patch _REPO_ROOT + _locate_page to use our tmpdir
            with patch(
                "semantic_harness._30_probe.source_probe._REPO_ROOT",
                Path(tmpdir),
            ), patch(
                "semantic_harness._30_probe.source_probe._locate_page",
                return_value=("test_project", notes_dir, snapshot_path, [Path(src)]),
            ):
                # Detection returns None (plain fixture), but existing value
                # must NOT be overwritten.
                result = stamp_component_layout("Test", "table")
                self.assertTrue(result)
                # Verify the snapshot still has the original value
                data = json.loads(snapshot_path.read_text(encoding="utf-8"))
                self.assertEqual(
                    data["snapshot"]["table"]["component_layout"],
                    "antd_split_table",
                )

    def test_stamps_new_value_when_field_missing(self):
        """When component_layout is missing, stamping writes the detected value."""
        with tempfile.TemporaryDirectory() as tmpdir:
            notes_dir = Path(tmpdir) / "test_project" / "harness"
            notes_dir.mkdir(parents=True)
            snapshot_path = notes_dir / "snapshot.json"
            # Pre-existing snapshot WITHOUT component_layout field
            snapshot_path.write_text(
                json.dumps({
                    "project": "test_project",
                    "snapshot": {
                        "table": {
                            "container": ".ai-testing-table",
                        }
                    },
                }),
                encoding="utf-8",
            )
            src = _write_tsx(
                notes_dir.parent, "Split.tsx", _TABLE_SCROLL_Y_FIXTURE
            )

            with patch(
                "semantic_harness._30_probe.source_probe._REPO_ROOT",
                Path(tmpdir),
            ), patch(
                "semantic_harness._30_probe.source_probe._locate_page",
                return_value=("test_project", notes_dir, snapshot_path, [Path(src)]),
            ):
                result = stamp_component_layout("Test", "table")
                self.assertTrue(result)
                data = json.loads(snapshot_path.read_text(encoding="utf-8"))
                self.assertEqual(
                    data["snapshot"]["table"]["component_layout"],
                    "antd_split_table",
                )

    def test_stamps_none_when_no_layout_detected(self):
        """When detection returns None, the field is set to None (explicit)."""
        with tempfile.TemporaryDirectory() as tmpdir:
            notes_dir = Path(tmpdir) / "test_project" / "harness"
            notes_dir.mkdir(parents=True)
            snapshot_path = notes_dir / "snapshot.json"
            snapshot_path.write_text(
                json.dumps({
                    "project": "test_project",
                    "snapshot": {"table": {"container": ".ai-testing-table"}},
                }),
                encoding="utf-8",
            )
            src = _write_tsx(
                notes_dir.parent, "Plain.tsx", _NO_LAYOUT_FIXTURE
            )

            with patch(
                "semantic_harness._30_probe.source_probe._REPO_ROOT",
                Path(tmpdir),
            ), patch(
                "semantic_harness._30_probe.source_probe._locate_page",
                return_value=("test_project", notes_dir, snapshot_path, [Path(src)]),
            ):
                # Returns False because detected is None
                result = stamp_component_layout("Test", "table")
                self.assertFalse(result)
                # Field is explicitly set to None
                data = json.loads(snapshot_path.read_text(encoding="utf-8"))
                self.assertIn("component_layout", data["snapshot"]["table"])
                self.assertIsNone(data["snapshot"]["table"]["component_layout"])


# ---------------------------------------------------------------------------
# Regex patterns (document the exact patterns used — guards against drift)
# ---------------------------------------------------------------------------


class TestRegexPatterns(unittest.TestCase):
    """Document the exact regex patterns used for layout detection.

    These tests guard against accidental pattern changes that would break
    detection. If the patterns are updated, these tests must be updated too.
    """

    def test_table_scroll_y_regex_pattern(self):
        from semantic_harness._65_dryrun.snapshot_builder import _TABLE_SCROLL_Y_RE
        # Must match common formatting variations (Prettier styles)
        self.assertTrue(_TABLE_SCROLL_Y_RE.search("scroll={{ y: 400 }}"))
        self.assertTrue(_TABLE_SCROLL_Y_RE.search("scroll={{ y: 400, x: 800 }}"))
        self.assertTrue(_TABLE_SCROLL_Y_RE.search("scroll={{ y : 500 }}"))
        self.assertTrue(_TABLE_SCROLL_Y_RE.search("scroll ={{ y: 400 }}"))
        # Must NOT match scroll={{ x: ... }} without y
        self.assertFalse(_TABLE_SCROLL_Y_RE.search("scroll={{ x: 800 }}"))

    def test_tabs_wrap_false_regex_pattern(self):
        from semantic_harness._65_dryrun.snapshot_builder import _TABS_WRAP_FALSE_RE
        self.assertTrue(_TABS_WRAP_FALSE_RE.search("wrap={false}"))
        self.assertTrue(_TABS_WRAP_FALSE_RE.search("<Tabs wrap={false}>"))
        # Must NOT match wrap={true} or wrap (no value)
        self.assertFalse(_TABS_WRAP_FALSE_RE.search("wrap={true}"))
        self.assertFalse(_TABS_WRAP_FALSE_RE.search("wrap"))

    def test_table_virtual_regex_pattern(self):
        from semantic_harness._65_dryrun.snapshot_builder import _TABLE_VIRTUAL_RE
        self.assertTrue(_TABLE_VIRTUAL_RE.search("<Table virtual />"))
        self.assertTrue(_TABLE_VIRTUAL_RE.search("<Table virtual columns={cols} />"))
        self.assertTrue(_TABLE_VIRTUAL_RE.search("<Table\n  virtual\n  columns={cols}\n/>"))
        # Must NOT match <Table> without virtual
        self.assertFalse(_TABLE_VIRTUAL_RE.search("<Table columns={cols} />"))

    def test_vxe_table_regex_pattern(self):
        from semantic_harness._65_dryrun.snapshot_builder import _VXE_TABLE_RE
        self.assertTrue(_VXE_TABLE_RE.search("import { VxeTable } from 'vxe-table'"))
        self.assertTrue(_VXE_TABLE_RE.search("<VxeTable data={rows}>"))
        self.assertTrue(_VXE_TABLE_RE.search("components={{ VxeTable }}"))
        # Must NOT match unrelated text
        self.assertFalse(_VXE_TABLE_RE.search("<Table>"))


if __name__ == "__main__":
    unittest.main()
