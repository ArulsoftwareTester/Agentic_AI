"""Unit tests for role_discoverer.py (Phase A5 — spec §13.19).

Tests cover all 6 role discovery patterns + fallback:
    1. direct_compare        — `user.role === 'admin'`
    2. ternary_render        — `user.role === 'admin' ? <A/> : <B/>`
    3. logical_and_render    — `user.role === 'admin' && <DeleteButton/>`
    4. permission_function   — `hasPermission('delete')`
    5. hoc_wrapper           — `<RequireRole role="admin">...</RequireRole>`
    6. use_auth_hook         — `const { user } = useAuth()` (inferred)

Fallback (spec §13.19.6): no role conditions → default_no_role with all permissions.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from semantic_harness._30_ast_rules.role_discoverer import (
    RoleConfig,
    RolesConfigDocument,
    _extract_jsx_name,
    _infer_permission_from_element,
    discover_roles,
    has_permission,
    load_roles_config,
    save_roles_config,
)


# ── Pattern 1: direct_compare ──────────────────────────────────────────────

class TestDirectCompare:
    def test_user_role_equals_admin(self):
        patterns = [
            {"kind": "direct_compare", "role": "admin", "line": 10,
             "source_file": "App.tsx", "context": "user.role === 'admin'"},
        ]
        doc = discover_roles(patterns, project="p")
        assert "admin" in doc.roles_discovered
        assert len(doc.roles) == 1
        assert doc.roles[0].name == "admin"
        # Direct compare alone doesn't grant a specific permission (just identifies the role)
        # But the fallback "view" baseline should be present
        assert "view" in doc.roles[0].permissions


# ── Pattern 2: ternary_render ──────────────────────────────────────────────

class TestTernaryRender:
    def test_admin_sees_admin_panel_others_see_user_panel(self):
        patterns = [
            {"kind": "ternary_render", "role": "admin",
             "consequent": "<AdminPanel/>", "alternate": "<UserPanel/>",
             "line": 20, "source_file": "Dashboard.tsx"},
        ]
        doc = discover_roles(patterns, project="p")
        assert "admin" in doc.roles_discovered
        admin_role = doc.roles[0]
        assert admin_role.name == "admin"
        # AdminPanel → permission "admin" inferred
        assert "admin" in admin_role.permissions
        assert "AdminPanel" in admin_role.visible_elements


# ── Pattern 3: logical_and_render ──────────────────────────────────────────

class TestLogicalAndRender:
    def test_admin_sees_delete_button(self):
        patterns = [
            {"kind": "logical_and_render", "role": "admin",
             "element": "<DeleteButton/>",
             "line": 30, "source_file": "UserList.tsx"},
        ]
        doc = discover_roles(patterns, project="p")
        assert "admin" in doc.roles_discovered
        admin_role = doc.roles[0]
        assert "delete" in admin_role.permissions
        assert "DeleteButton" in admin_role.visible_elements

    def test_editor_sees_edit_button(self):
        patterns = [
            {"kind": "logical_and_render", "role": "editor",
             "element": "<EditButton/>",
             "line": 35, "source_file": "UserList.tsx"},
        ]
        doc = discover_roles(patterns, project="p")
        assert "editor" in doc.roles_discovered
        editor_role = doc.roles[0]
        assert "edit" in editor_role.permissions


# ── Pattern 4: permission_function ─────────────────────────────────────────

class TestPermissionFunction:
    def test_has_permission_delete(self):
        patterns = [
            {"kind": "permission_function", "permission": "delete",
             "function_name": "hasPermission", "line": 40, "source_file": "App.tsx"},
            # Need a role binding — combine with direct_compare
            {"kind": "direct_compare", "role": "admin", "line": 41,
             "source_file": "App.tsx", "context": "user.role === 'admin'"},
        ]
        doc = discover_roles(patterns, project="p")
        admin_role = next(r for r in doc.roles if r.name == "admin")
        # The hasPermission('delete') was attributed to admin (because admin was the active role)
        # Note: permission_function patterns without explicit role go to "permission_only" bucket
        # But when grouped under a role, they add to that role's permissions
        assert "delete" in admin_role.permissions

    def test_can_access_admin(self):
        patterns = [
            {"kind": "permission_function", "permission": "admin",
             "function_name": "canAccess", "line": 42, "source_file": "App.tsx"},
            {"kind": "direct_compare", "role": "admin", "line": 43,
             "source_file": "App.tsx", "context": "user.role === 'admin'"},
        ]
        doc = discover_roles(patterns, project="p")
        admin_role = next(r for r in doc.roles if r.name == "admin")
        assert "admin" in admin_role.permissions


# ── Pattern 5: hoc_wrapper ─────────────────────────────────────────────────

class TestHocWrapper:
    def test_require_role_admin(self):
        patterns = [
            {"kind": "hoc_wrapper", "component": "RequireRole", "role": "admin",
             "line": 50, "source_file": "AdminPage.tsx"},
        ]
        doc = discover_roles(patterns, project="p")
        assert "admin" in doc.roles_discovered
        admin_role = doc.roles[0]
        # HOC wrapper conservatively grants "view"
        assert "view" in admin_role.permissions


# ── Pattern 6: use_auth_hook (inferred, no explicit pattern) ───────────────

class TestUseAuthHook:
    def test_use_auth_alone_falls_back(self):
        """useAuth hook alone doesn't produce a role pattern in the extractor.
        Role is only discovered when used in a comparison. So an empty patterns
        list should trigger fallback.
        """
        doc = discover_roles([], project="p")
        assert doc.fallback == "default_no_role"


# ── Fallback: no roles found (spec §13.19.6) ───────────────────────────────

class TestNoRoleFallback:
    def test_empty_patterns_triggers_fallback(self):
        doc = discover_roles([], project="p")
        assert doc.fallback == "default_no_role"
        assert "default_no_role" in doc.roles_discovered
        assert len(doc.roles) == 1
        default_role = doc.roles[0]
        # Default role has all common permissions (so generator can produce full suite)
        assert "create" in default_role.permissions
        assert "delete" in default_role.permissions
        assert "edit" in default_role.permissions
        assert "view" in default_role.permissions

    def test_permission_function_only_no_role_binding(self):
        """hasPermission('delete') without any role → fallback to default_no_role."""
        patterns = [
            {"kind": "permission_function", "permission": "delete",
             "function_name": "hasPermission", "line": 1, "source_file": "App.tsx"},
        ]
        doc = discover_roles(patterns, project="p")
        # No role binding → fallback
        assert doc.fallback == "default_no_role"

    def test_fallback_role_has_all_action_verbs(self):
        """The default_no_role role should have ALL action verbs as permissions."""
        doc = discover_roles([], project="p")
        default_role = doc.roles[0]
        # Every action verb should be a permission
        expected_verbs = {"create", "add", "new", "insert", "edit", "update", "modify", "change",
                          "delete", "remove", "destroy", "view", "read", "list", "see",
                          "publish", "approve", "reject", "export", "import", "download", "upload",
                          "manage", "admin", "configure", "settings"}
        assert expected_verbs.issubset(set(default_role.permissions))


# ── Multiple roles ─────────────────────────────────────────────────────────

class TestMultipleRoles:
    def test_admin_editor_viewer_all_discovered(self):
        patterns = [
            {"kind": "logical_and_render", "role": "admin",
             "element": "<DeleteButton/>", "line": 1, "source_file": "App.tsx"},
            {"kind": "logical_and_render", "role": "editor",
             "element": "<EditButton/>", "line": 2, "source_file": "App.tsx"},
            {"kind": "logical_and_render", "role": "viewer",
             "element": "<ViewButton/>", "line": 3, "source_file": "App.tsx"},
        ]
        doc = discover_roles(patterns, project="p")
        assert set(doc.roles_discovered) == {"admin", "editor", "viewer"}
        admin = next(r for r in doc.roles if r.name == "admin")
        editor = next(r for r in doc.roles if r.name == "editor")
        viewer = next(r for r in doc.roles if r.name == "viewer")
        assert "delete" in admin.permissions
        assert "edit" in editor.permissions
        assert "view" in viewer.permissions

    def test_representative_dedup_hint(self):
        """Two roles with identical permissions could be deduped by generator.
        Role discoverer itself doesn't dedup — it just reports what it found.
        """
        patterns = [
            {"kind": "logical_and_render", "role": "admin",
             "element": "<EditButton/>", "line": 1, "source_file": "App.tsx"},
            {"kind": "logical_and_render", "role": "editor",
             "element": "<EditButton/>", "line": 2, "source_file": "App.tsx"},
        ]
        doc = discover_roles(patterns, project="p")
        # Both roles discovered, both have same permission
        assert len(doc.roles) == 2
        admin_perms = set(next(r for r in doc.roles if r.name == "admin").permissions)
        editor_perms = set(next(r for r in doc.roles if r.name == "editor").permissions)
        # Same permission set (dedup happens downstream in generator's 3D pruning)
        assert admin_perms == editor_perms


# ── Serialization ───────────────────────────────────────────────────────────

class TestSerialization:
    def test_round_trip(self, tmp_path: Path):
        patterns = [
            {"kind": "logical_and_render", "role": "admin",
             "element": "<DeleteButton/>", "line": 10, "source_file": "App.tsx"},
            {"kind": "ternary_render", "role": "editor",
             "consequent": "<EditPanel/>", "alternate": "<ViewPanel/>",
             "line": 20, "source_file": "Dashboard.tsx"},
        ]
        original = discover_roles(patterns, project="testing_coworker")
        out_path = tmp_path / "roles_config.json"
        save_roles_config(original, out_path)
        assert out_path.exists()

        loaded = load_roles_config(out_path)
        assert loaded.project == original.project
        assert set(loaded.roles_discovered) == set(original.roles_discovered)
        assert loaded.fallback == original.fallback
        assert len(loaded.roles) == len(original.roles)
        # Permission content preserved
        original_perms = {r.name: set(r.permissions) for r in original.roles}
        loaded_perms = {r.name: set(r.permissions) for r in loaded.roles}
        assert original_perms == loaded_perms

    def test_schema_validates_required_fields(self):
        """roles_config.json must have project, roles_discovered, source, fallback, roles."""
        doc = discover_roles([], project="p")
        d = doc.to_dict()
        assert "project" in d
        assert "roles_discovered" in d
        assert "source" in d
        assert "fallback" in d
        assert "roles" in d


# ── has_permission helper ──────────────────────────────────────────────────

class TestHasPermission:
    def test_admin_has_delete(self):
        role = RoleConfig(name="admin", permissions=["create", "edit", "delete", "view"])
        assert has_permission(role, "delete") is True
        assert has_permission(role, "DELETE") is True  # case-insensitive

    def test_viewer_does_not_have_delete(self):
        role = RoleConfig(name="viewer", permissions=["view"])
        assert has_permission(role, "delete") is False


# ── Inference helpers ──────────────────────────────────────────────────────

class TestInferenceHelpers:
    def test_infer_delete_from_delete_button(self):
        assert _infer_permission_from_element("DeleteButton") == "delete"

    def test_infer_edit_from_edit_user_modal(self):
        assert _infer_permission_from_element("EditUserModal") == "edit"

    def test_infer_admin_from_admin_panel(self):
        assert _infer_permission_from_element("AdminPanel") == "admin"

    def test_infer_create_from_create_form(self):
        assert _infer_permission_from_element("CreateForm") == "create"

    def test_extract_jsx_name_simple(self):
        assert _extract_jsx_name("<DeleteButton/>") == "DeleteButton"

    def test_extract_jsx_name_with_children(self):
        assert _extract_jsx_name("<AdminPanel>content</AdminPanel>") == "AdminPanel"

    def test_extract_jsx_name_lowercase_returns_empty(self):
        # Must start with uppercase (component, not DOM element)
        assert _extract_jsx_name("<div/>") == ""
