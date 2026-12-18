"""P-Fix-AncestorRecordable: resolve click target to nearest recordable ancestor.

Regression evidence (centrifuge_pricing "Filter by Service Type" combobox, 2026-07-24):
  - User clicks shadcn/ui combobox to select a service type filter.
  - shadcn/ui renders combobox as nested structure:
      <button role="combobox">
        <span>Filter by Service Type</span>   ← user's click lands here
        <svg>...</svg>                        ← or here (icon)
      </button>
  - Browser sets event.target to innermost element (<span>/<svg>/<div>).
  - isRecordable(target) returned false (layout tag) → event dropped.
  - MCP log shows 2 DEBUG events with tag=html and tag=div, no RAW events.
  - stop_recording returned 0 steps → "Recording completed but no steps captured".

Fix:
  - Added resolveRecordableTarget(el) JS function:
      1. If isRecordable(el) → return el (direct hit, fast path)
      2. Otherwise, walk up ancestor chain via el.closest(SELECTOR)
         matching the same whitelist as isRecordable
      3. Return ancestor if found, null if none recordable in chain
  - handler() now uses resolveRecordableTarget(originalTarget) instead of
    using event.target directly. isIgnored() still checked on original target
    to preserve noise filter (calendar nav, modal close, etc.).

Coverage:
  - Source contract: resolveRecordableTarget function is present
  - Selector mirror: ancestor selector matches isRecordable whitelist
  - Safety: isIgnored still checked on originalTarget (not ancestor)
  - Redundant isRecordable check kept as defense-in-depth
  - runGuid=d71ff6e1 Step3 regression: shadcn combobox scenario
"""
from __future__ import annotations

import pytest

from src.playwright_server.recorder.recording_manager import (
    _RECORDER_INSTALL_JS,
)


# ─── P-Fix-AncestorRecordable: JS source contract tests ─────────────────

class TestAncestorRecordableFunction:
    """The _RECORDER_INSTALL_JS must define resolveRecordableTarget()."""

    def test_function_defined(self):
        """resolveRecordableTarget function must be defined."""
        assert "function resolveRecordableTarget" in _RECORDER_INSTALL_JS, (
            "resolveRecordableTarget function is missing from "
            "_RECORDER_INSTALL_JS. Without it, clicks on inner elements "
            "of combobox/button (shadcn/ui pattern) are dropped."
        )

    def test_function_returns_null_for_non_element(self):
        """Function must return null for invalid input (null/non-element)."""
        # Check the early return: if (!el || el.nodeType !== 1) return null
        assert "nodeType !== 1" in _RECORDER_INSTALL_JS, (
            "resolveRecordableTarget must check nodeType !== 1 to handle "
            "non-element targets (text nodes, document, null)."
        )

    def test_function_uses_isRecordable_for_fast_path(self):
        """Direct hit on recordable element returns immediately (fast path)."""
        # The function should call isRecordable(el) first
        assert "if (isRecordable(el)) return el" in _RECORDER_INSTALL_JS, (
            "resolveRecordableTarget must try isRecordable(el) first as "
            "fast path before walking ancestors."
        )

    def test_function_uses_closest_for_ancestor_search(self):
        """Ancestor search uses el.closest() (bounded, no infinite loop)."""
        assert "el.closest(sel)" in _RECORDER_INSTALL_JS or "closest(sel)" in _RECORDER_INSTALL_JS, (
            "resolveRecordableTarget must use el.closest() to walk up "
            "ancestor chain. closest() is bounded by document, no loop."
        )

    def test_function_returns_null_when_no_ancestor_found(self):
        """Return null when no recordable ancestor exists (event dropped)."""
        # Check the return null fallback
        assert "return null" in _RECORDER_INSTALL_JS, (
            "resolveRecordableTarget must return null when no recordable "
            "ancestor is found, so handler() can drop the event."
        )


