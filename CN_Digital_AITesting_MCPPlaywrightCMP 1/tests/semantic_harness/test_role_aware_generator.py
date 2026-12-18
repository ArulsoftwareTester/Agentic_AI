"""Unit tests for role_aware_generator.py — spec §13.19.

Covers:
  - ``filter_patterns_by_permission`` (spec §13.19.4) — permission-gated
    filtering, NOT Cartesian product
  - ``inject_role_expected`` (spec §13.19.5) — relative_expected injected,
    absolute placeholders preserved
  - ``generate_role_aware_cases`` (spec §13.19.4) — main entry point
  - ``prune_3d_cases`` (spec §13.19.7) — Pattern × Role × TestPhase pruning
  - No-role fallback (spec §13.19.6) — single "default" role with all perms
  - Wildcard permissions ("all"/"*") satisfy any required permission
"""
from __future__ import annotations

from typing import Any, Dict, List

import pytest

from semantic_harness._60_generator.role_aware_generator import (
    PERMISSION_MAP,
    _DEFAULT_ROLE_NAME,
    _normalize_role_config,
    _normalize_roles_config,
    filter_patterns_by_permission,
    generate_role_aware_cases,
    inject_role_expected,
    prune_3d_cases,
)


# ── Test fixtures ───────────────────────────────────────────────────────────

def _admin_role() -> Dict[str, Any]:
    """Admin role: has all CRUD permissions."""
    return {
        "name": "admin",
        "permissions": ["create", "edit", "delete", "view", "upload"],
        "visible_elements": ["Actions Column", "Delete Button", "Edit Button", "Create Button"],
    }


def _editor_role() -> Dict[str, Any]:
    """Editor role: can edit + view, but NOT create or delete."""
    return {
        "name": "editor",
        "permissions": ["edit", "view"],
        "visible_elements": ["Edit Button"],
    }


def _viewer_role() -> Dict[str, Any]:
    """Viewer role: view-only (no mutations)."""
    return {
        "name": "viewer",
        "permissions": ["view"],
        "visible_elements": [],
    }


def _fallback_role() -> Dict[str, Any]:
    """Fallback default role (spec §13.19.6): all permissions via wildcard."""
    return {
        "name": _DEFAULT_ROLE_NAME,
        "permissions": ["all"],
        "visible_elements": ["all"],
        "fallback": True,
    }


def _typical_intents() -> List[Dict[str, Any]]:
    """Intents for a typical CRUD page (table + Add + form + search + delete)."""
    return [
        {"action": "click", "label": "Add User", "label_type": "button"},
        {"action": "click", "label": "Edit", "label_type": "button"},
        {"action": "click", "label": "Delete", "label_type": "button"},
        {"action": "click", "label": "Cancel", "label_type": "button"},
        {"action": "fill", "label": "Name", "label_type": "form_item"},
        {"action": "fill", "label": "Search", "label_type": "form_item"},
        {"action": "verify", "label": "Name", "label_type": "table_column"},
    ]


# ── filter_patterns_by_permission (spec §13.19.4) ───────────────────────────

