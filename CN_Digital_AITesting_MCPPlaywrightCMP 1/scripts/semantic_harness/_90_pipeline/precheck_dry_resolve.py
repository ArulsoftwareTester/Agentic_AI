"""Dry-resolve gate for Stage 7.5 precheck (P-DryResolve-Gate) — ADVISORY.

Static, browser-free semantic analysis of generated cases BEFORE the
RuntimeExecutabilityPrecheck browser stage. Two checks, derived from early
precheck-failure hypotheses:

  1. Unknown fill label: a fill/input step whose ``intent_hint.label`` is
     absent from ``element_registry.json``.
  2. Validator-less P19 expectation: an error-state case (scenario_id P19 or
     "error state" in the scenario name) whose step expects a "validation"
     outcome on a field the registry records with ``validators == []`` and
     ``error_messages == []``.

Measured evidence (live pipeline run 2026-09-05 18:26, job log) — why the
gate is ADVISORY (log-only) by default, NOT blocking:
  - The gate blocked 93 of 226 cases (validator_less_p19=14,
    unknown_fill_label=79) — massive over-blocking.
  - Replay cross-check against the last precheck results: 12 of the 14
    validator-blocked cases had PASSED the live browser precheck hours
    earlier (e.g. 'New Deal - Error State (P19) - Estimated ACV ($)' →
    passed). element_registry.json's ``validators=[]`` is INCOMPLETE
    sampled data, not truth → the validator rule is not trustworthy for
    blocking.
  - unknown_fill_label exact-match is unreliable against a sampled census
    (147 elements over 14 pages): e.g. 'Account, project or client' exists
    in the registry (HistoricalPage) only as a LONGER label string, so
    exact normalized match missed it → ~79 false blocks.

Therefore NO blocking rule survives this evidence today: the default is
ADVISORY (flagged cases are counted + logged, then run the browser precheck
normally). Blocking stays available via ``gate_cases(..., blocking=True)``
but is deferred until registry data quality matures (validators populated,
exhaustive labels).

Conservatism rules (deliberate):
  - Only fill/input steps are ever flagged; click / verify / navigation
    steps are never flagged (a button legitimately has no validators).
  - Steps without a non-empty ``intent_hint.label`` (description-only
    steps) are never flagged.
  - An empty registry index → everything resolvable (gate pass-through).

This module is intentionally dependency-free (stdlib only) so unit tests
can exercise the gate without importing the heavy run_pipeline module.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

# intent_hint.action values that carry a target field label. Only these
# steps can be flagged — click / verify / navigation steps are never
# flagged (buttons / expectations carry no field validators).
_TARGET_ACTIONS = frozenset({"fill", "input"})

# Default gate mode. False = ADVISORY (log-only): flagged cases are counted
# and logged but still run the browser precheck. Evidence (live run
# 2026-09-05 18:26): blocking produced 93/226 blocks, and 12 of the 14
# validator-blocked cases had PASSED the live browser precheck hours
# earlier — the registry's validators=[] is incomplete sampled data, and
# exact-match unknown_fill_label missed longer registry label strings
# (~79 false blocks). Blocking is deferred until registry data quality
# matures; opt in via gate_cases(..., blocking=True).
GATE_BLOCKING = False


def normalize_label(s: str) -> str:
    """Normalize a label for registry matching.

    Strip surrounding whitespace, collapse internal whitespace runs to a
    single space, lowercase.
    """
    return " ".join(str(s or "").split()).lower()


def build_registry_index(
    registry: List[Dict[str, Any]],
) -> Dict[str, List[Dict[str, Any]]]:
    """Index registry entries by normalized label.

    Args:
        registry: element_registry.json content — a list of entry dicts,
            each carrying at least ``label`` (plus ``page``, ``validators``,
            ``error_messages``, ...).

    Returns:
        Dict mapping normalized label → list of registry entries sharing
        that label (multiple elements may share a label, e.g. across
        pages). Entries without a non-empty string label are skipped.
    """
    index: Dict[str, List[Dict[str, Any]]] = {}
    for entry in registry or []:
        if not isinstance(entry, dict):
            continue
        label = entry.get("label")
        if not isinstance(label, str) or not label.strip():
            continue
        index.setdefault(normalize_label(label), []).append(entry)
    return index


def _alnum_norm(s: str) -> str:
    """Alphanumeric-normalized form of a label.

    Mirrors case_generator_v2._filter_fields_by_registry's ``_norm`` so the
    generation-time funnel and the precheck gate share one matching
    vocabulary ('Strategic Context' ≡ 'Strategic Context *').
    """
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def resolve_label_entries(
    index: Dict[str, List[Dict[str, Any]]], label: str,
) -> List[Dict[str, Any]]:
    """Two-tier label lookup (P-GenDryResolve, 2026-09-05).

    Tier 1 — exact normalized hit (a ``build_registry_index`` key).
    Tier 2 — fuzzy alnum-normalized containment (>= 4 chars, either
    direction), mirroring the generator's proven fuzzy semantics. This
    prevents false ``unknown_fill_label`` drops when the sampled registry
    records a longer/shorter label variant of the same field (the measured
    93/226 over-blocking included ~79 such cases).

    Over-matching errs fail-open (a doomed case stays born and is caught
    by the browser precheck); under-matching is what drops good cases —
    the fuzzy tier exists to avoid that.

    Returns the matching entries (possibly empty — never None).
    """
    norm = normalize_label(label)
    if not norm:
        return []
    entries = index.get(norm)
    if entries:
        return list(entries)
    an = _alnum_norm(label)
    if len(an) < 4:
        return []
    fuzzy: List[Dict[str, Any]] = []
    for key, group in index.items():
        ak = _alnum_norm(key)
        if not ak:
            continue
        if (len(an) >= 4 and an in ak) or (len(ak) >= 4 and ak in an):
            fuzzy.extend(group)
    return fuzzy


def _validator_less(entries: List[Any]) -> bool:
    """True when ALL entries have ``validators == []`` and ``error_messages == []``.

    A non-dict entry makes the group non-validator-less (conservative —
    never block on unrecognizable registry shapes).
    """
    return all(
        isinstance(e, dict)
        and not (e.get("validators") or [])
        and not (e.get("error_messages") or [])
        for e in entries
    )


def classify_reason(details: List[str]) -> str:
    """Classify a dry-resolve failure by its first detail string.

    Shared vocabulary for the precheck gate stats and the generation-time
    funnel report (generation_dry_resolve.json).
    """
    first = details[0] if details else ""
    if "not found in element registry" in first:
        return "unknown_fill_label"
    if "display-only" in first:
        return "display_only"
    return "validator_less_p19"


def dry_resolve_case(
    case: Dict[str, Any], index: Dict[str, List[Dict[str, Any]]],
) -> Tuple[bool, List[str]]:
    """Dry-resolve one case against the registry index.

    Args:
        case: case dict — standardized (``intent_hint.label`` flat) or
            generation-time (``intent_hint.target.label`` nested); both
            shapes are accepted so the same gate serves the save_cases
            funnel and the precheck stage. Steps carry per-step
            ``intent_hint``.
        index: label index from :func:`build_registry_index`.

    Returns:
        (resolvable, details) — ``details`` is empty iff resolvable. Each
        detail is a human-readable reason the case cannot pass precheck.
    """
    details: List[str] = []
    if not isinstance(case, dict):
        return True, details
    if not index:
        return True, details  # empty index → gate pass-through

    scenario_id = str(case.get("scenario_id") or "")
    scenario_name = str(case.get("scenario_name") or "")
    error_state = scenario_id == "P19" or "error state" in scenario_name.lower()

    steps = case.get("steps")
    if not isinstance(steps, list):
        return True, details

    # P-GenDryResolve (2026-09-05): the P19 validation premise is a CASE-
    # level property — generation-time P19 fill steps read "field is filled
    # with invalid value" while the validation expectation lives on the
    # verify step ("Validation error message appears"). Standardization
    # later merges that text into the fill step's intent, which is why the
    # old per-fill-step text check worked at precheck but would never fire
    # at generation. Scan ALL steps for the validation expectation and
    # apply the validator rule to the case's fill targets as a whole.
    fill_targets: List[Tuple[str, List[Dict[str, Any]]]] = []
    validation_expected = False

    for step in steps:
        if not isinstance(step, dict):
            continue
        # The validation expectation may live on ANY step — including a
        # description-only verify step with NO intent_hint — so scan it
        # BEFORE the hint-based continues below can skip this step.
        exp_txt = str(step.get("expected") or "")
        act_txt = str(step.get("action") or "")
        if "validation" in exp_txt.lower() or "validation" in act_txt.lower():
            validation_expected = True

        hint = step.get("intent_hint")
        if not isinstance(hint, dict):
            continue  # description-only step — never blocked
        action = str(hint.get("action") or "").strip().lower()
        label = hint.get("label")
        if not isinstance(label, str) or not label.strip():
            # Generation-time shape: label nested at intent_hint.target.label
            # (standardization flattens it to intent_hint.label later).
            target = hint.get("target")
            if isinstance(target, dict):
                label = target.get("label")
        if not isinstance(label, str) or not label.strip():
            continue  # no target label — never blocked

        if action in _TARGET_ACTIONS:
            entries = resolve_label_entries(index, label)
            if not entries:
                details.append(
                    f"fill target '{label}' not found in element registry"
                )
                continue

            # Display-only fields cannot receive input (Intelligence Hub
            # family: locator resolves but Locator.fill times out). Block
            # only when ALL matched entries are EXPLICITLY display_only —
            # sampled registry data keeps partial evidence conservative.
            if all(
                isinstance(e, dict) and e.get("display_only") is True
                for e in entries
            ):
                details.append(
                    f"fill target '{label}' is display-only in registry"
                )
                continue

            fill_targets.append((label, entries))

    if error_state and validation_expected and fill_targets:
        # Block only when EVERY fill target is validator-less (the measured
        # failing family: case fills a single validator-less page-level
        # filter box and expects a validation error). If any filled field
        # has validators, the premise is verifiable — conservative pass.
        if all(_validator_less(entries) for _, entries in fill_targets):
            first = fill_targets[0][1][0]
            first_page = (
                str(first.get("page") or "")
                if isinstance(first, dict) else ""
            )
            details.append(
                f"validation expected but registry records no validators "
                f"for any fill target (page={first_page})"
            )

    return (not details, details)


def gate_cases(
    cases: List[Dict[str, Any]],
    registry: Optional[List[Dict[str, Any]]],
    blocking: Optional[bool] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    """Partition cases into (passed, blocked, stats) via dry resolution.

    Args:
        cases: standardized case dicts heading into the browser precheck.
        registry: element_registry.json content. None/empty → gate
            pass-through (every case passes, nothing is blocked).
        blocking: None → :data:`GATE_BLOCKING` (False = advisory).
            Advisory (default): flagged cases stay in ``passed`` unchanged
            (they run the browser precheck normally); ``blocked_entries``
            is empty but ``reasons`` still counts the flagged cases.
            Blocking: flagged cases are moved into ``blocked_entries``
            (precheck-result-shaped dicts, verdict "skipped",
            ``gate_blocked`` marker, ``root_cause="semantic"``) ready to
            merge into precheck_results.json.

    Returns:
        (passed_cases, blocked_entries, stats). ``stats`` = {"total",
        "blocked", "passed", "mode" ("advisory"|"blocking"), "reasons":
        {"validator_less_p19", "unknown_fill_label", "display_only"}}
        where each flagged case is classified by its first detail.
        Advisory → ``blocked`` is always 0 and every case lands in
        ``passed``.
    """
    case_list = list(cases or [])
    effective_blocking = GATE_BLOCKING if blocking is None else blocking
    mode = "blocking" if effective_blocking else "advisory"
    if not registry:
        stats: Dict[str, Any] = {
            "total": len(case_list),
            "blocked": 0,
            "passed": len(case_list),
            "mode": mode,
            "reasons": {
                "validator_less_p19": 0,
                "unknown_fill_label": 0,
                "display_only": 0,
            },
        }
        return case_list, [], stats

    index = build_registry_index(registry)
    passed: List[Dict[str, Any]] = []
    blocked: List[Dict[str, Any]] = []
    reasons = {
        "validator_less_p19": 0,
        "unknown_fill_label": 0,
        "display_only": 0,
    }
    for case in case_list:
        if not isinstance(case, dict):
            passed.append(case)
            continue
        resolvable, details = dry_resolve_case(case, index)
        if resolvable:
            passed.append(case)
            continue
        reasons[classify_reason(details)] += 1
        if not effective_blocking:
            # Advisory mode: the flag is log-only — the case keeps going to
            # the browser precheck (registry data is sampled, flags are
            # unreliable; see module docstring for the measured evidence).
            passed.append(case)
            continue
        joined = "; ".join(details)
        blocked.append({
            "case_name": case.get("case_name", "<unknown>"),
            "scenario_id": case.get("scenario_id", ""),
            "page_name": case.get("page_name", ""),
            "precheck_result": "skipped",
            "precheck_failed_step": None,
            "precheck_failed_reason": f"dry_resolve: unresolvable — {joined}",
            "dry_resolve": "unresolvable",
            "root_cause": "semantic",
            "gate_blocked": True,
            "side_effects": [],
            "steps_executed": 0,
            "ui_drift_status": "not_checked",
            "ui_drift_detail": None,
        })

    stats = {
        "total": len(passed) + len(blocked),
        "blocked": len(blocked),
        "passed": len(passed),
        "mode": mode,
        "reasons": reasons,
    }
    return passed, blocked, stats
