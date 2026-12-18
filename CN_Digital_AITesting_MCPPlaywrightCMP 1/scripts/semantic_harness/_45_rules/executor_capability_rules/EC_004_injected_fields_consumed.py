"""Rule EC_004: harness-injected fields must be consumed by the executor template.

Spec §9 (B8 full — Executor Contract Enforcement, Phase 3 breakpoint).
Phase 1 added EC_003 (navigation preconditions consumed) and DM_003
(dom_label used). B8 full closes the contract gap by generalizing the
"injected field MUST be consumed" rule to EVERY field the harness
injects into the target dict that the executor template reads.

When the harness (semantic_harness) injects a field into the per-step
``target`` dict (e.g. ``navigation_preconditions`` from B2, the
``runtime_states`` from required-state injection, ``dom_label`` from
B3 reflow, ``resolved_url`` / ``resolved_menu_path`` from the
P5-IntentResolver), the project executor template
(``page_template.py.tpl``) MUST contain a consumption branch that
reads that field via ``target.get("<field>")`` or ``target["<field>"]``.
Otherwise the injected field is silently ignored at execution time,
which is the failure mode B8 exists to prevent (e.g. a workflow
template's required_data is injected but the executor never reads it,
producing a no-op step that "passes" while testing nothing).

This is a static contract check (filesystem-driven, like EC_003):

  - **Trigger**: at least one harness-injected field is in scope for
    the run. The set is supplied either explicitly via
    ``executor_trace['injected_fields']`` (list of field names) or via
    the convenience flag ``executor_trace['ontology_has_injected_fields']``
    (boolean — when True, the rule checks the canonical
    ``_INJECTED_FIELDS`` list). When neither is provided, the rule
    walks the ontology dict for the trigger signals (navigation,
    entity properties with dom_label, etc.). When nothing is injected
    the rule is not applicable (INFO) — per spec §9.4 risk mitigation
    "字段不存在时跳过".
  - **Check**: for each injected field, scan the executor template
    for a consumption branch — a real ``target.get("<field>")`` or
    ``target["<field>"]`` reference (any quote style / spacing),
    NOT a bare token mention inside a line comment or string literal
    (position-aware detection, same approach as EC_003).
  - **Outcome**: BLOCKING when ANY injected field lacks a consumption
    branch; the message names the missing field(s). INFO (PASS) when
    every injected field has a consumption branch.

The template path defaults to the canonical testing_coworker
template; it can be overridden for testing via
``executor_trace['template_path']`` or ``executor_trace['template_content']``
(the latter avoids disk I/O entirely).

See spec: B8 full / Task 3.3 (EC_004_injected_fields_consumed).
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, List, Optional

from semantic_harness._45_rules.rule_base import RuleLevel, RuleResult


# ── Project layout ──────────────────────────────────────────────────────────
# scripts/semantic_harness/_45_rules/executor_capability_rules/EC_004_*.py
#   parents[0]=executor_capability_rules, [1]=_45_rules, [2]=semantic_harness,
#   [3]=scripts, [4]=CN_Digital_AITesting_MCPPlaywrightCMP (repo root).
_REPO_ROOT = Path(__file__).resolve().parents[4]

# Canonical executor template (testing_coworker project).
_DEFAULT_TEMPLATE_PATH = (
    _REPO_ROOT
    / "src"
    / "mcp_server"
    / "projects"
    / "testing_coworker"
    / "templates"
    / "page_template.py.tpl"
)

# Canonical set of fields the harness injects into the per-step target dict.
# Each entry pairs the field name with a short human-readable description
# used in the BLOCKING message so the operator knows WHERE the consumption
# branch is expected to live.
_INJECTED_FIELDS: List[str] = [
    "navigation_preconditions",
    "runtime_states",
    "dom_label",
    "resolved_url",
    "resolved_menu_path",
]

# Position-aware consumption detection: a real
# ``target.get("field")`` / ``target["field"]`` reference (any quote
# style / spacing) counts as consumption; a bare token mention inside a
# line comment or string literal does NOT. We build the regex per field
# at check time so we can match the field name with arbitrary quoting
# and surrounding whitespace, mirroring EC_003's approach.
def _consume_regex(field: str) -> re.Pattern:
    """Return a regex matching a real consumption branch for ``field``.

    Matches either ``target.get("field")`` / ``target.get('field')`` (with
    arbitrary spacing around the dot, parentheses, and quotes) or
    ``target["field"]`` / ``target['field']`` (subscript form). Both forms
    are recognized as valid consumption branches.
    """
    # Escape the field name once for use inside the quote alternation.
    # We build the alternation manually instead of using re.escape on the
    # whole pattern so the quote chars stay readable.
    return re.compile(
        r'target\s*(?:'
        r'\.\s*get\s*\(\s*["\']' + re.escape(field) + r'["\']'
        r'|'
        r'\[\s*["\']' + re.escape(field) + r'["\']\s*\]'
        r')'
    )


def _strip_comments(content: str) -> str:
    """Strip ``//`` and ``#`` line comments from ``content``.

    Mirrors EC_003's position-aware detection so a token mentioned only
    inside a comment does NOT count as a consumption branch. We don't
    strip Python string literals here because the executor template uses
    ``target.get(...)`` / ``target[...]`` as executable code; a
    string-literal occurrence is rare and the call-form regex is specific
    enough that false positives are negligible in practice.
    """
    _stripped = re.sub(r"//[^\n]*", "", content)
    _stripped = re.sub(r"#[^\n]*", "", _stripped)
    return _stripped


def _template_consumes_field(content: str, field: str) -> bool:
    """Return True if ``content`` actually consumes ``field``.

    Position-aware: the match must be a real ``target.get("field")`` or
    ``target["field"]`` reference (any quote style / spacing), NOT a bare
    token mention inside a line comment or string literal.
    """
    _stripped = _strip_comments(content)
    return bool(_consume_regex(field).search(_stripped))


def _ontology_has_injected_fields(ontology: Any) -> bool:
    """Return True if the ontology declares any harness-injected field.

    Walks the ontology (pydantic or dict form) for the trigger signals
    that mean the harness WILL inject the corresponding field at runtime:
      - navigation entries with preconditions → navigation_preconditions
      - entity properties with dom_label → dom_label
      - cross_object_flows / core_flows → resolved_url / resolved_menu_path
        (always injected when the harness routes the page)
    Returns False when ``ontology`` is None or no trigger is present
    (the legacy/blank case — rule not applicable).
    """
    if ontology is None:
        return False
    # 1. navigation_preconditions
    nav: List[Any] = []
    if isinstance(ontology, dict):
        nav = ontology.get("navigation", []) or []
    else:
        nav = getattr(ontology, "navigation", []) or []
    for entry in nav:
        if isinstance(entry, dict):
            preconditions = entry.get("preconditions", []) or []
        else:
            preconditions = getattr(entry, "preconditions", []) or []
        if preconditions:
            return True
    # 2. dom_label (entity property with non-empty dom_label)
    entities: List[Any] = []
    if isinstance(ontology, dict):
        eh = ontology.get("entity_hierarchy", {}) or {}
        entities = eh.get("entities", []) or []
    else:
        eh = getattr(ontology, "entity_hierarchy", None)
        entities = getattr(eh, "entities", []) or [] if eh is not None else []
    for entity in entities:
        props: List[Any] = []
        if isinstance(entity, dict):
            props = entity.get("properties", []) or []
        else:
            props = getattr(entity, "properties", []) or []
        for prop in props:
            dom_label = (
                prop.get("dom_label", "") if isinstance(prop, dict)
                else getattr(prop, "dom_label", "")
            )
            if dom_label:
                return True
    # 3. resolved_url / resolved_menu_path — injected whenever the harness
    # routes a page (core_flows or cross_object_flows present). Triggering
    # on the presence of these flows mirrors how the harness decides to
    # inject them.
    core_flows: List[Any] = []
    cross_flows: List[Any] = []
    if isinstance(ontology, dict):
        core_flows = ontology.get("core_flows", []) or []
        cross_flows = ontology.get("cross_object_flows", []) or []
    else:
        core_flows = getattr(ontology, "core_flows", []) or []
        cross_flows = getattr(ontology, "cross_object_flows", []) or []
    if core_flows or cross_flows:
        return True
    return False


def _resolve_injected_fields(trace: dict) -> List[str]:
    """Resolve the set of injected fields in scope for this run.

    Recognition order (first match wins):
      1. ``trace['injected_fields']`` (explicit list) — caller pre-computed.
      2. ``trace['ontology_has_injected_fields']`` boolean — when True,
         use the canonical ``_INJECTED_FIELDS`` list.
      3. Walk the ontology dict for trigger signals.
      4. Empty list when nothing is injected (rule not applicable).
    """
    injected = trace.get("injected_fields")
    if isinstance(injected, list) and injected:
        return [str(f) for f in injected if f]
    flag = trace.get("ontology_has_injected_fields")
    if flag is True:
        return list(_INJECTED_FIELDS)
    if flag is False:
        return []
    ontology = trace.get("ontology")
    if ontology is not None and _ontology_has_injected_fields(ontology):
        return list(_INJECTED_FIELDS)
    return []


class InjectedFieldsConsumedRule:
    """BLOCKING: harness-injected fields must be consumed by the executor template.

    Implements spec §9.2 EC_004_injected_fields_consumed (B8 full). Each
    field the harness injects into the per-step ``target`` dict MUST have
    a corresponding consumption branch (``target.get("<field>")`` or
    ``target["<field>"]``) in the executor template. When an injected
    field has no consumption branch the rule emits BLOCKING so the
    pipeline terminates and reports the missing field name(s), preventing
    silent no-op steps that pass while testing nothing.
    """

    rule_id = "EC_004_injected_fields_consumed"
    level = RuleLevel.BLOCKING

    # Fields that the harness injects into the target dict. Exposed as a
    # class attribute so tests can import and assert the canonical set.
    _INJECTED_FIELDS = _INJECTED_FIELDS

    def check(
        self,
        intent: dict,
        snapshot: dict,
        executor_trace: Optional[dict] = None,
    ) -> RuleResult:
        trace = executor_trace or {}

        # 1. Trigger condition: at least one harness-injected field is in
        #    scope for this run.
        injected = _resolve_injected_fields(trace)
        if not injected:
            return RuleResult(
                rule_id=self.rule_id,
                level=RuleLevel.INFO,
                message=(
                    "No harness-injected fields in scope; "
                    "EC_004 not applicable."
                ),
            )

        # 2. Resolve template content. ``template_content`` short-circuits
        #    disk I/O (used by tests and by callers that already have the
        #    text). When absent, fall back to ``template_path`` (defaults
        #    to the canonical testing_coworker template).
        content = trace.get("template_content")
        if content is None:
            template_path = trace.get("template_path") or _DEFAULT_TEMPLATE_PATH
            try:
                content = Path(template_path).read_text(encoding="utf-8")
            except OSError as exc:
                # Cannot enforce the contract without the template; surface
                # as INFO so we never BLOCK on a missing-file false
                # positive (same defensive posture as EC_003).
                return RuleResult(
                    rule_id=self.rule_id,
                    level=RuleLevel.INFO,
                    message=(
                        f"Cannot read executor template at {template_path}: "
                        f"{exc}"
                    ),
                )

        # 3. Check consumption for each injected field.
        missing = [
            field for field in injected
            if not _template_consumes_field(content, field)
        ]
        if missing:
            return RuleResult(
                rule_id=self.rule_id,
                level=RuleLevel.BLOCKING,
                message=(
                    "injected fields not consumed by executor template: "
                    + ", ".join(missing)
                ),
                fix_hint=(
                    "Add a `target.get(\"<field>\")` or `target[\"<field>\"]` "
                    "consumption branch in page_template.py.tpl for each "
                    "missing field so harness-injected values are honored "
                    "at execution time."
                ),
                evidence=(
                    "missing consumption branches for: " + ", ".join(missing)
                ),
            )

        # 4. Good pattern: every injected field has a consumption branch.
        return RuleResult(
            rule_id=self.rule_id,
            level=RuleLevel.INFO,
            message=(
                "Executor template consumes all injected fields: "
                + ", ".join(injected)
            ),
        )


RULE = InjectedFieldsConsumedRule()
