"""Project bootstrap — spec `ontology-llm-augmentation-and-scale`
Phase 4 SubTask 4.3.

LLM scans new project source code → matches templates → generates an
initial ontology. Per spec §"Requirement: Cross-Project Ontology
Template" Scenario: 新项目 bootstrap:

  - WHEN a user initialises an ontology for a new project
  - THEN the LLM scans the new project source (routes / components / API)
  - AND matches patterns against the existing template library
  - AND generates an initial ``ontology.yaml`` (each entry tagged with
    ``template_source: <template_id>``).

Per spec 横切原则 (cross-cutting fallback principle):
  - Rules are primary; LLM is a plugin. Every LLM feature MUST fall back
    to rule-based mode when the LLM API key is missing (the spec names
    ``OPENAI_API_KEY``; the harness' canonical client reads
    ``AZURE_OPENAI_API_KEY`` + ``AZURE_OPENAI_ENDPOINT`` — see
    ``AzureOpenAIClient.is_configured()``).
  - LLM call failures MUST NOT block the pipeline: log WARNING + fall
    back to rules (spec §4 Principle 6).
  - Generated entries are marked ``template_source: <template_id>`` and
    ``llm_inferred: true|false`` so a human reviewer can distinguish
    template-applied entries from scan-only evidence.

This module is a STANDALONE orchestrator — it does NOT modify the
existing pipeline files. It reuses:

  - ``ontology_llm_filler``'s rule-based extractors
    (``_extract_form_items`` / ``_extract_routes`` /
    ``_rule_based_runtime_states`` / ``_rule_based_scenarios`` /
    ``_extract_page_ready_selectors`` / ``_infer_detect_hints``) — it
    does NOT re-implement source scanning.
  - ``ontology_template_extractor``'s ``extract_all_templates`` /
    ``template_library_dir`` — it does NOT re-implement template
    loading.
  - The existing ``AzureOpenAIClient`` and the process-wide
    ``RateLimiter`` singleton — it does NOT create new LLM client /
    rate limiter implementations.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    import yaml
except ImportError:  # pragma: no cover - PyYAML is a project dependency
    yaml = None  # type: ignore

from semantic_harness._00_common.llm_client import AzureOpenAIClient
from semantic_harness._00_common.llm_rate_limiter import (
    RateLimitExceeded,
    get_rate_limiter,
)
from semantic_harness._05_ontology import ontology_llm_filler as _filler
from semantic_harness._05_ontology import (
    ontology_template_extractor as _extractor,
)

logger = logging.getLogger(__name__)


# ── Data classes ─────────────────────────────────────────────────────────


@dataclass
class ProjectScan:
    """Scanned evidence from a new project's source tree.

    Populated by ``ProjectBootstrapper.scan_project``. Each field mirrors
    the output of the corresponding ``ontology_llm_filler`` extractor so
    callers can inspect what was scanned without re-running extraction.
    """

    source_root: Path
    route_config_path: Optional[Path] = None
    entity_properties: List[Dict[str, Any]] = field(default_factory=list)
    routes: List[Dict[str, str]] = field(default_factory=list)
    scenarios: List[Dict[str, Any]] = field(default_factory=list)
    runtime_states: List[Dict[str, Any]] = field(default_factory=list)
    page_ready_selectors: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def entity_names(self) -> List[str]:
        """Unique entity names derived from the scanned Form.Item evidence."""
        seen: List[str] = []
        for p in self.entity_properties:
            name = (p.get("entity") or "").strip()
            if name and name not in seen:
                seen.append(name)
        return seen


@dataclass
class TemplateMatch:
    """A single (template, scanned-evidence) match with a confidence score.

    ``variables`` maps template variable names to the project-specific
    values filled in from the scan (e.g. ``{"entity_name": "Account"}``).
    ``confidence`` is a 0..1 score computed by the field-overlap
    heuristic; the LLM may bump it during enhancement. ``llm_inferred``
    is True when the LLM actively chose this template for the evidence
    (rule-based matches keep it False).
    """

    template_id: str
    template_kind: str  # entity / scenario / workflow
    confidence: float
    variables: Dict[str, str]
    matched_evidence: List[Dict[str, Any]]
    template: Dict[str, Any]
    llm_inferred: bool = False


# ── Public API: ProjectBootstrapper ──────────────────────────────────────


class ProjectBootstrapper:
    """Bootstrap an initial ontology for a new project from its source.

    Reuses ``ontology_llm_filler``'s extractors for source scanning and
    ``ontology_template_extractor``'s templates for pattern matching. LLM
    enhancement is optional and never raises (spec 横切原则).
    """

    def __init__(
        self,
        llm_client: Optional[AzureOpenAIClient] = None,
        rate_limiter: Optional[Any] = None,
    ) -> None:
        # Reuse a single client/limiter across all LLM calls. Defaults
        # mirror ``ontology_llm_filler.generate_proposals`` so behaviour
        # is consistent with the existing pipeline.
        self._llm_client = (
            llm_client if llm_client is not None else AzureOpenAIClient()
        )
        self._rate_limiter = (
            rate_limiter if rate_limiter is not None else get_rate_limiter()
        )

    # ── scan_project ────────────────────────────────────────────────────

    def scan_project(
        self,
        source_root: Path,
        route_config_path: Optional[Path] = None,
    ) -> ProjectScan:
        """Scan a new project's source tree (reuses filler's extractors).

        Args:
            source_root: FE source root (e.g., ``../Web/src``).
            route_config_path: explicit routes config path. When ``None``
                the bootstrapper auto-discovers
                ``<source_root>/routes/routes.config.tsx`` (the testing
                _coworker convention).

        Returns:
            ``ProjectScan`` populated with entity properties, routes,
            scenarios, runtime_states, and page-ready selectors. Empty
            fields when the source tree is absent (degraded mode).
        """
        fe_src = Path(source_root)
        if route_config_path is None:
            candidate = fe_src / "routes" / "routes.config.tsx"
            if candidate.exists():
                route_config_path = candidate

        # Reuse the filler's rule-based extractors. These are the
        # LLM-free fallback AND the evidence used for template matching.
        entity_props = _filler._extract_form_items(fe_src)
        routes = (
            _filler._extract_routes(route_config_path)
            if route_config_path is not None
            else []
        )
        detect_hints = (
            _filler._infer_detect_hints(fe_src) if fe_src.exists() else {}
        )
        scenarios = _filler._rule_based_scenarios(
            routes, detect_hints=detect_hints
        )
        runtime_states = _filler._rule_based_runtime_states(fe_src)
        page_ready = _filler._extract_page_ready_selectors(fe_src)

        return ProjectScan(
            source_root=fe_src,
            route_config_path=route_config_path,
            entity_properties=entity_props,
            routes=routes,
            scenarios=scenarios,
            runtime_states=runtime_states,
            page_ready_selectors=page_ready,
        )

    # ── match_templates ─────────────────────────────────────────────────

    def match_templates(
        self,
        scan: ProjectScan,
        template_dir: Optional[Path] = None,
    ) -> List[TemplateMatch]:
        """Match scanned evidence against the template library.

        Loads templates from ``template_dir`` (YAML files written by
        SubTask 4.1). When the directory is absent or empty, falls back
        to invoking
        ``ontology_template_extractor.extract_all_templates`` against
        the testing_coworker ontology (``write_files=False``) so the
        bootstrap is self-sufficient even before 4.1 has been run.

        Each match scores field overlap between the scan and the template
        (variables substituted). The LLM, when configured, may
        disambiguate low-confidence entity matches. LLM failures never
        raise — rule-based matches are returned unchanged.

        Args:
            scan: ``ProjectScan`` from ``scan_project``.
            template_dir: directory of YAML templates. ``None`` = default
                ``config/ontology_templates/``.

        Returns:
            List of ``TemplateMatch`` entries (one per scanned entity /
            scenario / workflow that matched a template). Empty when no
            templates were loaded.
        """
        templates = self._load_templates(template_dir)
        if not templates:
            logger.warning(
                "[bootstrap] no templates loaded from %s — bootstrap "
                "will produce scan-only ontology (no template_source tags)",
                template_dir or _extractor.template_library_dir(),
            )
            return []

        entity_templates = [t for t in templates if t.get("kind") == "entity"]
        scenario_templates = [
            t for t in templates if t.get("kind") == "scenario"
        ]
        workflow_templates = [
            t for t in templates if t.get("kind") == "workflow"
        ]

        matches: List[TemplateMatch] = []
        matches.extend(self._match_entities(scan, entity_templates))
        matches.extend(self._match_scenarios(scan, scenario_templates))
        matches.extend(self._match_workflows(scan, workflow_templates))

        # LLM enhancement (optional, never raises). Upgrades
        # low-confidence entity matches when the LLM is configured.
        matches = self._llm_enhance(scan, matches, templates)
        return matches

    # ── generate_ontology ──────────────────────────────────────────────

    def generate_ontology(
        self,
        project_name: str,
        scan: ProjectScan,
        matches: List[TemplateMatch],
    ) -> Dict[str, Any]:
        """Generate the initial ontology dict from the scan + matches.

        Each generated entry is marked with ``template_source:
        <template_id>`` (the template that produced it) and
        ``llm_inferred: true|false`` (whether the LLM enhanced the match).
        Entries with no template match are still included from the scan
        (marked ``template_source: null`` + ``llm_inferred: false``) so
        the human reviewer sees the full picture.

        Returns:
            Ontology dict with keys: ``project``, ``generated_at``,
            ``source``, ``entity_hierarchy``, ``core_flows``,
            ``workflow_templates``, ``runtime_states``, ``scenarios``,
            ``template_sources`` (sorted list of distinct template_ids).
        """
        any_llm = any(m.llm_inferred for m in matches)

        # ── entity_hierarchy.entities ──────────────────────────────────
        entities: List[Dict[str, Any]] = []
        seen_entities: set = set()
        for m in matches:
            if m.template_kind != "entity":
                continue
            ent_name = m.variables.get("entity_name", "")
            if not ent_name or ent_name in seen_entities:
                continue
            seen_entities.add(ent_name)
            entities.append({
                "name": ent_name,
                "id_field": "Id",
                "label_field": f"{ent_name}Name",
                "parent": m.variables.get("parent_entity") or None,
                "template_source": m.template_id,
                "llm_inferred": m.llm_inferred,
            })
        # Scan-only entities (no template matched).
        for name in scan.entity_names:
            if name in seen_entities:
                continue
            seen_entities.add(name)
            entities.append({
                "name": name,
                "id_field": "Id",
                "label_field": f"{name}Name",
                "parent": None,
                "template_source": None,
                "llm_inferred": False,
            })

        # ── core_flows ──────────────────────────────────────────────────
        core_flows: List[Dict[str, Any]] = []
        seen_targets: set = set()
        for m in matches:
            if m.template_kind != "scenario":
                continue
            for ev in m.matched_evidence:
                target = ev.get("target_url", "")
                if not target or target in seen_targets:
                    continue
                seen_targets.add(target)
                page_name = ev.get("page_name", "")
                action = m.template.get("action", "navigate")
                core_flows.append({
                    "name": f"{action} {page_name}".strip(),
                    "pages": [page_name] if page_name else [],
                    "entity": m.variables.get("entity", ""),
                    "action": action,
                    "ui_selector": m.variables.get("ui_selector", ""),
                    "priority": "P3",
                    "template_source": m.template_id,
                    "llm_inferred": m.llm_inferred,
                })
        # Scan-only routes (no scenario template matched).
        for sc in scan.scenarios:
            target = sc.get("target_url", "")
            if not target or target in seen_targets:
                continue
            seen_targets.add(target)
            page_name = sc.get("page_name", "")
            core_flows.append({
                "name": f"navigate {page_name}".strip(),
                "pages": [page_name] if page_name else [],
                "entity": "",
                "action": "navigate",
                "ui_selector": "",
                "priority": "P3",
                "template_source": None,
                "llm_inferred": False,
            })

        # ── workflow_templates ─────────────────────────────────────────
        workflow_templates: List[Dict[str, Any]] = []
        for m in matches:
            if m.template_kind != "workflow":
                continue
            tmpl = m.template
            workflow_id = tmpl.get("template_id", "").replace(
                "workflow_", "", 1,
            )
            workflow_templates.append({
                "id": workflow_id,
                "name": tmpl.get("workflow_kind", ""),
                "kind": tmpl.get("workflow_kind", ""),
                "steps": list(tmpl.get("steps", []) or []),
                "required_data": list(tmpl.get("required_data", []) or []),
                "expected_outcome": tmpl.get("expected_outcome", ""),
                "template_source": m.template_id,
                "llm_inferred": m.llm_inferred,
            })

        # ── runtime_states (scan-only, no template for these) ─────────
        runtime_states: List[Dict[str, Any]] = []
        for rs in scan.runtime_states:
            runtime_states.append({
                "page": rs.get("page", ""),
                "name": rs.get("name", ""),
                "detect": rs.get("detect", ""),
                "affects": list(rs.get("affects", []) or []),
                "template_source": None,
                "llm_inferred": False,
            })

        # ── scenarios (navigation_preconditions carry-over) ───────────
        scenarios: List[Dict[str, Any]] = []
        for sc in scan.scenarios:
            target = sc.get("target_url", "")
            scenarios.append({
                "target_url": target,
                "page_name": sc.get("page_name", ""),
                "navigation_preconditions": sc.get(
                    "navigation_preconditions", [],
                ),
                "template_source": None,
                "llm_inferred": False,
            })

        return {
            "project": project_name,
            "generated_at": datetime.now(timezone.utc).isoformat(
                timespec="seconds",
            ),
            "source": "llm" if any_llm else "rule_fallback",
            "entity_hierarchy": {"entities": entities},
            "core_flows": core_flows,
            "workflow_templates": workflow_templates,
            "runtime_states": runtime_states,
            "scenarios": scenarios,
            "template_sources": sorted({
                m.template_id for m in matches if m.template_id
            }),
        }

    # ── bootstrap (top-level) ──────────────────────────────────────────

    def bootstrap(
        self,
        project_name: str,
        source_root: Path,
        template_dir: Optional[Path] = None,
        config_dir: Optional[str] = None,
    ) -> Path:
        """Top-level: scan → match → generate → write initial ontology.yaml.

        Args:
            project_name: new project name (e.g., ``new_thing``).
            source_root: FE source root.
            template_dir: directory of YAML templates (``None`` = default).
            config_dir: override the scan_profiles directory for output
                (``None`` = default ``config/scan_profiles``).

        Returns:
            Path to the written ``<project>.ontology.yaml``.
        """
        if yaml is None:
            raise ImportError("PyYAML not installed. Run: pip install pyyaml")

        scan = self.scan_project(source_root)
        matches = self.match_templates(scan, template_dir)
        ontology = self.generate_ontology(project_name, scan, matches)
        out_path = initial_ontology_path(project_name, config_dir)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        text = yaml.safe_dump(ontology, sort_keys=False, allow_unicode=True)
        out_path.write_text(text, encoding="utf-8")
        logger.info(
            "[bootstrap] wrote initial ontology for project=%s to %s "
            "(entities=%d, core_flows=%d, workflows=%d, "
            "template_sources=%s)",
            project_name, out_path,
            len(ontology["entity_hierarchy"]["entities"]),
            len(ontology["core_flows"]),
            len(ontology["workflow_templates"]),
            ontology["template_sources"],
        )
        return out_path

    # ── Template loading ───────────────────────────────────────────────

    def _load_templates(
        self,
        template_dir: Optional[Path],
    ) -> List[Dict[str, Any]]:
        """Load templates from ``template_dir`` YAML files, or fall back.

        When ``template_dir`` is ``None`` or has no YAML files, invoke
        ``extract_all_templates`` against the testing_coworker ontology
        (``write_files=False``) to populate templates in-memory. This
        keeps the bootstrap self-sufficient even before SubTask 4.1 has
        been run.
        """
        if template_dir is not None and template_dir.exists():
            loaded: List[Dict[str, Any]] = []
            for yfile in sorted(template_dir.glob("*.yaml")):
                if yfile.name == "index.yaml":
                    continue
                try:
                    data = yaml.safe_load(
                        yfile.read_text(encoding="utf-8"),
                    )
                    if isinstance(data, dict):
                        loaded.append(data)
                except (OSError, yaml.YAMLError) as exc:
                    logger.warning(
                        "[bootstrap] failed to load template %s: %s",
                        yfile, exc,
                    )
            if loaded:
                return loaded

        # Fallback: extract templates from testing_coworker in-memory.
        logger.info(
            "[bootstrap] template_dir empty — extracting templates from "
            "testing_coworker ontology in-memory",
        )
        try:
            result = _extractor.extract_all_templates(
                "testing_coworker", write_files=False,
            )
        except Exception as exc:
            logger.warning(
                "[bootstrap] in-memory template extraction failed: %s",
                exc,
            )
            return []
        return (
            list(result.get("entity_templates", []))
            + list(result.get("scenario_templates", []))
            + list(result.get("workflow_templates", []))
        )

    # ── Entity matching (field overlap scoring) ────────────────────────

    def _match_entities(
        self,
        scan: ProjectScan,
        entity_templates: List[Dict[str, Any]],
    ) -> List[TemplateMatch]:
        """Match scanned entities against entity templates by field overlap.

        For each scanned entity (grouped by the ``entity`` hint), score
        each entity template by substituting ``{entity_name}`` and
        counting fields whose pattern matches the scanned evidence. The
        highest-scoring template per entity wins (confidence >= 0.3
        required to emit a match; otherwise the entity goes scan-only).
        """
        if not entity_templates:
            return []

        # Group scanned Form.Item evidence by entity name.
        by_entity: Dict[str, List[Dict[str, Any]]] = {}
        for p in scan.entity_properties:
            ent = (p.get("entity") or "").strip()
            if ent:
                by_entity.setdefault(ent, []).append(p)

        matches: List[TemplateMatch] = []
        for ent_name, props in by_entity.items():
            best_score = 0.0
            best_template: Optional[Dict[str, Any]] = None
            best_vars: Dict[str, str] = {"entity_name": ent_name}
            for tmpl in entity_templates:
                score, variables = self._score_entity_template(
                    tmpl, ent_name, props,
                )
                if score > best_score:
                    best_score = score
                    best_template = tmpl
                    best_vars = variables
            if best_template is None or best_score < 0.3:
                continue
            matches.append(TemplateMatch(
                template_id=best_template.get("template_id", ""),
                template_kind="entity",
                confidence=best_score,
                variables=best_vars,
                matched_evidence=props,
                template=best_template,
                llm_inferred=False,
            ))
        return matches

    def _score_entity_template(
        self,
        template: Dict[str, Any],
        entity_name: str,
        props: List[Dict[str, Any]],
    ) -> Tuple[float, Dict[str, str]]:
        """Score field overlap between a scanned entity and a template.

        Substitutes ``{entity_name}`` in the template's
        ``entity_properties`` and counts how many fields have matching
        evidence in the scan. Returns ``(confidence 0..1, variables)``.
        """
        variables: Dict[str, str] = {"entity_name": entity_name}
        template_id = template.get("template_id", "")

        expected_props = template.get("entity_properties", []) or []
        if not expected_props:
            return 0.0, variables
        prop_template = expected_props[0]  # entity templates have 1 prop.

        # Expected label_field after substitution. Pattern: "<Entity>Name".
        label_pattern = str(prop_template.get("label_field", ""))
        expected_label = label_pattern.replace(
            "{entity_name}", entity_name,
        )
        # Find a scanned property whose name matches the expected label
        # (case-insensitive). When matched, fills the {field} variable.
        field_var = ""
        if expected_label and "{entity_name}" in label_pattern:
            for p in props:
                pname = (p.get("name") or "").strip()
                if pname.lower() == expected_label.lower():
                    field_var = pname
                    break
        if field_var:
            variables["field"] = field_var

        # Field-overlap scoring (each template field counts as 1 point).
        matched_fields = 0
        total_fields = 0

        # Field 1: name (template's ``name`` field — should equal entity).
        name_pattern = str(prop_template.get("name", ""))
        if name_pattern:
            total_fields += 1
            if name_pattern.replace("{entity_name}", entity_name) == entity_name:
                matched_fields += 1

        # Field 2: id_field (default "Id" — every entity has one by
        # convention; scan can't verify, optimistic match).
        if prop_template.get("id_field"):
            total_fields += 1
            matched_fields += 1

        # Field 3: label_field pattern match.
        if expected_label and "{entity_name}" in label_pattern:
            total_fields += 1
            if field_var:
                matched_fields += 1

        # Field 4: parent (owned vs standalone distinction).
        parent_pattern = prop_template.get("parent")
        if parent_pattern is not None:
            total_fields += 1
            if parent_pattern is None:
                # standalone template: parent=None matches the absence of
                # parent info in the scan.
                matched_fields += 1
            else:
                # owned template: parent is a {variable} — scan can't
                # verify; leave parent_entity empty (partial credit only).
                variables.setdefault("parent_entity", "")

        # Field 5: dom_selector_hint (template has a placeholder pattern).
        dom_hint = str(prop_template.get("dom_selector_hint", ""))
        if dom_hint:
            total_fields += 1
            if any(p.get("dom_selector_hint") for p in props):
                matched_fields += 1

        confidence = (
            matched_fields / total_fields if total_fields > 0 else 0.0
        )

        # Template-specific caps to keep scores meaningful. When the scan
        # can't verify parent info (FE source has no parent signal), all
        # three entity templates are equally uncertain — cap them at 0.4
        # so the LLM disambiguation path engages for entities without a
        # ``<Entity>Name`` property. ``named_entity`` with a Name property
        # wins on the raw score (no cap applies).
        if template_id == "named_entity" and not field_var:
            confidence = min(confidence, 0.4)
        elif template_id == "owned_entity":
            confidence = min(confidence, 0.4)
        elif template_id == "standalone_entity":
            confidence = min(confidence, 0.4)

        return confidence, variables

    # ── Scenario matching ──────────────────────────────────────────────

    def _match_scenarios(
        self,
        scan: ProjectScan,
        scenario_templates: List[Dict[str, Any]],
    ) -> List[TemplateMatch]:
        """Match scanned scenarios (routes) against scenario templates.

        Each non-login / non-catchall route matches the
        ``navigation_flow`` template by default (confidence 0.8 — the
        entry_page + navigation_target structure every route fits).
        Action-verb templates (``list_page_create`` etc.) win when the
        page_name or route path contains the verb (confidence 0.85).
        """
        if not scenario_templates:
            return []

        nav_template = next(
            (t for t in scenario_templates
             if t.get("template_id") == "navigation_flow"),
            None,
        )
        verb_templates: Dict[str, Dict[str, Any]] = {}
        for t in scenario_templates:
            action = (t.get("action") or "").strip()
            if action and action != "navigate":
                verb_templates[action] = t

        matches: List[TemplateMatch] = []
        for sc in scan.scenarios:
            target = sc.get("target_url", "")
            page_name = (sc.get("page_name") or "").strip()
            if not target or target in ("/login", "*"):
                continue

            text_blob = f"{target} {page_name}".lower()
            chosen_template = nav_template
            chosen_score = 0.8
            chosen_vars: Dict[str, str] = {
                "entity": page_name, "page": page_name, "ui_selector": "",
            }
            for verb, tmpl in verb_templates.items():
                if verb in text_blob:
                    chosen_template = tmpl
                    chosen_score = 0.85
                    chosen_vars["entity"] = page_name
                    chosen_vars["page"] = page_name
                    chosen_vars["ui_selector"] = page_name
                    if verb in ("create", "edit"):
                        chosen_vars.setdefault("form_field", "")
                    if verb == "delete":
                        chosen_vars.setdefault("confirm_label", "OK")
                    if verb in ("search", "filter"):
                        chosen_vars.setdefault("filter_keyword", "")
                    if verb == "export":
                        chosen_vars.setdefault("export_format", "xlsx")
                    break

            if chosen_template is None:
                continue

            matches.append(TemplateMatch(
                template_id=chosen_template.get("template_id", ""),
                template_kind="scenario",
                confidence=chosen_score,
                variables=chosen_vars,
                matched_evidence=[sc],
                template=chosen_template,
                llm_inferred=False,
            ))
        return matches

    # ── Workflow matching ──────────────────────────────────────────────

    def _match_workflows(
        self,
        scan: ProjectScan,
        workflow_templates: List[Dict[str, Any]],
    ) -> List[TemplateMatch]:
        """Suggest canonical workflow templates from scan signals.

        ``login`` matches when the scan has a ``/login`` route
        (confidence 0.9). ``form_submit`` matches when the scan has any
        Form.Item evidence (confidence 0.6). ``table_filter`` matches
        when the scan has a ``table_has_data`` runtime_state
        (confidence 0.5). Other workflow templates match at 0.4 when
        their kind keyword appears in any scanned page_name.
        """
        if not workflow_templates:
            return []

        has_login = any(
            r.get("target_url") == "/login" for r in scan.routes
        )
        has_form = bool(scan.entity_properties)
        has_table_state = any(
            rs.get("name") == "table_has_data" for rs in scan.runtime_states
        )
        scanned_text = " ".join(
            (r.get("page_name", "") + " " + r.get("target_url", ""))
            for r in scan.routes
        ).lower()

        matches: List[TemplateMatch] = []
        for tmpl in workflow_templates:
            tmpl_id = tmpl.get("template_id", "")
            kind = (tmpl.get("workflow_kind") or "").strip()
            score = 0.0
            if tmpl_id == "workflow_login" or kind == "login":
                score = 0.9 if has_login else 0.0
            elif tmpl_id == "workflow_form_submit" or kind == "form_submit":
                score = 0.6 if has_form else 0.0
            elif tmpl_id == "workflow_table_filter" or kind == "table_filter":
                score = 0.5 if has_table_state else 0.0
            else:
                # Generic fallback: match when the kind keyword appears
                # in the scanned route text.
                if kind and kind.replace("_", "") in scanned_text.replace("_", ""):
                    score = 0.4
            if score < 0.3:
                continue
            variables: Dict[str, str] = {v: "" for v in tmpl.get("variables", []) or []}
            matches.append(TemplateMatch(
                template_id=tmpl_id,
                template_kind="workflow",
                confidence=score,
                variables=variables,
                matched_evidence=[],
                template=tmpl,
                llm_inferred=False,
            ))
        return matches

    # ── LLM enhancement (never raises) ────────────────────────────────

    def _llm_enhance(
        self,
        scan: ProjectScan,
        matches: List[TemplateMatch],
        all_templates: List[Dict[str, Any]],
    ) -> List[TemplateMatch]:
        """LLM disambiguates low-confidence entity matches (never raises).

        For entity matches with confidence < 0.5, ask the LLM which
        template fits best. The LLM's choice replaces the rule-based
        pick when the LLM is configured + the call succeeds; the
        upgraded match is marked ``llm_inferred=True``. On any failure
        (no key, rate limit, parse error) the rule-based matches are
        returned unchanged.
        """
        if not self._llm_is_configured():
            return matches

        # Collect low-confidence entity matches for LLM disambiguation.
        low_conf_entity_matches = [
            m for m in matches
            if m.template_kind == "entity" and m.confidence < 0.5
        ]
        if not low_conf_entity_matches:
            return matches

        entity_templates_meta = [
            {"template_id": t.get("template_id", ""),
             "pattern_kind": t.get("pattern_kind", ""),
             "description": t.get("description", "")}
            for t in all_templates if t.get("kind") == "entity"
        ]
        if not entity_templates_meta:
            return matches

        prompt = self._build_llm_disambiguation_prompt(
            low_conf_entity_matches, entity_templates_meta,
        )
        try:
            self._rate_limiter.acquire_sync()
        except RateLimitExceeded as exc:
            logger.warning(
                "[bootstrap] LLM enhancement skipped (rate limit): %s",
                exc,
            )
            return matches
        try:
            response = self._llm_client(
                prompt, context="project_bootstrap.disambiguate",
            )
        except Exception as exc:
            logger.warning(
                "[bootstrap] LLM enhancement call failed: %s", exc,
            )
            return matches

        parsed = _parse_llm_json_array(
            response, context="bootstrap_disambiguation",
        )
        if not parsed:
            return matches

        # Map entity_name → LLM verdict (chosen template_id).
        verdict_by_entity: Dict[str, Dict[str, Any]] = {}
        for entry in parsed:
            ent = (entry.get("entity") or "").strip()
            tid = (entry.get("template_id") or "").strip()
            if ent and tid:
                verdict_by_entity[ent] = entry
        if not verdict_by_entity:
            return matches

        # Apply the LLM's verdict to the corresponding matches.
        new_matches: List[TemplateMatch] = []
        for m in matches:
            if m.template_kind != "entity":
                new_matches.append(m)
                continue
            ent_name = m.variables.get("entity_name", "")
            verdict = verdict_by_entity.get(ent_name)
            if not verdict:
                new_matches.append(m)
                continue
            chosen_id = verdict.get("template_id", "")
            chosen_template = next(
                (t for t in all_templates
                 if t.get("template_id") == chosen_id),
                None,
            )
            if chosen_template is None:
                new_matches.append(m)
                continue
            # Upgrade the match to the LLM-chosen template + bump
            # confidence + flag llm_inferred=True so generate_ontology
            # tags the entry correctly.
            new_matches.append(TemplateMatch(
                template_id=chosen_id,
                template_kind="entity",
                confidence=max(m.confidence, 0.7),
                variables=m.variables,
                matched_evidence=m.matched_evidence,
                template=chosen_template,
                llm_inferred=True,
            ))
        return new_matches

    def _build_llm_disambiguation_prompt(
        self,
        low_conf_matches: List[TemplateMatch],
        entity_templates_meta: List[Dict[str, Any]],
    ) -> str:
        """Build the LLM prompt for low-confidence entity disambiguation."""
        entities_block = json.dumps(
            [
                {
                    "entity": m.variables.get("entity_name", ""),
                    "properties": [
                        {"name": p.get("name"),
                         "dom_label": p.get("dom_label")}
                        for p in m.matched_evidence
                    ],
                }
                for m in low_conf_matches
            ],
            ensure_ascii=False,
            indent=2,
        )
        templates_block = json.dumps(
            entity_templates_meta, ensure_ascii=False, indent=2,
        )
        return (
            "You are an ontology engineer bootstrapping a new project. "
            "For each scanned entity below, pick the best-matching entity "
            "template from the template library. Return a JSON ARRAY where "
            "each element has keys: entity, template_id.\n"
            "- entity: the scanned entity name (verbatim from the input).\n"
            "- template_id: the chosen template's template_id from the "
            "template library.\n"
            "Return ONLY the JSON array — no prose, no code fences.\n\n"
            f"Scanned entities:\n{entities_block}\n\n"
            f"Entity templates:\n{templates_block}"
        )

    # ── Helpers ───────────────────────────────────────────────────────

    def _llm_is_configured(self) -> bool:
        """Whether the LLM client is configured (per spec 横切原则)."""
        try:
            return bool(self._llm_client.is_configured())
        except Exception:
            return False


# ── Output path helpers ─────────────────────────────────────────────────


def initial_ontology_path(
    project: str, config_dir: Optional[str] = None,
) -> Path:
    """Return the path to the initial ``<project>.ontology.yaml``.

    Sibling to ``<project>.ontology_updates_pending.yaml`` (mirrors
    ``ontology_llm_filler.pending_proposals_path`` so the bootstrap
    output lives alongside the pending-proposals file).
    """
    slug = project.strip().lower().replace(" ", "_")
    here = Path(__file__).resolve().parent  # .../_05_ontology
    cmp_root = here.parent.parent.parent  # → CMP repo root
    base = Path(config_dir) if config_dir else cmp_root / "config" / "scan_profiles"
    return base / f"{slug}.ontology.yaml"


# ── Helpers (LLM response parsing) ──────────────────────────────────────


def _parse_llm_json_array(
    response: str, context: str,
) -> List[Dict[str, Any]]:
    """Parse an LLM response as a JSON array of dicts.

    Tolerates surrounding prose / code fences by extracting the first
    ``[`` ... ``]`` block. Returns ``[]`` on any parse failure (logged
    WARNING). Mirrors ``ontology_llm_filler._parse_llm_json_array`` —
    re-implemented here so this module stays standalone.
    """
    if not response:
        return []
    text = response.strip()
    # Strip ```json ... ``` fences when present.
    fence = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    else:
        start = text.find("[")
        end = text.rfind("]")
        if start != -1 and end != -1 and end > start:
            text = text[start:end + 1]
    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            return [p for p in parsed if isinstance(p, dict)]
        return []
    except (json.JSONDecodeError, TypeError) as exc:
        logger.warning(
            "[bootstrap] failed to parse LLM JSON array (context=%s): %s",
            context, exc,
        )
        return []


__all__ = [
    "ProjectBootstrapper",
    "ProjectScan",
    "TemplateMatch",
    "initial_ontology_path",
]
