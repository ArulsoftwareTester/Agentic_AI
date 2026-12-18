"""Inter-stage contract validation for the semantic harness pipeline (Task 5).

Fail-fast, read-only boundary checks between pipeline stages. Each historical
cross-stage bug is encoded as one declarative Rule in CONTRACTS; after each
stage completes, run_pipeline validates the stage's output artifact and ABORTS
(before the next stage starts) when an error-severity violation is found.

Rules (6 historical incidents + generic checks):

  1. unicode_label_conservation (runtime_census → semantic_builder boundary):
     the count of non-ASCII menu/page labels in runtime_dom_inventory.json must
     be conserved in semantic_layer_bundle/intent_hints.json. A drop means
     emoji/non-ASCII labels were silently ASCII-filtered (real incident: 12/14
     nav tabs lost). A conscious override is supported via
     ``context["unicode_label_override"] = True``.
  2. intent_hints_required_fields (import boundary): every intent_hint written
     for C# runtime consumption must keep its business fields. Grounded in
     case_importer.build_intent_hints_json (the written IntentHints shape is
     ``[{StepNo, Action, Target, LlmFallbackEligible, Source}]``):
       - ``action`` must be a non-empty string (C# IntentHintEntry.Action);
       - an ``assertion`` object that declares an ``operator`` must also keep
         its ``expected`` key — falsy ``expected: false`` is legitimate and
         must never be stripped ("expected:false stripped" incident);
       - an explicit step-level ``assertion`` object must survive into the
         intent_hint (error when dropped).
     Companion warning rule ``hint_expectation_trace``: when the step carries
     only expectation TEXT (no explicit assertion object) and the hint has no
     assertion trace, that is the healthy pipeline norm — the runtime infers
     verify semantics from the step's expected text
     (verify_intent._infer_assertion_from_expectation) — surfaced as
     informational, never blocking.
  3. no_placeholder_residue (post-resolver boundary): generated case step text
     must not contain unsubstituted ``{UPPER_SNAKE}`` tokens such as
     ``{FAST_TIMEOUT}`` (real incident: NameError at runtime).
  4. hint_action_alignment (standardize LLM boundary): for each standardized
     case, the number of intent hints must equal the number of steps/actions
     (real incident: LLM batch response position-index trust caused
     hint-action misalignment — see batch_standardizer batch prompt rules).
  5. resolved_url_preserved (standardize boundary): resolved_url values present
     in generated_cases_v2.json BEFORE standardize must be identical AFTER
     (real incident: overwritten during standardize).
  6. template_fingerprint_present (precheck boundary): precheck_results.json
     must carry a non-empty ``verify_template_fingerprint`` stamp so the
     --from-stage gate can detect stale precheck verdicts (real incident:
     fingerprint mismatch → stale precheck cache).

A8 additions (2026-09-07, c740 batch — appended per the architect-review
revision "no second spec": the new violations join THIS contract gate instead
of a new one; see notes/dealforce/harness/_fail_issues_summary_and_reflection.md
§5 A8):

  7. role_assignment (import_postprocess): every case must carry a non-empty
     role/RoleId (warning — the generator does not yet emit case["role"],
     action item A6) and that role must exist in the target environment's
     AgentAccountSecret role domain (error — per-hit severity escalation;
     c740 incident: 980/988 RoleId NULL, Dictionary write cases executed by a
     read-only account → 403). The role domain comes from
     ``context["agent_account_roles"]`` or the optional
     ``<output_dir>/agent_account_roles.json`` dump; when the domain is
     unknown the membership half honestly skips (same policy as
     resolved_url_preserved without an upstream snapshot).
  8. fill_value_membership (case_generator): a fill value targeting a
     constrained control (select/combobox) must be a member of that page's
     option census (error; c740 incident: the generator filled
     ``AutoTest-<ts>`` into the NewDeal select/combobox controls — a value no
     option list contains). The census maps page_name → {control label →
     allowed options} and comes from ``context["option_census"]`` or the
     optional ``<output_dir>/options_census.json`` artifact (action item A3);
     until a census exists the check cannot falsify anything and skips.
  9. drift_baseline_freshness (ui_drift_detect): the drift report must carry
     (a) a source-vs-live cross-validation field and (b) baseline freshness
     fields (warning; c740 incident: 0 cases marked drifted while the live UI
     had changed — the census-vs-census diff baseline was itself stale, R3).
     Warning until drift_detector lands the source-vs-live pass (action item
     A5).

Generic per-stage checks: artifact parses as JSON, required top-level fields
present, promised collections non-empty, label fields unicode-safe (no
mojibake U+FFFD, no whitespace-only labels).

Incremental runs: when a stage was skipped, its artifact was not produced this
run — the check logs ``contract check skipped (artifact not produced this
run)`` and does NOT fail.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

__all__ = [
    "Rule",
    "CONTRACTS",
    "STAGE_ARTIFACTS",
    "validate_stage_output",
    "run_boundary_checks",
    "write_contract_violations",
    "resolve_artifact_path",
]

# Unsubstituted template placeholder, e.g. {FAST_TIMEOUT}, {LOAD_TIMEOUT},
# {NAV_TIMEOUT} (historical incident: NameError at runtime).
PLACEHOLDER_RE = re.compile(r"\{[A-Z_]{2,}\}")

# Any char above ASCII 127 (emoji, CJK) counts as a non-ASCII label.
_NON_ASCII = lambda ch: ord(ch) > 127  # noqa: E731

REPLACEMENT_CHAR = "\ufffd"  # mojibake marker

# Stage → canonical output artifact path, relative to the project harness
# output dir (notes/<project>/harness). Verified against run_pipeline.py:
#   runtime_census   → runtime_dom_inventory.json          (Stage 2)
#   semantic_builder → semantic_layer_bundle/intent_hints.json (Stage 3)
#   semantic_finalize→ semantic_layer_manifest.json        (Stage 4)
#   ontology_audit   → ontology_freshness_report.json      (P2-A gate)
#   case_generator   → generated_cases_v2.json             (Stage 5)
#   standardize      → generated_cases_v2_standardized.json (Task 14)
#   resolver         → generated_cases_v2_resolved.json    (Task 14)
#   validation       → dry_run_report.json / case_semantic_audit.json
#   precheck         → precheck_results.json               (Stage 7.5)
STAGE_ARTIFACTS: Dict[str, str] = {
    "source_probe": "element_registry.json",
    "entity_classification": "entity_classification.json",
    "stage_1_6_cq_quality_assurance": "cq_inventory.json",
    "runtime_census": "runtime_dom_inventory.json",
    "semantic_builder": "semantic_layer_bundle/intent_hints.json",
    "semantic_finalize": "semantic_layer_manifest.json",
    "ontology_audit": "ontology_freshness_report.json",
    "case_generator": "generated_cases_v2.json",
    "scenario_coverage_check": "generated_cases_v2.json",
    "standardize": "generated_cases_v2_standardized.json",
    "resolver": "generated_cases_v2_resolved.json",
    "whole_case_validation": "whole_case_validation_report.json",
    "validation": "dry_run_report.json",
    "capabilitygap_processing": "capabilitygap_resolution_report.json",
    "precheck": "precheck_results.json",
    "import_postprocess": "generated_cases_v2_resolved.json",
    "ui_drift_detect": "ui_drift_detection_report.json",
    # auto_execute: DB-only stage (enqueues imported cases) — no file artifact.
}

# Stages whose chained-case file may legitimately be one of several names
# depending on which upstream stages ran (incremental --from-stage runs).
_ARTIFACT_CANDIDATES: Dict[str, Tuple[str, ...]] = {
    "import_postprocess": (
        "generated_cases_v2_resolved.json",
        "generated_cases_v2_standardized.json",
        "generated_cases_v2.json",
    ),
}

# Required top-level fields keyed by artifact basename (only shapes verified
# against the writers are enforced — no JSON-schema guessing).
REQUIRED_FIELDS: Dict[str, Tuple[str, ...]] = {
    "generated_cases_v2.json": ("cases",),
    "generated_cases_v2_standardized.json": ("cases",),
    "generated_cases_v2_resolved.json": ("cases",),
    "precheck_results.json": ("results", "summary"),
    "runtime_dom_inventory.json": ("pages",),
}

# Collections that must be non-empty when the artifact was produced this run.
# (stage → collection key). census "pages" is exempt when the inventory is a
# recorded skip (skipped=true).
NON_EMPTY_COLLECTIONS: Dict[str, Tuple[str, ...]] = {
    "case_generator": ("cases",),
    "scenario_coverage_check": ("cases",),
    "standardize": ("cases",),
    "resolver": ("cases",),
    "import_postprocess": ("cases",),
    "precheck": ("results",),
    "runtime_census": ("pages",),
}


@dataclass(frozen=True)
class Rule:
    """One declarative inter-stage contract rule."""

    id: str
    description: str
    severity: str  # "error" (aborts the pipeline) | "warning" (logged only)
    check_fn: Callable[[Any, Path, Dict[str, Any]], List[Dict[str, Any]]]


def _violation(
    stage: str,
    rule_id: str,
    artifact: str,
    field_or_location: str,
    detail: str,
    upstream_hint: str = "",
) -> Dict[str, Any]:
    """Build a violation dict (fixed shape, actionable detail)."""
    return {
        "stage": stage,
        "rule_id": rule_id,
        "artifact": artifact,
        "field_or_location": field_or_location,
        "detail": detail,
        "upstream_hint": upstream_hint,
    }


# ── Small extraction helpers ────────────────────────────────────────────────


def _load_json(path: Path) -> Optional[Any]:
    """Load a JSON artifact; return None when unreadable."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError, ValueError) as exc:
        logger.debug("[Contracts] failed to load %s: %s", path, exc)
        return None


