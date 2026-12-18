"""P-Fix-PointerdownPreSnapshot: capture real click target before DOM removal.

Regression evidence (runGuid=fddf05bb, 2026-07-24):
  - User selected an option from "Filter by Service Type" shadcn/ui combobox.
  - Radix Popover/Command removes the option element on mousedown — BEFORE
    the click event fires.
  - When click finally fires, the option is gone and the browser retargets
    the click to whatever element is now under the cursor.
  - MCP log showed: DEBUG click tag=html, then DEBUG click tag=div role=tabpanel
  - Both clicks had no connection to the option the user picked.
  - stop_recording returned 1 step (the tabpanel click), missing the
    dropdown selection entirely.

Root cause:
  Modern UI libraries (Radix, Headless UI, shadcn/ui) use mousedown to
  trigger onSelect and close the dropdown. By the time click fires, the
  option element has been removed from the DOM, and the browser retargets
  the click to a different element (often <html> or the underlying panel).

Universal fix (industry standard):
  Listen for pointerdown — it fires BEFORE mousedown/click, while the
  option element is still in the DOM. If pointerdown target is inside a
  dropdown container, snapshot the element + minimal features. When the
  subsequent click fires, if click.target was retargeted (DOM removed),
  use the snapshotted element instead.

  This is the same approach used by Playwright's official recorder and
  Testing Library's userEvent.pointer — they capture the real target
  before the DOM mutation can hide it.

This test suite verifies the fix at the JS-source-contract level:
  1. The pointerdown listener is registered
  2. The snapshot is taken only inside dropdown containers
  3. The click handler uses the snapshot when click is retargeted
  4. The snapshot has a 500ms match window
  5. The snapshot handles both connected and detached elements
  6. The _VERSION is bumped to 7
"""
from __future__ import annotations

import inspect

import pytest

from src.playwright_server.recorder.recording_manager import (
    _RECORDER_INSTALL_JS,
    RecordingManager,
)


# ─── P-Fix-PointerdownPreSnapshot: JS source contract tests ───────────

class TestPointerdownListenerRegistered:
    """The pointerdown listener must be registered on document."""

    def test_marker_present(self):
        """The P-Fix-PointerdownPreSnapshot marker must be present."""
        assert "P-Fix-PointerdownPreSnapshot" in _RECORDER_INSTALL_JS, (
            "P-Fix-PointerdownPreSnapshot marker is missing. Without this fix, "
            "Radix/Headless UI dropdown option selections are silently lost "
            "because the option element is removed before click fires."
        )

    def test_pointerdown_listener_added(self):
        """document.addEventListener('pointerdown', ...) must be present."""
        assert "addEventListener('pointerdown', _onPointerDown, true)" in _RECORDER_INSTALL_JS, (
            "pointerdown listener must be registered on document. Without it, "
            "the snapshot is never taken and dropdown selections are lost."
        )

    def test_pointerdown_listener_removed_on_reinstall(self):
        """removeEventListener for pointerdown must be present in the cleanup block."""
        assert "removeEventListener('pointerdown', _onPointerDown, true)" in _RECORDER_INSTALL_JS, (
            "pointerdown listener must be removed in the cleanup block to "
            "prevent duplicate handlers on re-installation (after _VERSION bump)."
        )

    def test_on_pointer_down_function_defined(self):
        """_onPointerDown function must be defined."""
        assert "function _onPointerDown(event)" in _RECORDER_INSTALL_JS, (
            "_onPointerDown function must be defined as a standalone function."
        )