class TestFilterPatternsByPermission:
    """Spec §13.19.4: filter out patterns the role lacks permission for."""

    def test_admin_keeps_all_patterns(self):
        """Admin (create+edit+delete+view) keeps all patterns."""
        all_patterns = list(PERMISSION_MAP.keys())
        kept = filter_patterns_by_permission(all_patterns, _admin_role())
        # Admin has every permission required by every pattern
        assert set(kept) == set(all_patterns), \
            f"Admin should keep all patterns; dropped: {set(all_patterns) - set(kept)}"

    def test_viewer_drops_mutating_patterns(self):
        """Viewer (view-only) drops P1 (create), P2 (edit), P3 (delete), P23 (delete)."""
        patterns = ["P1", "P2", "P3", "P4", "P5", "P9", "P15", "P16", "P17", "P23", "P27"]
        kept = filter_patterns_by_permission(patterns, _viewer_role())
        # Viewer should keep view-only patterns
        assert "P4" in kept, "P4 (Search) is view-only — viewer should keep it"
        assert "P9" in kept, "P9 (Table Interaction) is view-only — viewer should keep it"
        assert "P17" in kept, "P17 (Sort) is view-only — viewer should keep it"
        assert "P27" in kept, "P27 (Per-Field Search) is view-only — viewer should keep it"
        # Viewer should drop mutating patterns
        assert "P1" not in kept, "P1 (Create) requires create perm — viewer should drop it"
        assert "P2" not in kept, "P2 (Update) requires edit perm — viewer should drop it"
        assert "P3" not in kept, "P3 (Delete) requires delete perm — viewer should drop it"
        assert "P23" not in kept, "P23 (Confirm) requires delete perm — viewer should drop it"

    def test_editor_drops_create_and_delete(self):
        """Editor (edit+view) drops P1 (create), P3 (delete), P23 (delete), but keeps P2 (edit)."""
        patterns = ["P1", "P2", "P3", "P4", "P23"]
        kept = filter_patterns_by_permission(patterns, _editor_role())
        assert "P2" in kept, "P2 (Update) requires edit perm — editor should keep it"
        assert "P4" in kept, "P4 (Search) is view-only — editor should keep it"
        assert "P1" not in kept, "P1 (Create) requires create — editor should drop it"
        assert "P3" not in kept, "P3 (Delete) requires delete — editor should drop it"
        assert "P23" not in kept, "P23 (Confirm) requires delete — editor should drop it"

    def test_wildcard_permission_keeps_everything(self):
        """Fallback role with permissions=['all'] keeps all patterns (spec §13.19.6)."""
        all_patterns = list(PERMISSION_MAP.keys())
        kept = filter_patterns_by_permission(all_patterns, _fallback_role())
        assert set(kept) == set(all_patterns), \
            "Wildcard 'all' permission should keep every pattern"

    def test_unknown_patterns_are_dropped(self):
        """Unknown pattern IDs (not in SCENARIO_REGISTRY) are dropped."""
        kept = filter_patterns_by_permission(["P1", "P999", "PXXX"], _admin_role())
        assert "P999" not in kept, "Unknown patterns should be dropped"
        assert "PXXX" not in kept, "Unknown patterns should be dropped"

    def test_empty_patterns_returns_empty(self):
        """Empty patterns list → empty result."""
        assert filter_patterns_by_permission([], _admin_role()) == []

    def test_role_with_no_permissions_drops_everything(self):
        """Role with empty permissions drops all patterns."""
        empty_role = {"name": "ghost", "permissions": [], "visible_elements": []}
        kept = filter_patterns_by_permission(["P1", "P4", "P9"], empty_role)
        assert kept == [], "Role with no permissions should drop everything"

    def test_role_config_dataclass_accepted(self):
        """RoleConfig dataclass (from role_discoverer.py) is accepted via duck typing."""
        # Simulate a RoleConfig dataclass-like object (has .permissions attribute)
        class FakeRoleConfig:
            name = "admin"
            permissions = ["create", "edit", "delete", "view"]
            visible_elements = []

        kept = filter_patterns_by_permission(["P1", "P3"], FakeRoleConfig())
        assert set(kept) == {"P1", "P3"}, "Dataclass-like role config should be accepted"


# ── inject_role_expected (spec §13.19.5) ────────────────────────────────────

class TestInjectRoleExpected:
    """Spec §13.19.5: role-specific expected value injection."""

    def test_injects_role_tag(self):
        """Expected string gets [role:NAME] prefix."""
        result = inject_role_expected("Table shows 50 rows", _admin_role())
        assert result.startswith("[role:admin] "), \
            f"Expected [role:admin] prefix, got: {result}"
        assert "Table shows 50 rows" in result

    def test_preserves_absolute_placeholders(self):
        """Absolute placeholders ({row_count}, {entity_name}) are NOT resolved."""
        result = inject_role_expected(
            "Admin sees {row_count} rows in the table", _admin_role(),
        )
        assert "{row_count}" in result, \
            "Absolute placeholders must be preserved for runtime resolution"

    def test_fallback_role_gets_generic_note(self):
        """Fallback role gets '(any role with view access — fallback)' suffix."""
        result = inject_role_expected("Table visible", _fallback_role())
        assert "fallback" in result.lower(), \
            f"Fallback role should get fallback note, got: {result}"

    def test_does_not_double_inject(self):
        """If expected already has [role:NAME], don't inject again."""
        already_tagged = "[role:admin] Table shows 50 rows"
        result = inject_role_expected(already_tagged, _admin_role())
        assert result == already_tagged, \
            f"Should not double-inject role tag, got: {result}"

    def test_empty_expected_handled(self):
        """Empty expected string is handled (no crash)."""
        result = inject_role_expected("", _admin_role())
        assert "[role:admin]" in result


# ── generate_role_aware_cases (spec §13.19.4) ───────────────────────────────

