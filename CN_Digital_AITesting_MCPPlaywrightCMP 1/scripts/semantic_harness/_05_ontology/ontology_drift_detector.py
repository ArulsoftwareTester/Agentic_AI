"""Ontology drift detector — spec `ontology-llm-augmentation-and-scale`
Phase 1 SubTask 1.4.

Records source file signatures for each ontology entry in a baseline
manifest, then on re-scan compares current source file content hashes
(sha256, content-based — survives git checkout / mtime skew) against the
baseline to flag which ontology entries need re-inference.

Contract (per spec Phase 1 checklist — "drift 检测：源码变化时标记需要
更新的 ontology 条目"):
  - Manifest file: ``<project>.ontology_source_manifest.yaml``, sibling to
    ``<project>.ontology.yaml`` in ``config/scan_profiles/``.
  - Each manifest entry records: ontology key, section, source file paths,
    file content hashes (sha256), last-scanned ISO-8601 timestamp.
  - Drift kinds:
      * ``drifted`` — a source file's hash changed (content edit).
      * ``source_missing`` — a baseline source file was deleted.
      * ``new_source`` — a new source file now contributes evidence to the
        entry (e.g. a new ``<Form.Item>`` added in another file).
      * ``baseline_missing`` — no manifest exists yet (first-run): ALL
        current entries are flagged so the caller re-infers everything.
  - Integration hook: ``reinfer_drifted_entries`` triggers the LLM filler
    to re-infer ONLY the sections with drift (not a full re-scan), reusing
    the rule-based extractors as the LLM evidence source.

Per spec §4 "横切原则" (cross-cutting fallback): the drift detector itself
is rule-based (no LLM call) — it only decides WHAT to re-infer. The actual
re-inference delegates to ``ontology_llm_filler.infer_*`` which already
implements the LLM-configured / rule-based fallback contract.

The module reuses the rule-based extractors from ``ontology_llm_filler``
(``_extract_form_items`` / ``_extract_routes`` / ``_rule_based_runtime_states``
/ ``_extract_page_ready_selectors``) and the ``_entry_key`` derivation +
``_atomic_write_text`` helper from ``ontology_reviewer`` — it does NOT
reimplement extraction or key derivation. It does NOT modify the filler or
reviewer (extend, don't break).
"""
from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    import yaml
except ImportError:  # pragma: no cover - PyYAML is a project dependency
    yaml = None  # type: ignore

from semantic_harness._05_ontology.ontology_llm_filler import (
    _extract_form_items,
    _extract_page_ready_selectors,
    _extract_routes,
    _rule_based_runtime_states,
)
from semantic_harness._05_ontology.ontology_reviewer import (
    _atomic_write_text,
    _entry_key,
)

logger = logging.getLogger(__name__)


# ── Drift kinds ───────────────────────────────────────────────────────────


DRIFT_CHANGED = "drifted"
DRIFT_SOURCE_MISSING = "source_missing"
DRIFT_NEW_SOURCE = "new_source"
DRIFT_BASELINE_MISSING = "baseline_missing"

#: The four proposal-target sections tracked by the manifest. Mirrors
#: ``ontology_reviewer._PENDING_SECTIONS``.
_TRACKED_SECTIONS = (
    "entity_properties",
    "scenarios",
    "runtime_states",
    "navigation_preconditions",
)


# ── Public data classes ───────────────────────────────────────────────────


@dataclass
class DriftReport:
    """A single drift finding for one ontology entry.

    Attributes:
        ontology_key: the entry's merge key (e.g. ``"Account/accountName"``
            for entity_properties, ``"/account"`` for scenarios).
        section: ontology section (``entity_properties`` / ``scenarios`` /
            ``runtime_states`` / ``navigation_preconditions``).
        drift_type: one of ``DRIFT_CHANGED`` / ``DRIFT_SOURCE_MISSING`` /
            ``DRIFT_NEW_SOURCE`` / ``DRIFT_BASELINE_MISSING``.
        changed_files: list of source file paths (relative to source root
            when under it, else absolute) that triggered this drift.
    """

    ontology_key: str
    section: str
    drift_type: str
    changed_files: List[str] = field(default_factory=list)

    @property
    def decision_key(self) -> str:
        """``"<section>:<ontology_key>"`` — unique across sections."""
        return f"{self.section}:{self.ontology_key}"


