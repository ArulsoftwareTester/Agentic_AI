"""Unit tests for P2-Task14: SideEffectDetector css_prefix awareness (B11 parity).

Background:
    side_effect_detector.py hardcoded ``.ant-tabs-tab-active``,
    ``.ant-modal-wrap .ant-modal``, ``.ant-select-dropdown``, etc. in the
    snapshot / error-toast JS strings. For projects with a custom antd
    ``prefixCls`` (e.g. testing_coworker uses ``prefixCls='ai-testing'``),
    all ``.ant-*`` classes are rewritten to ``.ai-testing-*`` at render
    time. The hardcoded selectors never matched -> ``active_tab`` stayed
    empty -> L1Verify reported ``TAB_NOT_SWITCHED`` false negatives, and
    modal detection silently missed modals (``MODAL_NOT_OPENED``).

    B11 fixed ``audit_dom`` to consume ``semantic_snapshot.css_prefix``;
    B11/B12 fixed the executor injection chain. But ``side_effect_detector.py``
    was missed — half the diagnostic chain spoke the project's language,
    the other half was stuck on Ant Design defaults.

P2-Task14: ``_build_snapshot_js(css_prefix)`` and
``_build_error_toast_js(css_prefix)`` now substitute a ``__CSS_PREFIX__``
placeholder. ``SideEffectDetector`` loads ``css_prefix`` from
``config_loader.get_semantic_snapshot(project)`` at construction time and
caches per-project JS so YAML is read at most once per project (NOT per
call). Element UI (``.el-*``), radix / shadcn, and role-based selectors
are framework-agnostic and preserved as-is.

Test coverage (parity with tests/adhoc/test_p_fix_audit_prefix.py):
    1. Prefix-aware snapshot JS uses ``.{prefix}-*`` (no ``.ant-*`` leakage).
    2. Default prefix ``"ant"`` reproduces legacy JS (backward compat).
    3. ``SideEffectDetector(project=...)`` loads css_prefix from snapshot;
       missing/None snapshot falls back to ``"ant"``.
    4. Modal detection with custom prefix uses ``.{prefix}-modal``.
    5. Tab detection with custom prefix uses ``.{prefix}-tabs-tab-active``.
    6. ``diff()`` (DOM delta measurement) is unaffected by css_prefix.
    7. Error-toast JS is prefix-aware (message/notification/form-item-explain).
    8. Wizard / dropdown / spinner selectors are prefix-aware.
    9. Per-project caching: YAML read at most once per project.
"""
import os
import sys
from unittest.mock import patch

import pytest

# Make ``src`` importable so ``from playwright_server.side_effect_detector ...``
# resolves the same way the other adhoc tests do.
_HERE = os.path.dirname(os.path.abspath(__file__))
_SRC = os.path.normpath(os.path.join(_HERE, "..", "..", "src"))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from playwright_server.side_effect_detector import (  # noqa: E402
    SideEffectDetector,
    PageSnapshot,
    SideEffect,
    _build_snapshot_js,
    _build_error_toast_js,
    _resolve_css_prefix,
    _SNAPSHOT_JS,
    _ERROR_TOAST_JS,
)


# ── Selector names that MUST be built from css_prefix (regression guard) ──
# Each tuple: (human name, selector fragment with the ant-prefix slot, JS builder).
# The fragment uses an ``{p}`` slot for the prefix so the same assertion works
# for both "ant" (legacy) and "ai-testing" (custom) cases.
_PREFIX_AWARE_SNAPSHOT_SELECTORS = [
    ("modal",              ".{p}-modal-wrap:not([style*=\"display: none\"]) .{p}-modal"),
    ("modal_body",         ".{p}-modal-body"),
    ("steps_item_active",  ".{p}-steps-item-active .{p}-steps-item-title"),
    ("steps_item_process", ".{p}-steps-item-process .{p}-steps-item-title"),
    ("tabs_tab_active",    ".{p}-tabs-tab-active"),
    ("select_dropdown",    ".{p}-select-dropdown"),
    ("spin_spinning",      ".{p}-spin-spinning"),
]

