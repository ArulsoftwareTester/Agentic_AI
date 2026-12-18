"""role-permission-triage — source-code RBAC forensics for permission walls.

Spec: role-permission-handling-and-case-dualization Task 3 (skill doc lives at
``.trae/skills/role-permission-triage/SKILL.md``; this module is its runnable
probe, referenced from there).

INPUT  — one failing case step (``action`` verb, optional ``api_path`` the step
         hit, optional ``target``/page label), a project name and an
         ``environment_id``.
METHOD — scan the TARGET APP's source tree (DealForce by default: route
         handlers, service-layer authorization calls, Casbin-style permission
         matrices, FE route guards) for the guard that produced the permission
         denial, and derive the minimal role that is GRANTED the operation.
OUTPUT — ``{required_role, evidence: [文件:行], confidence}`` as a
         :class:`RoleTriage` (``confidence`` ∈ high|medium|low).

Confidence contract (spec Task 3.2):
  - ``high``    — an explicit, executable role guard exists in source (a
                  ``require(auth, obj, act)``-style call / role decorator /
                  route guard) AND a permission-matrix row (Casbin
                  ``p, role, obj, act`` policy line or equivalent) grants a
                  concrete role for that object+action.
  - ``medium``  — only one side of that pair is found, or only comments /
                  configuration text corroborate a role.
  - ``low``     — no evidence at all, OR the derived role is NOT in the
                  environment's role domain (AgentAccountSecret role set) —
                  the domain-miss downgrade is mandatory (spec: 角色 ∉ 角色域
                  → 强制 low → needs_human).

Role mapping: source roles (e.g. DealForce's ``platform_admin``/``owner``/
``member``) are translated into the environment's account-role vocabulary via
:data:`ROLE_ALIAS` (minimal privilege first — the least-privileged granting
source role wins). The mapped role must exist in the role domain
(:func:`fetch_role_domain` reads ``AgentAccountSecret.RoleId`` for the
environment, read-only) or the triage downgrades to ``low``.

Cache (spec: 已确认结论按 (environment_id, action, API) 缓存, 文件按 project
隔离, 渐进式自动化): ``_00_config/role_evidence_cache/{project}.json`` keyed by
``(environment_id, action, api_path)``. Only CONFIRMED findings are written
(high = auto-confirmed at triage time; medium can be human-confirmed via the
CLI ``--confirm`` flag). A confirmed cache hit returns immediately with
``confidence="high"`` and ``cache_hit=True`` — no re-scan.

Usage (PowerShell)::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m semantic_harness._12_runtime_probe.role_triage --project dealforce `
        --action write --api-path /api/v1/dictionaries/client `
        --environment-id 1013449654450266112
    # human-confirm a medium finding (writes the cache entry):
    python -m semantic_harness._12_runtime_probe.role_triage --project dealforce `
        --action write --api-path /api/v1/dictionaries/client --confirm

Callable from the role_recovery orchestrator::

    from semantic_harness._12_runtime_probe.role_triage import (
        triage_permission_failure,
    )
    triage = triage_permission_failure(
        "dealforce", action="write", api_path="/api/v1/dictionaries/client",
        environment_id="1013449654450266112",
    )
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

logger = logging.getLogger(__name__)

# ── Cache (per-project JSON under _00_config/role_evidence_cache/) ──────────

CACHE_DIRNAME = "role_evidence_cache"


def cache_path(project: str) -> Path:
    """``_00_config/role_evidence_cache/{project}.json`` next to this package."""
    return (
        Path(__file__).resolve().parent.parent
        / "_00_config" / CACHE_DIRNAME
        / f"{(project or 'default').strip().lower()}.json"
    )


def normalize_api_path(api_path: str) -> str:
    """Canonical cache-key form of an API path (strip scheme/host, query,
    trailing slash; lowercase)."""
    path = str(api_path or "").strip().lower()
    path = re.sub(r"^[a-z][a-z0-9+.-]*://[^/]+", "", path)  # scheme://host
    path = path.split("?", 1)[0].split("#", 1)[0]
    return path.rstrip("/")


def cache_key(environment_id: Any, action: str, api_path: str) -> str:
    """``{environment_id}|{action}|{normalized api_path}`` (spec key triple)."""
    return (
        f"{str(environment_id or '').strip().lower()}"
        f"|{(action or '').strip().lower()}"
        f"|{normalize_api_path(api_path)}"
    )


def load_cache(project: str) -> Dict[str, Dict[str, Any]]:
    """Read the project's evidence cache ({} when missing/malformed)."""
    path = cache_path(project)
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.warning("[RoleTriage] cache read failed for %s: %s", path, exc)
        return {}
    return payload.get("entries") if isinstance(payload, dict) else {}


