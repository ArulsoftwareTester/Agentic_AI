"""Whole-Case Static Validator — catches execution failures at harness time.

Core insight: Harness's "all-steps visibility" is an advantage the execution
layer lacks — static precheck is a high-leverage investment.

4 checks (Categories A-D, statically checkable, ~70% of V9 failures):
  A. Helper Cascading — step scripts reference helpers not in manifest
  B. Label/DNA Consistency — IntentHint label doesn't match DNA registry
  C. Cross-Step Reachability — fill/verify without prior form-open click
  D. Field Serialization — POCO fields missing from GetIntentHintJson

Threshold gate (PER-CASE) — any of these 3 conditions fails the case:
  - any Category A error (helper missing is ALWAYS severity=FAIL)
  - case-content warning count > WARNING_THRESHOLD (10)
  - Category C warning count (fill steps only) > CATEGORY_C_THRESHOLD (3)
  - otherwise -> import with validation_warnings flag

P-Fix-FrameworkDefectGrading (2026-09-21, spec
repair-cases-only-pipeline-drop-gates Task 2.1): Category D warnings are the
harness's OWN schema/serialization defects (a framework gap, not a case
content defect) — they are graded OUT of both thresholds and NEVER fail a
case. The check stays as a defensive fallback: a regression resurfaces as a
warning in the report but never blocks the verdict.

Cases-only advisory mode (``validate_case(..., cases_only=True)``, Task 2.2,
stage contract "A" — flag, don't block): an over-threshold case gets
``verdict="flagged"`` + ``should_fail=False`` (imported, flagged for the
repair queue) instead of a blocking verdict. Source-driven runs
(``cases_only=False``, the default) keep the blocking semantics unchanged.

This validator runs AFTER all case steps are standardized and BEFORE case
import to DB. It leverages the EXISTING helper_manifest.json data (which
already maintains ``defined_in``/``used_by`` relationships via
``helper_manifest.py`` + transitive dependency closure from
``template_base.py`` L828-837) — it does NOT re-implement the walker.
"""
from __future__ import annotations

import ast
import json
import logging
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

try:
    import yaml  # type: ignore
except ImportError:
    yaml = None  # type: ignore

logger = logging.getLogger(__name__)


# ── Severity constants ─────────────────────────────────────────────────────

SEVERITY_WARNING = "WARNING"
SEVERITY_FAIL = "FAIL"

# Per-case threshold: cases with more than this many case-content warnings
# (Category D framework-defect warnings excluded — see
# FRAMEWORK_DEFECT_CATEGORIES below) are NOT imported.
WARNING_THRESHOLD = 10

# P-Fix-CatCGate + P-Fix-CatCFillOnly (2026-09-02): dedicated gate for
# Category C (cross-step reachability: fill without prior form-open click)
# warnings on FILL steps. These are real execution preconditions (17 'Save
# not found' batch failures all had Cat C warnings) but were diluted in the
# general warning count. Only FILL steps count toward this gate — verify
# steps often legitimately check always-visible content without any form
# open (2026-09-02 rerun: 58/61 Cat C rejections were verify-triggered).
# Cases with more than this many fill-step Cat C warnings are NOT imported,
# independent of the total warning count.
CATEGORY_C_THRESHOLD = 3

# P-Fix-FrameworkDefectGrading (2026-09-21, spec
# repair-cases-only-pipeline-drop-gates Task 2.1): warnings caused by the
# harness's OWN defects. Check D detects the C# IntentHint POCO/
# serialization gap — a framework schema-config defect, NOT a case-content
# defect (the case's IntentHint data was always complete; Evidence #3:
# 1118 D warnings rejected 46 valid cases in the flow_tms run). After the
# Task 1 POCO/parser/serializer sync D warnings are 0 by construction; the
# check remains as a defensive fallback (a regression resurfaces as a
# warning in the report) but NEVER counts toward case fail: categories in
# this set are excluded from both WARNING_THRESHOLD and
# CATEGORY_C_THRESHOLD verdict computation. Both thresholds judge only
# case-content warnings (Categories A/B/C).
FRAMEWORK_DEFECT_CATEGORIES: frozenset = frozenset({"D"})


# ── Check D: hardcoded field lists ─────────────────────────────────────────
# POCO fields from the C# IntentHint class (PascalCase property names).
# Serialized fields from GetIntentHintJson() (snake_case JSON keys).
# These are hardcoded because we cannot parse C# at runtime. If a new POCO
# field is added without a matching serialized field, Check D catches the gap.