_PREFIX_AWARE_ERROR_TOAST_SELECTORS = [
    ("message_error",              ".{p}-message-error"),
    ("notification_notice_error",  ".{p}-notification-notice-error"),
    ("form_item_explain_class",    "__{p_upper}__"),  # placeholder, see below
    ("form_item_explain_closest",  ".{p}-form-item-explain"),
]


class TestPrefixAwareSnapshotJs:
    """Tests for _build_snapshot_js — the semantic-layer-aligned path."""

    @pytest.mark.parametrize("prefix", ["ai-testing", "ant", "el", "custom-prefix"])
    def test_uses_prefix_selectors(self, prefix):
        """Generated snapshot JS must contain .{prefix}-* selectors."""
        js = _build_snapshot_js(prefix)
        assert f".{prefix}-tabs-tab-active" in js
        assert f".{prefix}-modal-wrap" in js
        assert f".{prefix}-modal" in js
        assert f".{prefix}-select-dropdown" in js
        assert f".{prefix}-spin-spinning" in js
        assert f".{prefix}-steps-item-active" in js

    def test_no_hardcoded_ant_selectors_for_custom_prefix(self):
        """Prefix-aware JS (ai-testing) must NOT contain hardcoded .ant-* selectors."""
        js = _build_snapshot_js("ai-testing")
        assert ".ant-tabs-tab-active" not in js
        assert ".ant-modal-wrap" not in js
        assert ".ant-modal" not in js
        assert ".ant-select-dropdown" not in js
        assert ".ant-spin-spinning" not in js
        assert ".ant-steps-item-active" not in js
        assert ".ant-steps-item-process" not in js
        assert ".ant-modal-body" not in js

    def test_no_leftover_placeholder_for_custom_prefix(self):
        """No __CSS_PREFIX__ placeholder should remain after substitution."""
        js = _build_snapshot_js("ai-testing")
        assert "__CSS_PREFIX__" not in js

    def test_no_leftover_placeholder_for_default_prefix(self):
        """Default 'ant' must also leave no placeholder behind."""
        js = _build_snapshot_js("ant")
        assert "__CSS_PREFIX__" not in js

    def test_element_ui_selectors_preserved(self):
        """Element UI .el-* selectors are framework-agnostic and must be preserved."""
        js = _build_snapshot_js("ai-testing")
        # .el-* should still be present as a framework fallback
        assert ".el-dialog" in js
        assert ".el-tabs__item.is-active" in js
        assert ".el-select-dropdown" in js
        assert ".el-loading-spinner" in js

    def test_role_based_selectors_preserved(self):
        """Role-based / radix / shadcn selectors are framework-agnostic, preserved."""
        js = _build_snapshot_js("ai-testing")
        assert '[role="dialog"][aria-modal="true"]' in js
        assert '[role="tab"][aria-selected="true"]' in js
        assert "[data-radix-dialog-content]" in js

    def test_has_return_statement(self):
        """Generated JS must end with a return statement block."""
        js = _build_snapshot_js("ai-testing")
        assert "return {" in js

    def test_has_balanced_braces(self):
        """Generated JS must have balanced curly braces (no broken template)."""
        js = _build_snapshot_js("ai-testing")
        open_braces = js.count("{")
        close_braces = js.count("}")
        assert open_braces == close_braces, (
            f"Unbalanced braces: {open_braces} open vs {close_braces} close"
        )

    def test_modal_detection_with_custom_prefix(self):
        """Modal detection must use .{prefix}-modal selectors (closes MODAL_NOT_OPENED)."""
        js = _build_snapshot_js("ai-testing")
        # The exact modal-wrap + modal compound selector must be present
        assert (
            '.ai-testing-modal-wrap:not([style*="display: none"]) .ai-testing-modal'
        ) in js

    def test_tab_detection_with_custom_prefix(self):
        """Tab detection must use .{prefix}-tabs-tab-active (closes TAB_NOT_SWITCHED)."""
        js = _build_snapshot_js("ai-testing")
        assert ".ai-testing-tabs-tab-active" in js

    def test_wizard_steps_detection_with_custom_prefix(self):
        """Wizard (ant-steps) detection must use .{prefix}-steps-item-* selectors."""
        js = _build_snapshot_js("ai-testing")
        assert ".ai-testing-steps-item-active .ai-testing-steps-item-title" in js
        assert ".ai-testing-steps-item-process .ai-testing-steps-item-title" in js

    def test_dropdown_and_spinner_with_custom_prefix(self):
        """Dropdown / spinner detection must use prefix-aware selectors."""
        js = _build_snapshot_js("ai-testing")
        assert ".ai-testing-select-dropdown" in js
        assert ".ai-testing-spin-spinning" in js

    @pytest.mark.parametrize("name,frag", _PREFIX_AWARE_SNAPSHOT_SELECTORS)
    def test_each_selector_is_prefix_aware(self, name, frag):
        """Every Ant Design family selector must render with the supplied prefix."""
        js = _build_snapshot_js("ai-testing")
        expected = frag.replace("{p}", "ai-testing")
        assert expected in js, f"selector {name!r} not prefix-aware: expected {expected!r}"

    @pytest.mark.parametrize("name,frag", _PREFIX_AWARE_SNAPSHOT_SELECTORS)
    def test_each_selector_legacy_equivalent(self, name, frag):
        """With prefix='ant', every selector must render the legacy .ant-* form."""
        js = _build_snapshot_js("ant")
        expected = frag.replace("{p}", "ant")
        assert expected in js, f"selector {name!r} legacy form missing: expected {expected!r}"


