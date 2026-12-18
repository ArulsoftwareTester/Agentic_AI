"""Phase 2 Task 10: Case quality gate — validates generated cases pre-import.

Per spec ``harness-business-driven-pipeline`` SubTasks 10.1-10.5, every
generated case SHALL pass 5 structural checks BEFORE it is imported into
the test management system:

  1. (10.1) ``has_min_steps``     — case has >=4 steps (min-step floor
                                     unified with the supervision gate)
  2. (10.2) ``has_navigate_step``  — at least 1 step starts with
                                     "Navigate" / "Click header menu" /
                                     "Access page url"
  3. (10.3) ``has_verify_step``    — at least 1 step starts with "Verify"
  4. (10.4) ``valid_page``         — case's page_name exists in route_inventory
                                     (handles "HomePage" vs "Home" suffix
                                     mismatch — strips "Page" suffix on
                                     both sides for comparison)
  5. (10.5) ``valid_test_point``   — if test_points.json is non-empty,
                                     case's page has >=1 test_point
                                     (skipped with WARNING when empty)

Cases failing any check are REJECTED before import — output written to
``rejected_cases.json`` so operators can review/fix upstream generation.

Usage:
    python -m semantic_harness._99_audit.case_quality_gate --project testing_coworker
"""
from __future__ import annotations

import argparse
import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from semantic_harness._00_config.project_config import ProjectConfig

logger = logging.getLogger(__name__)


# ── Data Models ────────────────────────────────────────────────────────────

@dataclass
class CaseQualityResult:
    """Aggregate validation result for all generated cases.

    Fields:
        total_cases:    Total number of cases validated.
        passed:         Number of cases passing ALL checks.
        rejected:       Number of cases failing >=1 check.
        rejected_cases: List of rejected-case dicts (see ``_reject``).
        summary:        Aggregate stats (pass_rate, rejection_breakdown, etc.).
    """
    total_cases: int = 0
    passed: int = 0
    rejected: int = 0
    rejected_cases: List[Dict[str, Any]] = field(default_factory=list)
    summary: Dict[str, Any] = field(default_factory=dict)


# ── Page-name normalization ─────────────────────────────────────────────────

def _strip_page_suffix(name: str) -> str:
    """Normalize page name for fuzzy page-name matching.

    Handles three naming mismatches between cases (which use nav menu labels
    like "Test Case Library") and test_points.json (which uses route names
    like "Library"):

    1. ``Page`` suffix: "HomePage" ↔ "Home"
    2. Menu-label → route-name: "Test Case Library" → "Library",
       "Test Suite" → "Site", "Environment & Account" → "Account"
       (via nav_menu_config.MENU_TO_ROUTE)
    3. Route-name → menu-label: "Library" → "Test Case Library"
       (via nav_menu_config.ROUTE_TO_MENU)

    Both directions are tried so either side may carry either naming.
    """
    if not name:
        return ""
    # Try menu-label → route-name mapping first (most common case)
    try:
        from semantic_harness._00_config.nav_menu_config import MENU_TO_ROUTE, ROUTE_TO_MENU
        if name in MENU_TO_ROUTE:
            return MENU_TO_ROUTE[name]
        # Also try reverse: route-name → menu-label (less common but possible)
        if name in ROUTE_TO_MENU:
            return name  # already a route name, keep as-is
    except ImportError:
        pass
    # Strip "Page" suffix
    if name.endswith("Page") and len(name) > 4:
        return name[:-4]
    return name


# ── Case field accessors ────────────────────────────────────────────────────
# case_generator_v2 cases use ``page`` (menu label) and ``case_name``; legacy
# producers may use ``page_name`` / ``case_id``. Read both shapes so the gate
# works with either producer.

def _case_id(case: Dict[str, Any], fallback_index: int = 0) -> str:
    """Read case identifier — prefer ``case_id`` field, fall back to
    ``case_name`` then to a synthetic index-based id.
    """
    cid = case.get("case_id") or ""
    if cid:
        return str(cid)
    cname = case.get("case_name") or ""
    if cname:
        return str(cname)
    return f"case_{fallback_index + 1}"


