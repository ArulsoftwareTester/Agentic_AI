"""Manifest duplicate linter (Check 14).

Anti-proliferation gatekeeper: prevents new helper duplicates from being
introduced when adding future projects. Uses a ratchet pattern — the current
42 duplicates are acknowledged tech debt (baseline), and any NEW duplicate
triggers a warning.

## Why this exists

The v8 shared-helper dedup (P3-Cluster1/2/6) consolidated many helpers into
``shared_ui_helpers.py.tpl``, but 42 duplicates remain across project
templates without ``# OVERRIDDEN`` markers. The largest cluster is 31 form
helpers duplicated between ``oneforma.form`` and ``testing_coworker.form``
(copied when testing_coworker was created, never consolidated).

Without Check 14, adding a new project (e.g., ``wcx`` graduating to full
executor support) would likely copy-paste helpers from an existing project,
introducing MORE duplicates. Check 14 catches this at harness time.

## Scope

Reads ``helper_manifest.json`` (written by ``template_base.write_helper_manifest``
at MCP startup or via ``_regen_manifest.py``) and reports:

  - ``duplicates_count``: total helpers defined in multiple templates
    without ``# OVERRIDDEN`` marker
  - ``dead_code_count``: total helpers defined but never called
  - ``new_duplicates``: duplicates NOT in the baseline file
    (``manifest_baseline.json`` next to the manifest)
  - ``new_dead_code``: dead code NOT in the baseline

## Ratchet pattern

The baseline file records the CURRENT set of duplicate/dead-code helper names.
When a developer fixes duplicates (v9 shared-layer integration), they update
the baseline to reflect the reduced set. The baseline can only shrink —
if it grows, Check 14 emits NEW_DUPLICATE / NEW_DEAD_CODE warnings.

## Integration

Called from ``run_pipeline.py`` as Check 14. Aggregated by
``PipelineRunReport.record_manifest_duplicate_warnings()`` into the
``manifest_duplicate_warnings`` section of ``pipeline_run_report.json/.txt``.

Usage:
    from semantic_harness._99_audit.manifest_duplicate_linter import (
        audit_manifest_duplicates,
    )
    result = audit_manifest_duplicates()
"""
from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


# ── Project layout ──────────────────────────────────────────────────────────

# scripts/semantic_harness/_99_audit/manifest_duplicate_linter.py
# → up 3 levels to reach the repo root
# (CN_Digital_AITesting_MCPPlaywrightCMP/)
_REPO_ROOT = Path(__file__).resolve().parents[3]

_MANIFEST_PATH = _REPO_ROOT / "helper_manifest.json"
_BASELINE_PATH = _REPO_ROOT / "manifest_baseline.json"


# ── Warning categories ──────────────────────────────────────────────────────

WARN_NEW_DUPLICATE = "NEW_DUPLICATE"
WARN_NEW_DEAD_CODE = "NEW_DEAD_CODE"
WARN_EXISTING_DUPLICATE = "EXISTING_DUPLICATE"  # info-level (baseline tech debt)
WARN_EXISTING_DEAD_CODE = "EXISTING_DEAD_CODE"  # info-level (baseline tech debt)
WARN_MANIFEST_MISSING = "MANIFEST_MISSING"
WARN_BASELINE_MISSING = "BASELINE_MISSING"


# ── Data classes ────────────────────────────────────────────────────────────


@dataclass
class ManifestDuplicateWarning:
    """One warning from Check 14."""

    category: str
    detail: str
    helper_name: str = ""
    defined_in: List[str] = field(default_factory=list)
    severity: str = "warning"  # "warning" or "info"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ManifestDuplicateAudit:
    """Check 14 audit result."""

    manifest_path: str
    baseline_path: str
    duplicates_count: int = 0
    dead_code_count: int = 0
    new_duplicates_count: int = 0
    new_dead_code_count: int = 0
    baseline_established: bool = False
    warnings: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        """Audit passes when there are no NEW duplicates or dead code.

        Existing duplicates (baseline tech debt) do NOT cause failure —
        they're tracked as info-level warnings.
        """
        return self.new_duplicates_count == 0 and self.new_dead_code_count == 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ── Core logic ──────────────────────────────────────────────────────────────