def store_cache_entry(
    project: str,
    environment_id: Any,
    action: str,
    api_path: str,
    role: str,
    evidence: List[Dict[str, Any]],
    confidence: str,
) -> None:
    """Write ONE confirmed cache entry (only callers with a confirmed finding
    reach this — high auto-confirms, medium via explicit human confirmation)."""
    path = cache_path(project)
    entries = load_cache(project)
    entries[cache_key(environment_id, action, api_path)] = {
        "role": str(role or ""),
        "evidence": evidence,
        "confidence": str(confidence),
        "confirmed_at": datetime.now().astimezone().isoformat(),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "project": project,
        "updated_at": datetime.now().astimezone().isoformat(),
        "entries": entries,
    }
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8",
    )
    logger.info(
        "[RoleTriage] cache stored key=%s role=%s confidence=%s (%s)",
        cache_key(environment_id, action, api_path), role, confidence, path,
    )


# ── Role vocabulary (source roles → environment account-role domain) ────────

# Semantic synonyms: source-role name (lowercased) → candidate environment
# role names, minimal-privilege order. The FIRST candidate present in the
# environment's AgentAccountSecret role domain is used.
ROLE_ALIAS: Dict[str, tuple] = {
    "superadmin": ("SuperAdmin",),
    "super_admin": ("SuperAdmin",),
    "platform_admin": ("SuperAdmin",),
    "platformadmin": ("SuperAdmin",),
    "superuser": ("SuperAdmin",),
    "root": ("SuperAdmin",),
    "owner": ("Admin",),
    "admin": ("Admin",),
    "administrator": ("Admin",),
    "workspace_admin": ("Admin",),
    "workspaceadmin": ("Admin",),
    "manager": ("Admin",),
    "member": ("PM",),
    "pm": ("PM",),
    "project_manager": ("PM",),
    "projectmanager": ("PM",),
    "user": ("PM",),
}

# Source-side privilege ranking for minimal-role selection (lower wins).
# Unknown roles sit between member and admin (they granted something explicit
# but their breadth is unknown — prefer known, clearly-limited roles first).
ROLE_PRIVILEGE_RANK: Dict[str, int] = {
    "member": 0, "pm": 0, "user": 0, "project_manager": 0,
    "viewer": 0, "guest": 0,
    "owner": 1, "admin": 2, "administrator": 2, "workspace_admin": 1,
    "manager": 2,
    "platform_admin": 3, "superadmin": 4, "super_admin": 4, "root": 4,
}
_UNKNOWN_ROLE_RANK = 1


def source_role_rank(role: str) -> int:
    return ROLE_PRIVILEGE_RANK.get((role or "").strip().lower(), _UNKNOWN_ROLE_RANK)


def map_to_role_domain(
    source_roles: Iterable[str], role_domain: Optional[Sequence[str]],
) -> tuple:
    """Pick the minimal-privilege source role whose alias exists in the domain.

    Returns ``(required_role, matched_source_role, domain_ok)`` where
    ``domain_ok`` is ``None`` when no domain was supplied (skip validation),
    ``True`` on a domain hit and ``False`` when nothing mapped into the domain.
    """
    domain_lower = {
        str(r or "").strip().lower() for r in (role_domain or []) if str(r or "").strip()
    }
    for source_role in sorted(set(source_roles or []), key=source_role_rank):
        for candidate in ROLE_ALIAS.get(source_role.strip().lower(), ()):
            if not domain_lower:
                # No domain supplied — return the canonical alias unchecked.
                return candidate, source_role, None
            if candidate.strip().lower() in domain_lower:
                return candidate, source_role, True
    return "", "", False if domain_lower else None


# ── Evidence scanning (pure text → evidence rows) ───────────────────────────