def _case_page(case: Dict[str, Any]) -> str:
    """Read case page label — try ``page`` (case_generator_v2) then
    ``page_name`` (legacy).
    """
    return (case.get("page") or case.get("page_name") or "").strip()


# ── Navigation step detection ───────────────────────────────────────────────

# Action prefixes that count as navigation steps (SubTask 10.2).
_NAVIGATE_PREFIXES = (
    "navigate",
    "click header menu",
    "access page url",   # legacy format kept for backward compatibility
    # Hover-based dropdown navigation: scenario_templates.py P11 Tab Switch
    # emits step 1 as "Hover 'Docs' header menu then click 'New Project Online'"
    # for pages reachable via a dropdown submenu (not a top-level header entry).
    # This is a real navigation entry-point — without this prefix, all
    # Tab Switch (P11) cases were falsely rejected by has_navigate_step.
    "hover",
)


def _is_navigate_step(action: str) -> bool:
    """True if the step is a navigation entry-point."""
    text = (action or "").strip().lower()
    if not text:
        return False
    return any(text.startswith(p) for p in _NAVIGATE_PREFIXES)


def _is_verify_step(action: str) -> bool:
    """True if the step is a verify step (SubTask 10.3).

    P-Fix-QGate-StdVerify: recognizes BOTH forms of verify actions:

      1. Plain:   ``Verify a success message is displayed``
      2. Bracketed (LLM fallback prompt standardizer output):
                  ``[Verify] [element] (type=[toast]) in container [page]``

    Evidence: the dry_run_audit stage (case_semantic_auditor) standardizes
    LLM-fallback steps IN-PLACE before dry_run_engine's quality-gate call
    rewrites ``Verify ...`` into ``[Verify] [element] ...``. The bracketed
    form no longer matched ``startswith("verify")`` so 15 otherwise-valid
    cases (P70 lifecycle / P3 Delete×13 / NJ-2) were rejected with a stale
    ``has_verify_step`` reason in the 2026-09-13 08:20 run, while the same
    cases' on-disk resolved file passed Check 3.
    """
    normalized = (action or "").strip().lower()
    return normalized.startswith("verify") or normalized.startswith("[verify]")


# ── Page validation ────────────────────────────────────────────────────────

def _build_route_page_names(
    route_inventory: List[Dict[str, Any]],
    project: str = "",
) -> set:
    """Build the set of normalized page names from route_inventory.

    Each route entry may carry ``page_name`` (canonical) and/or ``menu_path``
    (visible menu label). Both are collected (suffix-stripped) so a case can
    match by either form.

    Live-UI override pages (``project`` given): ``nav_menu`` / ``route_url``
    / ``element_add`` overrides declare live-only pages the stale source
    route_inventory never knew — cases on those pages must pass valid_page
    (dealforce evidence 2026-09-04: 2 TaskBoardPage boundary cases rejected
    with reason ``valid_page`` although the page is real on the live app).
    """
    pages: set = set()
    for r in route_inventory or []:
        if not isinstance(r, dict):
            continue
        for key in ("page_name", "menu_path"):
            val = (r.get(key) or "").strip()
            if val:
                pages.add(_strip_page_suffix(val))
    if project:
        try:
            from semantic_harness._00_config.live_ui_overrides import (
                load_overrides,
            )
            overrides = load_overrides(project)
            for page in (overrides.get("nav_menu") or {}):
                if page:
                    pages.add(_strip_page_suffix(page))
            for page in (overrides.get("route_url") or {}):
                if page:
                    pages.add(_strip_page_suffix(page))
            for spec in overrides.get("element_add") or []:
                if isinstance(spec, dict) and spec.get("page"):
                    pages.add(_strip_page_suffix(spec["page"]))
        except Exception as exc:  # pragma: no cover - defensive guard
            logger.warning(
                "[case_quality_gate] live_ui_overrides page merge failed "
                "for %s (%s) — using source route pages only",
                project, exc,
            )
    return pages


def _page_in_route_inventory(page_name: str, route_pages: set) -> bool:
    """True if ``page_name`` matches any route page (suffix-stripped)."""
    if not page_name or not route_pages:
        return False
    return _strip_page_suffix(page_name) in route_pages