class TestPrefixAwareErrorToastJs:
    """Tests for _build_error_toast_js — prefix-aware error-toast detection."""

    def test_uses_prefix_for_message_and_notification(self):
        """Error-toast selectors must use .{prefix}-message-error etc."""
        js = _build_error_toast_js("ai-testing")
        assert ".ai-testing-message-error" in js
        assert ".ai-testing-notification-notice-error" in js

    def test_uses_prefix_for_form_item_explain(self):
        """Form-validation exclusion must use prefix-aware class checks."""
        js = _build_error_toast_js("ai-testing")
        # cls.includes(...) checks (string form, no leading dot)
        assert "ai-testing-form-item-explain" in js
        assert "ai-testing-form-item-explain-error" in js
        # el.closest(...) checks (selector form, with leading dot)
        assert ".ai-testing-form-item-explain" in js

    def test_no_hardcoded_ant_selectors_for_custom_prefix(self):
        """Error-toast JS (ai-testing) must NOT contain hardcoded .ant-* selectors."""
        js = _build_error_toast_js("ai-testing")
        assert ".ant-message-error" not in js
        assert ".ant-notification-notice-error" not in js
        assert "ant-form-item-explain" not in js

    def test_no_leftover_placeholder(self):
        """No __CSS_PREFIX__ placeholder should remain."""
        assert "__CSS_PREFIX__" not in _build_error_toast_js("ai-testing")
        assert "__CSS_PREFIX__" not in _build_error_toast_js("ant")

    def test_element_ui_toast_selectors_preserved(self):
        """Element UI toast selectors are framework-agnostic, preserved."""
        js = _build_error_toast_js("ai-testing")
        assert ".el-message--error" in js
        assert ".el-notification--error" in js
        assert "el-form-item__error" in js

    def test_has_return_statement(self):
        """Generated JS must return a result object."""
        js = _build_error_toast_js("ai-testing")
        assert "return {detected:" in js or "return {" in js

    def test_has_balanced_braces(self):
        """Generated JS must have balanced curly braces."""
        js = _build_error_toast_js("ai-testing")
        open_braces = js.count("{")
        close_braces = js.count("}")
        assert open_braces == close_braces, (
            f"Unbalanced braces: {open_braces} open vs {close_braces} close"
        )


