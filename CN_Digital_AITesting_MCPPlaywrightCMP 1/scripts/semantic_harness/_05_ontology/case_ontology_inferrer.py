"""Cases-only ontology inferrer (Phase E Task E4).

Infers a business ontology from DB Library test cases when the harness runs
in cases-only mode (external SUT with no local FE/BE source). The output
``inferred_ontology.json`` replaces the canonical
``config/scan_profiles/{project}.ontology.yaml`` (source: "source_ast") for
the run — the semantic_builder cases_only variant consumes it to build
``semantic_layer_bundle/intent_hints.json`` without source code.

Data source (spec "Cases-Driven Chain Completion"):
    ``POST /TestCase/GetTestCasePageList`` at the backend API, filtered by
    ProjectId (env var ``HARNESS_PROJECT_ID`` injected by HarnessBLL, with a
    ``Project/Get`` name-lookup fallback) and authenticated via
    ``HARNESS_LOGIN_USER``/``HARNESS_LOGIN_PASSWORD`` — the exact pattern used
    by ``batch_standardizer._get_backend_auth_headers`` and
    ``run_pipeline._load_all_case_ids_from_db``.

Verified response field names (TestCaseModel, Newtonsoft PascalCase):
    - ``Id``               — case id
    - ``TestName``         — case name (NOT "CaseName")
    - ``TestStepComplete`` — base64 JSON ``{"steps": [...]}`` (same storage
      format as ``TestCaseEntity.TestStepComplete``; decoded like
      ``batch_standardizer._load_original_tsc`` does)
    - ``TestCaseDetail``   — plain-text numbered step list ("1.Click ...")
    - ``Module``           — module/page tag (used as page grouping hint)

Extraction paths (per spec E4.2/E4.3):
    1. LLM — reuses the shared ``AzureOpenAIClient`` infra (AZURE_OPENAI_* /
       OPENAI_API_* env vars, set by HarnessBLL). Extracts entities
       (nouns), core_flows (verb+object) and cross_object_flows
       (multi-entity) using the canonical ontology schema vocabulary
       (``ontology_schema.BusinessOntology`` keys).
    2. Rule-based fallback — when the LLM is unreachable/errors, entities
       come from repeated step target labels, flows from step verbs, and
       cross_object_flows from cross-page case evidence. Spec-fixed rule
       criterion (do not change): ONE case hits when it mentions >= 2
       distinct page/Module entity nouns AND contains a page-switch verb —
       a navigate step, or a click pointing at a menu / another page of
       the case. Hit cases aggregate per page pair with traceable
       ``evidence_case_ids`` and ``source: "cases_only_rule"``.
       NEVER raises: the stage must degrade gracefully (spec E4.3).

LLM path enablement — env vars actually read by
``_00_common.llm_client.AzureOpenAIClient`` (the ``.env`` file is
auto-loaded via dotenv, so vars may be set in the process env or ``.env``):

    ========================  =============================================
    Env var                   Role
    ========================  =============================================
    OPENAI_API_KEY            API key — primary; presence of this OR
                              AZURE_OPENAI_API_KEY enables the LLM path
    OPENAI_API_BASE           Azure OpenAI endpoint URL (built-in default
                              applies when unset)
    OPENAI_API_VERSION        API version (default "2025-04-01-preview")
    OPENAI_DEPLOYMENT         deployment name (default "gpt-5.2")
    AZURE_OPENAI_API_KEY      alias fallback for OPENAI_API_KEY
    AZURE_OPENAI_ENDPOINT     alias fallback for OPENAI_API_BASE
    AZURE_OPENAI_DEPLOYMENT   alias fallback for OPENAI_DEPLOYMENT
    ========================  =============================================

The LLM path is attempted iff a key is configured (``OPENAI_API_KEY`` or
``AZURE_OPENAI_API_KEY``; the endpoint has a built-in default). Any LLM
failure — not configured, empty response, schema mismatch, exception —
degrades to the rule path above; never raises (spec E4.3).

The output carries ``run_guid`` (``HARNESS_RUN_GUID``) so the pipeline can
skip re-inference when the file already matches the current run.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# Provenance tag written into inferred_ontology.json and every intent entry
# built from it (spec E3.1b / E4.3: "source: cases_only_llm").
SOURCE_TAG = "cases_only_llm"

# Default page name when neither the case Module field nor step-level page
# info is present (Library cases frequently have no page metadata).
DEFAULT_PAGE = "Library"

# Provenance tag for rule-path cross_object_flows — kept distinct from the
# LLM path's SOURCE_TAG so rule output stays distinguishable end-to-end.
RULE_SOURCE_TAG = "cases_only_rule"

# Substrings that mark a click as a menu navigation ("Click header menu
# 'X'" / "Hover 'Parent' header menu then click 'Child'" — the unified nav
# step formats the case generator emits, see case_semantic_auditor §1.3).
_MENU_MARKERS = ("menu", "菜单")

# Action vocabulary — mirrors intent_extractor.ACTION_VOCABULARY so the
# intent entries built from the inferred ontology reuse the same 14-action
# vocabulary the dry_run_engine / dna_handshake expect.
ACTION_VOCABULARY = [
    "click", "fill", "verify", "navigate", "keyboard", "wait",
    "select", "scroll", "clear", "toggle", "upload", "hover",
    "drag", "submit",
]

# Verb → canonical intent action mapping for the rule-based path. Keys are
# lowercase verb stems matched at the start of a step action text.
_VERB_TO_ACTION: Dict[str, str] = {
    "click": "click", "tap": "click", "press": "click", "open": "click",
    "select": "select", "choose": "select", "pick": "select",
    "fill": "fill", "enter": "fill", "input": "fill", "type": "fill",
    "set": "fill",
    "verify": "verify", "check": "verify", "confirm": "verify",
    "expect": "verify", "assert": "verify",
    "upload": "upload", "attach": "upload",
    "hover": "hover",
    "clear": "clear",
    "toggle": "toggle", "switch": "toggle",
    "scroll": "scroll",
    "wait": "wait",
    "navigate": "navigate", "go": "navigate",
    "submit": "submit",
}

# High-level business verbs used to name core flows (verb+object).
_FLOW_VERBS = (
    "create", "add", "new", "edit", "update", "delete", "remove", "search",
    "filter", "export", "import", "view", "assign", "run", "execute",
    "login", "logout", "upload", "download", "approve", "reject", "submit",
)

# Quoted-label pattern: step action texts conventionally quote UI labels,
# e.g. Click header menu 'Test Case Library' (same convention
# case_importer.build_test_case_detail emits).
_QUOTED_LABEL_RE = re.compile(r"'([^']+)'")

# Step line pattern in TestCaseDetail: "1.Action text" (same pattern as
# batch_standardizer._parse_test_case_detail).
_STEP_LINE_RE = re.compile(r"^\s*(\d+)\s*[\.\)、]\s*(.+)$")


# ── DB Library access (backend-API pattern, spec E4.1) ──────────────────────

def _get_auth_headers(api_base: str) -> Dict[str, str]:
    """Reuse the batch_standardizer auth-header pattern (Bearer via User/Login)."""
    try:
        from semantic_harness._65_dryrun.batch_standardizer import (
            _get_backend_auth_headers,
        )
        return _get_backend_auth_headers(api_base)
    except ImportError:
        logger.warning(
            "[CaseOntologyInferrer] batch_standardizer unavailable — calling "
            "without auth (may 401)"
        )
        return {}


def _resolve_project_id(api_base: str, project_name: str) -> str:
    """Resolve the DB ProjectId for the current run.

    Priority: HARNESS_PROJECT_ID env var (injected by HarnessBLL) →
    Project/Get name-lookup fallback (same strategy as
    run_pipeline._load_all_case_ids_from_db).
    """
    project_id = os.environ.get("HARNESS_PROJECT_ID", "").strip()
    if project_id:
        return project_id
    if not api_base:
        return ""
    try:
        import requests  # type: ignore
    except ImportError:
        return ""
    try:
        resp = requests.get(
            f"{api_base.rstrip('/')}/Project/Get",
            headers=_get_auth_headers(api_base),
            timeout=30,
        )
        if resp.status_code != 200:
            return ""
        payload = resp.json()
        proj_list = payload.get("Data") if isinstance(payload, dict) else None
        if not isinstance(proj_list, list):
            return ""
        wanted = project_name.replace("_", " ").replace("-", " ").strip().lower()
        for pe in proj_list:
            if not isinstance(pe, dict):
                continue
            name = str(pe.get("Name") or "").strip()
            if name.replace("_", " ").replace("-", " ").strip().lower() == wanted:
                pid = str(pe.get("Id") or "")
                if pid:
                    return pid
    except Exception as exc:  # noqa: BLE001 — lookup is best-effort
        logger.warning(
            "[CaseOntologyInferrer] Project/Get lookup failed: %s", exc,
        )
    return ""


def load_library_cases(api_base: str = "", project_name: str = "") -> List[Dict[str, Any]]:
    """Load all Library cases for the project from the backend API.

    Calls ``POST /TestCase/GetTestCasePageList`` (the proven-working
    endpoint per the P0-1 fix in run_pipeline._load_all_case_ids_from_db)
    with a ProjectId filter. Returns raw row dicts — callers decode steps
    with :func:`decode_case_steps`.

    Returns an empty list on any failure (backend unreachable, requests not
    installed, HTTP error) — the caller logs and the stage degrades.
    """
    if not api_base:
        logger.warning("[CaseOntologyInferrer] no --api-base — cannot load Library cases")
        return []
    try:
        import requests  # type: ignore
    except ImportError:
        logger.warning("[CaseOntologyInferrer] requests not installed — cannot load Library cases")
        return []

    auth_headers = _get_auth_headers(api_base)
    project_id = _resolve_project_id(api_base, project_name)
    if not project_id:
        logger.warning(
            "[CaseOntologyInferrer] HARNESS_PROJECT_ID not set and Project/Get "
            "lookup failed for %r — querying without project filter", project_name,
        )

    body: Dict[str, Any] = {"PageIndex": 1, "PageSize": 10000}
    if project_id:
        body["ProjectId"] = project_id

    url = f"{api_base.rstrip('/')}/TestCase/GetTestCasePageList"
    try:
        resp = requests.post(url, json=body, headers=auth_headers, timeout=60)
    except Exception as exc:  # noqa: BLE001 — degrade gracefully
        logger.warning("[CaseOntologyInferrer] GetTestCasePageList failed: %s", exc)
        return []
    if resp.status_code != 200:
        logger.warning(
            "[CaseOntologyInferrer] GetTestCasePageList HTTP %d: %s",
            resp.status_code, resp.text[:200],
        )
        return []
    try:
        payload = resp.json()
    except (json.JSONDecodeError, ValueError) as exc:
        logger.warning("[CaseOntologyInferrer] GetTestCasePageList JSON error: %s", exc)
        return []

    data = payload.get("Data") if isinstance(payload, dict) else None
    if not isinstance(data, list):
        logger.warning("[CaseOntologyInferrer] GetTestCasePageList — unexpected Data type")
        return []
    logger.info(
        "[CaseOntologyInferrer] loaded %d Library case row(s) (ProjectId=%s)",
        len(data), project_id or "(none)",
    )
    return [row for row in data if isinstance(row, dict)]


def _parse_detail_steps(detail: str) -> List[Dict[str, Any]]:
    """Parse TestCaseDetail numbered lines into step dicts (fallback path)."""
    steps: List[Dict[str, Any]] = []
    if not detail:
        return steps
    for line in detail.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = line.strip()
        if not line:
            continue
        m = _STEP_LINE_RE.match(line)
        if m:
            steps.append({"step_no": int(m.group(1)), "action": m.group(2).strip()})
        else:
            steps.append({"step_no": len(steps) + 1, "action": line})
    return steps


def decode_case_steps(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Decode one case row's steps.

    Primary: ``TestStepComplete`` — base64 JSON ``{"steps": [...]}`` (same
    decode as batch_standardizer._load_original_tsc). Fallback: parse the
    ``TestCaseDetail`` numbered text lines. Returns [] when neither yields
    steps.
    """
    raw_tsc = row.get("TestStepComplete") or ""
    if raw_tsc and isinstance(raw_tsc, str):
        try:
            decoded = base64.b64decode(raw_tsc).decode("utf-8")
            obj = json.loads(decoded)
            steps = obj.get("steps") if isinstance(obj, dict) else None
            if isinstance(steps, list) and steps:
                return [s for s in steps if isinstance(s, dict)]
        except Exception as exc:  # noqa: BLE001 — fall through to detail text
            logger.warning(
                "[CaseOntologyInferrer] TestStepComplete decode failed for "
                "case %r: %s — falling back to TestCaseDetail",
                row.get("TestName") or row.get("Id"), exc,
            )
    return _parse_detail_steps(str(row.get("TestCaseDetail") or ""))


