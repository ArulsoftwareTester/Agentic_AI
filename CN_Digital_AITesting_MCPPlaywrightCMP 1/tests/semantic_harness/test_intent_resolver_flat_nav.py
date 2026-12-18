"""Unit tests for flat-shape menu resolution in intent_resolver.py.

Background (NAVIGATION batch failures):
    DealForce standardized cases emit a FLAT intent_hint shape:
        {"action": "navigate", "target_type": "menu_item",
         "label": "menu", "value": "Historical Data"}
    with label / value at the root and no "target" key, so the nested path
    in resolve_intent_hint never fired — 257 nav steps got 0 resolved_url
    injections (56 NAVIGATION batch failures). The flat branch resolves the
    menu label from root-level value (P-Fix-MenuItemValue canonical form:
    label=<generic anchor like 'menu'>, value=<actual menu item>) → label
    → text, and injects ROOT-level resolved_url / resolved_menu_path
    (the C# orchestrator reads root-level jo["resolved_url"]).

    _resolve_menu_label depends on the project nav config, so these tests
    monkeypatch it on the intent_resolver module for determinism.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Ensure scripts/ is on sys.path (conftest.py adds it, but make this test
# runnable standalone too).
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
_SCRIPTS = _PROJECT_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import semantic_harness._55_semantic_layer.intent_resolver as intent_resolver_module
import semantic_harness._00_config.live_ui_overrides as live_ui_overrides_module
from semantic_harness._55_semantic_layer.intent_resolver import (
    _resolve_menu_label,
    resolve_intent_hint,
)


# Monkeypatched _resolve_menu_label return value for "Historical Data".
_HISTORICAL = {"url": "?view=historical", "menu_path": "Historical Data"}


def _patch_resolver(monkeypatch, result, calls=None):
    """Monkeypatch intent_resolver._resolve_menu_label to return ``result``.

    Records (label, project) calls into ``calls`` when a list is supplied.
    """
    def fake_resolve_menu_label(label, project):
        if calls is not None:
            calls.append((label, project))
        return result

    monkeypatch.setattr(
        intent_resolver_module, "_resolve_menu_label", fake_resolve_menu_label
    )
    return fake_resolve_menu_label


# ── 1. Flat menu_item hint gets root-level resolved fields ─────────────────


class TestFlatMenuItemResolution:
    """Flat menu_item hints get resolved_url / resolved_menu_path at the
    ROOT level (not nested under a target dict)."""

    def test_flat_menu_item_injects_root_level_resolved_fields(self, monkeypatch):
        """The canonical DealForce flat shape resolves via root-level
        ``value`` (NOT the generic label anchor 'menu')."""
        intent = {
            "action": "navigate",
            "target_type": "menu_item",
            "label": "menu",
            "value": "Historical Data",
        }
        calls = []
        _patch_resolver(monkeypatch, dict(_HISTORICAL), calls)

        result = resolve_intent_hint(intent, "dealforce")

        # Same dict mutated in place (run_pipeline.py relies on this).
        assert result is intent
        assert result["resolved_url"] == "?view=historical"
        assert result["resolved_menu_path"] == "Historical Data"
        # value wins over the generic label anchor "menu"
        assert calls == [("Historical Data", "dealforce")]

    def test_flat_menu_item_no_preconditions_wiring(self, monkeypatch):
        """The flat branch must NOT inject navigation_preconditions (kept
        minimal — _resolve_navigation_preconditions needs a target dict)."""
        intent = {
            "action": "navigate",
            "target_type": "menu_item",
            "value": "Historical Data",
        }
        _patch_resolver(monkeypatch, dict(_HISTORICAL))
        # Even with a matching ontology, the flat branch skips preconditions.
        ontology = {
            "navigation": [
                {
                    "action": "navigate menu Historical Data",
                    "target_url": "?view=historical",
                    "preconditions": [{"type": "project_context_ready"}],
                }
            ]
        }
        result = resolve_intent_hint(intent, "dealforce", ontology=ontology)
        assert result["resolved_url"] == "?view=historical"
        assert "navigation_preconditions" not in result


# ── 2. Flat non-menu hints stay unchanged ──────────────────────────────────


class TestFlatNonMenuHintUnchanged:
    """Flat hints whose target_type is not menu-like must not gain resolved
    fields, even when _resolve_menu_label would resolve something."""

    def test_flat_input_hint_unchanged(self, monkeypatch):
        intent = {
            "action": "fill",
            "target_type": "input",
            "label": "Name",
            "value": "John Doe",
        }
        calls = []
        _patch_resolver(monkeypatch, dict(_HISTORICAL), calls)

        result = resolve_intent_hint(intent, "dealforce")

        assert result == {
            "action": "fill",
            "target_type": "input",
            "label": "Name",
            "value": "John Doe",
        }
        assert "resolved_url" not in result
        assert "resolved_menu_path" not in result
        assert calls == []  # never even consulted

    def test_flat_hint_without_target_type_unchanged(self, monkeypatch):
        """No target_type / type at all → nothing to resolve."""
        intent = {"action": "navigate", "label": "Historical Data"}
        _patch_resolver(monkeypatch, dict(_HISTORICAL))
        result = resolve_intent_hint(intent, "dealforce")
        assert "resolved_url" not in result
        assert "resolved_menu_path" not in result


# ── 3. Flat menu_item with unknown value stays unchanged ───────────────────


class TestFlatUnknownMenuValue:
    """When _resolve_menu_label returns None (unknown menu), the flat hint
    is returned unchanged — the template falls back to label-driven nav."""

    def test_flat_menu_item_unknown_value_unchanged(self, monkeypatch):
        intent = {
            "action": "navigate",
            "target_type": "menu_item",
            "label": "menu",
            "value": "Totally Unknown Menu",
        }
        _patch_resolver(monkeypatch, None)

        result = resolve_intent_hint(intent, "dealforce")

        assert result == {
            "action": "navigate",
            "target_type": "menu_item",
            "label": "menu",
            "value": "Totally Unknown Menu",
        }
        assert "resolved_url" not in result
        assert "resolved_menu_path" not in result

    def test_flat_menu_item_empty_label_and_value_unchanged(self, monkeypatch):
        """No usable label anywhere (value/label/text all empty) → unchanged."""
        intent = {
            "action": "navigate",
            "target_type": "menu_item",
            "label": "",
            "value": "",
        }
        calls = []
        _patch_resolver(monkeypatch, dict(_HISTORICAL), calls)
        result = resolve_intent_hint(intent, "dealforce")
        assert "resolved_url" not in result
        assert "resolved_menu_path" not in result
        assert calls == []


# ── 4. Idempotency: already-resolved flat hints are left alone ─────────────


class TestFlatIdempotency:
    """Flat menu_item hints that already carry resolved_url AND
    resolved_menu_path must not be re-resolved (caller-supplied values win)."""

    def test_already_resolved_skips_resolver(self, monkeypatch):
        intent = {
            "action": "navigate",
            "target_type": "menu_item",
            "label": "menu",
            "value": "Historical Data",
            "resolved_url": "?view=custom",
            "resolved_menu_path": "Custom Path",
        }

        def explode(label, project):
            raise AssertionError(
                "_resolve_menu_label must not be called when both "
                "resolved fields are already set"
            )

        monkeypatch.setattr(intent_resolver_module, "_resolve_menu_label", explode)

        result = resolve_intent_hint(intent, "dealforce")

        assert result["resolved_url"] == "?view=custom"
        assert result["resolved_menu_path"] == "Custom Path"

    def test_partial_resolution_fills_missing_field_only(self, monkeypatch):
        """Only resolved_menu_path set → resolved_url injected, existing
        menu_path preserved (mirrors nested-path contract)."""
        intent = {
            "action": "navigate",
            "target_type": "menu_item",
            "value": "Historical Data",
            "resolved_menu_path": "Caller Path",
        }
        _patch_resolver(monkeypatch, dict(_HISTORICAL))

        result = resolve_intent_hint(intent, "dealforce")

        assert result["resolved_url"] == "?view=historical"
        assert result["resolved_menu_path"] == "Caller Path"


# ── 5. value missing → label fallback ──────────────────────────────────────


class TestFlatLabelFallback:
    """When value is absent (or empty), the flat branch falls back to the
    root-level label (then text), mirroring the nested path's
    semantic_locator.label → target.label → target.text precedence."""

    @pytest.mark.parametrize(
        "value_field",
        [{"value": None}, {"value": ""}, {}],
        ids=["value-none", "value-empty", "value-missing"],
    )
    def test_label_fallback_when_value_unusable(self, monkeypatch, value_field):
        intent = {
            "action": "navigate",
            "target_type": "menu_item",
            "label": "Historical Data",
        }
        intent.update(value_field)
        calls = []
        _patch_resolver(monkeypatch, dict(_HISTORICAL), calls)

        result = resolve_intent_hint(intent, "dealforce")

        assert result["resolved_url"] == "?view=historical"
        assert result["resolved_menu_path"] == "Historical Data"
        assert [c[0] for c in calls] == ["Historical Data"]

    def test_text_fallback_when_value_and_label_missing(self, monkeypatch):
        """value and label absent → root-level text is used."""
        intent = {
            "action": "navigate",
            "target_type": "menu_item",
            "text": "Historical Data",
        }
        calls = []
        _patch_resolver(monkeypatch, dict(_HISTORICAL), calls)

        result = resolve_intent_hint(intent, "dealforce")

        assert result["resolved_url"] == "?view=historical"
        assert result["resolved_menu_path"] == "Historical Data"
        assert [c[0] for c in calls] == ["Historical Data"]


# ── 6b. Project-aware _resolve_menu_label (P-Fix-CanaryUrl / NJ-2) ─────────


class TestProjectAwareMenuLabelResolution:
    """_resolve_menu_label resolves labels via the project's
    live_ui_overrides (nav_menu + route_url) FIRST, then falls back to the
    static nav_menu_config (testing_coworker platform).

    Root cause it covers (canary batch daca21fe, 4/4 Step1 "Tab/menu not
    found"): the MCP process never calls configure_for_project, so
    nav_menu_config kept platform defaults and dealforce guard-page labels
    were unresolvable → resolved_url never injected.
    """

    @pytest.mark.parametrize(
        "label, expected_url",
        [
            ("👤 Users", "?view=users"),
            ("🛡️ Roles & Permissions", "?view=roles"),
            ("👥 Teams", "?view=teams"),
            ("⚙️Configuration", "?view=dictionary"),
        ],
        ids=["users", "roles", "teams", "dictionary"],
    )
    def test_dealforce_guard_labels_resolve_via_overrides(self, label, expected_url):
        result = _resolve_menu_label(label, "dealforce")
        assert result == {"url": expected_url, "menu_path": label}

    def test_platform_label_still_resolves_via_static_config(self):
        """testing_coworker has no overrides file → static config fallback."""
        result = _resolve_menu_label("Test Suite", "testing_coworker")
        assert result == {"url": "/suite", "menu_path": "Test Suite"}

    def test_project_overrides_win_over_static_config(self, monkeypatch):
        """When the project overrides file defines the label, its route_url
        wins even if the static config also knows the page."""
        monkeypatch.setattr(
            live_ui_overrides_module,
            "load_overrides",
            lambda project: {
                "nav_menu": {"Site": "Test Suite"},
                "route_url": {"Site": "?view=custom-suite"},
            },
        )
        result = _resolve_menu_label("Test Suite", "dealforce")
        assert result == {"url": "?view=custom-suite", "menu_path": "Test Suite"}

    def test_unknown_label_returns_none(self):
        """Neither overrides nor static config know the label → None."""
        assert _resolve_menu_label("Totally Unknown Menu", "dealforce") is None

    def test_overrides_menu_entry_without_route_url_falls_through(self, monkeypatch):
        """nav_menu knows the page but route_url lacks it → fall through to
        the static config instead of failing hard."""
        monkeypatch.setattr(
            live_ui_overrides_module,
            "load_overrides",
            lambda project: {
                "nav_menu": {"HistoricalPage": "📊 Intelligence Hub"},
                "route_url": {},
            },
        )
        # dealforce has no static entry for this label → None (harmless).
        assert _resolve_menu_label("📊 Intelligence Hub", "dealforce") is None

    def test_project_without_overrides_uses_static_config(self):
        """A platform project with no overrides file keeps working."""
        result = _resolve_menu_label("Home", "testing_coworker")
        assert result == {"url": "/home", "menu_path": "Home"}


# ── 6. Nested-shape regression (existing behavior preserved) ───────────────


class TestNestedShapeRegression:
    """Hints with a nested target dict must keep resolving INTO the target
    (root stays clean) — the pre-existing nested path is unchanged."""

    def test_nested_target_still_gains_resolved_fields(self, monkeypatch):
        intent = {
            "action": "click",
            "target": {"type": "menu_item", "label": "Test Suite"},
        }
        calls = []
        _patch_resolver(
            monkeypatch, {"url": "/suite", "menu_path": "Test Suite"}, calls
        )

        result = resolve_intent_hint(intent, "testing_coworker")

        assert result["target"]["resolved_url"] == "/suite"
        assert result["target"]["resolved_menu_path"] == "Test Suite"
        assert calls == [("Test Suite", "testing_coworker")]
        # Root must NOT gain resolved fields for the nested shape.
        assert "resolved_url" not in result
        assert "resolved_menu_path" not in result

    def test_nested_non_dict_target_with_flat_fields_resolves_flat(
        self, monkeypatch
    ):
        """'target' present but not a dict (e.g. a stray string) + flat
        menu_item fields → flat branch still applies."""
        intent = {
            "action": "navigate",
            "target": "menu",
            "target_type": "menu_item",
            "label": "menu",
            "value": "Historical Data",
        }
        _patch_resolver(monkeypatch, dict(_HISTORICAL))

        result = resolve_intent_hint(intent, "dealforce")

        assert result["resolved_url"] == "?view=historical"
        assert result["resolved_menu_path"] == "Historical Data"


# ── 7. P-NavAliasNormalize: alias normalization (B-family, 2026-09-25) ──────


class TestNavMenuAliasNormalization:
    """_resolve_menu_label falls back to the project's ``nav_menu_aliases``
    when the exact match over live nav_menu values misses.

    Covers the two B-family failure signatures (batch 8b1c117c, ~45 cases):
      1. DRIFTED menu name — the live sidebar renamed 'Document Translation'
         to 'Text Content Localization' (URL /tms/document unchanged), so
         batch cases carrying the stale name failed "Menu item not found".
      2. SEMANTIC page descriptions — 'project list page' / '主导航页面' that
         no live menu/link/text contains (branch-2 signature "Navigation
         target '...' not found as menu/link/text").

    Uses the REAL flow_tms.json overrides data (no monkeypatch) so the data
    file itself is under test. Contract: the alias value must exist as a
    live nav_menu label — an alias never invents a navigation target; on a
    hit, menu_path carries the LIVE label so the executor's menu walk clicks
    something that actually exists.
    """

    def test_drifted_menu_name_resolves_to_live_label(self):
        result = _resolve_menu_label("Document Translation", "flow_tms")
        assert result == {
            "url": "/document",
            "menu_path": "Text Content Localization",
        }

    @pytest.mark.parametrize(
        "alias",
        [
            "project list page",
            "the project list page",
            "video translation projects",
            "video translation project",
        ],
        ids=["proj-list", "the-proj-list", "video-projs", "video-proj"],
    )
    def test_semantic_description_resolves_to_live_label(self, alias):
        result = _resolve_menu_label(alias, "flow_tms")
        assert result == {"url": "/projects", "menu_path": "Video Translation"}

    @pytest.mark.parametrize(
        "alias",
        ["main page of the system", "the main page of the system", "主导航页面"],
        ids=["main-page", "the-main-page", "cn-nav-page"],
    )
    def test_dashboard_semantic_descriptions_resolve(self, alias):
        result = _resolve_menu_label(alias, "flow_tms")
        assert result == {"url": "/dashboard", "menu_path": "Dashboard"}

    def test_lookup_normalizes_case_and_whitespace(self):
        result = _resolve_menu_label("  DOCUMENT TRANSLATION  ", "flow_tms")
        assert result == {
            "url": "/document",
            "menu_path": "Text Content Localization",
        }

    def test_exact_live_label_still_wins(self):
        """'Video Translation' IS a live label → exact match, menu_path
        equals the label itself (no alias round-trip)."""
        result = _resolve_menu_label("Video Translation", "flow_tms")
        assert result == {"url": "/projects", "menu_path": "Video Translation"}

    def test_unmapped_label_returns_none(self):
        """'log in' deliberately has no alias (1 long-tail case) — the
        resolver must not invent a target for it."""
        assert _resolve_menu_label("log in", "flow_tms") is None

    def test_alias_to_nonexistent_live_label_is_ignored(self, monkeypatch):
        """Defensive: an alias value that is NOT a live nav_menu label is
        dropped (never invent a navigation target)."""
        monkeypatch.setattr(
            live_ui_overrides_module,
            "load_overrides",
            lambda project: {
                "nav_menu": {"Video Translation": "Video Translation"},
                "route_url": {"Video Translation": "/projects"},
                "nav_menu_aliases": {"document translation": "Ghost Menu"},
            },
        )
        assert _resolve_menu_label("Document Translation", "flow_tms") is None

    def test_flat_shape_end_to_end(self):
        """Flat hint with a drifted value gains ROOT-level resolved fields
        carrying the LIVE label (the C# orchestrator reads root-level)."""
        intent = {
            "action": "navigate",
            "target_type": "menu_item",
            "label": "menu",
            "value": "Video Translation Projects",
        }
        result = resolve_intent_hint(intent, "flow_tms")
        assert result["resolved_url"] == "/projects"
        assert result["resolved_menu_path"] == "Video Translation"

    def test_nested_shape_end_to_end(self):
        """Nested hint with a drifted semantic label gains target-level
        resolved fields carrying the LIVE label."""
        intent = {
            "action": "navigate",
            "target": {
                "type": "menu",
                "semantic_locator": {"label": "Document Translation"},
            },
        }
        result = resolve_intent_hint(intent, "flow_tms")
        assert result["target"]["resolved_url"] == "/document"
        assert result["target"]["resolved_menu_path"] == (
            "Text Content Localization"
        )
        # Root must NOT gain resolved fields for the nested shape.
        assert "resolved_url" not in result
        assert "resolved_menu_path" not in result


class TestGetNavMenuAliasesAccessor:
    """live_ui_overrides.get_nav_menu_aliases data access."""

    def test_flow_tms_aliases_load_normalized(self):
        from semantic_harness._00_config.live_ui_overrides import (
            get_nav_menu_aliases,
        )

        aliases = get_nav_menu_aliases("flow_tms")
        assert aliases["document translation"] == "Text Content Localization"
        assert aliases["主导航页面"] == "Dashboard"
        # Keys are normalized (strip + lower) by contract.
        assert all(k == k.strip().lower() for k in aliases)

    def test_project_without_section_returns_empty(self):
        from semantic_harness._00_config.live_ui_overrides import (
            get_nav_menu_aliases,
        )

        assert get_nav_menu_aliases("testing_coworker") == {}


# ── 5. P-Fix-NavSemanticTypes (R18): flat link/page hints resolve ───────────


class TestFlatSemanticPageTypes:
    """P-Fix-NavSemanticTypes (R18, 2026-09-27): _MENU_TARGET_TYPES now
    includes "link" / "page" so semantic page references resolve.

    Evidence (batch 8b1c117c, 10 navigation failures "Navigation target
    '...' not found as menu/link/text"): standardized cases emit
    'Open the main page of the system.' as
    {"target_type": "page", "label": "main page of the system"} — with only
    menu/menu_item the alias table was never consulted even though
    flow_tms.json nav_menu_aliases already mapped those labels.
    """

    def test_flat_page_hint_resolves(self):
        """target_type=page with an alias-mapped label gains root resolved
        fields (batch case 951075705448308736 step1)."""
        intent = {
            "action": "navigate",
            "target_type": "page",
            "label": "main page of the system",
        }
        result = resolve_intent_hint(intent, "flow_tms")
        assert result["resolved_url"] == "/dashboard"
        assert result["resolved_menu_path"] == "Dashboard"

    def test_flat_link_hint_with_generic_label_resolves_via_value(self):
        """target_type=link, label=<generic anchor 'page'>, value=<semantic
        page description> resolves via value (batch case 964824684652666881
        step1 'Open the project list page.')."""
        intent = {
            "action": "navigate",
            "target_type": "link",
            "label": "page",
            "value": "project list page",
        }
        result = resolve_intent_hint(intent, "flow_tms")
        assert result["resolved_url"] == "/projects"
        assert result["resolved_menu_path"] == "Video Translation"

    def test_nested_page_target_resolves(self):
        """Nested shape with target.type=page also resolves now."""
        intent = {
            "action": "navigate",
            "target": {
                "type": "page",
                "semantic_locator": {"label": "the main page of the system"},
            },
        }
        result = resolve_intent_hint(intent, "flow_tms")
        assert result["target"]["resolved_url"] == "/dashboard"
        assert result["target"]["resolved_menu_path"] == "Dashboard"

    def test_flat_page_hint_unmapped_label_unchanged(self, monkeypatch):
        """A page hint whose label has no alias/menu mapping stays unchanged
        (template falls back to label-driven nav as before)."""
        intent = {
            "action": "navigate",
            "target_type": "page",
            "label": "project details page",
        }
        calls = []
        _patch_resolver(monkeypatch, None, calls)
        result = resolve_intent_hint(intent, "flow_tms")
        assert "resolved_url" not in result
        assert "resolved_menu_path" not in result
        assert calls == [("project details page", "flow_tms")]

    def test_flat_non_nav_types_still_unchanged(self):
        """Non-menu-like types (input/text/button) must not gain resolved
        fields — the widening only added link/page."""
        for tt in ("input", "text", "button"):
            intent = {
                "action": "fill" if tt == "input" else "click",
                "target_type": tt,
                "label": "main page of the system",
            }
            result = resolve_intent_hint(intent, "flow_tms")
            assert "resolved_url" not in result, tt
            assert "resolved_menu_path" not in result, tt