class TestLegacyBackwardCompat:
    """Default prefix 'ant' must reproduce the legacy JS byte-for-byte."""

    def test_default_snapshot_equals_legacy_constant(self):
        """_build_snapshot_js('ant') must equal the module-level _SNAPSHOT_JS."""
        assert _build_snapshot_js("ant") == _SNAPSHOT_JS

    def test_default_error_toast_equals_legacy_constant(self):
        """_build_error_toast_js('ant') must equal the module-level _ERROR_TOAST_JS."""
        assert _build_error_toast_js("ant") == _ERROR_TOAST_JS

    def test_no_arg_builder_uses_ant(self):
        """Calling the builder with no arg defaults to 'ant'."""
        assert _build_snapshot_js() == _SNAPSHOT_JS
        assert _build_error_toast_js() == _ERROR_TOAST_JS

    def test_default_snapshot_has_ant_selectors(self):
        """Default 'ant' JS must contain the legacy .ant-* selectors."""
        js = _build_snapshot_js("ant")
        assert ".ant-tabs-tab-active" in js
        assert ".ant-modal-wrap" in js

    def test_none_prefix_falls_back_to_ant(self):
        """css_prefix=None must fall back to 'ant' (not crash, not empty)."""
        js = _build_snapshot_js(None)
        assert ".ant-tabs-tab-active" in js
        assert "__CSS_PREFIX__" not in js

    def test_empty_prefix_falls_back_to_ant(self):
        """css_prefix='' (falsy) must fall back to 'ant'."""
        js = _build_snapshot_js("")
        assert ".ant-tabs-tab-active" in js


class TestResolveCssPrefix:
    """Tests for _resolve_css_prefix — the construction-time loader."""

    def test_explicit_css_prefix_wins(self):
        """An explicit css_prefix must be used as-is, ignoring project."""
        assert _resolve_css_prefix("ai-testing", "oneforma") == "ai-testing"

    def test_explicit_empty_falls_back_via_project(self):
        """Empty css_prefix delegates to project snapshot lookup."""
        with patch("src.mcp_server.config_loader.get_semantic_snapshot",
                   return_value={"css_prefix": "ai-testing"}):
            assert _resolve_css_prefix("", "testing_coworker") == "ai-testing"

    def test_project_snapshot_loaded(self):
        """When css_prefix is None and project is given, snapshot.css_prefix is used."""
        with patch("src.mcp_server.config_loader.get_semantic_snapshot",
                   return_value={"css_prefix": "ai-testing"}):
            assert _resolve_css_prefix(None, "testing_coworker") == "ai-testing"

    def test_missing_snapshot_falls_back_to_ant(self):
        """Missing snapshot (empty dict) falls back to 'ant'."""
        with patch("src.mcp_server.config_loader.get_semantic_snapshot",
                   return_value={}):
            assert _resolve_css_prefix(None, "unknown_project") == "ant"

    def test_none_css_prefix_in_snapshot_falls_back_to_ant(self):
        """snapshot.css_prefix=None falls back to 'ant'."""
        with patch("src.mcp_server.config_loader.get_semantic_snapshot",
                   return_value={"css_prefix": None}):
            assert _resolve_css_prefix(None, "testing_coworker") == "ant"

    def test_empty_css_prefix_in_snapshot_falls_back_to_ant(self):
        """snapshot.css_prefix='' (falsy) falls back to 'ant'."""
        with patch("src.mcp_server.config_loader.get_semantic_snapshot",
                   return_value={"css_prefix": ""}):
            assert _resolve_css_prefix(None, "testing_coworker") == "ant"

    def test_both_none_falls_back_to_ant(self):
        """css_prefix=None, project=None -> 'ant' (legacy default)."""
        assert _resolve_css_prefix(None, None) == "ant"

    def test_snapshot_load_exception_falls_back_to_ant(self):
        """If get_semantic_snapshot raises, fall back to 'ant' (non-fatal)."""
        with patch("src.mcp_server.config_loader.get_semantic_snapshot",
                   side_effect=RuntimeError("boom")):
            assert _resolve_css_prefix(None, "testing_coworker") == "ant"


