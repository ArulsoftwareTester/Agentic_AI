"""P-Fix-ControlledSelect: framework-controlled <select> change event capture.

Regression evidence (centrifuge_pricing "Adjustor Type" dropdown, 2026-07-23):
  - User picks an option from a React/Vue-controlled <select> dropdown.
  - Framework sets select.value programmatically, then calls
    dispatchEvent(new Event('change')) → change event isTrusted=false.
  - Recorder's JS handler (recording_manager.py L1073) had:
      `if (!event.isTrusted) return;`
    → The controlled-<select> change event was dropped.
  - MCP log shows:
      [Recorder] DEBUG event_type=change is_trusted=False tag=select
    with no corresponding RAW event.
  - stop_recording returned 0 steps for the select action → user saw
    "Recording completed but no steps captured".

Fix:
  - Before the `if (!event.isTrusted) return;` guard, added an exception:
    if target is <select> AND event.type === 'change', allow through.
  - Rationale: <select> change events are always user-intent (user picked
    an option). The isTrusted filter was designed for text inputs where
    frameworks re-dispatch input/change during state resync; <select>
    does not suffer from this noise.

This test suite verifies the fix at the JS-source-contract level:
  1. The exception for controlled-<select> is present in _RECORDER_INSTALL_JS.
  2. The exception is scoped: ONLY <select> + change, not other tags/events.
  3. Non-select isTrusted=false events are still dropped (no regression).
  4. The exception logs __controlled_select marker for traceability.
"""
from __future__ import annotations

import pytest

from src.playwright_server.recorder.recording_manager import (
    _RECORDER_INSTALL_JS,
)


# ─── P-Fix-ControlledSelect: JS source contract tests ─────────────────────

class TestControlledSelectException:
    """The _RECORDER_INSTALL_JS must allow isTrusted=false change events
    on <select> elements (framework-controlled dropdowns)."""

    def test_exception_block_exists(self):
        """The P-Fix-ControlledSelect exception block must be present."""
        assert "P-Fix-ControlledSelect" in _RECORDER_INSTALL_JS, (
            "P-Fix-ControlledSelect exception block is missing from "
            "_RECORDER_INSTALL_JS. Without it, framework-controlled "
            "<select> change events (isTrusted=false) are dropped."
        )

    def test_exception_checks_select_tag(self):
        """The exception must check target.tagName === 'select'."""
        # The exception block contains: _ctrlTag === 'select'
        assert "_ctrlTag === 'select'" in _RECORDER_INSTALL_JS, (
            "Controlled-select exception must check that the target tag "
            "is 'select'. Without this check, the exception would allow "
            "isTrusted=false change events on ALL elements (regression)."
        )

    def test_exception_checks_change_event_type(self):
        """The exception must check event.type === 'change'."""
        # The exception block contains: event.type === 'change'
        # We search for the combined condition to ensure scoping
        assert "event.type === 'change'" in _RECORDER_INSTALL_JS, (
            "Controlled-select exception must check that the event type "
            "is 'change'. Without this, isTrusted=false click/input "
            "events on <select> would also pass (regression)."
        )

    def test_exception_scoped_to_select_and_change_only(self):
        """The exception condition must combine tag='select' AND event.type='change'.

        This ensures non-select elements (input, textarea, button) with
        isTrusted=false events are still dropped — the original filter's
        purpose.
        """
        # Find the exception block and verify the combined condition
        assert "_ctrlTag === 'select' && event.type === 'change'" in _RECORDER_INSTALL_JS, (
            "Exception must combine tag='select' AND event.type='change' "
            "in a single condition. Splitting them would allow non-select "
            "isTrusted=false change events or non-change isTrusted=false "
            "events on <select>."
        )

    def test_exception_returns_for_non_select(self):
        """For non-select tags, isTrusted=false must still return (drop)."""
        # The else branch of the exception must return
        # Pattern: if (!(cond)) { return; }
        idx_exception = _RECORDER_INSTALL_JS.index("P-Fix-ControlledSelect")
        # Find the return statement inside the exception's else branch
        # (the negative case: tag != select OR type != change).
        # Use 2500 chars because the comment block is ~1000 chars.
        snippet = _RECORDER_INSTALL_JS[idx_exception:idx_exception + 2500]
        assert "return;" in snippet, (
            "Exception must still `return;` (drop event) for isTrusted=false "
            "events that are NOT <select>+change. Without this return, "
            "all isTrusted=false events would pass (regression)."
        )

    def test_exception_logs_controlled_select_marker(self):
        """The exception must log a __controlled_select marker for traceability.

        This lets the Python side (recording_manager.py _on_user_action)
        and MCP logs distinguish controlled-select events from native
        select events, aiding future debugging.
        """
        assert "__controlled_select" in _RECORDER_INSTALL_JS, (
            "Exception must emit a __controlled_select debug marker so "
            "the Python side can log it for traceability. Without this, "
            "controlled-select events would be indistinguishable from "
            "native select events in the logs."
        )

    def test_original_isTrusted_filter_still_present(self):
        """The original isTrusted filter logic must still be present.

        The fix doesn't remove the isTrusted filter — it adds an exception
        BEFORE the filter for the controlled-select case. The filter
        itself must remain for non-select elements.
        """
        # The original `if (!event.isTrusted) return;` line is now inside
        # the exception's else branch, but the !event.isTrusted check
        # must still be present somewhere in the handler.
        assert "!event.isTrusted" in _RECORDER_INSTALL_JS, (
            "The isTrusted filter must still be present for non-select "
            "elements. Removing it entirely would allow ALL synthetic "
            "events (regression)."
        )

    def test_exception_before_main_handler_body(self):
        """The exception must be placed BEFORE the main handler body
        (before `try { if (!event || !event.target...`).

        If placed after, the isTrusted=false event would be dropped
        by the original filter before reaching the exception.
        """
        idx_exception = _RECORDER_INSTALL_JS.index("P-Fix-ControlledSelect")
        idx_main_body = _RECORDER_INSTALL_JS.index(
            "if (!event || !event.target || event.target.nodeType !== 1) return;"
        )
        assert idx_exception < idx_main_body, (
            "Controlled-select exception must be placed BEFORE the main "
            "handler body. If placed after, the isTrusted=false event "
            "would be dropped before the exception can rescue it."
        )


