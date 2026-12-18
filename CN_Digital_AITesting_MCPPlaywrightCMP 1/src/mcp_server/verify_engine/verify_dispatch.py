"""Shared dispatch helpers for universal verify MCP tools."""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

from ...log import logger
from .verify_executor import build_verify_executor_sample_code
from .verify_intent import is_supported_verify_intent, normalize_verify_intent


def prepare_verify_intent(intent_str: str, expectation: str = "") -> Dict[str, Any]:
    """Parse and normalize intent JSON to VerifyIntent."""
    raw = json.loads(intent_str) if isinstance(intent_str, str) else intent_str
    if raw.get("action") != "verify":
        raw["action"] = "verify"
    return normalize_verify_intent(raw, expectation=expectation or raw.get("expectation", ""))


def _coerce_semantic_snapshot_json(
    intent_str: str, semantic_snapshot: Optional[Any]
) -> str:
    """Serialize semantic_snapshot into a JSON object string for template injection.

    P2-ComponentLayout (Task 13): the verify_runtime template reads
    ``table.component_layout`` from the semantic snapshot to short-circuit
    the empty-headers check in ``_locate_cell``. The snapshot is loaded
    via ``config_loader.get_semantic_snapshot(project)`` where ``project``
    is extracted from the intent JSON (injected by nl_tools_registry at
    line 1469: ``parsed["project"] = effective_project``).

    Accepts a dict, a JSON string, or None. When None, auto-loads from
    config_loader using the project field in the intent. Always returns a
    valid JSON object string (``"{}"`` on any failure) so the template's
    ``_json.loads`` never raises. This keeps the verify pipeline robust
    even when the snapshot can't be loaded — ``_locate_cell`` falls back
    to its original behavior (regression-safe).
    """
    if semantic_snapshot is None:
        # Auto-load from config_loader using the project field in the intent.
        try:
            raw = json.loads(intent_str) if isinstance(intent_str, str) else intent_str
            project = (raw or {}).get("project", "") if isinstance(raw, dict) else ""
            if project:
                try:
                    from ..config_loader import get_semantic_snapshot
                    snap = get_semantic_snapshot(project) or {}
                    return json.dumps(snap, ensure_ascii=False, default=str)
                except Exception as exc:
                    logger.debug(
                        "verify_dispatch: failed to load semantic_snapshot for "
                        "project=%s: %s — falling back to {}",
                        project,
                        exc,
                    )
                    return "{}"
        except Exception as exc:
            logger.debug(
                "verify_dispatch: failed to extract project from intent for "
                "semantic_snapshot load: %s — falling back to {}",
                exc,
            )
            return "{}"
        return "{}"
    if isinstance(semantic_snapshot, str):
        snap = semantic_snapshot.strip()
        if not snap:
            return "{}"
        try:
            parsed = json.loads(snap)
            return snap if isinstance(parsed, dict) else "{}"
        except Exception:
            return "{}"
    if isinstance(semantic_snapshot, dict):
        try:
            return json.dumps(semantic_snapshot, ensure_ascii=False, default=str)
        except Exception:
            return "{}"
    return "{}"


def _coerce_step_variables_json(step_variables: Optional[Any]) -> str:
    """Serialize step_variables into a JSON object string for template injection.

    Accepts a dict, a JSON string, or None. Always returns a valid JSON object
    string (``"{}"`` on any failure) so the template's ``_json.loads`` never
    raises. This keeps the verify pipeline robust even when callers pass
    partial/malformed data — the state_changed assertion will simply report
    SNAPSHOT_NOT_FOUND rather than crashing the whole verify script.
    """
    if step_variables is None:
        return "{}"
    if isinstance(step_variables, str):
        sv = step_variables.strip()
        if not sv:
            return "{}"
        try:
            parsed = json.loads(sv)
            return sv if isinstance(parsed, dict) else "{}"
        except Exception:
            return "{}"
    if isinstance(step_variables, dict):
        try:
            return json.dumps(step_variables, ensure_ascii=False, default=str)
        except Exception:
            return "{}"
    return "{}"


def _resolve_label_degenerate_expected(
    normalized: Dict[str, Any], step_variables: Optional[Any]
) -> None:
    """P-Fix-VerifyExpectedLabelDegenerate (spec: harness-execution-contract-audit-and-p4-failures):

    A verify hint like {"action":"verify","target_type":"input","expected":true}
    carries NO expected value. verify_intent's input-value inference then falls
    back to the first quoted text of the expectation — which for
    "verify 'X' input" is the LABEL X itself. The verify script ends up
    comparing the input's actual runtime value against its own label and
    always fails:

        {"status":"failed","error":"Value mismatch",
         "expected":"Search action / selector / target","actual":"month 13"}

    Evidence: 2026-08-30 16:07 reruns, cases 1013725886060564480 /
    1013725887843143680 / 1013725884290568192 Step4 (Step3 filled the input,
    Step4 verify compared against the label instead of the filled value).

    Fix: when the inferred value assertion's expected EQUALS the semantic
    label (degenerate), resolve the real expected from StepVariables.
    StepExecutor captures each fill as <label-lower-spaces-to-underscores>
    (e.g. "search_action_/_selector_/_target" = "month 13", also mirrored
    as step_N). Only the label-keyed entry is used — it is precise (same
    label = same input); step_N entries are skipped to avoid unrelated
    noise from intervening steps.
    """
    assertion = normalized.get("assertion")
    if not isinstance(assertion, dict):
        return
    if assertion.get("type") != "value":
        return
    expected = assertion.get("expected")
    if not isinstance(expected, str) or not expected.strip():
        return
    sem = ((normalized.get("target") or {}).get("semantic_locator") or {})
    label = (sem.get("label") or "").strip() if isinstance(sem, dict) else ""
    if not label or expected.strip() != label:
        # Expected is a real value (or a different quoted text) — not degenerate.
        return

    # Coerce step_variables (dict or JSON string) into a dict.
    sv: Dict[Any, Any] = {}
    if isinstance(step_variables, dict):
        sv = step_variables
    elif isinstance(step_variables, str) and step_variables.strip():
        try:
            parsed = json.loads(step_variables)
            if isinstance(parsed, dict):
                sv = parsed
        except Exception:
            sv = {}
    if not sv:
        return

    key = label.lower().replace(" ", "_")
    val = sv.get(key)
    if isinstance(val, str) and val.strip():
        assertion["expected"] = val
        logger.info(
            "[VerifyEngine] P-Fix-VerifyExpectedLabelDegenerate: expected was "
            "degenerate (= label '{}'), resolved from StepVariables['{}'] = '{}'",
            label,
            key,
            val,
        )


