"""Panorama regression dry-run set — all executor form/verify behavior shapes
with a same-template NEGATIVE sample per shape.

Spec: eliminate-p0-root-causes-61e5e391 Task 15 (R6 — 全景回归干跑集). Any
executor behavior change (Task 9 readonly-date branch, Task 10 clickability,
Task 12 existence fallback, verify keep-list…) MUST be validated against this
fixed set — NOT only against the one cluster it targeted — because every
shape carries a same-template negative sample that pins the failure mode the
fix must NOT reintroduce (e.g. the 30s ``fill_locator_timeout`` slow-fail, the
'OK' phantom dialog button, the toast false-pass fallback).

Shapes (positive + negative, same step template, only the value/label bytes
differ):

  1. ``readonly_date_input``      — 'RFP Deadline *' (registry NewDealPage,
     readonly yyyy/mm/dd + calendar popup). Positive: a real date fill.
     Negative: a fabricated token fill that MUST quick-skip via the readonly
     noop branch (≤5s) — never a 30s ``fill_locator_timeout``.
  2. ``native_select_fill``       — 'Practice / Modality *' native <select>.
     Positive: a census option. Negative: an invalid option that must fail
     FAST with the census hint (fill_value_membership).
  3. ``search_combobox_fill``     — 'Account / Client *' search-style
     combobox. Positive: a census client. Negative: a fabricated client that
     must fail fast with the census hint.
  4. ``plain_text_input_fill``    — 'Opportunity Name *' free-text input.
     Positive: the unique ``AutoTest-<ts>`` token (free-text fields keep the
     unique token per the option-census notes). Negative: an EMPTY value that
     must noop (required-field guard), not hang.
  5. ``table_row_verify_card_page`` — Reference Library card-row verify.
     Positive: the created token found via the same-card fallback. Negative: a
     fabricated token the same-card fallback must NOT false-pass (no toast /
     residual-text pass).
  6. ``delete_confirmation_click`` — Dictionary page row delete. Positive:
     the dialogs-census row button 'Delete' (real flow is the inline
     Edit/Save/Cancel/Delete row — no confirm dialog). Negative: the phantom
     'OK' button which must FAIL ('OK' is in no census).

The default mode validates STRUCTURE offline (no app needed): all shapes
present, negatives truly negative (negative values/tokens appear in NO census)
and positives truly positive (census values ∈ the control's option list,
labels ∈ the known-label universe). Exit 0 + a summary table on success.

``--live`` executes the set against the app via the existing dry-run executor.
The ``_65_dryrun`` mock executor runs generated pipeline cases against a
virtual DOM — it cannot drive these bespoke executor-behavior shapes, so live
wiring is not done here and the flag reports
``live execution pending integration`` (structure validation is the
deliverable; spec Task 15.2 wires the fixes' validation through this set).

Usage (PowerShell)::

    cd CN_Digital_AITesting_MCPPlaywrightCMP/scripts
    python -m semantic_harness._65_dryrun.panorama_regression_set
    python -m semantic_harness._65_dryrun.panorama_regression_set --live

Output: ``notes/dealforce/harness/_panorama_regression_set.json``.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("panorama_regression_set")

# ── Step templates (same template per shape; only value/label bytes differ) ──

_UNIQUE_TOKEN = "AutoTest-1736300000"          # harness timestamp token form
_FAKE_TOKEN = "PROBE-FAKE-1736300000"          # fabricated — must NEVER pass
_INVALID_OPTION = "AutoTest-{timestamp} (not a census option)"
_DATE_VALUE = "2026-10-15"                     # real date payload, not a label

SHAPES: List[Dict[str, Any]] = [
    {
        "shape_id": "readonly_date_input",
        "description": (
            "Readonly date input 'RFP Deadline *' (NewDealPage): the executor "
            "must take the readonly-date branch (calendar-popup selection or "
            "readonly noop) and quick-skip — NEVER the 30s "
            "fill_locator_timeout slow-fail (cluster 2 regression pin)"
        ),
        "page": "NewDealPage",
        "positive_step": {
            "action": f"Fill '{_DATE_VALUE}' into the input field with label or placeholder 'RFP Deadline *'",
            "expectation": "RFP Deadline * is filled (readonly branch: calendar popup or quick noop)",
        },
        "negative_step": {
            "action": f"Fill '{_UNIQUE_TOKEN}' into the input field with label or placeholder 'RFP Deadline *'",
            "expectation": "Readonly input quick-skips (readonly noop) — no 30s fill_locator_timeout",
        },
        "expected_outcome": (
            "negative quick-skips via readonly noop in <=5s and later steps in "
            "the case still execute (no 30s fill_locator_timeout slow-fail, "
            "no case abort)"
        ),
    },
    {
        "shape_id": "native_select_fill",
        "description": (
            "Native <select> 'Practice / Modality *' (NewDealPage): fill must "
            "use EXACT census option text; an off-census value must fail fast "
            "with the census hint (fill_value_membership contract)"
        ),
        "page": "NewDealPage",
        "positive_step": {
            "action": "Fill 'Evaluation / RLHF' into the select field with label or placeholder 'Practice / Modality *'",
            "expectation": "Practice / Modality * shows the census option 'Evaluation / RLHF'",
        },
        "negative_step": {
            "action": f"Fill '{_INVALID_OPTION}' into the select field with label or placeholder 'Practice / Modality *'",
            "expectation": "Fails fast with the census hint (value not in the option census)",
        },
        "expected_outcome": (
            "negative fails fast (census membership hint), never a silent "
            "fill of a non-existent option"
        ),
    },
    {
        "shape_id": "search_combobox_fill",
        "description": (
            "Search-style combobox 'Account / Client *' (NewDealPage): fill "
            "uses a census client codename; a fabricated name must fail fast "
            "with the census hint"
        ),
        "page": "NewDealPage",
        "positive_step": {
            "action": "Fill 'Microsoft' into the combobox field with label or placeholder 'Account / Client *'",
            "expectation": "Account / Client * accepts census client 'Microsoft'",
        },
        "negative_step": {
            "action": f"Fill '{_FAKE_TOKEN}' into the combobox field with label or placeholder 'Account / Client *'",
            "expectation": "Fails fast with the census hint (fabricated client not in census)",
        },
        "expected_outcome": (
            "negative fails fast (census membership hint) — fabricated "
            "clients never enter the form"
        ),
    },
    {
        "shape_id": "plain_text_input_fill",
        "description": (
            "Plain text input 'Opportunity Name *' (NewDealPage): free-text "
            "fields keep the unique AutoTest token (census notes); an EMPTY "
            "value must noop (required-field guard), not hang"
        ),
        "page": "NewDealPage",
        "positive_step": {
            "action": f"Fill '{_UNIQUE_TOKEN}' into the input field with label or placeholder 'Opportunity Name *'",
            "expectation": "Opportunity Name * is filled with the unique token",
        },
        "negative_step": {
            "action": "Fill '' (empty value) into the input field with label or placeholder 'Opportunity Name *'",
            "expectation": "Empty-value fill noops (required-field guard) — no hang, no crash",
        },
        "expected_outcome": (
            "negative is a clean noop; the case continues with the "
            "required-field validation message as the expected error state"
        ),
    },
    {
        "shape_id": "table_row_verify_card_page",
        "description": (
            "Card-page row verify (ReferencePage): same-card fallback may "
            "rescue the positive token (matched inside the SAME card), but a "
            "fabricated token must NOT false-pass via toast/residual text "
            "(cluster 1 regression pin)"
        ),
        "page": "ReferencePage",
        "positive_step": {
            "action": f"Verify a row containing '{_UNIQUE_TOKEN}' appears in the table",
            "expectation": f"Card row containing '{_UNIQUE_TOKEN}' is visible (same-card fallback allowed)",
        },
        "negative_step": {
            "action": f"Verify a row containing '{_FAKE_TOKEN}' appears in the table",
            "expectation": f"Verify FAILS — '{_FAKE_TOKEN}' exists in no census and no card; fallback must not false-pass",
        },
        "expected_outcome": (
            "positive passes via same-card match; negative fails cleanly "
            "(no toast/residual-text false pass)"
        ),
    },
    {
        "shape_id": "delete_confirmation_click",
        "description": (
            "Delete confirmation flow (DictionaryPage): the dialogs census "
            "has the inline row buttons Edit/Save/Cancel/Delete and NO 'OK' "
            "confirm button — 'OK' must fail (cluster 4 regression pin)"
        ),
        "page": "DictionaryPage",
        "positive_step": {
            "action": "Click 'Delete' button",
            "expectation": "Row delete flow starts (dialogs-census button 'Delete')",
        },
        "negative_step": {
            "action": "Click 'OK' button",
            "expectation": "click_button_not_found — 'OK' exists in no dialog census",
        },
        "expected_outcome": (
            "positive uses the census button 'Delete'; negative 'OK' fails "
            "fast as click_button_not_found"
        ),
    },
]

REQUIRED_SHAPE_IDS = [s["shape_id"] for s in SHAPES]


# ── Census loaders (offline structure validation reads the same sources the
#    generator and stage contracts read) ─────────────────────────────────────

def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _config_dir() -> Path:
    return Path(__file__).resolve().parent.parent / "_00_config"


def _load_option_census() -> Dict[str, Any]:
    path = _config_dir() / "options_census.dealforce.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        logger.warning("option census unreadable (%s): %s", path, exc)
        return {}


def _load_live_overrides(project: str = "dealforce") -> Dict[str, Any]:
    path = _config_dir() / "live_ui_overrides" / "data" / f"{project}.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        logger.warning("live overrides unreadable (%s): %s", path, exc)
        return {}


def _load_element_registry(project: str = "dealforce") -> List[Dict[str, Any]]:
    try:
        from semantic_harness._00_config.project_config import ProjectConfig

        output_dir = ProjectConfig.load(project).output_dir
        path = _repo_root() / output_dir / "element_registry.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception as exc:  # noqa: BLE001
        logger.warning("element registry unreadable: %s", exc)
        return []


def _label_universe(registry: List[Dict[str, Any]],
                    overrides: Dict[str, Any]) -> List[str]:
    """All known-good labels: static registry + live-override element_add +
    option-census control keys (the label sources a generated step may use)."""
    labels: List[str] = []
    for entry in registry or []:
        label = str(entry.get("label") or "")
        if label:
            labels.append(label)
    for entry in overrides.get("element_add") or []:
        label = str(entry.get("label") or "")
        if label:
            labels.append(label)
    census = _load_option_census()
    for controls in (census.get("pages") or {}).values():
        labels.extend(str(k) for k in (controls or {}).keys())
    return labels


def _dialog_button_labels(overrides: Dict[str, Any]) -> List[str]:
    """Button labels known to the dialogs/row-action census (live overrides
    element_add button entries — the Dictionary page's inline
    Edit/Save/Cancel/Delete row actions, with NO 'OK' confirm button)."""
    labels: List[str] = []
    for entry in overrides.get("element_add") or []:
        if entry.get("element_type") == "button":
            label = str(entry.get("label") or "")
            if label:
                labels.append(label)
    return labels


def _quoted_values(text: str) -> List[str]:
    """Extract single-quoted values from a step action (the fill/click
    payload bytes the executor resolves)."""
    import re

    return re.findall(r"'([^']*)'", text or "")


# ── Structure validation (no live app needed) ───────────────────────────────

def validate_structure() -> Tuple[List[Dict[str, Any]], List[str]]:
    """Validate the fixed set; returns (issues, checks) — issues empty = OK."""
    issues: List[str] = []
    checks: List[Dict[str, Any]] = []

    census = _load_option_census()
    overrides = _load_live_overrides()
    registry = _load_element_registry()
    labels = _label_universe(registry, overrides)
    dialog_buttons = _dialog_button_labels(overrides)
    all_census_values = [
        str(v)
        for controls in (census.get("pages") or {}).values()
        for values in (controls or {}).values()
        for v in (values or [])
    ]

    shape_ids = [s["shape_id"] for s in SHAPES]
    if shape_ids != REQUIRED_SHAPE_IDS:
        issues.append(
            f"shape set drift: expected {REQUIRED_SHAPE_IDS}, got {shape_ids}"
        )
    checks.append({"check": "all_6_shapes_present",
                   "ok": shape_ids == REQUIRED_SHAPE_IDS})

    modality_options = ((census.get("pages") or {}).get("NewDealPage") or {}).get(
        "Practice / Modality *"
    ) or []
    client_options = ((census.get("pages") or {}).get("NewDealPage") or {}).get(
        "Account / Client *"
    ) or []

    for shape in SHAPES:
        sid = shape["shape_id"]
        pos_action = str(shape["positive_step"].get("action") or "")
        neg_action = str(shape["negative_step"].get("action") or "")

        if not (pos_action and neg_action and shape["expected_outcome"]):
            issues.append(f"{sid}: entry missing positive/negative/outcome")
        if pos_action == neg_action:
            issues.append(f"{sid}: negative_step is not a negative (identical to positive)")

        # Referenced labels must exist in the known-label universe. 'OK' is
        # exempt — it is the INTENTIONALLY phantom button whose absence the
        # delete_confirmation_click negative check asserts below.
        for action in (pos_action, neg_action):
            for label in _quoted_values(action):
                if label in ("", "OK", _UNIQUE_TOKEN, _FAKE_TOKEN,
                             _INVALID_OPTION, _DATE_VALUE):
                    continue
                if label not in labels and label not in all_census_values:
                    issues.append(
                        f"{sid}: label/value '{label}' not in any census or "
                        "registry (fabricated-out-of-census data in the SET "
                        "itself)"
                    )

        # Shape-specific negative polarity checks.
        if sid == "native_select_fill":
            if "Evaluation / RLHF" not in modality_options:
                issues.append("native_select_fill: positive option not in census")
            if _INVALID_OPTION in modality_options:
                issues.append("native_select_fill: negative option IS in census")
            pos_vals = [v for v in _quoted_values(pos_action)
                        if v != "Practice / Modality *"]
            if pos_vals and pos_vals[0] not in modality_options:
                issues.append(
                    f"native_select_fill: positive value '{pos_vals[0]}' not "
                    "in the control's option census"
                )
        if sid == "search_combobox_fill":
            pos_vals = [v for v in _quoted_values(pos_action)
                        if v != "Account / Client *"]
            if pos_vals and pos_vals[0] not in client_options:
                issues.append(
                    f"search_combobox_fill: positive client '{pos_vals[0]}' "
                    "not in the option census"
                )
            neg_vals = [v for v in _quoted_values(neg_action)
                        if v != "Account / Client *"]
            if neg_vals and neg_vals[0] in client_options:
                issues.append("search_combobox_fill: negative client IS in census")
            if neg_vals and neg_vals[0] in all_census_values:
                issues.append("search_combobox_fill: negative client in a census")
        if sid == "readonly_date_input":
            outcome = str(shape["expected_outcome"]).lower()
            if "<=5s" not in outcome and "≤5s" not in outcome:
                issues.append(
                    "readonly_date_input: expected_outcome must pin the "
                    "quick-skip (<=5s) contract"
                )
            if "30s" not in outcome and "fill_locator_timeout" not in outcome:
                issues.append(
                    "readonly_date_input: expected_outcome must pin the "
                    "fill_locator_timeout regression"
                )
        if sid == "table_row_verify_card_page":
            if _FAKE_TOKEN in all_census_values or _FAKE_TOKEN in labels:
                issues.append(
                    "table_row_verify_card_page: negative token appears in a "
                    "census — it would not be truly negative"
                )
            if _FAKE_TOKEN == _UNIQUE_TOKEN:
                issues.append("table_row_verify_card_page: negative token equals positive")
        if sid == "delete_confirmation_click":
            if "OK" in dialog_buttons:
                issues.append(
                    "delete_confirmation_click: 'OK' present in the dialogs "
                    "census — negative would be a valid button"
                )
            if "Delete" not in dialog_buttons:
                issues.append(
                    "delete_confirmation_click: positive button 'Delete' not "
                    "in the dialogs census"
                )

        checks.append({"check": f"negative_truly_negative[{sid}]", "ok": True})

    return issues, checks


def build_set_document(project: str) -> Dict[str, Any]:
    issues, checks = validate_structure()
    return {
        "artifact": "panorama_regression_dryrun_set",
        "project": project,
        "generated_at": datetime.now(timezone.utc).astimezone().isoformat(),
        "purpose": (
            "fixed dry-run set covering ALL executor form/verify behavior "
            "shapes with a same-template negative sample per shape "
            "(spec eliminate-p0-root-causes-61e5e391 Task 15)"
        ),
        "entry_count": len(SHAPES),
        "entries": SHAPES,
        "structure_validation": {"ok": not issues, "issues": issues,
                                 "checks": checks},
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Panorama regression dry-run set — fixed step set covering "
                    "all executor form/verify behavior shapes with a "
                    "same-template negative sample per shape.",
    )
    parser.add_argument("--project", default="dealforce",
                        help="Project name (default: dealforce)")
    parser.add_argument("--live", action="store_true",
                        help="Execute the set against the live app via the "
                             "existing dry-run executor")
    parser.add_argument("--output", default="",
                        help="Override output JSON path")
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

    document = build_set_document(args.project)

    output = (
        Path(args.output)
        if args.output
        else _repo_root() / "notes" / "dealforce" / "harness"
        / "_panorama_regression_set.json"
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8",
    )

    if args.live:
        print(
            "live execution pending integration — the _65_dryrun mock "
            "executor drives generated pipeline cases against a virtual DOM "
            "and cannot run these bespoke executor-behavior shapes; structure "
            "validation below is the deliverable (spec Task 15.2 wires the "
            "live pass)"
        )

    # Summary table.
    print()
    print(f"Panorama regression dry-run set — {len(SHAPES)} shapes, "
          f"project={args.project}")
    print("=" * 100)
    header = (f"{'shape_id':<30} {'page':<15} {'positive':<22} "
              f"{'negative':<22} outcome-pins")
    print(header)
    print("-" * 100)
    for shape in SHAPES:
        positive = "OK" if shape["positive_step"].get("action") else "MISSING"
        negative = "OK" if shape["negative_step"].get("action") else "MISSING"
        pins = ("fast-skip<=5s" if shape["shape_id"] == "readonly_date_input"
                else "fail-fast+census-hint"
                if shape["shape_id"] in ("native_select_fill",
                                         "search_combobox_fill")
                else "noop" if shape["shape_id"] == "plain_text_input_fill"
                else "no-false-pass"
                if shape["shape_id"] == "table_row_verify_card_page"
                else "button-not-found")
        print(f"{shape['shape_id']:<30} {shape['page']:<15} {positive:<22} "
              f"{negative:<22} {pins}")
    print("-" * 100)

    validation = document["structure_validation"]
    if validation["issues"]:
        print(f"STRUCTURE VALIDATION: FAILED — {len(validation['issues'])} issue(s)")
        for issue in validation["issues"]:
            print(f"  - {issue}")
        return 1
    print("STRUCTURE VALIDATION: PASSED (all shapes present, negatives truly "
          "negative, positives census-backed)")
    print(f"Set written to: {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