def _iter_label_values(obj: Any) -> List[str]:
    """Recursively collect all string values stored under a "label" key.

    Works across artifact shapes (census element records, intent_hint.target
    dicts, nav/menu entries) without hardcoding one schema.
    """
    out: List[str] = []
    stack = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            for k, v in cur.items():
                if k == "label" and isinstance(v, str):
                    out.append(v)
                elif isinstance(v, (dict, list)):
                    stack.append(v)
        elif isinstance(cur, list):
            stack.extend(v for v in cur if isinstance(v, (dict, list)))
    return out


def _iter_string_leaves(obj: Any, path: str = "") -> List[Tuple[str, str]]:
    """Recursively yield (json_path, string_value) for every string leaf."""
    out: List[Tuple[str, str]] = []
    stack = [(obj, path)]
    while stack:
        cur, cur_path = stack.pop()
        if isinstance(cur, dict):
            for k, v in cur.items():
                stack.append((v, f"{cur_path}.{k}" if cur_path else str(k)))
        elif isinstance(cur, list):
            for i, v in enumerate(cur):
                stack.append((v, f"{cur_path}[{i}]"))
        elif isinstance(cur, str):
            out.append((cur_path or "<root>", cur))
    return out


def _iter_case_steps(artifact_data: Any) -> List[Tuple[Dict[str, Any], List[Any]]]:
    """Yield (case, steps) pairs from a chained-case artifact.

    Accepts ``{"cases": [...]}`` (the writer payload) or a bare list of cases.
    """
    cases: List[Any] = []
    if isinstance(artifact_data, dict):
        raw = artifact_data.get("cases")
        if isinstance(raw, list):
            cases = raw
    elif isinstance(artifact_data, list):
        cases = artifact_data
    out: List[Tuple[Dict[str, Any], List[Any]]] = []
    for case in cases:
        if not isinstance(case, dict):
            continue
        steps = case.get("steps")
        out.append((case, steps if isinstance(steps, list) else []))
    return out


def _non_ascii_count(labels: List[str]) -> int:
    return sum(1 for lbl in labels if any(_NON_ASCII(c) for c in lbl))


def _collect_resolved_urls(steps: List[Any]) -> Dict[Tuple[int, str], str]:
    """Map (step_index, location) → resolved_url for one case's steps.

    Location is where the value lives: "step", "intent_hint" or
    "intent_hint.target" (the three shapes used by the chained files /
    IntentResolver).
    """
    found: Dict[Tuple[int, str], str] = {}
    for idx, step in enumerate(steps):
        if not isinstance(step, dict):
            continue
        hint = step.get("intent_hint")
        containers = (
            ("step", step),
            ("intent_hint", hint if isinstance(hint, dict) else None),
            (
                "intent_hint.target",
                hint.get("target") if isinstance(hint, dict) else None,
            ),
        )
        for loc, container in containers:
            if isinstance(container, dict):
                url = container.get("resolved_url")
                if isinstance(url, str) and url.strip():
                    found[(idx, loc)] = url
    return found