def group_steps_by_page(rows: List[Dict[str, Any]]) -> Dict[str, List[str]]:
    """Group step action texts by page.

    Page resolution order: step-level ``page`` key (when the TSC carries it)
    → case ``Module`` field → DEFAULT_PAGE. Returns {page: [action_text]}.
    """
    steps_by_page: Dict[str, List[str]] = {}
    for row in rows:
        if not isinstance(row, dict):  # E4.3 — never raise on junk rows
            continue
        module = str(row.get("Module") or "").strip()
        for step in decode_case_steps(row):
            action = str(step.get("action") or "").strip()
            if not action:
                continue
            page = str(step.get("page") or "").strip() or module or DEFAULT_PAGE
            steps_by_page.setdefault(page, []).append(action)
    return steps_by_page


# ── Rule-based extraction (fallback, spec E4.3) ─────────────────────────────

def _extract_quoted_labels(text: str) -> List[str]:
    """Return quoted UI labels inside a step action text."""
    return [m.strip() for m in _QUOTED_LABEL_RE.findall(text) if m.strip()]


def _normalize_entity(name: str) -> str:
    """Normalize a raw label into a PascalCase-ish entity name."""
    cleaned = re.sub(r"[^A-Za-z0-9 \u4e00-\u9fff]+", " ", name).strip()
    if not cleaned:
        return ""
    parts = cleaned.split()
    if len(parts) == 1:
        return parts[0][:64]
    return "".join(p[:1].upper() + p[1:] for p in parts)[:64]