# Casbin-style policy row: `p, role, obj, act` (policy.csv / *.conf).
_POLICY_ROW_RE = re.compile(
    r"^\s*p\s*,\s*([\w\-*]+)\s*,\s*([\w\-*]+)\s*,\s*([\w\-*]+)\s*(?:#.*)?$",
    re.MULTILINE,
)
# Executable authorization call-sites: authz.require(auth, "obj", "act").
_REQUIRE_CALL_RE = re.compile(
    r"(?:^|\W)(?:authz|authorizer|self\._authz|permission|rbac)?\.?"
    r"require\s*\(\s*[\w.]+\s*,\s*[\"']([\w\-*]+)[\"']\s*,\s*[\"']([\w\-*]+)[\"']",
)
# Decorators / framework guards: @require_roles("x"), Depends(require_role(...))
_ROLE_GUARD_RE = re.compile(
    r"(?:@|Depends\(\s*)require[_a-z]*\s*\(\s*\[?\s*[\"']([\w\-*]+)[\"']",
)
# FE route guards / client-side permission checks.
_FE_GUARD_RE = re.compile(
    r"(RequireRole|RoleGuard|hasPermission\s*\(|canAccess\s*\(|role\s*===\s*[\"']([\w\-*]+)[\"'])",
)

_VERB_WRITE = {
    "create", "add", "new", "update", "upsert", "edit", "modify", "delete",
    "remove", "del", "import", "save", "submit", "write", "set", "assign",
    "approve", "revoke", "patch", "post", "put", "invite", "rename", "move",
    "toggle", "enable", "disable", "upload", "restore", "copy", "duplicate",
    "fill", "select", "type", "enter", "input", "check", "uncheck", "clear",
}
_VERB_READ = {
    "read", "get", "list", "view", "search", "verify", "fetch", "check",
    "export", "download", "open", "show", "detail",
}

# URL segment → canonical permission object synonyms (singular forms).
_OBJECT_SYNONYMS: Dict[str, str] = {
    "dictionaries": "config", "dictionary": "config", "configs": "config",
    "configuration": "config", "settings": "config", "preferences": "config",
    "users": "member", "members": "member", "teams": "team", "orgs": "org",
    "workspaces": "workspace", "shares": "share", "share": "share",
    "quotes": "quote", "deals": "deal", "analyses": "analysis",
    "jobs": "job", "costs": "cost", "cost": "cost",
}


def action_class(action: str) -> str:
    """Map a step/case action verb to the guard's action class (write/read)."""
    verb = (action or "").strip().lower()
    for word in re.split(r"[\s_\-/]+", verb):
        if word in _VERB_WRITE:
            return "write"
        if word in _VERB_READ:
            return "read"
    return "write"  # a failing interaction is a state change until proven read


def object_candidates(api_path: str, target: str = "") -> List[str]:
    """Permission-object tokens implied by the failing API path / UI target.

    Takes the first meaningful segment after ``/api/vN/`` (e.g.
    ``/api/v1/dictionaries/client`` → ``dictionaries``), singularizes it,
    applies :data:`_OBJECT_SYNONYMS`, and keeps both raw and canonical forms
    plus the ``target`` text tokens.
    """
    path = normalize_api_path(api_path)
    tokens: List[str] = []
    match = re.search(r"/api/v\d+/([A-Za-z][\w-]*)", path)
    if match:
        seg = match.group(1)
    elif path:
        seg = path.strip("/").split("/", 1)[0]
    else:
        seg = ""
    for raw in [seg] + [
        t for t in re.split(r"[\s_\-/]+", (target or "").strip().lower()) if t
    ]:
        if not raw or len(raw) < 3 or raw in ("api", "v1", "v2", "v3"):
            continue
        singulars = {raw}
        if raw.endswith("ies") and len(raw) > 4:  # dictionaries → dictionary
            singulars.add(raw[:-3] + "y")
        elif raw.endswith("s") and not raw.endswith("ss"):  # quotes → quote
            singulars.add(raw[:-1])
        for form in singulars:
            if form not in tokens:
                tokens.append(form)
            canon = _OBJECT_SYNONYMS.get(form) or _OBJECT_SYNONYMS.get(raw)
            if canon and canon not in tokens:
                tokens.append(canon)
    return tokens


def _evidence(kind: str, relpath: str, line_no: int, text: str) -> Dict[str, Any]:
    return {
        "file": relpath, "line": int(line_no), "kind": kind,
        "text": text.strip()[:240],
    }