def _load_manifest(manifest_path: Optional[Path] = None) -> Dict[str, Any]:
    """Load helper_manifest.json."""
    path = manifest_path or _MANIFEST_PATH
    if not path.exists():
        logger.warning(
            "manifest_duplicate_linter: helper_manifest.json not found at %s "
            "— run MCP server once to generate it, or run _regen_manifest.py",
            path,
        )
        return {}
    try:
        raw = path.read_text(encoding="utf-8")
        parsed = json.loads(raw) if raw.strip() else {}
        if isinstance(parsed, dict):
            return parsed
        logger.warning(
            "manifest_duplicate_linter: helper_manifest.json is not an object "
            "(got %s) — returning empty",
            type(parsed).__name__,
        )
        return {}
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning(
            "manifest_duplicate_linter: failed to read helper_manifest.json "
            "(%s): %s — returning empty",
            path,
            exc,
        )
        return {}


def _load_baseline(baseline_path: Optional[Path] = None) -> Dict[str, Any]:
    """Load manifest_baseline.json (or return empty if not yet established).

    The baseline file has the same schema as helper_manifest.json but
    represents the "known and accepted" set of duplicates/dead code at the
    time it was last updated.
    """
    path = baseline_path or _BASELINE_PATH
    if not path.exists():
        return {}
    try:
        raw = path.read_text(encoding="utf-8")
        parsed = json.loads(raw) if raw.strip() else {}
        if isinstance(parsed, dict):
            return parsed
        return {}
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning(
            "manifest_duplicate_linter: failed to read manifest_baseline.json "
            "(%s): %s — treating as empty baseline",
            path,
            exc,
        )
        return {}


def _extract_duplicate_names(manifest: Dict[str, Any]) -> set:
    """Extract the set of helper names that are duplicates."""
    return {h["name"] for h in manifest.get("duplicates", []) if "name" in h}


def _extract_dead_code_names(manifest: Dict[str, Any]) -> set:
    """Extract the set of helper names that are dead code."""
    return set(manifest.get("dead_code", []))