# ── Path resolution ───────────────────────────────────────────────────────


def _default_config_dir() -> Path:
    """Return the default config/scan_profiles directory.

    Mirrors ``ontology_reviewer._default_config_dir``: resolves relative to
    this file (scripts/semantic_harness/_05_ontology/ontology_drift_detector.py
    → ../../../../config/scan_profiles/).
    """
    here = Path(__file__).resolve().parent  # .../_05_ontology
    cmp_root = here.parent.parent.parent  # → CMP repo root
    return cmp_root / "config" / "scan_profiles"


def _project_slug(project_name: str) -> str:
    """Normalize a project name to slug form (lowercase + spaces→underscores).

    Mirrors ``ontology_reviewer._project_slug`` so display names like
    "Testing Coworker" map to the same manifest file as "testing_coworker".
    """
    return project_name.strip().lower().replace(" ", "_")


def source_manifest_path(
    project_name: str, config_dir: Optional[Path] = None,
) -> Path:
    """Return ``<config_dir>/<project>.ontology_source_manifest.yaml``."""
    base = Path(config_dir) if config_dir is not None else _default_config_dir()
    return base / f"{_project_slug(project_name)}.ontology_source_manifest.yaml"


# ── File hashing ─────────────────────────────────────────────────────────


def _sha256_file(path: Path) -> str:
    """Return the sha256 hex digest of a file's bytes.

    Content-based (not mtime) so it survives git checkout / clock skew.
    Returns ``""`` when the file cannot be read (deleted / permission error).
    """
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        logger.debug("[drift_detector] cannot hash %s: %s", path, exc)
        return ""


def _to_posix(path_str: str) -> str:
    """Normalize a path string to POSIX (forward-slash) form.

    The FE extractors return ``str(src_file.relative_to(fe_source_dir))``
    which uses OS-native separators (backslash on Windows). The manifest
    stores forward-slash paths so it is portable across platforms (a
    baseline captured on Linux matches a re-scan on Windows). ``Path``
    resolves both separators transparently when hashing.
    """
    return path_str.replace("\\", "/")


def _resolve_source_file(rel_or_abs: str, source_root: Path) -> Path:
    """Resolve a source file path to an absolute Path.

    Paths returned by the FE extractors are relative to ``source_root``;
    the route config path is stored relative to source_root when under it
    (else absolute). Relative paths are joined to ``source_root``. Accepts
    both POSIX and OS-native separators.
    """
    p = Path(rel_or_abs)
    if p.is_absolute():
        return p
    return source_root / p


