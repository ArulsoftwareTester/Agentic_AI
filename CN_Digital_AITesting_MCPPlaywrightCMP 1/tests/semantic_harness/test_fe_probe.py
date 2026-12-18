"""Unit tests for fe_probe.py — button text extraction regex.

Per spec §8.6.22, the original button regex `<Button[^>]*>...` failed on:
  1. Multi-line Button tags with embedded JSX like `icon={<ArrowLeftOutlined />}`
     — the `>` inside the icon attribute prematurely closed the opening tag.
  2. Mixed content like `<PlusOutlined /> Add Intent` — the `[^<{]` excluded
     `<`, so button text preceded by an icon was missed.

Fix: Use `(?:[^>{}]|{[^}]*})*` for attributes (allows `>` inside `{...}`),
capture full inner content `(.*?)`, then post-process to strip JSX tags.

Phase 1A (2026-07-29): Added element-level extraction tests for Form.Item
(label/name/rules/field_type/container_anchor/element_id/source_line_range),
table columns (dataIndex/sorter/filter), modal_trigger detection, and
search_input extraction.
"""
from __future__ import annotations

import pytest
from pathlib import Path

from semantic_harness._10_source_probe.fe_probe import (
    _BUTTON_TEXT_RE,
    _INLINE_JSX_TAG_RE,
    _LEADING_JSX_TAG_RE,
    _find_table_blocks,
    _normalize_table_id_label,
    _compute_table_id,
    probe_page_component,
    LabelEntry,
)


# ── Button regex: multi-line with icon attribute (spec §8.6.22 bug 1) ────────

class TestButtonRegexMultiLineWithIcon:
    """Bug: `<Button icon={<X />}>Text</Button>` failed because `[^>]*`
    stopped at the first `>` inside `<X />`."""

    def test_button_with_icon_attribute_extracts_text(self):
        """Button with `icon={<X />}` should extract visible text."""
        content = '''
<Button
    type="text"
    icon={<ArrowLeftOutlined />}
    onClick={handleGoBack}
    className={styles.backButton}
>
    Breaking Changes
</Button>
'''
        matches = list(_BUTTON_TEXT_RE.finditer(content))
        assert len(matches) == 1, f"Expected 1 match, got {len(matches)}"
        # Post-process to extract visible text
        raw_inner = matches[0].group(1)
        text = _LEADING_JSX_TAG_RE.sub("", raw_inner).strip()
        text = _INLINE_JSX_TAG_RE.sub("", text).strip()
        assert text == "Breaking Changes"

    def test_button_with_multiple_brace_attributes(self):
        """Button with multiple `{...}` attributes should extract text."""
        content = '<Button icon={<X />} onClick={fn} className={cls}>Save</Button>'
        matches = list(_BUTTON_TEXT_RE.finditer(content))
        assert len(matches) == 1
        assert "Save" in matches[0].group(1)


# ── Button regex: mixed content with icon + text (spec §8.6.22 bug 2) ────────

class TestButtonRegexMixedContent:
    """Bug: `<PlusOutlined /> Add Intent` — `[^<{]` excluded `<`, so button
    text preceded by an icon was missed entirely."""

    def test_button_with_leading_icon_extracts_text(self):
        """`<Icon /> Add Intent` should extract 'Add Intent' after stripping
        the leading JSX tag."""
        content = '<Button><PlusOutlined className="mr-1" /> Add Intent</Button>'
        matches = list(_BUTTON_TEXT_RE.finditer(content))
        assert len(matches) == 1
        raw_inner = matches[0].group(1)
        # Strip leading JSX tag
        text = _LEADING_JSX_TAG_RE.sub("", raw_inner).strip()
        text = _INLINE_JSX_TAG_RE.sub("", text).strip()
        assert text == "Add Intent"

    def test_button_with_inline_icon_only_skipped(self):
        """Button with ONLY an icon (no text) should produce no label."""
        content = '<Button><PlusOutlined /></Button>'
        matches = list(_BUTTON_TEXT_RE.finditer(content))
        assert len(matches) == 1
        raw_inner = matches[0].group(1)
        text = _LEADING_JSX_TAG_RE.sub("", raw_inner).strip()
        text = _INLINE_JSX_TAG_RE.sub("", text).strip()
        # After stripping JSX, no visible text remains
        assert text == ""


# ── Button regex: regression — simple buttons still work ─────────────────────

class TestButtonRegexSimpleButtons:
    """Regression: simple buttons (no icons, no multi-line) should still
    extract correctly after the regex fix."""

    def test_simple_button(self):
        content = '<Button>Save</Button>'
        matches = list(_BUTTON_TEXT_RE.finditer(content))
        assert len(matches) == 1
        assert "Save" in matches[0].group(1)

    def test_button_with_type_attribute(self):
        content = '<Button type="primary">Submit</Button>'
        matches = list(_BUTTON_TEXT_RE.finditer(content))
        assert len(matches) == 1
        assert "Submit" in matches[0].group(1)

    def test_multiple_buttons_in_content(self):
        content = '<Button>Save</Button> and <Button>Cancel</Button>'
        matches = list(_BUTTON_TEXT_RE.finditer(content))
        assert len(matches) == 2


# ── Integration: probe_page_component extracts button labels ─────────────────

class TestProbePageComponentButtonExtraction:
    """Integration test: probe_page_component correctly extracts button labels
    from a synthetic page file, including multi-line + icon buttons."""

    def test_extract_button_with_icon_and_multiline(self, tmp_path):
        """Probe a page with a multi-line Button + icon → extract 'Breaking Changes'."""
        page_file = tmp_path / "TestPage.tsx"
        page_file.write_text('''
import React from 'react';
import { Button } from 'antd';
import { ArrowLeftOutlined } from '@ant-design/icons';

const TestPage = () => (
    <div>
        <Button
            type="text"
            icon={<ArrowLeftOutlined />}
            onClick={handleGoBack}
        >
            Breaking Changes
        </Button>
    </div>
);
export default TestPage;
''', encoding="utf-8")
        labels, components = probe_page_component(page_file, "TestPage", tmp_path)
        button_labels = [l.label for l in labels if l.label_type == "button"]
        assert "Breaking Changes" in button_labels, \
            f"Expected 'Breaking Changes' in button labels, got: {button_labels}"

    def test_extract_button_with_leading_icon(self, tmp_path):
        """Probe a page with `<Icon /> Add Intent` → extract 'Add Intent'."""
        page_file = tmp_path / "TestPage.tsx"
        page_file.write_text('''
import React from 'react';
import { Button } from 'antd';
import { PlusOutlined } from '@ant-design/icons';

const TestPage = () => (
    <Button onClick={addIntent}>
        <PlusOutlined className="mr-1" /> Add Intent
    </Button>
);
export default TestPage;
''', encoding="utf-8")
        labels, components = probe_page_component(page_file, "TestPage", tmp_path)
        button_labels = [l.label for l in labels if l.label_type == "button"]
        assert "Add Intent" in button_labels, \
            f"Expected 'Add Intent' in button labels, got: {button_labels}"

    def test_skip_icon_only_button(self, tmp_path):
        """Button with only an icon (no text) should produce no button label."""
        page_file = tmp_path / "TestPage.tsx"
        page_file.write_text('''
import React from 'react';
import { Button } from 'antd';
import { PlusOutlined } from '@ant-design/icons';

const TestPage = () => (
    <Button onClick={add}>
        <PlusOutlined />
    </Button>
);
export default TestPage;
''', encoding="utf-8")
        labels, components = probe_page_component(page_file, "TestPage", tmp_path)
        button_labels = [l.label for l in labels if l.label_type == "button"]
        assert button_labels == [], \
            f"Expected no button labels for icon-only button, got: {button_labels}"


# ── Phase 1A: Form.Item element-level extraction ────────────────────────────