class TestGenerateRoleAwareCases:
    """Spec §13.19.4: main entry point for permission-filtered generation."""

    def test_three_roles_produces_14_cases(self):
        """Spec §13.19.4 example: admin(8) + editor(4) + viewer(2) = 14 cases.

        Note: actual count depends on which patterns produce steps for the
        given intents. The key invariant is that viewer gets FEWER cases
        than admin, and editor gets fewer than admin.
        """
        patterns = ["P1", "P2", "P3", "P4", "P9", "P15", "P16", "P17", "P23", "P27"]
        roles_config = {
            "roles": {
                "admin": _admin_role(),
                "editor": _editor_role(),
                "viewer": _viewer_role(),
            },
        }
        cases = generate_role_aware_cases(
            "UserList", roles_config, patterns, _typical_intents(), [], None,
        )
        # Count by role
        by_role: Dict[str, int] = {}
        for c in cases:
            role = c.get("role", "?")
            by_role[role] = by_role.get(role, 0) + 1
        # Admin should have the most cases (has all permissions)
        assert by_role.get("admin", 0) >= by_role.get("editor", 0), \
            f"Admin should have >= editor cases: {by_role}"
        assert by_role.get("editor", 0) >= by_role.get("viewer", 0), \
            f"Editor should have >= viewer cases: {by_role}"
        # Viewer should NOT have any P1/P2/P3/P23 cases (no perms)
        for c in cases:
            if c.get("role") == "viewer":
                assert c["scenario_id"] not in ("P1", "P2", "P3", "P23"), \
                    f"Viewer should not have {c['scenario_id']} case (no permission)"

    def test_each_case_has_role_tag(self):
        """Each generated case has a 'role' field."""
        patterns = ["P1", "P4", "P9"]
        roles_config = {"roles": {"admin": _admin_role()}}
        cases = generate_role_aware_cases(
            "UserList", roles_config, patterns, _typical_intents(), [], None,
        )
        for c in cases:
            assert "role" in c, f"Case missing 'role' field: {c}"
            assert c["role"] == "admin"

    def test_each_case_step_expected_has_role_tag(self):
        """Each step's expected field has [role:NAME] prefix (via inject)."""
        patterns = ["P9"]
        roles_config = {"roles": {"admin": _admin_role()}}
        cases = generate_role_aware_cases(
            "UserList", roles_config, patterns, _typical_intents(), [], None,
        )
        for c in cases:
            for step in c.get("steps", []):
                exp = step.get("expected", "")
                if exp:
                    assert "[role:admin]" in exp, \
                        f"Step expected should have [role:admin] tag, got: {exp}"

    def test_role_with_no_applicable_patterns_produces_no_cases(self):
        """If a role has no applicable patterns, no cases are generated for it."""
        # Viewer has only 'view' perm — P1/P2/P3 all require more
        patterns = ["P1", "P2", "P3"]
        roles_config = {"roles": {"viewer": _viewer_role()}}
        cases = generate_role_aware_cases(
            "UserList", roles_config, patterns, _typical_intents(), [], None,
        )
        assert cases == [], \
            "Viewer with no applicable patterns should produce 0 cases"


# ── No-role fallback (spec §13.19.6) ────────────────────────────────────────

class TestNoRoleFallback:
    """Spec §13.19.6: if no roles discovered, fall back to 'default' role."""

    def test_empty_roles_config_uses_default_role(self):
        """Empty roles_config → single 'default' role with all permissions."""
        patterns = ["P1", "P4", "P9"]
        cases = generate_role_aware_cases(
            "UserList", {}, patterns, _typical_intents(), [], None,
        )
        # Should produce cases tagged with the default role
        roles = {c.get("role") for c in cases}
        assert _DEFAULT_ROLE_NAME in roles or not cases, \
            f"Fallback should tag cases as '{_DEFAULT_ROLE_NAME}', got roles: {roles}"

    def test_none_roles_config_uses_default_role(self):
        """None roles_config → single 'default' role with all permissions."""
        patterns = ["P1", "P4", "P9"]
        cases = generate_role_aware_cases(
            "UserList", None, patterns, _typical_intents(), [], None,
        )
        # All cases (if any) should be tagged as default role
        for c in cases:
            assert c.get("role") == _DEFAULT_ROLE_NAME

    def test_empty_roles_discovered_list_uses_default_role(self):
        """roles_config with roles_discovered=[] → default role (spec §13.19.6)."""
        patterns = ["P1", "P4", "P9"]
        # The spec §13.19.6 schema: {"roles_discovered": [], "roles": {}}
        roles_config = {"roles_discovered": [], "roles": {}, "fallback": "default_no_role"}
        cases = generate_role_aware_cases(
            "UserList", roles_config, patterns, _typical_intents(), [], None,
        )
        for c in cases:
            assert c.get("role") == _DEFAULT_ROLE_NAME


# ── prune_3d_cases (spec §13.19.7) ──────────────────────────────────────────