def _step_action_verb(action_text: str) -> str:
    """Return the lowercase first verb of a step action text ('' if none)."""
    m = re.match(r"[A-Za-z]+", action_text.strip())
    return m.group(0).lower() if m else ""


def _intent_action_for_verb(verb: str) -> str:
    """Map a natural-language verb to the canonical intent action vocabulary."""
    return _VERB_TO_ACTION.get(verb, "click")


def _flow_slug(name: str) -> str:
    """Lowercase slug for flow ids ('Test Case Library' -> 'test_case_library')."""
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def _page_switch_steps(
    steps: List[Dict[str, Any]],
    page_nouns: set,
) -> List[Dict[str, str]]:
    """Return the page-switch steps of one case with their target pages.

    A step is a page switch (spec-fixed criterion) when:
      - its leading verb maps to the ``navigate`` intent action
        (``Navigate to 'X' page`` / ``Go to ...``), or
      - it clicks a menu (``menu``/``菜单`` in the text — covers both
        ``Click header menu 'X'`` and the dropdown
        ``Hover 'Parent' header menu then click 'Child'``), or
      - it clicks a quoted target naming another page noun of the same
        case (step ``page`` field / ``Module`` / a navigation target seen
        elsewhere in the case).

    Returns ``[{"kind", "target", "page"}]`` — kind in {navigate,
    menu_click, page_click}; target is the clicked/navigated-to quoted
    label ('' when the text quotes none); page is the step's own
    step-level ``page`` field ('' when absent).
    """
    switches: List[Dict[str, str]] = []
    for step in steps:
        action_text = str(step.get("action") or "").strip()
        if not action_text:
            continue
        own_page = str(step.get("page") or "").strip()
        lowered = action_text.lower()
        labels = _extract_quoted_labels(action_text)
        verb = _step_action_verb(action_text)
        if _VERB_TO_ACTION.get(verb, "") == "navigate":
            switches.append({
                "kind": "navigate",
                "target": labels[-1] if labels else "",
                "page": own_page,
            })
            continue
        # Click-family step (leading verb or an explicit mid-text click,
        # e.g. "Hover 'Parent' header menu then click 'Child'").
        if _VERB_TO_ACTION.get(verb, "") == "click" or re.search(r"\bclick\b", lowered):
            if any(m in lowered for m in _MENU_MARKERS):
                switches.append({
                    "kind": "menu_click",
                    "target": labels[-1] if labels else "",
                    "page": own_page,
                })
                continue
            for label in labels:
                if label in page_nouns and label != own_page:
                    switches.append({
                        "kind": "page_click",
                        "target": label,
                        "page": own_page,
                    })
                    break
    return switches