def scan_permission_matrix(
    text: str, relpath: str, wanted_actions: Sequence[str],
    objects: Sequence[str],
) -> List[Dict[str, Any]]:
    """Policy-matrix rows (Casbin ``p, role, obj, act``) granting one of the
    wanted actions on one of the candidate objects (or wildcard)."""
    wanted = {a.lower() for a in wanted_actions}
    objs = {o.lower() for o in objects}
    rows: List[Dict[str, Any]] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("//"):
            continue
        m = _POLICY_ROW_RE.match(stripped)
        if not m:
            continue
        role, obj, act = (g.lower() for g in m.groups())
        if act not in wanted and act != "*":
            continue
        if obj not in objs and obj != "*":
            continue
        rows.append({
            "role": m.group(1), "obj": obj, "act": act,
            **_evidence("policy_row", relpath, line_no, line),
        })
    return rows


def scan_guard_calls(
    text: str, relpath: str, wanted_actions: Sequence[str],
    objects: Sequence[str],
) -> List[Dict[str, Any]]:
    """Executable guard call-sites (`require(auth, "obj", "act")`-style) that
    reference one of the candidate objects (action may differ from the
    wanted one when the router guard covers the object broadly)."""
    objs = {o.lower() for o in objects}
    wanted = {a.lower() for a in wanted_actions}
    hits: List[Dict[str, Any]] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith("#") or stripped.startswith("//"):
            continue
        m = _REQUIRE_CALL_RE.search(line)
        if m:
            obj, act = m.group(1).lower(), m.group(2).lower()
            if obj in objs or obj == "*":
                hits.append({
                    "obj": obj, "act": act,
                    "exact": act in wanted,
                    **_evidence("guard_call", relpath, line_no, line),
                })
                continue
        m = _ROLE_GUARD_RE.search(line)
        if m:
            hits.append({
                "obj": "", "act": m.group(1).lower(), "exact": False,
                **_evidence("role_guard", relpath, line_no, line),
            })
    return hits


def scan_comment_hints(
    text: str, relpath: str, objects: Sequence[str],
) -> List[Dict[str, Any]]:
    """Comment lines mentioning an object together with a role word — the
    config/comment corroboration tier (medium at best)."""
    objs = {o.lower() for o in objects}
    role_word = re.compile(
        r"\b(admins?|owners?|members?|superadmins?|platform[_ ]admins?|pm)\b",
        re.IGNORECASE,
    )
    hits: List[Dict[str, Any]] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not (stripped.startswith("#") or stripped.startswith("//")):
            continue
        low = stripped.lower()
        if any(o in low for o in objs) and role_word.search(stripped):
            hits.append(_evidence("comment", relpath, line_no, stripped))
    return hits


def scan_fe_guards(text: str, relpath: str) -> List[Dict[str, Any]]:
    """FE route-guard / permission-check hits (corroboration tier)."""
    hits: List[Dict[str, Any]] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        if _FE_GUARD_RE.search(line):
            hits.append(_evidence("fe_guard", relpath, line_no, line))
    return hits


# ── Source-tree discovery ────────────────────────────────────────────────────

# Scan these file types (source code + role configs, skip build output).
_SCAN_SUFFIXES = {".py", ".ts", ".tsx", ".js", ".jsx", ".csv", ".conf", ".json"}
_SKIP_DIRS = {
    "node_modules", ".git", "dist", "build", ".venv", "__pycache__",
    ".pytest_cache", "alembic", "target", "coverage",
}
_MAX_FILE_BYTES = 400_000  # skip generated blobs


def resolve_source_root(project: str, source_root: Optional[str] = None) -> Optional[Path]:
    """Locate the TARGET APP's source root.

    Order: explicit ``source_root`` argument → ``ROLE_TRIAGE_SOURCE_ROOT`` env
    var → walk up from the project config's ``be_src_path`` (dealforce:
    ``.../DealForce/apps/api/src/dealforce/api/routers`` → the DealForce repo
    root that also contains ``packages/``) → ``None``.
    """
    if source_root:
        return Path(source_root)
    env = os.environ.get("ROLE_TRIAGE_SOURCE_ROOT", "")
    if env:
        return Path(env)
    try:
        from semantic_harness._00_config.project_config import ProjectConfig
        cfg = ProjectConfig.load(project)
        be = Path(cfg.be_src_path)
        parents = [be, *be.parents]
        # Pass 1: monorepo root containing both apps/ and packages/ wins.
        for parent in parents:
            if (parent / "apps").is_dir() and (parent / "packages").is_dir():
                return parent
        # Pass 2: repo named like the SUT (e.g. .../src/dealforce) — prefer
        # the TOPMOST match so we don't stop at an inner package dir.
        for parent in reversed(parents):
            if parent.name.lower() in ("dealforce", "dealforcetest"):
                return parent
    except Exception as exc:  # noqa: BLE001 — config problems are non-fatal
        logger.warning(
            "[RoleTriage] source-root resolution via project config failed: %s",
            exc,
        )
    return None


