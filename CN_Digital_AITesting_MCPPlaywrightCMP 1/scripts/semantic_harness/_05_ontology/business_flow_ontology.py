"""Business flow ontology — Phase 4 Task 20 (harness-business-driven-pipeline).

Reads ``business_flows_raw.json`` (produced by ``business_flow_probe.py`` in
Stage 1h) and structures it into a typed ``business_flows.yaml`` with:

  - 13 business domains (A-M) with sub-domains, entity mappings, page mappings,
    and ``case_count_estimate`` per domain
  - ``total_case_estimate`` aggregated across all domains
  - ``validation`` block cross-checking that every domain has >=1 entity and
    >=1 page (SubTask 20.4) and that the total estimate is >= 1500 (SubTask 20.3)

SubTasks:
  20.1 — Read ``business_flows_raw.json`` from Stage 1h
  20.2 — Structure into ``business_flows.yaml`` with typed schema
  20.3 — Validate ``total_case_estimate >= 1500`` (WARNING if below, not fatal)
  20.4 — Cross-validate every domain has >=1 entity AND >=1 page
  20.5 — Output ``business_flows.yaml``

The YAML is written to the project's ``config_dir`` (same directory as
``testing_coworker.ontology.yaml``) so downstream stages can load it
alongside the project ontology.

CLI:
    python -m semantic_harness._05_ontology.business_flow_ontology --project testing_coworker
"""
from __future__ import annotations

import argparse
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    import yaml
except ImportError:  # pragma: no cover - PyYAML is a project dependency
    yaml = None  # type: ignore

logger = logging.getLogger(__name__)


# Minimum aggregate case count expected across all 13 domains (SubTask 20.3).
# Below this threshold the ontology logs a WARNING but does NOT fail — the
# pipeline continues so downstream stages still receive the partial ontology.
MIN_TOTAL_CASE_ESTIMATE = 1500


# ── Data Model ──────────────────────────────────────────────────────────────

@dataclass
class BusinessFlowOntology:
    """Typed container for the business flow ontology.

    Fields:
        domains: list of per-domain dicts (domain_id, domain_name, sub_domains,
            entities, pages, case_count_estimate). Mirrors the raw JSON schema
            so the YAML output is a strict superset of the input.
        total_case_estimate: sum of ``case_count_estimate`` across all domains.
        validation: cross-validation flags consumed by downstream stages:
            - ``all_domains_have_entities``: True if every domain has >=1 entity
            - ``all_domains_have_pages``: True if every domain has >=1 page
            - ``meets_min_total``: True if ``total_case_estimate >= 1500``
            - ``domain_count``: number of domains parsed (expected 13)
            - ``domains_missing_entities``: list of domain_ids with 0 entities
            - ``domains_missing_pages``: list of domain_ids with 0 pages
    """
    domains: List[Dict[str, Any]] = field(default_factory=list)
    total_case_estimate: int = 0
    validation: Dict[str, Any] = field(default_factory=dict)

    def to_yaml_dict(self) -> Dict[str, Any]:
        """Serialize to the YAML schema written to ``business_flows.yaml``."""
        return {
            "business_flows": self.domains,
            "total_case_estimate": self.total_case_estimate,
            "validation": self.validation,
        }


# ── Path Resolution ─────────────────────────────────────────────────────────

def _default_config_dir() -> Path:
    """Return the default config/scan_profiles directory.

    Resolves relative to this file:
      scripts/semantic_harness/_05_ontology/business_flow_ontology.py
      -> ../../../../config/scan_profiles/
    (same directory as ``testing_coworker.ontology.yaml``)
    """
    here = Path(__file__).resolve().parent  # .../_05_ontology
    cmp_root = here.parent.parent.parent  # -> CMP repo root
    return cmp_root / "config" / "scan_profiles"


def business_flows_yaml_path(config_dir: Optional[str] = None) -> Path:
    """Return the expected ``business_flows.yaml`` path.

    Args:
        config_dir: override scan_profiles directory (None = auto-detect).

    Returns:
        Path to ``<config_dir>/business_flows.yaml``. The file is shared across
        projects (single source of truth for the 13-domain ontology) so the
        project name is not encoded in the filename.
    """
    base = Path(config_dir) if config_dir else _default_config_dir()
    return base / "business_flows.yaml"


# ── Structuring + Validation ────────────────────────────────────────────────