class TestSideEffectDetectorConstruction:
    """Tests for SideEffectDetector.__init__ css_prefix loading."""

    def test_no_arg_construction_defaults_to_ant(self):
        """SideEffectDetector() (no args) must default to 'ant' (legacy, no break)."""
        det = SideEffectDetector()
        assert det._css_prefix == "ant"
        # The instance JS must be the legacy form
        assert ".ant-tabs-tab-active" in det._snapshot_js
        assert ".ant-modal-wrap" in det._snapshot_js

    def test_explicit_css_prefix_construction(self):
        """SideEffectDetector(css_prefix='ai-testing') uses prefix-aware JS."""
        det = SideEffectDetector(css_prefix="ai-testing")
        assert det._css_prefix == "ai-testing"
        assert ".ai-testing-tabs-tab-active" in det._snapshot_js
        assert ".ant-tabs-tab-active" not in det._snapshot_js

    def test_project_construction_loads_snapshot(self):
        """SideEffectDetector(project=...) loads css_prefix from semantic_snapshot."""
        with patch("src.mcp_server.config_loader.get_semantic_snapshot",
                   return_value={"css_prefix": "ai-testing"}):
            det = SideEffectDetector(project="testing_coworker")
        assert det._css_prefix == "ai-testing"
        assert ".ai-testing-modal-wrap" in det._snapshot_js

    def test_project_construction_missing_snapshot_falls_back(self):
        """Missing snapshot for project falls back to 'ant' (legacy)."""
        with patch("src.mcp_server.config_loader.get_semantic_snapshot",
                   return_value={}):
            det = SideEffectDetector(project="unknown")
        assert det._css_prefix == "ant"
        assert ".ant-tabs-tab-active" in det._snapshot_js

    def test_explicit_prefix_overrides_project(self):
        """Explicit css_prefix takes priority over project snapshot."""
        with patch("src.mcp_server.config_loader.get_semantic_snapshot",
                   return_value={"css_prefix": "ai-testing"}):
            det = SideEffectDetector(css_prefix="el", project="testing_coworker")
        assert det._css_prefix == "el"

    def test_snapshot_js_cached_on_instance(self):
        """The snapshot JS is built once at construction and cached."""
        det = SideEffectDetector(css_prefix="ai-testing")
        # _get_js must return the cached tuple for the same prefix
        js1 = det._get_js("ai-testing")
        js2 = det._get_js("ai-testing")
        assert js1 is js2  # same tuple object (cached)

    def test_js_cache_populated_for_new_prefix(self):
        """_get_js builds + caches JS for a prefix not seen at construction."""
        det = SideEffectDetector(css_prefix="ant")
        assert "ai-testing" not in det._js_cache
        js = det._get_js("ai-testing")
        assert "ai-testing" in det._js_cache
        assert ".ai-testing-tabs-tab-active" in js[0]


class TestPerProjectCaching:
    """Tests for _resolve_prefix_for_page — per-project YAML caching."""

    def test_none_page_returns_construction_prefix(self):
        """page=None falls back to the construction css_prefix."""
        det = SideEffectDetector(css_prefix="ant")
        assert det._resolve_prefix_for_page(None) == "ant"

    def test_default_project_returns_construction_prefix(self):
        """detect_project returning 'default' falls back to construction prefix."""
        det = SideEffectDetector(css_prefix="ant")
        # Fake page with an unknown URL -> detect_project returns 'default'
        class FakePage:
            url = "https://unknown.example.com/"
        # detect_project reads page.url; patch to avoid importing config_loader
        with patch("src.mcp_server.config_loader.detect_project", return_value="default"):
            assert det._resolve_prefix_for_page(FakePage()) == "ant"

    def test_known_project_loads_and_caches_prefix(self):
        """First call for a project loads snapshot; second call uses cache."""
        det = SideEffectDetector(css_prefix="ant")
        class FakePage:
            url = "http://localhost:5173/"
        with patch("src.mcp_server.config_loader.detect_project",
                   return_value="testing_coworker") as mock_detect, \
             patch("src.mcp_server.config_loader.get_semantic_snapshot",
                   return_value={"css_prefix": "ai-testing"}) as mock_snap:
            # First call: detect_project + get_semantic_snapshot both invoked
            p1 = det._resolve_prefix_for_page(FakePage())
            assert p1 == "ai-testing"
            assert mock_detect.call_count == 1
            assert mock_snap.call_count == 1
            # Second call: detect_project called again (cheap URL regex),
            # but get_semantic_snapshot must NOT be called again (cached)
            p2 = det._resolve_prefix_for_page(FakePage())
            assert p2 == "ai-testing"
            assert mock_detect.call_count == 2
            assert mock_snap.call_count == 1, "YAML must be read at most once per project"

    def test_multiple_projects_cached_separately(self):
        """Different projects get independent cache entries."""
        det = SideEffectDetector(css_prefix="ant")

        class PageA:
            url = "http://localhost:5173/"  # testing_coworker
        class PageB:
            url = "https://oneforma.com/"  # oneforma

        def fake_detect(page):
            return "testing_coworker" if "localhost:5173" in page.url else "oneforma"

        snap_calls = {"count": 0}
        def fake_snap(project):
            snap_calls["count"] += 1
            return {"css_prefix": "ai-testing"} if project == "testing_coworker" else {"css_prefix": "ant"}

        with patch("src.mcp_server.config_loader.detect_project", side_effect=fake_detect), \
             patch("src.mcp_server.config_loader.get_semantic_snapshot", side_effect=fake_snap):
            assert det._resolve_prefix_for_page(PageA()) == "ai-testing"
            assert det._resolve_prefix_for_page(PageB()) == "ant"
            # Revisit A — must use cache (no new snapshot read)
            assert det._resolve_prefix_for_page(PageA()) == "ai-testing"
            assert snap_calls["count"] == 2  # one per project, not one per call


