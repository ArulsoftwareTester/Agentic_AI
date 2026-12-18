"""Rule DM_003: steps must use dom_label (not entity name) when dom_label exists.

Spec §9 (B8 — Executor Contract Enforcement, Phase 1 subset). When an
``EntityProperty`` carries a non-empty ``dom_label`` (B3 — DOM-Truth Field
Alignment), the pipeline MUST inject that dom_label into each step's
``semantic_locator.label`` so the verify engine searches the DOM for the
actual rendered text (e.g. "Case ID") instead of the semantic entity-name key
(e.g. "testCaseId"). The single authoritative injection site is
:func:`dom_label_resolver.inject_dom_labels_into_steps`, which the pipeline
(``run_pipeline._run_standardize_full_pipeline``) MUST call after the
standardize stage. If the pipeline does not wire that call, steps keep using
the entity name, causing the U1 Verify-Engine-error_message failure root
cause.

This is a static contract check (filesystem-driven, like DM_001/DM_002):

  - **Trigger**: the ontology (carried via ``executor_trace['ontology']``,
    or the convenience flag ``executor_trace['ontology_has_dom_labels']``)
    declares at least one EntityProperty with a non-empty ``dom_label``.
  - **Check**: scan ``run_pipeline.py`` for the call token
    ``inject_dom_labels_into_steps``. The pipeline path defaults to the
    canonical pipeline file; it can be overridden for testing via
    ``executor_trace['pipeline_path']`` or ``executor_trace['pipeline_content']``
    (the latter avoids disk I/O entirely).
  - **Skip-when-absent**: when the ontology carries no dom_labels the rule is
    not applicable (INFO) — per spec §9.4 risk mitigation: "字段不存在时跳过".

See spec: B8 / Task 1.5 (DM_003_dom_label_used).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, List, Optional

from semantic_harness._45_rules.rule_base import RuleLevel, RuleResult


# ── Project layout ──────────────────────────────────────────────────────────
# scripts/semantic_harness/_45_rules/domain_mapping_rules/DM_003_*.py
#   parents[0]=domain_mapping_rules, [1]=_45_rules, [2]=semantic_harness,
#   [3]=scripts, [4]=CN_Digital_AITesting_MCPPlaywrightCMP (repo root).
_REPO_ROOT = Path(__file__).resolve().parents[4]

# Canonical pipeline file.
_DEFAULT_PIPELINE_PATH = (
    _REPO_ROOT
    / "scripts"
    / "semantic_harness"
    / "_90_pipeline"
    / "run_pipeline.py"
)

# Token the pipeline must reference to be considered "consuming" dom_labels.
_INJECT_TOKEN = "inject_dom_labels_into_steps"


def _ontology_has_dom_labels(ontology: Any) -> bool:
    """Return True if any EntityProperty in ``ontology`` has a dom_label.

    Supports both a pydantic ``Ontology`` (attribute access) and a dict form
    loaded from YAML. Returns False when ``ontology`` is None or no property
    carries a non-empty ``dom_label`` (the legacy/no-reflow case).
    """
    if ontology is None:
        return False
    hierarchy = getattr(ontology, "entity_hierarchy", None)
    if hierarchy is None and isinstance(ontology, dict):
        hierarchy = ontology.get("entity_hierarchy")
    entities: List[Any] = []
    if isinstance(hierarchy, dict):
        entities = hierarchy.get("entities", []) or []
    else:
        entities = getattr(hierarchy, "entities", []) or []
    for entity in entities:
        props = (
            entity.get("properties", [])
            if isinstance(entity, dict)
            else (getattr(entity, "properties", []) or [])
        )
        for prop in props or []:
            dom_label = (
                prop.get("dom_label")
                if isinstance(prop, dict)
                else getattr(prop, "dom_label", "")
            )
            if dom_label:
                return True
    return False


def _pipeline_calls_inject(content: str) -> bool:
    """Return True if ``content`` references the dom_label inject token."""
    return _INJECT_TOKEN in content


class DomLabelUsedRule:
    """BLOCKING: use dom_label instead of entity name when dom_label exists.

    Implements spec §9.2 DM_003_dom_label_used and scenario
    "DM_003 blocks entity name when dom_label exists": WHEN a step uses the
    entity name to search AND the entity property has a dom_label, the rule
    emits BLOCKING and reports "use dom_label instead of entity name". The
    static proxy for "the step would use dom_label" is "the pipeline wires
    the inject call" — if the inject call is absent, no step can possibly
    carry a dom_label, so every dom_label-bearing property is a violation.
    """

    rule_id = "DM_003_dom_label_used"
    level = RuleLevel.BLOCKING

    def check(
        self,
        intent: dict,
        snapshot: dict,
        executor_trace: Optional[dict] = None,
    ) -> RuleResult:
        trace = executor_trace or {}

        # 1. Trigger condition: ontology declares dom_labels.
        #    An explicit flag wins (lets callers pre-compute the answer);
        #    otherwise inspect the ontology object directly.
        ontology = trace.get("ontology")
        has_dom_label = trace.get("ontology_has_dom_labels")
        if has_dom_label is None:
            has_dom_label = _ontology_has_dom_labels(ontology)
        if not has_dom_label:
            return RuleResult(
                rule_id=self.rule_id,
                level=RuleLevel.INFO,
                message=(
                    "Ontology declares no entity dom_labels; "
                    "DM_003 not applicable."
                ),
            )

        # 2. Resolve pipeline content. ``pipeline_content`` short-circuits
        #    disk I/O (used by tests and by callers that already have the text).
        content = trace.get("pipeline_content")
        if content is None:
            pipeline_path = trace.get("pipeline_path") or _DEFAULT_PIPELINE_PATH
            try:
                content = Path(pipeline_path).read_text(encoding="utf-8")
            except OSError as exc:
                # Cannot enforce the contract without the pipeline file;
                # surface as INFO so we never BLOCK on a missing-file false
                # positive.
                return RuleResult(
                    rule_id=self.rule_id,
                    level=RuleLevel.INFO,
                    message=(
                        f"Cannot read pipeline at {pipeline_path}: {exc}"
                    ),
                )

        # 3. Check the pipeline wires the inject call.
        if not _pipeline_calls_inject(content):
            return RuleResult(
                rule_id=self.rule_id,
                level=RuleLevel.BLOCKING,
                message="use dom_label instead of entity name",
                fix_hint=(
                    "Call `inject_dom_labels_into_steps` in "
                    "run_pipeline._run_standardize_full_pipeline (after "
                    "batch_standardize_cases) so steps carry dom_label (B3)."
                ),
                evidence=f"token '{_INJECT_TOKEN}' absent from pipeline",
            )

        # 4. Good pattern: pipeline injects dom_labels into steps.
        return RuleResult(
            rule_id=self.rule_id,
            level=RuleLevel.INFO,
            message="Pipeline injects dom_labels into steps.",
        )


RULE = DomLabelUsedRule()