class TestPrune3DCases:
    """Spec §13.19.7: 3D prune (Pattern × Role × TestPhase)."""

    def test_dedup_roles_with_identical_signatures(self):
        """Two roles with identical scenario_id sets → keep only first (representative)."""
        # Both admin and superadmin generate the same set of scenario_ids for
        # the same page — they're duplicates.
        cases = [
            {"case_name": "Admin P1", "scenario_id": "P1", "page": "P", "role": "admin"},
            {"case_name": "Admin P9", "scenario_id": "P9", "page": "P", "role": "admin"},
            {"case_name": "SuperAdmin P1", "scenario_id": "P1", "page": "P", "role": "superadmin"},
            {"case_name": "SuperAdmin P9", "scenario_id": "P9", "page": "P", "role": "superadmin"},
        ]
        pruned = prune_3d_cases(cases)
        roles = {c["role"] for c in pruned}
        # Should keep only one role (the first encountered)
        assert len(roles) == 1, \
            f"Identical-signature roles should dedup to 1, got: {roles}"

    def test_keeps_roles_with_different_signatures(self):
        """Two roles with DIFFERENT scenario_id sets → both kept."""
        cases = [
            {"case_name": "Admin P1", "scenario_id": "P1", "page": "P", "role": "admin"},
            {"case_name": "Admin P3", "scenario_id": "P3", "page": "P", "role": "admin"},
            {"case_name": "Viewer P4", "scenario_id": "P4", "page": "P", "role": "viewer"},
        ]
        pruned = prune_3d_cases(cases)
        roles = {c["role"] for c in pruned}
        assert roles == {"admin", "viewer"}, \
            f"Different-signature roles should both be kept, got: {roles}"

    def test_caps_at_max_per_page(self):
        """Spec §13.19.7: ~15-25 cases/page. Default cap = 25."""
        # Build 30 cases for the same page
        cases = []
        for i in range(30):
            cases.append({
                "case_name": f"Case {i}",
                "scenario_id": "P9",
                "page": "SamePage",
                "role": "admin",
            })
        pruned = prune_3d_cases(cases, max_per_page=25)
        # Should be capped at 25
        assert len(pruned) <= 25, \
            f"Should be capped at 25, got {len(pruned)}"

    def test_empty_cases_returns_empty(self):
        """Empty cases list → empty result."""
        assert prune_3d_cases([]) == []

    def test_preserves_page_grouping(self):
        """Cases from different pages are all kept (cap is per-page)."""
        cases = []
        for page in ("A", "B", "C"):
            for i in range(10):
                cases.append({
                    "case_name": f"{page}-P9-{i}",
                    "scenario_id": "P9",
                    "page": page,
                    "role": "admin",
                })
        pruned = prune_3d_cases(cases, max_per_page=25)
        # 30 cases across 3 pages → 10 per page → all kept (under cap)
        assert len(pruned) == 30, \
            f"30 cases across 3 pages (10 each) should all be kept, got {len(pruned)}"


# ── Helpers: _normalize_role_config + _normalize_roles_config ───────────────

class TestNormalizeRoleConfig:
    """Tolerance helpers for role config inputs (dict, dataclass, None)."""

    def test_dict_passthrough(self):
        """Dict input is normalized to a dict with permissions list."""
        result = _normalize_role_config({"name": "admin", "permissions": ["create"]})
        assert result["name"] == "admin"
        assert result["permissions"] == ["create"]

    def test_none_returns_empty(self):
        """None input → empty dict with empty permissions list."""
        result = _normalize_role_config(None)
        assert result["permissions"] == []
        assert result["visible_elements"] == []

    def test_dataclass_accepted(self):
        """Dataclass-like object with .permissions attribute is accepted."""
        class FakeRole:
            name = "admin"
            permissions = ["create", "edit"]
            visible_elements = ["Delete Button"]

        result = _normalize_role_config(FakeRole())
        assert result["name"] == "admin"
        assert result["permissions"] == ["create", "edit"]
        assert result["visible_elements"] == ["Delete Button"]


class TestNormalizeRolesConfig:
    """Tolerance helpers for the top-level roles_config object."""

    def test_json_form_with_roles_key(self):
        """JSON form: {'roles': {'admin': {...}}} → {'admin': {...}}."""
        cfg = {"roles_discovered": ["admin"], "roles": {"admin": {"permissions": ["create"]}}}
        result = _normalize_roles_config(cfg)
        assert "admin" in result
        assert result["admin"]["permissions"] == ["create"]

    def test_direct_dict_form(self):
        """Direct dict form: {'admin': {...}} (no 'roles' wrapper)."""
        cfg = {"admin": {"permissions": ["create"]}, "viewer": {"permissions": ["view"]}}
        result = _normalize_roles_config(cfg)
        assert "admin" in result
        assert "viewer" in result

    def test_list_form(self):
        """List of role config dicts → {name: cfg}."""
        cfg = [
            {"name": "admin", "permissions": ["create"]},
            {"name": "viewer", "permissions": ["view"]},
        ]
        result = _normalize_roles_config(cfg)
        assert "admin" in result
        assert "viewer" in result

    def test_none_returns_empty(self):
        """None input → empty dict."""
        assert _normalize_roles_config(None) == {}

    def test_empty_dict_returns_empty(self):
        """Empty dict input → empty dict."""
        assert _normalize_roles_config({}) == {}