def iter_source_files(root: Optional[Path]) -> Iterable[tuple]:
    """Yield ``(abs_path, rel_path, text)`` for scannable source files."""
    if root is None or not root.is_dir():
        return []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in _SCAN_SUFFIXES:
            continue
        if any(part in _SKIP_DIRS for part in path.parts):
            continue
        try:
            if path.stat().st_size > _MAX_FILE_BYTES:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            logger.warning("[RoleTriage] skip unreadable %s: %s", path, exc)
            continue
        rel = str(path.relative_to(root)).replace("\\", "/")
        yield path, rel, text


# ── Role domain (AgentAccountSecret, read-only) ──────────────────────────────

def fetch_role_domain(environment_id: Any, conn=None) -> List[str]:
    """Distinct non-empty ``AgentAccountSecret.RoleId`` values of the
    environment (the role domain the C# priority-2 account match uses).
    Read-only; returns [] when no connection/env is available."""
    if not environment_id:
        return []
    owned = conn is None
    try:
        if owned:
            from semantic_harness._90_pipeline import case_importer
            if not case_importer.DEFAULT_CONN_STR:
                logger.warning(
                    "[RoleTriage] HARNESS_DB_CONN_STR unset — role domain "
                    "unavailable (pass role_domain= to skip DB access)",
                )
                return []
            conn = case_importer._get_connection(case_importer.DEFAULT_CONN_STR)
        cursor = conn.cursor()
        from semantic_harness._90_pipeline import case_importer as _ci
        _ci._execute(
            cursor,
            "SELECT DISTINCT RoleId FROM AgentAccountSecret "
            "WHERE BaseIsDelete = 0 AND EnvironmentId = %s "
            "AND RoleId IS NOT NULL AND RoleId <> ''",
            (int(str(environment_id).strip()),),
            conn,
        )
        return [str(r[0] or "").strip() for r in cursor.fetchall() if r[0]]
    except Exception as exc:  # noqa: BLE001 — domain lookup is best-effort
        logger.warning("[RoleTriage] role-domain lookup failed: %s", exc)
        return []
    finally:
        if owned:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass


# ── Core triage ──────────────────────────────────────────────────────────────

@dataclass
class RoleTriage:
    """Skill output: {required_role, evidence(文件:行), confidence}."""

    required_role: str = ""
    confidence: str = "low"  # high | medium | low
    evidence: List[Dict[str, Any]] = field(default_factory=list)
    source_roles: List[str] = field(default_factory=list)
    matched_source_role: str = ""
    role_domain: List[str] = field(default_factory=list)
    domain_ok: Optional[bool] = None
    cache_hit: bool = False
    action: str = ""
    api_path: str = ""
    reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "required_role": self.required_role,
            "confidence": self.confidence,
            "evidence": self.evidence,
            "source_roles": self.source_roles,
            "matched_source_role": self.matched_source_role,
            "role_domain": self.role_domain,
            "domain_ok": self.domain_ok,
            "cache_hit": self.cache_hit,
            "action": self.action,
            "api_path": self.api_path,
            "reason": self.reason,
        }


def _scan_sources(
    project: str, source_root: Optional[str], action_classes: Sequence[str],
    objects: Sequence[str],
) -> Dict[str, List[Dict[str, Any]]]:
    """One pass over the SUT source tree → guard/matrix/comment/FE evidence."""
    matrix: List[Dict[str, Any]] = []
    guards: List[Dict[str, Any]] = []
    comments: List[Dict[str, Any]] = []
    fe: List[Dict[str, Any]] = []
    scanned = 0
    for _path, rel, text in iter_source_files(resolve_source_root(project, source_root)):
        scanned += 1
        rows = scan_permission_matrix(text, rel, action_classes, objects)
        if rows:
            matrix.extend(rows)
        calls = scan_guard_calls(text, rel, action_classes, objects)
        if calls:
            guards.extend(calls)
        hints = scan_comment_hints(text, rel, objects)
        if hints:
            comments.extend(hints)
        if rel.lower().endswith((".ts", ".tsx", ".js", ".jsx")):
            fe_hits = scan_fe_guards(text, rel)
            if fe_hits:
                fe.extend(fe_hits)
    logger.info(
        "[RoleTriage] scanned %d file(s) — policy_rows=%d guard_calls=%d "
        "comments=%d fe_guards=%d", scanned, len(matrix), len(guards),
        len(comments), len(fe),
    )
    return {"policy_rows": matrix, "guard_calls": guards, "comments": comments, "fe": fe}