class TestAncestorSelectorMirror:
    """The ancestor selector must mirror isRecordable's whitelist."""

    def test_includes_core_interactive_tags(self):
        """Selector must include button, a, select, textarea."""
        for tag in ("button", "a", "select", "textarea"):
            assert tag in _RECORDER_INSTALL_JS, (
                f"Ancestor selector missing core tag: {tag}"
            )

    def test_includes_input_with_hidden_file_exclusion(self):
        """Selector must include input but exclude type=hidden/file."""
        assert "input:not" in _RECORDER_INSTALL_JS, (
            "Ancestor selector must exclude input[type=hidden] and "
            "input[type=file] via :not() selector."
        )

    def test_includes_combobox_role(self):
        """Selector must include role=combobox (shadcn/ui combobox)."""
        assert 'role="combobox"' in _RECORDER_INSTALL_JS or "role='combobox'" in _RECORDER_INSTALL_JS, (
            "Ancestor selector must include [role=\"combobox\"] to handle "
            "shadcn/ui combobox (the exact regression scenario)."
        )

    def test_includes_option_role(self):
        """Selector must include role=option (combobox dropdown items)."""
        assert 'role="option"' in _RECORDER_INSTALL_JS or "role='option'" in _RECORDER_INSTALL_JS, (
            "Ancestor selector must include [role=\"option\"] to handle "
            "combobox dropdown option clicks."
        )

    def test_includes_framework_class_exceptions(self):
        """Selector must include Ant Design / Element Plus class exceptions."""
        assert "ant-select-item-option" in _RECORDER_INSTALL_JS
        assert "el-select-dropdown__item" in _RECORDER_INSTALL_JS


class TestHandlerUsesResolveRecordableTarget:
    """handler() must use resolveRecordableTarget() instead of direct target."""

    def test_handler_calls_resolveRecordableTarget(self):
        """handler() must call resolveRecordableTarget(originalTarget)."""
        assert "resolveRecordableTarget(originalTarget)" in _RECORDER_INSTALL_JS, (
            "handler() must call resolveRecordableTarget(originalTarget) "
            "instead of using event.target directly."
        )

    def test_handler_returns_when_resolve_returns_null(self):
        """handler() must return early when resolveRecordableTarget returns null."""
        assert "if (!el) return" in _RECORDER_INSTALL_JS, (
            "handler() must return early when resolveRecordableTarget "
            "returns null (no recordable ancestor)."
        )

    def test_isIgnored_checked_on_originalTarget_not_ancestor(self):
        """isIgnored must be checked on originalTarget, not the resolved ancestor.

        This preserves the original noise filter: if user clicked on a
        calendar nav arrow (isIgnored=true), the event is dropped even if
        there's a button ancestor above. Without this, the ancestor search
        could bypass the IGNORE_SELECTORS filter.
        """
        assert "isIgnored(originalTarget)" in _RECORDER_INSTALL_JS, (
            "isIgnored must be checked on originalTarget (not the resolved "
            "ancestor) to preserve the IGNORE_SELECTORS noise filter."
        )

    def test_redundant_isRecordable_check_kept_as_safety_net(self):
        """The isRecordable(el) check should be kept as defense-in-depth,
        extended with probeForInteractivity to accept probed elements."""
        # Even though resolveRecordableTarget guarantees el is recordable,
        # the original check is kept as redundant safety net.
        # P-Fix-ProbeInteractivity: now also accepts probeForInteractivity
        # results (elements that passed the probe but not isRecordable).
        assert "!isRecordable(el)" in _RECORDER_INSTALL_JS, (
            "The isRecordable(el) check should be kept as "
            "defense-in-depth, even though resolveRecordableTarget "
            "already guarantees el is recordable."
        )
        assert "!probeForInteractivity(el)" in _RECORDER_INSTALL_JS, (
            "The safety net must also accept probeForInteractivity results. "
            "Without this, probed elements would be dropped."
        )


# ─── Regression: runGuid=d71ff6e1 Step3 scenario ────────────────────────

