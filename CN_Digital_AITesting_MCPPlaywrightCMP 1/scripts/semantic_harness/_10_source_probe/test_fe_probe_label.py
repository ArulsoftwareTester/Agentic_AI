"""Unit tests for fe_probe label extraction (Task 9, P-OntologyCascade P0).

Tests _parse_form_item_attrs for simple string labels AND single/multi-line
JSX expression labels (`label={<span>text</span>}`), which
AccountFormModal.tsx:136-196 uses for the Account Name / Password / Role /
Description fields. The multi-line case also verifies that name= and rules=
are still extracted (the brace-aware _find_open_tag_end fix is what makes
the JSX regex reachable).
"""
import sys
from pathlib import Path

# Add scripts dir to path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from semantic_harness._10_source_probe.fe_probe import (
    _extract_message_calls,
    _parse_form_item_attrs,
    _parse_validators,
)


def test_simple_string_label():
    """label="Account Name" → extracted label is "Account Name"."""
    block = (
        '<Form.Item label="Account Name" name="accountName">'
        "<Input />"
        "</Form.Item>"
    )
    attrs = _parse_form_item_attrs(block)
    assert attrs["label"] == "Account Name", (
        f'Expected "Account Name", got {attrs["label"]!r}'
    )
    assert attrs["name"] == "accountName", (
        f'Expected "accountName", got {attrs["name"]!r}'
    )


def test_single_line_jsx_label():
    """label={<span>Account Name</span>} → extracted label is "Account Name"."""
    block = (
        '<Form.Item label={<span>Account Name</span>} name="accountName">'
        "<Input />"
        "</Form.Item>"
    )
    attrs = _parse_form_item_attrs(block)
    assert attrs["label"] == "Account Name", (
        f'Expected "Account Name", got {attrs["label"]!r}'
    )
    assert attrs["name"] == "accountName", (
        f'Expected "accountName", got {attrs["name"]!r}'
    )


def test_multi_line_jsx_label():
    """Multi-line label={<span>\\n  Account Name\\n</span>} → "Account Name".

    Mirrors AccountFormModal.tsx:136-146 exactly. Also confirms name= and
    rules= survive the brace-aware open-tag scan (the naive find('>') would
    truncate at the '>' inside <span>, dropping both).
    """
    block = """<Form.Item
  label={
    <span>
      Account Name
    </span>
  }
  name="accountName"
  rules={[{ required: true, message: 'Please input account name' }]}
>
  <Input placeholder="Please input account name,e.g.xxx@xxx.com" />
</Form.Item>"""
    attrs = _parse_form_item_attrs(block)
    assert attrs["label"] == "Account Name", (
        f'Expected "Account Name", got {attrs["label"]!r}'
    )
    assert attrs["name"] == "accountName", (
        f'Expected "accountName", got {attrs["name"]!r}'
    )
    assert "Please input account name" in attrs["rules_raw"], (
        f'Expected validator message in rules_raw, got {attrs["rules_raw"]!r}'
    )
    validators = _parse_validators(attrs["rules_raw"])
    assert any(
        v.get("message") == "Please input account name" for v in validators
    ), f'Expected validator message "Please input account name", got {validators!r}'


def test_jsx_label_with_span_attributes():
    """label={<span style={{color:'red'}}>Role</span>} → "Role".

    Ensures [^>]* tolerates attributes on <span> (the required-marker span
    in AccountFormModal.tsx:133 uses style={{...}}).
    """
    block = (
        "<Form.Item label={<span style={{ color: '#ff4d4f' }}>Role</span>} "
        'name="roleId">'
        "<Input />"
        "</Form.Item>"
    )
    attrs = _parse_form_item_attrs(block)
    assert attrs["label"] == "Role", f'Expected "Role", got {attrs["label"]!r}'
    assert attrs["name"] == "roleId", f'Expected "roleId", got {attrs["name"]!r}'


def test_message_error_outside_form_item_not_associated():
    """Task 10.1: message.error in a handler catch block (handleSubmit)
    must NOT be associated with a Form.Item field — it's a submission
    toast, not a field-level validation message.

    Mirrors AccountFormModal.tsx:106 (message.error('保存失败，请重试')
    inside handleSubmit's catch) and L136-146 (the Account Name Form.Item).
    Before the fix, the proximity window (+/- 2000 chars) over-associated
    the toast to the field, causing _get_verify_text to pick the toast
    over the real validator "Please input account name".
    """
    content = """import React from 'react';
import { Form, Input, message } from 'antd';

const AccountForm = () => {
  const handleSubmit = async () => {
    try {
      // ... submit ...
    } catch (error) {
      message.error('保存失败，请重试');
    }
  };

  return (
    <Form>
      <Form.Item
        label="Account Name"
        name="accountName"
        rules={[{ required: true, message: 'Please input account name' }]}
      >
        <Input placeholder="Please input account name" />
      </Form.Item>
    </Form>
  );
};
"""
    # The Form.Item block is the ONLY text _extract_message_calls now scans.
    block_start = content.find("<Form.Item")
    block_end = content.find("</Form.Item>") + len("</Form.Item>")
    block = content[block_start:block_end]
    msgs = _extract_message_calls(content, block_start, block)
    assert msgs == [], (
        f"Expected [] (toast outside Form.Item must NOT be associated); "
        f"got {msgs!r}"
    )


def test_message_error_inside_form_item_associated():
    """Task 10.1: message.error inside a Form.Item block (e.g. an inline
    onChange handler) IS a field-level message and should be associated.
    This preserves the legitimate use case where a field shows a toast on
    invalid input directly within its Form.Item."""
    block = """<Form.Item
  label="Account Name"
  name="accountName"
  rules={[{ required: true, message: 'Please input account name' }]}
>
  <Input onChange={(e) => {
    if (!e.target.value) {
      message.error('Account name is required inline');
    }
  }} />
</Form.Item>"""
    content = block  # block IS the whole content in this minimal case
    msgs = _extract_message_calls(content, 0, block)
    assert msgs == ["Account name is required inline"], (
        f"Expected ['Account name is required inline']; got {msgs!r}"
    )


def test_multiple_message_calls_inside_form_item_deduplicated():
    """Task 10.1: multiple message.error calls inside one Form.Item are
    collected in order, de-duplicated."""
    block = """<Form.Item label="Env Name" name="envName">
  <Input onChange={(e) => {
    message.error('first error');
    message.warning('first error');
    message.error('second error');
  }} />
</Form.Item>"""
    msgs = _extract_message_calls(block, 0, block)
    assert msgs == ["first error", "second error"], (
        f"Expected ['first error', 'second error']; got {msgs!r}"
    )


def main():
    test_simple_string_label()
    print('[OK] label="Account Name" → "Account Name"')
    test_single_line_jsx_label()
    print("[OK] label={<span>Account Name</span>} → \"Account Name\"")
    test_multi_line_jsx_label()
    print('[OK] multi-line JSX label → "Account Name" + validator message')
    test_jsx_label_with_span_attributes()
    print('[OK] JSX label with <span style=...> → "Role"')
    test_message_error_outside_form_item_not_associated()
    print("[OK] message.error in handleSubmit catch → NOT associated with field")
    test_message_error_inside_form_item_associated()
    print("[OK] message.error inside Form.Item onChange → associated with field")
    test_multiple_message_calls_inside_form_item_deduplicated()
    print("[OK] multiple message.error inside Form.Item → deduplicated, ordered")
    print()
    print("All fe_probe label extraction tests passed!")


if __name__ == "__main__":
    main()