_POCO_FIELDS: Tuple[str, ...] = (
    "Context", "Action", "TargetType", "Label", "Value", "Count", "Column",
    "Row", "RowSpec", "ColumnSpec", "InheritsLabelFrom", "WaitNavigation",
    "Expected", "RefStep", "ContainerAnchor", "RecordedLocator", "Assertion",
    "DnaId", "DnaSuggestedId", "DnaParams", "ResolvedMenuPath", "ResolvedUrl",
    # P-Fix-IntentHintSchemaSync (2026-09-21): standardizer-written fields
    # declared in MCP intent_hint.schema.json (target.semantic_locator).
    # Evidence #1: without parser+serializer sync in C#, 1301 D warnings
    # (text 462 / title 427 / menu_path 412) mis-flagged valid cases.
    "Text", "Title", "MenuPath",
)

_SERIALIZED_FIELDS: Tuple[str, ...] = (
    "context", "action", "target_type", "label", "value", "count", "column",
    "row", "row_spec", "column_spec", "inherits_label_from",
    "wait_navigation", "expected", "ref_step", "assertion", "dna_id",
    "dna_suggested_id", "dna_params", "resolved_menu_path", "resolved_url",
    "container_anchor", "recorded_locator",
    # P-Fix-IntentHintSchemaSync (2026-09-21): mirrors the C# POCO additions.
    # menu_path (standardizer's raw value) intentionally coexists with
    # resolved_menu_path (resolver-injected canonical value).
    "text", "title", "menu_path",
)


# ── Check C: form-open label patterns ──────────────────────────────────────
# Click steps whose label matches one of these (case-insensitive) are
# considered "form-open" actions — they open a modal/form/dialog that
# subsequent fill/verify steps depend on.

_FORM_OPEN_LABELS: Tuple[str, ...] = (
    "New", "Add", "Create", "Edit", "新建", "新增",
)


# ── Data Models ────────────────────────────────────────────────────────────

@dataclass
class ValidationWarning:
    """A single validation warning/error record.

    Attributes:
        category: Check category — "A" (Helper Cascading),
            "B" (Label/DNA Consistency), "C" (Cross-Step Reachability),
            or "D" (Field Serialization).
        step_no: Step number the warning applies to (0 for case-level checks).
        severity: ``WARNING`` (non-blocking) or ``FAIL`` (hard stop).
        message: Human-readable description of the issue.
        fix_suggestion: Actionable hint for resolving the issue.
    """
    category: str
    step_no: int
    severity: str
    message: str
    fix_suggestion: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


# ── IntentHint field extraction helpers ────────────────────────────────────
# IntentHint dicts may be FLAT (C# GetIntentHintJson style: label/action/
# dna_id at root level) or NESTED (Python Pydantic style: inside
# target.semantic_locator). These helpers handle both shapes.

def _extract_label(intent_hint: Dict[str, Any]) -> str:
    """Extract the element label from an intent_hint dict.

    Handles both flat (``label``) and nested
    (``target.label`` / ``target.semantic_locator.label``) shapes.
    Returns ``""`` when no label is present.
    """
    if not isinstance(intent_hint, dict):
        return ""
    flat_label = intent_hint.get("label")
    if isinstance(flat_label, str) and flat_label:
        return flat_label.strip()
    target = intent_hint.get("target")
    if isinstance(target, dict):
        nested_label = target.get("label")
        if isinstance(nested_label, str) and nested_label:
            return nested_label.strip()
        sem = target.get("semantic_locator")
        if isinstance(sem, dict):
            sem_label = sem.get("label")
            if isinstance(sem_label, str) and sem_label:
                return sem_label.strip()
    return ""


def _extract_action(intent_hint: Dict[str, Any]) -> str:
    """Extract the action verb from an intent_hint dict.

    The ``action`` field is always at the root level in both flat and
    nested IntentHint shapes. Returns ``""`` when no action is present.
    """
    if not isinstance(intent_hint, dict):
        return ""
    action = intent_hint.get("action")
    if isinstance(action, str) and action:
        return action.strip().lower()
    return ""


def _extract_dna_id(intent_hint: Dict[str, Any]) -> str:
    """Extract the dna_id from an intent_hint dict.

    Handles both flat (``dna_id``) and nested
    (``target.dna_id`` / ``target.semantic_locator.dna_id``) shapes.
    Returns ``""`` when no dna_id is present.
    """
    if not isinstance(intent_hint, dict):
        return ""
    flat_id = intent_hint.get("dna_id")
    if isinstance(flat_id, str) and flat_id:
        return flat_id.strip()
    target = intent_hint.get("target")
    if isinstance(target, dict):
        nested_id = target.get("dna_id")
        if isinstance(nested_id, str) and nested_id:
            return nested_id.strip()
        sem = target.get("semantic_locator")
        if isinstance(sem, dict):
            sem_id = sem.get("dna_id")
            if isinstance(sem_id, str) and sem_id:
                return sem_id.strip()
    return ""