class TestRunguidD71ff6e1Regression:
    """Regression test for runGuid=d71ff6e1 Step3 (shadcn/ui combobox).

    Scenario:
      - Page has shadcn-combobox:1 (per audit-dom)
      - User clicks combobox trigger
      - event.target is inner <span>/<svg>/<div> (not the button)
      - Before fix: isRecordable(span)=false → dropped → 0 steps
      - After fix: resolveRecordableTarget(span) finds ancestor
        <button role="combobox"> → step captured
    """

    def test_p_fix_marker_present(self):
        """P-Fix-AncestorRecordable marker must be present in source."""
        assert "P-Fix-AncestorRecordable" in _RECORDER_INSTALL_JS, (
            "P-Fix-AncestorRecordable marker is missing. This identifies "
            "the fix block in the source code for traceability."
        )

    def test_evidence_comment_present(self):
        """The fix comment must reference runGuid=d71ff6e1 as evidence."""
        assert "d71ff6e1" in _RECORDER_INSTALL_JS, (
            "The fix comment must reference the regression runGuid "
            "(d71ff6e1) for traceability to the original failure."
        )

    def test_shadcn_combobox_mentioned(self):
        """The fix comment must mention shadcn/ui combobox as the trigger."""
        assert "shadcn" in _RECORDER_INSTALL_JS.lower(), (
            "The fix comment must mention shadcn/ui combobox as the "
            "component pattern that triggered this fix."
        )


# ─── Cross-project applicability ──────────────────────────────────────────

class TestCrossProjectApplicability:
    """The fix applies to all 5 projects (shared recorder).

    All projects share the same _RECORDER_INSTALL_JS, so the fix
    automatically applies to:
      - centrifuge_pricing (shadcn/ui combobox)
      - oneforma (Ant Design select)
      - flow (Element Plus select)
      - ups (custom dropdown)
      - intune (Fluent UI dropdown)
    """

    def test_ant_select_class_in_selector(self):
        """Ant Design select option class must be in ancestor selector."""
        # Already covered by TestAncestorSelectorMirror, but explicit here
        # for cross-project documentation.
        assert ".ant-select-item-option" in _RECORDER_INSTALL_JS

    def test_el_select_class_in_selector(self):
        """Element Plus select option class must be in ancestor selector."""
        assert ".el-select-dropdown__item" in _RECORDER_INSTALL_JS

    def test_combobox_role_covers_shadcn(self):
        """role=combobox covers shadcn/ui, radix, and other modern libraries."""
        assert 'role="combobox"' in _RECORDER_INSTALL_JS


# ─── P-Fix-AncestorRecordable-Reload: version-gated re-installation ──────

class TestVersionGatedReinstall:
    """The recorder JS must re-install when source version changes.

    Problem (runGuid=b5b2c117): the page already had __recorder_installed=true
    from a previous recording session, so the new resolveRecordableTarget
    function was never injected → clicks still dropped.

    Fix: gate installation by __recorder_version. When _VERSION differs from
    the installed version, force re-install. Also remove old event listeners
    before adding new ones (prevent duplicate emission).
    """

    def test_version_check_present(self):
        """The JS must check __recorder_version against _VERSION."""
        assert "__recorder_version" in _RECORDER_INSTALL_JS, (
            "Version check is missing. Without it, the recorder uses stale "
            "JS when re-installed on the same page."
        )

    def test_version_constant_defined(self):
        """A _VERSION constant must be defined and bumped on each fix."""
        assert "var _VERSION" in _RECORDER_INSTALL_JS or "_VERSION =" in _RECORDER_INSTALL_JS, (
            "_VERSION constant must be defined. Bump this on every "
            "_RECORDER_INSTALL_JS change to force re-installation."
        )

    def test_version_mismatch_triggers_reinstall(self):
        """When installed version != _VERSION, JS must re-install (not return early)."""
        # The check should be: if installed AND version matches → return early
        # If version differs → fall through to re-install
        assert "__recorder_version === _VERSION" in _RECORDER_INSTALL_JS, (
            "Version comparison must use === to trigger re-install when "
            "versions differ."
        )


