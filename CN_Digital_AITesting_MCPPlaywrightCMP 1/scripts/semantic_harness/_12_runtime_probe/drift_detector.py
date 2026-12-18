"""UI drift detector — proactive live-site DOM change detection (Task 4).

Spec: ui-drift-auto-detection + versioned-baseline-drift-triage.
Orchestrates the full drift pipeline for one project:

  1. SCAN      — run :mod:`full_page_scanner` over every nav-menu page of
                 the project's live app (ALL interactive elements, not just
                 registry-known ones — new online elements are discovered).
                 The scan result is stamped with the STABLE VersionCode
                 resolved via the backend's version master table
                 (ResolveDriftVersionMaster — fail-fast when unreachable;
                 an unverifiable stamp would pollute the version-pair diff).
  2. IMPORT    — POST the snapshot batch to the C# backend
                 (``/TestCase/ImportDomCensusSnapshot``) so history is
                 persisted in ``DomCensusSnapshotEntity``; every row
                 carries ``BaselineVersion``.
  3. FETCH     — GET recent census batches
                 (``/TestCase/GetDomCensusBatches``) and resolve the
                 VERSION PAIR: latest batch of the baseline version vs
                 latest batch of the previous version (NOT "the latest two
                 batches" — a version may have many batches, and
                 empty-version legacy batches never participate; when no
                 previous version has a census the run fails with a hint to
                 run the one-shot ``seed_baseline_version`` script — no
                 implicit backfill).
  4. DIFF      — pure-function diff by (PageName, ElementLabel) key →
                 Added / Removed / Changed (visible/enabled/count changed).
  5. REPORT    — POST the diff rows (``/TestCase/SaveUiDriftReport``);
                 skipped when the diff is empty (backend rejects empty
                 items) — identical batches produce no report rows.
  6. MARK      — fetch the project's test cases, match case steps against
                 Removed/Changed elements (exact label match on the same
                 page — same matching style as the precheck's
                 ``_annotate_ui_drift``), POST per-case verdicts
                 (``/TestCase/UpdateUiDriftStatus``) with the verdict
                 version: diff-hit cases ``changed`` with a human-readable
                 detail (e.g. "Button '+ New Deal' no longer present on
                 HistoricalPage (batch <id>)"), all other cases
                 ``unchanged`` (positive mark, spec: versioned-baseline).
                 Cases already carrying the legacy ``drifted`` mark (the
                 pre-versioning live-mask signal) are NEVER overwritten —
                 the versioned verdict only rewrites ''/changed/unchanged;
                 ``drifted`` survives until the case is regenerated.
  7. SUITE SYNC — non-blocking: ensure the project's dedicated
                 ``UI Drift Recovery`` suite exists (created via
                 ``/Suite/CreateOrUpdate`` when first needed) and set its
                 membership (``SuiteEntity.TestCaseIds``) to EXACTLY the
                 changed case ids (recovered cases are pruned). Failures
                 log a warning and never break the run; no empty suite is
                 created on fully clean runs.
  8. SMOKE     — (opt-in, ``generate_smoke_cases=True`` / CLI
                 ``--generate-smoke-cases``) for every Added element build
                 a minimal review-required smoke case (navigate → click /
                 fill → verify visible) and import it via the EXISTING
                 case_importer (incremental mode — nothing deleted, nothing
                 auto-executed). See :mod:`drift_smoke_casegen`. NON-
                 BLOCKING: a smoke-gen failure logs a warning and never
                 breaks drift detection.
  9. DISTORTION GUARD — warning-level: when the baseline version string is
                 unchanged but the element-set fingerprint (sha1 over the
                 sorted (page, label, type) triples) differs from the
                 newest previous batch OF THE SAME VERSION, the FE code
                 changed without a version bump. Logged as a WARNING and
                 surfaced as ``version_distortion: true`` in the summary —
                 never blocks the run and never guesses a version.

First run (only the just-imported batch in DB): the snapshot is saved and
the run stops with a clear "first batch — baseline recorded, N pages /
M elements" log — no diff, no case updates.

All HTTP contract details live in :mod:`drift_api_client` (thin client);
this module only orchestrates. The diff, the version-pair selection and the
case-matching logic are pure functions (unit-testable without a browser or
a backend — see ``test_drift_detector.py``).

A local summary artifact ``ui_drift_detection_report.json`` is written to
``notes/<project>/harness/`` for debugging (baseline/previous version,
batch ids, diff rows, case verdict counts, version_distortion) — the DB
remains the cross-machine truth.

Usage (standalone):
    python -m semantic_harness._12_runtime_probe.drift_detector --project dealforce
    # + review-required smoke cases for Added elements (opt-in):
    python -m semantic_harness._12_runtime_probe.drift_detector --project dealforce \
        --generate-smoke-cases
    # DEBUG ONLY — pin the version pair instead of the auto-resolved one:
    python -m semantic_harness._12_runtime_probe.drift_detector --project dealforce \
        --baseline-version v1.2 --prev v1.1

Pipeline integration (run_pipeline ``--with-drift-detect``, default OFF):
    from semantic_harness._12_runtime_probe.drift_detector import (
        run_drift_detection,
    )
    summary = run_drift_detection("dealforce", api_base=args.api_base)
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import logging
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from semantic_harness._00_config.project_config import ProjectConfig
from semantic_harness._12_runtime_probe import drift_api_client
from semantic_harness._12_runtime_probe.drift_api_client import (
    DriftApiClient,
    DriftApiError,
)

logger = logging.getLogger(__name__)

# Local summary artifact (written to notes/<project>/harness/).
REPORT_FILENAME = "ui_drift_detection_report.json"

# TestCaseEntity.UiDriftDetail is NVARCHAR(500) — cap the per-case detail
# the same way the precheck's _annotate_ui_drift does.
DETAIL_MAX_LEN = 500

# Status values accepted by the backend's UpdateUiDriftStatus endpoint.
# Versioned semantics (spec: versioned-baseline-drift-triage): diff-hit
# cases are marked ``changed`` and all other checked cases ``unchanged``
# (positive mark), both stamped with the verdict version. The legacy
# ``drifted``/``clean`` constants are kept exported — drift_recovery still
# imports them (legacy rows map drifted→changed on read).
STATUS_CHANGED = "changed"
STATUS_UNCHANGED = "unchanged"
STATUS_DRIFTED = "drifted"
STATUS_CLEAN = "clean"

# How many recent census batches to fetch for the version-pair selection.
# Not 2 anymore: a version may have many batches and we need the newest
# batch of BOTH the baseline and the previous version (50 is a safe bound).
BATCH_FETCH_TOP = 50

# Error hint appended when the previous version has no census batch —
# fail-fast, no implicit backfill (spec: the one-shot seed script owns the
# v1.1 backfill; empty-version legacy batches never join the diff).
PREV_VERSION_MISSING_HINT = (
    "no census batch found for the previous version — run the one-shot "
    "seed script semantic_harness._12_runtime_probe.seed_baseline_version "
    "to backfill the latest legacy census batch with BaselineVersion "
    "(fail-fast: no implicit backfill; empty-version batches never "
    "participate in the version-pair diff)"
)

# ChangeType values accepted by the backend's SaveUiDriftReport endpoint.
CHANGE_ADDED = "Added"
CHANGE_REMOVED = "Removed"
CHANGE_CHANGED = "Changed"

# Task 2 (suite sync): dedicated suite that receives the currently drifted
# cases. Its membership (SuiteEntity.TestCaseIds, comma-separated case id
# string — same storage the case importer reconciles) is reset to EXACTLY
# the drifted set after every MARK stage.
RECOVERY_SUITE_NAME = "UI Drift Recovery"
# SuiteController endpoint that creates the suite (the frontend TestSuite
# page's create/update API). NOTE: its input model has NO TestCaseIds field —
# it only writes suite metadata — so membership is applied afterwards via the
# DB reconcile mechanism (same pattern as
# case_importer.reconcile_suite_and_runhistory).
SUITE_CREATE_ENDPOINT = "/Suite/CreateOrUpdate"
RECOVERY_SUITE_DESCRIPTION = (
    "Auto-managed by the UI drift detector — contains the test cases whose "
    "steps reference drifted UI elements (Removed/Changed). Membership is "
    "reset on every drift detection run; do not edit manually."
)

_STEP_PREFIX_RE = re.compile(r"^\s*\d+\s*[.、)]\s*")


# ── Snapshot item building (census artifact → API items) ────────────────────

def build_snapshot_items(
    census: Dict[str, Any], baseline_version: str = "",
) -> List[Dict[str, Any]]:
    """Flatten a full_dom_census artifact into ImportDomCensusSnapshot items.

    One item per distinct (page, label, type) element row; per-element
    page name / url come from the enclosing page record. When
    ``baseline_version`` is non-empty every item carries
    ``BaselineVersion`` (spec: every snapshot row is stamped with the
    version it was captured against).
    """
    items: List[Dict[str, Any]] = []
    for page_name, page_rec in (census.get("pages") or {}).items():
        if not isinstance(page_rec, dict):
            continue
        url = str(page_rec.get("url") or "")
        for element in page_rec.get("elements") or []:
            if not isinstance(element, dict):
                continue
            item = {
                "PageName": str(page_name),
                "Url": url,
                "ElementLabel": str(element.get("label") or ""),
                "ElementType": str(element.get("element_type") or ""),
                "Visible": bool(element.get("visible", True)),
                "Enabled": bool(element.get("enabled", True)),
                "Count": int(element.get("count", 1) or 0),
                "InModal": bool(element.get("in_modal", False)),
            }
            if baseline_version:
                item["BaselineVersion"] = str(baseline_version)
            items.append(item)
    return items


# ── Diff (pure) ─────────────────────────────────────────────────────────────

def _row_key(row: Dict[str, Any]) -> Tuple[str, str]:
    """Diff key: (PageName, ElementLabel) — spec Task 4."""
    return (
        str(drift_api_client._pick(row, "PageName", "") or ""),
        str(drift_api_client._pick(row, "ElementLabel", "") or ""),
    )


def _row_field(row: Dict[str, Any], name: str, default: Any = None) -> Any:
    return drift_api_client._pick(row, name, default)


def _type_name(element_type: str) -> str:
    """Human-readable element type for detail messages ("button" → "Button")."""
    return element_type.capitalize() if element_type else "Element"


def diff_batches(
    prev_rows: List[Dict[str, Any]],
    latest_rows: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Diff two census batches by (PageName, ElementLabel) key.

    Classification:
      - Added   — key in latest, not in prev (new online element)
      - Removed — key in prev, not in latest (element gone from the live UI)
      - Changed — key in both, but Visible / Enabled / Count differ

    Returns a list of report items:
      ``{"PageName", "ElementLabel", "ElementType", "ChangeType", "Detail"}``.
    Identical batches → ``[]`` (no report rows).
    """
    prev: Dict[Tuple[str, str], Dict[str, Any]] = {
        _row_key(r): r for r in prev_rows if isinstance(r, dict)
    }
    latest: Dict[Tuple[str, str], Dict[str, Any]] = {
        _row_key(r): r for r in latest_rows if isinstance(r, dict)
    }
    items: List[Dict[str, Any]] = []

    for key in prev:
        if key not in latest:
            row = prev[key]
            items.append({
                "PageName": key[0],
                "ElementLabel": key[1],
                "ElementType": str(_row_field(row, "ElementType", "") or ""),
                "ChangeType": CHANGE_REMOVED,
                "Detail": (
                    f"{_type_name(str(_row_field(row, 'ElementType', '') or ''))} "
                    f"'{key[1]}' no longer present on {key[0]}"
                ),
            })

    for key, row in latest.items():
        if key not in prev:
            items.append({
                "PageName": key[0],
                "ElementLabel": key[1],
                "ElementType": str(_row_field(row, "ElementType", "") or ""),
                "ChangeType": CHANGE_ADDED,
                "Detail": (
                    f"{_type_name(str(_row_field(row, 'ElementType', '') or ''))} "
                    f"'{key[1]}' newly present on {key[0]}"
                ),
            })
            continue
        old = prev[key]
        changes: List[str] = []
        for field, fmt in (
            ("Visible", "visible {}→{}"),
            ("Enabled", "enabled {}→{}"),
            ("Count", "count {}→{}"),
        ):
            old_val = _row_field(old, field)
            new_val = _row_field(row, field)
            if old_val is not None and new_val is not None and old_val != new_val:
                changes.append(fmt.format(old_val, new_val))
        if changes:
            items.append({
                "PageName": key[0],
                "ElementLabel": key[1],
                "ElementType": str(_row_field(row, "ElementType", "") or ""),
                "ChangeType": CHANGE_CHANGED,
                "Detail": (
                    f"{_type_name(str(_row_field(row, 'ElementType', '') or ''))} "
                    f"'{key[1]}' changed on {key[0]}: " + ", ".join(changes)
                ),
            })
    return items