def _pascal_to_snake(name: str) -> str:
    """Convert a PascalCase name to snake_case.

    Examples:
        ``Context`` -> ``context``
        ``TargetType`` -> ``target_type``
        ``DnaId`` -> ``dna_id``
        ``ResolvedMenuPath`` -> ``resolved_menu_path``
    """
    # Insert underscore before each uppercase letter (except the first),
    # then lowercase the whole string.
    s1 = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s1).lower()


# ── Check A: Helper Cascading ──────────────────────────────────────────────

def _load_helper_names(manifest_path: str) -> Set[str]:
    """Load registered helper names from helper_manifest.json.

    The manifest's ``helpers`` array contains one entry per helper, each
    with a ``name`` field. The ``defined_in``/``used_by`` keys provide
    relationship metadata (which template files define/use the helper) —
    the registered name is the ``name`` field itself.

    Args:
        manifest_path: Path to helper_manifest.json.

    Returns:
        Set of registered helper names. Empty set if the file is missing
        or malformed.
    """
    path = Path(manifest_path)
    if not path.exists():
        logger.warning("helper_manifest.json not found at %s", manifest_path)
        return set()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.error("Failed to parse helper_manifest.json: %s", exc)
        return set()
    helpers = data.get("helpers", []) if isinstance(data, dict) else []
    names: Set[str] = set()
    for helper in helpers:
        if isinstance(helper, dict):
            name = helper.get("name", "")
            if name:
                names.add(str(name))
    return names


def _extract_called_helpers(script: str) -> Set[str]:
    """Extract all helper function call sites from a Python script.

    Uses ``ast`` to parse the script and finds all ``ast.Call`` nodes where
    ``func`` is an ``ast.Name`` (i.e., a bare function call like
    ``_my_helper(args)`` — NOT ``obj._my_helper(args)``).

    Helper convention: function names starting with ``_`` are helpers.
    Builtins and standard library calls (which don't start with ``_``) are
    excluded by the underscore prefix filter.

    Args:
        script: Python source code string.

    Returns:
        Set of called function names that start with ``_``. Empty set if
        the script has a syntax error (logged at DEBUG level).
    """
    if not script or not script.strip():
        return set()
    try:
        tree = ast.parse(script)
    except SyntaxError as exc:
        logger.debug("Script has syntax error, skipping helper scan: %s", exc)
        return set()
    called: Set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            name = node.func.id
            if name.startswith("_"):
                called.add(name)
    return called


def _check_a_helper_cascading(
    case_steps: List[Dict[str, Any]],
    helper_manifest_path: str,
) -> List[ValidationWarning]:
    """Check A — Helper Cascading.

    Diffs all ``helper_name(`` call sites from generated step scripts
    against the manifest's registered helper names. Any called helper NOT
    in the manifest means the step script references a helper that won't be
    available at execution time — this is a hard stop (severity=FAIL).

    Args:
        case_steps: List of case step dicts, each with a ``script`` key.
        helper_manifest_path: Path to helper_manifest.json.

    Returns:
        List of ValidationWarning records (all severity=FAIL).
    """
    registered = _load_helper_names(helper_manifest_path)
    if not registered:
        # Manifest missing/unreadable — can't check, skip silently.
        # (Not an error: the validator should still run checks B/C/D.)
        return []

    warnings: List[ValidationWarning] = []
    for step in case_steps:
        if not isinstance(step, dict):
            continue
        step_no = step.get("step_no", 0)
        script = step.get("script", "")
        if not isinstance(script, str):
            continue
        called = _extract_called_helpers(script)
        missing = called - registered
        for helper_name in sorted(missing):
            warnings.append(ValidationWarning(
                category="A",
                step_no=step_no,
                severity=SEVERITY_FAIL,
                message=(
                    f"Step script references helper '{helper_name}' "
                    f"which is not registered in helper_manifest.json"
                ),
                fix_suggestion=(
                    f"Add '{helper_name}' to the helper manifest, or "
                    f"remove the call from the step script"
                ),
            ))
    return warnings


# ── Check B: Label/DNA Consistency ────────────────────────────────────────