# ── Test-point validation ─────────────────────────────────────────────────

def _test_points_by_page(test_points: List[Dict[str, Any]]) -> Dict[str, int]:
    """Aggregate test_points by ``page`` field → page → count.

    Page keys are suffix-stripped to align with case page names.
    """
    counts: Dict[str, int] = {}
    for tp in test_points or []:
        if not isinstance(tp, dict):
            continue
        page = (tp.get("page") or "").strip()
        if not page:
            continue
        key = _strip_page_suffix(page)
        counts[key] = counts.get(key, 0) + 1
    return counts


def _test_points_skipped(tp_data: Dict[str, Any]) -> bool:
    """True if test_points.json is empty / skipped / login-failed.

    Per SubTask 10.5, when test_points.json is empty the gate SKIPS
    test_point validation with a WARNING rather than rejecting all cases
    (which would block the pipeline when runtime census cannot run).
    """
    if not tp_data:
        return True
    if tp_data.get("skipped") is True:
        return True
    if int(tp_data.get("total_test_points", 0) or 0) == 0:
        return True
    tps = tp_data.get("test_points")
    if not isinstance(tps, list) or len(tps) == 0:
        return True
    return False


_SCENARIO_TAG_RE = re.compile(r"\((P[0-9A-Za-z-]+)\)\s*$")


def _min_steps_floor(case: Dict[str, Any]) -> int:
    """Per-scenario minimum-step floor for Check 1 (has_min_steps).

    MIN_STEPS in ``_50_scenarios.scenario_templates`` is the single source
    of truth (the supervision gate already consumes it): P9=5 (table
    interaction needs row-action depth), P71-Guard=3 (guarded pages render
    no page UI, so a 4-step floor is unsatisfiable by design). Scenarios
    without a registry entry fall back to the global floor of 4.

    Scenario id is resolved from (in order): ``scenario_id``,
    ``scenario_name``, then the generator's case_name tag suffix
    "(P71-Guard)". P-Fix-QGate-DbCaseTag (2026-09-20): the case-level
    quality_gate sub-stage rebuilds cases from the DB (TestCaseEntity),
    where scenario_id is not persisted — without the name-tag fallback,
    DB round-trips lose their per-scenario floor and 3-step P71-Guard
    cases are falsely re-rejected with has_min_steps.
    """
    candidates = [
        str(case.get("scenario_id") or "").strip(),
        str(case.get("scenario_name") or "").strip(),
    ]
    tag_match = _SCENARIO_TAG_RE.search(str(case.get("case_name") or ""))
    if tag_match:
        candidates.append(tag_match.group(1))
    for sid in candidates:
        if not sid:
            continue
        try:
            from semantic_harness._50_scenarios import scenario_templates

            override = scenario_templates.MIN_STEPS.get(sid)
            if isinstance(override, int) and override > 0:
                return override
        except Exception:  # noqa: BLE001 — fail-open to the global floor
            pass
    return 4


# ── Per-case validation ────────────────────────────────────────────────────

# Reason codes emitted in rejected_cases.json — single source of truth so
# the rejection_breakdown summary stays consistent.
REASON_MIN_STEPS = "has_min_steps"
REASON_NAVIGATE = "has_navigate_step"
REASON_VERIFY = "has_verify_step"
REASON_PAGE = "valid_page"
REASON_TEST_POINT = "valid_test_point"
REASON_INVALID_MENU_PATH = "valid_menu_path"  # P-Fix-QGate-MenuPath: Check 6
REASON_DEPRECATED = "not_deprecated"  # P-Fix-QGate-Deprecated: Check 7

# Theme 2: case_type values exempt from Check 3 (has_verify_step).
# These cases are simple interactions that don't carry a verify step by
# design (column click/fill, single-field CRUD, form submission). Must
# stay in sync with case_generator_v2._CASE_TYPE_VERIFY_EXEMPT.
_VERIFY_EXEMPT_TYPES = frozenset({
    "column_behavior",
    "crud_field",
    "form_submit",
})