def rule_based_cross_object_flows(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Cross-page flow inference from Library case rows (rule fallback).

    Spec-fixed criterion — ONE case hits when it mentions >= 2 distinct
    page/Module entity nouns AND contains at least one page-switch step
    (navigate, or a click pointing at a menu / another page of the case;
    see :func:`_page_switch_steps`). Page/Module nouns come from the
    already-decoded step data only — step-level ``page`` fields, the case
    ``Module`` field, and quoted navigation targets inside step texts —
    reusing :func:`decode_case_steps`; no new parsing is invented.

    Hit cases aggregate per (from_page, to_page) pair;
    ``evidence_case_ids`` lists every case id proving the pair (first-seen
    order, deduplicated). Entry fields mirror the LLM path's
    cross_object_flows shape (id / parent_entity / child_entity /
    relationship_type / detection_source / detection_detail / parent_page /
    child_page) plus ``source`` and ``evidence_case_ids``;
    ``detection_source``/``source`` are ``cases_only_rule`` so rule output
    stays distinguishable from LLM output downstream.

    Never raises — any internal failure degrades to [] (spec E4.3).
    """
    flows: List[Dict[str, Any]] = []
    try:
        pair_evidence: Dict[tuple, Dict[str, Any]] = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            module = str(row.get("Module") or "").strip()
            steps = decode_case_steps(row)
            base_nouns = {module} if module else set()
            for step in steps:
                sp = str(step.get("page") or "").strip()
                if sp:
                    base_nouns.add(sp)
            # Navigation targets seen in the case are page nouns too
            # (spec noun source: decoded step text).
            nav_targets = set()
            for step in steps:
                action_text = str(step.get("action") or "").strip()
                if not action_text:
                    continue
                lowered = action_text.lower()
                verb = _step_action_verb(action_text)
                is_nav = _VERB_TO_ACTION.get(verb, "") == "navigate"
                is_menu_click = (
                    (_VERB_TO_ACTION.get(verb, "") == "click"
                     or re.search(r"\bclick\b", lowered))
                    and any(m in lowered for m in _MENU_MARKERS)
                )
                if is_nav or is_menu_click:
                    labels = _extract_quoted_labels(action_text)
                    if labels:
                        nav_targets.add(labels[-1])
            page_nouns = base_nouns | nav_targets
            switches = _page_switch_steps(steps, page_nouns)
            if len(page_nouns) < 2 or not switches:
                continue
            first = switches[0]
            from_page = first["page"] or module
            to_page = first["target"]
            if not from_page:
                from_page = next(
                    (n for n in sorted(page_nouns) if n != to_page), "")
            if not to_page:
                to_page = next(
                    (n for n in sorted(page_nouns) if n != from_page), "")
            if not from_page or not to_page or from_page == to_page:
                sorted_nouns = sorted(page_nouns)
                if len(sorted_nouns) < 2:
                    continue
                from_page, to_page = sorted_nouns[0], sorted_nouns[1]
            case_id = row.get("Id")
            if case_id:
                acc = pair_evidence.setdefault(
                    (from_page, to_page),
                    {"case_ids": [], "seen": set(), "kinds": set()},
                )
                key = str(case_id)
                if key not in acc["seen"]:
                    acc["seen"].add(key)
                    acc["case_ids"].append(case_id)
                acc["kinds"].add(first["kind"])
        for (parent, child), acc in sorted(pair_evidence.items()):
            flows.append({
                "id": f"case_{_flow_slug(parent)}_to_{_flow_slug(child)}",
                "parent_entity": parent,
                "child_entity": child,
                "relationship_type": "one_to_many",
                "detection_source": RULE_SOURCE_TAG,
                "detection_detail": (
                    "cross-page case steps (" + ", ".join(sorted(acc["kinds"])) + ")"
                ),
                "parent_page": parent,
                "child_page": child,
                "pages": [parent, child],
                "source": RULE_SOURCE_TAG,
                "evidence_case_ids": acc["case_ids"],
            })
    except Exception as exc:  # noqa: BLE001 — rule path must never raise (E4.3)
        logger.warning(
            "[CaseOntologyInferrer] rule cross_object_flows inference failed: "
            "%s — degrading to empty list", exc,
        )
        return []
    if flows:
        logger.info(
            "[CaseOntologyInferrer] rule cross_object_flows: %d flow(s) from "
            "%d evidence case(s)", len(flows),
            sum(len(f["evidence_case_ids"]) for f in flows),
        )
        for f in flows:
            logger.debug(
                "[CaseOntologyInferrer] cross flow %s: %s -> %s "
                "(evidence_case_ids=%s, detail=%s)",
                f["id"], f["parent_page"], f["child_page"],
                f["evidence_case_ids"], f["detection_detail"],
            )
    else:
        logger.debug(
            "[CaseOntologyInferrer] rule cross_object_flows: no cross-page "
            "case evidence in %d row(s)", len(rows),
        )
    return flows


def rule_based_ontology(
    steps_by_page: Dict[str, List[str]],
    rows: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Rule-based ontology extraction from step action texts.

    - entities: from quoted target labels (repeated across steps) + page names
    - core_flows: verb+object per (verb, entity) pair observed in steps
    - cross_object_flows: spec-fixed rule over the raw case ``rows`` —
      >= 2 distinct page/Module entity nouns in ONE case plus a
      page-switch verb (navigate, or a click pointing at a menu / another
      page), with traceable evidence_case_ids; see
      :func:`rule_based_cross_object_flows`. Requires ``rows`` —
      ``steps_by_page`` alone has already merged case boundaries, so
      without rows the cross list stays empty.

    Never raises; returns the ontology dict (same keys as the LLM path).
    """
    label_counter: Counter = Counter()
    flow_counter: Counter = Counter()
    entity_pages: Dict[str, set] = {}

    for page, actions in steps_by_page.items():
        for action_text in actions:
            labels = _extract_quoted_labels(action_text)
            verb = _step_action_verb(action_text)
            for label in labels:
                entity = _normalize_entity(label)
                if not entity:
                    continue
                label_counter[entity] += 1
                entity_pages.setdefault(entity, set()).add(page)
            if labels and verb in _FLOW_VERBS:
                entity = _normalize_entity(labels[0])
                if entity:
                    flow_counter[(verb, entity)] += 1

    entities = [
        {"name": name, "pages": sorted(entity_pages.get(name, set()))}
        for name, _count in label_counter.most_common()
    ]

    core_flows = [
        {
            "name": f"{verb.capitalize()} {entity}",
            "pages": sorted(entity_pages.get(entity, set())),
            "priority": "P3",
            "entity": entity,
            "action": _intent_action_for_verb(verb),
        }
        for (verb, entity), _count in sorted(flow_counter.items())
    ]

    cross_object_flows = rule_based_cross_object_flows(list(rows or []))

    return {
        "entities": entities,
        "core_flows": core_flows,
        "cross_object_flows": cross_object_flows,
    }


# ── LLM extraction (primary, spec E4.2) ─────────────────────────────────────

def _build_llm_prompt(steps_by_page: Dict[str, List[str]]) -> str:
    """Build the ontology-extraction prompt (schema vocabulary note included)."""
    lines: List[str] = [
        "You are analyzing UI test case steps to infer a business ontology.",
        "Extract:",
        "- entities: business nouns the steps act on (UI labels, page subjects)",
        "- core_flows: verb+object operations (e.g. 'Create User', 'Edit Multiplier')",
        "- cross_object_flows: relationships spanning two entities "
        "(e.g. 'assign user to account'), one_to_many unless clearly otherwise",
        "",
        "Return ONLY a JSON object with exactly these keys:",
        '{"entities": [{"name": "...", "pages": ["..."]}],',
        ' "core_flows": [{"name": "...", "pages": ["..."], "entity": "...", '
        '"action": "click|fill|verify|navigate|select|submit|upload|clear|toggle|hover"}],',
        ' "cross_object_flows": [{"id": "...", "parent_entity": "...", '
        '"child_entity": "...", "relationship_type": "one_to_many", '
        '"detection_source": "cases_only_llm"}]}',
        "",
        "Steps grouped by page:",
    ]
    for page, actions in steps_by_page.items():
        lines.append(f"\n[{page}]")
        for action in actions[:80]:  # cap per page to keep the prompt bounded
            lines.append(f"- {action}")
    return "\n".join(lines)


def _strip_code_fences(text: str) -> str:
    """Strip markdown code fences an LLM may wrap the JSON in."""
    t = text.strip()
    if t.startswith("```"):
        t = re.sub(r"^```[a-zA-Z]*\s*", "", t)
        t = re.sub(r"\s*```$", "", t)
    return t.strip()


def _coerce_llm_ontology(obj: Any) -> Optional[Dict[str, Any]]:
    """Validate/coerce the LLM JSON into the ontology dict shape (None if bad)."""
    if not isinstance(obj, dict):
        return None
    entities = obj.get("entities")
    core_flows = obj.get("core_flows")
    cross_object_flows = obj.get("cross_object_flows")
    if not isinstance(entities, list) or not isinstance(core_flows, list):
        return None
    clean_entities = [
        {"name": str(e.get("name", "")).strip(), "pages": [str(p) for p in (e.get("pages") or []) if str(p).strip()]}
        for e in entities if isinstance(e, dict) and str(e.get("name", "")).strip()
    ]
    clean_flows = [
        {
            "name": str(f.get("name", "")).strip(),
            "pages": [str(p) for p in (f.get("pages") or []) if str(p).strip()],
            "priority": str(f.get("priority", "P3")) if f.get("priority") else "P3",
            "entity": str(f.get("entity", "") or ""),
            "action": str(f.get("action", "") or ""),
        }
        for f in core_flows
        if isinstance(f, dict) and str(f.get("name", "")).strip()
    ]
    clean_cross: List[Dict[str, Any]] = []
    if isinstance(cross_object_flows, list):
        for c in cross_object_flows:
            if not isinstance(c, dict):
                continue
            parent = str(c.get("parent_entity", "")).strip()
            child = str(c.get("child_entity", "")).strip()
            if not parent or not child:
                continue
            clean_cross.append({
                "id": str(c.get("id", "")).strip() or f"case_{parent.lower()}_to_{child.lower()}",
                "parent_entity": parent,
                "child_entity": child,
                "relationship_type": str(c.get("relationship_type", "one_to_many") or "one_to_many"),
                "detection_source": SOURCE_TAG,
                "detection_detail": str(c.get("detection_detail", "") or ""),
                "parent_page": str(c.get("parent_page", "") or ""),
                "child_page": str(c.get("child_page", "") or ""),
            })
    return {
        "entities": clean_entities,
        "core_flows": clean_flows,
        "cross_object_flows": clean_cross,
    }


def llm_extract_ontology(
    steps_by_page: Dict[str, List[str]],
    llm_client: Any,
) -> Optional[Dict[str, Any]]:
    """LLM extraction path. Returns the ontology dict or None on any failure.

    Uses the shared AzureOpenAIClient (``client(prompt) -> str``, never
    raises per spec §4 Principle 6) — no new client is invented.
    """
    if llm_client is None:
        return None
    try:
        if hasattr(llm_client, "is_configured") and not llm_client.is_configured():
            logger.info(
                "[CaseOntologyInferrer] LLM client not configured — using rule-based extraction"
            )
            return None
        prompt = _build_llm_prompt(steps_by_page)
        raw = llm_client(prompt)
        if not raw:
            logger.warning(
                "[CaseOntologyInferrer] LLM returned empty response — using rule-based extraction"
            )
            return None
        obj = json.loads(_strip_code_fences(raw))
        ontology = _coerce_llm_ontology(obj)
        if ontology is None:
            logger.warning(
                "[CaseOntologyInferrer] LLM response did not match the ontology "
                "schema — using rule-based extraction"
            )
            return None
        return ontology
    except Exception as exc:  # noqa: BLE001 — LLM failure must never crash the stage
        logger.warning(
            "[CaseOntologyInferrer] LLM extraction failed (%s) — using rule-based extraction",
            exc,
        )
        return None


# ── Entry points ────────────────────────────────────────────────────────────

def infer_ontology_from_cases(
    rows: List[Dict[str, Any]],
    llm_client: Any = None,
) -> Dict[str, Any]:
    """Infer the ontology dict from raw Library case rows.

    Logs which path was used (llm | rule_based). Never raises — the
    rule-based path is the guaranteed fallback (spec E4.3).
    """
    steps_by_page = group_steps_by_page(rows)
    if not steps_by_page:
        logger.warning(
            "[CaseOntologyInferrer] 0 steps decoded from %d Library row(s) — "
            "emitting empty rule-based ontology", len(rows),
        )
        ontology = rule_based_ontology({}, rows=rows)
        ontology["extraction_path"] = "rule_based"
        return ontology

    ontology = llm_extract_ontology(steps_by_page, llm_client)
    if ontology is not None:
        ontology["extraction_path"] = "llm"
        logger.info(
            "[CaseOntologyInferrer] LLM path: %d entities, %d core_flows, "
            "%d cross_object_flows",
            len(ontology["entities"]), len(ontology["core_flows"]),
            len(ontology["cross_object_flows"]),
        )
        return ontology

    ontology = rule_based_ontology(steps_by_page, rows=rows)
    ontology["extraction_path"] = "rule_based"
    logger.info(
        "[CaseOntologyInferrer] rule-based path: %d entities, %d core_flows, "
        "%d cross_object_flows",
        len(ontology["entities"]), len(ontology["core_flows"]),
        len(ontology["cross_object_flows"]),
    )
    return ontology


def load_fresh_inferred_ontology(output_dir: Path) -> Optional[Dict[str, Any]]:
    """Return the existing inferred_ontology.json when it matches the current run.

    Freshness rule (spec E3.1a): reuse only when the file exists AND its
    embedded ``run_guid`` equals the current HARNESS_RUN_GUID (non-empty).
    Otherwise None → the caller regenerates.
    """
    path = Path(output_dir) / "inferred_ontology.json"
    if not path.exists():
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning(
            "[CaseOntologyInferrer] failed to read existing inferred_ontology.json: %s", exc,
        )
        return None
    run_guid = os.environ.get("HARNESS_RUN_GUID", "").strip()
    if not run_guid:
        return None
    if isinstance(doc, dict) and doc.get("run_guid") == run_guid:
        logger.info(
            "[CaseOntologyInferrer] reusing existing inferred_ontology.json "
            "(run_guid %s matches)", run_guid,
        )
        return doc
    return None


def run_case_ontology_inference(config: Any, args: Any = None) -> Dict[str, Any]:
    """Pipeline entry: load Library cases → infer → write inferred_ontology.json.

    Args:
        config: ProjectConfig (uses api_base from args when provided; the
            output artifact goes to ``config.output_dir``).
        args: Optional argparse namespace with ``api_base``.

    Returns:
        The inferred ontology dict (also written to
        ``<output_dir>/inferred_ontology.json`` with ``source`` /
        ``run_guid`` markers).
    """
    api_base = str(getattr(args, "api_base", "") or "") if args is not None else ""
    rows = load_library_cases(api_base=api_base, project_name=config.project_name)
    if not rows:
        logger.warning(
            "[CaseOntologyInferrer] no Library cases loaded for project %r — "
            "inference will produce an empty ontology", config.project_name,
        )

    llm_client = None
    try:
        from semantic_harness._00_common.llm_client import AzureOpenAIClient
        llm_client = AzureOpenAIClient()
    except Exception as exc:  # noqa: BLE001 — LLM infra missing → rule-based
        logger.warning(
            "[CaseOntologyInferrer] AzureOpenAIClient unavailable (%s) — "
            "using rule-based extraction", exc,
        )

    ontology = infer_ontology_from_cases(rows, llm_client=llm_client)
    ontology["source"] = SOURCE_TAG
    ontology["project"] = config.project_name
    ontology["case_count"] = len(rows)
    ontology["generated_at"] = datetime.now().isoformat()
    run_guid = os.environ.get("HARNESS_RUN_GUID", "").strip()
    if run_guid:
        ontology["run_guid"] = run_guid

    output_dir = Path(config.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = output_dir / "inferred_ontology.json"
    out_path.write_text(
        json.dumps(ontology, indent=2, ensure_ascii=False), encoding="utf-8",
    )
    logger.info("[CaseOntologyInferrer] wrote %s", out_path)
    return ontology


# ── intent_hints builder (consumed by the semantic_builder cases_only variant) ─

def _stable_id(*parts: str) -> str:
    """Stable hash ID — same scheme as intent_extractor._stable_id."""
    raw = "|".join(str(p) for p in parts)
    return hashlib.md5(raw.encode("utf-8")).hexdigest()[:16]


def build_intent_hints_from_ontology(ontology: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    """Build nested intent_hints from inferred_ontology.json.

    Matches the source-driven nested per-page shape produced by
    ``intent_extractor.extract_intents`` (page → list of StructuredIntent
    dicts with id/page/action/target{type,text,label,semantic_locator{
    context,label}}/source_file) — verified against
    ``dry_run_engine._load_intent_hints`` (Dict[str, List[dict]]) and
    ``dna_handshake._compile_case_intent_hints`` (matches by
    (target.label, action)). Selector/DNA fields stay omitted (empty) per
    the cases-only contract — runtime resolves via intent probing at
    execution time. Every entry is tagged ``source: "cases_only_llm"``.
    """
    intent_hints: Dict[str, List[Dict[str, Any]]] = {}

    def _add(page: str, action: str, label: str, etype: str) -> None:
        page = page or DEFAULT_PAGE
        label = (label or "").strip()
        if not label:
            return
        context = "modal" if etype == "modal_trigger" else "page"
        intent_hints.setdefault(page, []).append({
            "id": _stable_id(page, action, label, etype),
            "page": page,
            "action": action,
            "target": {
                "type": etype,
                "text": label,
                "label": label,
                "semantic_locator": {
                    "context": context,
                    "label": label,
                },
            },
            "source_file": "",
            "source": SOURCE_TAG,
        })

    for page in sorted({p for e in ontology.get("entities", []) for p in e.get("pages", [])}):
        _add(page, "navigate", page, "page")
    for flow in ontology.get("core_flows", []):
        action = str(flow.get("action") or "").strip()
        if action not in ACTION_VOCABULARY:
            action = "click"
        pages = flow.get("pages") or []
        if not pages:
            pages = [DEFAULT_PAGE]
        for page in pages:
            _add(page, action, str(flow.get("name") or ""), "button")
    for cross in ontology.get("cross_object_flows", []):
        for page in [cross.get("parent_page"), cross.get("child_page")]:
            if page:
                _add(page, "navigate", f"{cross.get('parent_entity', '')} > {cross.get('child_entity', '')}", "page")

    # Sort intents per page by ACTION_VOCABULARY index — mirrors
    # intent_extractor.extract_intents' actual final sort (click before
    # navigate in vocabulary order).
    action_order = {a: i for i, a in enumerate(ACTION_VOCABULARY)}
    for page in intent_hints:
        intent_hints[page].sort(
            key=lambda x: action_order.get(x.get("action", ""), 99),
        )
    return intent_hints