class TestListenerRemovalOnReinstall:
    """Re-installation must remove old listeners before adding new ones.

    Without removeEventListener, each re-install stacks another handler on
    the same event, causing duplicate step emission. We use
    window.__recorder_prev_handler to track the previous handler reference.
    """

    def test_prev_handler_removal_present(self):
        """JS must remove previous handler before adding new one."""
        assert "removeEventListener" in _RECORDER_INSTALL_JS, (
            "removeEventListener is missing. Without it, re-installation "
            "stacks handlers and causes duplicate steps."
        )

    def test_prev_handler_stored_in_window(self):
        """Previous handler reference must be stored for later removal."""
        assert "__recorder_prev_handler" in _RECORDER_INSTALL_JS, (
            "__recorder_prev_handler reference is missing. Without it, "
            "the new install cannot remove the old handler."
        )

    def test_prev_handler_stored_before_add(self):
        """Handler reference must be stored BEFORE addEventListener."""
        # Order matters: store ref → addEventListener → next install can remove
        install_pos = _RECORDER_INSTALL_JS.find("addEventListener('click'")
        store_pos = _RECORDER_INSTALL_JS.find("__recorder_prev_handler = handler")
        assert store_pos > 0 and install_pos > 0, (
            "Either __recorder_prev_handler=handler or addEventListener "
            "is missing from the JS source."
        )
        assert store_pos < install_pos, (
            "Handler reference must be stored BEFORE addEventListener so "
            "the next re-install can remove it."
        )

    def test_removal_wrapped_in_try_catch(self):
        """removeEventListener must be wrapped in try/catch (defensive)."""
        # The removal is wrapped to handle cases where the document has
        # been replaced (e.g., page navigation during recording).
        removal_pos = _RECORDER_INSTALL_JS.find("removeEventListener('click'")
        # Find the enclosing try/catch
        before = _RECORDER_INSTALL_JS[max(0, removal_pos - 200):removal_pos]
        after = _RECORDER_INSTALL_JS[removal_pos:removal_pos + 200]
        assert "try" in before or "try {" in before, (
            "removeEventListener must be wrapped in try/catch to handle "
            "edge cases (e.g., document replaced)."
        )


# ─── P-Fix-InteractiveDiv (v3): interactive div attributes ──────────────

