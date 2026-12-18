"""Element registry builder — Phase 2A.

Merges Phase 1 probe results into a unified element registry:
  - 1A component extraction (label_registry with element-level fields)
  - 1B validation rules (api_contracts.validation_rules, mapped to FE labels)
  - 1C handler logic (handler_logic.guards → preconditions)

Each element entry contains:
  - element_id: stable hash (page|label|element_type|container)
  - page: which page this element belongs to
  - element_type: form_field | table_column | button | tab | search_input |
                  modal_trigger | dropdown | radio | checkbox
  - label: visible text
  - field_type: text/number/email/password/url/select/date/textarea/switch/file
                (form_field only)
  - field_name: Form.Item `name` attribute (for BE→FE mapping)
  - validators: [{rule, value?, message}] — merged FE Form.Item rules + BE rules
  - error_messages: [str] — concrete error strings (Form.Item `help` prop +
    co-located message.error/warning calls); preferred verify-step expectation
  - container_anchor: parent Modal/Form/Table/Tab container name
  - preconditions: {requires_suite, requires_case, requires_project} (from 1C)
  - source_file: absolute path of source .tsx
  - source_line_range: "307-316" — for traceability

Emits element_registry.json consumed by:
  - Phase 2B (operation_registry_builder) — generate (element, action) pairs
  - Phase 2C (constraint_registry_builder) — attach preconditions
  - Phase 3A (case_generator_v2) — element-level case generation
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from semantic_harness._00_common.label_lint import (
    ScanLintCollector,
    filter_label_registry,
)
from semantic_harness._10_source_probe.validation_extractor import (
    normalize_label_key,
)

logger = logging.getLogger(__name__)

# P2-B scan-time label lint (spec close-quality-loop Task 4): collector from
# the most recent build_element_registry() call, flushed by
# save_element_registry() so scan_lint_rejects.json lands next to
# element_registry.json. A module-level stash is needed because both callers
# (run_pipeline Stage 1d and the CLI main()) invoke build → save as a pair
# without threading extra state through the call chain.
_LAST_LINT_COLLECTOR: Optional[ScanLintCollector] = None


# ── Data Models ─────────────────────────────────────────────────────────────

@dataclass
class ValidatorInfo:
    """Single validation rule attached to an element.

    Merges FE Form.Item rules (from 1A) with BE validation rules (from 1B,
    mapped via field_name match).
    """
    rule: str              # required | unique | format | maxlength | min | pattern | ...
    value: str = ""        # rule-specific value (regex pattern, length limit, ...)
    message: str = ""      # error message
    source: str = ""       # "fe" (Form.Item) | "be" (Controller/BLL)


@dataclass
class ElementEntry:
    """Unified element entry — one per interactable UI element.

    Combines 1A element-level fields + 1B validators + 1C preconditions.
    """
    element_id: str        # stable hash: md5(page|label|element_type|container)[:12]
    page: str              # page name
    element_type: str      # form_field | table_column | button | tab | search_input |
                           # modal_trigger | dropdown | radio | checkbox
    label: str             # visible text
    # Form-field-specific (empty for non-form elements)
    field_type: str = ""   # text/number/email/password/url/select/date/textarea/switch/file
    field_name: str = ""   # Form.Item `name` attribute (BE→FE mapping key)
    # Validation rules (merged FE + BE)
    validators: List[ValidatorInfo] = field(default_factory=list)
    # Task 4.1 (2026-08-27): Concrete error messages (Form.Item `help` prop +
    # co-located message.error/warning calls) propagated from LabelEntry.
    # Preferred over validators.message as the verify-step expectation text.
    error_messages: List[str] = field(default_factory=list)
    # Container context
    container: str = ""              # parent container name
    container_anchor: str = ""       # parent container name (alias, for intent_hint)
    # Preconditions (from 1C handler guards — best-effort, by source file match)
    preconditions: Dict[str, bool] = field(default_factory=dict)
    # Traceability
    source_file: str = ""
    source_line_range: str = ""
    # fe_probe per-element flags (Task 1/5/6). Propagated from LabelEntry so
    # downstream operation_registry_builder / case_generator can use them.
    table_id: str = ""              # from fe_probe per-table grouping (Task 1)
    display_only: bool = False      # from fe_probe display_only detection (Task 6)
    requires_interaction: bool = False  # from fe_probe modal detection (Task 5)
    # Runtime Census Probe state (Stage 1.7 — runtime_dom_inventory.json).
    # All defaults preserve backward compatibility when the runtime probe is
    # skipped (file missing / Playwright unavailable / login failed). When the
    # probe ran, these fields are merged in by _apply_runtime_state().
    runtime_visible: bool = False        # actual visibility at runtime
    runtime_enabled: bool = False        # actual enabled state at runtime
    runtime_in_modal: bool = False       # confirmed modal membership at runtime
    runtime_modal_trigger: str = ""      # label of button that opens the modal
    loading_timeout: bool = False        # page timed out loading — state uncertain
    context_missing: bool = False        # page showed empty/error (missing parent context)
    dna_mismatch: bool = False           # static label/type vs runtime DOM mismatch
    mismatch_detail: str = ""            # human-readable mismatch description
    runtime_columns_missing: bool = False  # runtime <th> missing some registry columns
    missing_columns: List[str] = field(default_factory=list)  # which columns are missing
    # B3-DomLabel (2026-08-25): DOM-source provenance propagated from
    # LabelEntry.dom_source (set by fe_probe at form_field registration).
    # Format: "fe_probe:{file_name}:L{label_start_line}". Empty for non-form
    # elements or when fe_probe did not populate it. Reflowed by Stage 0 into
    # ontology EntityProperty.dom_source via ontology_manager.reflow_dom_labels().
    dom_source: str = ""

    def to_dict(self) -> Dict:
        return {
            "element_id": self.element_id,
            "page": self.page,
            "element_type": self.element_type,
            "label": self.label,
            "field_type": self.field_type,
            "field_name": self.field_name,
            "validators": [asdict(v) for v in self.validators],
            "error_messages": list(self.error_messages),
            "container": self.container,
            "container_anchor": self.container_anchor,
            "preconditions": self.preconditions,
            "source_file": self.source_file,
            "source_line_range": self.source_line_range,
            "table_id": self.table_id,
            "display_only": self.display_only,
            "requires_interaction": self.requires_interaction,
            "runtime_visible": self.runtime_visible,
            "runtime_enabled": self.runtime_enabled,
            "runtime_in_modal": self.runtime_in_modal,
            "runtime_modal_trigger": self.runtime_modal_trigger,
            "loading_timeout": self.loading_timeout,
            "context_missing": self.context_missing,
            "dna_mismatch": self.dna_mismatch,
            "mismatch_detail": self.mismatch_detail,
            "runtime_columns_missing": self.runtime_columns_missing,
            "missing_columns": list(self.missing_columns),
            "dom_source": self.dom_source,
        }


# ── Element ID Generation ──────────────────────────────────────────────────

def _make_element_id(page: str, label: str, element_type: str, container: str) -> str:
    """Generate stable element ID.

    Format: md5(page|label|element_type|container)[:12]
    Stable across runs (deterministic) — same element always gets same ID.
    """
    key = f"{page}|{label}|{element_type}|{container}"
    return hashlib.md5(key.encode("utf-8")).hexdigest()[:12]


# ── Validator Merging ──────────────────────────────────────────────────────

def _merge_validators(
    fe_validators: List[Dict],
    be_rules_for_field: List[Dict],
) -> List[ValidatorInfo]:
    """Merge FE Form.Item rules with BE validation rules.

    Deduplication: if FE rule and BE rule have same (rule, value), keep FE
    (FE is more specific — has the actual UI message).

    Args:
        fe_validators: from LabelEntry.validators (1A)
        be_rules_for_field: from ApiContract.validation_rules filtered to this
                           field (1B, where fe_label matches)

    Returns:
        List of ValidatorInfo (FE rules first, then BE-only rules).
    """
    result: List[ValidatorInfo] = []
    seen: set = set()

    # FE rules first
    for v in fe_validators:
        rule = v.get("rule", "")
        value = v.get("value", "") or ""
        message = v.get("message", "") or ""
        if not rule:
            continue
        key = (rule, value)
        if key in seen:
            continue
        seen.add(key)
        result.append(ValidatorInfo(
            rule=rule, value=value, message=message, source="fe",
        ))

    # BE rules (only add if not already in FE)
    for r in be_rules_for_field:
        rule = r.get("rule", "")
        value = r.get("value", "") or ""
        message = r.get("message", "") or ""
        if not rule:
            continue
        key = (rule, value)
        if key in seen:
            continue
        seen.add(key)
        result.append(ValidatorInfo(
            rule=rule, value=value, message=message, source="be",
        ))

    return result


def _index_be_rules_by_fe_label(
    api_contracts: List[Dict],
) -> Dict[str, List[Dict]]:
    """Index BE validation rules by fe_label for fast lookup.

    Args:
        api_contracts: from ProbeResults.api_contracts (as dict)

    Returns:
        Dict mapping fe_label → list of validation rule dicts.
        Only includes rules where fe_label is non-empty (matched).
    """
    index: Dict[str, List[Dict]] = {}
    for contract in api_contracts:
        for rule in contract.get("validation_rules", []):
            fe_label = rule.get("fe_label", "")
            if not fe_label:
                continue
            if fe_label not in index:
                index[fe_label] = []
            index[fe_label].append(rule)
    return index


# ── Source-Code Validator Merging (P-ValidatorsFromSource, 2026-09-05) ─────

def _alnum_key(s: str) -> str:
    """Alphanumeric normalization for containment-fallback label joining."""
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def _index_source_rules(
    rules: List[Dict[str, Any]],
) -> Tuple[Dict[str, List[Dict[str, Any]]], Dict[str, List[Dict[str, Any]]]]:
    """Index source-code validation rules for O(1) lookup.

    LABEL-keyed rules (tsx required arrays / label stars) join by normalized
    label; FIELD-keyed rules (pydantic bare fields / python guards) join by
    lowercase field name. ``normalize_label_key`` is imported from the
    extractor so both sides of the join use identical normalization.
    """
    by_label: Dict[str, List[Dict[str, Any]]] = {}
    by_field: Dict[str, List[Dict[str, Any]]] = {}
    for r in rules:
        if not isinstance(r, dict):
            continue
        lab = normalize_label_key(r.get("label", ""))
        if lab:
            by_label.setdefault(lab, []).append(r)
        fld = str(r.get("field", "") or "").strip().lower()
        if fld:
            by_field.setdefault(fld, []).append(r)
    return by_label, by_field


def _match_source_rules(
    label: str,
    field_name: str,
    source_file: str,
    by_label: Dict[str, List[Dict[str, Any]]],
    by_field: Dict[str, List[Dict[str, Any]]],
) -> List[Dict[str, Any]]:
    """Match a registry entry against indexed source rules.

    Label join requires FILE IDENTITY (entry.source_file vs the rule's
    provenance file), exact normalized hit first, alnum containment fallback
    (both sides ≥4 chars, mirroring the dry-resolve two-level resolution).
    Global label joins are NOT allowed: E2E evidence (Reference.tsx line 90)
    shows 'Client' is required on NewDealPage but optional on ReferencePage —
    a cross-page join marked an optional field required, which would make
    error-state cases expect errors on submittable fields.

    Field join is independent and global: field_name is the developer-chosen
    Form.Item identity, so a pydantic ``scope_text`` rule applies wherever
    field_name is ``scope_text``. Entries with no source_file get no label
    join (absence of identity ⇒ absence of evidence ⇒ validators=[]).
    """
    matched: List[Dict[str, Any]] = []
    if _has_source_file(source_file):
        key = normalize_label_key(label)
        lab_rules = by_label.get(key, []) if key else []
        if lab_rules:
            matched.extend(
                r for r in lab_rules
                if _same_source_file(r.get("source", ""), source_file)
            )
        else:
            a = _alnum_key(label)
            if len(a) >= 4:
                for k, rules in by_label.items():
                    b = _alnum_key(k)
                    if len(b) >= 4 and (a in b or b in a):
                        matched.extend(
                            r for r in rules
                            if _same_source_file(r.get("source", ""), source_file)
                        )
    fkey = str(field_name or "").strip().lower()
    if fkey:
        matched.extend(by_field.get(fkey, []))
    return matched


def _has_source_file(entry_source_file: str) -> bool:
    return bool(str(entry_source_file or "").strip())


def _same_source_file(rule_source: str, entry_source_file: str) -> bool:
    """True when a rule's provenance file matches the entry's source file.

    ``rule_source`` is e.g. ``tsx:required-array@NewDeal.tsx``; the entry's
    source_file is an absolute path. Empty either side → False (no evidence
    of identity)."""
    if not rule_source or not entry_source_file:
        return False
    rule_file = str(rule_source).rsplit("@", 1)[-1].strip().lower()
    if not rule_file:
        return False
    return Path(entry_source_file).name.lower() == rule_file


def _append_source_validators(
    validators: List[ValidatorInfo],
    matched: List[Dict[str, Any]],
) -> List[str]:
    """Append source rules into ``validators`` (in place, dedup by rule+value).

    The extractor's ``source`` string (e.g. ``tsx:required-array@NewDeal.tsx``)
    is kept verbatim as provenance. Returns concrete message strings for
    error_messages.
    """
    msgs: List[str] = []
    seen = {(v.rule, v.value) for v in validators}
    for r in matched:
        rule = r.get("rule", "")
        if not rule:
            continue
        value = r.get("value", "") or ""
        if (rule, value) in seen:
            continue
        seen.add((rule, value))
        message = r.get("message", "") or ""
        validators.append(ValidatorInfo(
            rule=rule, value=value, message=message,
            source=r.get("source", "") or "src",
        ))
        if message:
            msgs.append(message)
    return msgs


# ── Preconditions Attachment (1C handler logic) ────────────────────────────

def _index_handler_preconditions(
    handler_logic: List[Dict],
) -> Dict[str, Dict[str, bool]]:
    """Index handler preconditions by source_file.

    Returns Dict mapping source_file → merged preconditions dict.
    Multiple handlers in same file → union of preconditions (any True wins).
    """
    index: Dict[str, Dict[str, bool]] = {}
    for h in handler_logic:
        source_file = h.get("source_file", "")
        preconditions = h.get("preconditions", {})
        if not source_file or not preconditions:
            continue
        if source_file not in index:
            index[source_file] = {}
        for key, val in preconditions.items():
            if val or key not in index[source_file]:
                index[source_file][key] = val or index[source_file].get(key, False)
    return index


# ── Main Builder Entry Point ───────────────────────────────────────────────

def load_runtime_dom_inventory(output_dir: Path) -> Optional[Dict[str, Any]]:
    """Load ``runtime_dom_inventory.json`` from the harness output directory.

    Per spec ``pipeline-execution-bugs-from-log-analysis`` §8 (Runtime Census
    Probe): the file is produced by Stage 1.7 (census_probe.py) and contains
    per-element runtime state (visible/enabled/in_modal/dna_mismatch/...).

    Returns ``None`` when:
      - The file is missing (probe was skipped or hasn't run yet) — callers
        then preserve backward-compatible static-only behavior.
      - The file is invalid JSON or has ``skipped=True`` (probe attempted
        but failed — e.g. login failed, Playwright not installed). In this
        case the inventory is not usable, so we treat it as missing.

    Args:
        output_dir: ProjectConfig.output_dir (the harness output directory).

    Returns:
        Parsed inventory dict, or ``None`` if missing/unusable.
    """
    if output_dir is None:
        return None
    inventory_path = Path(output_dir) / "runtime_dom_inventory.json"
    if not inventory_path.exists():
        logger.debug(
            "runtime_dom_inventory.json not found at %s — element_registry "
            "will use static-only fields (backward compatible)",
            inventory_path,
        )
        return None
    try:
        data = json.loads(inventory_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        logger.warning(
            "Failed to load %s: %s — element_registry will use static-only "
            "fields (backward compatible)",
            inventory_path, exc,
        )
        return None
    if not isinstance(data, dict):
        logger.warning(
            "runtime_dom_inventory.json at %s is not a dict — treating as missing",
            inventory_path,
        )
        return None
    # Probe was skipped (Playwright unavailable / login failed / ...). The
    # inventory has no usable per-element state — treat as missing so callers
    # fall back to static-only behavior.
    if data.get("skipped"):
        logger.info(
            "runtime_dom_inventory.json indicates probe was skipped "
            "(reason=%s) — element_registry will use static-only fields",
            data.get("skip_reason", "unknown"),
        )
        return None
    return data


def _apply_runtime_state(
    entry: ElementEntry,
    runtime_inventory: Optional[Dict[str, Any]],
) -> None:
    """Merge runtime Census Probe state into an ElementEntry (mutates entry).

    Per spec §8 "Runtime DOM Inventory Integration": looks up the element by
    ``page + element_id`` in ``runtime_inventory["pages"][page]["elements"]``
    and merges the runtime fields onto the entry. Also propagates page-level
    ``loading_state`` (loading_timeout / context_missing) to all elements on
    that page so case_generator can annotate cases accordingly.

    When ``runtime_inventory`` is None or the page/element is missing, the
    entry's runtime fields retain their defaults (all False / empty) — this
    is the backward-compatible static-only path.

    Args:
        entry: ElementEntry to mutate (already populated with static fields).
        runtime_inventory: Parsed runtime_dom_inventory.json dict (or None).
    """
    if runtime_inventory is None:
        return
    pages = runtime_inventory.get("pages") or {}
    if not isinstance(pages, dict):
        return
    page_record = pages.get(entry.page)
    if not isinstance(page_record, dict):
        # Page not probed (e.g. probe timed out before reaching this page) —
        # element keeps static defaults.
        return

    # Propagate page-level loading_state to every element on this page.
    # Per spec §8.3: loading_timeout means "element state uncertain" (not
    # "invisible"); context_missing means "page empty due to missing parent
    # context". Both flag the case for runtime verification rather than skip.
    loading_state = page_record.get("loading_state", "") or ""
    if loading_state == "loading_timeout":
        entry.loading_timeout = True
    elif loading_state == "context_missing":
        entry.context_missing = True

    elements = page_record.get("elements") or {}
    if not isinstance(elements, dict):
        return
    # Lookup by element_id (canonical key in runtime_dom_inventory.json).
    runtime_entry = elements.get(entry.element_id)
    # Fallback: lookup by label when element_id is missing or differs (e.g.
    # registry rebuilt since probe ran). Last-resort case-insensitive match.
    if runtime_entry is None:
        for rid, rec in elements.items():
            if not isinstance(rec, dict):
                continue
            rec_label = (rec.get("label") or "").strip()
            if rec_label and rec_label.lower() == entry.label.lower():
                runtime_entry = rec
                break
    if not isinstance(runtime_entry, dict):
        # Page was probed but this specific element wasn't found — keep
        # defaults (element is treated as runtime_visible=False, which
        # downstream filters will skip).
        return

    entry.runtime_visible = bool(runtime_entry.get("visible", False))
    entry.runtime_enabled = bool(runtime_entry.get("enabled", False))
    entry.runtime_in_modal = bool(runtime_entry.get("in_modal", False))
    entry.runtime_modal_trigger = runtime_entry.get("modal_trigger_label", "") or ""
    entry.dna_mismatch = bool(runtime_entry.get("dna_mismatch", False))
    entry.mismatch_detail = runtime_entry.get("mismatch_detail", "") or ""
    # runtime_columns_missing is True when the element is a table_column AND
    # its label appears in the page's missing_columns list. The Census probe
    # records this per-element (runtime_columns_missing field) — we propagate
    # the boolean + the column list for downstream case filtering.
    missing_cols = runtime_entry.get("runtime_columns_missing") or []
    if isinstance(missing_cols, list) and missing_cols:
        entry.runtime_columns_missing = True
        entry.missing_columns = list(missing_cols)
    elif isinstance(missing_cols, bool) and missing_cols:
        # Defensive: some probe versions may emit a bool instead of a list.
        entry.runtime_columns_missing = True


def build_element_registry(
    label_registry: List[Dict],
    api_contracts: List[Dict],
    handler_logic: List[Dict],
    runtime_dom_inventory: Optional[Dict[str, Any]] = None,
    lint_collector: Optional[ScanLintCollector] = None,
    source_validation_rules: Optional[List[Dict[str, Any]]] = None,
) -> List[ElementEntry]:
    """Build unified element registry from Phase 1 probe results.

    Args:
        label_registry: from ProbeResults.label_registry (1A, as dict)
        api_contracts: from ProbeResults.api_contracts (1B, as dict)
        handler_logic: from ProbeResults.handler_logic (1C, as dict)
        runtime_dom_inventory: Optional runtime_dom_inventory.json contents
            (Stage 1.7 — Runtime Census Probe). When provided, each entry is
            enriched with runtime_visible / runtime_enabled / runtime_in_modal
            / runtime_modal_trigger / loading_timeout / context_missing /
            dna_mismatch / mismatch_detail / runtime_columns_missing /
            missing_columns. When None (probe skipped or file missing), all
            runtime fields retain their defaults — backward compatible.
        lint_collector: Optional ScanLintCollector to receive rejected labels
            (P2-B scan-time label lint). When None, a fresh collector is
            created and stashed so the paired save_element_registry() call
            flushes scan_lint_rejects.json next to element_registry.json.
        source_validation_rules: Optional source-code validation rules
            (P-ValidatorsFromSource, 2026-09-05) from
            ``validation_extractor.extract_source_validation_rules`` —
            LABEL-keyed (tsx) and FIELD-keyed (pydantic / py_guard) required
            rules. Merged into each entry's validators with source
            provenance; entries with no matching rule keep validators=[].

    Returns:
        List of ElementEntry, one per interactable UI element.
    """
    # P2-B scan-time label lint (spec close-quality-loop Task 4): garbage
    # labels (template fragments like ': s.icon}', empty/whitespace,
    # symbol-only glyphs, control characters) must never enter the registry.
    # filter_label_registry records each reject in the collector; the audit
    # file is flushed by save_element_registry() next to element_registry.json.
    global _LAST_LINT_COLLECTOR
    lint_collector = lint_collector if lint_collector is not None else ScanLintCollector()
    label_registry = filter_label_registry(label_registry, lint_collector)
    _LAST_LINT_COLLECTOR = lint_collector

    # Index BE rules by fe_label for O(1) lookup
    be_rules_by_label = _index_be_rules_by_fe_label(api_contracts)

    # Index handler preconditions by source_file
    preconditions_by_file = _index_handler_preconditions(handler_logic)

    # P-ValidatorsFromSource: index source-code validation rules for
    # label / field join (exact → alnum containment → field_name).
    src_rules_by_label, src_rules_by_field = _index_source_rules(
        source_validation_rules or [],
    )

    registry: List[ElementEntry] = []
    skipped_no_label = 0
    skipped_no_type = 0

    for label_entry in label_registry:
        page = label_entry.get("page_name", "")
        label = label_entry.get("label", "")
        element_type = label_entry.get("element_type", "")
        container = label_entry.get("container", "") or label_entry.get("container_anchor", "")

        if not label:
            skipped_no_label += 1
            continue
        if not element_type:
            # Legacy label without element_type — skip (not element-level)
            skipped_no_type += 1
            continue

        # Build element ID
        element_id = _make_element_id(page, label, element_type, container)

        # Merge validators: FE rules + BE rules (via fe_label match)
        fe_validators = label_entry.get("validators", [])
        # Try matching by fe_label (set by 1B mapping), then by label itself
        be_rules = be_rules_by_label.get(label, [])
        validators = _merge_validators(fe_validators, be_rules)

        # Attach preconditions from 1C handler logic (by source_file)
        source_file = label_entry.get("source_file", "")

        # P-ValidatorsFromSource: merge source-code rules (label join with
        # same-file containment fallback, then field_name join) into
        # validators; concrete messages are merged into error_messages after
        # it is read from label_entry below.
        src_msgs = _append_source_validators(
            validators,
            _match_source_rules(
                label, label_entry.get("field_name", ""), source_file,
                src_rules_by_label, src_rules_by_field,
            ),
        )

        preconditions = dict(preconditions_by_file.get(source_file, {}))  # copy (we may mutate)

        # Read fe_probe per-element flags (Task 1/5/6). table_id is a dynamic
        # attribute on LabelEntry (set via setattr in fe_probe, not a declared
        # dataclass field); display_only and requires_interaction are explicit
        # LabelEntry fields (static_probe.py). label_registry entries arrive as
        # dicts (JSON path via asdict) or as LabelEntry objects (in-memory
        # path); use getattr with default for safe access on either shape:
        #   - LabelEntry object: getattr reads the attribute (incl. dynamic
        #     table_id).
        #   - dict: getattr returns the default (dicts expose keys, not
        #     attributes), so fall back to .get() to propagate display_only /
        #     requires_interaction that survive asdict serialization.
        if isinstance(label_entry, dict):
            table_id = label_entry.get("table_id", "") or ""
            display_only = label_entry.get("display_only", False) or False
            requires_interaction = label_entry.get("requires_interaction", False) or False
            disabled_condition = label_entry.get("disabled_condition", "") or ""
            # B3-DomLabel: propagate DOM-source provenance from LabelEntry.
            dom_source = label_entry.get("dom_source", "") or ""
            # Task 4.1: propagate concrete error messages from LabelEntry.
            error_messages = label_entry.get("error_messages", []) or []
        else:
            table_id = getattr(label_entry, "table_id", "") or ""
            display_only = getattr(label_entry, "display_only", False) or False
            requires_interaction = getattr(label_entry, "requires_interaction", False) or False
            disabled_condition = getattr(label_entry, "disabled_condition", "") or ""
            # B3-DomLabel: propagate DOM-source provenance from LabelEntry.
            dom_source = getattr(label_entry, "dom_source", "") or ""
            # Task 4.1: propagate concrete error messages from LabelEntry.
            error_messages = getattr(label_entry, "error_messages", []) or []

        # P-ValidatorsFromSource: concrete source-derived error messages join
        # error_messages (order-stable dedup) — preferred verify-step
        # expectation material, same as DOM-sampled messages.
        if src_msgs:
            error_messages = list(dict.fromkeys(list(error_messages) + src_msgs))

        # P-OntologyCascade (2026-08-24): Merge cascade preconditions from two
        # independent signals:
        #   1. fe_probe: JSX disabled={...} attribute (UI-layer strong constraint)
        #   2. handler_logic_probe: handler guard clause (logic-layer soft constraint)
        # If EITHER signal fires, the precondition is set to True. Both firing
        # is the strongest case (UI disabled AND handler guards). See spec
        # ontology-cascade-dependency-extraction Phase P3.
        if disabled_condition:
            preconditions[disabled_condition] = True

        entry = ElementEntry(
            element_id=element_id,
            page=page,
            element_type=element_type,
            label=label,
            field_type=label_entry.get("field_type", ""),
            field_name=label_entry.get("field_name", ""),
            validators=validators,
            error_messages=error_messages,
            container=container,
            container_anchor=label_entry.get("container_anchor", "") or container,
            preconditions=preconditions,
            source_file=source_file,
            source_line_range=label_entry.get("source_line_range", ""),
            table_id=table_id,
            display_only=display_only,
            requires_interaction=requires_interaction,
            # B3-DomLabel: DOM-source provenance for downstream ontology reflow.
            dom_source=dom_source,
        )
        # P-Fix-StaticModalTrigger: when runtime_dom_inventory is skipped
        # (credentials_missing), _apply_runtime_state returns early and
        # entry.runtime_modal_trigger stays "". Fall back to the static
        # modal_trigger_label inferred by fe_probe (React state matching:
        # Modal open={stateVar} <-> Button onClick setXxx(true)). Inserted
        # BEFORE _apply_runtime_state so a real runtime value (when census
        # ran) still takes precedence over the static inference.
        if not entry.runtime_modal_trigger:
            if isinstance(label_entry, dict):
                entry.runtime_modal_trigger = label_entry.get("modal_trigger_label", "") or ""
            else:
                entry.runtime_modal_trigger = getattr(label_entry, "modal_trigger_label", "") or ""
        # Stage 1.7 integration: merge runtime_dom_inventory state (when
        # available) into the entry. No-op when runtime_dom_inventory is None
        # (probe skipped / file missing) — entries keep static defaults.
        _apply_runtime_state(entry, runtime_dom_inventory)
        registry.append(entry)

    runtime_summary = ""
    if runtime_dom_inventory is not None:
        runtime_visible_count = sum(1 for e in registry if e.runtime_visible)
        runtime_invisible_count = len(registry) - runtime_visible_count
        runtime_modal_count = sum(1 for e in registry if e.runtime_in_modal)
        dna_mismatch_count = sum(1 for e in registry if e.dna_mismatch)
        runtime_summary = (
            f", runtime: {runtime_visible_count} visible / "
            f"{runtime_invisible_count} invisible, "
            f"{runtime_modal_count} in-modal, "
            f"{dna_mismatch_count} DNA mismatch"
        )
    logger.info(
        "Element registry built: %d entries (skipped %d no-label, %d no-type, "
        "%d lint-rejected%s)",
        len(registry), skipped_no_label, skipped_no_type,
        lint_collector.total_rejected, runtime_summary,
    )
    return registry


def save_element_registry(
    registry: List[ElementEntry],
    output_path: Path,
    lint_collector: Optional[ScanLintCollector] = None,
) -> None:
    """Save element registry to JSON.

    Also flushes the scan-lint audit file (scan_lint_rejects.json, P2-B) into
    the same directory as element_registry.json: uses the explicit
    ``lint_collector`` when given, otherwise the collector stashed by the
    paired build_element_registry() call (cleared after flush so a stale
    collector is never written twice).
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    # Shape normalization: entries may be ElementEntry dataclass objects
    # (pipeline in-memory build) OR plain dicts (live_ui_overrides ADD
    # entries built without an object sample — empty source registry when
    # bootstrapping an external SUT, flow_tms 2026-09-22 crash evidence:
    # AttributeError: 'dict' object has no attribute 'to_dict'). The
    # overrides applier's documented contract is shape polymorphism, so the
    # save boundary accepts both.
    payload = [
        e.to_dict() if hasattr(e, "to_dict") else dict(e)
        for e in registry
    ]
    output_path.write_text(
        json.dumps(
            payload,
            indent=2, ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    logger.info("Element registry saved to %s", output_path)

    # P2-B: write scan_lint_rejects.json next to element_registry.json.
    global _LAST_LINT_COLLECTOR
    collector = lint_collector if lint_collector is not None else _LAST_LINT_COLLECTOR
    if collector is not None:
        collector.save(output_path.parent)
        _LAST_LINT_COLLECTOR = None


# ── CLI ────────────────────────────────────────────────────────────────────

def main() -> None:
    """CLI entry: build element registry from static_probe_results.json."""
    import argparse
    parser = argparse.ArgumentParser(description="Build element registry (Phase 2A)")
    parser.add_argument("--project", required=True, help="Project name")
    parser.add_argument(
        "--input", default=None,
        help="Input static_probe_results.json path (default: <output_dir>/static_probe_results.json)",
    )
    parser.add_argument(
        "--output", default=None,
        help="Output element_registry.json path (default: <output_dir>/element_registry.json)",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    from semantic_harness._00_config.project_config import ProjectConfig

    config = ProjectConfig.load(args.project)
    config.ensure_output_dir()

    input_path = Path(args.input) if args.input else config.output_dir / "static_probe_results.json"
    output_path = Path(args.output) if args.output else config.output_dir / "element_registry.json"

    if not input_path.exists():
        raise FileNotFoundError(f"Input not found: {input_path}")

    probe_data = json.loads(input_path.read_text(encoding="utf-8"))
    # Stage 1.7 integration: load runtime_dom_inventory.json (when present)
    # so the persisted element_registry.json carries runtime state. Missing
    # file → None → entries use static-only defaults (backward compatible).
    runtime_inventory = load_runtime_dom_inventory(config.output_dir)
    # P-ValidatorsFromSource: same source-rule extraction as run_pipeline
    # Stage 1d (fail-open) so CLI rebuilds carry source validators too.
    source_validation_rules: List[Dict[str, Any]] = []
    try:
        from semantic_harness._10_source_probe.validation_extractor import (
            extract_source_validation_rules,
        )
        _src_val = extract_source_validation_rules(
            config.fe_src_path, config.be_src_path, config.entity_src_path,
        )
        source_validation_rules = _src_val["rules"]
        logger.info("Source validation rules: %s", _src_val["stats"])
    except Exception as _src_val_exc:  # noqa: BLE001 — fail-open
        logger.warning(
            "validation_extractor failed (non-blocking): %s", _src_val_exc,
        )
    registry = build_element_registry(
        label_registry=probe_data.get("label_registry", []),
        api_contracts=probe_data.get("api_contracts", []),
        handler_logic=probe_data.get("handler_logic", []),
        runtime_dom_inventory=runtime_inventory,
        source_validation_rules=source_validation_rules,
    )

    # P-Fix-BuilderOverridesParity (2026-09-23): apply live_ui_overrides
    # element truth (label REMAP / dead-element REMOVE / live element ADD)
    # BEFORE saving — same contract as run_pipeline Stage 1 (run_pipeline.py
    # applies apply_element_overrides between build and save). The CLI
    # previously skipped this step, so a standalone rebuild WIPED the
    # registry for external-SUT projects (flow_tms evidence: the 66-entry
    # element_add bootstrap was overwritten to an empty list on 2026-09-23).
    # Non-blocking, mirroring the pipeline's fail-open semantics.
    try:
        from semantic_harness._00_config.live_ui_overrides import (
            apply_element_overrides,
        )
        registry = apply_element_overrides(registry, config.project_name)
    except Exception as _el_ovr_exc:  # noqa: BLE001 — non-blocking, fail-open
        logger.warning(
            "live_ui_overrides element apply failed (non-blocking): %s",
            _el_ovr_exc,
        )

    save_element_registry(registry, output_path)

    # Summary by element_type (entries may be ElementEntry objects or dicts —
    # apply_element_overrides builds dict entries from element_add specs).
    by_type: Dict[str, int] = {}
    for e in registry:
        etype = e.element_type if hasattr(e, "element_type") else e.get("element_type", "")
        by_type[etype] = by_type.get(etype, 0) + 1
    print(f"\n=== Element Registry Summary for {args.project} ===")
    print(f"  Total elements: {len(registry)}")
    for etype, count in sorted(by_type.items(), key=lambda x: -x[1]):
        print(f"    {etype}: {count}")
    print(f"  Output: {output_path}")


if __name__ == "__main__":
    main()