def _load_dna_registry(
    yaml_paths: List[str],
) -> Dict[str, Dict[str, Any]]:
    """Load and merge element DNA registry from YAML files.

    Multiple YAML files are merged: later files override earlier ones at
    the element level (shallow merge). This mirrors the global.yaml (base)
    + {project}.yaml (override) pattern used by
    ``element_dna_registry.py``.

    Args:
        yaml_paths: List of paths to YAML files (e.g., global.yaml,
            testing_coworker.yaml).

    Returns:
        Dict mapping ``dna_id`` -> DNA record dict. Empty dict if YAML
        is not installed or all files are missing/malformed.
    """
    if yaml is None:
        logger.debug("PyYAML not installed; skipping DNA registry load")
        return {}
    registry: Dict[str, Dict[str, Any]] = {}
    for path_str in yaml_paths:
        path = Path(path_str)
        if not path.exists():
            logger.debug("DNA YAML not found: %s", path_str)
            continue
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as exc:
            logger.warning("Failed to parse DNA YAML %s: %s", path_str, exc)
            continue
        if not isinstance(data, dict):
            continue
        for element in data.get("elements", []) or []:
            if isinstance(element, dict):
                eid = element.get("id", "")
                if eid:
                    base = dict(registry.get(str(eid), {}))
                    base.update(element)
                    registry[str(eid)] = base
    return registry


def _collect_dna_labels(record: Dict[str, Any]) -> Tuple[List[str], str]:
    """Collect candidate labels and target_text_pattern from a DNA record.

    A DNA record may have multiple ``localization_strategies``, each with
    a ``params`` dict that may contain ``candidate_labels`` (list of strings)
    and/or ``target_text_pattern`` (single string).

    Args:
        record: A single DNA element record dict.

    Returns:
        ``(candidate_labels, target_text_pattern)`` tuple.
        ``candidate_labels`` is a list of strings (may be empty).
        ``target_text_pattern`` is a string (may be empty).
    """
    candidate_labels: List[str] = []
    target_text_pattern = ""
    strategies = record.get("localization_strategies", []) or []
    if not isinstance(strategies, list):
        return candidate_labels, target_text_pattern
    for strategy in strategies:
        if not isinstance(strategy, dict):
            continue
        params = strategy.get("params", {}) or {}
        if not isinstance(params, dict):
            continue
        cl = params.get("candidate_labels")
        if isinstance(cl, list):
            for label in cl:
                if isinstance(label, str) and label:
                    candidate_labels.append(label)
        ttp = params.get("target_text_pattern")
        if isinstance(ttp, str) and ttp:
            target_text_pattern = ttp
    return candidate_labels, target_text_pattern


def _label_matches(label: str, candidate_labels: List[str],
                   target_text_pattern: str) -> bool:
    """Check if an IntentHint label matches DNA registry labels.

    Matching is case-insensitive. The label matches if:
      - It equals any entry in ``candidate_labels`` (case-insensitive), OR
      - It equals ``target_text_pattern`` (case-insensitive exact match).

    ``target_text_pattern`` values containing ``{`` (template placeholders)
    are compared as exact strings — they won't match typical IntentHint
    labels, which is expected (candidate_labels is the primary matcher).

    Args:
        label: The IntentHint label to check.
        candidate_labels: List of acceptable labels from the DNA record.
        target_text_pattern: A target text pattern from the DNA record.

    Returns:
        ``True`` if the label matches any candidate or the pattern.
    """
    if not label:
        return False
    label_lower = label.strip().lower()
    for candidate in candidate_labels:
        if candidate.strip().lower() == label_lower:
            return True
    if target_text_pattern:
        if target_text_pattern.strip().lower() == label_lower:
            return True
    return False


def _check_b_label_dna_consistency(
    case_steps: List[Dict[str, Any]],
    element_dna_registry_paths: List[str],
) -> List[ValidationWarning]:
    """Check B — Label/DNA Consistency.

    For each step's IntentHint with a ``dna_id`` field:
      1. Look up ``dna_id`` in the element DNA registry.
      2. If not found -> warning "dna_id not in registry".
      3. If found, check if the IntentHint ``label`` matches any of the
         DNA record's ``candidate_labels`` or ``target_text_pattern``.
      4. If no match -> warning "label drift".

    Args:
        case_steps: List of case step dicts, each with an
            ``intent_hint`` key.
        element_dna_registry_paths: List of paths to YAML files.

    Returns:
        List of ValidationWarning records (all severity=WARNING).
    """
    registry = _load_dna_registry(element_dna_registry_paths)
    if not registry:
        # Registry unavailable — can't check, skip silently.
        return []

    warnings: List[ValidationWarning] = []
    for step in case_steps:
        if not isinstance(step, dict):
            continue
        step_no = step.get("step_no", 0)
        intent_hint = step.get("intent_hint")
        if not isinstance(intent_hint, dict):
            continue
        dna_id = _extract_dna_id(intent_hint)
        if not dna_id:
            continue
        record = registry.get(dna_id)
        if record is None:
            warnings.append(ValidationWarning(
                category="B",
                step_no=step_no,
                severity=SEVERITY_WARNING,
                message=(
                    f"dna_id '{dna_id}' not found in element DNA registry"
                ),
                fix_suggestion=(
                    f"Add dna_id '{dna_id}' to element_dna_registry YAML, "
                    f"or remove the dna_id from this step's IntentHint"
                ),
            ))
            continue
        # Record found — check label consistency.
        label = _extract_label(intent_hint)
        if not label:
            # No label to check — skip (not an error, some DNA elements
            # don't need a label, e.g. icon-based locators).
            continue
        candidate_labels, target_text_pattern = _collect_dna_labels(record)
        if not candidate_labels and not target_text_pattern:
            # DNA record has no label expectations — nothing to drift from.
            continue
        if not _label_matches(label, candidate_labels, target_text_pattern):
            expected = candidate_labels[:]
            if target_text_pattern:
                expected.append(target_text_pattern)
            warnings.append(ValidationWarning(
                category="B",
                step_no=step_no,
                severity=SEVERITY_WARNING,
                message=(
                    f"Label drift: IntentHint label '{label}' does not "
                    f"match DNA registry candidates for dna_id "
                    f"'{dna_id}' (expected one of: {expected})"
                ),
                fix_suggestion=(
                    f"Update the IntentHint label to match one of the "
                    f"DNA candidate labels, or add '{label}' to the "
                    f"DNA record's candidate_labels"
                ),
            ))
    return warnings