class TestInteractiveDivAttributes:
    """v3: isRecordable and resolveRecordableTarget must capture interactive
    divs that lack semantic tags/roles.

    Regression evidence (runGuid=150564f5, 2026-07-24):
      - User selects from "Filter by Service Type" shadcn/ui combobox.
      - Combobox trigger is button[role=combobox] (detected by audit-dom).
      - But 4 clicks landed on tag=div role= (empty) — no recordable ancestor.
      - resolveRecordableTarget returned null for all 4 → events dropped.
      - stop_recording returned 2 steps (Add Service + Close), missing the
        dropdown selection entirely.

    Root cause: the combobox popover content (options) are rendered in a
    portal at end of <body>. Some shadcn/ui Command items or Radix popper
    wrappers are plain <div> elements without role="option". The isRecordable
    whitelist only checked semantic tags + ARIA roles + framework classes,
    missing attribute-based interactivity signals.

    Fix (v3): broaden both isRecordable and resolveRecordableTarget to also
    check for:
      - [tabindex]: keyboard-focusable elements
      - [aria-haspopup]: elements that open popups
      - [aria-expanded]: expandable/collapsible controls
      - [cmdk-item]: shadcn/ui Command items
      - [data-cmdk-item]: alternative cmdk attribute
      - [data-radix-popper-content-wrapper]: Radix Popover wrapper
      - [onclick]: inline onclick handler
    """

    def test_p_fix_interactive_div_marker_present(self):
        """P-Fix-InteractiveDiv marker must be present for traceability."""
        assert "P-Fix-InteractiveDiv" in _RECORDER_INSTALL_JS, (
            "P-Fix-InteractiveDiv marker is missing. This identifies the "
            "v3 fix block in the source code."
        )

    def test_isRecordable_checks_tabindex(self):
        """isRecordable must return true for elements with tabindex attribute."""
        assert "hasAttribute('tabindex')" in _RECORDER_INSTALL_JS, (
            "isRecordable must check for tabindex attribute. Elements with "
            "tabindex are keyboard-focusable and represent interactive "
            "controls (custom dropdowns, tabbable divs, etc.)."
        )

    def test_isRecordable_checks_aria_haspopup(self):
        """isRecordable must return true for elements with aria-haspopup."""
        assert "hasAttribute('aria-haspopup')" in _RECORDER_INSTALL_JS, (
            "isRecordable must check for aria-haspopup. Elements with this "
            "attribute are explicitly marked as opening a popup (dropdown, "
            "dialog, listbox, etc.)."
        )

    def test_isRecordable_checks_aria_expanded(self):
        """isRecordable must return true for elements with aria-expanded."""
        assert "hasAttribute('aria-expanded')" in _RECORDER_INSTALL_JS, (
            "isRecordable must check for aria-expanded. Elements with this "
            "attribute are expandable/collapsible controls (accordions, "
            "dropdowns, etc.)."
        )

    def test_isRecordable_checks_cmdk_item(self):
        """isRecordable must return true for shadcn/ui Command items."""
        assert "cmdk-item" in _RECORDER_INSTALL_JS, (
            "isRecordable must check for cmdk-item attribute. shadcn/ui "
            "Command items use this attribute and may lack role=option."
        )

    def test_isRecordable_checks_data_cmdk_item(self):
        """isRecordable must return true for data-cmdk-item attribute."""
        assert "data-cmdk-item" in _RECORDER_INSTALL_JS, (
            "isRecordable must check for data-cmdk-item as alternative to "
            "cmdk-item attribute."
        )

    def test_isRecordable_checks_radix_popper_wrapper(self):
        """isRecordable must return true for Radix popper content wrapper."""
        assert "data-radix-popper-content-wrapper" in _RECORDER_INSTALL_JS, (
            "isRecordable must check for data-radix-popper-content-wrapper. "
            "Radix Popover/Tooltip creates this wrapper div which may "
            "intercept clicks."
        )

    def test_isRecordable_checks_onclick(self):
        """isRecordable must return true for elements with inline onclick."""
        assert "hasAttribute('onclick')" in _RECORDER_INSTALL_JS, (
            "isRecordable must check for onclick attribute. Elements with "
            "inline onclick handlers are explicitly interactive."
        )

    def test_resolveRecordableTarget_includes_tabindex_selector(self):
        """Ancestor selector must include [tabindex] for ancestor lookup."""
        assert "'[tabindex]'" in _RECORDER_INSTALL_JS, (
            "resolveRecordableTarget selector must include [tabindex] so "
            "clicks on children of tabindex elements resolve to the ancestor."
        )

    def test_resolveRecordableTarget_includes_aria_haspopup_selector(self):
        """Ancestor selector must include [aria-haspopup]."""
        assert "'[aria-haspopup]'" in _RECORDER_INSTALL_JS, (
            "resolveRecordableTarget selector must include [aria-haspopup]."
        )

    def test_resolveRecordableTarget_includes_aria_expanded_selector(self):
        """Ancestor selector must include [aria-expanded]."""
        assert "'[aria-expanded]'" in _RECORDER_INSTALL_JS, (
            "resolveRecordableTarget selector must include [aria-expanded]."
        )

    def test_resolveRecordableTarget_includes_cmdk_item_selector(self):
        """Ancestor selector must include [cmdk-item] and [data-cmdk-item]."""
        assert "'[cmdk-item], [data-cmdk-item]'" in _RECORDER_INSTALL_JS, (
            "resolveRecordableTarget selector must include both cmdk-item "
            "attribute variants for shadcn/ui Command items."
        )

    def test_resolveRecordableTarget_includes_radix_wrapper_selector(self):
        """Ancestor selector must include [data-radix-popper-content-wrapper]."""
        assert "'[data-radix-popper-content-wrapper]'" in _RECORDER_INSTALL_JS, (
            "resolveRecordableTarget selector must include "
            "[data-radix-popper-content-wrapper] for Radix Popover wrappers."
        )

    def test_resolveRecordableTarget_includes_onclick_selector(self):
        """Ancestor selector must include [onclick]."""
        assert "'[onclick]'" in _RECORDER_INSTALL_JS, (
            "resolveRecordableTarget selector must include [onclick] for "
            "elements with inline click handlers."
        )


# ─── P-Fix-DebugV3: enhanced DEBUG logging ─────────────────────────────

