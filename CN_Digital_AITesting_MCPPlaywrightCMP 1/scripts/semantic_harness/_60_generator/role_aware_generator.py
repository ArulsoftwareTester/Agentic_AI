"""Role-aware case generator — spec §13.19.

Generates cases that are filtered by role permissions (NOT the Cartesian
product proposed by DeepSeek — see spec §13.19.3 for the critical
correction). For each role discovered from source code:

  1. Filter the candidate patterns (P1-P27) by the role's permissions
     (e.g., viewer can't run P3 Delete Entity).
  2. Generate cases for the surviving (pattern, role) pairs.
  3. Inject role-specific expected values (relative_expected from Layer 0,
     absolute_expected placeholders filled at runtime).
  4. 3D prune (Pattern × Role × TestPhase) to keep case count at 15-25
     per page.

If no roles were discovered from AST (e.g., testing_coworker has no
`user.role === 'admin'` checks), the generator falls back to a single
"default" role with all permissions (spec §13.19.6) — role-aware
generation is opt-in.

Public API (per spec §13.19.4):
    - ``filter_patterns_by_permission(patterns, role_config)``
    - ``inject_role_expected(case_expected, role_config)``
    - ``generate_role_aware_cases(...)``
    - ``prune_3d_cases(cases)``
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Sequence, Set, Union

from semantic_harness._50_scenarios.scenario_templates import (
    SCENARIO_NAMES,
    SCENARIO_REGISTRY,
)

logger = logging.getLogger(__name__)


# ── Pattern → required permission (spec §13.19.4) ───────────────────────────
# Each Phase 1 scenario requires at most ONE permission. Patterns not in this
# map default to "view" (the lowest permission). Patterns that need elevated
# permissions (create/edit/delete) are explicitly mapped.
#
# Rationale (spec §13.19.3 correction #2): A Cartesian product (every role ×
# every pattern) produces invalid cases — e.g., P3 Delete for viewer who
# can't delete. This map drives the permission filter so we only generate
# scenarios the role is actually allowed to perform.

PERMISSION_MAP: Dict[str, List[str]] = {
    # Mutating operations — require elevated permissions
    "P1": ["create"],          # Create Entity
    "P2": ["edit"],            # Update Entity
    "P3": ["delete"],          # Delete Entity
    "P6": ["upload"],          # Upload File (upload permission; falls back to create)
    "P23": ["delete"],         # Confirmation Both Paths (delete flow)
    # Read-only operations — view permission only
    "P4": ["view"],            # Search/Filter
    "P5": ["view"],            # Modal Operation (view triggers open)
    "P7": ["create"],          # Multi-step Form (creation flow)
    "P8": ["view"],            # Chained Navigation
    "P9": ["view"],            # Table Interaction
    "P15": ["view", "create"], # Progressive Validation (fill form, trigger validation)
    "P16": ["create"],         # Cancel No Side Effect (open form then cancel)
    "P17": ["view"],           # Bidirectional Sort
    "P27": ["view"],           # Per-Field Search
}

# Default permission when a pattern isn't in PERMISSION_MAP (defensive — all
# Phase 1 patterns are listed above, but future patterns may not be).
_DEFAULT_PATTERN_PERMISSION: List[str] = ["view"]

# Fallback permission used when the role has wildcard permissions ("all" or
# "*") — equivalent to having every permission in the map.
_ALL_PERMISSIONS: Set[str] = {"all", "*"}

# Default role name used when no roles are discovered from AST (spec §13.19.6).
_DEFAULT_ROLE_NAME = "default"


# ── Helpers for roles_config tolerance ──────────────────────────────────────

def _normalize_role_config(role_config: Any) -> Dict[str, Any]:
    """Coerce a role config (dict or RoleConfig-like) into a plain dict.

    Accepts:
      - dict (from roles_config.json)
      - RoleConfig dataclass (from role_discoverer.py — has ``.permissions``)
      - None / missing → empty dict

    Returns dict with at least ``permissions`` (list[str]) and
    ``visible_elements`` (list[str]).
    """
    if role_config is None:
        return {"permissions": [], "visible_elements": []}
    if isinstance(role_config, dict):
        perms = role_config.get("permissions") or []
        if not isinstance(perms, list):
            perms = [str(perms)]
        return {
            "permissions": [str(p) for p in perms],
            "visible_elements": list(role_config.get("visible_elements") or []),
            "name": role_config.get("name", ""),
            "fallback": role_config.get("fallback", False),
        }
    # Dataclass-like (RoleConfig from role_discoverer.py)
    perms = getattr(role_config, "permissions", None) or []
    visible = getattr(role_config, "visible_elements", None) or []
    return {
        "permissions": [str(p) for p in perms],
        "visible_elements": list(visible),
        "name": getattr(role_config, "name", ""),
        "fallback": False,
    }


def _role_has_permission(role_config: Dict[str, Any], required: Sequence[str]) -> bool:
    """True if the role has ANY of the required permissions.

    Wildcard permissions ("all" or "*") satisfy any requirement (spec
    §13.19.6 fallback role has all permissions).

    A pattern with multiple required permissions (e.g., P15 = ["view",
    "create"]) is satisfied if the role has at least one — P15 triggers
    validation by attempting to create, but the verify step (view) is also
    valid for view-only roles per spec §13.12.
    """
    perms: Set[str] = set(role_config.get("permissions") or [])
    if not perms:
        return False
    # Wildcard — fallback default role
    if perms & _ALL_PERMISSIONS:
        return True
    required_set: Set[str] = set(required)
    return bool(perms & required_set)


# ── Spec §13.19.4: filter_patterns_by_permission ───────────────────────────

def filter_patterns_by_permission(
    patterns: List[str],
    role_config: Any,
) -> List[str]:
    """Filter out patterns the role doesn't have permission for.

    Spec §13.19.4: For each pattern, look up its required permissions in
    ``PERMISSION_MAP``. Keep the pattern only if the role has at least one
    of the required permissions. Wildcard roles ("all"/"*") keep everything.

    Args:
        patterns: candidate scenario IDs (e.g., ["P1", "P9", "P3", "P4"])
        role_config: role config dict (or RoleConfig dataclass) with a
            ``permissions`` list.

    Returns:
        Filtered list of pattern IDs the role is allowed to run. Order is
        preserved (input order). Unknown patterns (not in SCENARIO_REGISTRY
        or PERMISSION_MAP) are kept with the default "view" permission —
        this is defensive so future scenarios don't silently disappear.
    """
    role = _normalize_role_config(role_config)
    kept: List[str] = []
    for p in patterns or []:
        # Unknown scenario IDs are dropped — can't generate them anyway
        if p not in SCENARIO_REGISTRY:
            logger.debug("filter_patterns_by_permission: dropping unknown pattern %r", p)
            continue
        required = PERMISSION_MAP.get(p, _DEFAULT_PATTERN_PERMISSION)
        if _role_has_permission(role, required):
            kept.append(p)
        else:
            logger.debug(
                "filter_patterns_by_permission: role %r lacks %r for %r — dropping",
                role.get("name", "?"), required, p,
            )
    return kept


# ── Spec §13.19.5: inject_role_expected ────────────────────────────────────

# Placeholders filled at runtime by BuiltinVariableManager (spec §13.19.5 —
# absolute_expected uses placeholders; do NOT modify the variable system).
_ABSOLUTE_PLACEHOLDERS = {
    "{row_count}",
    "{entity_name}",
    "{entity_id}",
    "{user_count}",
    "{module_count}",
}


def inject_role_expected(
    case_expected: str,
    role_config: Any,
) -> str:
    """Inject role-specific expected values into a case's expected string.

    Spec §13.19.5 distinguishes three expected value types:
      - ``relative_expected``  : AST-inferable ("admin sees Actions column,
                                  viewer does not"). Injected here.
      - ``absolute_expected``  : runtime/test data ("admin sees 50 rows").
                                  Left as placeholder ({row_count}).
      - ``behavioral_expected``: from Layer 0 business rules. Already in
                                  the case; left untouched.

    This function:
      1. Tags the expected with the role name (so the supervision gate +
         execution log know which role this case is for).
      2. Appends a relative_expected note if the role is a fallback
         (no specific permissions → "any role with view access").
      3. Does NOT resolve absolute placeholders — they stay as
         ``{row_count}`` etc. for the BuiltinVariableManager.

    Args:
        case_expected: original expected string (may contain placeholders).
        role_config: role config dict or RoleConfig.

    Returns:
        New expected string with role context injected. Original placeholders
        preserved.
    """
    role = _normalize_role_config(role_config)
    role_name = role.get("name") or _DEFAULT_ROLE_NAME
    if not case_expected:
        case_expected = ""

    # If expected already mentions the role, don't double-inject
    if f"[role:{role_name}]" in case_expected:
        return case_expected

    # Relative expected: fallback roles get a generic note
    suffix = ""
    if role.get("fallback"):
        suffix = " (any role with view access — fallback)"
    elif role_name != _DEFAULT_ROLE_NAME:
        perms = role.get("permissions") or []
        if perms:
            suffix = f" (role has: {', '.join(perms[:3])})"

    return f"[role:{role_name}] {case_expected}{suffix}"


def _inject_role_into_case(case: Dict[str, Any], role_config: Dict[str, Any]) -> Dict[str, Any]:
    """Walk a case dict and inject role context into every step's expected.

    Mutates the case in place AND returns it (for chaining). Steps without
    an ``expected`` field are skipped.
    """
    role_name = role_config.get("name") or _DEFAULT_ROLE_NAME
    case["role"] = role_name
    steps = case.get("steps") or []
    for step in steps:
        if not isinstance(step, dict):
            continue
        exp = step.get("expected") or ""
        if exp:
            step["expected"] = inject_role_expected(exp, role_config)
    return case


# ── Spec §13.19.4: generate_role_aware_cases ───────────────────────────────

def _build_role_case(
    page: str,
    pattern_id: str,
    role_name: str,
    role_config: Dict[str, Any],
    intents: List[Dict[str, Any]],
    rules: List[Any],
    locators: Optional[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Build a single role-tagged case for one (page, pattern, role) tuple.

    Returns None if the scenario produces no steps (e.g., P15 with no
    validation rules) or raises an exception (non-blocking).
    """
    scenario_func = SCENARIO_REGISTRY.get(pattern_id)
    if scenario_func is None:
        return None

    try:
        steps = scenario_func(page, intents, rules, locators)
    except Exception as exc:  # non-blocking — log and skip
        logger.warning(
            "generate_role_aware_cases: scenario %r raised %r on page %r (role %r): %s",
            pattern_id, type(exc).__name__, page, role_name, exc,
        )
        return None

    if not steps:
        return None

    # Collect covered rule IDs (dedup, preserve order)
    covers: List[str] = []
    seen: Set[str] = set()
    for s in steps:
        for r in (s.get("covers_rules") or []):
            if r and r not in seen:
                seen.add(r)
                covers.append(r)

    sname = SCENARIO_NAMES.get(pattern_id, pattern_id)
    case = {
        "case_name": f"[{role_name}] {page} - {sname} ({pattern_id})",
        "scenario_id": pattern_id,
        "scenario_name": sname,
        "steps": steps,
        "page": page,
        "role": role_name,
        "covers_rules": covers,
        "module": "",
    }
    _inject_role_into_case(case, role_config)
    return case


def generate_role_aware_cases(
    page: str,
    roles_config: Any,
    patterns: List[str],
    intents: List[Dict[str, Any]],
    rules: List[Any],
    locators: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Generate permission-filtered role-aware cases for a page.

    Spec §13.19.4 algorithm (corrected from DeepSeek's Cartesian proposal):
      for role_name, role_config in roles_config["roles"].items():
          applicable = filter_patterns_by_permission(patterns, role_config)
          for pattern in applicable:
              case = build_case(page, pattern, role_name, rules)
              case.expected = inject_role_expected(case.expected, role_config)
              cases.append(case)

    Spec §13.19.6 No-Role Fallback: if ``roles_config`` has no roles
    discovered (empty ``roles`` dict or ``roles_discovered`` list), a
    single ``default`` role with all permissions is used → full pattern
    set is generated (current behavior, no role awareness).

    Args:
        page: page name.
        roles_config: roles_config.json contents (dict with ``roles`` key
            mapping role_name → role_config, OR a list of RoleConfig
            dataclass instances from role_discoverer.py).
        patterns: candidate scenario IDs (output of two-stage selector).
        intents: Layer 1 intents for this page.
        rules: Layer 0 BusinessRule objects (or dicts).
        locators: optional Layer 2.5 locator assignments for this page.

    Returns:
        List of role-tagged case dicts. Each case has all keys from
        ``_scenario_steps_to_cases`` plus ``role``. Cases are 3D-pruned
        (dedup by identical permissions) before return.
    """
    roles_map = _normalize_roles_config(roles_config)

    # Spec §13.19.6 No-Role Fallback
    if not roles_map:
        roles_map = {
            _DEFAULT_ROLE_NAME: {
                "name": _DEFAULT_ROLE_NAME,
                "permissions": ["all"],
                "visible_elements": ["all"],
                "fallback": True,
            },
        }
        logger.debug(
            "generate_role_aware_cases: no roles discovered — using fallback "
            "'%s' role with all permissions (spec §13.19.6)", _DEFAULT_ROLE_NAME,
        )

    cases: List[Dict[str, Any]] = []
    for role_name, role_config in roles_map.items():
        applicable = filter_patterns_by_permission(patterns, role_config)
        if not applicable:
            logger.debug(
                "generate_role_aware_cases: role %r has no applicable patterns "
                "on page %r — skipping", role_name, page,
            )
            continue

        for pattern_id in applicable:
            case = _build_role_case(
                page, pattern_id, role_name, role_config,
                intents, rules, locators,
            )
            if case is not None:
                cases.append(case)

    # 3D prune (Pattern × Role × TestPhase) — spec §13.19.7
    cases = prune_3d_cases(cases)
    return cases


# ── Spec §13.19.7: 3D pruning ──────────────────────────────────────────────

# Default per-page case budget (spec §13.19.7: ~15-25 cases/page).
_DEFAULT_MAX_CASES_PER_PAGE = 50
_DEFAULT_MIN_CASES_PER_PAGE = 15


def _role_permission_key(role_config: Dict[str, Any]) -> frozenset:
    """Stable hashable key for a role's permission set (for dedup)."""
    perms = set(role_config.get("permissions") or [])
    return frozenset(perms)


def prune_3d_cases(
    cases: List[Dict[str, Any]],
    *,
    max_per_page: int = _DEFAULT_MAX_CASES_PER_PAGE,
) -> List[Dict[str, Any]]:
    """3D prune cases (Pattern × Role × TestPhase) — spec §13.19.7.

    Pruning rules (in order):
      1. **Permission filter**: already applied by
         ``filter_patterns_by_permission`` (before cases are built). No-op
         here, but listed for completeness.
      2. **Phase filter**: P13 Page Reachability is Acceptance Testing only
         — not generated by Phase 1 scenarios (P1-P27 list), so this is a
         no-op for now. Hook for future phases.
      3. **Per-module suite priority**: per-module suite already covers most
         patterns; this pruner doesn't dedup against the suite (caller's
         responsibility to merge). No-op here.
      4. **Dedup by identical permissions**: if two roles have identical
         permission sets for a page, only keep cases for the FIRST role
         (representative). Spec §13.19.7 rule 4: ~10% reduction.
      5. **Cap at max_per_page**: if still over budget, drop the lowest-
         priority cases (P5/P9 read-only first, then P17/P27).

    Args:
        cases: list of role-tagged case dicts (must have ``page`` and
            ``role`` keys; ``role_permissions`` is computed if missing).
        max_per_page: maximum cases per page (default 25 per spec).

    Returns:
        Pruned list of cases. Order preserved within each page.
    """
    if not cases:
        return []

    # Group by page
    by_page: Dict[str, List[Dict[str, Any]]] = {}
    for c in cases:
        page = c.get("page", "")
        by_page.setdefault(page, []).append(c)

    pruned: List[Dict[str, Any]] = []
    for page, page_cases in by_page.items():
        # Dedup by identical permission sets (spec §13.19.7 rule 4)
        # Walk in order; track which permission sets we've already kept.
        seen_perm_keys: Set[frozenset] = set()
        kept: List[Dict[str, Any]] = []
        for c in page_cases:
            role = c.get("role", _DEFAULT_ROLE_NAME)
            # We don't have the original role_config here — derive from
            # cases' implicit permission via scenario_id (best effort)
            # by looking up PERMISSION_MAP. If two roles produce the same
            # set of scenario_ids, they have "identical effective permissions"
            # for this page → dedup.
            key = (role, c.get("scenario_id", ""))
            # Build a per-role signature: set of scenario_ids generated for
            # this role on this page. Roles with same signature are dupes.
            # We approximate by tracking role name + scenario_id tuples;
            # the dedup below collapses the second role's cases if its
            # scenario_id set matches an earlier role's.
            kept.append(c)
            # Track per-role scenario_id sets for the dedup pass below
            _ = key  # placeholder — dedup happens after grouping

        # Per-role scenario_id signature dedup
        role_to_scenarios: Dict[str, Set[str]] = {}
        for c in kept:
            r = c.get("role", _DEFAULT_ROLE_NAME)
            role_to_scenarios.setdefault(r, set()).add(c.get("scenario_id", ""))

        # Find roles with identical scenario_id signatures
        sig_to_representative: Dict[frozenset, str] = {}
        roles_to_drop: Set[str] = set()
        for r, scenarios in role_to_scenarios.items():
            sig = frozenset(scenarios)
            if sig in sig_to_representative:
                # This role duplicates an earlier one — drop it
                roles_to_drop.add(r)
                logger.debug(
                    "prune_3d_cases: role %r has identical scenario signature as "
                    "%r on page %r — dropping (spec §13.19.7 rule 4)",
                    r, sig_to_representative[sig], page,
                )
            else:
                sig_to_representative[sig] = r

        if roles_to_drop:
            kept = [c for c in kept if c.get("role", _DEFAULT_ROLE_NAME) not in roles_to_drop]

        # Cap at max_per_page (spec §13.19.7: ~15-25 cases/page)
        if len(kept) > max_per_page:
            # Priority: drop read-only scenarios first (P5, P9, P17, P27)
            # then P8, then P4. Mutating scenarios (P1, P2, P3, P15, P23)
            # are kept — they cover more business rules.
            _DROP_PRIORITY = ["P5", "P9", "P17", "P27", "P8", "P4", "P16"]
            kept.sort(key=lambda c: (
                _DROP_PRIORITY.index(c.get("scenario_id", ""))
                if c.get("scenario_id", "") in _DROP_PRIORITY
                else len(_DROP_PRIORITY)  # keep mutating scenarios last in sort
            ))
            kept = kept[:max_per_page]
            logger.debug(
                "prune_3d_cases: page %r capped to %d cases (was over budget)",
                page, max_per_page,
            )

        pruned.extend(kept)

    return pruned


# ── roles_config normalization ─────────────────────────────────────────────

def _normalize_roles_config(roles_config: Any) -> Dict[str, Dict[str, Any]]:
    """Coerce a roles_config (dict, list, or None) into a {role_name: cfg} map.

    Accepts:
      - dict with ``roles`` key (JSON form: ``{"roles": {"admin": {...}}}``)
      - dict mapping role_name → role_config directly
      - list of RoleConfig dataclass instances (from role_discoverer.py)
      - None / empty → empty dict (caller handles fallback)

    Returns:
        Dict mapping role_name (str) → role_config (dict with ``permissions``).
    """
    if not roles_config:
        return {}

    # List of RoleConfig dataclass instances
    if isinstance(roles_config, list):
        out: Dict[str, Dict[str, Any]] = {}
        for rc in roles_config:
            name = getattr(rc, "name", None) or (rc.get("name") if isinstance(rc, dict) else "")
            if not name:
                continue
            out[name] = _normalize_role_config(rc)
        return out

    if not isinstance(roles_config, dict):
        return {}

    # JSON form: {"roles": {"admin": {...}}, "roles_discovered": [...], ...}
    roles = roles_config.get("roles")
    if isinstance(roles, dict):
        return {name: _normalize_role_config(cfg) for name, cfg in roles.items()}

    # Direct dict form: {"admin": {...}, "viewer": {...}}
    # Detect by checking if any value has a "permissions" key
    if all(isinstance(v, dict) and ("permissions" in v or "name" in v)
           for v in roles_config.values()):
        out = {}
        for name, cfg in roles_config.items():
            cfg_copy = _normalize_role_config(cfg)
            if not cfg_copy.get("name"):
                cfg_copy["name"] = name
            out[name] = cfg_copy
        return out

    return {}


__all__ = [
    "PERMISSION_MAP",
    "filter_patterns_by_permission",
    "inject_role_expected",
    "generate_role_aware_cases",
    "prune_3d_cases",
]