# ── Check C: Cross-Step Reachability ───────────────────────────────────────

def _is_form_open_action(intent_hint: Dict[str, Any]) -> bool:
    """Check if an IntentHint represents a form-open action.

    A form-open action is a ``click`` step whose label matches one of the
    form-open label patterns ("New", "Add", "Create", "Edit", "新建",
    "新增") case-insensitively.

    P-Fix-CQFormOpen (2026-08-23): CQ-generated cases store the full
    intent text (e.g. "Click 'Create' button (open create form)") in the
    ``intent`` field rather than a separate ``label`` field. When label
    is empty, fall back to checking the ``intent`` text for form-open
    keywords enclosed in single quotes (e.g. 'Create', 'New').

    Args:
        intent_hint: The IntentHint dict to check.

    Returns:
        ``True`` if this is a form-open action.
    """
    action = _extract_action(intent_hint)
    if action != "click":
        return False
    label = _extract_label(intent_hint)
    if label:
        label_lower = label.strip().lower()
        # P-Fix-FormOpenFirstWord (2026-09-04): exact match missed menu
        # clicks like "New Deal" / "Add Option" — buttons and menu items
        # whose FIRST WORD is a form-open verb also open the form (dealforce
        # evidence: P10 cases navigate via menu click "New Deal" straight
        # into the intake form, yet every fill step warned "no prior
        # form-open click" and 18 valid cases were dropped at the Cat C
        # gate). First-word equality (not substring — "Additional Info"
        # must NOT match "add") keeps the heuristic precise.
        words = label_lower.split()
        first_word = words[0] if words else ""
        for form_label in _FORM_OPEN_LABELS:
            form_label_lower = form_label.lower()
            if label_lower == form_label_lower or (
                first_word and first_word == form_label_lower
            ):
                return True
            # CJK labels ("新建用户") have no space-separated words —
            # prefix match carries the same first-word semantics.
            if not form_label.isascii() and label_lower.startswith(form_label_lower):
                return True
    # Fallback: check intent text for form-open keywords in quotes.
    # CQ cases use "Click 'Create' button (open create form)" format.
    intent_text = intent_hint.get("intent", "")
    if isinstance(intent_text, str) and intent_text:
        for form_label in _FORM_OPEN_LABELS:
            quoted = f"'{form_label}'"
            if quoted.lower() in intent_text.lower():
                return True
    return False