def _extract_header_menu_target(action: str) -> Optional[str]:
    """Extract the menu label from a "Click header menu 'X'" action.

    Returns None if the action is not a header-menu click or if the label
    cannot be extracted.

    Examples:
        "Click header menu 'Intent'" → "Intent"
        "Click header menu 'Test Suite'" → "Test Suite"
        "Hover 'Settings' header menu then click 'Account'" → None (dropdown child)
        "Access page url /intent" → None (not a header-menu click)
    """
    if not action:
        return None
    text = action.strip()
    # Match: Click header menu 'X'
    prefix = "Click header menu '"
    if text.startswith(prefix) and text.endswith("'"):
        return text[len(prefix):-1]
    return None


def _configure_nav_menu_for_project(project: str) -> None:
    """Scope the nav-menu module state to ``project`` (Check 6 prerequisite).

    P-Fix-QGate-ProjectMenu (2026-09-13): ``_is_valid_menu_path`` reads the
    nav_menu_config module-level menus. Those default to the PLATFORM
    menus (testing_coworker) at import time, so a standalone gate/dry-run
    process validated target-app menu labels ("🗂️ Deals", "⚙️Configuration")
    against the wrong menu inventory and falsely rejected the cases.

    No-op for empty project (inline callers that pass no project keep the
    current process state). Import/config errors are non-blocking — the
    menu check then behaves as before rather than crashing the gate.
    """
    if not project:
        return
    try:
        from semantic_harness._00_config.nav_menu_config import (
            configure_for_project,
            load_route_to_menu,
        )
        # Peek first: only re-scope when the project HAS its own menu
        # inventory (notes/{project}/harness/route_to_menu.json). Projects
        # without one keep the current process state — re-scoping them to an
        # EMPTY menu set would reject every "Click header menu" case (and
        # broke tmp-dir gate tests that rely on the platform menu labels).
        if load_route_to_menu(project):
            configure_for_project(project)
    except ImportError:
        logger.warning(
            "[case_quality_gate] nav_menu_config unavailable — menu_path "
            "check will use the current process menu state"
        )
    except Exception as exc:  # noqa: BLE001 — never block the gate on config
        logger.warning(
            "[case_quality_gate] configure_for_project(%r) failed: %s — "
            "menu_path check will use the current process menu state",
            project, exc,
        )


def _is_valid_menu_path(menu_path: str) -> bool:
    """Check if a menu_path is a real header menu label.

    Uses nav_menu_config.MENU_TO_ROUTE as the single source of truth for
    which menu labels are real header menu entries.

    P-Fix-QGate-MenuPath: this check prevents cases with fake header-menu
    steps (e.g. "Click header menu 'Intent'" where Intent is a route name
    but NOT a real header menu item) from passing the quality gate.

    Evidence: runGuid=ffaa2912 batch run (2026-08-05) — 139 cases failed
    with "Menu item not found" because cases_master.json contained
    "Click header menu 'Intent'/'Run Pass'/'Prd'" steps that passed the
    quality gate (which only checked the "Click header menu" prefix, not
    the menu label).
    """
    if not menu_path:
        return False
    try:
        from semantic_harness._00_config.nav_menu_config import is_nav_menu_page
        # is_nav_menu_page accepts a page name or menu label and returns
        # True only if it maps to a real header menu entry.
        return is_nav_menu_page(menu_path)
    except ImportError:
        # If nav_menu_config is not available, allow through (don't block
        # the pipeline on import errors — log a warning instead).
        logger.warning(
            "nav_menu_config not available — skipping menu_path validation "
            "for %r", menu_path,
        )
        return True