class TestSnapshotOnlyInDropdownContainers:
    """The snapshot must only be taken when the target is inside a dropdown
    container — otherwise pointerdown snapshots are noise and waste memory."""

    def test_dropdown_container_check_present(self):
        """_onPointerDown must check for dropdown container before snapshotting."""
        assert "dropdownContainer" in _RECORDER_INSTALL_JS, (
            "_onPointerDown must check if the target is inside a dropdown "
            "container before snapshotting. Without this, every pointerdown "
            "on the page would create a snapshot."
        )

    def test_targets_role_listbox(self):
        """Must detect [role='listbox'] as a dropdown container."""
        assert '[role="listbox"]' in _RECORDER_INSTALL_JS, (
            "Must detect [role='listbox'] — combobox option lists."
        )

    def test_targets_role_option(self):
        """Must detect [role='option'] as a dropdown item."""
        assert '[role="option"]' in _RECORDER_INSTALL_JS, (
            "Must detect [role='option'] — selectable option items."
        )

    def test_targets_role_menu(self):
        """Must detect [role='menu'] as a dropdown container."""
        assert '[role="menu"]' in _RECORDER_INSTALL_JS, (
            "Must detect [role='menu'] — dropdown menu items."
        )

    def test_targets_role_menuitem(self):
        """Must detect [role='menuitem'] as a dropdown item."""
        assert '[role="menuitem"]' in _RECORDER_INSTALL_JS, (
            "Must detect [role='menuitem'] — menu item elements."
        )

    def test_targets_radix_popper_wrapper(self):
        """Must detect [data-radix-popper-content-wrapper]."""
        assert '[data-radix-popper-content-wrapper]' in _RECORDER_INSTALL_JS, (
            "Must detect [data-radix-popper-content-wrapper] — Radix portal."
        )


class TestSnapshotFields:
    """The snapshot must store enough data to reconstruct the event later."""

    def test_snapshot_stores_element(self):
        """Snapshot must store the element reference."""
        assert "element: resolved" in _RECORDER_INSTALL_JS, (
            "Snapshot must store the resolved element reference for later use."
        )

    def test_snapshot_stores_text(self):
        """Snapshot must store the text content (fallback if element detached)."""
        assert "text:" in _RECORDER_INSTALL_JS and "textContent" in _RECORDER_INSTALL_JS, (
            "Snapshot must store textContent as a fallback in case the "
            "element is detached before click fires."
        )

    def test_snapshot_stores_timestamp(self):
        """Snapshot must store timestamp for match window."""
        assert "timestamp: Date.now()" in _RECORDER_INSTALL_JS, (
            "Snapshot must store timestamp to enforce the 500ms match window."
        )


class TestClickHandlerUsesSnapshot:
    """The click handler must use the snapshot when click is retargeted."""

    def test_snapshot_check_in_click_handler(self):
        """The click handler must check for a pointerdown snapshot."""
        assert "__recorder_pointerdown_snapshot" in _RECORDER_INSTALL_JS, (
            "The click handler must check window.__recorder_pointerdown_snapshot "
            "to detect retargeted clicks."
        )

    def test_match_window_5s(self):
        """The snapshot match window must be 5 seconds.

        Radix closes the dropdown on option-select, which may trigger a
        background pointerdown before the click fires. The gap between
        the option pointerdown and the final click can be 1-3 seconds.
        Evidence (runGuid=fcbf6ef3): gap was 2.6 seconds.
        """
        assert "5000" in _RECORDER_INSTALL_JS, (
            "The match window must be 5000ms (5s). Radix dropdown close "
            "can delay the click by 1-3 seconds. 500ms missed it."
        )

    def test_retargeted_check_for_tabpanel(self):
        """Must check if click target was retargeted to a tabpanel.

        When Radix closes the dropdown, the click often lands on the
        underlying tabpanel. This is a retargeted click and should use
        the pointerdown snapshot.
        """
        assert "'tabpanel'" in _RECORDER_INSTALL_JS, (
            "Must check if click was retargeted to a tabpanel — the most "
            "common retargeting target when Radix closes a dropdown over "
            "a tabbed interface."
        )

    def test_retargeted_check_for_html_body(self):
        """Must check if click target was retargeted to html/body."""
        assert "document.documentElement" in _RECORDER_INSTALL_JS, (
            "Must check if click was retargeted to <html> — the most common "
            "retargeting case when Radix removes the option element."
        )
        assert "document.body" in _RECORDER_INSTALL_JS, (
            "Must check if click was retargeted to <body>."
        )

    def test_retargeted_check_for_generic_div(self):
        """Must check if click target is a generic div without role."""
        # The check: (clickEl.tagName === 'div' && !clickEl.getAttribute('role') && clickEl !== snap.element)
        assert "getAttribute('role')" in _RECORDER_INSTALL_JS, (
            "Must check if click target is a generic div without role — "
            "indicates the click was retargeted to a layout container."
        )

    def test_uses_snapshot_element_when_connected(self):
        """Must use the snapshot element if it's still connected to DOM."""
        assert "isConnected" in _RECORDER_INSTALL_JS, (
            "Must check if the snapshot element is still connected to the "
            "DOM. If connected, use it directly; if detached, build synthetic."
        )

    def test_builds_synthetic_when_detached(self):
        """Must build synthetic features when snapshot element is detached."""
        assert "__pointerdown_snapshot = true" in _RECORDER_INSTALL_JS, (
            "Must mark synthetic events with __pointerdown_snapshot=true "
            "when the snapshot element was detached by the framework."
        )

    def test_synthetic_uses_snapshot_text(self):
        """Synthetic features must use snapshot text as fallback."""
        assert "snap.text" in _RECORDER_INSTALL_JS, (
            "Synthetic features must use snap.text as a fallback when the "
            "element's own textContent is empty (element was detached)."
        )