# ── Version-pair selection + distortion fingerprint (pure) ──────────────────

def census_element_hash(rows: List[Dict[str, Any]]) -> str:
    """Element-set fingerprint of one census batch: sha1 over the sorted
    (PageName, ElementLabel, ElementType) triples.

    Per page the (label, type) pairs are sorted and combined across pages
    (the page name is part of the key) — a cheap distortion guard per the
    spec (Task 3.3): enough to detect ANY element-set change without a
    full diff; visibility/count flags are deliberately excluded so noise
    does not trigger the distortion warning.
    """
    triples = sorted(
        (
            str(_row_field(row, "PageName", "") or ""),
            str(_row_field(row, "ElementLabel", "") or ""),
            str(_row_field(row, "ElementType", "") or ""),
        )
        for row in rows or []
        if isinstance(row, dict)
    )
    return hashlib.sha1(
        json.dumps(triples, ensure_ascii=False).encode("utf-8")
    ).hexdigest()


def select_version_pair_batches(
    batches: List[Dict[str, Any]],
    baseline_version: str,
    prev_version: Optional[str] = None,
    current_batch_id: str = "",
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Resolve the ``(latest, prev)`` batch pair for the version-pair diff.

    The diff is BETWEEN VERSIONS (spec: versioned-baseline-drift-triage),
    not between the two most recent batches:

      - ``latest`` — newest batch stamped with ``baseline_version``. When
        the backend predates the versioned migration (all rows come back
        with an empty BaselineVersion), falls back to the just-imported
        batch row (known by ``current_batch_id``) so the fresh census is
        not lost — with a warning that reliable version-pair selection
        needs the version-aware backend.
      - ``prev``   — newest batch of the PREVIOUS version. ``prev_version``
        (CLI ``--prev``, DEBUG ONLY) pins it; the default AUTO detection
        picks the newest batch whose version is non-empty and differs from
        the baseline. Empty-version legacy batches NEVER participate
        (unseeded stale snapshots must not pollute the diff).

    Raises:
        RuntimeError: when ``prev_version`` equals the baseline (a version
            cannot be diffed against itself), when the just-imported batch
            is missing from the batch list, or when no census batch exists
            for the previous version (message includes the seed-script
            hint — fail-fast, no implicit backfill).
    """
    if prev_version is not None and prev_version == baseline_version:
        raise RuntimeError(
            f"--prev {prev_version!r} equals the baseline version "
            f"{baseline_version!r} — a version cannot be diffed against "
            "itself (pass the previous version explicitly or drop --prev "
            "for auto detection)"
        )
    clean_batches = [
        b for b in (batches or [])
        if isinstance(b, dict) and str(b.get("BatchId") or "").strip()
    ]

    latest = next(
        (b for b in clean_batches
         if str(b.get("BaselineVersion") or "") == baseline_version),
        None,
    )
    if latest is None and current_batch_id:
        # Legacy backend without BaselineVersion in GetDomCensusBatches —
        # the just-imported batch (known by id) still stands for the
        # baseline version it was imported with.
        fallback = next(
            (b for b in clean_batches
             if str(b.get("BatchId")) == current_batch_id
             and not str(b.get("BaselineVersion") or "")),
            None,
        )
        if fallback is not None:
            latest = fallback
            logger.warning(
                "[DriftDetect] backend returned no BaselineVersion for the "
                "just-imported batch %s — treating it as latest for version "
                "%s (a version-aware backend is required for reliable "
                "version-pair selection)",
                current_batch_id, baseline_version,
            )
    if latest is None:
        raise RuntimeError(
            f"just-imported batch {current_batch_id!r} not found among the "
            f"recent census batches and no batch carries version "
            f"{baseline_version!r} — cannot resolve the latest batch of "
            "the baseline version"
        )

    if prev_version is not None:
        prev = next(
            (b for b in clean_batches
             if str(b.get("BaselineVersion") or "") == prev_version),
            None,
        )
    else:
        # AUTO: newest batch whose version is non-empty AND differs from
        # the baseline (batches are newest-first).
        prev = next(
            (b for b in clean_batches
             if str(b.get("BaselineVersion") or "")
             and str(b.get("BaselineVersion") or "") != baseline_version),
            None,
        )
    if prev is None:
        if not any(str(b.get("BaselineVersion") or "") for b in clean_batches):
            raise RuntimeError(
                f"{PREV_VERSION_MISSING_HINT} (baseline_version="
                f"{baseline_version!r}; NOTE: no batch in DB carries a "
                "BaselineVersion yet — the version-aware backend / Task 1 "
                "DB migration must be applied for version-pair selection)"
            )
        wanted = (
            prev_version if prev_version is not None
            else "<auto: newest batch of a different version>"
        )
        raise RuntimeError(
            f"{PREV_VERSION_MISSING_HINT} (baseline_version="
            f"{baseline_version!r}, prev={wanted!r})"
        )
    return latest, prev


def _check_version_distortion(
    client: "DriftApiClient",
    project_id: int,
    batches: List[Dict[str, Any]],
    baseline_version: str,
    current_items: List[Dict[str, Any]],
    current_batch_id: str,
) -> bool:
    """Version-distortion guard (Task 3.3 — warning level, non-blocking).

    Compares the element-set fingerprint (see :func:`census_element_hash`)
    of the just-imported batch against the newest PREVIOUS batch stamped
    with the SAME baseline version. The version string is the release gate:
    when it did not change but the element set did, the FE code changed
    WITHOUT a version bump — the version-pair diff would silently attribute
    those changes to the wrong release. Signal only: WARNING log +
    ``version_distortion`` boolean; never blocks the run and never guesses
    a version.
    """
    try:
        prev_same_version = next(
            (b for b in batches or []
             if str(b.get("BatchId") or "") != current_batch_id
             and str(b.get("BaselineVersion") or "") == baseline_version),
            None,
        )
        if prev_same_version is None:
            return False  # first batch of this version — nothing to compare
        prev_rows = client.get_dom_census_snapshot_rows(
            project_id, prev_same_version["BatchId"],
        )
        if census_element_hash(prev_rows) == census_element_hash(current_items):
            return False
        logger.warning(
            "[DriftDetect] VERSION DISTORTION — baseline version %s is "
            "unchanged but its element set differs from previous batch %s "
            "(FE code changed without a version bump?). Report rows and "
            "case verdicts are still attributed to %s.",
            baseline_version, prev_same_version["BatchId"], baseline_version,
        )
        return True
    except Exception as exc:  # noqa: BLE001 — warning-level, never blocks
        logger.warning(
            "[DriftDetect] version-distortion check failed (non-blocking): %s",
            exc,
        )
        return False


# ── Case step label extraction (pure) ───────────────────────────────────────

def _decode_test_step_complete(encoded: str) -> List[Dict[str, Any]]:
    """Decode the TestStepComplete column into its step dicts.

    Storage format (case_importer.build_test_step_complete): base64 of
    ``{"steps": [{"step_no", "action", "intent_hint", ...}, ...], "source"}``.
    Returns ``[]`` for empty/undecodable input.
    """
    if not encoded:
        return []
    try:
        raw = base64.b64decode(encoded).decode("utf-8")
        payload = json.loads(raw)
    except (ValueError, OSError):
        return []
    if isinstance(payload, dict):
        steps = payload.get("steps")
    elif isinstance(payload, list):
        steps = payload  # legacy bare-array form
    else:
        return []
    return [s for s in steps if isinstance(s, dict)] if isinstance(steps, list) else []


def _label_from_intent_hint(intent_hint: Any) -> str:
    """Extract the target label from one step's intent_hint.

    Same reading order as the precheck's ``_annotate_ui_drift``:
    ``target.label`` → ``target.text`` → flat top-level ``label``.
    """
    if not isinstance(intent_hint, dict):
        return ""
    target = intent_hint.get("target") or {}
    if isinstance(target, dict):
        label = str(target.get("label") or target.get("text") or "").strip()
        if label:
            return label
    return str(intent_hint.get("label") or "").strip()


def _parse_label_from_action_text(action_text: str) -> str:
    """Parse the element label from a step's action text (fallback when the
    intent_hint carries no label).

    Reuses ``import_pre_sediment._parse_label_from_action_text`` (the proven
    "Click 'X' button" / "Fill 'v' into … 'L'" patterns); falls back to the
    first quoted string.
    """
    if not action_text:
        return ""
    try:
        from semantic_harness._75_import.import_pre_sediment import (
            _parse_label_from_action_text as _impl,
        )
        return _impl(action_text)
    except Exception:  # noqa: BLE001 — defensive fallback only
        quotes = re.findall(r"'([^']+)'", action_text)
        return quotes[0] if quotes else ""


def extract_case_labels(case: Dict[str, Any]) -> List[str]:
    """Collect the element labels a case's steps reference.

    Priority: decoded TestStepComplete intent_hint labels; when a step has
    no intent_hint label, the label is parsed from its action text (the
    TestCaseDetail fallback). Order-preserving, deduped.
    """
    labels: List[str] = []
    seen = set()

    def _add(label: str) -> None:
        label = (label or "").strip()
        if label and label not in seen:
            seen.add(label)
            labels.append(label)

    for step in _decode_test_step_complete(str(case.get("TestStepComplete") or "")):
        label = _label_from_intent_hint(step.get("intent_hint"))
        if not label:
            label = _parse_label_from_action_text(str(step.get("action") or ""))
        _add(label)

    if not labels:
        # Legacy / hand-authored cases: parse the TestCaseDetail lines.
        for line in str(case.get("TestCaseDetail") or "").splitlines():
            action = _STEP_PREFIX_RE.sub("", line).strip()
            if action:
                _add(_parse_label_from_action_text(action))
    return labels


# ── Case ↔ drift matching (pure) ────────────────────────────────────────────

def _normalize_page_name(name: str) -> str:
    """Suffix-insensitive page-name normalization (mirrors the precheck's
    ``_resolve_override_page_key`` strategy 3: strip one trailing
    Page/View suffix, lowercase)."""
    low = "".join(ch for ch in (name or "").lower() if ch.isalnum())
    for suffix in ("page", "view"):
        if low.endswith(suffix) and len(low) > len(suffix):
            low = low[: -len(suffix)]
            break
    return low


def _pages_match(case_page: str, report_page: str) -> bool:
    """Case page (TestCaseEntity.Module) vs report page name."""
    case_page = (case_page or "").strip()
    report_page = (report_page or "").strip()
    if not case_page or not report_page:
        return False
    return (
        case_page == report_page
        or _normalize_page_name(case_page) == _normalize_page_name(report_page)
    )


def match_cases_to_drift(
    report_items: List[Dict[str, Any]],
    cases: List[Dict[str, Any]],
    batch_id_latest: str = "",
) -> List[Dict[str, Any]]:
    """Build per-case UiDriftStatus updates from the drift report.

    A case is marked ``changed`` when ANY of its steps references (exact
    label match — consistent with the precheck's ``_annotate_ui_drift``
    exact ``label in remove`` matching) a Removed/Changed element on the
    SAME page (case Module vs report PageName, suffix-insensitive). Added
    elements never mark cases changed (new online elements do not break
    existing steps). All other checked cases are marked ``unchanged``
    (positive mark — spec: versioned-baseline-drift-triage; both statuses
    are stamped with the verdict version by the UpdateUiDriftStatus call).

    DUAL-SIGNAL GUARD: a case whose CURRENT status is ``drifted`` (the
    pre-versioning live-mask verdict — source↔live historical drift) is
    skipped entirely: the versioned verdict only rewrites
    ''/changed/unchanged and must not clobber the legacy signal. The
    ``drifted`` mark survives until the case is regenerated (regen resets
    the status to '').

    Returns ``[{"TestCaseId": int, "UiDriftStatus": str,
    "UiDriftDetail": str|None}]`` — one entry per case with a usable Id.
    """
    # (page, label) → drift report row (Removed/Changed only).
    drifted_elements: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for item in report_items or []:
        if not isinstance(item, dict):
            continue
        if _row_field(item, "ChangeType") not in (CHANGE_REMOVED, CHANGE_CHANGED):
            continue
        page = str(_row_field(item, "PageName", "") or "")
        label = str(_row_field(item, "ElementLabel", "") or "")
        if page and label:
            drifted_elements[(page, label)] = item

    updates: List[Dict[str, Any]] = []
    for case in cases or []:
        if not isinstance(case, dict):
            continue
        try:
            case_id = int(str(case.get("Id") or "").strip())
        except (TypeError, ValueError):
            continue
        if case_id <= 0:
            continue
        # Dual-signal guard: never overwrite a legacy live-mask 'drifted'
        # verdict with a versioned changed/unchanged verdict.
        current_status = str(case.get("UiDriftStatus") or "").strip().lower()
        if current_status == STATUS_DRIFTED:
            continue
        case_page = str(case.get("Module") or "")
        labels = set(extract_case_labels(case))
        notes: List[str] = []
        for (page, label), item in drifted_elements.items():
            if label not in labels:
                continue
            if not _pages_match(case_page, page):
                continue
            change_type = _row_field(item, "ChangeType")
            type_name = _type_name(str(_row_field(item, "ElementType", "") or ""))
            if change_type == CHANGE_REMOVED:
                notes.append(
                    f"{type_name} '{label}' no longer present on {page}"
                    + (f" (batch {batch_id_latest})" if batch_id_latest else "")
                )
            else:  # Changed
                detail = str(_row_field(item, "Detail", "") or "")
                suffix = f" (batch {batch_id_latest})" if batch_id_latest else ""
                notes.append(
                    f"{type_name} '{label}' changed on {page}{suffix}"
                    + (f": {detail.split(': ', 1)[-1]}" if ": " in detail else "")
                )
        if notes:
            updates.append({
                "TestCaseId": case_id,
                "UiDriftStatus": STATUS_CHANGED,
                "UiDriftDetail": "; ".join(notes)[:DETAIL_MAX_LEN],
            })
        else:
            updates.append({
                "TestCaseId": case_id,
                "UiDriftStatus": STATUS_UNCHANGED,
                "UiDriftDetail": None,
            })
    return updates


# ── Recovery-suite sync (Task 2: SUITE SYNC stage) ──────────────────────────

def compute_suite_membership_changes(
    current_members: List[int],
    drifted_ids: Set[int],
) -> Tuple[List[int], List[int]]:
    """Compute the suite membership delta (pure — unit-tested).

    The ``UI Drift Recovery`` suite must contain EXACTLY the currently
    drifted cases, so:
      - to_add    = drifted − current (cases newly drifted)
      - to_remove = current − drifted (cases recovered / no longer drifted)

    Both lists are returned sorted ascending (stable CSV ordering). Inputs
    tolerate duplicates and stray types: values are int-coerced and
    non-positive / unparseable entries are dropped.
    """
    def _clean(values) -> Set[int]:
        out: Set[int] = set()
        for value in values or []:
            try:
                iv = int(str(value).strip())
            except (TypeError, ValueError):
                continue
            if iv > 0:
                out.add(iv)
        return out

    current = _clean(current_members)
    drifted = _clean(drifted_ids)
    return sorted(drifted - current), sorted(current - drifted)


def _parse_suite_member_ids(raw: str) -> List[int]:
    """Parse SuiteEntity.TestCaseIds (comma-separated id string) → id list."""
    return [
        int(part) for part in (raw or "").split(",")
        if part.strip().isdigit()
    ]


def _get_recovery_suite_row(conn, project_id: int) -> Tuple[int, List[int]]:
    """DB lookup: the project's ``UI Drift Recovery`` suite.

    Returns ``(suite_id, current_members)`` — ``(0, [])`` when the suite
    does not exist.
    """
    from semantic_harness._90_pipeline import case_importer
    cursor = conn.cursor()
    case_importer._execute(
        cursor,
        "SELECT TOP 1 Id, TestCaseIds FROM SuiteEntity "
        "WHERE ProjectId = %s AND Name = %s AND BaseIsDelete = 0 "
        "ORDER BY Id DESC",
        (project_id, RECOVERY_SUITE_NAME),
        conn,
    )
    row = cursor.fetchone()
    if not row:
        return 0, []
    return int(row[0]), _parse_suite_member_ids(str(row[1] or ""))


def _create_recovery_suite(client: DriftApiClient, project_id: int) -> int:
    """Create the empty ``UI Drift Recovery`` suite via the backend API.

    Uses POST /Suite/CreateOrUpdate (the frontend TestSuite page's
    create/update endpoint). That API writes suite METADATA only — its
    input model has no TestCaseIds field — so the suite is created empty
    and membership is applied afterwards via the DB reconcile mechanism.

    Returns the suite id parsed from the response (0 when unavailable —
    the caller re-resolves the row via the DB anyway).
    """
    body = {
        "ProjectId": str(project_id),
        "Name": RECOVERY_SUITE_NAME,
        "Description": RECOVERY_SUITE_DESCRIPTION,
        "queueSize": "0",
    }
    # DriftApiClient._request is private-by-convention but is the package's
    # only shared transport (auth header, Tag==1 envelope, DriftApiError);
    # drift_api_client must not be modified per spec, so the suite endpoint
    # is issued through it.
    payload = client._request("POST", SUITE_CREATE_ENDPOINT, json_body=body)
    try:
        return int(str(drift_api_client._pick(payload, "Data", "") or "").strip())
    except ValueError:
        return 0


def sync_recovery_suite(
    project_id: int,
    drifted_case_ids: Set[int],
    client: Optional[DriftApiClient] = None,
    conn=None,
) -> int:
    """SUITE SYNC stage — make ``UI Drift Recovery`` match the drifted set.

    Membership model: ``SuiteEntity.TestCaseIds`` is a comma-separated case
    id string (the same table/membership the case importer reconciles).
    This function:
      1. Looks the suite up by (ProjectId, Name) in the DB.
      2. When it does not exist AND there is at least one drifted case,
         creates it via POST /Suite/CreateOrUpdate (design decision: no
         empty suites on fully clean runs).
      3. Rewrites TestCaseIds to EXACTLY ``drifted_case_ids`` — newly
         drifted cases are added, recovered cases are pruned (an empty
         drifted set therefore empties the suite).

    NON-BLOCKING contract: the caller wraps this in try/except — a sync
    failure must never break drift detection or case marking.

    Args:
        project_id: DB project id.
        drifted_case_ids: Case ids currently marked ``drifted`` by MARK.
        client: DriftApiClient for suite creation (created on demand).
        conn: Optional injected DB connection (tests); a case_importer
            connection is opened otherwise.

    Returns:
        Number of members the suite now holds (0 when none / not created).
    """
    from semantic_harness._90_pipeline import case_importer
    owned_conn = conn is None
    if owned_conn:
        if not case_importer.DEFAULT_CONN_STR:
            raise RuntimeError(
                "HARNESS_DB_CONN_STR is not set — cannot sync the recovery "
                "suite (set the env var or pass conn=)"
            )
        conn = case_importer._get_connection(case_importer.DEFAULT_CONN_STR)
    try:
        suite_id, current_members = _get_recovery_suite_row(conn, project_id)
        to_add, to_remove = compute_suite_membership_changes(
            current_members, drifted_case_ids,
        )

        if suite_id <= 0:
            if not to_add:
                logger.info(
                    "[DriftDetect] no drifted cases and no '%s' suite — "
                    "skipping suite creation (project_id=%d)",
                    RECOVERY_SUITE_NAME, project_id,
                )
                return 0
            client = client or DriftApiClient()
            created_id = _create_recovery_suite(client, project_id)
            # Re-resolve via the DB (authoritative); fall back to the id
            # returned by the create API when the row is not yet visible.
            suite_id, current_members = _get_recovery_suite_row(
                conn, project_id,
            )
            if suite_id <= 0:
                suite_id = created_id
            if suite_id <= 0:
                raise RuntimeError(
                    f"created '{RECOVERY_SUITE_NAME}' for project_id="
                    f"{project_id} but the suite row is not resolvable"
                )
            to_add, to_remove = compute_suite_membership_changes(
                [], drifted_case_ids,
            )

        if not to_add and not to_remove:
            logger.info(
                "[DriftDetect] suite '%s' (id=%d) already in sync — %d "
                "member(s)", RECOVERY_SUITE_NAME, suite_id, len(current_members),
            )
            return len(current_members)

        # Exact-target semantics: TestCaseIds := sorted cleaned drifted ids.
        new_members = sorted(set(to_add) | (set(current_members) - set(to_remove)))
        new_ids = ",".join(str(i) for i in new_members)
        cursor = conn.cursor()
        case_importer._execute(
            cursor,
            "UPDATE SuiteEntity SET TestCaseIds = %s "
            "WHERE Id = %s AND BaseIsDelete = 0",
            (new_ids, suite_id),
            conn,
        )
        conn.commit()
        logger.info(
            "[DriftDetect] suite '%s' synced — added=%d removed=%d "
            "members=%d (suite_id=%d project_id=%d)",
            RECOVERY_SUITE_NAME, len(to_add), len(to_remove),
            len(new_members), suite_id, project_id,
        )
        return len(new_members)
    finally:
        if owned_conn:
            try:
                conn.close()
            except Exception:  # noqa: BLE001 — best-effort close
                pass


# ── Orchestration ───────────────────────────────────────────────────────────

def _resolve_project_id(project: str) -> int:
    """Resolve the DB project id (ProjectConfig → HARNESS_PROJECT_ID env)."""
    try:
        project_id = int(ProjectConfig.load(project).project_id or 0)
        if project_id > 0:
            return project_id
    except Exception as exc:  # noqa: BLE001 — config problems fall to env
        logger.warning(
            "[DriftDetect] ProjectConfig.load(%s) failed: %s — trying "
            "HARNESS_PROJECT_ID", project, exc,
        )
    try:
        return int(os.environ.get("HARNESS_PROJECT_ID", "") or 0)
    except ValueError:
        return 0


def _new_batch_id() -> Tuple[str, str]:
    """Generate a sortable batch id + ISO probe time for this run."""
    now = datetime.now(timezone.utc).astimezone()
    return now.strftime("%Y%m%dT%H%M%S"), now.isoformat()


def run_drift_detection(
    project: str,
    api_base: Optional[str] = None,
    census: Optional[Dict[str, Any]] = None,
    generate_smoke_cases: bool = False,
    baseline_version: Optional[str] = None,
    prev_version: Optional[str] = None,
) -> Dict[str, Any]:
    """Run the full drift pipeline for ``project`` (see module docstring).

    Args:
        project: Project name (e.g. "dealforce").
        api_base: Optional backend base URL override (default: resolution
            chain in ``drift_api_client.resolve_api_base``).
        census: Optional pre-computed full_dom_census structure (skips the
            Playwright scan — used by tests and pipeline re-runs).
        generate_smoke_cases: Opt-in (Task 5.1, default OFF) — generate and
            import review-required smoke cases for Added elements via
            :mod:`drift_smoke_casegen` (non-blocking on failure).
        baseline_version: DEBUG-ONLY baseline version override (CLI
            ``--baseline-version``). Production runs leave it unset — the
            version comes from the census stamp written by the probe
            (FE package.json source of truth).
        prev_version: DEBUG-ONLY previous version pin (CLI ``--prev``).
            Default AUTO: the newest census batch of a different version.

    Returns:
        Summary dict: ``{"ok": bool, "batch_id", "pages", "elements",
        "imported", "first_batch": bool, "baseline_version", "prev_version",
        "batch_id_prev", "batch_id_latest", "report_rows", "cases_changed",
        "cases_unchanged", "cases_drifted", "cases_clean" (legacy aliases),
        "version_distortion": bool, "version_name", "prev_version_name",
        "smoke_cases_generated",
        "smoke_cases_imported", "smoke_cases_skipped", "report_path"}``.
    """
    summary: Dict[str, Any] = {
        "ok": False, "batch_id": "", "pages": 0, "elements": 0,
        "imported": 0, "first_batch": False, "baseline_version": "",
        "prev_version": "", "batch_id_prev": "", "batch_id_latest": "",
        "report_rows": 0, "cases_changed": 0, "cases_unchanged": 0,
        "cases_drifted": 0, "cases_clean": 0, "version_distortion": False,
        "version_name": "", "prev_version_name": "",
        "smoke_cases_generated": 0, "smoke_cases_imported": 0,
        "smoke_cases_skipped": 0, "report_path": "",
    }

    # ── Step 1: scan (or reuse the given census) ─────────────────────────
    if census is None:
        from semantic_harness._12_runtime_probe.full_page_scanner import (
            run_full_scan,
        )
        census = asyncio.run(run_full_scan(project))
    pages = census.get("pages") or {}
    if not pages:
        raise RuntimeError(
            f"full-page scan produced no pages for project '{project}' "
            "(login failed or every page failed to navigate — see the "
            "[FullScan] logs)"
        )

    # ── Baseline version resolution (Task 3.1/3.2) ───────────────────────
    # Single source of truth chain: explicit baseline_version argument
    # (DEBUG ONLY, CLI --baseline-version) > the census artifact stamp the
    # probe wrote (FE package.json read at scan time) > a fresh FE
    # package.json read (census fixtures without a stamp). An EMPTY version
    # must NEVER fall back to "whatever the last run used" — a wrong/stale
    # version stamps the snapshot rows and silently pollutes every
    # version-pair diff, so we fail fast instead.
    baseline_version = (baseline_version or "").strip() \
        or str(census.get("baseline_version") or "").strip()
    if not baseline_version:
        from semantic_harness._12_runtime_probe.full_page_scanner import (
            read_baseline_version,
        )
        baseline_version = read_baseline_version()
    if not baseline_version:
        raise RuntimeError(
            "baseline version is empty — refusing to import an unversioned "
            "census batch. Check the DealForce FE repo package.json "
            "('version' field) or pass --baseline-version (DEBUG ONLY). A "
            "wrong version would pollute the version-pair diff; never "
            "reuse the previous run's version."
        )
    summary["baseline_version"] = baseline_version

    # ── Step 2: import the snapshot batch ────────────────────────────────
    project_id = _resolve_project_id(project)
    if project_id <= 0:
        raise RuntimeError(
            f"cannot resolve project_id for '{project}' — set project_id in "
            "the project config or the HARNESS_PROJECT_ID env var"
        )
    client = DriftApiClient(api_base=api_base)
    batch_id, probe_time = _new_batch_id()

    # Master-table display names (master-data revision — DISPLAY ONLY, the
    # stamp is already the stable VersionCode): code → formal name for the
    # summary artifact. Best-effort: a lookup failure logs a warning and
    # leaves the names empty (never blocks the detection pipeline).
    name_by_code: Dict[str, str] = {}
    try:
        name_by_code = {
            str(m.get("VersionCode") or "").strip():
                str(m.get("DisplayName") or "").strip()
            for m in client.get_drift_version_master_list(project_id)
            if isinstance(m, dict)
        }
    except Exception as exc:  # noqa: BLE001 — display-only, non-blocking
        logger.warning(
            "[DriftDetect] version master name lookup failed "
            "(non-blocking, display only): %s", exc,
        )
    summary["version_name"] = name_by_code.get(baseline_version, "")

    items = build_snapshot_items(census, baseline_version=baseline_version)
    summary["batch_id"] = batch_id
    summary["pages"] = len(pages)
    summary["elements"] = len(items)

    imported = client.import_dom_census_snapshot(
        project_id=project_id,
        batch_id=batch_id,
        probe_time=probe_time,
        items=items,
        baseline_version=baseline_version,
    )
    summary["imported"] = imported
    logger.info(
        "[DriftDetect] snapshot imported — batch=%s version=%s pages=%d "
        "elements=%d imported=%d",
        batch_id, baseline_version, len(pages), len(items), imported,
    )

    # ── Step 3: fetch recent batches and resolve the VERSION PAIR ────────
    # The diff is BETWEEN VERSIONS (each version's newest batch), not
    # between "the latest two batches" — a version may have many batches
    # and empty-version legacy batches never participate.
    batches = client.get_dom_census_batches(project_id, top=BATCH_FETCH_TOP)

    # Version-distortion guard (Task 3.3): version string unchanged but
    # the element set differs from the previous same-version batch → the
    # FE code changed without a version bump. Warning + summary boolean,
    # never blocks (runs on both the first-run and diff paths).
    summary["version_distortion"] = _check_version_distortion(
        client, project_id, batches, baseline_version, items, batch_id,
    )

    if len(batches) < 2:
        summary["first_batch"] = True
        logger.info(
            "[DriftDetect] first batch — baseline recorded "
            "(version=%s, %d pages / %d elements; no previous version to "
            "diff against; run the detector again after the next release "
            "to detect drift)",
            baseline_version, len(pages), len(items),
        )
        _write_local_report(project, summary)
        summary["ok"] = True
        return summary

    latest_batch, prev_batch = select_version_pair_batches(
        batches, baseline_version,
        prev_version=prev_version, current_batch_id=batch_id,
    )
    summary["batch_id_latest"] = latest_batch["BatchId"]
    summary["batch_id_prev"] = prev_batch["BatchId"]
    summary["prev_version"] = str(prev_batch.get("BaselineVersion") or "")
    summary["prev_version_name"] = name_by_code.get(summary["prev_version"], "")

    # ── Step 4: diff the two batches ─────────────────────────────────────
    prev_rows = client.get_dom_census_snapshot_rows(
        project_id, prev_batch["BatchId"],
    )
    latest_rows = client.get_dom_census_snapshot_rows(
        project_id, latest_batch["BatchId"],
    )
    report_items = diff_batches(prev_rows, latest_rows)
    summary["report_rows"] = len(report_items)
    logger.info(
        "[DriftDetect] diff %s → %s: prev_rows=%d latest_rows=%d "
        "report_rows=%d (added=%d removed=%d changed=%d)",
        prev_batch["BatchId"], latest_batch["BatchId"],
        len(prev_rows), len(latest_rows), len(report_items),
        sum(1 for r in report_items if r["ChangeType"] == CHANGE_ADDED),
        sum(1 for r in report_items if r["ChangeType"] == CHANGE_REMOVED),
        sum(1 for r in report_items if r["ChangeType"] == CHANGE_CHANGED),
    )

    # ── Step 5: save the drift report ────────────────────────────────────
    if report_items:
        saved = client.save_ui_drift_report(
            project_id=project_id,
            batch_id_prev=prev_batch["BatchId"],
            batch_id_latest=latest_batch["BatchId"],
            items=report_items,
        )
        logger.info(
            "[DriftDetect] drift report saved — %d row(s) (prev=%s "
            "latest=%s)", saved, prev_batch["BatchId"], latest_batch["BatchId"],
        )
    else:
        logger.info("[DriftDetect] no drift detected — batches are identical")

    # ── Step 6: mark affected test cases (changed@version / unchanged@version)
    cases = client.get_project_test_cases(project_id)
    updates = match_cases_to_drift(
        report_items, cases, batch_id_latest=latest_batch["BatchId"],
    )
    summary["cases_changed"] = sum(
        1 for u in updates if u["UiDriftStatus"] == STATUS_CHANGED
    )
    summary["cases_unchanged"] = sum(
        1 for u in updates if u["UiDriftStatus"] == STATUS_UNCHANGED
    )
    # Legacy aliases (drift_recovery / run_pipeline read these keys).
    summary["cases_drifted"] = summary["cases_changed"]
    summary["cases_clean"] = summary["cases_unchanged"]
    # Dual-signal bookkeeping: cases still carrying the pre-versioning
    # live-mask 'drifted' mark (source↔live historical drift). The
    # versioned verdicts above do NOT overwrite them — two independent
    # signals co-exist; 'drifted' clears only when the case is regenerated.
    summary["legacy_drifted"] = sum(
        1 for c in cases
        if isinstance(c, dict)
        and str(c.get("UiDriftStatus") or "").strip().lower() == STATUS_DRIFTED
    )
    summary["legacy_drifted_note"] = (
        "legacy_drifted = cases keeping the pre-versioning live-mask "
        "'drifted' mark (source-vs-live historical drift); versioned "
        "changed/unchanged verdicts never overwrite it — it clears only "
        "when the case is regenerated"
    )
    logger.info(
        "[DriftDetect] legacy_drifted=%d (pre-versioning live-mask marks "
        "preserved — versioned verdicts don't overwrite them until regen)",
        summary["legacy_drifted"],
    )
    if updates:
        # Verdict version travels with every update (backend Task 2.1
        # writes UiDriftStatus + DriftBaselineVersion in one batch).
        updated = client.update_ui_drift_status(
            updates, version=baseline_version,
        )
        logger.info(
            "[DriftDetect] case statuses updated — changed=%d unchanged=%d "
            "version=%s backend_updated=%d",
            summary["cases_changed"], summary["cases_unchanged"],
            baseline_version, updated,
        )
    else:
        logger.info(
            "[DriftDetect] project has no test cases — nothing to mark"
        )

    for row in report_items:
        logger.info(
            "[DriftDetect] %s %s: %s",
            row["ChangeType"], row["ElementLabel"], row["Detail"],
        )

    # ── Step 7: SUITE SYNC — mount changed cases into "UI Drift Recovery" ─
    # Non-blocking: a sync failure logs a warning and never breaks drift
    # detection or case marking (runs after the first-run early exit, so a
    # baseline run never syncs).
    changed_case_ids = {
        u["TestCaseId"] for u in updates if u["UiDriftStatus"] == STATUS_CHANGED
    }
    try:
        summary["suite_synced"] = sync_recovery_suite(
            project_id, changed_case_ids, client=client,
        )
    except Exception as exc:  # noqa: BLE001 — non-blocking by design
        logger.warning(
            "[DriftDetect] recovery-suite sync failed: %s (non-blocking — "
            "drift detection results are unaffected)", exc,
        )

    # ── Step 8: generate smoke cases for Added elements (opt-in) ─────────
    if generate_smoke_cases:
        try:
            from semantic_harness._12_runtime_probe import drift_smoke_casegen
            page_urls = {
                str(name): str((rec or {}).get("url") or "")
                for name, rec in (pages or {}).items()
                if isinstance(rec, dict)
            }
            smoke = drift_smoke_casegen.run_smoke_case_generation(
                project=project,
                project_id=project_id,
                report_items=report_items,
                existing_case_names={
                    str(c.get("TestName") or "")
                    for c in cases if isinstance(c, dict)
                },
                page_urls=page_urls,
            )
            summary["smoke_cases_generated"] = smoke.get("generated", 0)
            summary["smoke_cases_imported"] = smoke.get("imported", 0)
            summary["smoke_cases_skipped"] = smoke.get("skipped", 0)
        except Exception as exc:  # noqa: BLE001 — non-blocking by design
            logger.warning(
                "[DriftDetect] smoke case generation failed: %s "
                "(non-blocking — drift detection results are unaffected)", exc,
            )

    _write_local_report(project, summary, report_items=report_items)
    summary["ok"] = True
    return summary


def _write_local_report(
    project: str,
    summary: Dict[str, Any],
    report_items: Optional[List[Dict[str, Any]]] = None,
) -> None:
    """Write the local ui_drift_detection_report.json summary artifact.

    Best-effort — a write failure never fails the run (the DB is the
    cross-machine truth; this file is a debugging aid).
    """
    try:
        harness_dir = ProjectConfig.load(project).output_dir
        harness_dir.mkdir(parents=True, exist_ok=True)
        path = harness_dir / REPORT_FILENAME
        path.write_text(
            json.dumps(
                {**summary, "report_items": report_items or []},
                indent=2, ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        summary["report_path"] = str(path)
    except Exception as exc:  # noqa: BLE001 — non-blocking artifact
        logger.warning(
            "[DriftDetect] failed to write %s: %s (non-blocking)",
            REPORT_FILENAME, exc,
        )


# ── CLI ─────────────────────────────────────────────────────────────────────

def main() -> int:
    """CLI entry point (see module docstring for usage)."""
    parser = argparse.ArgumentParser(
        description="UI drift detector — scan the live app, persist the DOM "
                    "census batch, diff the latest two batches, save the "
                    "drift report and mark affected test cases.",
    )
    parser.add_argument(
        "--project", required=True,
        help="Project name (e.g. dealforce)",
    )
    parser.add_argument(
        "--api-base", default="",
        help="Backend API base URL override "
             "(default: HARNESS_API_BASE_URL env → http://localhost:5001)",
    )
    parser.add_argument(
        "--generate-smoke-cases", action="store_true", default=False,
        help="Generate minimal review-required smoke cases for Added "
             "elements (Tag='ui-drift', NewCreate=1) and import them via "
             "the existing case importer — import only, NOT auto-executed "
             "(default OFF)",
    )
    parser.add_argument(
        "--baseline-version", default="",
        help="DEBUG ONLY — override the BaselineVersion that is normally "
             "read automatically from the DealForce FE repo package.json "
             "(via the probe's census stamp). Production runs must NOT "
             "pass this: a wrong/stale version stamps census rows and "
             "silently pollutes the version-pair drift diff.",
    )
    parser.add_argument(
        "--prev", default="",
        help="DEBUG ONLY — pin the previous version for the diff "
             "(default: auto — the newest census batch of a different "
             "version). When the pinned version has no census batch the "
             "run fails with a seed-script hint.",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8")

    try:
        summary = run_drift_detection(
            args.project, api_base=args.api_base or None,
            generate_smoke_cases=args.generate_smoke_cases,
            baseline_version=args.baseline_version or None,
            prev_version=args.prev or None,
        )
    except (DriftApiError, RuntimeError) as exc:
        logger.error("[DriftDetect] run failed: %s", exc)
        return 1
    logger.info("[DriftDetect] DONE — %s", json.dumps(
        {k: v for k, v in summary.items() if k != "report_items"},
        ensure_ascii=False,
    ))
    return 0


if __name__ == "__main__":
    sys.exit(main())