def triage_permission_failure(
    project: str,
    action: str = "",
    api_path: str = "",
    target: str = "",
    environment_id: Any = "",
    role_domain: Optional[Sequence[str]] = None,
    source_root: Optional[str] = None,
    use_cache: bool = True,
    confirm: bool = False,
    conn=None,
) -> RoleTriage:
    """Forensic triage of one permission-denied step (see module docstring).

    Args:
        project: Project name (selects the SUT source root + cache file).
        action: The failing step's action verb (default: derived write).
        api_path: API path the step hit (empty → match by target text only).
        target: UI target / page label (optional second matcher).
        environment_id: Backend EnvironmentId (cache key + role domain lookup).
        role_domain: Explicit AgentAccountSecret role set (skips the DB).
        source_root: SUT source root override.
        use_cache: Consult/store the confirmed-evidence cache.
        confirm: Human confirmation (CLI) — cache a medium finding as
            confirmed so future hits return high.
        conn: Injected read-only DB connection (tests).

    Returns:
        :class:`RoleTriage` (``confidence`` high|medium|low; ``required_role``
        empty on low when no evidence names a role).
    """
    action = (action or "write").strip().lower()
    act_class = action_class(action)
    objects = object_candidates(api_path, target)
    wanted_actions = [act_class, "*"]

    # ── Cache first (confirmed entries return high without a re-scan) ────
    # runtime_disconfirmed entries (live-probe/batch evidence contradicting
    # the cached static finding) are NOT served from cache: runtime evidence
    # outranks static policy analysis, so a stale "writable" answer here
    # would misroute every later 403 forensics. Fall through to a fresh scan
    # and force the result low below (remodel-p2-edit-and-close-fail-ledger
    # Task 3, DictionaryPage 2026-09-11).
    disconfirmed_entry = None
    if use_cache:
        entry = load_cache(project).get(
            cache_key(environment_id, action, api_path)
        )
        if entry and entry.get("confirmed_at"):
            if not entry.get("runtime_disconfirmed"):
                return RoleTriage(
                    required_role=str(entry.get("role") or ""),
                    confidence="high",
                    evidence=list(entry.get("evidence") or []),
                    role_domain=list(role_domain or []),
                    domain_ok=True,
                    cache_hit=True,
                    action=action, api_path=api_path,
                    reason="confirmed cache hit (previous finding reused)",
                )
            disconfirmed_entry = entry

    triage = RoleTriage(action=action, api_path=api_path)
    if not objects:
        triage.reason = (
            "no permission-object could be derived from the failing step "
            "(no api_path/target) — needs human triage"
        )
        return triage

    scans = _scan_sources(project, source_root, wanted_actions, objects)
    matrix_rows = scans["policy_rows"]
    guard_calls = scans["guard_calls"]
    exact_guards = [g for g in guard_calls if g.get("exact")]

    triage.evidence = (
        [r for r in matrix_rows if r.get("kind")] [:6]
        + [g for g in guard_calls if g.get("kind")][:6]
        + scans["comments"][:4]
        + scans["fe"][:4]
    )
    triage.source_roles = sorted({r["role"] for r in matrix_rows}, key=source_role_rank)

    # ── Confidence tier 1: explicit guard + matrix row = high ────────────
    has_explicit_guard = bool(exact_guards or guard_calls)
    has_matrix_role = bool(matrix_rows)
    if has_explicit_guard and has_matrix_role:
        triage.confidence = "high"
        triage.reason = "explicit source guard + permission-matrix row"
    elif has_explicit_guard or has_matrix_role:
        triage.confidence = "medium"
        triage.reason = (
            "guard call-site found without a matching matrix row"
            if has_explicit_guard
            else "permission-matrix row found without an executable guard call"
        )
    elif scans["comments"] or scans["fe"]:
        triage.confidence = "medium"
        triage.reason = "only comment/FE corroboration (no executable guard)"
    else:
        triage.confidence = "low"
        triage.reason = "no RBAC evidence in the SUT source"

    # ── Role mapping + domain validation (domain miss → forced low) ──────
    if role_domain is None and environment_id:
        role_domain = fetch_role_domain(environment_id, conn=conn)
    triage.role_domain = [str(r) for r in (role_domain or [])]
    if triage.source_roles:
        required, matched, domain_ok = map_to_role_domain(
            triage.source_roles, role_domain,
        )
        triage.matched_source_role = matched
        triage.domain_ok = domain_ok
        if required:
            triage.required_role = required
            if domain_ok is False:
                triage.required_role = ""
                triage.confidence = "low"
                triage.reason = (
                    f"derived role(s) {triage.source_roles} do not map into "
                    f"the environment role domain {triage.role_domain} — "
                    "needs_human (spec: 角色 ∉ 角色域 → 强制 low)"
                )
        elif domain_ok is False:
            triage.confidence = "low"
            triage.reason = (
                f"granting role(s) {triage.source_roles} map to no role in "
                f"the environment domain {triage.role_domain}"
            )
    elif triage.confidence == "high":
        # Guard evidence without any role name → cannot fill a RoleId.
        triage.confidence = "medium"
        triage.reason = (
            "explicit guard found but no source role names it — "
            "cannot derive a RoleId automatically"
        )

    # ── Runtime-disconfirmed cache: static confidence is not creditable ──
    # A fresh re-scan of the SUT source would re-derive the same static
    # "writable" answer the runtime already disproved — force low (and low is
    # never cached, so the disconfirmation marker also survives the auto-
    # store path below instead of being overwritten).
    if disconfirmed_entry is not None:
        dis = disconfirmed_entry.get("runtime_disconfirmed")
        summary = (
            str(dis.get("summary") or dis.get("date") or "")
            if isinstance(dis, dict) else str(dis or "")
        )
        triage.confidence = "low"
        triage.reason = (
            "static RBAC evidence contradicted by runtime: the cached "
            "finding for this key was RUNTIME-DISCONFIRMED ("
            + (summary or "see role_evidence_cache")[:200] + ") — "
            "needs_human (runtime evidence outranks static policy analysis)"
        )

    # ── Cache writes: confirmed findings ONLY (high = auto-confirm; medium
    #    via explicit human --confirm). low is never cached. ────────────────
    if use_cache and triage.required_role:
        if triage.confidence == "high":
            store_cache_entry(
                project, environment_id, action, api_path,
                triage.required_role, triage.evidence, "high",
            )
        elif triage.confidence == "medium" and confirm:
            store_cache_entry(
                project, environment_id, action, api_path,
                triage.required_role, triage.evidence, "medium",
            )
    return triage