class TestFormItemElementLevelExtraction:
    """Phase 1A: probe_page_component extracts element-level fields from
    <Form.Item> blocks: label, name, rules, field_type, container_anchor,
    element_id, source_file, source_line_range.

    Verifies spec §1A Task 1.1: each Form.Item is a discrete element with
    full metadata, not just a label string.
    """

    def test_form_item_extracts_label_name_rules_field_type(self, tmp_path):
        """Form.Item with label/name/rules/child Input → form_field element
        with field_type=text, field_name=name attr, validators from rules."""
        page_file = tmp_path / "TestForm.tsx"
        page_file.write_text('''
import React from 'react';
import { Form, Input, Modal } from 'antd';

const TestForm = () => (
    <Modal title="Add Environment" visible={true}>
        <Form>
            <Form.Item
                label="Environment Name"
                name="environmentName"
                rules={[
                    { required: true, message: 'Please input environment name!' },
                    { max: 50, message: 'Cannot exceed 50 characters!' },
                ]}
            >
                <Input placeholder="Please input environment name" />
            </Form.Item>
        </Form>
    </Modal>
);
export default TestForm;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestForm", tmp_path)
        form_fields = [l for l in labels if l.element_type == "form_field"]
        assert len(form_fields) == 1, f"Expected 1 form_field, got {len(form_fields)}"
        el = form_fields[0]
        assert el.label == "Environment Name"
        assert el.field_name == "environmentName"
        assert el.field_type == "text"
        # validators: required + max:50
        rules = [v["rule"] for v in el.validators]
        assert "required" in rules
        assert "max" in rules
        max_rule = next(v for v in el.validators if v["rule"] == "max")
        assert max_rule.get("value") == "50"
        # container_anchor: Modal title
        assert el.container_anchor == "Add Environment"
        # element_id is non-empty 12-char hash
        assert len(el.element_id) == 12
        # source_file is absolute path
        assert str(page_file.resolve()) == el.source_file
        # source_line_range is "N-M"
        assert "-" in el.source_line_range
        start, end = el.source_line_range.split("-")
        assert int(start) > 0
        assert int(end) > int(start)

    def test_form_item_textarea_field_type(self, tmp_path):
        """Form.Item with Input.TextArea child → field_type=textarea."""
        page_file = tmp_path / "TestForm.tsx"
        page_file.write_text('''
import React from 'react';
import { Form, Input } from 'antd';

const TestForm = () => (
    <Form>
        <Form.Item label="Description" name="description">
            <Input.TextArea rows={3} maxLength={200} />
        </Form.Item>
    </Form>
);
export default TestForm;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestForm", tmp_path)
        form_fields = [l for l in labels if l.element_type == "form_field"]
        assert len(form_fields) == 1
        assert form_fields[0].field_type == "textarea"
        assert form_fields[0].field_name == "description"

    def test_form_item_select_field_type(self, tmp_path):
        """Form.Item with Select child → field_type=select."""
        page_file = tmp_path / "TestForm.tsx"
        page_file.write_text('''
import React from 'react';
import { Form, Select } from 'antd';

const TestForm = () => (
    <Form>
        <Form.Item label="Status" name="status">
            <Select>
                <Select.Option value="active">Active</Select.Option>
            </Select>
        </Form.Item>
    </Form>
);
export default TestForm;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestForm", tmp_path)
        form_fields = [l for l in labels if l.element_type == "form_field"]
        assert len(form_fields) == 1
        assert form_fields[0].field_type == "select"

    def test_form_item_switch_field_type(self, tmp_path):
        """Form.Item with Switch child → field_type=switch."""
        page_file = tmp_path / "TestForm.tsx"
        page_file.write_text('''
import React from 'react';
import { Form, Switch } from 'antd';

const TestForm = () => (
    <Form>
        <Form.Item label="Is Default" name="isDefault" valuePropName="checked">
            <Switch />
        </Form.Item>
    </Form>
);
export default TestForm;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestForm", tmp_path)
        form_fields = [l for l in labels if l.element_type == "form_field"]
        assert len(form_fields) == 1
        assert form_fields[0].field_type == "switch"

    def test_form_item_url_type_validator(self, tmp_path):
        """Form.Item with rules=[{type:'url'}] → validator {rule:type, value:url}."""
        page_file = tmp_path / "TestForm.tsx"
        page_file.write_text('''
import React from 'react';
import { Form, Input } from 'antd';

const TestForm = () => (
    <Form>
        <Form.Item
            label="Server URL"
            name="serverUrl"
            rules={[{ required: true, message: 'Required!' }, { type: 'url', message: 'Invalid URL!' }]}
        >
            <Input />
        </Form.Item>
    </Form>
);
export default TestForm;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestForm", tmp_path)
        form_fields = [l for l in labels if l.element_type == "form_field"]
        assert len(form_fields) == 1
        type_rules = [v for v in form_fields[0].validators if v["rule"] == "type"]
        assert len(type_rules) == 1
        assert type_rules[0].get("value") == "url"

    def test_form_item_without_label_skipped(self, tmp_path):
        """Form.Item without label attribute → skipped (no element emitted)."""
        page_file = tmp_path / "TestForm.tsx"
        page_file.write_text('''
import React from 'react';
import { Form, Input } from 'antd';

const TestForm = () => (
    <Form>
        <Form.Item name="noLabel">
            <Input />
        </Form.Item>
    </Form>
);
export default TestForm;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestForm", tmp_path)
        form_fields = [l for l in labels if l.element_type == "form_field"]
        assert len(form_fields) == 0, "Form.Item without label should be skipped"

    def test_multiple_form_items_in_same_form(self, tmp_path):
        """Multiple Form.Item elements in same Form → multiple form_field elements."""
        page_file = tmp_path / "TestForm.tsx"
        page_file.write_text('''
import React from 'react';
import { Form, Input } from 'antd';

const TestForm = () => (
    <Form>
        <Form.Item label="Name" name="name"><Input /></Form.Item>
        <Form.Item label="Email" name="email"><Input /></Form.Item>
        <Form.Item label="Age" name="age"><Input /></Form.Item>
    </Form>
);
export default TestForm;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestForm", tmp_path)
        form_fields = [l for l in labels if l.element_type == "form_field"]
        assert len(form_fields) == 3
        labels_extracted = {f.label for f in form_fields}
        assert labels_extracted == {"Name", "Email", "Age"}

    def test_element_id_is_stable(self, tmp_path):
        """Same Form.Item in same page/container → same element_id across runs."""
        page_file = tmp_path / "TestForm.tsx"
        page_file.write_text('''
import React from 'react';
import { Form, Input } from 'antd';
const TestForm = () => (
    <Form><Form.Item label="Name" name="name"><Input /></Form.Item></Form>
);
export default TestForm;
''', encoding="utf-8")
        labels1, _ = probe_page_component(page_file, "TestForm", tmp_path)
        labels2, _ = probe_page_component(page_file, "TestForm", tmp_path)
        id1 = labels1[0].element_id
        id2 = labels2[0].element_id
        assert id1 == id2, "element_id must be stable across runs"

    def test_backward_compat_label_type_preserved(self, tmp_path):
        """Old `label_type` field still populated with old values for backward compat."""
        page_file = tmp_path / "TestForm.tsx"
        page_file.write_text('''
import React from 'react';
import { Form, Input } from 'antd';
const TestForm = () => (
    <Form><Form.Item label="Name" name="name"><Input /></Form.Item></Form>
);
export default TestForm;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestForm", tmp_path)
        form_fields = [l for l in labels if l.element_type == "form_field"]
        assert len(form_fields) == 1
        # Old label_type value preserved
        assert form_fields[0].label_type == "form_label"


# ── Phase 1A: Table column extraction with dataIndex/sorter/filter ──────────

class TestTableColumnExtraction:
    """Phase 1A: table columns extracted with dataIndex, sorter, filter flags."""

    def test_table_column_with_dataindex(self, tmp_path):
        """Table column with title + dataIndex → table_column element with field_name."""
        page_file = tmp_path / "TestTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Name', dataIndex: 'name', key: 'name' },
    { title: 'Age', dataIndex: 'age', key: 'age' },
];
const TestTable = () => <Table columns={columns} />;
export default TestTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 2
        names = {c.label for c in columns}
        assert names == {"Name", "Age"}
        # dataIndex captured as field_name
        for c in columns:
            assert c.field_name, f"field_name (dataIndex) should be non-empty for {c.label}"

    def test_table_column_with_sorter_flag(self, tmp_path):
        """Table column with sorter:true → validator {rule:sortable}."""
        page_file = tmp_path / "TestTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Name', dataIndex: 'name', sorter: true },
];
const TestTable = () => <Table columns={columns} />;
export default TestTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 1
        rules = [v["rule"] for v in columns[0].validators]
        assert "sortable" in rules

    def test_table_column_backward_compat_label_type(self, tmp_path):
        """Table column old label_type still = 'table_header' for backward compat."""
        page_file = tmp_path / "TestTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [{ title: 'Name', dataIndex: 'name' }];
const TestTable = () => <Table columns={columns} />;
export default TestTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 1
        assert columns[0].label_type == "table_header"

    def test_sample_table_data_not_extracted(self, tmp_path):
        """P-Fix-SampleTableData: CONSTANT_CASE table column arrays (teaching
        preview data in doc pages) must NOT be extracted as table_column.

        Bug (2026-08-02): Tips.tsx declares ``const ORDERS_TABLE_COLUMNS = [``
        with ``{ title: 'Order #', dataIndex: 'orderNo' }`` etc. for a live
        Ant Design Table preview inside a teaching scenario. fe_probe scanned
        these as real Tips-page columns → case generator emitted sort_asc /
        verify_cell / filter_by cases for a table that does not exist on the
        page. Fix: detect CONSTANT_CASE variable names ending in TABLE_COLUMNS
        / TABLE_DATA / etc. in the 500 chars before the match and skip.
        """
        page_file = tmp_path / "Tips.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
// Sample table data for scenario 4 (HTML preview)
const ORDERS_TABLE_COLUMNS = [
    { title: 'Order #', dataIndex: 'orderNo', key: 'orderNo' },
    { title: 'Customer', dataIndex: 'customer', key: 'customer' },
    { title: 'Total', dataIndex: 'total', key: 'total' },
    { title: 'Actions', dataIndex: 'actions', key: 'actions' },
];
const ORDERS_TABLE_DATA = [
    { key: '1', orderNo: 'ORD-001', customer: 'Acme Corp', total: '$1,200', actions: 'edit' },
];
const Tips = () => (
    <div>
        <Table columns={ORDERS_TABLE_COLUMNS} dataSource={ORDERS_TABLE_DATA} />
    </div>
);
export default Tips;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "Tips", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 0, (
            f"Sample ORDERS_TABLE_COLUMNS must NOT be extracted as table_column, "
            f"got: {[c.label for c in columns]}"
        )

    def test_business_table_still_extracted_alongside_sample(self, tmp_path):
        """Real business columns (camelCase const) must still be extracted even
        when the same file also has a CONSTANT_CASE sample array."""
        page_file = tmp_path / "MixedPage.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
// Sample table data for docs
const SAMPLE_TABLE_COLUMNS = [
    { title: 'Demo', dataIndex: 'demo', key: 'demo' },
];
// Real business table
const columns = [
    { title: 'Name', dataIndex: 'name', key: 'name' },
    { title: 'Status', dataIndex: 'status', key: 'status' },
];
const MixedPage = () => (
    <div>
        <Table columns={SAMPLE_TABLE_COLUMNS} dataSource={[]} size="small" pagination={false} />
        <Table columns={columns} dataSource={[]} />
    </div>
);
export default MixedPage;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "MixedPage", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        names = {c.label for c in columns}
        assert names == {"Name", "Status"}, (
            f"Only camelCase business columns should be extracted, got: {names}"
        )
        assert "Demo" not in names, "SAMPLE_TABLE_COLUMNS entry must be filtered"


# ── Phase 1A: Modal trigger detection ───────────────────────────────────────

class TestModalTriggerDetection:
    """Phase 1A: button whose onClick calls setShowModal(true) → element_type=modal_trigger."""

    def test_button_with_set_show_modal_is_modal_trigger(self, tmp_path):
        """Button with onClick={() => setShowModal(true)} → modal_trigger."""
        page_file = tmp_path / "TestPage.tsx"
        page_file.write_text('''
import React from 'react';
import { Button } from 'antd';
const TestPage = () => (
    <Button onClick={() => setShowModal(true)}>Add New</Button>
);
export default TestPage;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestPage", tmp_path)
        modal_triggers = [l for l in labels if l.element_type == "modal_trigger"]
        assert len(modal_triggers) == 1
        assert modal_triggers[0].label == "Add New"
        # Backward compat: label_type still "button"
        assert modal_triggers[0].label_type == "button"

    def test_button_without_modal_handler_is_plain_button(self, tmp_path):
        """Button with onClick that doesn't open a modal → element_type=button."""
        page_file = tmp_path / "TestPage.tsx"
        page_file.write_text('''
import React from 'react';
import { Button } from 'antd';
const TestPage = () => (
    <Button onClick={handleSave}>Save</Button>
);
export default TestPage;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestPage", tmp_path)
        plain_buttons = [l for l in labels if l.element_type == "button"]
        modal_triggers = [l for l in labels if l.element_type == "modal_trigger"]
        assert len(plain_buttons) == 1
        assert len(modal_triggers) == 0


# ── Phase 1A: Search input extraction ───────────────────────────────────────

class TestSearchInputExtraction:
    """Phase 1A: <Input.Search> extracted as search_input element."""

    def test_input_search_extracted_as_search_input(self, tmp_path):
        """<Input.Search placeholder="Search..."> → search_input element."""
        page_file = tmp_path / "TestPage.tsx"
        page_file.write_text('''
import React from 'react';
import { Input } from 'antd';
const TestPage = () => (
    <Input.Search placeholder="Search by name" onSearch={handleSearch} />
);
export default TestPage;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestPage", tmp_path)
        search_inputs = [l for l in labels if l.element_type == "search_input"]
        assert len(search_inputs) == 1
        assert search_inputs[0].field_type == "search"
        # Label is the placeholder text
        assert search_inputs[0].label == "Search by name"


# ── P-Fix-CodeLabelFilter (2026-08-01): code-identifier label filtering ─────

class TestIsBusinessLabel:
    """P-Fix-CodeLabelFilter: _is_business_label filters out code-identifier
    labels that fe_probe mistakenly extracts from debug tables / filter tabs.

    Bug: 216 generated cases included nonsensical entries like
    "NewProjectOnline - 'form_executor' column behavior" (debug-table field),
    "CapabilityInsights - 'TargetType' column behavior" (PascalCase code field),
    "NewProjectOnline - '学习什么' column behavior" (Chinese debug-table column),
    "CapabilityInsights - 'flow' tab behavior" (project-name filter tab).
    """

    def test_business_label_passes(self):
        """Common business labels should pass through."""
        from semantic_harness._10_source_probe.fe_probe import _is_business_label
        assert _is_business_label("Save") is True
        assert _is_business_label("Edit") is True
        assert _is_business_label("Cancel") is True
        assert _is_business_label("Test Case ID") is True
        assert _is_business_label("Is Default Account") is True
        assert _is_business_label("Environment") is True
        assert _is_business_label("Module") is True
        assert _is_business_label("Save Ontology") is True
        assert _is_business_label("Add Terminology") is True

    def test_empty_label_rejected(self):
        from semantic_harness._10_source_probe.fe_probe import _is_business_label
        assert _is_business_label("") is False
        assert _is_business_label("   ") is False

    def test_snake_case_rejected(self):
        """snake_case code identifiers should be rejected (form_executor)."""
        from semantic_harness._10_source_probe.fe_probe import _is_business_label
        assert _is_business_label("form_executor") is False
        assert _is_business_label("page_executor") is False
        assert _is_business_label("table_executor") is False
        assert _is_business_label("modal_executor") is False
        assert _is_business_label("last_updated") is False

    def test_pascal_case_multi_word_rejected(self):
        """PascalCase multi-word code fields should be rejected (TargetType)."""
        from semantic_harness._10_source_probe.fe_probe import _is_business_label
        assert _is_business_label("TargetType") is False
        assert _is_business_label("LastUsedAt") is False
        assert _is_business_label("LastSeen") is False
        assert _is_business_label("IntentHint") is False
        assert _is_business_label("StepNo") is False
        assert _is_business_label("RunMode") is False

    def test_single_word_pascal_case_passes(self):
        """Single-word PascalCase like 'Save' / 'Edit' should pass.
        Only multi-word PascalCase (multiple uppercase-initiated segments)
        is rejected.
        """
        from semantic_harness._10_source_probe.fe_probe import _is_business_label
        assert _is_business_label("Save") is True
        assert _is_business_label("Edit") is True
        assert _is_business_label("Cancel") is True
        assert _is_business_label("Reset") is True
        assert _is_business_label("Search") is True

    def test_pure_cjk_rejected(self):
        """Pure CJK labels should be rejected (English-only UI rule)."""
        from semantic_harness._10_source_probe.fe_probe import _is_business_label
        assert _is_business_label("学习什么") is False
        assert _is_business_label("触发条件") is False
        assert _is_business_label("问题/局限") is False
        assert _is_business_label("价值") is False
        assert _is_business_label("层级") is False
        assert _is_business_label("反哺通道") is False
        assert _is_business_label("指标") is False
        assert _is_business_label("说明") is False
        assert _is_business_label("环节") is False
        assert _is_business_label("工作内容") is False
        assert _is_business_label("用途") is False
        assert _is_business_label("取消") is False

    def test_mixed_cjk_english_passes(self):
        """Labels mixing CJK and English (e.g., 'Add 项目') are borderline;
        we let them through because they contain English. The pure-CJK check
        only rejects labels with NO ASCII letters.
        """
        from semantic_harness._10_source_probe.fe_probe import _is_business_label
        # Mixed CJK + English: passes (has ASCII letters)
        assert _is_business_label("Add 项目") is True

    def test_project_name_filter_tab_rejected(self):
        """Known project names used as filter tabs should be rejected."""
        from semantic_harness._10_source_probe.fe_probe import _is_business_label
        assert _is_business_label("flow") is False
        assert _is_business_label("oneforma") is False
        assert _is_business_label("ups") is False
        assert _is_business_label("intune") is False
        assert _is_business_label("wcx") is False

    def test_context_name_filter_tab_rejected(self):
        """Known executor context names used as filter tabs should be rejected."""
        from semantic_harness._10_source_probe.fe_probe import _is_business_label
        assert _is_business_label("form") is False
        assert _is_business_label("table") is False
        assert _is_business_label("page") is False
        assert _is_business_label("modal") is False

    def test_status_value_tab_rejected(self):
        """Status value tabs containing ' = ' should be rejected."""
        from semantic_harness._10_source_probe.fe_probe import _is_business_label
        assert _is_business_label("1 = NoBuilder") is False
        assert _is_business_label("2 = TemplateMissing") is False


class TestIsBusinessLabelWithFixture:
    """End-to-end extraction tests with proper tmp_path fixture."""

    def test_debug_table_column_not_extracted(self, tmp_path):
        """End-to-end: debug-table columns filtered out."""
        from semantic_harness._10_source_probe.fe_probe import probe_page_component
        page_file = tmp_path / "DebugTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const DebugTable = () => (
    <Table
        columns={[
            { title: 'Project', dataIndex: 'project', key: 'project' },
            { title: 'form_executor', dataIndex: 'formExecutor', key: 'formExecutor', align: 'center' },
            { title: 'page_executor', dataIndex: 'pageExecutor', key: 'pageExecutor', align: 'center' },
            { title: 'TargetType', dataIndex: 'targetType', key: 'targetType' },
            { title: 'Last Updated', dataIndex: 'lastUpdated', key: 'lastUpdated' },
        ]}
        dataSource={[]}
    />
);
export default DebugTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "DebugTable", tmp_path)
        column_labels = [l.label for l in labels if l.element_type == "table_column"]
        # Business labels → extracted
        assert "Project" in column_labels
        assert "Last Updated" in column_labels
        # Code identifiers → filtered out
        assert "form_executor" not in column_labels
        assert "page_executor" not in column_labels
        assert "TargetType" not in column_labels

    def test_filter_tab_not_extracted(self, tmp_path):
        """End-to-end: project-name / context-name filter tabs filtered out."""
        from semantic_harness._10_source_probe.fe_probe import probe_page_component
        page_file = tmp_path / "Insights.tsx"
        page_file.write_text('''
import React from 'react';
import { Tabs } from 'antd';
const Insights = () => (
    <Tabs items={[
        { key: 'all', label: 'All Projects' },
        { key: 'flow', label: 'flow' },
        { key: 'oneforma', label: 'oneforma' },
        { key: 'ups', label: 'ups' },
        { key: 'all_ctx', label: 'All Contexts' },
        { key: 'form_ctx', label: 'form' },
        { key: 'table_ctx', label: 'table' },
        { key: 'status1', label: '1 = NoBuilder' },
    ]} />
);
export default Insights;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "Insights", tmp_path)
        tab_labels = [l.label for l in labels if l.element_type == "tab"]
        # Business labels → extracted
        assert "All Projects" in tab_labels
        assert "All Contexts" in tab_labels
        # Filter value tabs → filtered out
        assert "flow" not in tab_labels
        assert "oneforma" not in tab_labels
        assert "ups" not in tab_labels
        assert "form" not in tab_labels
        assert "table" not in tab_labels
        assert "1 = NoBuilder" not in tab_labels


# ── Task 2.1 (2026-08-02): Documentation page skip ──────────────────────────

class TestDocumentationPageSkip:
    """Task 2.1: Documentation pages (CoachOnce, Tips, HowItWorks, etc.) are
    display-only — skip business element extraction (table_column, form_field,
    button, search_input). Only tab extraction is kept (for navigation
    verification).

    Bug: fe_probe was extracting sample tables, demo forms, and documentation
    buttons from doc pages, generating nonsensical cases like "sort_asc 'Order
    #' column" on Tips page (which has no real business table).
    """

    def test_doc_page_skips_table_column_extraction(self, tmp_path):
        """CoachOnce page with a table → no table_column elements extracted."""
        page_file = tmp_path / "CoachOnce.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Step', dataIndex: 'step', key: 'step' },
    { title: 'Action', dataIndex: 'action', key: 'action' },
];
const CoachOnce = () => (
    <div>
        <Table columns={columns} dataSource={[]} />
    </div>
);
export default CoachOnce;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "CoachOnce", tmp_path)
        table_columns = [l for l in labels if l.element_type == "table_column"]
        assert len(table_columns) == 0, (
            f"Documentation page CoachOnce should NOT extract table_column, "
            f"got: {[c.label for c in table_columns]}"
        )

    def test_doc_page_skips_form_field_extraction(self, tmp_path):
        """CoachOnce page with a Form.Item → no form_field elements extracted."""
        page_file = tmp_path / "CoachOnce.tsx"
        page_file.write_text('''
import React from 'react';
import { Form, Input } from 'antd';
const CoachOnce = () => (
    <Form>
        <Form.Item label="Demo Input" name="demoInput">
            <Input />
        </Form.Item>
    </Form>
);
export default CoachOnce;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "CoachOnce", tmp_path)
        form_fields = [l for l in labels if l.element_type == "form_field"]
        assert len(form_fields) == 0, (
            f"Documentation page CoachOnce should NOT extract form_field, "
            f"got: {[f.label for f in form_fields]}"
        )

    def test_doc_page_skips_button_extraction(self, tmp_path):
        """CoachOnce page with Buttons → no button elements extracted."""
        page_file = tmp_path / "CoachOnce.tsx"
        page_file.write_text('''
import React from 'react';
import { Button } from 'antd';
const CoachOnce = () => (
    <div>
        <Button>Save Demo</Button>
        <Button>Cancel Demo</Button>
    </div>
);
export default CoachOnce;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "CoachOnce", tmp_path)
        buttons = [l for l in labels if l.element_type in ("button", "modal_trigger")]
        assert len(buttons) == 0, (
            f"Documentation page CoachOnce should NOT extract button, "
            f"got: {[b.label for b in buttons]}"
        )

    def test_doc_page_skips_search_input_extraction(self, tmp_path):
        """CoachOnce page with Input.Search → no search_input elements extracted."""
        page_file = tmp_path / "CoachOnce.tsx"
        page_file.write_text('''
import React from 'react';
import { Input } from 'antd';
const CoachOnce = () => (
    <Input.Search placeholder="Search docs" />
);
export default CoachOnce;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "CoachOnce", tmp_path)
        search_inputs = [l for l in labels if l.element_type == "search_input"]
        assert len(search_inputs) == 0, (
            f"Documentation page CoachOnce should NOT extract search_input, "
            f"got: {[s.label for s in search_inputs]}"
        )

    def test_doc_page_keeps_tab_extraction(self, tmp_path):
        """Documentation page still extracts tabs (for navigation verification)."""
        page_file = tmp_path / "CoachOnce.tsx"
        page_file.write_text('''
import React from 'react';
import { Tabs } from 'antd';
const CoachOnce = () => (
    <Tabs items={[
        { key: 'overview', label: 'Overview' },
        { key: 'examples', label: 'Examples' },
    ]} />
);
export default CoachOnce;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "CoachOnce", tmp_path)
        tab_labels = [l.label for l in labels if l.element_type == "tab"]
        assert "Overview" in tab_labels, (
            f"Documentation page should still extract tabs, got: {tab_labels}"
        )
        assert "Examples" in tab_labels

    def test_doc_page_skips_all_business_elements_combined(self, tmp_path):
        """Doc page with table + form + button + search + tab → only tab extracted."""
        page_file = tmp_path / "Tips.tsx"
        page_file.write_text('''
import React from 'react';
import { Table, Form, Input, Button, Tabs } from 'antd';
const columns = [
    { title: 'Tip', dataIndex: 'tip', key: 'tip' },
];
const Tips = () => (
    <div>
        <Tabs items={[{ key: 'basics', label: 'Basics' }]} />
        <Form>
            <Form.Item label="Demo Field" name="demoField">
                <Input />
            </Form.Item>
        </Form>
        <Button>Save Tip</Button>
        <Input.Search placeholder="Search tips" />
        <Table columns={columns} dataSource={[]} />
    </div>
);
export default Tips;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "Tips", tmp_path)
        element_types = {l.element_type for l in labels}
        # Only tab should be present; no business elements
        assert "tab" in element_types, "Tab extraction should still work for doc pages"
        assert "table_column" not in element_types, (
            f"table_column should be skipped for doc page, got types: {element_types}"
        )
        assert "form_field" not in element_types
        assert "button" not in element_types
        assert "modal_trigger" not in element_types
        assert "search_input" not in element_types


# ── Task 2.2 (2026-08-02): filterable/paginated/selectable validators ───────

class TestTableComponentLevelValidators:
    """Task 2.2: Detect Table-component-level attributes (pagination,
    rowSelection) and column-level filterDropdown/filteredValue, adding
    corresponding validators to table_column elements.
    """

    def test_filterable_validator_from_filter_dropdown(self, tmp_path):
        """Column with filterDropdown: → validator {rule: filterable}."""
        page_file = tmp_path / "TestTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    {
        title: 'Status',
        dataIndex: 'status',
        key: 'status',
        filterDropdown: true,
    },
];
const TestTable = () => <Table columns={columns} />;
export default TestTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 1
        rules = [v["rule"] for v in columns[0].validators]
        assert "filterable" in rules, (
            f"Column with filterDropdown should have filterable validator, "
            f"got rules: {rules}"
        )

    def test_filterable_validator_from_filtered_value(self, tmp_path):
        """Column with filteredValue: → validator {rule: filterable}."""
        page_file = tmp_path / "TestTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    {
        title: 'Type',
        dataIndex: 'type',
        key: 'type',
        filteredValue: null,
    },
];
const TestTable = () => <Table columns={columns} />;
export default TestTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 1
        rules = [v["rule"] for v in columns[0].validators]
        assert "filterable" in rules

    def test_paginated_validator_from_table_pagination_prop(self, tmp_path):
        """Table with pagination={{ pageSize: 10 }} → all columns get paginated."""
        page_file = tmp_path / "TestTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Name', dataIndex: 'name', key: 'name' },
    { title: 'Age', dataIndex: 'age', key: 'age' },
];
const TestTable = () => (
    <Table columns={columns} dataSource={[]} pagination={{ pageSize: 10 }} />
);
export default TestTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 2
        for col in columns:
            rules = [v["rule"] for v in col.validators]
            assert "paginated" in rules, (
                f"Column '{col.label}' should have paginated validator, "
                f"got rules: {rules}"
            )

    def test_paginated_not_added_when_pagination_is_false(self, tmp_path):
        """Table with pagination={false} → columns do NOT get paginated."""
        page_file = tmp_path / "TestTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Name', dataIndex: 'name', key: 'name' },
];
const TestTable = () => (
    <Table columns={columns} dataSource={[]} pagination={false} />
);
export default TestTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 1
        rules = [v["rule"] for v in columns[0].validators]
        assert "paginated" not in rules, (
            f"pagination={{false}} should NOT add paginated validator, "
            f"got rules: {rules}"
        )

    def test_selectable_validator_from_row_selection(self, tmp_path):
        """Table with rowSelection={{...}} → all columns get selectable."""
        page_file = tmp_path / "TestTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Name', dataIndex: 'name', key: 'name' },
    { title: 'Age', dataIndex: 'age', key: 'age' },
];
const TestTable = () => (
    <Table
        columns={columns}
        dataSource={[]}
        rowSelection={{ type: 'checkbox' }}
    />
);
export default TestTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 2
        for col in columns:
            rules = [v["rule"] for v in col.validators]
            assert "selectable" in rules, (
                f"Column '{col.label}' should have selectable validator, "
                f"got rules: {rules}"
            )

    def test_all_validators_combined(self, tmp_path):
        """Table with sorter + filterDropdown + pagination + rowSelection →
        column gets all 4 validators: sortable, filterable, paginated, selectable."""
        page_file = tmp_path / "TestTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    {
        title: 'Status',
        dataIndex: 'status',
        key: 'status',
        sorter: true,
        filterDropdown: true,
    },
];
const TestTable = () => (
    <Table
        columns={columns}
        dataSource={[]}
        pagination={{ pageSize: 10 }}
        rowSelection={{ type: 'radio' }}
    />
);
export default TestTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 1
        rules = [v["rule"] for v in columns[0].validators]
        assert "sortable" in rules
        assert "filterable" in rules
        assert "paginated" in rules
        assert "selectable" in rules


# ── Task 2.3 (2026-08-02): display_only table detection ─────────────────────

class TestDisplayOnlyTableDetection:
    """Task 2.3: Tables with pagination={false} + size="small" + no
    sorter/filterDropdown are presentational only. Mark their columns with
    display_only=True so the case generator can skip generating
    sort/filter/pagination cases for them.
    """

    def test_display_only_table_marks_columns(self, tmp_path):
        """Table with pagination={false} + size="small" + no sorter/filter →
        all columns have display_only=True."""
        page_file = tmp_path / "TestTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Name', dataIndex: 'name', key: 'name' },
    { title: 'Age', dataIndex: 'age', key: 'age' },
];
const TestTable = () => (
    <Table
        columns={columns}
        dataSource={[]}
        pagination={false}
        size="small"
    />
);
export default TestTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 2
        for col in columns:
            assert col.display_only is True, (
                f"Column '{col.label}' should have display_only=True, "
                f"got display_only={col.display_only}"
            )

    def test_display_only_not_set_when_sorter_present(self, tmp_path):
        """Table with pagination={false} + size="small" BUT column has sorter →
        column does NOT have display_only=True (it has an interactive feature)."""
        page_file = tmp_path / "TestTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Name', dataIndex: 'name', key: 'name', sorter: true },
];
const TestTable = () => (
    <Table
        columns={columns}
        dataSource={[]}
        pagination={false}
        size="small"
    />
);
export default TestTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 1
        assert columns[0].display_only is False, (
            f"Column with sorter should NOT have display_only=True, "
            f"got display_only={columns[0].display_only}"
        )

    def test_display_only_not_set_when_filter_present(self, tmp_path):
        """Table with pagination={false} + size="small" BUT column has
        filterDropdown → column does NOT have display_only=True."""
        page_file = tmp_path / "TestTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Status', dataIndex: 'status', key: 'status', filterDropdown: true },
];
const TestTable = () => (
    <Table
        columns={columns}
        dataSource={[]}
        pagination={false}
        size="small"
    />
);
export default TestTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 1
        assert columns[0].display_only is False, (
            f"Column with filterDropdown should NOT have display_only=True, "
            f"got display_only={columns[0].display_only}"
        )

    def test_display_only_not_set_when_pagination_enabled(self, tmp_path):
        """Table with pagination={{ pageSize: 10 }} (enabled) + size="small" →
        columns do NOT have display_only=True (table has pagination interaction)."""
        page_file = tmp_path / "TestTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Name', dataIndex: 'name', key: 'name' },
];
const TestTable = () => (
    <Table
        columns={columns}
        dataSource={[]}
        pagination={{ pageSize: 10 }}
        size="small"
    />
);
export default TestTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 1
        assert columns[0].display_only is False, (
            f"Table with enabled pagination should NOT have display_only=True, "
            f"got display_only={columns[0].display_only}"
        )

    def test_display_only_not_set_when_size_not_small(self, tmp_path):
        """Table with pagination={false} + size="middle" (not "small") + sorter →
        columns do NOT have display_only=True (has sorter interactivity).

        Note (SubTask 6.2): Without the sorter, this table would now be
        display_only=True via _has_no_interactability (no interactivity markers).
        The sorter is added to verify that size="middle" tables with
        interactivity are still NOT display_only.
        """
        page_file = tmp_path / "TestTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Name', dataIndex: 'name', key: 'name', sorter: true },
];
const TestTable = () => (
    <Table
        columns={columns}
        dataSource={[]}
        pagination={false}
        size="middle"
    />
);
export default TestTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 1
        assert columns[0].display_only is False, (
            f"Table with size='middle' + sorter should NOT have display_only=True, "
            f"got display_only={columns[0].display_only}"
        )

    def test_display_only_default_true_for_no_interactability_table(self, tmp_path):
        """Normal Table (no pagination, no rowSelection, no sorter, no filter) →
        display_only=True via _has_no_interactability (SubTask 6.2).

        Previously (Task 2.3), this table would have display_only=False because
        it lacks the pagination={false} + size="small" pattern. With SubTask
        6.2, tables with NO interactivity markers are now display_only.
        """
        page_file = tmp_path / "TestTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Name', dataIndex: 'name', key: 'name' },
];
const TestTable = () => <Table columns={columns} dataSource={[]} />;
export default TestTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 1
        assert columns[0].display_only is True, (
            f"Table with no interactivity markers should have display_only=True "
            f"(SubTask 6.2), got display_only={columns[0].display_only}"
        )


# ── SubTask 6.1-6.2 (2026-08-02): display_only via no-interactability ──────

class TestDisplayOnlyNoInteractability:
    """SubTask 6.1-6.2: Tables with NO interactivity markers (no sorter, no
    filterDropdown/filteredValue, no rowSelection, no enabled pagination) are
    display_only. This catches presentational tables like the NewProjectOnline
    RACI matrix that don't fit the existing pagination={false} + size="small"
    pattern.

    The _has_no_interactability function checks the table_block_text for any
    of these markers. If none are found, the table is display_only.
    """

    def test_no_interactability_marks_display_only(self, tmp_path):
        """Test 1: Table with no sorter + no filterDropdown + no rowSelection +
        no pagination → display_only=True (no interactivity markers)."""
        page_file = tmp_path / "TestTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Role', dataIndex: 'role', key: 'role' },
    { title: 'Responsibility', dataIndex: 'responsibility', key: 'responsibility' },
];
const TestTable = () => (
    <Table columns={columns} dataSource={[]} />
);
export default TestTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 2
        for col in columns:
            assert col.display_only is True, (
                f"Column '{col.label}' with no interactivity markers should have "
                f"display_only=True, got display_only={col.display_only}"
            )

    def test_sorter_prevents_display_only(self, tmp_path):
        """Test 2: Table with sorter → display_only=False (has sort interactivity)."""
        page_file = tmp_path / "TestTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Name', dataIndex: 'name', key: 'name', sorter: true },
];
const TestTable = () => (
    <Table columns={columns} dataSource={[]} />
);
export default TestTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 1
        assert columns[0].display_only is False, (
            f"Column with sorter should NOT have display_only=True, "
            f"got display_only={columns[0].display_only}"
        )

    def test_filter_dropdown_prevents_display_only(self, tmp_path):
        """Test 3: Table with filterDropdown → display_only=False (has filter)."""
        page_file = tmp_path / "TestTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Status', dataIndex: 'status', key: 'status', filterDropdown: true },
];
const TestTable = () => (
    <Table columns={columns} dataSource={[]} />
);
export default TestTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 1
        assert columns[0].display_only is False, (
            f"Column with filterDropdown should NOT have display_only=True, "
            f"got display_only={columns[0].display_only}"
        )

    def test_row_selection_prevents_display_only(self, tmp_path):
        """Test 4: Table with rowSelection → display_only=False (has row select)."""
        page_file = tmp_path / "TestTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Name', dataIndex: 'name', key: 'name' },
];
const TestTable = () => (
    <Table
        columns={columns}
        dataSource={[]}
        rowSelection={{ type: 'checkbox' }}
    />
);
export default TestTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 1
        assert columns[0].display_only is False, (
            f"Table with rowSelection should NOT have display_only=True, "
            f"got display_only={columns[0].display_only}"
        )

    def test_pagination_enabled_prevents_display_only(self, tmp_path):
        """Test 5: Table with pagination={{ pageSize: 10 }} (enabled) →
        display_only=False (has pagination interactivity)."""
        page_file = tmp_path / "TestTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Name', dataIndex: 'name', key: 'name' },
];
const TestTable = () => (
    <Table
        columns={columns}
        dataSource={[]}
        pagination={{ pageSize: 10 }}
    />
);
export default TestTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 1
        assert columns[0].display_only is False, (
            f"Table with enabled pagination should NOT have display_only=True, "
            f"got display_only={columns[0].display_only}"
        )

    def test_pagination_false_size_small_still_works(self, tmp_path):
        """Test 6 (regression): pagination={false} + size="small" + no sorter/filter →
        display_only=True (existing Task 2.3 pattern still works)."""
        page_file = tmp_path / "TestTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Name', dataIndex: 'name', key: 'name' },
    { title: 'Age', dataIndex: 'age', key: 'age' },
];
const TestTable = () => (
    <Table
        columns={columns}
        dataSource={[]}
        pagination={false}
        size="small"
    />
);
export default TestTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 2
        for col in columns:
            assert col.display_only is True, (
                f"Column '{col.label}' with pagination={{false}} + size='small' "
                f"should have display_only=True, got display_only={col.display_only}"
            )

    def test_filtered_value_also_prevents_display_only(self, tmp_path):
        """Extra: Table with filteredValue (alternative filter marker) →
        display_only=False. Ensures _FILTER_KEYWORD_RE catches both
        filterDropdown and filteredValue."""
        page_file = tmp_path / "TestTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Type', dataIndex: 'type', key: 'type', filteredValue: null },
];
const TestTable = () => (
    <Table columns={columns} dataSource={[]} />
);
export default TestTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 1
        assert columns[0].display_only is False, (
            f"Column with filteredValue should NOT have display_only=True, "
            f"got display_only={columns[0].display_only}"
        )

    def test_raci_matrix_pattern_marks_display_only(self, tmp_path):
        """Extra: RACI matrix pattern (no sorter, no filter, no rowSelection,
        no pagination, no size="small") → display_only=True.

        This is the exact pattern that motivated SubTask 6.1-6.2: a table with
        no interactivity markers that doesn't fit the pagination={false} +
        size="small" pattern. Note: NewProjectOnline itself is in
        DOCUMENTATION_PAGES (Task P1), so we use a generic business page name
        here to test the display_only detection logic in isolation.
        """
        page_file = tmp_path / "ProjectRaci.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const raciColumns = [
    { title: 'Role', dataIndex: 'role', key: 'role' },
    { title: 'Responsible', dataIndex: 'responsible', key: 'responsible' },
    { title: 'Accountable', dataIndex: 'accountable', key: 'accountable' },
    { title: 'Consulted', dataIndex: 'consulted', key: 'consulted' },
    { title: 'Informed', dataIndex: 'informed', key: 'informed' },
];
const ProjectRaci = () => (
    <Table columns={raciColumns} dataSource={raciData} />
);
export default ProjectRaci;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "ProjectRaci", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 5
        for col in columns:
            assert col.display_only is True, (
                f"RACI matrix column '{col.label}' with no interactivity markers "
                f"should have display_only=True, got display_only={col.display_only}"
            )


# ── Task 2.4 (2026-08-02): Business page normal scanning (regression) ───────

class TestBusinessPageNormalScanning:
    """Task 2.4: Business pages (Site, Account, etc.) must continue to scan
    ALL element types (table_column, form_field, button, search_input, tab).
    This is a regression test to ensure the doc-page skip logic doesn't
    accidentally affect business pages.
    """

    def test_business_page_extracts_all_element_types(self, tmp_path):
        """Site page with table + form + button + search + tab → all extracted."""
        page_file = tmp_path / "Site.tsx"
        page_file.write_text('''
import React from 'react';
import { Table, Form, Input, Button, Tabs } from 'antd';
const columns = [
    { title: 'Site Name', dataIndex: 'siteName', key: 'siteName' },
    { title: 'URL', dataIndex: 'url', key: 'url' },
];
const Site = () => (
    <div>
        <Tabs items={[{ key: 'list', label: 'Site List' }]} />
        <Input.Search placeholder="Search sites" />
        <Button>Add Site</Button>
        <Form>
            <Form.Item label="Site Name" name="siteName">
                <Input />
            </Form.Item>
        </Form>
        <Table columns={columns} dataSource={[]} />
    </div>
);
export default Site;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "Site", tmp_path)
        element_types = {l.element_type for l in labels}
        # Business page should extract ALL element types
        assert "table_column" in element_types, (
            f"Business page should extract table_column, got types: {element_types}"
        )
        assert "form_field" in element_types
        assert "button" in element_types
        assert "search_input" in element_types
        assert "tab" in element_types

    def test_business_page_extracts_table_column_with_validators(self, tmp_path):
        """Site page table with sorter + pagination → validators extracted."""
        page_file = tmp_path / "Site.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Site Name', dataIndex: 'siteName', key: 'siteName', sorter: true },
];
const Site = () => (
    <Table columns={columns} dataSource={[]} pagination={{ pageSize: 10 }} />
);
export default Site;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "Site", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 1
        rules = [v["rule"] for v in columns[0].validators]
        assert "sortable" in rules
        assert "paginated" in rules
        # display_only should be False (pagination is enabled, not {false})
        assert columns[0].display_only is False