def _to_rel(path: Path, source_root: Path) -> str:
    """Return ``path`` relative to ``source_root`` (POSIX form) when under it.

    Uses forward-slash separators for cross-platform portability.
    """
    try:
        return path.resolve().relative_to(source_root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


# ── Evidence collection (reuses ontology_llm_filler extractors) ───────────


def _collect_evidence_per_entry(
    source_root: Path,
    route_config_path: Optional[Path],
) -> Dict[str, Dict[str, set]]:
    """Run rule-based extractors and group source files per ontology entry.

    Returns a dict keyed by ``"<section>:<key>"`` → ``{"source_files": set_of_rel_paths}``.

    The extractors are the SAME ones ``ontology_llm_filler`` uses as the LLM
    evidence + rule-based fallback, so the manifest tracks exactly the files
    the filler would re-scan:
      - ``entity_properties``: from ``_extract_form_items`` (each Form.Item
        evidence carries a ``source_file`` relative to source_root).
      - ``runtime_states``: from ``_rule_based_runtime_states`` (each carries
        a ``source_file`` relative to source_root).
      - ``scenarios`` / ``navigation_preconditions``: from ``_extract_routes``
        (route evidence has no per-entry source_file, so the route config
        file itself is the source). ``navigation_preconditions`` also
        depends on the FE component tree for detect hints — every file that
        produced a page-ready selector is added to each nav_precondition
        entry's source set (the detect expression is shared across routes).
    """
    per_entry: Dict[str, Dict[str, set]] = {}

    def _ensure(key: str) -> set:
        entry = per_entry.setdefault(key, {"source_files": set()})
        return entry["source_files"]

    # entity_properties — Form.Item evidence carries source_file.
    for ev in _extract_form_items(source_root):
        section = "entity_properties"
        key = _entry_key(section, ev)
        if not key:
            continue
        sf = _to_posix(str(ev.get("source_file", "")).strip())
        if sf:
            _ensure(f"{section}:{key}").add(sf)

    # runtime_states — rule-based proposals carry source_file.
    for ev in _rule_based_runtime_states(source_root):
        section = "runtime_states"
        key = _entry_key(section, ev)
        if not key:
            continue
        sf = _to_posix(str(ev.get("source_file", "")).strip())
        if sf:
            _ensure(f"{section}:{key}").add(sf)

    # scenarios + navigation_preconditions — source is the route config file.
    # navigation_preconditions also depends on the FE component tree (detect
    # hints): union of files producing page-ready selectors.
    route_rel = ""
    if route_config_path and route_config_path.exists():
        route_rel = _to_rel(route_config_path, source_root)

    detect_files: set = set()
    for ev in _extract_page_ready_selectors(source_root):
        sf = _to_posix(str(ev.get("source_file", "")).strip())
        if sf:
            detect_files.add(sf)

    for route in _extract_routes(route_config_path or Path()):
        for section in ("scenarios", "navigation_preconditions"):
            key = _entry_key(section, route)
            if not key:
                continue
            sources = _ensure(f"{section}:{key}")
            if route_rel:
                sources.add(route_rel)
            if section == "navigation_preconditions":
                sources.update(detect_files)

    return per_entry


# ── Public API ────────────────────────────────────────────────────────────


class OntologyDriftDetector:
    """Records source-file baselines for ontology entries and detects drift.

    The detector reuses the rule-based extractors from ``ontology_llm_filler``
    to discover which source files contribute evidence to each ontology entry,
    records their sha256 content hashes in a baseline manifest, and on re-scan
    flags entries whose source files changed / vanished / appeared.

    The manifest lives at ``<config_dir>/<project>.ontology_source_manifest.yaml``
    (sibling to ``<project>.ontology.yaml``). When the manifest is absent
    (first run) every current entry is flagged with
    ``DRIFT_BASELINE_MISSING`` so the caller re-infers everything.

    Per spec §横切原则: the detector itself is rule-based (no LLM call). The
    ``reinfer_drifted_entries`` integration hook delegates re-inference to
    ``ontology_llm_filler.infer_*`` which already implements the
    LLM-configured / rule-based fallback contract.
    """

    def __init__(
        self,
        project_name: str,
        config_dir: Path,
        source_root: Path,
        *,
        route_config_path: Optional[Path] = None,
    ) -> None:
        self.project_name = project_name
        self.config_dir = Path(config_dir)
        self.source_root = Path(source_root)
        self.route_config_path = (
            Path(route_config_path) if route_config_path else None
        )
        self.manifest_path = source_manifest_path(project_name, self.config_dir)

    # ── Baseline capture ──────────────────────────────────────────────

    def capture_baseline(self) -> dict:
        """Scan source, record sha256 hashes per ontology entry → manifest.

        Writes the manifest to ``self.manifest_path`` (atomic write) and
        returns the manifest dict. When the source root does not exist,
        writes an empty-entries manifest (the next ``detect_drift`` will
        flag everything as baseline-missing once source appears).

        Returns:
            Manifest dict with keys: project, captured_at, source_root,
            route_config_path, entries.
        """
        if yaml is None:
            raise ImportError("PyYAML not installed. Run: pip install pyyaml")

        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        per_entry = _collect_evidence_per_entry(
            self.source_root, self.route_config_path,
        )

        entries: List[Dict[str, Any]] = []
        for decision_key, data in sorted(per_entry.items()):
            section, key = decision_key.split(":", 1)
            source_files: List[Dict[str, str]] = []
            for rel in sorted(data["source_files"]):
                abs_path = _resolve_source_file(rel, self.source_root)
                source_files.append({
                    "path": rel,
                    "hash": _sha256_file(abs_path),
                })
            entries.append({
                "section": section,
                "key": key,
                "source_files": source_files,
                "last_scanned": now,
            })

        manifest = {
            "project": self.project_name,
            "captured_at": now,
            "source_root": str(self.source_root),
            "route_config_path": (
                str(self.route_config_path) if self.route_config_path else ""
            ),
            "entries": entries,
        }
        text = yaml.safe_dump(manifest, sort_keys=False, allow_unicode=True)
        _atomic_write_text(self.manifest_path, text)
        logger.info(
            "[drift_detector] captured baseline for %s: %d entries → %s",
            self.project_name, len(entries), self.manifest_path,
        )
        return manifest

    # ── Drift detection ────────────────────────────────────────────────

    def _load_manifest(self) -> Optional[dict]:
        """Load the baseline manifest. Returns None when absent/invalid."""
        if not self.manifest_path.exists():
            return None
        if yaml is None:
            raise ImportError("PyYAML not installed. Run: pip install pyyaml")
        try:
            data = yaml.safe_load(self.manifest_path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            logger.warning(
                "[drift_detector] manifest %s is not valid YAML: %s — "
                "treating as baseline-missing", self.manifest_path, exc,
            )
            return None
        if not isinstance(data, dict):
            return None
        return data

    def detect_drift(self) -> List[DriftReport]:
        """Compare current source hashes against the baseline manifest.

        Returns a list of ``DriftReport`` (one per (entry, drift_type)
        combination). Returns an empty list when the source is unchanged
        since the baseline.

        First-run behavior: when the manifest is absent, every current
        entry is flagged with ``DRIFT_BASELINE_MISSING``.
        """
        manifest = self._load_manifest()
        current = _collect_evidence_per_entry(
            self.source_root, self.route_config_path,
        )

        # First-run: manifest missing → flag ALL current entries.
        if manifest is None:
            reports: List[DriftReport] = []
            for decision_key in sorted(current):
                section, key = decision_key.split(":", 1)
                files = sorted(current[decision_key]["source_files"])
                reports.append(DriftReport(
                    ontology_key=key,
                    section=section,
                    drift_type=DRIFT_BASELINE_MISSING,
                    changed_files=files,
                ))
            return reports

        # Index baseline entries by decision_key → {path: hash}.
        baseline: Dict[str, Dict[str, str]] = {}
        for entry in manifest.get("entries", []) or []:
            if not isinstance(entry, dict):
                continue
            section = str(entry.get("section", ""))
            key = str(entry.get("key", ""))
            if not section or not key:
                continue
            files: Dict[str, str] = {}
            for sf in entry.get("source_files", []) or []:
                if not isinstance(sf, dict):
                    continue
                p = str(sf.get("path", "")).strip()
                h = str(sf.get("hash", "")).strip()
                if p:
                    files[p] = h
            baseline[f"{section}:{key}"] = files

        reports: List[DriftReport] = []

        # Compare baseline entries against current source state.
        for decision_key, base_files in baseline.items():
            section, key = decision_key.split(":", 1)
            curr_files = current.get(decision_key, {}).get("source_files", set())

            changed: List[str] = []
            missing: List[str] = []
            for rel, base_hash in base_files.items():
                abs_path = _resolve_source_file(rel, self.source_root)
                curr_hash = _sha256_file(abs_path)
                if not abs_path.exists() or curr_hash == "":
                    missing.append(rel)
                elif rel not in curr_files:
                    # File still on disk but no longer produces this entry's
                    # evidence → content changed in a way that removed the
                    # signal. Treat as a content change (drifted).
                    changed.append(rel)
                elif curr_hash != base_hash:
                    changed.append(rel)

            if missing:
                reports.append(DriftReport(
                    ontology_key=key, section=section,
                    drift_type=DRIFT_SOURCE_MISSING,
                    changed_files=sorted(missing),
                ))
            if changed:
                reports.append(DriftReport(
                    ontology_key=key, section=section,
                    drift_type=DRIFT_CHANGED,
                    changed_files=sorted(changed),
                ))

            # New source: files in current that weren't in baseline.
            new_files = [f for f in curr_files if f not in base_files]
            if new_files:
                reports.append(DriftReport(
                    ontology_key=key, section=section,
                    drift_type=DRIFT_NEW_SOURCE,
                    changed_files=sorted(new_files),
                ))

        # Entries present in current but entirely absent from baseline
        # (new ontology entries) → every source file is "new".
        for decision_key, data in current.items():
            if decision_key in baseline:
                continue
            section, key = decision_key.split(":", 1)
            files = sorted(data["source_files"])
            if not files:
                continue
            reports.append(DriftReport(
                ontology_key=key, section=section,
                drift_type=DRIFT_NEW_SOURCE,
                changed_files=files,
            ))

        return reports

    # ── Convenience accessor ──────────────────────────────────────────

    def get_entries_needing_update(self) -> List[str]:
        """Return decision keys (``"<section>:<key>"``) that drifted.

        Convenience wrapper around ``detect_drift``: returns the unique set
        of drifted entry decision keys (any drift kind). The caller passes
        these to ``reinfer_drifted_entries`` or to the LLM filler for
        targeted re-inference.
        """
        seen: List[str] = []
        for report in self.detect_drift():
            if report.decision_key not in seen:
                seen.append(report.decision_key)
        return seen

    # ── Integration hook ──────────────────────────────────────────────

    def reinfer_drifted_entries(
        self,
        *,
        llm_client: Optional[Any] = None,
        rate_limiter: Optional[Any] = None,
        entity_names: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Trigger the LLM filler to re-infer ONLY drifted sections.

        Integration hook for the spec's "drift → re-infer" loop. Calls
        ``ontology_llm_filler.infer_*`` for each section that has drift,
        not a full re-scan. The filler's ``infer_*`` functions re-scan at
        the section level (not per-key), so this re-infers whole sections —
        still a meaningful efficiency (e.g. only entity_properties drifts →
        scenarios / runtime_states are NOT re-inferred).

        Args:
            llm_client: optional AzureOpenAIClient (default: new instance,
                which will be unconfigured → rule-based fallback per spec
                横切原则).
            rate_limiter: optional RateLimiter (default: process singleton).
            entity_names: optional known entity names for LLM anchoring.

        Returns:
            Proposal dict with keys: project, generated_at, source,
            drifted_sections, and per-section proposal lists (only the
            drifted sections are populated; non-drifted sections are
            empty lists). ``source`` is "llm" when at least one LLM call
            succeeded, else "rule_fallback".
        """
        # Import here to avoid a circular import at module load time
        # (filler imports are heavy; the hook is rarely on the hot path).
        from semantic_harness._05_ontology.ontology_llm_filler import (
            infer_entity_properties,
            infer_navigation_preconditions,
            infer_runtime_states,
            infer_scenarios,
        )

        reports = self.detect_drift()
        drifted_sections = {r.section for r in reports}

        client = llm_client  # filler constructs its own default when None.
        rl = rate_limiter

        proposals: Dict[str, Any] = {
            "project": self.project_name,
            "generated_at": datetime.now(timezone.utc).isoformat(
                timespec="seconds",
            ),
            "source": "rule_fallback",
            "drifted_sections": sorted(drifted_sections),
            "entity_properties": [],
            "scenarios": [],
            "runtime_states": [],
            "navigation_preconditions": [],
        }

        if not drifted_sections:
            # Nothing drifted → no re-inference needed.
            return proposals

        if "entity_properties" in drifted_sections:
            proposals["entity_properties"] = infer_entity_properties(
                self.source_root,
                llm_client=client,
                rate_limiter=rl,
                entity_names=entity_names,
            )
        if "scenarios" in drifted_sections:
            proposals["scenarios"] = infer_scenarios(
                self.route_config_path or Path(),
                llm_client=client,
                rate_limiter=rl,
                fe_source_dir=(
                    self.source_root if self.source_root.exists() else None
                ),
            )
        if "runtime_states" in drifted_sections:
            proposals["runtime_states"] = infer_runtime_states(
                self.source_root,
                llm_client=client,
                rate_limiter=rl,
                entity_names=entity_names,
            )
        if "navigation_preconditions" in drifted_sections:
            proposals["navigation_preconditions"] = infer_navigation_preconditions(
                self.route_config_path or Path(),
                self.source_root if self.source_root.exists() else None,
                llm_client=client,
                rate_limiter=rl,
            )

        any_llm = (
            any(p.get("llm_inferred") for p in proposals["entity_properties"])
            or any(s.get("llm_inferred") for s in proposals["scenarios"])
            or any(r.get("llm_inferred") for r in proposals["runtime_states"])
            or any(
                p.get("llm_inferred")
                for p in proposals["navigation_preconditions"]
            )
        )
        proposals["source"] = "llm" if any_llm else "rule_fallback"
        return proposals


__all__ = [
    "DRIFT_BASELINE_MISSING",
    "DRIFT_CHANGED",
    "DRIFT_NEW_SOURCE",
    "DRIFT_SOURCE_MISSING",
    "DriftReport",
    "OntologyDriftDetector",
    "source_manifest_path",
]