# ── CLI ──────────────────────────────────────────────────────────────────────

def main() -> int:
    """CLI entry (see module docstring)."""
    parser = argparse.ArgumentParser(
        description="role-permission-triage — read the TARGET APP source's "
                    "RBAC guards and output the minimal required role + "
                    "evidence (文件:行) + confidence for a permission-denied "
                    "step.",
    )
    parser.add_argument("--project", default="dealforce",
                        help="Project name (default: dealforce)")
    parser.add_argument("--action", default="write",
                        help="Failing step's action verb (default: write)")
    parser.add_argument("--api-path", default="",
                        help="API path the failing step hit, e.g. "
                             "/api/v1/dictionaries/client")
    parser.add_argument("--target", default="",
                        help="UI target / page label (optional)")
    parser.add_argument("--environment-id", default="",
                        help="Backend EnvironmentId (cache key + role-domain "
                             "lookup; dealforce: 1013449654450266112)")
    parser.add_argument("--source-root", default="",
                        help="SUT source root override")
    parser.add_argument("--no-cache", action="store_true",
                        help="Skip cache read/write (fresh scan)")
    parser.add_argument("--confirm", action="store_true",
                        help="Human-confirm a medium finding (writes the "
                             "cache entry; future hits return high)")
    parser.add_argument("--role-domain", nargs="*", default=None,
                        help="Explicit role domain (skips the DB lookup)")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8")

    triage = triage_permission_failure(
        args.project,
        action=args.action,
        api_path=args.api_path,
        target=args.target,
        environment_id=args.environment_id,
        role_domain=args.role_domain,
        source_root=args.source_root or None,
        use_cache=not args.no_cache,
        confirm=args.confirm,
    )
    print(json.dumps(triage.to_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