def build_verify_sample_code(
    intent_str: str,
    expectation: str = "",
    step_variables: Optional[Any] = None,
    semantic_snapshot: Optional[Any] = None,
) -> str:
    """Normalize intent and build Playwright sample_code.

    Args:
        intent_str: VerifyIntent or StructuredIntent JSON string.
        expectation: Optional natural-language expectation.
        step_variables: Optional StepVariables context (P-StateChanged).
            Dict or JSON string. Forwarded to
            ``build_verify_executor_sample_code`` so the ``state_changed``
            assertion can resolve ``step_<N>_snapshot`` entries. Defaults
            to None (empty context) for backward compatibility.
        semantic_snapshot: Optional project semantic snapshot
            (P2-ComponentLayout, Task 13). Dict or JSON string. When None,
            auto-loaded from ``config_loader.get_semantic_snapshot(project)``
            using the ``project`` field in the intent. Forwarded to
            ``build_verify_executor_sample_code`` so ``_locate_cell`` can
            read ``table.component_layout`` and short-circuit the
            empty-headers check for antd split-table layouts.
    """
    normalized = prepare_verify_intent(intent_str, expectation=expectation)
    _resolve_label_degenerate_expected(normalized, step_variables)
    if not is_supported_verify_intent(normalized):
        raise ValueError(
            f"Unsupported assertion type: {(normalized.get('assertion') or {}).get('type')}"
        )
    _assertion_type = (normalized.get("assertion") or {}).get("type", "")
    _context = (normalized.get("target") or {}).get("semantic_locator", {}).get("context", "")
    _label = (normalized.get("target") or {}).get("semantic_locator", {}).get("label", "")
    logger.info(
        f"[VerifyEngine] assertion={_assertion_type} context={_context} label={_label}"
    )
    return build_verify_executor_sample_code(
        json.dumps(normalized, ensure_ascii=False),
        step_variables_json=_coerce_step_variables_json(step_variables),
        semantic_snapshot_json=_coerce_semantic_snapshot_json(intent_str, semantic_snapshot),
    )


def dispatch_verify(
    intent_str: str,
    expectation: str,
    encode_and_upload_fn,
    step_variables: Optional[Any] = None,
    semantic_snapshot: Optional[Any] = None,
) -> Dict[str, Any]:
    """Build verify script and upload via standard MCP pipeline.

    P-VarMemory: 归一化只做一次，避免重复计算。同时记录完整的归一化结果用于调试。
    P-StateChanged: step_variables is forwarded to build_verify_executor_sample_code
    so the state_changed assertion can read step_<N>_snapshot entries.
    P2-ComponentLayout: semantic_snapshot is forwarded (auto-loaded from
    config_loader when None) so _locate_cell can read table.component_layout
    and short-circuit the empty-headers check for antd split-table layouts.
    """
    normalized = prepare_verify_intent(intent_str, expectation=expectation)
    _resolve_label_degenerate_expected(normalized, step_variables)
    if not is_supported_verify_intent(normalized):
        raise ValueError(
            f"Unsupported assertion type: {(normalized.get('assertion') or {}).get('type')}"
        )
    _assertion_type = (normalized.get("assertion") or {}).get("type", "")
    _context = (normalized.get("target") or {}).get("semantic_locator", {}).get("context", "")
    _label = (normalized.get("target") or {}).get("semantic_locator", {}).get("label", "")
    _t_type = (normalized.get("target") or {}).get("type", "")
    _t_value = (normalized.get("target") or {}).get("value", "")
    logger.info(
        f"[VerifyEngine] dispatch assertion={_assertion_type} context={_context} label={_label} target_type={_t_type} value={_t_value}"
    )
    logger.info(f"[VerifyEngine] RAW intent_str (first 500): {intent_str[:500] if intent_str else '(empty)'}")
    sample_code = build_verify_executor_sample_code(
        json.dumps(normalized, ensure_ascii=False),
        step_variables_json=_coerce_step_variables_json(step_variables),
        semantic_snapshot_json=_coerce_semantic_snapshot_json(intent_str, semantic_snapshot),
    )
    return encode_and_upload_fn(
        sample_code,
        "universal_verify_executor",
        {
            "assertion": _assertion_type,
            "context": _context,
        },
    )