class TestDebugV3EnhancedLogging:
    """v3: DEBUG log must include outerHTML + parent chain for diagnosis.

    Without this, when a click is dropped (resolveRecordableTarget returns
    null), we cannot determine what element the user actually clicked on.
    The enhanced DEBUG log captures:
      - outer_html: first 200 chars of event.target.outerHTML
      - parents: 3-level parent chain (tag + role + class)
    """

    def test_outer_html_captured(self):
        """DEBUG payload must include outer_html field."""
        assert "outer_html" in _RECORDER_INSTALL_JS, (
            "DEBUG log must capture outer_html (truncated outerHTML) so "
            "dropped clicks can be diagnosed without a second test run."
        )

    def test_parents_chain_captured(self):
        """DEBUG payload must include parents field (parent chain)."""
        assert "parents" in _RECORDER_INSTALL_JS, (
            "DEBUG log must capture parents (3-level parent chain) so we "
            "can see the DOM hierarchy of dropped clicks."
        )

    def test_outer_html_truncated(self):
        """outer_html must be truncated to prevent oversized payloads."""
        assert "substring(0, 200)" in _RECORDER_INSTALL_JS, (
            "outer_html must be truncated to 200 chars to prevent oversized "
            "debug payloads from slowing down the recording."
        )

    def test_parent_chain_depth_is_3(self):
        """Parent chain must walk exactly 3 levels (enough for context)."""
        assert "_pi < 3" in _RECORDER_INSTALL_JS, (
            "Parent chain must walk 3 levels. Too few misses the container "
            "context; too many is noisy."
        )

    def test_debug_detail_log_present_in_python(self):
        """Python side must log DEBUG_DETAIL when outer_html or parents present."""
        # This is checked by verifying the Python source has DEBUG_DETAIL
        from src.playwright_server.recorder.recording_manager import RecordingManager
        import inspect
        source = inspect.getsource(RecordingManager._on_user_action)
        assert "DEBUG_DETAIL" in source, (
            "Python _on_user_action must log DEBUG_DETAIL when outer_html or "
            "parents are present, for enhanced diagnostics."
        )


# ─── Version bump: _VERSION = 3 ─────────────────────────────────────────

class TestVersionBumpedToV3:
    """_VERSION must be bumped to force re-injection of JS changes.

    Note: _VERSION is now 5 (bumped from 4 after reverting MutationObserver
    and adding the P-Fix-ComboboxOption dropdown option capture).
    """

    def test_version_is_at_least_3(self):
        """_VERSION must be at least 3 (currently 5 for P-Fix-ComboboxOption)."""
        # Extract _VERSION value
        import re
        match = re.search(r'var _VERSION\s*=\s*(\d+)', _RECORDER_INSTALL_JS)
        assert match, "_VERSION constant must be defined"
        version = int(match.group(1))
        assert version >= 3, (
            f"_VERSION must be >= 3 (currently {version}). The v3 changes "
            "(interactive div attributes + enhanced DEBUG logging) must be "
            "included in the installed JS."
        )


# ─── Regression: runGuid=150564f5 scenario ──────────────────────────────

class TestRunguid150564f5Regression:
    """Regression test for runGuid=150564f5 (centrifuge_pricing combobox).

    Scenario:
      - User on centrifuge-dev.azurewebsites.net/admin/Services
      - "Filter by Service Type" is a shadcn/ui combobox (button[role=combobox])
      - audit-dom detected: shadcn-combobox:1, centrifuge_admin_comboboxes:[{text:"All Services"}]
      - User clicked "Add Service" (captured) then "Close" (captured)
      - Then clicked 4 times on div/html — ALL dropped
      - DEBUG logs: tag=div role= (empty) for 3 clicks, tag=html for 1 click
      - NO change events in the recording window
      - stop_recording returned 2 steps (Add Service + Close), missing dropdown selection

    Root cause: clicks landed on non-semantic divs (popover content wrappers
    or command items without role=option). resolveRecordableTarget returned
    null because the selector list only included semantic tags + ARIA roles +
    framework classes.

    Fix: v3 broadens isRecordable and resolveRecordableTarget to also check
    for interactive div attributes (tabindex, aria-haspopup, aria-expanded,
    cmdk-item, data-radix-popper-content-wrapper, onclick).
    """

    def test_evidence_runguid_in_source(self):
        """The fix comment must reference runGuid=150564f5 as evidence."""
        assert "150564f5" in _RECORDER_INSTALL_JS, (
            "The v3 fix comment must reference runGuid=150564f5 for "
            "traceability to the regression evidence."
        )

    def test_combobox_audit_dom_evidence_in_source(self):
        """The fix comment must mention the audit-dom evidence."""
        assert "button[role=combobox]" in _RECORDER_INSTALL_JS or \
               "button[role='combobox']" in _RECORDER_INSTALL_JS, (
            "The fix comment must reference the audit-dom detection "
            "(button[role=combobox]) as evidence."
        )