def audit_manifest_duplicates(
    manifest_path: Optional[str] = None,
    baseline_path: Optional[str] = None,
) -> ManifestDuplicateAudit:
    """Audit helper_manifest.json for new duplicates and dead code.

    Args:
        manifest_path: Override path to helper_manifest.json.
        baseline_path: Override path to manifest_baseline.json.

    Returns:
        ManifestDuplicateAudit with warnings for any new duplicates or
        dead code (relative to the baseline).
    """
    m_path = Path(manifest_path) if manifest_path else _MANIFEST_PATH
    b_path = Path(baseline_path) if baseline_path else _BASELINE_PATH

    audit = ManifestDuplicateAudit(
        manifest_path=str(m_path),
        baseline_path=str(b_path),
    )

    # Load manifest
    manifest = _load_manifest(m_path)
    if not manifest:
        audit.warnings.append(
            ManifestDuplicateWarning(
                category=WARN_MANIFEST_MISSING,
                detail=(
                    f"helper_manifest.json not found or empty at {m_path}. "
                    "Run the MCP server once to generate it, or run "
                    "scripts/semantic_harness/_99_audit/_regen_manifest.py."
                ),
                severity="warning",
            ).to_dict()
        )
        return audit

    # Load baseline
    baseline = _load_baseline(b_path)
    audit.baseline_established = bool(baseline)

    if not baseline:
        audit.warnings.append(
            ManifestDuplicateWarning(
                category=WARN_BASELINE_MISSING,
                detail=(
                    f"manifest_baseline.json not found at {b_path}. "
                    "Run scripts/semantic_harness/_99_audit/_init_manifest_baseline.py "
                    "to establish the current duplicates as the accepted baseline. "
                    "Until then, ALL duplicates are treated as new."
                ),
                severity="info",
            ).to_dict()
        )

    # Extract current and baseline names
    current_dup_names = _extract_duplicate_names(manifest)
    current_dead_names = _extract_dead_code_names(manifest)
    baseline_dup_names = _extract_duplicate_names(baseline)
    baseline_dead_names = _extract_dead_code_names(baseline)

    audit.duplicates_count = len(current_dup_names)
    audit.dead_code_count = len(current_dead_names)

    # Find NEW duplicates (in current but not in baseline)
    new_dups = current_dup_names - baseline_dup_names
    audit.new_duplicates_count = len(new_dups)

    # Find NEW dead code
    new_dead = current_dead_names - baseline_dead_names
    audit.new_dead_code_count = len(new_dead)

    # Build warnings for new duplicates
    dup_by_name = {h["name"]: h for h in manifest.get("duplicates", [])}
    for name in sorted(new_dups):
        h = dup_by_name.get(name, {})
        audit.warnings.append(
            ManifestDuplicateWarning(
                category=WARN_NEW_DUPLICATE,
                detail=(
                    f"New duplicate helper '{name}' detected — defined in "
                    f"{h.get('defined_in', [])} without # OVERRIDDEN marker. "
                    "Consolidate into shared_ui_helpers.py.tpl or add # OVERRIDDEN "
                    "marker with rationale."
                ),
                helper_name=name,
                defined_in=h.get("defined_in", []),
                severity="warning",
            ).to_dict()
        )

    # Build warnings for new dead code
    for name in sorted(new_dead):
        audit.warnings.append(
            ManifestDuplicateWarning(
                category=WARN_NEW_DEAD_CODE,
                detail=(
                    f"New dead code helper '{name}' detected — defined but never "
                    "called. Remove the definition or add a call site."
                ),
                helper_name=name,
                severity="warning",
            ).to_dict()
        )

    # Add info-level warnings for existing duplicates (baseline tech debt)
    existing_dups = current_dup_names & baseline_dup_names
    for name in sorted(existing_dups):
        h = dup_by_name.get(name, {})
        audit.warnings.append(
            ManifestDuplicateWarning(
                category=WARN_EXISTING_DUPLICATE,
                detail=(
                    f"Existing duplicate '{name}' (baseline tech debt) — "
                    f"defined in {h.get('defined_in', [])}. "
                    "Target for v9 shared-layer consolidation."
                ),
                helper_name=name,
                defined_in=h.get("defined_in", []),
                severity="info",
            ).to_dict()
        )

    # Add info-level warnings for existing dead code
    existing_dead = current_dead_names & baseline_dead_names
    for name in sorted(existing_dead):
        audit.warnings.append(
            ManifestDuplicateWarning(
                category=WARN_EXISTING_DEAD_CODE,
                detail=(
                    f"Existing dead code '{name}' (baseline tech debt) — "
                    "defined but never called. Remove when convenient."
                ),
                helper_name=name,
                severity="info",
            ).to_dict()
        )

    return audit


def write_audit_to_file(
    audit: ManifestDuplicateAudit,
    output_path: Path,
) -> None:
    """Write Check 14 audit result to manifest_duplicate_audit.json."""
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        payload = audit.to_dict()
        output_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        logger.info(
            "manifest_duplicate_linter: wrote audit to %s "
            "(duplicates=%d, dead_code=%d, new_dups=%d, new_dead=%d)",
            output_path,
            audit.duplicates_count,
            audit.dead_code_count,
            audit.new_duplicates_count,
            audit.new_dead_code_count,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "manifest_duplicate_linter: failed to write audit to %s: %s "
            "(non-blocking)",
            output_path,
            exc,
        )


def establish_baseline(
    manifest_path: Optional[str] = None,
    baseline_path: Optional[str] = None,
) -> Path:
    """Establish the current manifest duplicates/dead code as the baseline.

    Call this once after acknowledging the current tech debt. Future runs
    of audit_manifest_duplicates() will compare against this baseline.
    """
    m_path = Path(manifest_path) if manifest_path else _MANIFEST_PATH
    b_path = Path(baseline_path) if baseline_path else _BASELINE_PATH

    manifest = _load_manifest(m_path)
    if not manifest:
        raise FileNotFoundError(
            f"Cannot establish baseline — helper_manifest.json not found at {m_path}"
        )

    # Write only the duplicates + dead_code sections (not the full manifest)
    baseline_payload = {
        "duplicates": manifest.get("duplicates", []),
        "dead_code": manifest.get("dead_code", []),
    }
    b_path.parent.mkdir(parents=True, exist_ok=True)
    b_path.write_text(
        json.dumps(baseline_payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info(
        "manifest_duplicate_linter: baseline established at %s "
        "(%d duplicates, %d dead code)",
        b_path,
        len(baseline_payload["duplicates"]),
        len(baseline_payload["dead_code"]),
    )
    return b_path