def _validate_case(
    case: Dict[str, Any],
    route_pages: set,
    tp_counts_by_page: Dict[str, int],
    skip_tp: bool,
) -> Tuple[List[str], List[str]]:
    """Run all 6 checks on a single case.

    Returns:
        (reasons, warnings)
        reasons:   list of failed check codes (empty → case passes)
        warnings:  list of non-blocking warnings (e.g., tp validation skipped)
    """
    reasons: List[str] = []
    warnings: List[str] = []

    steps = case.get("steps") or []
    if not isinstance(steps, list):
        steps = []

    # Check 7 (P-Fix-QGate-Deprecated): case_name must not carry the
    # "[Deprecated:" marker.
    #
    # Evidence: the 2026-08-29 generation run emitted 83 cases whose names
    # carried "[Deprecated: preprocess flow removed from product]" /
    # "[Deprecated: create form not present on /capability-insights]"
    # — the LLM generator KNEW the feature was removed and annotated the
    # name instead of skipping the case. All 7 structural gates passed
    # them (the pages still exist in route_inventory), they were imported,
    # and went 0 Success / 18 Failure / 82 Blocked before being
    # hard-deleted on 2026-08-31. This gate consumes the marker at
    # compile time so such cases never reach import.
    case_name = (case.get("case_name") or "").strip()
    if "[Deprecated:" in case_name:
        reasons.append(REASON_DEPRECATED)
        logger.warning(
            "Case %r rejected: case_name carries '[Deprecated:' marker — "
            "generator flagged the feature as removed; the case must be "
            "skipped upstream, not imported (P-Fix-QGate-Deprecated)",
            _case_id(case),
        )
        # No point running further structural checks on a retired case.
        return reasons, warnings


    # CoverageCheck cases are synthetic single-step probes that exercise one
    # LLM fallback scenario at runtime. They are DELIBERATELY:
    #   - single-step (only one action under test)
    #   - page-agnostic (no navigation needed — runtime fallback owns routing)
    #   - free of navigate/verify scaffolding (the scenario itself IS the test)
    # Applying the standard 5 structural checks to them would reject 100% of
    # the synthesized CoverageCheck cases, defeating scenario coverage. Skip
    # Check 1-5 for them; Check 6 (valid_menu_path) is still enforced as a
    # defensive guard (CoverageCheck cases never emit "Click header menu"
    # steps today, but the check is harmless if they ever do).
    is_coverage_check = bool(case.get("is_coverage_check", False))
    if is_coverage_check:
        warnings.append(
            "CoverageCheck case — structural checks 1-5 skipped (single-step "
            "LLM fallback probe by design)"
        )
        # Fall through to Check 6 only (defensive — current CoverageCheck
        # templates never emit header-menu steps, but guard against future
        # scenario additions).
    else:
        # Check 1 (10.1): >=4 steps — floor unified with the supervision
        # gate (checks 2/4); the boundary generator's recovery fill step
        # guarantees non-Modal boundary cases reach 4 steps too.
        # P-Fix-QGate-ScenarioFloor (2026-09-20): the floor is now
        # scenario-aware — MIN_STEPS in scenario_templates is the single
        # source of truth (P9=5, P71-Guard=3). The P71-Guard template is
        # DELIBERATELY 3 steps (navigate → guard message assert →
        # no-page-surface assert); the previous hardcoded 4 rejected all 4
        # guarded-page cases at the 2026-09-19 dealforce rerun
        # ("Rejected by case_quality_gate: has_min_steps").
        if len(steps) < _min_steps_floor(case):
            reasons.append(REASON_MIN_STEPS)

        # Check 2 (10.2): at least 1 navigate step
        has_nav = any(_is_navigate_step(s.get("action", "")) for s in steps if isinstance(s, dict))
        if not has_nav:
            reasons.append(REASON_NAVIGATE)

        # Check 3 (10.3): at least 1 verify step
        # Theme 2 (type-based quality gate): cases whose structural
        # ``case_type`` marks them as simple interactions (column
        # click/fill, single-field CRUD, form submission) don't carry a
        # verify step by design — exempt them by TYPE rather than a brittle
        # name substring. The previous fix only exempted cases whose
        # case_name literally contained "column behavior", which left 140
        # CRUD/Form-Submit cases rejected because their names carry
        # "Create Entity (P1)" / "Form Submit + Verify (P10)".
        case_type = case.get("case_type") or ""
        if case_type:
            exempt_type = case_type in _VERIFY_EXEMPT_TYPES
            exempt_label = case_type
        else:
            # DEPRECATED backward-compat path: old generated_cases_v2.json
            # files lack the ``case_type`` field (added by Theme 2 in
            # case_generator_v2._classify_case_type). Fall back to the
            # name-based "column behavior" check so those files still pass
            # the gate. Regenerating cases populates ``case_type`` and
            # removes this fallback.
            logger.warning(
                "case_type field missing on case %r — falling back to "
                "name-based exemption (deprecated)",
                _case_id(case),
            )
            case_name = (case.get("case_name") or "").lower()
            exempt_type = "column behavior" in case_name
            exempt_label = "column_behavior"
        if exempt_type:
            warnings.append(
                f"{exempt_label} case — verify-step check skipped by type"
            )
        else:
            has_verify = any(_is_verify_step(s.get("action", "")) for s in steps if isinstance(s, dict))
            if not has_verify:
                reasons.append(REASON_VERIFY)

        # Check 4 (10.4): page_name exists in route_inventory
        page = _case_page(case)
        if not _page_in_route_inventory(page, route_pages):
            reasons.append(REASON_PAGE)

        # Check 5 (10.5): page has >=1 test_point (skip when census empty)
        if skip_tp:
            warnings.append("test_point validation skipped (test_points.json empty)")
        else:
            tp_count = tp_counts_by_page.get(_strip_page_suffix(page), 0)
            if tp_count < 1:
                reasons.append(REASON_TEST_POINT)

    # Check 6 (P-Fix-QGate-MenuPath): "Click header menu 'X'" steps must
    # reference a REAL header menu label (not a route name like Intent/RunPass/Prd).
    # Without this check, cases with fake header-menu steps pass the gate and
    # fail at runtime with "Menu item not found" (139 failures in 2026-08-05 batch).
    for s in steps:
        if not isinstance(s, dict):
            continue
        action = s.get("action", "")
        menu_target = _extract_header_menu_target(action)
        if menu_target is not None and not _is_valid_menu_path(menu_target):
            reasons.append(REASON_INVALID_MENU_PATH)
            logger.warning(
                "Case %r rejected: 'Click header menu %r' is NOT a real header "
                "menu entry — should use URL navigation instead (P-Fix-QGate-MenuPath)",
                _case_id(case), menu_target,
            )
            break  # one invalid menu_path is enough to reject

    return reasons, warnings