def _check_c_cross_step_reachability(
    case_steps: List[Dict[str, Any]],
) -> List[ValidationWarning]:
    """Check C — Cross-Step Reachability.

    For each ``fill`` or ``verify`` step, checks if any PRIOR step is a
    form-open action (click on "New"/"Add"/"Create"/"Edit"/"新建"/"新增").
    If no form-open step precedes the fill/verify, it may target a form
    that was never opened — a common cause of element-not-found failures.

    This is a HEURISTIC check — not all fill steps need a form open (e.g.,
    a search bar fill). The warning is non-blocking.

    Args:
        case_steps: List of case step dicts (ordered by step_no), each
            with an ``intent_hint`` key.

    Returns:
        List of ValidationWarning records (all severity=WARNING).
    """
    # Sort steps by step_no to ensure correct ordering.
    sorted_steps = sorted(
        (s for s in case_steps if isinstance(s, dict)),
        key=lambda s: s.get("step_no", 0),
    )

    has_form_open = False
    warnings: List[ValidationWarning] = []

    for step in sorted_steps:
        step_no = step.get("step_no", 0)
        intent_hint = step.get("intent_hint")
        if not isinstance(intent_hint, dict):
            continue

        # Track form-open actions as we encounter them.
        if _is_form_open_action(intent_hint):
            has_form_open = True
            continue

        action = _extract_action(intent_hint)
        if action in ("fill", "verify"):
            if not has_form_open:
                # P-Fix-InlineFormStamp (2026-09-12): the P10/P59 templates
                # stamp fill steps with form_inline=True when the form is
                # INLINE by construction (opener == submit — fields always
                # visible on the bare page, e.g. NewDealPage). Skip the
                # warning — the multi-required prefill (9+ fills) otherwise
                # breaches CATEGORY_C_THRESHOLD(3) and rejects a valid case.
                if action == "fill" and step.get("form_inline"):
                    continue
                warnings.append(ValidationWarning(
                    category="C",
                    step_no=step_no,
                    severity=SEVERITY_WARNING,
                    message=(
                        f"{action} step has no prior form-open click "
                        f"(e.g., 'New'/'Add'/'Create'/'Edit') — target "
                        f"form may not be open"
                    ),
                    fix_suggestion=(
                        "Add a click step to open the form/modal before "
                        "this fill/verify step, or verify this fill "
                        "targets a always-visible element (e.g., search bar)"
                    ),
                ))
    return warnings


# ── Check D: Field Serialization ───────────────────────────────────────────

def _check_d_field_serialization(
    case_steps: List[Dict[str, Any]],
) -> List[ValidationWarning]:
    """Check D — Field Serialization.

    Diffs the IntentHint POCO field list (converted to snake_case) against
    the GetIntentHintJson serialized field list. Any POCO field NOT in
    the serialized list would be silently dropped during DB serialization —
    the execution layer would never see it.

    This is a case-level check (step_no=0) using hardcoded field lists
    (we cannot parse C# at runtime). If a new POCO property is added
    without a matching serialized field, this check catches the gap.

    Additionally checks each step's intent_hint for any field present but
    not in the serialized list (catches dynamically-added fields).

    Args:
        case_steps: List of case step dicts, each with an
            ``intent_hint`` key.

    Returns:
        List of ValidationWarning records (all severity=WARNING).
    """
    warnings: List[ValidationWarning] = []
    serialized_set = set(_SERIALIZED_FIELDS)

    # 1. Static diff: POCO fields (snake_case) NOT in serialized fields.
    for poco_field in _POCO_FIELDS:
        snake = _pascal_to_snake(poco_field)
        if snake not in serialized_set:
            warnings.append(ValidationWarning(
                category="D",
                step_no=0,
                severity=SEVERITY_WARNING,
                message=(
                    f"POCO field '{poco_field}' (serialized as "
                    f"'{snake}') is not in GetIntentHintJson output — "
                    f"it will be lost during DB serialization"
                ),
                fix_suggestion=(
                    f"Add serialization for '{snake}' in "
                    f"GetIntentHintJson(), or remove the POCO property"
                ),
            ))

    # 2. Dynamic per-step check: intent_hint fields not in serialized list.
    for step in case_steps:
        if not isinstance(step, dict):
            continue
        step_no = step.get("step_no", 0)
        intent_hint = step.get("intent_hint")
        if not isinstance(intent_hint, dict):
            continue
        for field_name in intent_hint:
            if not isinstance(field_name, str):
                continue
            # Skip nested containers (target, assertion, etc.) — their
            # sub-fields are validated by the static POCO diff above.
            if field_name in ("target", "assertion"):
                continue
            # P-Fix-CQMetadata (2026-08-23): CQ-generated cases carry
            # tracing metadata (page/source/cq_id/variant/scenario_id)
            # in intent_hint for coverage tracking. These are NOT POCO
            # fields and are NOT meant for DB serialization — they are
            # pipeline-internal metadata. Skipping them avoids 25 false
            # warnings per CQ case (5 fields × 5 steps) that push CQ
            # error-handling variants over the WARNING_THRESHOLD=10.
            # P-Fix-LLMFallbackMetadata (2026-09-02):
            # llm_fallback_eligible / llm_fallback_reason are routing
            # metadata consumed by C# via TestCaseEntity.IntentHints JSON
            # (per-step) + LlmFallbackEligible column + IntentHintBLL —
            # NOT lost via GetIntentHintJson. Skipping them avoids ~1464
            # false warnings per full run that pushed 48 good cases over
            # the WARNING_THRESHOLD=10.
            # P-Fix-EchoMetadata (2026-09-04): case_id / step_no are the
            # batch-standardizer echo protocol (P1-B) — the LLM is
            # REQUIRED to echo them for key-based response matching. They
            # are pipeline-internal matching metadata, not POCO fields;
            # the step's real identity lives in the TestStep row's
            # CaseId/StepNo columns. batch_standardizer strips them
            # post-match (P-Fix-EchoStrip), this skip is the safety net
            # for hints standardized before that fix or via other paths.
            # Evidence: 2026-09-04 dealforce run — 897+897 false warnings
            # blocked 172/226 cases at the WARNING_THRESHOLD gate.
            if field_name in (
                "page", "source", "cq_id", "variant", "scenario_id",
                "llm_fallback_eligible", "llm_fallback_reason",
                "case_id", "step_no",
            ):
                continue
            if field_name not in serialized_set:
                warnings.append(ValidationWarning(
                    category="D",
                    step_no=step_no,
                    severity=SEVERITY_WARNING,
                    message=(
                        f"IntentHint field '{field_name}' is not in "
                        f"GetIntentHintJson serialized fields — it will "
                        f"be lost during DB serialization"
                    ),
                    fix_suggestion=(
                        f"Add '{field_name}' to GetIntentHintJson output, "
                        f"or remove it from the IntentHint"
                    ),
                ))
    return warnings