# ── SubTask 1.1: _find_table_blocks unit tests ──────────────────────────────

class TestFindTableBlocks:
    """SubTask 1.1: _find_table_blocks correctly locates <Table> JSX blocks
    and extracts their columns prop text."""

    def test_finds_self_closing_table(self):
        """Self-closing <Table ... /> → one block with correct boundaries."""
        content = '<Table columns={columns} dataSource={[]} />'
        blocks = _find_table_blocks(content)
        assert len(blocks) == 1
        assert blocks[0]["table_index"] == 0
        assert blocks[0]["full_match_start"] == 0
        assert blocks[0]["full_match_end"] == len(content)
        assert "<Table" in blocks[0]["table_block"]
        assert "/>" in blocks[0]["table_block"]

    def test_finds_paired_table(self):
        """Paired <Table>...</Table> → one block with correct boundaries."""
        content = '<Table columns={cols}><div>child</div></Table>'
        blocks = _find_table_blocks(content)
        assert len(blocks) == 1
        assert blocks[0]["table_block"].startswith("<Table")
        assert blocks[0]["table_block"].endswith("</Table>")

    def test_finds_multiple_tables(self):
        """Two <Table> components → two blocks with correct indices."""
        content = (
            '<Table columns={cols1} />\n'
            '<Table columns={cols2} />'
        )
        blocks = _find_table_blocks(content)
        assert len(blocks) == 2
        assert blocks[0]["table_index"] == 0
        assert blocks[1]["table_index"] == 1

    def test_resolves_variable_reference(self):
        """columns={columns} → resolves const columns = [...] to array text."""
        content = (
            "const columns = [\n"
            "    { title: 'Name', dataIndex: 'name', key: 'name' },\n"
            "];\n"
            '<Table columns={columns} />'
        )
        blocks = _find_table_blocks(content)
        assert len(blocks) == 1
        assert blocks[0]["columns_var_name"] == "columns"
        assert "title: 'Name'" in blocks[0]["columns_prop_text"]

    def test_extracts_inline_array(self):
        """columns={[{...}]} → columns_prop_text contains the inline array."""
        content = (
            '<Table columns={[{ title: \'Name\', dataIndex: \'name\', key: \'name\' }]} />'
        )
        blocks = _find_table_blocks(content)
        assert len(blocks) == 1
        assert blocks[0]["columns_var_name"] == ""
        assert "title: 'Name'" in blocks[0]["columns_prop_text"]

    def test_no_columns_prop_returns_empty(self):
        """Table without columns prop → columns_prop_text is empty."""
        content = '<Table dataSource={data} />'
        blocks = _find_table_blocks(content)
        assert len(blocks) == 1
        assert blocks[0]["columns_prop_text"] == ""
        assert blocks[0]["columns_prop_start"] == -1

    def test_word_boundary_excludes_table_column(self):
        """<TableColumn> should NOT be matched as <Table> (word boundary)."""
        content = '<TableColumn title="X" />'
        blocks = _find_table_blocks(content)
        assert len(blocks) == 0

    def test_complex_expression_not_resolved(self):
        """columns={getColumns()} → can't resolve, columns_prop_text is empty."""
        content = '<Table columns={getColumns()} />'
        blocks = _find_table_blocks(content)
        assert len(blocks) == 1
        assert blocks[0]["columns_prop_text"] == ""


