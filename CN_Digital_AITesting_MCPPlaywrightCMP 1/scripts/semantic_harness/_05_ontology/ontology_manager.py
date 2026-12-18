"""Ontology manager — Phase 1 (replaces ontology_loader.py).

Adds analysis + generation capabilities on top of the original loader:
  - `analyze_and_generate()` orchestrates cross-object flow detection from
    three sources (route_param, foreign_key, navigation_chain), merges with
    the existing ontology (preserving user-edited `# manual` entries), and
    writes back `ontology.yaml` + `triples.json`.
  - Incremental mode: scans fe_src_path (*.tsx/*.ts/*.jsx/*.js) + be_src_path
    (*.cs), takes max(mtime) as `source_aggregated_mtime`. If
    `ontology.yaml.mtime > source_aggregated_mtime` → skip analysis. Use
    `force_reanalyze: true` in the YAML header to override.
  - Merge logic: user-edited entries marked with `# manual` comment in YAML
    are preserved; auto-generated entries are updated.

Backward compatibility:
  - `load_ontology()`, `save_ontology()`, `ontology_yaml_path()` are
    re-exported here and remain available via the `ontology_loader.py` shim.
  - The original `load()` workflow (Mode 3 YAML file input) is unchanged.

Per spec Phase 1 Task 1.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    import yaml
except ImportError:  # pragma: no cover - PyYAML is a project dependency
    yaml = None  # type: ignore

from semantic_harness._00_config.permission_matrix import (
    PageCapability,
    PermissionMatrix,
    WRITE_VERBS,
    aggregate_flow_verdict,
    derive_flow_verdict,
    load_matrix,
)
from semantic_harness._05_ontology.ontology_inference import (
    _collect_page_names,
    _default_core_flows,
    _default_test_data_naming,
    _detect_core_flows_from_buttons,
    _detect_foreign_key_relationships,
    _detect_navigation_chain_relationships,
    _detect_route_param_relationships,
    _infer_entities,
    _infer_page_dependencies,
    merge_cross_object_flows,
)
from semantic_harness._05_ontology.ontology_schema import (
    CrossObjectFlow,
    EntityHierarchy,
    Ontology,
    PageRuntimeStates,
    RuntimeState,
)

logger = logging.getLogger(__name__)


# ── Path resolution (preserved from ontology_loader.py) ───────────────────

def _default_config_dir() -> Path:
    """Return the default config/scan_profiles directory.

    Resolves relative to this file:
      scripts/semantic_harness/_05_ontology/ontology_manager.py
      → ../../../../config/scan_profiles/
    """
    here = Path(__file__).resolve().parent  # .../_05_ontology
    cmp_root = here.parent.parent.parent  # → CMP repo root
    return cmp_root / "config" / "scan_profiles"


def ontology_yaml_path(project_name: str, config_dir: Optional[str] = None) -> Path:
    """Return the expected ontology.yaml path for a project.

    Args:
        project_name: e.g., "testing_coworker" or "Testing Coworker"
            (display names are normalized to slug form: lowercase + spaces→underscores)
        config_dir: override scan_profiles directory (None = auto-detect)

    Returns:
        Path to `<config_dir>/<project>.ontology.yaml`
    """
    # Normalize project name to slug form so display names like
    # "Testing Coworker" map to the same file as "testing_coworker".
    # Existing slug names (oneforma/flow/ups) are unchanged by this transform.
    slug = project_name.strip().lower().replace(" ", "_")
    base = Path(config_dir) if config_dir else _default_config_dir()
    return base / f"{slug}.ontology.yaml"


# ── Load / Save (preserved from ontology_loader.py) ───────────────────────

def load_ontology(
    project_name: str, config_dir: Optional[str] = None
) -> Optional[Ontology]:
    """Load and validate a project's ontology.yaml.

    Args:
        project_name: e.g., "testing_coworker"
        config_dir: override scan_profiles directory (None = auto-detect)

    Returns:
        Ontology object if file exists and validates, None otherwise.

    Degradation behavior (per spec):
        - File absent → return None (caller should run analyze_and_generate)
        - Schema invalid → log ERROR, return None (pipeline continues degraded)
        - YAML parse error → log ERROR, return None
    """
    path = ontology_yaml_path(project_name, config_dir)

    if not path.exists():
        logger.debug("Ontology file not found: %s (degraded mode)", path)
        return None

    if yaml is None:
        logger.error(
            "PyYAML not installed — cannot load ontology %s. "
            "Run: pip install pyyaml",
            path,
        )
        return None

    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        logger.error("YAML parse error in %s: %s", path, exc)
        return None

    if raw is None:
        # Empty YAML file — treat as absent (degraded mode)
        logger.warning("Ontology file is empty: %s (degraded mode)", path)
        return None

    if not isinstance(raw, dict):
        logger.error(
            "Ontology file %s must be a YAML mapping at top level, got %s",
            path,
            type(raw).__name__,
        )
        return None

    # Ensure project name is set (use filename if not in YAML)
    if "project" not in raw:
        raw["project"] = project_name

    try:
        return Ontology.model_validate(raw)
    except Exception as exc:  # pydantic.ValidationError + any other
        logger.error(
            "Ontology schema validation failed for %s: %s. "
            "Pipeline will run in degraded mode (inferred ontology).",
            path,
            exc,
        )
        return None


def save_ontology(ontology: Ontology, config_dir: Optional[str] = None) -> Path:
    """Persist an Ontology to `<config_dir>/<project>.ontology.yaml`.

    Used by the backend API (POST /api/ontology/save) and Mode 1/2 UI export.
    Validates via Pydantic on construction (ontology is already an Ontology
    instance), so this only serializes.

    Args:
        ontology: validated Ontology object
        config_dir: override scan_profiles directory (None = auto-detect)

    Returns:
        Path to the written file.
    """
    if yaml is None:
        raise ImportError("PyYAML not installed. Run: pip install pyyaml")

    path = ontology_yaml_path(ontology.project, config_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = ontology.model_dump(mode="json")
    content = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    path.write_text(content, encoding="utf-8")
    logger.info("Ontology saved to %s", path)

    # spec: harness-business-content-persist-to-db Task 9
    # Mirror the canonical ontology.yaml content into HarnessCanonicalFileEntity
    # so the executor / harness pipeline on other machines can read the promoted
    # content from DB (cross-machine visibility). Non-blocking — DB write
    # failure does NOT prevent the local yaml from being written. The next
    # harness pipeline run will retry the DB write.
    try:
        from semantic_harness._00_common.quarantine_manager import (
            _upsert_canonical_file_to_db,
        )
        _upsert_canonical_file_to_db(
            canonical_file=str(path.name),
            content=content,
            source="rule",
        )
    except Exception as db_exc:  # noqa: BLE001 — non-blocking
        logger.warning(
            "[Task9-ontology] DB mirror of ontology.yaml FAILED (non-blocking) "
            "— project=%s, path=%s, error=%s. Local yaml is still written; "
            "pipeline NOT blocked.",
            ontology.project, path, db_exc,
        )
    return path


# ── Write-permission matrix mounting (Phase P0, build-permission-matrix-p0) ──
#
# The ontology optionally references the account write-permission matrix via
# the top-level `write_permissions_ref` YAML key. At LOAD time the referenced
# matrix is validated and inlined into the API payload as a `write_permissions`
# section (payload only); at SAVE time the reference string round-trips but the
# matrix content is never written back into the YAML (probes own the matrix
# file; LLM/human curation owns the YAML — the two change rhythms stay isolated).

# Harness config root: scripts/semantic_harness/_00_config — the primary base
# for resolving `write_permissions_ref` paths.
_CONFIG_ROOT = Path(__file__).resolve().parent.parent / "_00_config"

# The "unknown" fallback when a page cannot be matched to any matrix cell.
# Kept in sync with MatrixState.UNKNOWN by construction (matrix schema).
_UNKNOWN_CAPABILITY = "unknown"


def _resolve_matrix_ref_path(ref: str, yaml_dir: Path) -> Optional[Path]:
    """Resolve a ``write_permissions_ref`` value to an existing matrix file.

    Priority (first EXISTING candidate wins — an absolute ref is unambiguous
    and cannot collide with the relative bases, so the order below is
    equivalent to: config-root-relative → absolute → YAML-dir-relative):
      1. absolute path, when the ref is absolute;
      2. relative to the harness config root (``_CONFIG_ROOT``) — the
         documented form, e.g. ``permission_matrix/data/dealforce.json``;
      3. relative to the ontology YAML file's own directory (tolerated for
         hand-authored ontologies that ship the matrix next to them).

    Returns None when no candidate exists (caller emits exactly one warning).
    """
    ref_path = Path(ref)
    candidates: List[Path] = []
    if ref_path.is_absolute():
        candidates.append(ref_path)
    else:
        candidates.append(_CONFIG_ROOT / ref_path)
        candidates.append(yaml_dir / ref_path)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def _index_matrix_pages(matrix: PermissionMatrix) -> Dict[str, PageCapability]:
    """Lowercase page-name index of the matrix cells (O(1) lookup)."""
    return {cell.page.lower(): cell for cell in matrix.pages}


def _match_matrix_cell(
    index: Dict[str, PageCapability], name: str
) -> Optional[PageCapability]:
    """Match an ontology page/entity name to a matrix cell.

    Ontology core_flows reference entity-style page names ("Reference") while
    the matrix keys census page names ("ReferencePage"). Tries, in order:
    exact name (case-insensitive), then name + "Page", then name + "View".
    Returns None when nothing matches (callers treat that as "unknown").
    """
    key = str(name or "").strip().lower()
    if not key:
        return None
    for candidate in (key, key + "page", key + "view"):
        cell = index.get(candidate)
        if cell is not None:
            return cell
    return None


def _derive_write_action(*texts: Optional[str]) -> Optional[str]:
    """Best-effort WRITE_VERBS lookup across flow name/entity/page texts.

    Whole-token match first ("Create Reference" → "create"), then substring
    match for verbs of 4+ letters ("CreateDealInput" → "create"). The short
    verbs "add"/"remove" only match as whole tokens to avoid 'address'-style
    false positives. Returns None when no write verb can be derived — callers
    then report verdict "n/a" with a note (never invent a write action).
    """
    for text in texts:
        lowered = str(text or "").strip().lower()
        if not lowered:
            continue
        for token in re.split(r"[^a-z0-9]+", lowered):
            if token in WRITE_VERBS:
                return token
        for verb in sorted(
            (v for v in WRITE_VERBS if len(v) >= 4), key=len, reverse=True
        ):
            if verb in lowered:
                return verb
    return None


def build_write_permissions_section(
    ontology: Ontology, config_dir: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """Build the inline ``write_permissions`` payload section for an ontology.

    Loads the matrix referenced by ``ontology.write_permissions_ref`` and
    derives DISPLAY-ONLY flow-level write verdicts (never a gate or generation
    input in P0). Section shape:

      {
        "version": ..., "generated_at": ..., "accounts": {...},
        "pages":   [{"page", "state", "evidence"}, ...],
        "flow_verdicts":
            [{"flow", "entity", "action", "page", "capability",
              "verdict", ("notes")}, ...]              # one per core_flow
        "cross_flow_verdicts":
            [{"flow", "steps": [{"page", "action", "capability",
              "verdict", ("notes")}, ...], "aggregate"}, ...]
      }

    Derivation (real ontology keys: core_flows carry name/pages/entity/action;
    cross_object_flows carry id/parent_entity/child_entity/parent_page/
    child_page):
      - action: the explicit core_flow ``action`` key (CoreFlowAction literal)
        wins; otherwise derived best-effort from the flow name / entity /
        pages (cross-object flows: child entity → parent entity → flow id).
        Nothing derivable → verdict "n/a" + explanatory note.
      - page: core_flow ``pages`` (then entity) matched against the matrix via
        _match_matrix_cell; cross-object steps use parent_page/child_page,
        falling back to the entity names. Unmatched → capability "unknown".
      - cross-object flows are listed only when at least one step derives a
        write verdict ("has write steps"); a step with no derivable write
        action contributes verdict "n/a" + note to the chips.
      - aggregate: aggregate_flow_verdict (most severe wins).

    Resolution contract (spec "Ontology 挂载引用"):
      - ref absent → None SILENTLY (projects without a matrix are normal);
      - ref set but no candidate file exists → None + exactly ONE warning
        from THIS module;
      - ref resolves to a corrupt/schema-invalid file → None (the single
        warning is emitted by permission_matrix.loader — do NOT add a second).
    """
    ref = str(getattr(ontology, "write_permissions_ref", None) or "").strip()
    if not ref:
        return None  # normal case — no matrix mounted, payload omits the section

    yaml_dir = Path(config_dir) if config_dir else _default_config_dir()
    matrix_path = _resolve_matrix_ref_path(ref, yaml_dir)
    if matrix_path is None:
        logger.warning(
            "[ontology] write_permissions_ref %r does not resolve to an existing "
            "file (tried config root %s, then YAML dir %s) — payload omits "
            "write_permissions",
            ref, _CONFIG_ROOT, yaml_dir,
        )
        return None
    # load_matrix resolves <config_root>/<slug>.json, so pass the referenced
    # file's parent directory as config_root and its stem as the slug — this
    # loads exactly the referenced file regardless of its name.
    matrix = load_matrix(matrix_path.stem, config_root=matrix_path.parent)
    if matrix is None:
        # File exists but is unreadable / not valid JSON / schema-invalid:
        # permission_matrix.loader already logged the single warning.
        return None

    pages_section: List[Dict[str, Any]] = [
        {
            "page": cell.page,
            "state": cell.capability.value,
            "evidence": cell.evidence.model_dump(mode="json")
            if cell.evidence
            else None,
        }
        for cell in matrix.pages
    ]

    index = _index_matrix_pages(matrix)

    flow_verdicts: List[Dict[str, Any]] = []
    for flow in ontology.core_flows:
        action = str(getattr(flow, "action", None) or "").strip().lower() or None
        notes: Optional[str] = None
        if action is None:
            action = _derive_write_action(
                flow.name, flow.entity, *(flow.pages or [])
            )
            if action is not None:
                notes = (
                    "no explicit action key — write verb "
                    f"'{action}' derived from flow name/entity/pages"
                )
            else:
                notes = "no write action derivable from flow fields — verdict n/a"
        cell: Optional[PageCapability] = None
        for candidate in list(flow.pages or []) + [flow.entity or ""]:
            cell = _match_matrix_cell(index, candidate)
            if cell is not None:
                break
        raw_page = flow.pages[0] if flow.pages else (flow.entity or "")
        capability = cell.capability.value if cell is not None else _UNKNOWN_CAPABILITY
        entry: Dict[str, Any] = {
            "flow": flow.name,
            "entity": flow.entity or "",
            "action": action or "",
            "page": cell.page if cell is not None else raw_page,
            "capability": capability,
            "verdict": derive_flow_verdict(capability, action or ""),
        }
        if notes:
            entry["notes"] = notes
        flow_verdicts.append(entry)

    cross_flow_verdicts: List[Dict[str, Any]] = []
    for cof in ontology.cross_object_flows:
        steps: List[Dict[str, Any]] = []
        for page_name, entity_name in (
            (cof.parent_page, cof.parent_entity),
            (cof.child_page, cof.child_entity),
        ):
            if not str(page_name or "").strip() and not str(entity_name or "").strip():
                continue
            step_cell = _match_matrix_cell(index, page_name or entity_name)
            step_action = _derive_write_action(entity_name, page_name, cof.id)
            step_capability = (
                step_cell.capability.value
                if step_cell is not None
                else _UNKNOWN_CAPABILITY
            )
            step: Dict[str, Any] = {
                "page": step_cell.page if step_cell is not None
                else (page_name or entity_name),
                "action": step_action or "",
                "capability": step_capability,
                "verdict": derive_flow_verdict(step_capability, step_action or ""),
            }
            if step_action is None:
                step["notes"] = (
                    "no write action derivable from entity/page fields — "
                    "verdict n/a"
                )
            steps.append(step)
        if not any(step["verdict"] != "n/a" for step in steps):
            continue  # no derivable write steps — flow carries no write semantics
        cross_flow_verdicts.append({
            "flow": cof.id,
            "steps": steps,
            "aggregate": aggregate_flow_verdict([s["verdict"] for s in steps]),
        })

    return {
        "version": matrix.version,
        "generated_at": matrix.generated_at,
        "accounts": dict(matrix.accounts),
        "pages": pages_section,
        "flow_verdicts": flow_verdicts,
        "cross_flow_verdicts": cross_flow_verdicts,
        # v2 (role-aware-case-execution-matrix-v2 §6): role × page cells +
        # pending-evidence entries for the OntologyBrowser role-matrix tab.
        # Display only — the seed file stays the single source of truth.
        "role_capabilities": [
            {
                "role": cell.role,
                "page": cell.page,
                "capability": cell.capability.value,
                "pending_confirmation": cell.pending_confirmation,
                "evidence": cell.evidence.model_dump(mode="json")
                if cell.evidence
                else None,
            }
            for cell in matrix.role_capabilities
        ],
        "needs_role_evidence": [
            {
                "page": entry.page,
                "action": entry.action or "",
                "reason": entry.reason,
                "first_seen": entry.first_seen or "",
                "last_seen": entry.last_seen or "",
            }
            for entry in matrix.needs_role_evidence
        ],
    }


def ontology_full_payload(ontology: Ontology) -> Dict[str, Any]:
    """Assemble the full ontology API payload (single payload-assembly point).

    The persisted field dump (including ``write_permissions_ref``) plus the
    COMPUTED ``write_permissions`` section, inlined only when the referenced
    matrix resolves. The section exists in the payload ONLY — it is never
    persisted back into the ontology YAML (save serializes the Pydantic model,
    which has no write_permissions field).
    """
    try:
        payload = ontology.model_dump(mode="json", exclude_none=True)
    except AttributeError:  # Pydantic v1 fallback
        payload = ontology.dict(exclude_none=True)
    section = build_write_permissions_section(ontology)
    if section is not None:
        payload["write_permissions"] = section
    return payload


# ── Incremental mode helpers ──────────────────────────────────────────────

# File extensions to scan for incremental mode mtime aggregation.
_FE_EXTENSIONS = ("*.tsx", "*.ts", "*.jsx", "*.js")
_BE_EXTENSIONS = ("*.cs", "*.py")  # C# controllers + Python FastAPI routers


def _scan_source_mtime(
    src_path: Path,
    extensions: Tuple[str, ...],
    *,
    skip_dirs: Tuple[str, ...] = ("node_modules", "obj", "bin", ".git"),
) -> float:
    """Return the max mtime of all matching files under src_path.

    Args:
        src_path: source directory to scan
        extensions: glob patterns to match (e.g., ("*.tsx", "*.ts"))
        skip_dirs: directory names to skip (e.g., node_modules, obj)

    Returns:
        Max mtime as a Unix timestamp (float). 0.0 if no files match or
        the directory does not exist.
    """
    if not src_path.exists():
        return 0.0

    max_mtime: float = 0.0
    for pattern in extensions:
        for src_file in src_path.rglob(pattern):
            # Skip files inside any of the skip_dirs
            if any(skip in src_file.parts for skip in skip_dirs):
                continue
            try:
                mtime = src_file.stat().st_mtime
                if mtime > max_mtime:
                    max_mtime = mtime
            except OSError:
                continue
    return max_mtime


def _compute_source_aggregated_mtime(
    fe_src_path: Optional[Path],
    be_src_path: Optional[Path],
) -> float:
    """Compute the aggregated max mtime across FE + BE source files.

    Scans fe_src_path for *.tsx/*.ts/*.jsx/*.js and be_src_path for *.cs,
    returns the max mtime across both. Used by incremental mode to decide
    whether re-analysis is needed.

    Args:
        fe_src_path: frontend source root (None → skip)
        be_src_path: backend source root (None → skip)

    Returns:
        Max mtime as Unix timestamp (float). 0.0 if both are None or empty.
    """
    fe_mtime = _scan_source_mtime(fe_src_path, _FE_EXTENSIONS) if fe_src_path else 0.0
    be_mtime = _scan_source_mtime(be_src_path, _BE_EXTENSIONS) if be_src_path else 0.0
    return max(fe_mtime, be_mtime)


def _read_yaml_header(raw_yaml_text: str) -> Dict[str, Any]:
    """Extract the YAML header (top-level scalar keys) for force_reanalyze check.

    Looks for `force_reanalyze: true` at the top level of the YAML. Returns
    a dict with parsed top-level scalar keys. This is a lightweight parse —
    it only reads top-level scalar key:value pairs, not nested structures.

    Args:
        raw_yaml_text: raw YAML file content

    Returns:
        Dict of top-level scalar keys. Empty if parse fails.
    """
    header: Dict[str, Any] = {}
    # Match top-level `key: value` pairs (no leading whitespace, simple scalars)
    for m in re.finditer(r"^(\w+)\s*:\s*(\S.+?)\s*$", raw_yaml_text, re.MULTILINE):
        key = m.group(1)
        value = m.group(2).strip()
        # Parse simple boolean / string values
        if value.lower() in ("true", "false"):
            header[key] = value.lower() == "true"
        else:
            header[key] = value
    return header


def _should_skip_analysis(
    ontology_path: Path,
    source_aggregated_mtime: float,
    raw_yaml_text: Optional[str] = None,
) -> bool:
    """Decide whether to skip analysis based on mtime + force_reanalyze flag.

    Skip conditions (per spec Task 1.3):
      1. `force_reanalyze: true` in YAML header → NEVER skip (always re-analyze)
      2. ontology.yaml.mtime > source_aggregated_mtime → skip (ontology is fresh)
      3. ontology.yaml does not exist → never skip (must analyze)

    Args:
        ontology_path: path to ontology.yaml
        source_aggregated_mtime: max mtime of source files
        raw_yaml_text: raw YAML content (for force_reanalyze check). If None
            and the file exists, it will be read.

    Returns:
        True if analysis should be skipped, False otherwise.
    """
    if not ontology_path.exists():
        return False  # Must analyze — no ontology file yet

    # Read raw YAML text for header check
    if raw_yaml_text is None:
        try:
            raw_yaml_text = ontology_path.read_text(encoding="utf-8")
        except OSError:
            raw_yaml_text = ""

    header = _read_yaml_header(raw_yaml_text)
    if header.get("force_reanalyze") is True:
        logger.info(
            "[ontology_manager] force_reanalyze=true — overriding incremental skip"
        )
        return False

    ontology_mtime = ontology_path.stat().st_mtime
    if ontology_mtime > source_aggregated_mtime:
        logger.info(
            "[ontology_manager] ontology.yaml (%s) newer than source (%s) — skip analysis",
            datetime.fromtimestamp(ontology_mtime, tz=timezone.utc).isoformat(),
            datetime.fromtimestamp(source_aggregated_mtime, tz=timezone.utc).isoformat(),
        )
        return True

    return False


# ── Manual entry detection (preserve user-edited entries) ─────────────────

# Match a cross_object_flows list entry's id field: `- id: suite_to_testcase`
# Used to track which entries have `# manual` comments in the raw YAML.
_FLOW_ID_RE = re.compile(r"^\s*-\s*id\s*:\s*(\S+)\s*(#.*)?$", re.MULTILINE)


def _detect_manual_flow_ids(raw_yaml_text: str) -> set:
    """Detect cross_object_flow entry IDs marked with `# manual` in YAML.

    Scans the raw YAML text for entries in the `cross_object_flows:` section
    that have a `# manual` comment on the `id:` line or any line within the
    entry block. Returns a set of flow IDs that should be preserved during
    re-analysis (not overwritten by auto-generated entries).

    Heuristic: an entry is "manual" if any line within its block (from the
    `- id:` line until the next `- id:` line or a dedent to a lower-indent
    top-level key) contains `# manual`.

    Args:
        raw_yaml_text: raw YAML file content

    Returns:
        Set of flow ID strings marked as manual.
    """
    manual_ids: set = set()

    # Find the cross_object_flows section. Entry lines may be zero-indent
    # (dealforce.ontology.yaml style: "- id: ...") or indented under the key;
    # the capture must accept both and stop at the next zero-indent top-level
    # key (a line that is neither blank nor a list item).
    section_match = re.search(
        r"^cross_object_flows\s*:\s*\n((?:[ \t]+.*\n|-\s.*\n|\n)*)",
        raw_yaml_text,
        re.MULTILINE,
    )
    if not section_match:
        return manual_ids

    section_text = section_match.group(1)

    # Split into entry blocks by `- id:` lines
    entry_blocks: List[Tuple[str, str]] = []  # (id, block_text)
    current_id: Optional[str] = None
    current_lines: List[str] = []

    for line in section_text.split("\n"):
        id_match = re.match(r"^\s*-\s*id\s*:\s*(\S+)", line)
        if id_match:
            # Save previous block
            if current_id is not None:
                entry_blocks.append((current_id, "\n".join(current_lines)))
            current_id = id_match.group(1)
            current_lines = [line]
        elif current_id is not None:
            current_lines.append(line)

    # Save last block
    if current_id is not None:
        entry_blocks.append((current_id, "\n".join(current_lines)))

    # Check each block for `# manual` comment
    for flow_id, block_text in entry_blocks:
        if re.search(r"#\s*manual\b", block_text, re.IGNORECASE):
            manual_ids.add(flow_id)

    return manual_ids


# ── Merge logic: preserve manual entries, update auto-generated ────────────

def _merge_cross_object_flows_with_manual(
    existing_flows: List[CrossObjectFlow],
    new_flows: List[CrossObjectFlow],
    manual_flow_ids: set,
) -> List[CrossObjectFlow]:
    """Merge existing + new cross_object_flows, preserving manual entries.

    Merge rules (per spec Task 1.4):
      1. Existing entries whose `id` is in `manual_flow_ids` → preserved
         unchanged (user-edited fields kept).
      2. Existing auto-generated entries (not manual) → replaced by new
         detections with the same `id`.
      3. New detections whose `id` is not in existing → added.
      4. New detections whose `id` matches a manual entry → skipped (manual wins).

    The final list is deduplicated by `id` and sorted for deterministic output.

    Args:
        existing_flows: flows from the existing ontology.yaml
        new_flows: auto-generated flows from the three detection functions
        manual_flow_ids: set of flow IDs marked with `# manual` in YAML

    Returns:
        Merged list of CrossObjectFlow entries.
    """
    # Index existing flows by id
    by_id: Dict[str, CrossObjectFlow] = {f.id: f for f in existing_flows}

    # Index new flows by id (merge duplicates from detection sources first)
    new_by_id: Dict[str, CrossObjectFlow] = {f.id: f for f in new_flows}

    result: Dict[str, CrossObjectFlow] = {}

    # 1. Preserve manual entries (user-edited fields kept)
    for flow_id, flow in by_id.items():
        if flow_id in manual_flow_ids:
            result[flow_id] = flow

    # 2. Add/replace with new auto-generated entries (skip if manual)
    for flow_id, new_flow in new_by_id.items():
        if flow_id in manual_flow_ids:
            # Manual entry wins — skip auto-generated
            continue
        if flow_id in result:
            # Already in result (manual) — skip
            continue
        result[flow_id] = new_flow

    # 3. Add existing auto-generated entries that have no new detection
    #    (keep them — they may be from a source not re-scanned this run)
    for flow_id, flow in by_id.items():
        if flow_id in result:
            continue
        if flow_id in manual_flow_ids:
            continue  # already handled above
        result[flow_id] = flow

    return sorted(result.values(), key=lambda f: f.id)


# ── Core flows merge logic: preserve manual entries, update auto-generated ─

# Match a core_flows list entry's name field: `- name: Create TestCase`
# Used to track which entries have `# manual` comments in the raw YAML.
_CORE_FLOW_NAME_RE = re.compile(r"^\s*-\s*name\s*:\s*(.+?)\s*(#.*)?$", re.MULTILINE)


def _detect_manual_core_flow_names(raw_yaml_text: str) -> set:
    """Detect core_flow entry names marked with `# manual` in YAML.

    Scans the raw YAML text for entries in the `core_flows:` section that
    have a `# manual` comment. Returns a set of flow names that should be
    preserved during re-analysis (not overwritten by auto-generated entries).

    Args:
        raw_yaml_text: raw YAML file content

    Returns:
        Set of core_flow name strings marked as manual.
    """
    manual_names: set = set()

    section_match = re.search(
        r"^core_flows\s*:\s*\n((?:\s.*\n)*)",
        raw_yaml_text,
        re.MULTILINE,
    )
    if not section_match:
        return manual_names

    section_text = section_match.group(1)
    entry_blocks: List[Tuple[str, str]] = []
    current_name: Optional[str] = None
    current_lines: List[str] = []

    for line in section_text.split("\n"):
        name_match = re.match(r"^\s*-\s*name\s*:\s*(.+?)(?:\s*)$", line)
        if name_match:
            if current_name is not None:
                entry_blocks.append((current_name, "\n".join(current_lines)))
            current_name = name_match.group(1).strip()
            current_lines = [line]
        elif current_name is not None:
            current_lines.append(line)

    if current_name is not None:
        entry_blocks.append((current_name, "\n".join(current_lines)))

    for flow_name, block_text in entry_blocks:
        if re.search(r"#\s*manual\b", block_text, re.IGNORECASE):
            manual_names.add(flow_name)

    return manual_names


def _merge_core_flows_with_manual(
    existing_flows: List,
    new_flows: List,
    manual_flow_names: set,
) -> List:
    """Merge existing + new core_flows, preserving manual entries.

    Merge rules (mirrors cross_object_flows merge logic):
      1. Existing entries whose `name` is in `manual_flow_names` → preserved
         unchanged (user-edited fields kept).
      2. Existing auto-generated entries (not manual) with the same `name`
         as a new detection → replaced by the new detection.
      3. New detections whose `name` matches a manual entry → skipped.
      4. New detections whose `name` is not in existing → added.
      5. Existing auto-generated entries with no new detection → kept
         (may be from a source not re-scanned this run).

    Args:
        existing_flows: flows from the existing ontology.yaml
        new_flows: auto-generated flows from _detect_core_flows_from_buttons
        manual_flow_names: set of flow names marked with `# manual` in YAML

    Returns:
        Merged list of CoreFlow entries.
    """
    by_name: Dict[str, object] = {f.name: f for f in existing_flows}
    new_by_name: Dict[str, object] = {f.name: f for f in new_flows}

    result: Dict[str, object] = {}

    # 1. Preserve manual entries (user-edited fields kept)
    for flow_name, flow in by_name.items():
        if flow_name in manual_flow_names:
            result[flow_name] = flow

    # 2. Add/replace with new auto-generated entries (skip if manual)
    for flow_name, new_flow in new_by_name.items():
        if flow_name in manual_flow_names:
            continue  # manual entry wins
        if flow_name in result:
            continue  # already in result (manual)
        result[flow_name] = new_flow

    # 3. Add existing auto-generated entries that have no new detection
    for flow_name, flow in by_name.items():
        if flow_name in result:
            continue
        if flow_name in manual_flow_names:
            continue  # already handled
        result[flow_name] = flow

    return sorted(result.values(), key=lambda f: f.name)


# ── Main orchestrator: analyze_and_generate ───────────────────────────────

def analyze_and_generate(
    project: str,
    source_paths: Dict[str, Any],
    doc_paths: Optional[List[Path]] = None,
    existing_ontology: Optional[Ontology] = None,
    config_dir: Optional[str] = None,
    *,
    force: bool = False,
) -> Tuple[Ontology, str]:
    """Analyze source code and generate/update the project ontology.

    Orchestrates the 3 cross-object flow detection strategies, merges with
    the existing ontology (preserving `# manual` entries), and writes back
    `ontology.yaml` + `triples.json`.

    Incremental mode (per spec Task 1.3):
      - If `ontology.yaml` exists and its mtime > max(fe_src, be_src mtime),
        analysis is SKIPPED (ontology is fresh). Returns the loaded ontology.
      - `force_reanalyze: true` in the YAML header overrides the skip.
      - `force=True` parameter also overrides the skip (programmatic override).

    Args:
        project: project name (e.g., "testing_coworker")
        source_paths: dict with keys:
            - "fe_src_path": frontend source root (Path or str)
            - "be_src_path": backend source root (Path or str, optional)
            - "entity_src_path": entity source root (Path or str, optional)
        doc_paths: list of document paths for doc-assisted inference (unused
            in Phase 1 — reserved for future Path B document inference).
        existing_ontology: pre-loaded Ontology object (None → load from YAML
            or infer from source).
        config_dir: override scan_profiles directory (None = auto-detect).
        force: programmatic override — if True, always re-analyze (ignores
            incremental skip). Equivalent to `force_reanalyze: true` in YAML.

    Returns:
        Tuple of (Ontology, source) where source is one of:
        - "loaded_skipped": incremental skip — ontology.yaml is fresh
        - "analyzed": re-analyzed from source code
        - "inferred": no existing ontology, inferred from source (degraded)
    """
    if yaml is None:
        raise ImportError("PyYAML not installed. Run: pip install pyyaml")

    fe_src = Path(source_paths.get("fe_src_path", "")) if source_paths.get("fe_src_path") else None
    be_src = Path(source_paths.get("be_src_path", "")) if source_paths.get("be_src_path") else None
    entity_src = Path(source_paths.get("entity_src_path", "")) if source_paths.get("entity_src_path") else None
    # Fall back to be_src if entity_src not configured (entity classes may
    # live in the same BE source tree)
    if entity_src is None and be_src is not None:
        entity_src = be_src

    ontology_path = ontology_yaml_path(project, config_dir)

    # ── Step 1: Incremental mode check ───────────────────────────────────
    raw_yaml_text: Optional[str] = None
    if ontology_path.exists() and not force:
        try:
            raw_yaml_text = ontology_path.read_text(encoding="utf-8")
        except OSError:
            raw_yaml_text = ""

        source_aggregated_mtime = _compute_source_aggregated_mtime(fe_src, be_src)
        if _should_skip_analysis(ontology_path, source_aggregated_mtime, raw_yaml_text):
            # Ontology is fresh — load and return without re-analyzing
            loaded = load_ontology(project, config_dir)
            if loaded is not None:
                logger.info(
                    "[ontology_manager] Skipping analysis — ontology.yaml is fresh "
                    "(%d cross_object_flows preserved)",
                    len(loaded.cross_object_flows),
                )
                return loaded, "loaded_skipped"

    # ── Step 2: Load existing ontology (or infer baseline) ───────────────
    if existing_ontology is not None:
        ontology = existing_ontology
        ontology_source = "analyzed"
    elif ontology_path.exists():
        ontology = load_ontology(project, config_dir)
        if ontology is None:
            # Schema validation failed — fall back to inference
            ontology = _infer_baseline_ontology(project, fe_src, entity_src)
            ontology_source = "inferred"
        else:
            ontology_source = "analyzed"
    else:
        # No existing ontology — infer from source (degraded baseline)
        ontology = _infer_baseline_ontology(project, fe_src, entity_src)
        ontology_source = "inferred"

    # ── Step 2.1: Backfill empty entity_hierarchy sections ──────────────
    # An existing ontology.yaml may have been generated when entity source
    # was unconfigured (e.g., dealforce pre-2026-09-01: entity_src_path was
    # empty, so entities=[] and page_dependencies=[] were persisted). When
    # the loaded ontology still has empty sections, re-infer them from
    # source instead of perpetuating the sparse baseline forever.
    if ontology is not None:
        if not ontology.entity_hierarchy.entities and entity_src is not None:
            inferred_entities = _infer_entities(entity_src)
            if inferred_entities:
                ontology.entity_hierarchy.entities = inferred_entities
                logger.info(
                    "[ontology_manager] Backfilled %d entities from entity "
                    "source %s (existing ontology had none)",
                    len(inferred_entities), entity_src,
                )
        if not ontology.entity_hierarchy.page_dependencies and fe_src is not None:
            inferred_deps = _infer_page_dependencies(fe_src)
            if inferred_deps:
                ontology.entity_hierarchy.page_dependencies = inferred_deps
                logger.info(
                    "[ontology_manager] Backfilled %d page_dependencies from "
                    "FE source %s (existing ontology had none)",
                    len(inferred_deps), fe_src,
                )

    # ── Step 2.5: Detect core_flows from frontend action buttons ────────
    # Scans .tsx files for Create/Edit/Delete/Search/Filter/Export buttons
    # in a single pass and maps each to a core_flow entry with
    # {entity, action, page, ui_selector}. Merges with existing core_flows
    # (preserving `# manual` entries).
    new_core_flows = []
    if fe_src is not None:
        new_core_flows = _detect_core_flows_from_buttons(fe_src)
        logger.info(
            "[ontology_manager] Detected %d core_flows from action buttons",
            len(new_core_flows),
        )
    else:
        logger.debug("[ontology_manager] No fe_src_path — skipping core_flows detection")

    manual_core_flow_names: set = set()
    if raw_yaml_text:
        manual_core_flow_names = _detect_manual_core_flow_names(raw_yaml_text)
        if manual_core_flow_names:
            logger.info(
                "[ontology_manager] Preserving %d manual core_flows: %s",
                len(manual_core_flow_names), sorted(manual_core_flow_names),
            )

    final_core_flows = _merge_core_flows_with_manual(
        ontology.core_flows,
        new_core_flows,
        manual_core_flow_names,
    )
    ontology.core_flows = final_core_flows

    logger.info(
        "[ontology_manager] Final core_flows: %d entries "
        "(%d new detected, %d manual preserved, %d existing kept)",
        len(final_core_flows),
        len(new_core_flows),
        len(manual_core_flow_names),
        max(0, len(final_core_flows) - len(new_core_flows)),
    )

    # ── Step 3: Detect cross-object flows from 3 sources ─────────────────
    route_flows: List[CrossObjectFlow] = []
    fk_flows: List[CrossObjectFlow] = []
    nav_flows: List[CrossObjectFlow] = []

    if fe_src is not None:
        route_flows = _detect_route_param_relationships(fe_src)
        nav_flows = _detect_navigation_chain_relationships(fe_src)
        logger.info(
            "[ontology_manager] Detected %d route_param flows, %d navigation_chain flows",
            len(route_flows), len(nav_flows),
        )
    else:
        logger.debug("[ontology_manager] No fe_src_path — skipping route_param + navigation_chain detection")

    if entity_src is not None:
        fk_flows = _detect_foreign_key_relationships(entity_src)
        logger.info(
            "[ontology_manager] Detected %d foreign_key flows from entity source",
            len(fk_flows),
        )
    else:
        logger.debug("[ontology_manager] No entity_src_path — skipping foreign_key detection")

    # ── Step 4: Merge detections (dedup by parent-child pair) ────────────
    merged_new_flows = merge_cross_object_flows(route_flows, fk_flows, nav_flows)

    # ── Step 5: Merge with existing ontology (preserve manual entries) ───
    manual_flow_ids: set = set()
    if raw_yaml_text:
        manual_flow_ids = _detect_manual_flow_ids(raw_yaml_text)
        if manual_flow_ids:
            logger.info(
                "[ontology_manager] Preserving %d manual cross_object_flows: %s",
                len(manual_flow_ids), sorted(manual_flow_ids),
            )

    final_flows = _merge_cross_object_flows_with_manual(
        ontology.cross_object_flows,
        merged_new_flows,
        manual_flow_ids,
    )
    ontology.cross_object_flows = final_flows

    logger.info(
        "[ontology_manager] Final cross_object_flows: %d entries "
        "(%d new detected, %d manual preserved, %d existing kept)",
        len(final_flows),
        len(merged_new_flows),
        len(manual_flow_ids),
        max(0, len(final_flows) - len(merged_new_flows)),
    )

    # ── Step 6: Write ontology.yaml + triples.json ───────────────────────
    save_ontology(ontology, config_dir)
    _write_triples_json(ontology, ontology_path.parent, project)

    return ontology, ontology_source


# ── B3: DOM-Truth Reflow (spec §3.4) ──────────────────────────────────────

def reflow_dom_labels(
    ontology: Ontology,
    element_registry: List[Any],
) -> int:
    """Reflow fe_probe-extracted DOM labels into ontology entity properties.

    Implements spec §3.4 (B3 — DOM-Truth Field Alignment). For each entity
    property, finds the matching element_registry entry by
    ``field_name == prop.name`` and, when the entry's ``label`` is non-empty,
    writes:

      - ``prop.dom_label         = entry.label``
      - ``prop.dom_source        = entry.dom_source``
      - ``prop.dom_selector_hint = "form item[label='{entry.label}']"``

    This makes the DOM-rendered label (e.g., "Case ID") the authoritative
    truth for verify-engine label search, eliminating the U1
    Verify-Engine-error_message failure root cause (89% of failures). When
    no match is found or ``entry.label`` is empty, the property is left
    untouched — verify falls back to the original entity-name behavior
    (zero regression).

    Args:
        ontology: the Ontology to mutate in place. ``entity_hierarchy.entities``
            is iterated; each entity's ``properties`` list is updated.
        element_registry: list of element entries. Accepts either
            ``ElementEntry`` instances (in-memory path) or plain dicts
            (loaded from ``element_registry.json``). Required keys per entry:
            ``field_name``, ``label``, ``dom_source`` (missing keys treated
            as empty/None — backward compatible with pre-B3 registries).

    Returns:
        Number of properties reflowed (matched + non-empty label). Useful
        for logging / Stage 6.5 combat-map-completeness reporting.

    Integration point (``run_pipeline.py`` calls this after Step 1d
    ``element_registry_build`` completes). The mutation is in-memory only:
    ``inject_dom_labels_into_steps`` reads ``prop.dom_label`` from the live
    ontology object, so disk persistence of the reflowed fields is NOT
    required for B3 verify-engine consumption. Persisting to
    ``ontology.yaml`` is the responsibility of a later stage if needed.

    Why this is a separate helper (not inlined in ``analyze_and_generate``):
    ``analyze_and_generate`` runs in Stage 1 *before* ``element_registry`` is
    built (see run_pipeline.py — analyze_and_generate at L1306, element_registry
    built at L1634). So the reflow must be invoked *after* element_registry
    is available. The mutation is in-memory only; disk persistence is the
    responsibility of a later stage. Keeping it as a standalone function lets
    the pipeline call it at the correct point without coupling Stage 0
    ontology_analysis to Stage 1 element_registry_build.
    """
    if not element_registry:
        logger.debug(
            "[B3-reflow] element_registry empty — skipping DOM label reflow"
        )
        return 0

    def _signal_strength(e: Any) -> int:
        # Strength bits: (label present) << 1 | (dom_source present).
        # Higher is stronger; used to pick the best entry on field_name
        # collision. Defined once here (outside the loop) so the function
        # object is not recreated on every conflicting entry.
        if isinstance(e, dict):
            lbl = bool(e.get("label", ""))
            src = bool(e.get("dom_source", ""))
        else:
            lbl = bool(getattr(e, "label", ""))
            src = bool(getattr(e, "dom_source", ""))
        return (int(lbl) << 1) | int(src)

    # Index element_registry by field_name for O(1) lookup. First entry is
    # the default; a later entry with stronger signal (label+dom_source >
    # label only > none) overrides it when field_name collides (rare — same
    # Form.Item `name` in different files).
    by_field_name: Dict[str, Any] = {}
    for entry in element_registry:
        if isinstance(entry, dict):
            fn = entry.get("field_name", "") or ""
            label = entry.get("label", "") or ""
            dom_source = entry.get("dom_source", "") or ""
        else:
            fn = getattr(entry, "field_name", "") or ""
            label = getattr(entry, "label", "") or ""
            dom_source = getattr(entry, "dom_source", "") or ""
        if not fn:
            continue  # element without field_name — cannot match
        # Prefer the first entry that has BOTH a label and a dom_source
        # (the strongest signal). If we already have one but it lacks
        # dom_source, overwrite with a better candidate when available.
        existing = by_field_name.get(fn)
        if existing is None:
            by_field_name[fn] = entry
            continue
        # Compare signal strength: prefer (label+dom_source) > (label only) > (none)
        if _signal_strength(entry) > _signal_strength(existing):
            by_field_name[fn] = entry

    reflowed_count = 0
    entities = ontology.entity_hierarchy.entities if ontology.entity_hierarchy else []
    for entity in entities:
        if not entity.properties:
            continue  # legacy entity without properties — skip
        for prop in entity.properties:
            if not prop.name:
                continue  # property without name — cannot match
            match = by_field_name.get(prop.name)
            if match is None:
                continue
            if isinstance(match, dict):
                label = match.get("label", "") or ""
                dom_source = match.get("dom_source", "") or ""
            else:
                label = getattr(match, "label", "") or ""
                dom_source = getattr(match, "dom_source", "") or ""
            if not label:
                continue  # matched but no DOM label — leave prop untouched
            prop.dom_label = label
            prop.dom_source = dom_source
            prop.dom_selector_hint = f"form item[label='{label}']"
            reflowed_count += 1
            logger.info(
                "[B3-reflow] entity=%s prop=%s -> dom_label=%r source=%r",
                entity.name, prop.name, label, dom_source,
            )

    logger.info(
        "[B3-reflow] reflowed %d property(ies) from element_registry (%d entries)",
        reflowed_count, len(element_registry),
    )
    return reflowed_count


# ── B1: Phantom page marking (spec §2.2.3) ─────────────────────────────────

def mark_phantom_pages(ontology: Ontology) -> int:
    """Mark phantom (entity-only no-route) pages on entity.pages refs.

    Implements spec §2.2.3 (B1 — Task-Driven Page Modeling). Reads the
    B4-unified ``rebuilder_projection.fake_mappings`` to collect the set of
    page names that are fake (entity-declared but absent from
    routes.config.tsx), then flips ``phantom=True`` on the matching
    ``entity.pages`` refs. Case generation skips phantom pages (spec §2.2.4).

    fake_mappings entries use the ``missing_pages`` key (per
    ontology_rebuilder.py output); the legacy ``pages`` key is also checked
    for robustness. Zero-regression: when ``rebuilder_projection`` is empty
    or ``entity.pages`` is empty (legacy entity-only modeling), this is a
    no-op.

    Args:
        ontology: the Ontology to mutate in place.

    Returns:
        Number of page refs marked phantom.
    """
    # B1: Mark phantom pages using B4-unified rebuilder_projection
    _rebuilder_fake = ontology.rebuilder_projection.fake_mappings
    _fake_page_names: set = set()
    for fm in _rebuilder_fake:
        if isinstance(fm, dict):
            # fake_mappings entries have 'entity' and page-list keys.
            # Real rebuilder output uses 'missing_pages'; 'pages' kept as a
            # fallback for spec-compat / alternate producers.
            for _key in ("missing_pages", "pages"):
                for p in fm.get(_key, []) or []:
                    if isinstance(p, str):
                        _fake_page_names.add(p)

    marked = 0
    for entity in ontology.entity_hierarchy.entities:
        for page_ref in getattr(entity, "pages", []) or []:
            if hasattr(page_ref, "page_name") and page_ref.page_name in _fake_page_names:
                page_ref.phantom = True
                marked += 1
                logger.info(
                    "[B1-phantom] entity=%s page=%s marked phantom (no route)",
                    entity.name, page_ref.page_name,
                )

    logger.info(
        "[B1-phantom] marked %d page ref(s) phantom from %d fake_mappings",
        marked, len(_rebuilder_fake),
    )
    return marked


# ── B5: Runtime state inference (spec §2.3.2) ─────────────────────────────

def infer_runtime_states(
    ontology: Ontology,
    element_registry: List[Any],
) -> int:
    """Infer per-page runtime_states from element_registry component usage.

    Implements spec §2.3.2 (B5 — Runtime State Dimension). Pages do not
    carry ``has_table``/``has_modal`` flags, so this scans
    ``element_registry`` (List[ElementEntry]) for table/modal elements per
    page and appends ``PageRuntimeStates`` to ``ontology.runtime_states``.
    The executor (page_template.py.tpl) verifies these preconditions before
    affected operations (spec §2.3.3).

    A page gets:
      - ``table_has_data``  when it has any ``table_column`` element.
      - ``modal_opened``    when it has any ``modal_trigger`` element (or an
        element with ``requires_interaction=True``).

    Zero-regression: when element_registry is empty or no table/modal
    elements are found, ``ontology.runtime_states`` stays empty (legacy
    blind-action behavior).

    Args:
        ontology: the Ontology to mutate in place.
        element_registry: list of ElementEntry (or dicts) from
            element_registry_builder.

    Returns:
        Number of pages that received runtime_states.
    """
    # Group element types by page name.
    _page_flags: Dict[str, Dict[str, bool]] = {}
    for entry in element_registry or []:
        if isinstance(entry, dict):
            page = entry.get("page", "") or entry.get("page_name", "") or ""
            etype = entry.get("element_type", "") or ""
            requires_interaction = bool(entry.get("requires_interaction", False))
        else:
            page = getattr(entry, "page", "") or getattr(entry, "page_name", "") or ""
            etype = getattr(entry, "element_type", "") or ""
            requires_interaction = bool(getattr(entry, "requires_interaction", False))
        if not page:
            continue
        flags = _page_flags.setdefault(page, {"has_table": False, "has_modal": False})
        if etype == "table_column":
            flags["has_table"] = True
        if etype == "modal_trigger" or requires_interaction:
            flags["has_modal"] = True

    added = 0
    for page, flags in _page_flags.items():
        # B5: Infer runtime_states from component state usage
        states = []
        if flags.get("has_table"):
            states.append(RuntimeState(
                name="table_has_data",
                detect="table tbody tr",
                affects=["delete_row", "edit_row", "row_select"],
            ))
        if flags.get("has_modal"):
            states.append(RuntimeState(
                name="modal_opened",
                detect=".ant-modal-content",
                affects=["modal_submit", "modal_cancel"],
            ))
        if states:
            ontology.runtime_states.append(PageRuntimeStates(
                page=page, runtime_states=states,
            ))
            added += 1

    logger.info(
        "[B5-runtime] inferred runtime_states for %d page(s) from element_registry",
        added,
    )
    return added


def _infer_baseline_ontology(
    project: str,
    fe_src: Optional[Path],
    entity_src: Optional[Path],
) -> Ontology:
    """Infer a baseline ontology from source (degraded mode).

    Used when no existing ontology.yaml is present. Reuses the existing
    inference logic from ontology_inference.py (page_dependencies, entities,
    core_flows defaults).
    """
    logger.info(
        "[ontology_manager] No existing ontology — inferring baseline from source (degraded)"
    )
    page_deps = _infer_page_dependencies(fe_src) if fe_src else []
    entities = _infer_entities(entity_src) if entity_src else []
    pages = _collect_page_names(fe_src) if fe_src else []
    core_flows = _default_core_flows(pages)

    return Ontology(
        project=project,
        entity_hierarchy=EntityHierarchy(
            page_dependencies=page_deps,
            entities=entities,
        ),
        test_data_naming=_default_test_data_naming(),
        core_flows=core_flows,
    )


def _write_triples_json(
    ontology: Ontology,
    output_dir: Path,
    project: str,
) -> Path:
    """Write triples.json alongside ontology.yaml for wizard consumption.

    Per spec Task 1.5: writes the unified triple list (subject-predicate-
    object) derived from the ontology via Ontology.to_triples(). Downstream
    stages (wizard, gap_aggregator) consume this file.

    Args:
        ontology: validated Ontology object
        output_dir: directory to write triples.json (ontology.yaml's parent)
        project: project name (for logging)

    Returns:
        Path to the written triples.json file.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    triples_path = output_dir / "triples.json"
    triples_data = [t.model_dump(mode="json") for t in ontology.to_triples()]
    triples_path.write_text(
        json.dumps(triples_data, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info(
        "[ontology_manager] Wrote %d triples to %s",
        len(triples_data), triples_path,
    )
    return triples_path


# ── Public API (re-exported by ontology_loader.py shim) ───────────────────

__all__ = [
    "analyze_and_generate",
    "build_write_permissions_section",
    "load_ontology",
    "ontology_full_payload",
    "ontology_yaml_path",
    "save_ontology",
]
