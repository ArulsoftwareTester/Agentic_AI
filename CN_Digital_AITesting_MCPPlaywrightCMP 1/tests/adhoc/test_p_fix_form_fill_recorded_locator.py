"""Source contract tests for P-Fix-FormFillRecordedLocator.

Background:
    V9 batch had 10 cases fail with "Input not found
    (label='Test Case ID', placeholder='')" because the form-level
    fill/clear/verify/keyboard actions only used label-based
    _locate_input — the recorded_locator (CSS selector captured by
    the harness) was extracted but never used.

    Page-level actions already used _locate_by_recorded_locator first
    (P-Fix-RecordedLocator in page_template.py.tpl), but form-level
    actions in form_template.py.tpl did not, creating a consistency gap.

Fix:
    All form-level input actions now try _locate_by_recorded_locator
    FIRST, falling through to _locate_input on miss.

Tests:
    Source contract tests verifying the .py.tpl template contains the
    recorded_locator call in fill, clear, verify, and keyboard actions.
"""
import os
import re

import pytest


_TPL_PATH = os.path.join(
    os.path.dirname(__file__), '..', '..',
    'src', 'mcp_server', 'projects', 'testing_coworker',
    'templates', 'form_template.py.tpl',
)
_TPL_PATH = os.path.normpath(_TPL_PATH)


def _read_template():
    """Read the raw form_template.py.tpl source."""
    with open(_TPL_PATH, encoding='utf-8') as f:
        return f.read()


class TestFormFillRecordedLocator:
    """Source contract tests for P-Fix-FormFillRecordedLocator."""

    def test_template_file_exists(self):
        assert os.path.exists(_TPL_PATH)

    def test_fill_action_uses_recorded_locator(self):
        """The fill action must try _locate_by_recorded_locator FIRST,
        before falling through to _locate_input."""
        src = _read_template()
        # Find the fill action block.
        match = re.search(
            r'if _action == "fill":.*?(?=\nelif _action|\Z)',
            src,
            re.DOTALL,
        )
        assert match, "fill action block not found"
        fill_block = match.group(0)
        assert "_locate_by_recorded_locator(_recorded_locator)" in fill_block, (
            "fill action must call _locate_by_recorded_locator before "
            "_locate_input (P-Fix-FormFillRecordedLocator)."
        )
        # Verify recorded_locator is tried BEFORE _locate_input.
        rl_idx = fill_block.find("_locate_by_recorded_locator")
        li_idx = fill_block.find("_locate_input(")
        assert rl_idx < li_idx, (
            "fill action must call _locate_by_recorded_locator BEFORE "
            "_locate_input, not after."
        )

    def test_clear_action_uses_recorded_locator(self):
        """The clear action must try _locate_by_recorded_locator FIRST."""
        src = _read_template()
        match = re.search(
            r'elif _action == "clear":.*?(?=\nelif _action|\Z)',
            src,
            re.DOTALL,
        )
        assert match, "clear action block not found"
        clear_block = match.group(0)
        assert "_locate_by_recorded_locator(_recorded_locator)" in clear_block, (
            "clear action must call _locate_by_recorded_locator before "
            "_locate_input (P-Fix-FormFillRecordedLocator)."
        )

    def test_verify_input_action_uses_recorded_locator(self):
        """The verify action for input/textarea must try
        _locate_by_recorded_locator FIRST."""
        src = _read_template()
        # Find the verify input/textarea block: from "if _target_type in ("input", "textarea")"
        # to the next "if not _input_el:" that is followed by "_result =" (the not-found return).
        match = re.search(
            r'if _target_type in \("input", "textarea"\):.*?_result = \{"status": "failed", "error": f"Input not found for verify',
            src,
            re.DOTALL,
        )
        assert match, "verify input block not found"
        verify_block = match.group(0)
        assert "_locate_by_recorded_locator(_recorded_locator)" in verify_block, (
            "verify input action must call _locate_by_recorded_locator "
            "before _locate_input (P-Fix-FormFillRecordedLocator)."
        )

    def test_keyboard_action_uses_recorded_locator(self):
        """The keyboard action (when targeting a specific input) must try
        _locate_by_recorded_locator FIRST."""
        src = _read_template()
        # Find the keyboard action's input-locating block.
        match = re.search(
            r'P-Fix-FormFillRecordedLocator: try recorded_locator first \(parity with fill\)\.\s*\n\s*_input_el = await _locate_by_recorded_locator\(_recorded_locator\)\s*\n\s*if not _input_el:\s*\n\s*_input_el = await _locate_input\(_form_type, _form, _label, _placeholder\)\s*\n\s*if not _input_el and _form_type != "page":\s*\n\s*_input_el = await _locate_input\("page"',
            src,
        )
        assert match, (
            "keyboard action must call _locate_by_recorded_locator before "
            "_locate_input (P-Fix-FormFillRecordedLocator)."
        )


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