# ── SubTask 1.3: table_id fallback chain ────────────────────────────────────

class TestNormalizeTableIdLabel:
    """SubTask 1.3: _normalize_table_id_label normalizes column labels."""

    def test_removes_spaces(self):
        """'Test Case ID' → 'TestCaseID'."""
        assert _normalize_table_id_label("Test Case ID") == "TestCaseID"

    def test_capitalizes_first_letter(self):
        """'name' → 'Name'."""
        assert _normalize_table_id_label("name") == "Name"

    def test_removes_special_characters(self):
        """'Order #' → 'Order'."""
        assert _normalize_table_id_label("Order #") == "Order"

    def test_empty_label_returns_empty(self):
        assert _normalize_table_id_label("") == ""
        assert _normalize_table_id_label(None) == ""


class TestComputeTableId:
    """SubTask 1.3: _compute_table_id fallback chain."""

    def test_data_testid_takes_priority(self):
        """data-testid prop → use its value directly as table_id."""
        open_tag = '<Table data-testid="user-table" columns={cols} />'
        table_id = _compute_table_id(open_tag, "Name", 0, True)
        assert table_id == "user-table"

    def test_id_prop_fallback(self):
        """No data-testid, but id="myTable" → use id value."""
        open_tag = '<Table id="myTable" columns={cols} />'
        table_id = _compute_table_id(open_tag, "Name", 0, True)
        assert table_id == "myTable"

    def test_aria_label_fallback(self):
        """No data-testid/id, but aria-label="Users" → use aria-label value."""
        open_tag = '<Table aria-label="Users" columns={cols} />'
        table_id = _compute_table_id(open_tag, "Name", 0, True)
        assert table_id == "Users"

    def test_first_column_label_fallback(self):
        """No data-testid/id/aria-label → table_{normalized first column}."""
        open_tag = '<Table columns={cols} />'
        table_id = _compute_table_id(open_tag, "Test Case ID", 0, True)
        assert table_id == "table_TestCaseID"

    def test_positional_index_fallback_no_columns(self):
        """No props, no columns → table_{index}."""
        open_tag = '<Table dataSource={data} />'
        table_id = _compute_table_id(open_tag, "", 3, False)
        assert table_id == "table_3"

    def test_positional_index_fallback_empty_label(self):
        """No props, first_column_label is empty → table_{index}."""
        open_tag = '<Table columns={cols} />'
        table_id = _compute_table_id(open_tag, "", 0, False)
        assert table_id == "table_0"


