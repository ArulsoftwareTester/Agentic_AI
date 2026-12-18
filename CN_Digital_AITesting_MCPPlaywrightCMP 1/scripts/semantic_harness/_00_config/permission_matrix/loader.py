"""Permission matrix loader and read-only resolution — Phase P0 (project-agnostic).

Loads per-project matrix files from ``data/<project_slug>.json`` next to this
module (or from ``config_root`` when a caller resolves a matrix reference
itself, e.g. the ontology ``write_permissions_ref`` loader passing
``<config_root>/permission_matrix/data``) and resolves the page-level
"is this page read-only for the test account?" question with a strict
three-layer priority:

  1. Matrix cell has an authoritative evidence state
     (probed_readonly_403 / probed_writable / probed_write_noop /
     drift_suspected) → the matrix WINS and the legacy list is NOT consulted
     (probe evidence may override a stale legacy entry).
  2. Matrix exists but the page is ``unknown`` or not listed → fall back to
     the caller-supplied ``legacy_lookup`` (unknown pages must NOT be
     silently waived writable by the matrix).
  3. No (or invalid) matrix for the project → whole-project fallback to
     ``legacy_lookup`` — behavior identical to the pre-matrix world.

Fallback semantics are non-blocking by design: a missing file returns None
SILENTLY (projects without a seed are the normal case); a corrupt or
schema-invalid file returns None with exactly ONE logger.warning so
generation pipelines degrade to legacy behavior instead of crashing.
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple, Union

from pydantic import ValidationError

from .schema import MatrixState, PermissionMatrix, validate_matrix

logger = logging.getLogger(__name__)

# Single module-level authority for "which scenario actions are WRITE verbs".
# Defined here ONCE on purpose: any other module that hardcodes its own write
# verb list becomes a second WRITE_SCENARIO_SIDS-style drift source (lists
# that silently diverge from each other until cases die at runtime). Import
# this frozenset; never redefine a write-verb set locally.
WRITE_VERBS = frozenset({
    "create", "delete", "update", "edit", "submit",
    "import", "add", "remove", "duplicate",
})

_DATA_DIR = Path(__file__).resolve().parent / "data"

# In-process cache keyed by (project_slug, resolved path). Only SUCCESSFULLY
# loaded matrices are cached, so fixing a corrupt file takes effect on the
# next load instead of being poisoned by an earlier failure.
_CACHE: Dict[Tuple[str, str], PermissionMatrix] = {}

# Matrix states that mean "read-only" for the gate. guarded_ui_noaccess
# (2026-09-14): the deployed app renders a client-side guard screen for the
# test account — no table, no inputs — so every write scenario is impossible
# and the page is treated as read-only by any consumer that does not route
# through the router's dedicated "guarded" branch (which emits P71-Guard).
_MATRIX_READONLY_STATES = frozenset({
    MatrixState.PROBED_READONLY_403.value,
    MatrixState.GUARDED_UI_NOACCESS.value,
})

# States that carry direct probe evidence and are authoritative for the gate:
# the matrix decides and the legacy read-only list is NOT consulted.
# drift_suspected is included per the P0 spec — the cell still represents an
# observed state until the Phase P2 feedback loop re-probes it.
_MATRIX_AUTHORITATIVE_WRITABLE_STATES = frozenset({
    MatrixState.PROBED_WRITABLE.value,
    MatrixState.PROBED_WRITE_NOOP.value,
    MatrixState.DRIFT_SUSPECTED.value,
})

# Flow-verdict severity order (most severe first) for aggregation.
_FLOW_VERDICT_SEVERITY = ("denied_403", "noop", "unknown", "allowed", "n/a")


def _matrix_path(project_slug: str, config_root: Optional[Union[str, Path]]) -> Path:
    """Resolve the matrix file path for ``project_slug``.

    Default: this module's bundled ``data/`` directory. ``config_root`` (when
    given) replaces that directory with one that directly contains
    ``<project_slug>.json``.
    """
    if config_root is None:
        return _DATA_DIR / f"{project_slug}.json"
    return Path(config_root) / f"{project_slug}.json"


def load_matrix(
    project_slug: str,
    config_root: Optional[Union[str, Path]] = None,
) -> Optional[PermissionMatrix]:
    """Load the write-permission matrix for ``project_slug``.

    Returns None when no matrix file exists for the project (SILENT — the
    normal state for projects without a seed; callers fall back to the
    legacy read-only list). Returns None plus exactly one ``logger.warning``
    when the file exists but is unreadable, is not valid JSON, or fails
    schema validation — a broken matrix must degrade to legacy behavior,
    never crash generation. Successful loads are cached in-process by
    (project_slug, resolved path).
    """
    slug = str(project_slug or "").strip()
    if not slug:
        return None
    path = _matrix_path(slug, config_root)
    cache_key = (slug, str(path))
    cached = _CACHE.get(cache_key)
    if cached is not None:
        return cached
    if not path.exists():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        matrix = validate_matrix(raw)
    except (OSError, json.JSONDecodeError, ValidationError, ValueError) as exc:
        logger.warning(
            "[permission_matrix] ignoring invalid matrix file %s: %s", path, exc,
        )
        return None
    _CACHE[cache_key] = matrix
    return matrix


def get_page_capability(matrix: Optional[PermissionMatrix], page: str) -> str:
    """Return the matrix state string for ``page``.

    Returns "unknown" when the page is not listed in the matrix or when no
    matrix was loaded — callers must treat "unknown" as "fall back to the
    legacy list", never as "writable".
    """
    if matrix is None:
        return MatrixState.UNKNOWN.value
    name = str(page or "")
    for cell in matrix.pages:
        if cell.page == name:
            return cell.capability.value
    return MatrixState.UNKNOWN.value


def get_role_capability(
    matrix: Optional[PermissionMatrix], role: str, page: str
) -> str:
    """Return the matrix state string for one (role, page) v2 cell.

    Returns "unknown" when no matrix / no such cell — consumers treat it
    exactly like an unknown v1 page (never invent a capability).
    """
    if matrix is None:
        return MatrixState.UNKNOWN.value
    role_name = str(role or "").strip()
    page_name = str(page or "").strip()
    if not role_name or not page_name:
        return MatrixState.UNKNOWN.value
    for cell in matrix.role_capabilities:
        if cell.role == role_name and cell.page == page_name:
            return cell.capability.value
    return MatrixState.UNKNOWN.value


def find_min_privileged_role(
    matrix: Optional[PermissionMatrix],
    page: str,
    allowed_roles: List[str],
) -> Optional[str]:
    """Return the least-privileged role that can write on ``page`` (v2 gate).

    Scans ``allowed_roles`` IN THE CALLER'S ORDER (privilege ascending —
    the caller derives the order from the environment's AgentAccountSecret
    role domain; this loader stays project- and DB-agnostic) and returns
    the first role whose (role, page) cell is ``probed_writable``. A cell
    whose role is not in ``allowed_roles`` is skipped with one warning —
    a stale/mistyped role name must not block generation. Cells marked
    ``pending_confirmation`` (medium-confidence forensics) are usable by
    the gate per spec. Returns None when no allowed role can write.
    """
    if matrix is None:
        return None
    page_name = str(page or "").strip()
    allowed = [str(r or "").strip() for r in (allowed_roles or []) if str(r or "").strip()]
    if not page_name or not allowed:
        return None
    allowed_set = set(allowed)
    by_pair = {(cell.role, cell.page): cell for cell in matrix.role_capabilities}
    # Out-of-domain cells for this page: warn once each, never use them.
    for (role_name, cell_page), cell in by_pair.items():
        if cell_page == page_name and role_name not in allowed_set:
            logger.warning(
                "[permission_matrix] role %r on page %r not in environment "
                "role domain — cell skipped (check AgentAccountSecret roles)",
                role_name, page_name,
            )
    for role_name in allowed:
        cell = by_pair.get((role_name, page_name))
        if cell is not None and cell.capability == MatrixState.PROBED_WRITABLE:
            return role_name
    return None


def list_stale_role_cells(matrix: Optional[PermissionMatrix]) -> List[RoleCapability]:
    """All v2 cells in ``drift_suspected`` state (P1 probe + UI input)."""
    if matrix is None:
        return []
    return [c for c in matrix.role_capabilities
            if c.capability == MatrixState.DRIFT_SUSPECTED]


def list_needs_role_evidence(
    matrix: Optional[PermissionMatrix],
) -> List[NeedsRoleEvidenceEntry]:
    """All wall-only write actions waiting for role forensics (UI chip input)."""
    if matrix is None:
        return []
    return list(matrix.needs_role_evidence)


def upsert_needs_role_evidence(
    project_slug: str,
    page: str,
    reason: str,
    action: Optional[str] = None,
    config_root: Optional[Union[str, Path]] = None,
) -> bool:
    """Idempotently record a wall-only write action in the matrix seed (v2).

    Spec role-aware-case-execution-matrix-v2 §3: the matrix file itself is
    the single source of truth for "write actions waiting for role
    forensics" — no side-car JSON. The gate's ``matrix-wall-only`` branch
    calls this; forensics backfill (role-permission-triage) later removes
    the entry and adds the ``role_capabilities`` cell.

    Idempotency: an entry matching (page, action) — both normalized, with
    ``action=None`` matching entries without an action — only gets its
    ``last_seen`` refreshed; a new (page, action) pair appends one entry
    with ``first_seen`` = ``last_seen`` = today (UTC date).

    Safety: the updated document is re-validated with the v2 schema BEFORE
    it is written back, the in-process load cache is invalidated, and any
    failure is a logged no-op (False) — the gate must never crash
    generation over evidence bookkeeping. A missing seed file is also a
    no-op (the gate never authors new matrix files).
    """
    slug = str(project_slug or "").strip()
    page_name = str(page or "").strip()
    reason_text = str(reason or "").strip()
    if not slug or not page_name or not reason_text:
        return False
    path = _matrix_path(slug, config_root)
    if not path.exists():
        logger.warning(
            "[permission_matrix] cannot record needs_role_evidence for %r — "
            "no matrix seed at %s (gate never authors new seeds)", page_name, path,
        )
        return False
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning(
            "[permission_matrix] needs_role_evidence upsert aborted — "
            "unreadable seed %s: %s", path, exc,
        )
        return False
    entries = raw.get("needs_role_evidence")
    if not isinstance(entries, list):
        entries = []
        raw["needs_role_evidence"] = entries
    action_text = str(action or "").strip() or None
    today = time.strftime("%Y-%m-%d")
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        if (str(entry.get("page") or "").strip() == page_name
                and (str(entry.get("action") or "").strip() or None) == action_text):
            entry["reason"] = reason_text
            entry["last_seen"] = today
            entry.setdefault("first_seen", today)
            break
    else:
        entry = {"page": page_name, "reason": reason_text,
                 "first_seen": today, "last_seen": today}
        if action_text:
            entry["action"] = action_text
        entries.append(entry)
    try:
        validate_matrix(raw)  # never persist a schema-invalid seed
    except (ValidationError, ValueError) as exc:
        logger.warning(
            "[permission_matrix] needs_role_evidence upsert aborted — "
            "updated document invalid: %s", exc,
        )
        return False
    try:
        payload = json.dumps(raw, ensure_ascii=False, indent=2) + "\n"
        path.write_text(payload, encoding="utf-8")
    except OSError as exc:
        logger.warning(
            "[permission_matrix] needs_role_evidence write failed for %s: %s",
            path, exc,
        )
        return False
    _CACHE.pop((slug, str(path)), None)  # next load sees the update
    logger.info(
        "[permission_matrix] needs_role_evidence recorded: project=%r page=%r "
        "action=%r (entries now %d)", slug, page_name, action_text, len(entries),
    )
    return True


def resolve_read_only_with_source(
    matrix: Optional[PermissionMatrix],
    page: str,
    legacy_lookup: Callable[[str], bool],
) -> Tuple[bool, str]:
    """Three-layer read-only resolution with the decision source label.

    Returns ``(is_read_only, source)`` where ``source`` is ``"matrix"`` when
    an authoritative matrix cell decided, or ``"legacy-fallback"`` when the
    legacy lookup decided (page unknown / unlisted / no matrix). ``source``
    lets callers annotate gate logs so a dry-run can prove which path fired.
    """
    if matrix is not None:
        state = get_page_capability(matrix, page)
        if state in _MATRIX_READONLY_STATES:
            return True, "matrix"
        if state in _MATRIX_AUTHORITATIVE_WRITABLE_STATES:
            return False, "matrix"
    return bool(legacy_lookup(page)), "legacy-fallback"


def resolve_read_only(
    matrix: Optional[PermissionMatrix],
    page: str,
    legacy_lookup: Callable[[str], bool],
) -> bool:
    """Boolean-only variant of ``resolve_read_only_with_source``."""
    readonly, _source = resolve_read_only_with_source(matrix, page, legacy_lookup)
    return readonly


def derive_flow_verdict(page_capability: str, action: str) -> str:
    """Derive the display-only permission verdict for one flow write action.

    ``action`` is matched case-insensitively against ``WRITE_VERBS``; any
    non-write action yields "n/a". ``page_capability`` maps to a verdict:
    probed_readonly_403 → "denied_403", probed_write_noop → "noop",
    probed_writable → "allowed", unknown / drift_suspected → "unknown"
    (conservative: show "needs probing", never invent a capability).
    guarded_ui_noaccess → "denied_403" too (client-side denial; the display
    vocabulary stays fixed — the matrix evidence distinguishes the shape).

    Display ONLY (OntologyBrowser payload): never a gate or generation input
    in P0.
    """
    verb = str(action or "").strip().lower()
    if verb not in WRITE_VERBS:
        return "n/a"
    capability = page_capability
    if isinstance(capability, MatrixState):
        capability = capability.value
    state = str(capability or "")
    if state == MatrixState.PROBED_READONLY_403.value:
        return "denied_403"
    if state == MatrixState.GUARDED_UI_NOACCESS.value:
        return "denied_403"
    if state == MatrixState.PROBED_WRITE_NOOP.value:
        return "noop"
    if state == MatrixState.PROBED_WRITABLE.value:
        return "allowed"
    # unknown + drift_suspected (and anything unrecognized): conservative.
    return "unknown"


def aggregate_flow_verdict(verdicts: List[str]) -> str:
    """Most-severe verdict across a cross-object flow's write steps:
    denied_403 > noop > unknown > allowed > n/a."""
    present = {str(v) for v in (verdicts or [])}
    for verdict in _FLOW_VERDICT_SEVERITY:
        if verdict in present:
            return verdict
    return "n/a"