class TestPythonSideLogsPointerdownMarker:
    """The Python _on_user_action must log the __pointerdown_snapshot marker."""

    def test_python_logs_pointerdown_marker(self):
        """_on_user_action must log [POINTERDOWN_SNAPSHOT] for traceability."""
        source = inspect.getsource(RecordingManager._on_user_action)
        assert "POINTERDOWN_SNAPSHOT" in source, (
            "Python _on_user_action must log [POINTERDOWN_SNAPSHOT] marker "
            "when features.__pointerdown_snapshot is true, for traceability."
        )


class TestVersionBumpedToV8:
    """_VERSION must be bumped to force re-injection."""

    def test_version_is_10(self):
        """_VERSION must be 10 (bumped from 9 for findTriggerLabel alignment
        with executor-side strategy 9)."""
        assert "var _VERSION = 10" in _RECORDER_INSTALL_JS, (
            "_VERSION must be 10 to force re-injection of the JS with "
            "aligned findTriggerLabel (executor strategy 9)."
        )


class TestTriggerLabelAlignExecutorStrategy9:
    """P-Fix-TriggerLabelAlign: findTriggerLabel must use the same DOM traversal
    as executor-side strategy 9 (form_template.py.tpl _locate_combobox JS scan).

    Why: recording, manual creation, and import must produce the same label
    for the same combobox. If recording uses a stricter/different traversal
    than execution, the recorded case text diverges from what execution can
    re-resolve.
    """

    def test_marker_present(self):
        """The P-Fix-TriggerLabelAlign marker must be present."""
        assert "P-Fix-TriggerLabelAlign" in _RECORDER_INSTALL_JS, (
            "P-Fix-TriggerLabelAlign marker is missing. Without this fix, "
            "findTriggerLabel uses a different traversal than the executor, "
            "causing recorded case text to diverge from manual/import cases."
        )

    def test_is_label_like_helper_defined(self):
        """_isLabelLike helper must be defined (extracted for tag whitelist)."""
        assert "function _isLabelLike(el)" in _RECORDER_INSTALL_JS, (
            "_isLabelLike helper must be defined. It centralizes the tag "
            "whitelist so findTriggerLabel and the executor use the same "
            "set of label-like elements."
        )

    def test_supports_label_tag(self):
        """Must accept <label> as label-like (highest priority)."""
        assert "tag === 'label'" in _RECORDER_INSTALL_JS, (
            "Must accept <label> as label-like — the canonical form label."
        )

    def test_supports_legend_tag(self):
        """Must accept <legend> as label-like (fieldset legend)."""
        assert "tag === 'legend'" in _RECORDER_INSTALL_JS, (
            "Must accept <legend> as label-like — used by fieldset-wrapped "
            "comboboxes (radio groups, shadcn RadioGroup)."
        )

    def test_supports_shadcn_data_slot_label(self):
        """Must accept [data-slot='form-label'] and [data-slot='label']
        as label-like (shadcn/ui labels)."""
        assert "data-slot" in _RECORDER_INSTALL_JS, (
            "Must accept shadcn data-slot labels (form-label / label). "
            "shadcn/ui Combobox often uses <span data-slot='form-label'> "
            "instead of <label>."
        )
        assert "form-label" in _RECORDER_INSTALL_JS, (
            "Must check for data-slot='form-label'."
        )

    def test_supports_heading_tags(self):
        """Must accept h1-h6 as label-like."""
        assert "/^h[1-6]$/.test(tag)" in _RECORDER_INSTALL_JS, (
            "Must accept h1-h6 as label-like — section headings often "
            "serve as combobox labels in card layouts."
        )

    def test_supports_p_and_span(self):
        """Must accept <p> and <span> as label-like."""
        assert "tag === 'p'" in _RECORDER_INSTALL_JS, (
            "Must accept <p> as label-like."
        )
        assert "tag === 'span'" in _RECORDER_INSTALL_JS, (
            "Must accept <span> as label-like — shadcn labels are often "
            "<span> elements without data-slot."
        )

    def test_div_rejects_block_children(self):
        """<div> must be rejected if it contains block-level children
        (avoids matching container divs with long body text)."""
        assert "blockChild" in _RECORDER_INSTALL_JS, (
            "Must reject <div> with block-level children (div/p/h*/ul/ol/table) "
            "— these are containers, not labels. Without this check, the recorder "
            "would capture section body text as the combobox label."
        )

    def test_text_length_limit_80_chars(self):
        """Text length limit must be 80 chars (aligned with executor
        strategy 9 which uses txt.length < 80)."""
        assert "length <= 80" in _RECORDER_INSTALL_JS, (
            "Text length limit must be 80 chars to align with executor "
            "strategy 9. Previously was 60, which was too strict and missed "
            "labels like 'Filter by Service Type' (21 chars, ok) but would "
            "miss longer labels."
        )

    def test_three_ancestor_levels(self):
        """Must walk 3 ancestor levels (aligned with executor strategy 9)."""
        assert "depth < 3" in _RECORDER_INSTALL_JS, (
            "Must walk 3 ancestor levels to align with executor strategy 9. "
            "Fewer levels miss labels in nested flex/grid layouts; more "
            "levels risk capturing unrelated section text."
        )

    def test_priority_sorting(self):
        """Candidates must be sorted by tag priority
        (label > legend > h* > p > span > div)."""
        assert "_priority" in _RECORDER_INSTALL_JS, (
            "Must sort candidates by tag priority so <label> wins over "
            "<div>, even if the <div> is closer to the trigger. This "
            "matches the executor's strategy of trying <label> first."
        )

    def test_combobox_trigger_debug_log(self):
        """The combobox trigger debug callback must be emitted for diagnostics."""
        assert "__combobox_trigger" in _RECORDER_INSTALL_JS, (
            "Must emit __combobox_trigger debug callback so the Python side "
            "can log whether findTriggerLabel found the label, and the "
            "candidate details (tag/depth) for troubleshooting."
        )

    def test_python_logs_combobox_trigger_debug(self):
        """Python _on_user_action must log DEBUG_COMBOBOX_TRIGGER for
        traceability."""
        source = inspect.getsource(RecordingManager._on_user_action)
        assert "DEBUG_COMBOBOX_TRIGGER" in source, (
            "Python _on_user_action must log DEBUG_COMBOBOX_TRIGGER when "
            "features.__combobox_trigger is true, for traceability."
        )


class TestEvidenceInSource:
    """The fix comment must reference the regression evidence."""

    def test_evidence_runguid_in_source(self):
        """The fix comment must reference runGuid=fddf05bb as evidence."""
        assert "fddf05bb" in _RECORDER_INSTALL_JS, (
            "The fix comment must reference runGuid=fddf05bb for "
            "traceability to the regression evidence."
        )

    def test_evidence_describes_retargeting(self):
        """The fix comment must describe the click retargeting problem."""
        assert "retarget" in _RECORDER_INSTALL_JS.lower(), (
            "The fix comment must describe the click retargeting problem — "
            "this is the core issue being fixed."
        )


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