# ── SubTask 1.2 + 1.3: Per-table column grouping integration ────────────────

class TestPerTableColumnGrouping:
    """SubTask 1.2 + 1.3: Columns from different <Table> components are
    grouped by table_id and do NOT cross-mix.

    Bug: fe_probe used global _TABLE_COLUMN_RE.finditer(content), scanning
    ALL table columns in the file together. On Site pages with a Test Case
    table and an Account table, columns from both tables were merged into
    a single flat list with no way to distinguish which table they belong to.
    Fix: _find_table_blocks isolates each <Table> block; columns are scanned
    per-table and tagged with a stable table_id.
    """

    def test_two_tables_columns_not_mixed(self, tmp_path):
        """Page with 2 <Table> components → columns grouped by table_id,
        no cross-table mixing."""
        page_file = tmp_path / "SitePage.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const testCaseColumns = [
    { title: 'Test Case ID', dataIndex: 'testCaseId', key: 'testCaseId' },
    { title: 'Status', dataIndex: 'status', key: 'status' },
];
const accountColumns = [
    { title: 'Account Name', dataIndex: 'accountName', key: 'accountName' },
    { title: 'Email', dataIndex: 'email', key: 'email' },
];
const SitePage = () => (
    <div>
        <Table columns={testCaseColumns} dataSource={[]} />
        <Table columns={accountColumns} dataSource={[]} />
    </div>
);
export default SitePage;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "SitePage", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 4, f"Expected 4 columns, got {len(columns)}"

        # Group by table_id
        table_groups = {}
        for col in columns:
            tid = getattr(col, "table_id", "")
            table_groups.setdefault(tid, []).append(col.label)

        # Should have 2 distinct table_ids
        assert len(table_groups) == 2, (
            f"Expected 2 table groups, got {len(table_groups)}: {list(table_groups.keys())}"
        )

        # Each group should have exactly its own columns (no cross-mixing)
        all_labels = [col.label for col in columns]
        assert "Test Case ID" in all_labels
        assert "Status" in all_labels
        assert "Account Name" in all_labels
        assert "Email" in all_labels

        # Verify columns are correctly grouped
        for tid, labels_in_group in table_groups.items():
            # Each group should have exactly 2 columns
            assert len(labels_in_group) == 2, (
                f"Table {tid} has {len(labels_in_group)} columns, expected 2: {labels_in_group}"
            )
            # Columns from the same table should be together
            if "Test Case ID" in labels_in_group:
                assert "Status" in labels_in_group, (
                    f"Test Case table should contain 'Status', got: {labels_in_group}"
                )
                assert "Account Name" not in labels_in_group
            elif "Account Name" in labels_in_group:
                assert "Email" in labels_in_group, (
                    f"Account table should contain 'Email', got: {labels_in_group}"
                )
                assert "Test Case ID" not in labels_in_group

    def test_table_id_from_first_column_label(self, tmp_path):
        """Table without data-testid/id/aria-label → table_id = table_{normalized first column}."""
        page_file = tmp_path / "TestPage.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Test Case ID', dataIndex: 'testCaseId', key: 'testCaseId' },
    { title: 'Status', dataIndex: 'status', key: 'status' },
];
const TestPage = () => <Table columns={columns} dataSource={[]} />;
export default TestPage;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestPage", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 2
        # table_id should be table_TestCaseID (from first column "Test Case ID")
        for col in columns:
            assert getattr(col, "table_id", "") == "table_TestCaseID", (
                f"Expected table_id='table_TestCaseID', got '{getattr(col, 'table_id', '')}' "
                f"for column '{col.label}'"
            )

    def test_table_id_from_data_testid(self, tmp_path):
        """Table with data-testid → table_id = data-testid value."""
        page_file = tmp_path / "TestPage.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Name', dataIndex: 'name', key: 'name' },
];
const TestPage = () => (
    <Table data-testid="user-list-table" columns={columns} dataSource={[]} />
);
export default TestPage;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestPage", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 1
        assert getattr(columns[0], "table_id", "") == "user-list-table", (
            f"Expected table_id='user-list-table', got '{getattr(columns[0], 'table_id', '')}'"
        )

    def test_table_id_from_id_prop(self, tmp_path):
        """Table with id prop (no data-testid) → table_id = id value."""
        page_file = tmp_path / "TestPage.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Name', dataIndex: 'name', key: 'name' },
];
const TestPage = () => (
    <Table id="main-table" columns={columns} dataSource={[]} />
);
export default TestPage;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestPage", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 1
        assert getattr(columns[0], "table_id", "") == "main-table"

    def test_table_id_from_aria_label(self, tmp_path):
        """Table with aria-label (no data-testid/id) → table_id = aria-label value."""
        page_file = tmp_path / "TestPage.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Name', dataIndex: 'name', key: 'name' },
];
const TestPage = () => (
    <Table aria-label="User List" columns={columns} dataSource={[]} />
);
export default TestPage;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "TestPage", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 1
        assert getattr(columns[0], "table_id", "") == "User List"

    def test_same_column_title_in_different_tables(self, tmp_path):
        """Two tables with a column of the same title → both extracted with
        different table_ids (dedup is per table_id, not global)."""
        page_file = tmp_path / "DupPage.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const cols1 = [
    { title: 'Name', dataIndex: 'name1', key: 'name1' },
];
const cols2 = [
    { title: 'Name', dataIndex: 'name2', key: 'name2' },
];
const DupPage = () => (
    <div>
        <Table data-testid="table-a" columns={cols1} dataSource={[]} />
        <Table data-testid="table-b" columns={cols2} dataSource={[]} />
    </div>
);
export default DupPage;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "DupPage", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        # Both "Name" columns should be extracted (different table_ids)
        assert len(columns) == 2, f"Expected 2 'Name' columns, got {len(columns)}"
        table_ids = {getattr(col, "table_id", "") for col in columns}
        assert table_ids == {"table-a", "table-b"}, (
            f"Expected table_ids {{'table-a', 'table-b'}}, got {table_ids}"
        )

    def test_inline_columns_extracted(self, tmp_path):
        """Table with inline columns={[...]} → columns extracted correctly."""
        page_file = tmp_path / "InlinePage.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const InlinePage = () => (
    <Table
        columns={[
            { title: 'Name', dataIndex: 'name', key: 'name' },
            { title: 'Age', dataIndex: 'age', key: 'age' },
        ]}
        dataSource={[]}
    />
);
export default InlinePage;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "InlinePage", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 2
        names = {c.label for c in columns}
        assert names == {"Name", "Age"}
        # All columns should have the same table_id
        table_ids = {getattr(c, "table_id", "") for c in columns}
        assert len(table_ids) == 1, f"Expected 1 table_id, got {table_ids}"