# ── Main validation function ───────────────────────────────────────────────

def validate_case(
    case_steps: List[Dict[str, Any]],
    helper_manifest_path: str,
    element_dna_registry_paths: List[str],
    case_id: str = "",
    cases_only: bool = False,
) -> Dict[str, Any]:
    """Validate a single case's steps statically.

    Runs all 4 checks (A-D) and applies the per-case threshold gate.

    Args:
        case_steps: List of dicts, each with ``step_no``, ``intent_hint``,
            and ``script`` keys.
        helper_manifest_path: Path to helper_manifest.json.
        element_dna_registry_paths: List of paths to YAML files (e.g.,
            global.yaml, testing_coworker.yaml).
        case_id: Case identifier for reporting.
        cases_only: Advisory mode for the cases-only pipeline (spec stage
            contract "A" — flag, don't block). When True, an over-threshold
            gate verdict is downgraded to a flag: ``should_fail`` is forced
            False (nothing downstream blocks the import) and the per-case
            report carries ``verdict="flagged"`` for the repair queue.
            Defaults to False — source-driven runs keep the blocking gate.

    Returns:
        Dict with ``case_id``, ``total_warnings`` (raw count of all
        warnings), ``gating_warnings`` (case-content warnings that feed the
        thresholds — Category D framework-defect warnings excluded),
        ``should_fail``, ``verdict`` ("pass" / "flagged" / "fail") and
        ``warnings`` keys. The ``warnings`` list contains one dict per
        validation issue, each with ``category``, ``step_no``,
        ``severity``, ``message``, and ``fix_suggestion`` fields.

    Threshold gate (PER-CASE) — three conditions, ANY of which fails the
    case (``should_fail=True``):
        1. Any Category A error (severity=FAIL) is present.
        2. Case-content warnings (Category D framework-defect warnings
           excluded) > ``WARNING_THRESHOLD`` (10).
        3. Category C (cross-step reachability) warnings >
           ``CATEGORY_C_THRESHOLD`` (3) — dedicated gate (P-Fix-CatCGate
           2026-09-02): Cat C warnings are real execution preconditions
           and were previously diluted in the general warning count.

        ``should_fail=False`` otherwise: the case is imported with the
        ``warnings`` list stored as ``validation_warnings`` metadata.

        In cases-only advisory mode (``cases_only=True``) a met gate
        condition does NOT fail the case: ``should_fail`` stays False and
        ``verdict="flagged"`` marks it for the repair queue (still
        imported). ``verdict`` is ``"fail"`` when the gate fails in
        blocking mode and ``"pass"`` otherwise.
    """
    if not isinstance(case_steps, list):
        case_steps = []

    if not isinstance(element_dna_registry_paths, list):
        element_dna_registry_paths = []

    warnings: List[ValidationWarning] = []
    warnings.extend(_check_a_helper_cascading(case_steps, helper_manifest_path))
    warnings.extend(
        _check_b_label_dna_consistency(case_steps, element_dna_registry_paths)
    )
    warnings.extend(_check_c_cross_step_reachability(case_steps))
    warnings.extend(_check_d_field_serialization(case_steps))

    total_warnings = len(warnings)
    has_category_a_fail = any(
        w.category == "A" and w.severity == SEVERITY_FAIL for w in warnings
    )
    # P-Fix-CatCGate (2026-09-02): Cat C (cross-step reachability) warnings
    # are real execution preconditions, not noise — gate them separately so
    # they are not diluted by the general warning budget.
    # P-Fix-CatCFillOnly (2026-09-02): only count FILL steps toward the
    # dedicated gate. Verify steps often legitimately check always-visible
    # content (list rows, page title) without any form being open — evidence
    # from the 2026-09-02 full rerun: 61 Cat C rejections, 58 triggered by
    # verify steps, only 3 by fill steps. Fill-only counting cuts false
    # rejections from 61 to 8 while keeping the true form-precondition signal.
    category_c_fill_count = sum(
        1
        for w in warnings
        if w.category == "C" and w.message.startswith("fill ")
    )
    # P-Fix-FrameworkDefectGrading (2026-09-21, Task 2.1): grade framework-
    # defect-class warnings (Check D — the harness's own IntentHint
    # schema/serialization gap) OUT of the gate verdict. They never count
    # toward WARNING_THRESHOLD; the Cat C fill-only gate counts Category C
    # messages only, so D cannot reach it either. The D warnings themselves
    # stay in the ``warnings`` report (defensive fallback: a regression
    # resurfaces visibly, but as a warning — never as a case fail).
    gating_warnings = sum(
        1 for w in warnings if w.category not in FRAMEWORK_DEFECT_CATEGORIES
    )
    gate_should_fail = (
        has_category_a_fail
        or gating_warnings > WARNING_THRESHOLD
        or category_c_fill_count > CATEGORY_C_THRESHOLD
    )
    # P-CasesOnlyAdvisoryGate (2026-09-21, Task 2.2): in cases-only mode the
    # whole_case_validation stage contract is "A" (flag, don't block). An
    # over-threshold case is flagged for the repair queue and STILL IMPORTED:
    # ``should_fail`` stays False so every blocking consumer (import
    # gate-propagation stash, DB ShouldFail persist, funnel drop count)
    # passes the case through, and ``verdict="flagged"`` carries the
    # keep-and-mark signal in the per-case report. Source-driven runs
    # (cases_only=False) keep the blocking semantics byte-identical.
    if cases_only and gate_should_fail:
        should_fail = False
        verdict = "flagged"
    else:
        should_fail = gate_should_fail
        verdict = "fail" if gate_should_fail else "pass"

    return {
        "case_id": case_id,
        "total_warnings": total_warnings,
        "gating_warnings": gating_warnings,
        "should_fail": should_fail,
        "verdict": verdict,
        "warnings": [w.to_dict() for w in warnings],
    }