class TestDiffUnaffectedByPrefix:
    """diff() operates on PageSnapshot fields, NOT DOM selectors — must be
    prefix-independent. This guards against a regression where someone
    accidentally makes diff() re-query the DOM."""

    def test_diff_uses_no_selectors(self):
        """diff() must not build or evaluate DOM selectors.

        diff() operates purely on PageSnapshot dataclass fields. It must
        not call the selector builders, the page-project resolver, or
        contain any hardcoded selector literals. (The docstring may
        mention "css_prefix" as documentation — that's not usage.)
        """
        import inspect
        src = inspect.getsource(SideEffectDetector.diff)
        # Must not call selector builders / prefix resolvers
        assert "_build_snapshot_js" not in src
        assert "_build_error_toast_js" not in src
        assert "_get_js" not in src
        assert "_resolve_prefix_for_page" not in src
        assert "_resolve_css_prefix" not in src
        # Must not contain selector literals
        assert ".ant-" not in src
        assert ".ai-testing-" not in src
        assert "__CSS_PREFIX__" not in src

    def test_dom_delta_computation_unaffected_by_prefix(self):
        """DOM delta is computed from PageSnapshot.dom_hash, not selectors."""
        det = SideEffectDetector(css_prefix="ai-testing")
        before = PageSnapshot(dom_hash=10000)
        after = PageSnapshot(dom_hash=12500)
        eff = det.diff(before, after)
        assert eff.dom_delta == 2500
        assert eff.dom_changed is True  # 2500 >= threshold 500

    def test_modal_appeared_unaffected_by_prefix(self):
        """modal_appeared is computed from PageSnapshot.modal_count."""
        det_ant = SideEffectDetector(css_prefix="ant")
        det_ai = SideEffectDetector(css_prefix="ai-testing")
        before = PageSnapshot(modal_count=0)
        after = PageSnapshot(modal_count=1)
        eff_ant = det_ant.diff(before, after)
        eff_ai = det_ai.diff(before, after)
        assert eff_ant.modal_appeared is True
        assert eff_ai.modal_appeared is True
        assert eff_ant.modal_appeared == eff_ai.modal_appeared

    def test_tab_changed_unaffected_by_prefix(self):
        """tab_changed is computed from PageSnapshot.active_tab."""
        det = SideEffectDetector(css_prefix="ai-testing")
        before = PageSnapshot(active_tab="Tab A")
        after = PageSnapshot(active_tab="Tab B")
        eff = det.diff(before, after)
        assert eff.tab_changed is True
        assert eff.tab_before == "Tab A"
        assert eff.tab_after == "Tab B"

    def test_no_effect_when_nothing_changed(self):
        """Identical before/after snapshots yield no_effect=True."""
        det = SideEffectDetector(css_prefix="ai-testing")
        snap = PageSnapshot(url="http://x/", title="t", dom_hash=100)
        eff = det.diff(snap, snap)
        assert eff.no_effect is True
        assert eff.url_changed is False
        assert eff.dom_changed is False


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