# ─── P-Fix-ProbeInteractivity: deep-probe for ambiguous clicks ─────────

class TestProbeInteractivity:
    """P-Fix-ProbeInteractivity: unified deep-probe function.

    When isRecordable() (fast-path) AND resolveRecordableTarget's ancestor
    closest() search both fail, probeForInteractivity() is the last-chance
    probe. It checks:

      Tier A: non-semantic interaction attributes on the element itself
        - tabindex, aria-haspopup, aria-expanded, aria-selected
        - cmdk-item / data-cmdk-item (shadcn/ui Command items)
        - data-radix-popper-content-wrapper (Radix portal)
        - onclick, contenteditable

      Tier B: semantic container context (one closest() call)
        - [role="listbox"], [role="list"], [role="menu"]
        - [role="dialog"], [role="alertdialog"]
        - [role="tree"], [role="grid"]
        - [data-radix-popper-content-wrapper]
        - .ant-select-dropdown, .el-select-dropdown
        - .ant-select-item-option, .el-select-dropdown__item

    This replaces the previous inline P-Fix-ComboboxOption code with a
    reusable, well-documented function. It's called ONLY after the
    fast-path and ancestor search fail, so performance impact is limited
    to genuinely ambiguous clicks.

    Regression evidence (runGuid=150564f5, 2026-07-24):
      - User selected from "Filter by Service Type" shadcn/ui combobox.
      - Options were plain <div> with no attributes in a Radix popper.
      - 4 clicks dropped by isRecordable + closest.
      - probeForInteractivity's Tier B detects the popper container.
    """

    def test_marker_present(self):
        """The P-Fix-ProbeInteractivity marker must be present."""
        assert "P-Fix-ProbeInteractivity" in _RECORDER_INSTALL_JS, (
            "P-Fix-ProbeInteractivity marker is missing. Without this fix, "
            "clicks on plain <div> options inside combobox dropdowns are "
            "silently dropped."
        )

    def test_function_defined(self):
        """probeForInteractivity function must be defined."""
        assert "function probeForInteractivity(el)" in _RECORDER_INSTALL_JS, (
            "probeForInteractivity function must be defined as a standalone "
            "reusable function, not inline code."
        )

    def test_called_in_resolveRecordableTarget(self):
        """resolveRecordableTarget must call probeForInteractivity."""
        assert "probeForInteractivity(el)" in _RECORDER_INSTALL_JS, (
            "resolveRecordableTarget must call probeForInteractivity(el) "
            "after the ancestor search fails."
        )

    def test_called_after_ancestor_search(self):
        """probeForInteractivity must be called AFTER the ancestor closest().

        If called before, it would short-circuit the ancestor search and
        prevent legitimate ancestor resolution (e.g., clicking an icon
        inside a button inside a listbox should resolve to the button).
        """
        idx_probe_call = _RECORDER_INSTALL_JS.index("var probed = probeForInteractivity(el);")
        idx_ancestor_return = _RECORDER_INSTALL_JS.index(
            "if (ancestor && ancestor.nodeType === 1) return ancestor;"
        )
        assert idx_ancestor_return < idx_probe_call, (
            "probeForInteractivity must be called AFTER the ancestor search "
            "returns. Otherwise it would prevent legitimate ancestor "
            "resolution for clicks inside interaction containers."
        )

    # ── Tier A: non-semantic interaction attributes ──

    def test_tier_a_checks_tabindex(self):
        """Tier A must check tabindex attribute."""
        assert "hasAttribute('tabindex')" in _RECORDER_INSTALL_JS, (
            "Tier A must check for tabindex — keyboard-focusable elements."
        )

    def test_tier_a_checks_aria_haspopup(self):
        """Tier A must check aria-haspopup attribute."""
        assert "hasAttribute('aria-haspopup')" in _RECORDER_INSTALL_JS, (
            "Tier A must check for aria-haspopup — popup-opening elements."
        )

    def test_tier_a_checks_aria_expanded(self):
        """Tier A must check aria-expanded attribute."""
        assert "hasAttribute('aria-expanded')" in _RECORDER_INSTALL_JS, (
            "Tier A must check for aria-expanded — expandable controls."
        )

    def test_tier_a_checks_aria_selected(self):
        """Tier A must check aria-selected attribute."""
        assert "hasAttribute('aria-selected')" in _RECORDER_INSTALL_JS, (
            "Tier A must check for aria-selected — selected option state."
        )

    def test_tier_a_checks_cmdk_item(self):
        """Tier A must check cmdk-item / data-cmdk-item attributes."""
        assert "hasAttribute('cmdk-item')" in _RECORDER_INSTALL_JS, (
            "Tier A must check for cmdk-item — shadcn/ui Command items."
        )

    def test_tier_a_checks_onclick(self):
        """Tier A must check onclick attribute."""
        assert "hasAttribute('onclick')" in _RECORDER_INSTALL_JS, (
            "Tier A must check for onclick — inline click handlers."
        )

    # ── Tier B: semantic container context ──

    def test_tier_b_checks_role_listbox(self):
        """Tier B must detect [role='listbox'] container."""
        assert '[role="listbox"]' in _RECORDER_INSTALL_JS, (
            "Tier B must detect [role='listbox'] — combobox option lists."
        )

    def test_tier_b_checks_role_menu(self):
        """Tier B must detect [role='menu'] container."""
        assert '[role="menu"]' in _RECORDER_INSTALL_JS, (
            "Tier B must detect [role='menu'] — dropdown menu items."
        )

    def test_tier_b_checks_role_dialog(self):
        """Tier B must detect [role='dialog'] container."""
        assert '[role="dialog"]' in _RECORDER_INSTALL_JS, (
            "Tier B must detect [role='dialog'] — modal content."
        )

    def test_tier_b_checks_radix_popper_wrapper(self):
        """Tier B must detect [data-radix-popper-content-wrapper]."""
        assert '[data-radix-popper-content-wrapper]' in _RECORDER_INSTALL_JS, (
            "Tier B must detect [data-radix-popper-content-wrapper] — "
            "Radix Popover/Select portal."
        )

    def test_tier_b_checks_ant_select_dropdown(self):
        """Tier B must detect .ant-select-dropdown container."""
        assert ".ant-select-dropdown" in _RECORDER_INSTALL_JS, (
            "Tier B must detect .ant-select-dropdown — Ant Design dropdowns."
        )

    def test_tier_b_checks_el_select_dropdown(self):
        """Tier B must detect .el-select-dropdown container."""
        assert ".el-select-dropdown" in _RECORDER_INSTALL_JS, (
            "Tier B must detect .el-select-dropdown — Element Plus dropdowns."
        )

    # ── Safety net in handler ──

    def test_safety_net_accepts_probed_elements(self):
        """The handler's safety net must accept probeForInteractivity results.

        The safety net `if (!isRecordable(el)) return;` would drop elements
        that passed the probe but not the strict isRecordable whitelist.
        It must be updated to: `if (!isRecordable(el) && !probeForInteractivity(el)) return;`
        """
        assert "!probeForInteractivity(el)" in _RECORDER_INSTALL_JS, (
            "The handler safety net must also accept elements that passed "
            "probeForInteractivity. Without this, probed elements would be "
            "dropped by the safety net."
        )

    # ── Evidence ──

    def test_evidence_runguid_in_source(self):
        """The fix comment must reference runGuid=150564f5 as evidence."""
        assert "150564f5" in _RECORDER_INSTALL_JS, (
            "The fix comment must reference runGuid=150564f5 for "
            "traceability to the regression evidence."
        )


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
