"""Census Reliability Audit — auto-triggered after Stage 2 runtime_census.

Skill: census-reliability-audit (auto-executed by run_pipeline, no manual
invocation needed).

A runtime census measures element visibility per page. When the census
probed the WRONG VIEW (SPA view-switch failure, framework locator mismatch,
or a portal-shell render), the visibility evidence is broken and any
filtering decision based on it would silently drop valid cases
(DealForce 9/2: ReferencePage 0/21 visible → 58 elements nearly lost).

Reliability rule (same as element_case_builder.census_unreliable_pages,
now delegating here so every consumer applies the SAME rule):
  A page is UNRELIABLE when visible < 20% of >= 5 probed elements.

Output artifact: census_reliability_report.json in the harness output dir.
"""
import json
from pathlib import Path
from typing import Dict, List, Optional

from loguru import logger

# Reliability thresholds — shared rule, single definition point.
MIN_PROBED_ELEMENTS = 5
MIN_VISIBLE_RATIO = 0.2


def compute_census_reliability(harness_dir: Path) -> Dict[str, object]:
    """Compute per-page census reliability stats.

    Returns a dict:
      {
        "pages": {page_name: {probed, visible, visible_ratio, unreliable, guarded}},
        "unreliable_pages": [page names (routes AND menu labels)],
        "guarded_pages": [page names whose census recorded a client-side guard screen],
      }

    Reliability vs guarded (2026-09-17, dealforce DictionaryPage):
      - ``unreliable`` = near-zero visibility on a page that SHOULD render
        (probable SPA view-switch failure / locator mismatch). The probe
        measured the wrong view; the page's real elements exist somewhere.
      - ``guarded`` = the deployed app rendered a client-side permission
        guard ("No access to …") for the test account (e.g. dealforce
        DictionaryPage, probe _guard_shape_probe_20260914.json). inputs=0,
        tables=0 — the page's real elements do NOT exist in the DOM under
        this account. This is a truthful zero, NOT a probe failure.

    Both page classes are excluded from the element_coverage denominator
    (no judgment can be made on invisible elements), but they carry
    different semantics: ``unreliable`` = fix the probe, ``guarded`` = fix
    the account/RBAC or accept the guard-only case shape (P71-Guard).

    Never raises — a missing/corrupt inventory yields an empty report.
    """
    result: Dict[str, object] = {
        "pages": {}, "unreliable_pages": [], "guarded_pages": [],
    }
    inv_path = Path(harness_dir) / "runtime_dom_inventory.json"
    if not inv_path.is_file():
        return result
    try:
        data = json.loads(inv_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("[CensusReliabilityAudit] read %s failed: %s", inv_path, exc)
        return result

    pages = (data or {}).get("pages") or {}
    if not isinstance(pages, dict):
        return result

    page_stats: Dict[str, Dict[str, object]] = {}
    unreliable: set = set()
    guarded: set = set()
    for pname, prec in pages.items():
        els = (prec or {}).get("elements") or {}
        # Detect a client-side guard screen recorded by the census probe
        # (census_probe._detect_guard_screen — DealForce 2026-09-14 hardening:
        # the page renders "No access to Configuration" instead of its UI for
        # the Member test account, so inputs=0/tables=0 and every registered
        # element is absent from the DOM). This is a TRUTHFUL zero — mark it
        # ``guarded`` (account/RBAC limit) and skip the unreliable heuristic,
        # which would otherwise mislabel a guard screen as a probe failure.
        is_guarded = bool(isinstance(prec, dict) and prec.get("guarded"))
        if is_guarded:
            guarded.add(pname)
        if not isinstance(els, dict) or not els:
            if is_guarded:
                # Guard screen with no element records — still report the
                # page (probed=0) so downstream sees WHY it is excluded.
                page_stats[pname] = {
                    "probed": 0,
                    "visible": 0,
                    "visible_ratio": 0.0,
                    "unreliable": False,
                    "guarded": True,
                }
            continue
        probed = len(els)
        visible = sum(
            1 for r in els.values()
            if isinstance(r, dict) and r.get("visible")
        )
        ratio = visible / probed if probed else 1.0
        # A guarded page's near-zero visibility is the expected shape (the
        # guard screen has no page UI) — never classify it unreliable.
        is_unreliable = (
            not is_guarded
            and probed >= MIN_PROBED_ELEMENTS and ratio < MIN_VISIBLE_RATIO
        )
        page_stats[pname] = {
            "probed": probed,
            "visible": visible,
            "visible_ratio": round(ratio, 4),
            "unreliable": is_unreliable,
            "guarded": is_guarded,
        }
        if is_unreliable:
            unreliable.add(pname)

    # Map route names to menu labels so consumers keyed on either
    # convention can membership-test directly (same behaviour as the
    # original element_case_builder.census_unreliable_pages).
    rtm_path = Path(harness_dir) / "route_to_menu.json"
    excluded = unreliable | guarded
    if rtm_path.is_file() and excluded:
        try:
            rtm = json.loads(rtm_path.read_text(encoding="utf-8"))
            route_names = set(excluded)
            for entry in rtm.get("entries", []) or []:
                if not isinstance(entry, dict):
                    continue
                pn = entry.get("page_name", "")
                ml = entry.get("menu_label", "")
                if pn in route_names and ml:
                    if pn in unreliable:
                        unreliable.add(ml)
                    if pn in guarded:
                        guarded.add(ml)
        except (OSError, json.JSONDecodeError) as exc:
            logger.debug("[CensusReliabilityAudit] route_to_menu.json read failed: %s", exc)

    result["pages"] = page_stats
    result["unreliable_pages"] = sorted(unreliable)
    result["guarded_pages"] = sorted(guarded)
    return result


def compute_unreliable_pages(harness_dir: Path) -> set:
    """Fail-open set of pages EXCLUDED from element-level scoring/generation.

    Union of:
      - unreliable pages (near-zero visibility — probe measured the wrong
        view), and
      - guarded pages (client-side guard screen — the page UI does not
        render for the test account; dealforce DictionaryPage 2026-09-14).

    Shared implementation — element_case_builder.census_unreliable_pages
    delegates here so the runtime filter, the executability gate and the
    audit report can never drift apart. Returns BOTH route names and menu
    labels.
    """
    reliability = compute_census_reliability(harness_dir)
    return set(reliability.get("unreliable_pages") or []) | set(
        reliability.get("guarded_pages") or []
    )


def audit_census_reliability(
    output_dir: Path,
    project: str = "",
) -> Optional[Dict[str, object]]:
    """Run the census reliability audit and persist the report artifact.

    Auto-invoked by run_pipeline right after runtime_census writes
    runtime_dom_inventory.json. Writes census_reliability_report.json and
    logs a WARNING per unreliable page (probable SPA view-switch failure
    or locator mismatch — evidence must not be trusted for filtering).
    """
    try:
        reliability = compute_census_reliability(output_dir)
    except Exception as exc:  # defensive: audit must never break the pipeline
        logger.warning("[CensusReliabilityAudit] audit failed: {}", exc)
        return None

    unreliable = list(reliability.get("unreliable_pages") or [])
    guarded = list(reliability.get("guarded_pages") or [])
    report: Dict[str, object] = {
        "project": project,
        "rule": (
            f"unreliable when visible < {MIN_VISIBLE_RATIO:.0%} of "
            f">= {MIN_PROBED_ELEMENTS} probed elements"
        ),
        "pages": reliability.get("pages") or {},
        "unreliable_pages": unreliable,
        "unreliable_count": len(unreliable),
        "guarded_pages": guarded,
        "guarded_count": len(guarded),
    }

    try:
        report_path = Path(output_dir) / "census_reliability_report.json"
        report_path.write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8",
        )
    except OSError as exc:
        logger.warning(
            "[CensusReliabilityAudit] failed to write report: {}", exc,
        )

    if guarded:
        logger.info(
            "[CensusReliabilityAudit] project {!r} — {} page(s) GUARDED "
            "(client-side access guard rendered instead of the page UI; "
            "truthful zero, excluded from element scoring): {}",
            project, len(guarded), guarded,
        )
    if unreliable:
        logger.warning(
            "[CensusReliabilityAudit] project {!r} — census UNRELIABLE for "
            "{} page(s): {} (visible ratio < {:.0f}%; probable SPA "
            "view-switch failure or locator mismatch — downstream must "
            "NOT drop elements/cases on these pages)",
            project, len(unreliable), unreliable, MIN_VISIBLE_RATIO * 100,
        )
    if not unreliable:
        logger.info(
            "[CensusReliabilityAudit] project {!r} — all {} probed pages "
            "reliable (guarded pages excluded from scoring)", project,
            len(report.get("pages") or {}),
        )
    return report