def _structure_domains(raw_flows: Any) -> List[Dict[str, Any]]:
    """Normalize raw domain entries into the typed YAML schema.

    Each entry from ``business_flows_raw.json`` is already in the target
    schema (domain_id, domain_name, sub_domains, entities, pages,
    case_count_estimate). This function performs a defensive copy, coerces
    ``case_count_estimate`` to int, and tolerates non-list inputs so a
    malformed raw JSON never crashes the pipeline.

    Args:
        raw_flows: raw ``business_flows`` array from the JSON payload.

    Returns:
        List of normalized domain dicts in the YAML output schema.
    """
    if not isinstance(raw_flows, list):
        return []

    structured: List[Dict[str, Any]] = []
    for entry in raw_flows:
        if not isinstance(entry, dict):
            continue
        structured.append({
            "domain_id": str(entry.get("domain_id", "")),
            "domain_name": str(entry.get("domain_name", "")),
            "sub_domains": list(entry.get("sub_domains", []) or []),
            "entities": list(entry.get("entities", []) or []),
            "pages": list(entry.get("pages", []) or []),
            "case_count_estimate": int(entry.get("case_count_estimate", 0) or 0),
        })
    return structured


def _cross_validate(domains: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Cross-validate domain coverage (SubTask 20.4).

    Args:
        domains: normalized domain dicts (output of ``_structure_domains``).

    Returns:
        Validation dict with the keys documented on ``BusinessFlowOntology``.
        Individual missing-entity / missing-page domains are logged as
        WARNINGs (not fatal) so the pipeline still emits the YAML.
    """
    domains_missing_entities: List[str] = []
    domains_missing_pages: List[str] = []

    for d in domains:
        domain_id = d.get("domain_id", "?")
        if len(d.get("entities", [])) == 0:
            domains_missing_entities.append(domain_id)
            logger.warning(
                "[business_flow_ontology] Domain %s (%s) has 0 entities — "
                "cross-validation flag set",
                domain_id, d.get("domain_name", ""),
            )
        if len(d.get("pages", [])) == 0:
            domains_missing_pages.append(domain_id)
            logger.warning(
                "[business_flow_ontology] Domain %s (%s) has 0 pages — "
                "cross-validation flag set",
                domain_id, d.get("domain_name", ""),
            )

    all_have_entities = len(domains_missing_entities) == 0
    all_have_pages = len(domains_missing_pages) == 0

    return {
        "all_domains_have_entities": all_have_entities,
        "all_domains_have_pages": all_have_pages,
        "domains_missing_entities": domains_missing_entities,
        "domains_missing_pages": domains_missing_pages,
        "domain_count": len(domains),
    }


def _validate_total(total: int) -> bool:
    """Validate total case estimate (SubTask 20.3).

    Logs a WARNING if the total is below ``MIN_TOTAL_CASE_ESTIMATE`` but
    never raises — the pipeline continues with the partial ontology so
    downstream stages still receive domain coverage data.

    Args:
        total: aggregated ``case_count_estimate`` across all domains.

    Returns:
        True if the total meets the minimum threshold, False otherwise.
    """
    if total < MIN_TOTAL_CASE_ESTIMATE:
        logger.warning(
            "[business_flow_ontology] total_case_estimate=%d is below the "
            "minimum threshold %d — ontology written but coverage may be "
            "incomplete (SubTask 20.3)",
            total, MIN_TOTAL_CASE_ESTIMATE,
        )
        return False
    return True


# ── Core Generator ──────────────────────────────────────────────────────────

def _generate_ontology_from_raw(
    raw_data: Dict[str, Any],
    config_dir: Optional[str] = None,
) -> BusinessFlowOntology:
    """Build a ``BusinessFlowOntology`` from parsed raw JSON data.

    Internal helper: takes the already-parsed ``business_flows_raw.json``
    payload, structures it into the typed schema, runs cross-validation
    (SubTask 20.4) and total validation (SubTask 20.3), and writes
    ``business_flows.yaml`` to ``config_dir`` (SubTask 20.5).

    Args:
        raw_data: parsed contents of ``business_flows_raw.json``. Must contain
            a ``business_flows`` array; ``cross_module_workflows`` and
            ``error_patterns`` are ignored by this stage.
        config_dir: override scan_profiles directory (None = auto-detect).

    Returns:
        Populated ``BusinessFlowOntology``. Even when the input is empty or
        malformed this returns an ontology (possibly with 0 domains) rather
        than raising — callers rely on graceful degradation.
    """
    if yaml is None:
        raise ImportError("PyYAML not installed. Run: pip install pyyaml")

    raw_flows = raw_data.get("business_flows", []) if isinstance(raw_data, dict) else []
    domains = _structure_domains(raw_flows)
    total = sum(d.get("case_count_estimate", 0) for d in domains)
    validation = _cross_validate(domains)
    meets_min = _validate_total(total)
    validation["meets_min_total"] = meets_min

    ontology = BusinessFlowOntology(
        domains=domains,
        total_case_estimate=total,
        validation=validation,
    )

    # Write business_flows.yaml (SubTask 20.5)
    yaml_path = business_flows_yaml_path(config_dir)
    yaml_path.parent.mkdir(parents=True, exist_ok=True)
    yaml_path.write_text(
        yaml.safe_dump(ontology.to_yaml_dict(), sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    logger.info(
        "[business_flow_ontology] Wrote business_flows.yaml to %s "
        "(%d domains, total_case_estimate=%d)",
        yaml_path, len(domains), total,
    )

    return ontology


def _generate_ontology_with_paths(
    raw_json_path: Path,
    config_dir: Optional[str] = None,
) -> BusinessFlowOntology:
    """Internal: generate ontology from an explicit raw JSON path.

    Used by the public ``generate_business_flow_ontology`` and by unit tests
    that want to bypass ``ProjectConfig`` loading.

    Handles a missing ``raw_json_path`` gracefully (SubTask 20.1 degradation):
    logs ERROR and returns an empty ``BusinessFlowOntology`` with
    ``domain_count=0`` in the validation block.

    Args:
        raw_json_path: path to ``business_flows_raw.json``.
        config_dir: override scan_profiles directory (None = auto-detect).

    Returns:
        Populated ``BusinessFlowOntology`` (empty if raw JSON missing).
    """
    if not raw_json_path.exists():
        logger.error(
            "[business_flow_ontology] business_flows_raw.json not found at %s — "
            "returning empty ontology (Stage 1h must run first)",
            raw_json_path,
        )
        return BusinessFlowOntology(
            domains=[],
            total_case_estimate=0,
            validation={
                "all_domains_have_entities": False,
                "all_domains_have_pages": False,
                "domains_missing_entities": [],
                "domains_missing_pages": [],
                "domain_count": 0,
                "meets_min_total": False,
                "error": "business_flows_raw.json not found",
            },
        )

    try:
        raw_data = json.loads(raw_json_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.error(
            "[business_flow_ontology] Failed to read %s: %s — returning empty ontology",
            raw_json_path, exc,
        )
        return BusinessFlowOntology(
            domains=[],
            total_case_estimate=0,
            validation={
                "all_domains_have_entities": False,
                "all_domains_have_pages": False,
                "domains_missing_entities": [],
                "domains_missing_pages": [],
                "domain_count": 0,
                "meets_min_total": False,
                "error": f"failed to read raw JSON: {exc}",
            },
        )

    return _generate_ontology_from_raw(raw_data, config_dir=config_dir)


def generate_business_flow_ontology(
    project: str,
    config_dir: Optional[str] = None,
) -> BusinessFlowOntology:
    """Generate the business flow ontology for a project.

    Loads the ``ProjectConfig`` for ``project``, reads
    ``business_flows_raw.json`` from the project output directory (Stage 1h
    artifact produced by ``business_flow_probe.py``), structures it into the
    typed YAML schema, runs SubTask 20.3 (total >= 1500) and SubTask 20.4
    (every domain has entities + pages) validation, and writes
    ``business_flows.yaml`` to ``config_dir`` (same directory as
    ``testing_coworker.ontology.yaml``).

    Args:
        project: project name (e.g. ``"testing_coworker"``).
        config_dir: override scan_profiles directory (None = auto-detect via
            ``_default_config_dir``). Exposed for testability.

    Returns:
        Populated ``BusinessFlowOntology``. Empty (0 domains) if the raw
        JSON is missing — callers should check ``ontology.validation.domain_count``.
    """
    from semantic_harness._00_config.project_config import ProjectConfig

    config = ProjectConfig.load(project)
    raw_json_path = config.output_dir / "business_flows_raw.json"
    return _generate_ontology_with_paths(raw_json_path, config_dir=config_dir)


# ── CLI ─────────────────────────────────────────────────────────────────────

def main() -> None:
    """CLI entry point.

    Usage:
        python -m semantic_harness._05_ontology.business_flow_ontology --project testing_coworker
    """
    parser = argparse.ArgumentParser(
        description="Generate business_flows.yaml from business_flows_raw.json (13 domains A-M).",
    )
    parser.add_argument(
        "--project", required=True,
        help="Project name (e.g. testing_coworker)",
    )
    parser.add_argument(
        "--config-dir", default=None,
        help="Override output directory for business_flows.yaml (default: config/scan_profiles/)",
    )
    args = parser.parse_args()

    ontology = generate_business_flow_ontology(args.project, config_dir=args.config_dir)
    print(
        f"Business flow ontology: {len(ontology.domains)} domains, "
        f"total_case_estimate={ontology.total_case_estimate}"
    )
    for d in ontology.domains:
        print(
            f"  [{d['domain_id']}] {d['domain_name']}: "
            f"{len(d['entities'])} entities, {len(d['pages'])} pages, "
            f"~{d['case_count_estimate']} cases"
        )
    v = ontology.validation
    print(
        f"Validation: all_have_entities={v.get('all_domains_have_entities')}, "
        f"all_have_pages={v.get('all_domains_have_pages')}, "
        f"meets_min_total={v.get('meets_min_total')}"
    )


if __name__ == "__main__":
    main()