# ── SubTask 1.3: Table with no columns → positional index + WARNING ─────────

class TestTableNoColumnsFallback:
    """SubTask 1.3: Table with no columns (empty columns prop or no columns
    prop) → table_id falls back to positional index + WARNING logged."""

    def test_table_with_no_columns_prop(self, tmp_path, caplog):
        """Table without columns prop → table_id = table_0 + WARNING."""
        page_file = tmp_path / "EmptyPage.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const EmptyPage = () => (
    <Table dataSource={[]} />
);
export default EmptyPage;
''', encoding="utf-8")
        import logging
        with caplog.at_level(logging.WARNING):
            labels, _ = probe_page_component(page_file, "EmptyPage", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        # No columns extracted (Table has no columns prop)
        assert len(columns) == 0
        # WARNING should be logged about positional index
        assert any("no columns" in record.message.lower() for record in caplog.records), (
            f"Expected WARNING about 'no columns', got logs: {[r.message for r in caplog.records]}"
        )

    def test_table_with_empty_columns_array(self, tmp_path, caplog):
        """Table with columns={[]} → table_id = table_0 + WARNING."""
        page_file = tmp_path / "EmptyCols.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const EmptyCols = () => (
    <Table columns={[]} dataSource={[]} />
);
export default EmptyCols;
''', encoding="utf-8")
        import logging
        with caplog.at_level(logging.WARNING):
            labels, _ = probe_page_component(page_file, "EmptyCols", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 0
        assert any("no columns" in record.message.lower() for record in caplog.records)

    def test_table_with_unresolvable_variable(self, tmp_path, caplog):
        """Table with columns={someFunction()} → can't resolve → no columns
        extracted + WARNING."""
        page_file = tmp_path / "Unresolvable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const Unresolvable = () => (
    <Table columns={getColumns()} dataSource={[]} />
);
export default Unresolvable;
''', encoding="utf-8")
        import logging
        with caplog.at_level(logging.WARNING):
            labels, _ = probe_page_component(page_file, "Unresolvable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 0
        assert any("no columns" in record.message.lower() for record in caplog.records)


# ── SubTask 1.4: Per-table attribute detection ──────────────────────────────

class TestPerTableAttributeDetection:
    """SubTask 1.4: display_only / paginated / selectable detection is now
    per-table (from table_block text), not file-level.

    Previously, if ANY <Table> in the file had pagination={false} + size="small",
    ALL columns in the file were marked display_only. Now only columns from
    THAT specific table are marked.
    """

    def test_display_only_per_table(self, tmp_path):
        """Two tables: one display_only (pagination={false}+size="small"),
        one normal → only the display_only table's columns get display_only=True."""
        page_file = tmp_path / "MixedTables.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const displayCols = [
    { title: 'Summary', dataIndex: 'summary', key: 'summary' },
];
const businessCols = [
    { title: 'Name', dataIndex: 'name', key: 'name' },
];
const MixedTables = () => (
    <div>
        <Table
            data-testid="display-table"
            columns={displayCols}
            dataSource={[]}
            pagination={false}
            size="small"
        />
        <Table
            data-testid="business-table"
            columns={businessCols}
            dataSource={[]}
            pagination={{ pageSize: 10 }}
        />
    </div>
);
export default MixedTables;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "MixedTables", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 2

        display_col = next(c for c in columns if getattr(c, "table_id", "") == "display-table")
        business_col = next(c for c in columns if getattr(c, "table_id", "") == "business-table")

        assert display_col.display_only is True, (
            f"Display table column should have display_only=True, got {display_col.display_only}"
        )
        assert business_col.display_only is False, (
            f"Business table column should have display_only=False, got {business_col.display_only}"
        )

    def test_paginated_per_table(self, tmp_path):
        """Two tables: one with pagination, one without → only the paginated
        table's columns get paginated validator."""
        page_file = tmp_path / "PagPerTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const cols1 = [
    { title: 'A', dataIndex: 'a', key: 'a' },
];
const cols2 = [
    { title: 'B', dataIndex: 'b', key: 'b' },
];
const PagPerTable = () => (
    <div>
        <Table data-testid="pag-table" columns={cols1} dataSource={[]} pagination={{ pageSize: 10 }} />
        <Table data-testid="nopag-table" columns={cols2} dataSource={[]} />
    </div>
);
export default PagPerTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "PagPerTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 2

        pag_col = next(c for c in columns if getattr(c, "table_id", "") == "pag-table")
        nopag_col = next(c for c in columns if getattr(c, "table_id", "") == "nopag-table")

        pag_rules = [v["rule"] for v in pag_col.validators]
        nopag_rules = [v["rule"] for v in nopag_col.validators]
        assert "paginated" in pag_rules, (
            f"Paginated table column should have 'paginated' validator, got {pag_rules}"
        )
        assert "paginated" not in nopag_rules, (
            f"Non-paginated table column should NOT have 'paginated' validator, got {nopag_rules}"
        )

    def test_selectable_per_table(self, tmp_path):
        """Two tables: one with rowSelection, one without → only the selectable
        table's columns get selectable validator."""
        page_file = tmp_path / "SelPerTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const cols1 = [
    { title: 'A', dataIndex: 'a', key: 'a' },
];
const cols2 = [
    { title: 'B', dataIndex: 'b', key: 'b' },
];
const SelPerTable = () => (
    <div>
        <Table data-testid="sel-table" columns={cols1} dataSource={[]} rowSelection={{ type: 'checkbox' }} />
        <Table data-testid="nosel-table" columns={cols2} dataSource={[]} />
    </div>
);
export default SelPerTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "SelPerTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 2

        sel_col = next(c for c in columns if getattr(c, "table_id", "") == "sel-table")
        nosel_col = next(c for c in columns if getattr(c, "table_id", "") == "nosel-table")

        sel_rules = [v["rule"] for v in sel_col.validators]
        nosel_rules = [v["rule"] for v in nosel_col.validators]
        assert "selectable" in sel_rules, (
            f"Selectable table column should have 'selectable' validator, got {sel_rules}"
        )
        assert "selectable" not in nosel_rules, (
            f"Non-selectable table column should NOT have 'selectable' validator, got {nosel_rules}"
        )


# ── SubTask 1.5: Single-table regression (behavior unchanged) ───────────────

class TestSingleTableRegression:
    """SubTask 1.5: Single-table page behavior is unchanged after the
    per-table refactor. This is a regression guard."""

    def test_single_table_all_validators_preserved(self, tmp_path):
        """Single table with sorter + filter + pagination + rowSelection →
        all 4 validators present (same as before refactor)."""
        page_file = tmp_path / "SingleTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    {
        title: 'Status',
        dataIndex: 'status',
        key: 'status',
        sorter: true,
        filterDropdown: true,
    },
];
const SingleTable = () => (
    <Table
        columns={columns}
        dataSource={[]}
        pagination={{ pageSize: 10 }}
        rowSelection={{ type: 'radio' }}
    />
);
export default SingleTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "SingleTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 1
        rules = [v["rule"] for v in columns[0].validators]
        assert "sortable" in rules
        assert "filterable" in rules
        assert "paginated" in rules
        assert "selectable" in rules
        assert columns[0].display_only is False
        # table_id should be table_Status (from first column "Status")
        assert getattr(columns[0], "table_id", "") == "table_Status"

    def test_single_display_only_table_preserved(self, tmp_path):
        """Single display_only table → display_only=True (same as before)."""
        page_file = tmp_path / "DispTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Name', dataIndex: 'name', key: 'name' },
    { title: 'Age', dataIndex: 'age', key: 'age' },
];
const DispTable = () => (
    <Table columns={columns} dataSource={[]} pagination={false} size="small" />
);
export default DispTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "DispTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 2
        for col in columns:
            assert col.display_only is True

    def test_single_table_field_name_preserved(self, tmp_path):
        """Single table → field_name (dataIndex) still populated."""
        page_file = tmp_path / "FnTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Name', dataIndex: 'name', key: 'name' },
];
const FnTable = () => <Table columns={columns} dataSource={[]} />;
export default FnTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "FnTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 1
        assert columns[0].field_name == "name"

    def test_single_table_source_line_range_preserved(self, tmp_path):
        """Single table → source_line_range still populated and correct."""
        page_file = tmp_path / "LrTable.tsx"
        page_file.write_text('''
import React from 'react';
import { Table } from 'antd';
const columns = [
    { title: 'Name', dataIndex: 'name', key: 'name' },
];
const LrTable = () => <Table columns={columns} dataSource={[]} />;
export default LrTable;
''', encoding="utf-8")
        labels, _ = probe_page_component(page_file, "LrTable", tmp_path)
        columns = [l for l in labels if l.element_type == "table_column"]
        assert len(columns) == 1
        assert "-" in columns[0].source_line_range
        start, end = columns[0].source_line_range.split("-")
        assert int(start) > 0
        assert int(end) >= int(start)