# ── Rule check functions ────────────────────────────────────────────────────
# Signature per contract: check_fn(artifact_data, artifact_path, context)
# → list of violation dicts.


def _check_unicode_label_conservation(
    artifact_data: Any, artifact_path: Path, context: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """Rule 1: census non-ASCII labels must be conserved in semantic output."""
    if context.get("unicode_label_override"):
        return []  # consciously overridden
    output_dir = context.get("output_dir")
    census_rel = STAGE_ARTIFACTS.get("runtime_census", "")
    census_path = Path(output_dir) / census_rel if output_dir else None
    if not census_path or not census_path.exists():
        # Census skipped this run (incremental) → nothing to conserve.
        return []
    census = _load_json(census_path)
    if census is None:
        return []  # census artifact unreadable — not this boundary's bug
    census_n = _non_ascii_count(_iter_label_values(census))
    semantic_n = _non_ascii_count(_iter_label_values(artifact_data))
    if semantic_n >= census_n:
        return []
    return [
        _violation(
            stage="semantic_builder",
            rule_id="unicode_label_conservation",
            artifact=str(artifact_path),
            field_or_location="non_ascii_label_count",
            detail=(
                f"census had {census_n} non-ASCII labels, semantic output has "
                f"{semantic_n} (dropped {census_n - semantic_n}) — emoji/"
                f"non-ASCII menu labels were likely ASCII-filtered between "
                f"runtime_census and semantic_builder (historical incident: "
                f"12/14 nav tabs lost)"
            ),
            upstream_hint=(
                "check intent_extractor / static_probe ASCII filtering; if the "
                "drop is intentional set context['unicode_label_override']=True"
            ),
        )
    ]


def _check_assertion_object(
    assertion: Any, location: str, artifact: str
) -> List[Dict[str, Any]]:
    """An assertion that declares 'operator' must keep its 'expected' key.

    Falsy ``expected: false`` is a legitimate assertion value (e.g.
    ``{"operator": "visible", "expected": false}``) and must never be
    stripped ("expected:false stripped" incident).
    """
    if assertion is None:
        return []
    if not isinstance(assertion, dict) or not assertion:
        return [
            _violation(
                stage="import_postprocess",
                rule_id="intent_hints_required_fields",
                artifact=artifact,
                field_or_location=f"{location}.assertion",
                detail=(
                    "assertion must be a non-empty object — C# runtime reads "
                    "verify semantics from it"
                ),
            )
        ]
    if "operator" in assertion and "expected" not in assertion:
        return [
            _violation(
                stage="import_postprocess",
                rule_id="intent_hints_required_fields",
                artifact=artifact,
                field_or_location=f"{location}.assertion.expected",
                detail=(
                    f"'expected' key stripped from assertion {assertion!r} — "
                    f"an assertion with an operator must keep its 'expected' "
                    f"key (falsy expected:false is legitimate; historical "
                    f"'expected:false stripped' incident)"
                ),
            )
        ]
    return []


def _check_intent_hints_required_fields(
    artifact_data: Any, artifact_path: Path, context: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """Rule 2: intent_hints written for C# consumption keep business fields."""
    violations: List[Dict[str, Any]] = []
    artifact = str(artifact_path)
    for case, steps in _iter_case_steps(artifact_data):
        case_name = str(case.get("case_name", "") or "<unnamed>")
        for idx, step in enumerate(steps):
            if not isinstance(step, dict):
                continue
            hint = step.get("intent_hint")
            if not isinstance(hint, dict) or not hint:
                continue  # legacy steps without hints are not this rule's scope
            loc = f"{case_name}.step[{step.get('step_no', idx)}].intent_hint"
            action = hint.get("action")
            if not (isinstance(action, str) and action.strip()):
                violations.append(
                    _violation(
                        stage="import_postprocess",
                        rule_id="intent_hints_required_fields",
                        artifact=artifact,
                        field_or_location=f"{loc}.action",
                        detail=(
                            f"intent_hint.action is missing/empty (got "
                            f"{action!r}) — C# IntentHintEntry.Action routes "
                            f"the step at runtime and must be non-empty"
                        ),
                    )
                )
            violations.extend(
                _check_assertion_object(
                    hint.get("assertion"), loc, artifact
                )
            )
            step_assertion = step.get("assertion")
            if isinstance(step_assertion, dict):
                violations.extend(
                    _check_assertion_object(
                        step_assertion, f"{case_name}.step[{step.get('step_no', idx)}]",
                        artifact,
                    )
                )
            # Step-level assertion content must survive into the hint.
            has_trace = bool(
                (isinstance(hint.get("assertion"), dict) and hint["assertion"])
                or hint.get("expectation")
                or hint.get("expected")
            )
            # NOTE: "step has expected text but hint carries no assertion
            # trace" is NOT an error — see _check_hint_expectation_trace
            # (warning rule). Severity calibrated 2026-09-07 from the first
            # live full-volume run: 876/876 expectation-bearing steps have
            # hint-level traces absent, by design — the C# runtime infers
            # verify semantics from the step's expected text
            # (verify_intent._infer_assertion_from_expectation), and the
            # imported IntentHints shape ({StepNo, Action, Target,
            # LlmFallbackEligible, Source}) never carries assertion.
            # ERROR stays reserved for the actual incident class: an EXPLICIT
            # step-level assertion object that failed to survive into the hint.
            if isinstance(step.get("assertion"), dict) and not has_trace:
                violations.append(
                    _violation(
                        stage="import_postprocess",
                        rule_id="intent_hints_required_fields",
                        artifact=artifact,
                        field_or_location=f"{loc}",
                        detail=(
                            f"step carries an explicit assertion object but "
                            f"intent_hint carries no assertion/expectation "
                            f"trace — explicit assertion data was stripped at "
                            f"the import boundary ('expected:false stripped' "
                            f"incident)"
                        ),
                    )
                )
    return violations


def _check_hint_expectation_trace(
    artifact_data: Any, artifact_path: Path, context: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """Informational rule: expectation text kept only at step level.

    The healthy pipeline shape keeps expectation TEXT on the step and lets the
    C# runtime infer the assertion (verify_intent fallback). A missing hint
    trace is therefore informational only — surfaced so that silent hint
    semantic loss stays visible without blocking imports.
    """
    violations: List[Dict[str, Any]] = []
    artifact = str(artifact_path)
    for case, steps in _iter_case_steps(artifact_data):
        case_name = str(case.get("case_name", "") or "<unnamed>")
        for idx, step in enumerate(steps):
            if not isinstance(step, dict):
                continue
            hint = step.get("intent_hint")
            if not isinstance(hint, dict) or not hint:
                continue
            if isinstance(step.get("assertion"), dict):
                continue  # explicit assertion handled by the error rule above
            loc = f"{case_name}.step[{step.get('step_no', idx)}].intent_hint"
            step_expected = step.get("expectation", "") or step.get("expected", "")
            has_trace = bool(
                (isinstance(hint.get("assertion"), dict) and hint["assertion"])
                or hint.get("expectation")
                or hint.get("expected")
            )
            if (
                isinstance(step_expected, str)
                and step_expected.strip()
                and not has_trace
            ):
                violations.append(
                    _violation(
                        stage="import_postprocess",
                        rule_id="hint_expectation_trace",
                        artifact=artifact,
                        field_or_location=f"{loc}",
                        detail=(
                            f"step defines expectation/expected "
                            f"{ascii(step_expected)} but intent_hint carries no "
                            f"assertion/expectation content — informational: "
                            f"runtime infers the assertion from the step's "
                            f"expected text (verify_intent fallback)"
                        ),
                    )
                )
    return violations


def _check_no_placeholder_residue(
    artifact_data: Any, artifact_path: Path, context: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """Rule 3: no unsubstituted {UPPER_SNAKE} tokens in case step text."""
    violations: List[Dict[str, Any]] = []
    artifact = str(artifact_path)
    for case, steps in _iter_case_steps(artifact_data):
        case_name = str(case.get("case_name", "") or "<unnamed>")
        for idx, step in enumerate(steps):
            if not isinstance(step, dict):
                continue
            seen_tokens: set = set()
            for leaf_path, value in _iter_string_leaves(step):
                for match in PLACEHOLDER_RE.finditer(value):
                    token = match.group(0)
                    if token in seen_tokens:
                        continue
                    seen_tokens.add(token)
                    violations.append(
                        _violation(
                            stage="resolver",
                            rule_id="no_placeholder_residue",
                            artifact=artifact,
                            field_or_location=(
                                f"{case_name}.step[{step.get('step_no', idx)}]"
                                f".{leaf_path}"
                            ),
                            detail=(
                                f"unsubstituted placeholder {token} in step "
                                f"text {ascii(value[:120])} — template "
                                f"placeholder substitution failed (historical "
                                f"incident: NameError at runtime)"
                            ),
                            upstream_hint=(
                                "check case_generator/DNA handshake placeholder "
                                "substitution upstream of resolver"
                            ),
                        )
                    )
    return violations


def _check_hint_action_alignment(
    artifact_data: Any, artifact_path: Path, context: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """Rule 4: per case, intent-hint count must equal step/action count."""
    violations: List[Dict[str, Any]] = []
    artifact = str(artifact_path)
    for case, steps in _iter_case_steps(artifact_data):
        case_name = str(case.get("case_name", "") or "<unnamed>")
        real_steps = [s for s in steps if isinstance(s, dict)]
        hints = sum(
            1
            for s in real_steps
            if isinstance(s.get("intent_hint"), dict) and s.get("intent_hint")
        )
        if hints != len(real_steps):
            violations.append(
                _violation(
                    stage="standardize",
                    rule_id="hint_action_alignment",
                    artifact=artifact,
                    field_or_location=f"case '{case_name}'",
                    detail=(
                        f"{len(real_steps)} steps/actions but {hints} intent "
                        f"hints — LLM batch response position-index trust "
                        f"misaligned hints with actions (historical incident)"
                    ),
                    upstream_hint=(
                        "re-run standardize for this case; batch_standardizer "
                        "must attach exactly one IntentHint per input step"
                    ),
                )
            )
    return violations


def _check_resolved_url_preserved(
    artifact_data: Any, artifact_path: Path, context: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """Rule 5: resolved_url present before standardize must survive it."""
    output_dir = context.get("output_dir")
    before_path = Path(output_dir) / "generated_cases_v2.json" if output_dir else None
    if not before_path or not before_path.exists():
        return []  # no upstream snapshot → nothing to compare against
    before = _load_json(before_path)
    if not isinstance(before, dict):
        return []
    before_map: Dict[str, Dict[Tuple[int, str], str]] = {}
    for case, steps in _iter_case_steps(before):
        urls = _collect_resolved_urls(steps)
        if urls:
            before_map[str(case.get("case_name", "") or "<unnamed>")] = urls
    if not before_map:
        return []
    after_index: Dict[str, List[Any]] = {}
    for case, steps in _iter_case_steps(artifact_data):
        after_index[str(case.get("case_name", "") or "<unnamed>")] = steps
    violations: List[Dict[str, Any]] = []
    artifact = str(artifact_path)
    for case_name, step_urls in before_map.items():
        after_steps = after_index.get(case_name)
        if after_steps is None:
            violations.append(
                _violation(
                    stage="standardize",
                    rule_id="resolved_url_preserved",
                    artifact=artifact,
                    field_or_location=f"case '{case_name}'",
                    detail=(
                        f"case had resolved_url values before standardize "
                        f"({sorted(loc for _, loc in step_urls)}) but the case "
                        f"is MISSING from the standardized output — "
                        f"standardize dropped it (historical incident: "
                        f"resolved_url overwritten/dropped during standardize)"
                    ),
                )
            )
            continue
        for (step_idx, loc), url in step_urls.items():
            after_step = (
                after_steps[step_idx]
                if isinstance(after_steps, list) and step_idx < len(after_steps)
                else None
            )
            if not isinstance(after_step, dict):
                violations.append(
                    _violation(
                        stage="standardize",
                        rule_id="resolved_url_preserved",
                        artifact=artifact,
                        field_or_location=f"case '{case_name}'.step[{step_idx}]",
                        detail=(
                            f"step with resolved_url {ascii(url)} present before "
                            f"standardize is MISSING after standardize"
                        ),
                    )
                )
                continue
            hint = after_step.get("intent_hint")
            containers = {
                "step": after_step,
                "intent_hint": hint if isinstance(hint, dict) else None,
                "intent_hint.target": hint.get("target")
                if isinstance(hint, dict)
                else None,
            }
            after_val = containers.get(loc, {}).get("resolved_url")  # type: ignore[union-attr]
            if after_val != url:
                violations.append(
                    _violation(
                        stage="standardize",
                        rule_id="resolved_url_preserved",
                        artifact=artifact,
                        field_or_location=(
                            f"case '{case_name}'.step[{step_idx}].{loc}"
                            f".resolved_url"
                        ),
                        detail=(
                            f"resolved_url {ascii(url)} present before "
                            f"standardize was overwritten to {ascii(after_val)} "
                            f"(historical incident: resolved_url overwritten "
                            f"during standardize)"
                        ),
                    )
                )
    return violations


def _check_template_fingerprint_present(
    artifact_data: Any, artifact_path: Path, context: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """Rule 6: precheck output must carry a non-empty template fingerprint."""
    if not isinstance(artifact_data, dict):
        return []
    fp = artifact_data.get("verify_template_fingerprint")
    if isinstance(fp, str) and fp.strip():
        return []
    return [
        _violation(
            stage="precheck",
            rule_id="template_fingerprint_present",
            artifact=str(artifact_path),
            field_or_location="verify_template_fingerprint",
            detail=(
                f"precheck_results.json carries no verify_template_fingerprint "
                f"(got {fp!r}) — a fingerprint mismatch cannot be detected, so "
                f"--from-stage may reuse STALE precheck verdicts (historical "
                f"incident: fingerprint mismatch → stale precheck cache)"
            ),
            upstream_hint=(
                "re-run precheck so runtime_executability_precheck._write_results "
                "stamps get_verify_template_fingerprint()"
            ),
        )
    ]


# ── A8 additions (2026-09-07, c740 batch) ───────────────────────────────────


def _case_role(case: Dict[str, Any]) -> str:
    """Extract a case's persona role (``case["role"]``; DB column RoleId)."""
    for key in ("role", "RoleId", "role_id"):
        val = case.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _normalize_role_domain(roles: Any) -> Optional[Set[str]]:
    """Normalize the AgentAccountSecret role domain to casefolded names.

    Accepts a list/tuple/set of role strings or of account dicts carrying a
    ``RoleId``/``role`` key. Returns None for anything else (domain UNKNOWN —
    membership cannot be falsified).
    """
    if not isinstance(roles, (list, tuple, set)):
        return None
    out: Set[str] = set()
    for item in roles:
        if isinstance(item, dict):
            for key in ("RoleId", "role", "Role", "role_id", "name"):
                v = item.get(key)
                if isinstance(v, str) and v.strip():
                    out.add(v.strip().casefold())
                    break
        elif isinstance(item, str) and item.strip():
            out.add(item.strip().casefold())
    return out or None


def _load_agent_account_roles(context: Dict[str, Any]) -> Optional[Set[str]]:
    """Resolve the target environment's AgentAccountSecret role domain.

    Sources (first hit wins): ``context["agent_account_roles"]`` — injected by
    the caller when the domain was probed this run — or the optional
    ``<output_dir>/agent_account_roles.json`` dump (flat role list or
    ``{"roles": [...]}``). Returns None when the domain is UNKNOWN: the
    membership half honestly skips (same policy as resolved_url_preserved
    without an upstream snapshot).
    """
    roles = context.get("agent_account_roles")
    if roles is None:
        output_dir = context.get("output_dir")
        artifact = (
            Path(output_dir) / "agent_account_roles.json" if output_dir else None
        )
        payload = _load_json(artifact) if artifact else None
        if isinstance(payload, list):
            roles = payload
        elif isinstance(payload, dict):
            roles = payload.get("roles")
    return _normalize_role_domain(roles)


def _check_role_assignment(
    artifact_data: Any, artifact_path: Path, context: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """A8 rule 7: case role/RoleId non-empty AND within the account domain.

    Per-hit severity: warning when the role is missing (the generator does not
    yet emit case["role"] — action item A6; must not block), error when a role
    is filled but NOT in the environment's AgentAccountSecret role domain
    (backend priority-2 role→account selection can never engage → the case
    silently runs under the default account; c740 incident: Dictionary write
    cases executed by a read-only account → 403). Comparison is
    case-insensitive here — note the C# side relies on DB collation (review
    finding #7).
    """
    violations: List[Dict[str, Any]] = []
    artifact = str(artifact_path)
    role_domain = _load_agent_account_roles(context)
    for case, _steps in _iter_case_steps(artifact_data):
        case_name = str(case.get("case_name", "") or "<unnamed>")
        role = _case_role(case)
        if not role:
            violations.append(
                _violation(
                    stage="import_postprocess",
                    rule_id="role_assignment",
                    artifact=artifact,
                    field_or_location=f"case '{case_name}'.role",
                    detail=(
                        "case carries no role/RoleId — backend priority-2 "
                        "role→account selection cannot engage and LoginMutex "
                        "groups every case onto one account (c740 incident: "
                        "980/988 RoleId NULL); warning until the generator "
                        "emits case['role'] (action item A6)"
                    ),
                    upstream_hint=(
                        "make case_generator topics emit case['role'] per the "
                        "operation-type→minimum-role mapping (write=SuperAdmin, "
                        "read-only verify=Admin)"
                    ),
                )
            )
            continue
        if role_domain is None:
            continue  # domain unknown — membership cannot be falsified
        if role.casefold() not in role_domain:
            violations.append(
                {
                    **_violation(
                        stage="import_postprocess",
                        rule_id="role_assignment",
                        artifact=artifact,
                        field_or_location=f"case '{case_name}'.role",
                        detail=(
                            f"role {ascii(role)} is NOT in the target "
                            f"environment's AgentAccountSecret role domain "
                            f"{sorted(role_domain)} — AgentAccountSecretService "
                            f"priority-2 match can never hit, so the case "
                            f"silently degrades to the default account "
                            f"(c740 incident: write cases under a read-only "
                            f"account → 403)"
                        ),
                        upstream_hint=(
                            "fix the topic's role value (operation-type→"
                            "minimum-role mapping, action item A6) or provision "
                            "the role in the environment's account domain"
                        ),
                    ),
                    # Per-hit severity escalation: membership violation is
                    # error-severity even though the rule's base is warning.
                    "severity": "error",
                }
            )
    return violations


def _fill_fields(hint: Dict[str, Any]) -> Tuple[str, str]:
    """Extract (label, value) from a fill intent hint.

    Handles both hint shapes found in the chained artifacts:
      generator → {"action": "fill", "target": {"type", "label"}, "value"}
      resolved  → {"action": "fill", "target_type", "label", "value"}
    """
    target = hint.get("target") if isinstance(hint.get("target"), dict) else {}
    label = str(target.get("label") or hint.get("label") or "")
    value = hint.get("value")
    if value is None and isinstance(target, dict):
        value = target.get("value")
    return label, "" if value is None else str(value)


def _load_option_census(context: Dict[str, Any]) -> Dict[str, Any]:
    """Resolve the page option census (page_name → {label → allowed options}).

    Sources (first hit wins): ``context["option_census"]``, the optional
    ``<output_dir>/options_census.json`` artifact, then the static per-project
    census shipped in ``_00_config/options_census.<project>.json`` (action
    item A3 — the generator draws constrained values from the SAME file via
    ``options_census.pick_option_value``, so the membership check validates
    against exactly what the generator emits). A ``pages``-wrapped payload
    (runtime census shape) is unwrapped.
    """
    census = context.get("option_census")
    if census is None:
        output_dir = context.get("output_dir")
        artifact = Path(output_dir) / "options_census.json" if output_dir else None
        census = _load_json(artifact) if artifact else None
    if census is None:
        try:
            from semantic_harness._00_config.nav_menu_config import (
                get_current_project,
            )
            from semantic_harness._00_config.options_census import (
                option_census_path,
            )
            _static = option_census_path(get_current_project())
            census = _load_json(_static) if _static.exists() else None
        except Exception as exc:
            logger.debug("[Contracts] static option census unavailable: %s", exc)
    if isinstance(census, dict) and isinstance(census.get("pages"), dict):
        census = census["pages"]
    return census if isinstance(census, dict) else {}


def _option_values(allowed: Any) -> Set[str]:
    """Normalize a census option entry (strings or {label, value} dicts)."""
    values: Set[str] = set()
    items = allowed if isinstance(allowed, (list, tuple, set)) else [allowed]
    for item in items:
        if isinstance(item, dict):
            for key in ("label", "value", "name"):
                v = item.get(key)
                if isinstance(v, str) and v.strip():
                    values.add(v.strip())
        elif isinstance(item, str) and item.strip():
            values.add(item.strip())
    return values


def _check_fill_value_membership(
    artifact_data: Any, artifact_path: Path, context: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """A8 rule 8: a fill value for a constrained control must be a census option.

    The page option census enumerates the constrained (select/combobox)
    controls per page: page_name → {control label → allowed options}. A fill/
    select step whose control label has a census entry must carry a value from
    that option list — an unconstrained value survives as a silent no-op or a
    mis-fill at runtime (c740 incident: the generator filled ``AutoTest-<ts>``
    into the NewDeal Modality/Geography/Tier/Source selects — no option list
    contains it). Unfilled labels, empty values and controls the census does
    not constrain are skipped (cannot falsify).
    """
    census = _load_option_census(context)
    if not census:
        return []  # no option census this run → nothing to falsify
    violations: List[Dict[str, Any]] = []
    artifact = str(artifact_path)
    for case, steps in _iter_case_steps(artifact_data):
        case_name = str(case.get("case_name", "") or "<unnamed>")
        page = str(case.get("page_name") or case.get("page") or "")
        page_census = census.get(page)
        if not isinstance(page_census, dict):
            continue  # census does not cover this page
        for idx, step in enumerate(steps):
            if not isinstance(step, dict):
                continue
            hint = step.get("intent_hint")
            if not isinstance(hint, dict):
                continue
            if str(hint.get("action") or "").strip().casefold() not in (
                "fill",
                "select",
            ):
                continue
            label, value = _fill_fields(hint)
            if not label.strip() or not value.strip():
                continue
            allowed = _option_values(page_census.get(label))
            if not allowed:
                continue  # census does not constrain this control
            if value.strip() not in allowed:
                violations.append(
                    _violation(
                        stage="case_generator",
                        rule_id="fill_value_membership",
                        artifact=artifact,
                        field_or_location=(
                            f"case '{case_name}'"
                            f".step[{step.get('step_no', idx)}].intent_hint.value"
                        ),
                        detail=(
                            f"fill value {ascii(value)} for constrained control "
                            f"{ascii(label)} on page '{page}' is NOT in the "
                            f"page option census {sorted(allowed)} — the "
                            f"executor cannot select it (c740 incident: "
                            f"AutoTest-<ts> filled into select/combobox "
                            f"controls)"
                        ),
                        upstream_hint=(
                            "make case_generator draw constrained values from "
                            "the page option census (action item A3)"
                        ),
                    )
                )
    return violations


# Fields accepted as proof of the R3 self-checks (drift_detector must emit
# them; action item A5 pending — the rule warns until the report carries them).
_SOURCE_VS_LIVE_KEYS = (
    "source_vs_live",
    "source_vs_live_check",
    "source_vs_live_checked",
)
_BASELINE_ID_KEYS = ("baseline_batch_id", "baseline_captured_at")
_BASELINE_FRESHNESS_KEYS = ("baseline_fresh", "baseline_age_batches")


def _field_present(value: Any) -> bool:
    """True when a report field carries evidence (0 is meaningful freshness)."""
    if value is None or value is False:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, dict, tuple, set)):
        return len(value) > 0
    return True


def _check_drift_baseline_freshness(
    artifact_data: Any, artifact_path: Path, context: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """A8 rule 9: the drift report must self-verify its comparison baseline.

    The drift detector's only comparison axis was census-vs-census history,
    and the baseline itself had already drifted — 988 cases stayed ``clean``
    while the live UI had changed; 142 drifted cases surfaced only through a
    one-off manual pass (R3: the baseline needs to be monitored too). The
    report must therefore carry (a) a source-vs-live cross-validation field
    and (b) baseline freshness evidence (which census batch the diff baseline
    is + how fresh it is). Warning severity — a standing reminder until
    drift_detector lands the source-vs-live pass (action item A5).
    """
    if not isinstance(artifact_data, dict):
        return []
    violations: List[Dict[str, Any]] = []
    artifact = str(artifact_path)
    if not any(
        _field_present(artifact_data.get(k)) for k in _SOURCE_VS_LIVE_KEYS
    ):
        violations.append(
            _violation(
                stage="ui_drift_detect",
                rule_id="drift_baseline_freshness",
                artifact=artifact,
                field_or_location="source_vs_live",
                detail=(
                    "drift report carries no source-vs-live cross-validation "
                    "field — the census-vs-census diff trusts a baseline that "
                    "may itself be stale (c740 incident: 0 cases marked "
                    "drifted while the live UI had changed); expected one of "
                    f"{list(_SOURCE_VS_LIVE_KEYS)}"
                ),
                upstream_hint=(
                    "integrate drift_detector's source-vs-live pass (action "
                    "item A5) so every report proves its baseline against the "
                    "current live UI"
                ),
            )
        )
    has_baseline_id = any(
        _field_present(artifact_data.get(k)) for k in _BASELINE_ID_KEYS
    )
    has_freshness = any(
        _field_present(artifact_data.get(k)) for k in _BASELINE_FRESHNESS_KEYS
    )
    if not (has_baseline_id and has_freshness):
        violations.append(
            _violation(
                stage="ui_drift_detect",
                rule_id="drift_baseline_freshness",
                artifact=artifact,
                field_or_location="baseline_freshness",
                detail=(
                    "drift report carries no baseline freshness evidence — "
                    "which census batch the diff baseline refers to and how "
                    f"fresh it is are unknown; expected "
                    f"{list(_BASELINE_ID_KEYS)} plus "
                    f"{list(_BASELINE_FRESHNESS_KEYS)} (a stale baseline makes "
                    f"every subsequent diff silently vacuous)"
                ),
                upstream_hint=(
                    "stamp baseline freshness into ui_drift_detection_report."
                    "json when drift_detector lands the source-vs-live pass "
                    "(action item A5)"
                ),
            )
        )
    return violations


# ── Generic check functions ─────────────────────────────────────────────────


def _check_required_fields(
    artifact_data: Any, artifact_path: Path, context: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """Required top-level fields present (keyed by artifact basename)."""
    required = REQUIRED_FIELDS.get(Path(artifact_path).name)
    if not required or not isinstance(artifact_data, dict):
        return []
    missing = [k for k in required if k not in artifact_data]
    if not missing:
        return []
    return [
        _violation(
            stage=context.get("stage", ""),
            rule_id="required_fields_present",
            artifact=str(artifact_path),
            field_or_location=", ".join(missing),
            detail=(
                f"required top-level field(s) {missing} missing — got "
                f"top-level keys {sorted(artifact_data.keys())[:20]}"
            ),
        )
    ]


def _check_non_empty_collections(
    artifact_data: Any, artifact_path: Path, context: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """Collections must be non-empty where the stage promises output."""
    stage = context.get("stage", "")
    keys = NON_EMPTY_COLLECTIONS.get(stage, ())
    if not keys or not isinstance(artifact_data, dict):
        return []
    if stage == "runtime_census" and artifact_data.get("skipped"):
        return []  # a recorded skip legitimately has no pages
    violations: List[Dict[str, Any]] = []
    for key in keys:
        val = artifact_data.get(key)
        if isinstance(val, (list, dict)) and len(val) == 0:
            violations.append(
                _violation(
                    stage=stage,
                    rule_id="collection_non_empty",
                    artifact=str(artifact_path),
                    field_or_location=key,
                    detail=(
                        f"collection '{key}' is empty but the stage promises "
                        f"output — the stage silently produced nothing"
                    ),
                )
            )
    return violations


def _check_label_unicode_safety(
    artifact_data: Any, artifact_path: Path, context: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """Label fields: no mojibake (U+FFFD), no whitespace-only labels."""
    violations: List[Dict[str, Any]] = []
    for label in _iter_label_values(artifact_data):
        if REPLACEMENT_CHAR in label:
            violations.append(
                _violation(
                    stage=context.get("stage", ""),
                    rule_id="label_unicode_safety",
                    artifact=str(artifact_path),
                    field_or_location="label",
                    detail=(
                        f"label contains mojibake replacement char U+FFFD: "
                        f"{ascii(label)} — encoding was corrupted upstream"
                    ),
                )
            )
        elif label.strip() == "":
            violations.append(
                _violation(
                    stage=context.get("stage", ""),
                    rule_id="label_unicode_safety",
                    artifact=str(artifact_path),
                    field_or_location="label",
                    detail=(
                        f"label is empty after strip ({label!r}) — whitespace-"
                        f"only labels break locator matching"
                    ),
                )
            )
    return violations


# ── Declarative rule registry ───────────────────────────────────────────────

_STAGES_WITH_ARTIFACTS = tuple(STAGE_ARTIFACTS.keys())


def _base_rules(stage: str) -> List[Rule]:
    """Generic rules applied to every stage that produces a file artifact."""
    rules = [
        Rule(
            id="required_fields_present",
            description="required top-level fields present in the artifact",
            severity="error",
            check_fn=_check_required_fields,
        ),
        Rule(
            id="collection_non_empty",
            description="promised collections are non-empty",
            severity="error",
            check_fn=_check_non_empty_collections,
        ),
        Rule(
            id="label_unicode_safety",
            description="label fields have no mojibake / no empty-after-strip",
            severity="warning",
            check_fn=_check_label_unicode_safety,
        ),
    ]
    return rules


CONTRACTS: Dict[str, List[Rule]] = {stage: _base_rules(stage) for stage in _STAGES_WITH_ARTIFACTS}


def _add(stage: str, rule: Rule) -> None:
    CONTRACTS[stage].append(rule)


# Rule 1 — census → semantic_builder boundary
_add("semantic_builder", Rule(
    id="unicode_label_conservation",
    description="non-ASCII census labels are conserved (or consciously "
                "overridden) in semantic builder output",
    severity="error",
    check_fn=_check_unicode_label_conservation,
))
# Rule 2 — import boundary
_add("import_postprocess", Rule(
    id="intent_hints_required_fields",
    description="intent_hints written for C# consumption keep business fields "
                "(action, assertion.expected, explicit step-level assertion "
                "objects)",
    severity="error",
    check_fn=_check_intent_hints_required_fields,
))
_add("import_postprocess", Rule(
    id="hint_expectation_trace",
    description="informational: expectation text kept only at step level "
                "(runtime infers assertion) — visible, never blocking",
    severity="warning",
    check_fn=_check_hint_expectation_trace,
))
# Rule 3 — post-resolver boundary
_add("resolver", Rule(
    id="no_placeholder_residue",
    description="no unsubstituted {UPPER_SNAKE} placeholders in case step text",
    severity="error",
    check_fn=_check_no_placeholder_residue,
))
# Rules 4 + 5 — standardize boundary
_add("standardize", Rule(
    id="hint_action_alignment",
    description="per case, intent-hint count equals step/action count",
    severity="error",
    check_fn=_check_hint_action_alignment,
))
_add("standardize", Rule(
    id="resolved_url_preserved",
    description="resolved_url values present before standardize are identical "
                "after",
    severity="error",
    check_fn=_check_resolved_url_preserved,
))
# Rule 6 — precheck boundary
_add("precheck", Rule(
    id="template_fingerprint_present",
    description="precheck_results.json carries a non-empty "
                "verify_template_fingerprint",
    severity="error",
    check_fn=_check_template_fingerprint_present,
))
# ── A8 additions (2026-09-07, c740 batch — reflection §5 A8, "no second
#    spec" revision: the new violations join this contract gate) ───────────
# A8 rule 7 — import boundary (role → account domain). Base severity warning
# (missing role must not block while the generator does not yet emit
# case["role"]); the check_fn escalates membership misses to error per-hit.
_add("import_postprocess", Rule(
    id="role_assignment",
    description="every case carries a non-empty role/RoleId (warning) and "
                "that role exists in the environment's AgentAccountSecret "
                "role domain (error — per-hit escalation)",
    severity="warning",
    check_fn=_check_role_assignment,
))
# A8 rule 8 — generator boundary (constrained fill values)
_add("case_generator", Rule(
    id="fill_value_membership",
    description="fill values for constrained controls (select/combobox) are "
                "members of that page's option census",
    severity="error",
    check_fn=_check_fill_value_membership,
))
# A8 rule 9 — drift report boundary (R3: the baseline needs monitoring too)
_add("ui_drift_detect", Rule(
    id="drift_baseline_freshness",
    description="drift report carries source-vs-live cross-validation and "
                "baseline freshness fields",
    severity="warning",
    check_fn=_check_drift_baseline_freshness,
))


# ── Public API ──────────────────────────────────────────────────────────────


def resolve_artifact_path(stage: str, output_dir: Any) -> Optional[Path]:
    """Resolve the canonical artifact path for a stage (or None).

    Uses the fallback chain for stages whose artifact name depends on which
    upstream stages ran (e.g. import_postprocess reads resolved →
    standardized → generated chained files).
    """
    if not output_dir:
        return None
    for rel in _ARTIFACT_CANDIDATES.get(stage, (STAGE_ARTIFACTS.get(stage),)):
        if rel and (Path(output_dir) / rel).exists():
            return Path(output_dir) / rel
    return None


def validate_stage_output(
    stage: str,
    artifact_path: Any,
    context: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Validate one stage's output artifact against its contracts.

    Args:
        stage: Stage name (STAGE_ORDER entry).
        artifact_path: Path to the artifact; when falsy, resolved from
            ``context["output_dir"]`` via STAGE_ARTIFACTS.
        context: Optional dict; recognized keys: ``output_dir`` (Path),
            ``unicode_label_override`` (bool).

    Returns:
        List of violation dicts (empty when clean or when the artifact was
        not produced this run, e.g. skipped stage in an incremental run).
    """
    context = dict(context or {})
    if not artifact_path:
        artifact_path = resolve_artifact_path(stage, context.get("output_dir"))
    if not artifact_path:
        logger.info(
            "[Contracts] %s — contract check skipped (artifact not produced "
            "this run)", stage,
        )
        return []
    artifact_path = Path(artifact_path)
    if not artifact_path.exists():
        logger.info(
            "[Contracts] %s — contract check skipped (artifact not produced "
            "this run): %s", stage, artifact_path,
        )
        return []
    context.setdefault("stage", stage)
    try:
        data = json.loads(artifact_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError, ValueError) as exc:
        return [
            _violation(
                stage=stage,
                rule_id="parseable_json",
                artifact=str(artifact_path),
                field_or_location="<file>",
                detail=f"artifact is not valid JSON: {exc}",
            )
        ]
    violations: List[Dict[str, Any]] = []
    for rule in CONTRACTS.get(stage, []):
        try:
            rule_hits = rule.check_fn(data, artifact_path, context)
        except Exception as exc:  # noqa: BLE001 — a broken rule must not crash the pipeline
            logger.warning(
                "[Contracts] rule %s raised on %s (non-blocking): %s",
                rule.id, artifact_path, exc,
            )
            continue
        for hit in rule_hits:
            # A8: a check_fn may escalate an individual hit above the rule's
            # base severity (role_assignment: missing role → warning, role
            # outside the account domain → error). Rules whose hits carry no
            # per-hit severity keep the declared rule severity — existing
            # rules are unaffected.
            hit["severity"] = hit.get("severity") or rule.severity
        violations.extend(rule_hits)
    return violations


def run_boundary_checks(
    stage: str,
    artifact_path: Any,
    context: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Run the contract checks for a stage boundary; log and return violations."""
    violations = validate_stage_output(stage, artifact_path, context)
    if not violations:
        logger.info("[Contracts] %s — boundary checks OK", stage)
        return violations
    errors = [v for v in violations if v.get("severity", "error") != "warning"]
    logger.warning(
        "[Contracts] %s — %d contract violation(s) (%d error-severity)",
        stage, len(violations), len(errors),
    )
    return violations


def write_contract_violations(
    violations: List[Dict[str, Any]], out_path: Any
) -> Path:
    """Write violations to contract_violations.json next to the run artifacts."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": __import__("datetime").datetime.now().isoformat(),
        "violation_count": len(violations),
        "violations": violations,
    }
    out_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return out_path