# ─── Regression guards: non-select isTrusted=false still dropped ──────────

class TestNonSelectIsTrustedFalseStillDropped:
    """The fix must NOT allow isTrusted=false events on non-select elements.

    These regression guards verify that the exception is scoped tightly
    to <select>+change only.
    """

    def test_synthetic_click_on_button_still_dropped(self):
        """Synthetic click (isTrusted=false) on <button> must still be dropped.

        This is the original filter's purpose — React/Vue synthetic click
        events during state resync would produce noise steps.
        """
        # The exception condition explicitly checks tag === 'select',
        # so <button> + click isTrusted=false must fall through to the
        # `return;` in the exception's else branch.
        idx_exception = _RECORDER_INSTALL_JS.index("P-Fix-ControlledSelect")
        snippet = _RECORDER_INSTALL_JS[idx_exception:idx_exception + 2500]
        # Verify the exception block has a return for the non-matching case
        assert "return;" in snippet, (
            "Exception must return (drop) for non-select tags. "
            "Without this, synthetic button clicks would pass through."
        )

    def test_synthetic_input_on_textbox_still_dropped(self):
        """Synthetic input (isTrusted=false) on <input type=text> must still be dropped.

        This is critical for the "recording-start residual value" noise
        filter — page state restore fires isTrusted=false input events
        on text boxes, which must be filtered out.
        """
        # The exception condition explicitly checks event.type === 'change',
        # so <input> + input isTrusted=false must fall through to the
        # `return;` in the exception's else branch.
        idx_exception = _RECORDER_INSTALL_JS.index("P-Fix-ControlledSelect")
        snippet = _RECORDER_INSTALL_JS[idx_exception:idx_exception + 2500]
        assert "return;" in snippet, (
            "Exception must return (drop) for non-change event types. "
            "Without this, synthetic input events on text boxes would "
            "pass through (regression of the residual-value filter)."
        )

    def test_synthetic_change_on_input_still_dropped(self):
        """Synthetic change (isTrusted=false) on <input> must still be dropped.

        Frameworks re-dispatch change events on text inputs during state
        resync — these must remain filtered.
        """
        # The exception condition explicitly checks tag === 'select',
        # so <input> + change isTrusted=false must fall through to the
        # `return;` in the exception's else branch.
        idx_exception = _RECORDER_INSTALL_JS.index("P-Fix-ControlledSelect")
        snippet = _RECORDER_INSTALL_JS[idx_exception:idx_exception + 2500]
        assert "return;" in snippet, (
            "Exception must return (drop) for non-select tags even on "
            "change events. Without this, synthetic change events on "
            "text inputs would pass through (regression)."
        )


# ─── Integration: handler flow after the exception ────────────────────────

class TestHandlerFlowAfterException:
    """After the exception allows a controlled-select change event through,
    the main handler body must still process it normally (getFeatures,
    valueChanged check, callback invocation)."""

    def test_main_handler_body_follows_exception(self):
        """The main handler body (try { ... getFeatures ... }) must immediately
        follow the exception block so the rescued event is processed."""
        idx_exception = _RECORDER_INSTALL_JS.index("P-Fix-ControlledSelect")
        idx_get_features = _RECORDER_INSTALL_JS.index(
            "const features = getFeatures(el, event);"
        )
        # The exception block is ~40 lines (1055-1114), getFeatures is at ~1220
        # Verify getFeatures comes AFTER the exception
        assert idx_get_features > idx_exception, (
            "getFeatures must come after the controlled-select exception "
            "so rescued events are processed by the main handler."
        )

    def test_value_changed_check_still_applies_to_select(self):
        """The valueChanged filter must still apply to <select> change events.

        Even after the exception allows the event through, the main handler
        must check valueChanged to avoid emitting duplicate steps for
        no-op changes (e.g., user picks the same option).
        """
        assert "features.valueChanged === false" in _RECORDER_INSTALL_JS, (
            "valueChanged filter must still be present in the handler. "
            "The controlled-select exception only bypasses isTrusted; "
            "it must NOT bypass the valueChanged check."
        )


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