# ── CLI ────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import argparse
    import sys

    # Default paths relative to the CMP repo root.
    _REPO_ROOT = Path(__file__).resolve().parents[4]
    _DEFAULT_MANIFEST = str(_REPO_ROOT / "helper_manifest.json")
    _DNA_DIR = _REPO_ROOT / "scripts" / "semantic_harness" / "_00_config" / "element_dna"
    _DEFAULT_DNA_PATHS = [
        str(_DNA_DIR / "global.yaml"),
        str(_DNA_DIR / "testing_coworker.yaml"),
    ]

    parser = argparse.ArgumentParser(
        description="Whole-Case Static Validator — catches execution "
                    "failures at harness time (Categories A-D).",
    )
    parser.add_argument(
        "--case-file", "-f",
        help="Path to a JSON file containing case_steps (list of step dicts "
             "with 'step_no', 'intent_hint', 'script' keys)",
    )
    parser.add_argument(
        "--helper-manifest", "-m",
        default=_DEFAULT_MANIFEST,
        help=f"Path to helper_manifest.json (default: {_DEFAULT_MANIFEST})",
    )
    parser.add_argument(
        "--dna-registry", "-d",
        nargs="+",
        default=_DEFAULT_DNA_PATHS,
        help="Paths to element DNA registry YAML files",
    )
    parser.add_argument(
        "--case-id", "-c",
        default="cli_test",
        help="Case identifier for reporting (default: cli_test)",
    )
    args = parser.parse_args()

    if not args.case_file:
        parser.print_help()
        sys.exit(1)

    case_file = Path(args.case_file)
    if not case_file.exists():
        print(f"Error: case file not found: {args.case_file}", file=sys.stderr)
        sys.exit(1)

    try:
        case_steps = json.loads(case_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Error: failed to parse case file: {exc}", file=sys.stderr)
        sys.exit(1)

    if not isinstance(case_steps, list):
        print("Error: case file must contain a JSON array of step dicts",
              file=sys.stderr)
        sys.exit(1)

    result = validate_case(
        case_steps=case_steps,
        helper_manifest_path=args.helper_manifest,
        element_dna_registry_paths=args.dna_registry,
        case_id=args.case_id,
    )

    print(json.dumps(result, indent=2, ensure_ascii=False))
    sys.exit(1 if result["should_fail"] else 0)
