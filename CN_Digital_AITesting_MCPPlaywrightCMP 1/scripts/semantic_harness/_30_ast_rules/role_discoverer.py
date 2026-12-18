"""Role discovery from AST — spec §13.19.

Discovers user roles and their permissions from TS/TSX source code.
Consumes the `role_patterns` list emitted by `ts_extractor.mjs` and
produces a structured `roles_config.json` per spec §13.19.2.

6 role extraction patterns (spec §13.19.8):
    1. direct_compare        — `user.role === 'admin'`
    2. ternary_render        — `user.role === 'admin' ? <A/> : <B/>`
    3. logical_and_render    — `user.role === 'admin' && <DeleteButton/>`
    4. permission_function   — `hasPermission('delete')`
    5. hoc_wrapper           — `<RequireRole role="admin">...</RequireRole>`
    6. use_auth_hook         — `const { user } = useAuth()` (inferred)

Fallback (spec §13.19.6): if no role conditions found, output
`roles_discovered=[]` + `fallback="default_no_role"` + a default role
with all permissions, so the case generator can still produce a full
per-module suite.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

logger = logging.getLogger(__name__)


# ── Data model ──────────────────────────────────────────────────────────────

@dataclass
class RolePermission:
    """A single permission discovered for a role."""
    permission: str = ""                 # e.g. "delete", "create", "view"
    source_file: str = ""
    source_line: int = 0
    pattern_kind: str = ""               # one of the 6 pattern types
    element: str = ""                    # JSX element name (if applicable)


@dataclass
class RoleConfig:
    """A discovered role and its permissions (spec §13.19.2)."""
    name: str                            # e.g. "admin", "editor", "viewer"
    permissions: List[str] = field(default_factory=list)
    visible_elements: List[str] = field(default_factory=list)
    permission_sources: List[RolePermission] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "permissions": list(self.permissions),
            "visible_elements": list(self.visible_elements),
            "permission_sources": [p.__dict__ for p in self.permission_sources],
        }


@dataclass
class RolesConfigDocument:
    """Top-level roles_config.json schema (spec §13.19.2)."""
    project: str = ""
    roles_discovered: List[str] = field(default_factory=list)
    source: str = "ast"                  # always "ast" — only AST can discover roles
    fallback: str = ""                   # "default_no_role" if no roles found, else ""
    roles: List[RoleConfig] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "project": self.project,
            "roles_discovered": list(self.roles_discovered),
            "source": self.source,
            "fallback": self.fallback,
            "roles": [r.to_dict() for r in self.roles],
        }


# ── Permission extraction helpers ──────────────────────────────────────────

# Common action verbs inferred from element/permission names
_ACTION_VERBS = {
    "create", "add", "new", "insert",
    "edit", "update", "modify", "change",
    "delete", "remove", "destroy",
    "view", "read", "list", "see",
    "publish", "approve", "reject",
    "export", "import", "download", "upload",
    "manage", "admin", "configure", "settings",
}


def _infer_permission_from_element(element_name: str) -> str:
    """Infer a permission name from a JSX element name.

    Examples:
        DeleteButton → "delete"
        EditUserModal → "edit"
        AdminPanel → "admin"
        CreateForm → "create"
    """
    if not element_name:
        return ""

    # Strip common suffixes
    stripped = re.sub(r"(Button|Modal|Form|Panel|Page|Link|Icon|Menu|Tab|Section|Card|Column|Row|Badge|Tag|Label|Input|Select|Checkbox|Radio)$",
                      "", element_name, flags=re.IGNORECASE)

    # Find action verb prefix
    lowered = stripped.lower()
    for verb in _ACTION_VERBS:
        if lowered.startswith(verb):
            return verb

    # Fallback: return the stripped name as-is
    return lowered or "view"


def _infer_permission_from_string(s: str) -> str:
    """Infer permission from a free-form string (e.g., permission arg, role attr)."""
    if not s:
        return ""
    lowered = s.lower()
    for verb in _ACTION_VERBS:
        if verb in lowered:
            return verb
    return lowered


# ── Main role discovery ────────────────────────────────────────────────────

def discover_roles(role_patterns: List[Dict[str, Any]],
                   project: str = "") -> RolesConfigDocument:
    """Build a RolesConfigDocument from raw role patterns emitted by ts_extractor.

    Args:
        role_patterns: List of pattern dicts (output from ts_extractor.mjs).
        project: Project name for the output document.

    Returns:
        RolesConfigDocument with discovered roles or fallback default.
    """
    if not role_patterns:
        return _fallback_no_role(project)

    # Group patterns by role name
    roles_by_name: Dict[str, List[Dict[str, Any]]] = {}
    permission_only_patterns: List[Dict[str, Any]] = []  # hasPermission() without role context

    for pattern in role_patterns:
        kind = pattern.get("kind", "")
        role = pattern.get("role", "").strip()

        if kind == "permission_function":
            # hasPermission('delete') — no explicit role binding
            permission_only_patterns.append(pattern)
            # Still group under inferred role if possible
            if role:
                roles_by_name.setdefault(role, []).append(pattern)
        elif role:
            roles_by_name.setdefault(role, []).append(pattern)
        else:
            # HOC wrapper without role attr, or unknown — skip
            logger.debug("Skipping role pattern with no role: %s", pattern)

    # If we have permission_function patterns but no explicit roles,
    # we can't attribute them — fall back to default_no_role
    if not roles_by_name:
        return _fallback_no_role(project)

    # Permission_function patterns without explicit role binding:
    # attribute their permissions to ALL discovered roles (conservative —
    # if hasPermission('delete') exists in code, every role could potentially
    # have it; the role's other patterns determine what they actually see).
    if permission_only_patterns:
        for role_name in roles_by_name:
            roles_by_name[role_name].extend(permission_only_patterns)

    # Build RoleConfig objects
    roles: List[RoleConfig] = []
    for role_name, patterns in roles_by_name.items():
        permissions: Set[str] = set()
        visible_elements: List[str] = []
        permission_sources: List[RolePermission] = []

        for p in patterns:
            kind = p.get("kind", "")
            source_file = p.get("source_file", "")
            source_line = p.get("line", 0)

            if kind == "direct_compare":
                # user.role === 'admin' — no specific permission; role itself is the gate
                # Don't infer a permission from this alone
                pass

            elif kind == "ternary_render":
                # user.role === 'admin' ? <AdminPanel/> : <UserPanel/>
                consequent = p.get("consequent", "")
                alternate = p.get("alternate", "")
                # Consequent is what this role sees
                elem = _extract_jsx_name(consequent)
                if elem:
                    visible_elements.append(elem)
                    perm = _infer_permission_from_element(elem)
                    if perm:
                        permissions.add(perm)
                # Alternate is what others see (not this role's permission)
                permission_sources.append(RolePermission(
                    permission=_infer_permission_from_element(elem) if elem else "view",
                    source_file=source_file, source_line=source_line,
                    pattern_kind=kind, element=elem,
                ))

            elif kind == "logical_and_render":
                # user.role === 'admin' && <DeleteButton/>
                element = p.get("element", "")
                elem = _extract_jsx_name(element)
                if elem:
                    visible_elements.append(elem)
                    perm = _infer_permission_from_element(elem)
                    if perm:
                        permissions.add(perm)
                permission_sources.append(RolePermission(
                    permission=perm or "view",
                    source_file=source_file, source_line=source_line,
                    pattern_kind=kind, element=elem,
                ))

            elif kind == "hoc_wrapper":
                # <RequireRole role="admin">...children...</RequireRole>
                # Children are not directly visible in the pattern; record the role
                permission_sources.append(RolePermission(
                    permission="view",  # conservative default
                    source_file=source_file, source_line=source_line,
                    pattern_kind=kind,
                ))

            elif kind == "permission_function":
                # hasPermission('delete')
                perm_arg = p.get("permission", "")
                perm = _infer_permission_from_string(perm_arg) or perm_arg
                if perm:
                    permissions.add(perm)
                permission_sources.append(RolePermission(
                    permission=perm,
                    source_file=source_file, source_line=source_line,
                    pattern_kind=kind,
                ))

        # Always include "view" as a baseline permission (every role can view something)
        if not permissions:
            permissions.add("view")

        roles.append(RoleConfig(
            name=role_name,
            permissions=sorted(permissions),
            visible_elements=sorted(set(visible_elements)),
            permission_sources=permission_sources,
        ))

    return RolesConfigDocument(
        project=project,
        roles_discovered=sorted(r.name for r in roles),
        source="ast",
        fallback="",  # roles were found, no fallback
        roles=roles,
    )


def _extract_jsx_name(jsx_text: str) -> str:
    """Extract the component name from a JSX fragment string.

    Examples:
        "<DeleteButton/>" → "DeleteButton"
        "<AdminPanel>...</AdminPanel>" → "AdminPanel"
        "<Button icon={X}>Delete</Button>" → "Button"
    """
    if not jsx_text:
        return ""
    m = re.match(r"<([A-Z][A-Za-z0-9_]*)", jsx_text)
    return m.group(1) if m else ""


def _fallback_no_role(project: str) -> RolesConfigDocument:
    """Fallback when no role conditions found (spec §13.19.6).

    Returns a single default role with all common permissions, so the case
    generator can still produce a full per-module suite.
    """
    default_role = RoleConfig(
        name="default_no_role",
        permissions=sorted(_ACTION_VERBS),
        visible_elements=[],
        permission_sources=[],
    )
    return RolesConfigDocument(
        project=project,
        roles_discovered=["default_no_role"],
        source="ast",
        fallback="default_no_role",
        roles=[default_role],
    )


# ── I/O ─────────────────────────────────────────────────────────────────────

def save_roles_config(doc: RolesConfigDocument, path: Path) -> None:
    """Write roles_config.json (spec §13.19.2)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(doc.to_dict(), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def load_roles_config(path: Path) -> RolesConfigDocument:
    """Read roles_config.json back into a RolesConfigDocument."""
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    return RolesConfigDocument(
        project=data.get("project", ""),
        roles_discovered=list(data.get("roles_discovered", [])),
        source=data.get("source", "ast"),
        fallback=data.get("fallback", ""),
        roles=[
            RoleConfig(
                name=r.get("name", ""),
                permissions=list(r.get("permissions", [])),
                visible_elements=list(r.get("visible_elements", [])),
                permission_sources=[
                    RolePermission(**ps) for ps in r.get("permission_sources", [])
                ],
            )
            for r in data.get("roles", [])
        ],
    )


def has_permission(role_config: RoleConfig, permission: str) -> bool:
    """Check if a role has a given permission (case-insensitive).

    Used by case_generator's `filter_patterns_by_permission` (spec §13.19.4).
    """
    perm_lower = permission.lower()
    return any(p.lower() == perm_lower for p in role_config.permissions)
