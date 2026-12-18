"""Change-driven smoke test case generation (Task 5.1, minimal version).

Spec: auto-ui-drift-detection-and-case-visibility. For every **Added**
element in a UI-drift diff report, build ONE minimal smoke test case:

    Step 1  navigate to the page
    Step 2  interact with the element — click for buttons/links (and any
            non-input widget), fill ``AutoTest-Drift`` for inputs/textareas
    Step 3  verify the element is visible (for click targets the interact
            step's expectation additionally requires the click to succeed
            and the page to still respond)

The cases are imported via the EXISTING case importer
(``semantic_harness._90_pipeline.case_importer.import_cases``) in
``incremental`` mode WITHOUT a change impact report — that mode upserts
the incoming cases and deletes NOTHING, so the project's existing cases
(and their run history) are untouched. Imported rows carry the
review-required markers ``Tag='ui-drift'`` (via the importer's ``tag``
case field) and ``NewCreate=1`` (hardcoded by the importer's INSERT
paths). Generated cases are NOT auto-executed — a human reviews them on
the Library page (Tag filter) before promoting them into the formal set.

Deduplication: case name convention ``[UI-Drift] {page} - {element}``.
When a case with that exact name already exists in the project (freshly
fetched case list), the smoke case is skipped — an unreviewed one is
already waiting in the Library.

Non-actionable elements (empty labels, "close"/"cancel"-style icons) are
skipped — keep the blocklist short and pragmatic.

The case-building logic is pure (unit-testable without a DB — see
``test_drift_smoke_casegen.py``); the import is a thin wrapper around
``import_cases``. Callers must treat generation as NON-BLOCKING: a
failure logs a warning and never breaks drift detection (the detector
wraps this module in try/except — see drift_detector Step 7).

Usage (called from drift_detector with ``--generate-smoke-cases``):
    from semantic_harness._12_runtime_probe.drift_smoke_casegen import (
        run_smoke_case_generation,
    )
    summary = run_smoke_case_generation(
        project="dealforce", project_id=42, report_items=report_items,
        existing_case_names={"..."}, page_urls={"PipelinePage": "https://..."},
    )
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Iterable, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Review-required markers stamped on every generated case.
SMOKE_TAG = "ui-drift"

# Case name convention — also the dedup key (drift_detector passes the
# project's existing TestName set as existing_case_names).
CASE_NAME_PREFIX = "[UI-Drift]"

# Value filled into input/textarea smoke steps.
FILL_VALUE = "AutoTest-Drift"

# Element types whose smoke interaction is "fill" (everything else clicks).
_INPUT_ELEMENT_TYPES = {"input", "textarea"}

# Clearly non-actionable labels (case-insensitive) — empty/garbage labels
# never reach here (the scanner drops them), this is a pragmatic belt-and-
# suspenders blocklist. Keep it SHORT on purpose.
NON_ACTIONABLE_LABELS = {"close", "cancel", "x", "×", "✕"}

# Noun used in the click action text per element type (fallback: element).
_CLICK_NOUNS = {
    "button": "button",
    "link": "link",
    "select": "dropdown",
}


def smoke_case_name(page_name: str, element_label: str) -> str:
    """Dedup key + TestName of a drift smoke case."""
    return f"{CASE_NAME_PREFIX} {page_name} - {element_label}"


def is_actionable_label(label: str) -> bool:
    """False for empty labels and the short non-actionable blocklist."""
    normalized = str(label or "").strip().lower()
    return bool(normalized) and normalized not in NON_ACTIONABLE_LABELS


# ── Step builders (shapes mirror case_matrix_generators conventions) ────────

def _navigate_step(step_no: int, page: str) -> Dict[str, Any]:
    """Step 1 — navigate to the page (generic navigate fallback shape)."""
    return {
        "step_no": step_no,
        "action": f"Navigate to {page} page",
        "expectation": f"{page} page loads",
        "intent_hint": {
            "action": "navigate",
            "page": page,
            "target": {"type": "menu_item", "label": page},
            "wait_navigation": True,
        },
    }


def _interact_step(
    step_no: int, page: str, label: str, element_type: str,
) -> Dict[str, Any]:
    """Step 2 — click the element, or fill a short value into inputs."""
    element_type = (element_type or "").strip().lower()
    if element_type in _INPUT_ELEMENT_TYPES:
        return {
            "step_no": step_no,
            "action": (
                f"Fill '{FILL_VALUE}' into the input field with label or "
                f"placeholder '{label}'"
            ),
            "expectation": f"'{label}' field is filled with '{FILL_VALUE}'",
            "intent_hint": {
                "action": "fill",
                "page": page,
                "target": {"type": "input", "label": label, "text": label},
                "value": FILL_VALUE,
            },
        }
    noun = _CLICK_NOUNS.get(element_type, "element")
    return {
        "step_no": step_no,
        "action": f"Click '{label}' {noun}",
        # Click targets: the click must not throw and the page must still
        # respond (the minimal smoke assertion for non-input elements).
        "expectation": f"'{label}' is clicked and the page still responds",
        "intent_hint": {
            "action": "click",
            "page": page,
            "target": {
                "type": element_type or "element",
                "label": label,
                "text": label,
            },
        },
    }


def _verify_step(
    step_no: int, page: str, label: str, element_type: str,
) -> Dict[str, Any]:
    """Step 3 — verify the element is visible on the page."""
    element_type = (element_type or "").strip().lower()
    return {
        "step_no": step_no,
        "action": f"Verify '{label}' is visible on {page} page",
        "expectation": f"'{label}' is visible on {page} page",
        "intent_hint": {
            "action": "verify",
            "page": page,
            "target": {
                "type": element_type or "element",
                "label": label,
                "text": label,
            },
            "assertion": {"type": "visible"},
        },
    }


# ── Case building (pure) ─────────────────────────────────────────────────────

def build_smoke_case(
    project: str,
    page_name: str,
    element_label: str,
    element_type: str,
    page_url: str = "",
) -> Dict[str, Any]:
    """Build ONE importer-ready smoke case dict for an Added element.

    Shape follows the case_importer input format: ``case_name`` / ``module``
    / ``page_name`` / ``project`` / ``start_url`` / ``tag`` / ``steps``.
    ``project`` is stamped so external SUT projects (e.g. dealforce) do NOT
    get the platform project-switch Step 1 prepended (P-Fix-
    PlatformStepLeak); ``start_url`` (absolute URL from the census) lets the
    orchestrator goto the page before step 1.
    """
    case: Dict[str, Any] = {
        "case_name": smoke_case_name(page_name, element_label),
        "module": page_name,
        "page_name": page_name,
        "project": project,
        "tag": SMOKE_TAG,
        "steps": [
            _navigate_step(1, page_name),
            _interact_step(2, page_name, element_label, element_type),
            _verify_step(3, page_name, element_label, element_type),
        ],
    }
    if page_url:
        case["start_url"] = page_url
    return case


def build_smoke_cases(
    project: str,
    report_items: Iterable[Dict[str, Any]],
    page_urls: Optional[Dict[str, str]] = None,
    existing_case_names: Optional[Iterable[str]] = None,
) -> Tuple[List[Dict[str, Any]], List[Tuple[str, str, str]]]:
    """Build smoke cases for every Added element of a drift report.

    Args:
        project: Project name (stamped on each case).
        report_items: Drift report rows (``ChangeType`` Added/Removed/
            Changed) — only **Added** rows generate cases (new online
            elements are the review-worthy signal).
        page_urls: ``{page_name: absolute_url}`` from the census — becomes
            the case ``start_url`` when known.
        existing_case_names: The project's current TestName set — when a
            ``[UI-Drift] {page} - {element}`` case already exists, the new
            one is skipped (an unreviewed case is already waiting).

    Returns:
        ``(cases, skipped)`` — ``skipped`` is a list of
        ``(page, label, reason)`` tuples for logging/diagnostics.
    """
    page_urls = page_urls or {}
    existing = {str(n or "") for n in (existing_case_names or [])}
    cases: List[Dict[str, Any]] = []
    skipped: List[Tuple[str, str, str]] = []

    for item in report_items or []:
        if not isinstance(item, dict):
            continue
        if str(item.get("ChangeType") or "") != "Added":
            continue
        page = str(item.get("PageName") or "").strip()
        label = str(item.get("ElementLabel") or "").strip()
        element_type = str(item.get("ElementType") or "").strip()
        if not page:
            continue
        if not is_actionable_label(label):
            skipped.append((page, label, "non-actionable label"))
            continue
        name = smoke_case_name(page, label)
        if name in existing:
            skipped.append((page, label, "smoke case already exists (unreviewed)"))
            continue
        # In-batch guard: the diff is keyed by (PageName, ElementLabel) so
        # duplicates cannot occur via the real pipeline — stay defensive.
        if any(c["case_name"] == name for c in cases):
            skipped.append((page, label, "duplicate Added row in report"))
            continue
        cases.append(build_smoke_case(
            project, page, label, element_type,
            page_url=str(page_urls.get(page) or ""),
        ))
    return cases, skipped


# ── Import (thin wrapper over the EXISTING case importer) ───────────────────

def import_smoke_cases(
    cases: List[Dict[str, Any]],
    project_id: int,
    project: str = "",
    conn_str: str = "",
) -> List[Any]:
    """Import smoke cases via the existing ``case_importer.import_cases``.

    Uses ``mode="incremental"`` WITHOUT a change impact report — the
    importer then upserts the incoming cases and deletes nothing (existing
    project cases and their run history are preserved). ``NewCreate=1`` is
    hardcoded by the importer's INSERT paths; ``Tag`` comes from each
    case's ``tag`` field.

    Returns the importer's per-case ``ImportResult`` list. Raises whatever
    ``import_cases`` raises (callers treat generation as non-blocking).
    """
    from semantic_harness._90_pipeline import case_importer

    if not cases:
        return []
    return case_importer.import_cases(
        cases=cases,
        project_id=project_id,
        mode="incremental",
        conn_str=conn_str or case_importer.DEFAULT_CONN_STR,
        project_name=project or None,
    )


# ── Orchestration ────────────────────────────────────────────────────────────

def run_smoke_case_generation(
    project: str,
    project_id: int,
    report_items: List[Dict[str, Any]],
    existing_case_names: Optional[Iterable[str]] = None,
    page_urls: Optional[Dict[str, str]] = None,
    conn_str: str = "",
) -> Dict[str, Any]:
    """Build + import smoke cases for the Added elements of a drift report.

    Returns ``{"generated": int, "imported": int, "errors": int,
    "skipped": int, "skip_details": [(page, label, reason), ...]}``.
    Generated cases are import-only — nothing is auto-executed.
    """
    cases, skipped = build_smoke_cases(
        project, report_items,
        page_urls=page_urls,
        existing_case_names=existing_case_names,
    )
    summary: Dict[str, Any] = {
        "generated": len(cases),
        "imported": 0,
        "errors": 0,
        "skipped": len(skipped),
        "skip_details": skipped,
    }
    if not cases:
        logger.info(
            "[DriftSmoke] no smoke cases to generate (added elements after "
            "filter/dedup: 0, skipped: %d)", len(skipped),
        )
        return summary

    results = import_smoke_cases(cases, project_id, project=project,
                                 conn_str=conn_str)
    for r in results or []:
        action = getattr(r, "action", "")
        if action == "inserted":
            summary["imported"] += 1
        elif action == "error":
            summary["errors"] += 1
    logger.info(
        "[DriftSmoke] smoke cases — generated=%d imported=%d errors=%d "
        "skipped=%d (Tag='%s', NewCreate=1, review-required; NOT "
        "auto-executed)",
        summary["generated"], summary["imported"], summary["errors"],
        summary["skipped"], SMOKE_TAG,
    )
    return summary