# ── Data loaders ────────────────────────────────────────────────────────────

def _load_cases(output_dir: Path) -> List[Dict[str, Any]]:
    """Load generated cases from ``generated_cases_v2.json``."""
    cases_path = output_dir / "generated_cases_v2.json"
    if not cases_path.exists():
        raise FileNotFoundError(f"generated_cases_v2.json not found: {cases_path}")
    data = json.loads(cases_path.read_text(encoding="utf-8"))
    cases = data.get("cases", []) if isinstance(data, dict) else []
    if not isinstance(cases, list):
        return []
    return cases


def _load_route_inventory(output_dir: Path) -> List[Dict[str, Any]]:
    """Load route_inventory.

    Per spec SubTask 10.2 the canonical path is
    ``semantic_layer_bundle/route_inventory.json``. When that file does not
    exist yet (e.g., semantic_layer stage not run), fall back to the
    ``route_inventory`` key in ``static_probe_results.json`` (the source
    case_semantic_auditor.py uses). Returns an empty list when neither is
    available so the gate can still run the other checks.
    """
    bundle_path = output_dir / "semantic_layer_bundle" / "route_inventory.json"
    if bundle_path.exists():
        try:
            data = json.loads(bundle_path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data
            if isinstance(data, dict):
                inv = data.get("route_inventory")
                if isinstance(inv, list):
                    return inv
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("Failed to read %s: %s", bundle_path, exc)

    probe_path = output_dir / "static_probe_results.json"
    if probe_path.exists():
        try:
            data = json.loads(probe_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                if isinstance(data.get("route_inventory"), list):
                    return data["route_inventory"]
                fe = data.get("frontend")
                if isinstance(fe, dict) and isinstance(fe.get("route_inventory"), list):
                    return fe["route_inventory"]
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("Failed to read %s: %s", probe_path, exc)

    logger.warning(
        "route_inventory not found at %s or %s — page validation will reject all cases",
        bundle_path, probe_path,
    )
    return []


def _load_test_points(output_dir: Path) -> Tuple[Dict[str, Any], bool]:
    """Load test_points.json.

    Returns ``(data, skip_tp)`` where ``skip_tp`` is True when the file is
    missing, empty, or carries a ``skipped=True`` marker (SubTask 10.5).
    """
    tp_path = output_dir / "test_points.json"
    if not tp_path.exists():
        return {}, True
    try:
        data = json.loads(tp_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning("Failed to read %s: %s — skipping tp validation", tp_path, exc)
        return {}, True
    if not isinstance(data, dict):
        return {}, True
    return data, _test_points_skipped(data)


# ── Main entry point ────────────────────────────────────────────────────────

def validate_cases(project: str) -> CaseQualityResult:
    """Validate all generated cases for ``project`` and write rejection report.

    Reads from the project's ``output_dir``:
      - ``generated_cases_v2.json`` (cases)
      - ``semantic_layer_bundle/route_inventory.json`` (valid pages, with
        fallback to ``static_probe_results.json``)
      - ``test_points.json`` (runtime census — empty file skips Check 5)

    Writes ``rejected_cases.json`` to ``output_dir``.

    Args:
        project: project name (e.g. ``testing_coworker``)

    Returns:
        ``CaseQualityResult`` with per-case rejection details.
    """
    config = ProjectConfig.load(project)
    config.ensure_output_dir()
    output_dir = Path(config.output_dir)

    # P-Fix-QGate-ProjectMenu (2026-09-13): scope nav-menu state to THIS
    # project before the valid_menu_path check runs. Without this, the check
    # consulted the module-level platform menus (testing_coworker) and
    # falsely rejected target-app cases like "Click header menu '🗂️ Deals'"
    # (dealforce evidence: 15 dry-run quality-gate rejections).
    _configure_nav_menu_for_project(project)

    cases = _load_cases(output_dir)
    route_inventory = _load_route_inventory(output_dir)
    tp_data, skip_tp = _load_test_points(output_dir)

    route_pages = _build_route_page_names(route_inventory, project)
    tp_counts = _test_points_by_page(
        tp_data.get("test_points", []) if isinstance(tp_data, dict) else []
    )

    rejected_cases: List[Dict[str, Any]] = []
    rejection_breakdown: Dict[str, int] = {
        REASON_MIN_STEPS: 0,
        REASON_NAVIGATE: 0,
        REASON_VERIFY: 0,
        REASON_PAGE: 0,
        REASON_TEST_POINT: 0,
        REASON_INVALID_MENU_PATH: 0,
        REASON_DEPRECATED: 0,
    }
    skipped_tp_warning_count = 0

    for idx, case in enumerate(cases):
        if not isinstance(case, dict):
            continue
        reasons, warnings = _validate_case(
            case, route_pages, tp_counts, skip_tp,
        )
        if warnings:
            skipped_tp_warning_count += 1
        if reasons:
            for r in reasons:
                rejection_breakdown[r] = rejection_breakdown.get(r, 0) + 1
            rejected_cases.append({
                "case_id": _case_id(case, idx),
                "case_name": case.get("case_name", ""),
                "page_name": _case_page(case),
                "reasons": reasons,
            })

    total = len(cases)
    rejected = len(rejected_cases)
    passed = total - rejected

    result = CaseQualityResult(
        total_cases=total,
        passed=passed,
        rejected=rejected,
        rejected_cases=rejected_cases,
        summary={
            "pass_rate": f"{passed}/{total}" if total else "0/0",
            "rejection_breakdown": rejection_breakdown,
            "test_point_validation": "skipped" if skip_tp else "enabled",
            "skipped_tp_warning_count": skipped_tp_warning_count,
        },
    )

    _write_rejected_cases(output_dir, rejected_cases)
    return result


def validate_cases_inline(
    cases: List[Dict[str, Any]],
    route_inventory: List[Dict[str, Any]],
    project: str = "",
) -> CaseQualityResult:
    """Validate cases inline (no file I/O) — for use by dry_run_engine.

    P-Fix-RootLayer5: This function provides an inline validation interface
    so dry_run_engine can run case_quality_gate checks BEFORE mock execution
    without going through the file system. This is the LAST gate before
    import — catches invalid menu paths, missing navigate steps, etc. that
    would cause false-pass in mock run (virtual DOM doesn't model nav menu).

    Args:
        cases: List of case dicts (same format as generated_cases_v2.json).
        route_inventory: Route inventory list (from static_probe_results.json).
        project: project key for live_ui_overrides page merge (default ""
            → source route pages only).

    Returns:
        CaseQualityResult with per-case rejection details.
    """
    # P-Fix-QGate-ProjectMenu: scope nav-menu state BEFORE building the
    # route-page set — _build_route_page_names normalizes page names via
    # _strip_page_suffix, whose menu-mapping branch reads the nav state.
    # Configuring first keeps page normalization and menu validation under
    # the SAME project state (mismatched order made "PipelinePage" strip to
    # raw while the set held stripped "Pipeline" → false valid_page).
    _configure_nav_menu_for_project(project)
    route_pages = _build_route_page_names(route_inventory, project)
    # Skip test_point validation (no test_points.json in inline mode)
    tp_counts: Dict[str, int] = {}
    skip_tp = True

    rejected_cases: List[Dict[str, Any]] = []
    rejection_breakdown: Dict[str, int] = {
        REASON_MIN_STEPS: 0,
        REASON_NAVIGATE: 0,
        REASON_VERIFY: 0,
        REASON_PAGE: 0,
        REASON_TEST_POINT: 0,
        REASON_INVALID_MENU_PATH: 0,
        REASON_DEPRECATED: 0,
    }

    for idx, case in enumerate(cases):
        if not isinstance(case, dict):
            continue
        reasons, warnings = _validate_case(
            case, route_pages, tp_counts, skip_tp,
        )
        if reasons:
            for r in reasons:
                rejection_breakdown[r] = rejection_breakdown.get(r, 0) + 1
            rejected_cases.append({
                "case_id": _case_id(case, idx),
                "case_name": case.get("case_name", ""),
                "page_name": _case_page(case),
                "reasons": reasons,
            })

    total = len(cases)
    rejected = len(rejected_cases)
    passed = total - rejected

    return CaseQualityResult(
        total_cases=total,
        passed=passed,
        rejected=rejected,
        rejected_cases=rejected_cases,
        summary={
            "pass_rate": f"{passed}/{total}" if total else "0/0",
            "rejection_breakdown": rejection_breakdown,
            "test_point_validation": "skipped (inline mode)",
        },
    )


def _write_rejected_cases(output_dir: Path, rejected_cases: List[Dict[str, Any]]) -> None:
    """Write ``rejected_cases.json`` (SubTask 10.4)."""
    output_path = output_dir / "rejected_cases.json"
    payload = {
        "rejected_count": len(rejected_cases),
        "rejected_cases": rejected_cases,
    }
    output_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    logger.info("Rejected cases written to %s", output_path)


# ── CLI ──────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Phase 2 Task 10: Case quality gate — validates generated cases pre-import",
    )
    parser.add_argument("--project", required=True, help="Project name (e.g. testing_coworker)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    result = validate_cases(args.project)
    print(f"\n=== Case Quality Gate for {args.project} ===")
    print(f"  Total:    {result.total_cases}")
    print(f"  Passed:   {result.passed}")
    print(f"  Rejected: {result.rejected}")
    if result.summary.get("test_point_validation") == "skipped":
        print("  Test-point validation: SKIPPED (test_points.json empty)")
    print(f"\n  Rejection breakdown:")
    for reason, count in result.summary.get("rejection_breakdown", {}).items():
        print(f"    - {reason}: {count}")
    if result.rejected_cases:
        print(f"\n  First 5 rejected cases:")
        for rc in result.rejected_cases[:5]:
            print(f"    - [{rc['case_id']}] {rc['case_name']} "
                  f"(page={rc['page_name']}) — {rc['reasons']}")
    print(f"\n  → {'ALL CASES PASS — ready for import' if result.rejected == 0 else 'REVIEW rejected_cases.json'}")


if __name__ == "__main__":
    main()
