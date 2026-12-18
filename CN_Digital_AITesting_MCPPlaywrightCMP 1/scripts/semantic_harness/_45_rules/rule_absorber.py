"""Rule absorber — grows the rule registry from batch-run failure patterns.

Spec: harness-rule-system-for-executor-governance, Requirements:
- "Rule 吸收来源 — 三类知识沉淀" (从 batch run 失败吸收, 半自动)
- "Batch Run 验证闭环" (代码改完 → 跑 batch run → 检查 → 吸收 rule)

This module implements Task 10 of the harness rule system for executor
governance. After :func:`batch_run_verifier.run_batch_verification` writes
``batch_run_result.json``, :func:`absorb_rules_from_failures` inspects the
failure patterns, finds those that (a) occur >= 3 times and (b) are not
already addressed by an existing rule in the registry, and writes them to
``rule_candidates.json`` as suggested new rules for a developer to confirm and
materialize (spec: "开发者确认后，根据失败模式生成新 rule 文件").

Two convergence helpers complement the absorber:
- :func:`should_trigger_next_round` — failure-rate > 5 % AND round < 3.
- :func:`get_convergence_status` — overall ledger view used to decide when the
  iterate-until-convergent loop may stop (spec: "最多迭代 3 轮",
  "收敛标准：失败率 <= 5 % 或新增 rule <= 0").

The absorber lives at the ``_45_rules`` package root (NOT inside one of the
three layer subdirectories), so it is never scanned by
:func:`rule_registry.load_rules` and cannot accidentally be loaded as a rule.

Usage::

    from semantic_harness._45_rules.rule_absorber import (
        absorb_rules_from_failures,
        should_trigger_next_round,
        get_convergence_status,
    )
    candidates = absorb_rules_from_failures(batch_run_result)
"""
from __future__ import annotations

import json
import logging
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Add scripts/ dir to sys.path so `from semantic_harness...` resolves when this
# file is run directly or via `python -m`.
# parents: [_45_rules, semantic_harness, scripts] → parents[2] = scripts
_SCRIPTS_DIR = Path(__file__).resolve().parents[2]
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from semantic_harness._45_rules.rule_registry import load_rules  # noqa: E402

logger = logging.getLogger(__name__)

# ── Constants ───────────────────────────────────────────────────────────────

# Output file name (written into the project's harness output_dir, next to
# batch_run_result.json — see _resolve_output_dir).
RULE_CANDIDATES_FILENAME = "rule_candidates.json"

# Spec "Rule 吸收来源": "batch run 报告某失败模式出现 >=3 次".
MIN_FAILURE_OCCURRENCES = 3

# Spec "持续迭代直到收敛": "当前 batch run 失败率 > 5%" / "收敛标准：失败率 <= 5%".
FAILURE_RATE_THRESHOLD = 0.05

# Spec: "最多迭代 3 轮（防无限循环）".
MAX_ROUNDS = 3


# ── Coverage / layer / prefix maps ───────────────────────────────────────────

# Maps each coarse error_type bucket (produced by
# batch_run_verifier._coarse_error_type: timeout / not_found /
# variable_not_defined / label_mismatch / resolved_url / other / unknown) to
# substrings that, when present in any loaded rule_id, indicate the failure
# pattern is already addressed by an existing rule. A pattern is a candidate
# for absorption only when NOT covered by any existing rule.
#
# Derived from the rule_id naming convention (spec §"Rule Registry"):
#   EC_* = executor_capability_rules, DM_* = domain_mapping_rules,
#   IS_* = intent_shape_rules. The substrings match the descriptive tail of
# each rule_id (e.g. "shared_vars" matches "EC_002_shared_vars_defined").
# Empty lists mean "no existing rule covers this bucket" → always a candidate
# when it meets the >= 3 threshold (e.g. not_found, other, unknown).
_ERROR_TYPE_COVERAGE_KEYWORDS: Dict[str, List[str]] = {
    # EC_001_menu_resolved_url_priority + DM_001_nav_menu_to_url
    "resolved_url": ["resolved_url", "menu_to_url"],
    # EC_002_shared_vars_defined
    "variable_not_defined": ["shared_vars", "vars_defined"],
    # DM_002_form_label_matches_frontend
    "label_mismatch": ["form_label", "label_matches"],
    # EC_001 covers menu-step timeouts caused by the slow resolved_url path.
    # Non-menu timeouts are conservatively treated as covered too (宁缺勿滥:
    # rather than suggesting a duplicate timeout rule, the developer reviews
    # whether EC_001 already addresses it).
    "timeout": ["menu_resolved_url"],
    # No existing rule covers generic not_found / other / unknown failures.
    "not_found": [],
    "other": [],
    "unknown": [],
}

# Suggested layer (subdirectory of _45_rules/) for a new rule addressing each
# error_type. Defaults to executor_capability_rules for executor-side
# failures (the most common bucket per spec Appendix A3 — Step 4 Fill etc.).
_LAYER_FOR_ERROR_TYPE: Dict[str, str] = {
    "resolved_url": "executor_capability_rules",
    "variable_not_defined": "executor_capability_rules",
    "timeout": "executor_capability_rules",
    "not_found": "executor_capability_rules",
    "label_mismatch": "domain_mapping_rules",
    "other": "executor_capability_rules",
    "unknown": "executor_capability_rules",
}

# rule_id prefix per layer (EC / DM / IS), per the spec naming convention.
_PREFIX_FOR_LAYER: Dict[str, str] = {
    "intent_shape_rules": "IS",
    "executor_capability_rules": "EC",
    "domain_mapping_rules": "DM",
}


# ── Public API ───────────────────────────────────────────────────────────────


def absorb_rules_from_failures(
    batch_run_result: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Detect repeated, uncovered failure patterns and write rule candidates.

    Spec: "Rule 吸收来源 — 从 batch run 失败吸收（半自动）" — a failure
    pattern that appears >= :data:`MIN_FAILURE_OCCURRENCES` times AND is not
    covered by any existing rule is written to ``rule_candidates.json`` for a
    developer to confirm and materialize as a new rule file.

    Args:
        batch_run_result: the dict returned by
            :func:`batch_run_verifier.run_batch_verification`. Expected keys:
            ``total``, ``failed``, ``failed_cases``, ``failure_classes``,
            ``result_path`` (used to locate the output directory), and
            optional ``project`` (fallback for output-dir resolution). Missing
            keys degrade gracefully (no candidates, no file written).

    Returns:
        A list of rule-candidate dicts, each with the shape::

            {
              "suggested_rule_id": "EC_003_not_found_step_6",
              "layer": "executor_capability_rules",
              "evidence": {
                "failed_cases": ["case_1", ...],
                "error_pattern": "6:not_found",
                "step_no": 6,
                "error_type": "not_found",
                "occurrence_count": 4
              },
              "suggested_fix_hint": "Review 4 'not_found' failure(s) ..."
            }

        The list is sorted by ``occurrence_count`` descending so the most
        impactful patterns surface first. Writing to
        ``rule_candidates.json`` is best-effort: file-system errors are logged
        but never raised — the in-memory candidate list is always returned.
    """
    if not isinstance(batch_run_result, dict) or not batch_run_result:
        logger.warning(
            "[rule_absorber] empty/non-dict batch_run_result; no candidates",
        )
        return []

    rule_ids = _get_loaded_rule_ids()
    patterns = _extract_failure_patterns(batch_run_result)

    candidates: List[Dict[str, Any]] = []
    for key, cases in patterns.items():
        if not isinstance(cases, list) or len(cases) < MIN_FAILURE_OCCURRENCES:
            continue
        step_no, error_type = _parse_failure_class_key(key)
        if _is_pattern_covered(error_type, rule_ids):
            # Spec: "失败模式未被现有 rule 覆盖" → only suggest when uncovered.
            continue
        candidate = {
            "suggested_rule_id": _build_suggested_rule_id(
                error_type, step_no, rule_ids,
            ),
            "layer": _LAYER_FOR_ERROR_TYPE.get(
                error_type, "executor_capability_rules",
            ),
            "evidence": {
                "failed_cases": [
                    str(c.get("case_id", ""))
                    for c in cases
                    if isinstance(c, dict)
                ],
                "error_pattern": key,
                "step_no": step_no,
                "error_type": error_type,
                "occurrence_count": len(cases),
            },
            "suggested_fix_hint": _build_fix_hint(
                error_type, step_no, len(cases),
            ),
        }
        candidates.append(candidate)

    candidates.sort(
        key=lambda c: c["evidence"]["occurrence_count"],
        reverse=True,
    )

    _write_rule_candidates(batch_run_result, candidates)
    return candidates


def should_trigger_next_round(
    batch_run_result: Dict[str, Any],
    current_round: int,
) -> bool:
    """Return ``True`` if the iterate-until-convergent loop should continue.

    Spec: "当前 batch run 失败率 > 5%" AND "最多迭代 3 轮". Triggers the next
    batch run when the failure rate exceeds :data:`FAILURE_RATE_THRESHOLD`
    AND ``current_round`` is below :data:`MAX_ROUNDS`.

    Args:
        batch_run_result: the current round's result dict (needs ``total`` and
            ``failed``).
        current_round: 1-based index of the round just completed.

    Returns:
        ``True`` when another round should run; ``False`` when converged or
        when the round cap is reached.
    """
    failure_rate = _compute_failure_rate(batch_run_result)
    return (
        failure_rate > FAILURE_RATE_THRESHOLD
        and current_round < MAX_ROUNDS
    )


def get_convergence_status(
    batch_run_history: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Summarize convergence across all completed batch-run rounds.

    Spec: "收敛标准：失败率 <= 5 % 或新增 rule <= 0" and "最多迭代 3 轮".

    Args:
        batch_run_history: list of round entries from
            ``batch_run_history.jsonl`` (each has ``round``, ``total``,
            ``passed``, ``failed``, ``new_rules_absorbed``).

    Returns:
        ``{converged, failure_rate, rounds_completed, total_rules_absorbed}``.
        ``converged`` is ``True`` when the most recent round met a convergence
        criterion (failure rate <= 5 %, or no new rules absorbed) OR when the
        3-round cap was reached (forced convergence to prevent infinite loops).
        Returns all-zero / not-converged status for an empty history (nothing
        has been verified yet, so the loop has not converged).
    """
    if not batch_run_history:
        return {
            "converged": False,
            "failure_rate": 0.0,
            "rounds_completed": 0,
            "total_rules_absorbed": 0,
        }
    last = batch_run_history[-1]
    if not isinstance(last, dict):
        last = {}
    failure_rate = _compute_failure_rate(last)
    rounds_completed = len(batch_run_history)
    total_rules_absorbed = sum(
        int(h.get("new_rules_absorbed", 0) or 0)
        for h in batch_run_history
        if isinstance(h, dict)
    )
    last_absorbed = int(last.get("new_rules_absorbed", 0) or 0)
    converged = bool(
        failure_rate <= FAILURE_RATE_THRESHOLD
        or last_absorbed <= 0
        or rounds_completed >= MAX_ROUNDS
    )
    return {
        "converged": converged,
        "failure_rate": failure_rate,
        "rounds_completed": rounds_completed,
        "total_rules_absorbed": total_rules_absorbed,
    }


# ── Internal helpers ─────────────────────────────────────────────────────────


def _compute_failure_rate(batch_run_result: Dict[str, Any]) -> float:
    """Return ``failed / total`` as a float in ``[0.0, 1.0]``.

    Returns ``0.0`` when ``total`` is missing or <= 0 so callers never hit a
    divide-by-zero and a missing result never looks "100 % failing".
    """
    total = int(batch_run_result.get("total", 0) or 0)
    failed = int(batch_run_result.get("failed", 0) or 0)
    if total <= 0:
        return 0.0
    return failed / total


def _get_loaded_rule_ids() -> List[str]:
    """Return the rule_ids of all rules currently loaded in the registry.

    Failures (e.g. a broken rule module, missing dependency) are logged and an
    empty list is returned so absorption degrades to "nothing is covered"
    (i.e. every pattern >= 3 occurrences becomes a candidate) rather than
    crashing — the verifier loop must stay resilient (spec: "持续迭代直到收敛").
    """
    try:
        rules = load_rules(None)
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning(
            "[rule_absorber] load_rules() failed (%s) — assuming empty registry",
            exc,
        )
        return []
    ids: List[str] = []
    for rule in rules:
        rid = getattr(rule, "rule_id", "")
        if isinstance(rid, str) and rid:
            ids.append(rid)
    return ids


def _is_pattern_covered(error_type: str, rule_ids: List[str]) -> bool:
    """Return ``True`` if any loaded rule_id covers ``error_type``.

    Coverage is keyword-based: a pattern is covered when at least one loaded
    rule_id contains a keyword listed for its error_type in
    :data:`_ERROR_TYPE_COVERAGE_KEYWORDS`. The keyword list is empty for
    error_types with no existing rule (``not_found`` / ``other`` / ``unknown``),
    so those are never "covered" and always become candidates when they meet
    the >= 3 threshold.
    """
    keywords = _ERROR_TYPE_COVERAGE_KEYWORDS.get(error_type, [])
    if not keywords:
        return False
    for rid in rule_ids:
        rid_lower = rid.lower()
        if any(kw in rid_lower for kw in keywords):
            return True
    return False


def _parse_failure_class_key(key: str) -> Tuple[Optional[int], str]:
    """Parse a ``failure_classes`` key ``"<step_no>:<error_type>"``.

    ``step_no`` is ``None`` when the key uses ``"?"`` (unknown step, see
    ``batch_run_verifier._classify_failures``). Returns ``(None, key)`` when
    the key has no ``:`` separator.
    """
    if not isinstance(key, str) or ":" not in key:
        return None, key if isinstance(key, str) else str(key)
    step_str, _, err_type = key.partition(":")
    step_no: Optional[int] = int(step_str) if step_str.isdigit() else None
    return step_no, err_type


def _next_rule_number(prefix: str, rule_ids: List[str]) -> int:
    """Return the next available 1-based number for ``prefix`` (e.g. ``"EC_"``).

    Scans loaded rule_ids starting with ``prefix`` and returns ``max + 1`` (or
    ``1`` when none exist). Used to suggest a non-colliding rule_id like
    ``"EC_003"``.
    """
    max_n = 0
    for rid in rule_ids:
        if not rid.startswith(prefix):
            continue
        rest = rid[len(prefix):]
        m = re.match(r"(\d+)", rest)
        if m:
            n = int(m.group(1))
            if n > max_n:
                max_n = n
    return max_n + 1


def _build_suggested_rule_id(
    error_type: str,
    step_no: Optional[int],
    rule_ids: List[str],
) -> str:
    """Build a suggested rule_id like ``"EC_003_not_found_step_6"``."""
    layer = _LAYER_FOR_ERROR_TYPE.get(
        error_type, "executor_capability_rules",
    )
    prefix = _PREFIX_FOR_LAYER.get(layer, "EC") + "_"
    n = _next_rule_number(prefix, rule_ids)
    step_suffix = f"_step_{step_no}" if step_no is not None else ""
    return f"{prefix}{n:03d}_{error_type}{step_suffix}"


def _build_fix_hint(
    error_type: str,
    step_no: Optional[int],
    count: int,
) -> str:
    """Build a human-readable fix hint for the suggested rule."""
    step_text = f"Step {step_no}" if step_no is not None else "an unknown step"
    return (
        f"Review {count} '{error_type}' failure(s) at {step_text}. Define a "
        f"new rule that detects this pattern and add a fix path (e.g. a "
        f"template guard, an intent-hint injection, or a wait/retry strategy)."
    )


def _extract_failure_patterns(
    batch_run_result: Dict[str, Any],
) -> Dict[str, List[Dict[str, Any]]]:
    """Return ``failure_classes`` from ``batch_run_result``, rebuilding if absent.

    Prefers the ``failure_classes`` dict (already grouped by
    :func:`batch_run_verifier._classify_failures`). When absent, rebuilds it
    from ``failed_cases`` via a lazy import of ``batch_run_verifier`` (avoids a
    hard import-time dependency on the pipeline package). Returns ``{}`` when
    neither is available so the caller simply produces no candidates.
    """
    classes = batch_run_result.get("failure_classes")
    if isinstance(classes, dict) and classes:
        return classes
    failed_cases = batch_run_result.get("failed_cases") or []
    if not failed_cases:
        return {}
    try:
        from semantic_harness._90_pipeline.batch_run_verifier import (
            _classify_failures,
        )
        return _classify_failures(list(failed_cases))
    except Exception as exc:  # pragma: no cover - defensive
        logger.warning(
            "[rule_absorber] could not import _classify_failures (%s) — "
            "failure_classes missing and rebuild failed; returning no patterns",
            exc,
        )
        return {}


def _resolve_output_dir(
    batch_run_result: Dict[str, Any],
) -> Optional[Path]:
    """Resolve the output directory that holds ``batch_run_result.json``.

    Priority:
    1. ``result_path.parent`` (self-contained — the verifier always sets it;
       this is the same directory as ``batch_run_result.json``, per spec:
       "Write rule_candidates.json to the project's output directory").
    2. :func:`batch_run_verifier._resolve_output_dir` keyed on the ``project``
       field (fallback when ``result_path`` is missing, e.g. a hand-built
       result dict in tests).
    3. ``None`` when neither is available — the caller logs and skips writing.
    """
    result_path = batch_run_result.get("result_path")
    if result_path:
        try:
            parent = Path(str(result_path)).resolve().parent
            if str(parent) not in ("", "."):
                return parent
        except (TypeError, OSError):
            pass
    project = batch_run_result.get("project")
    if project:
        try:
            from semantic_harness._90_pipeline.batch_run_verifier import (
                _resolve_output_dir as _brv_resolve,
            )
            return _brv_resolve(project)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning(
                "[rule_absorber] batch_run_verifier._resolve_output_dir(%s) "
                "failed (%s)",
                project, exc,
            )
    return None


def _write_rule_candidates(
    batch_run_result: Dict[str, Any],
    candidates: List[Dict[str, Any]],
) -> Optional[Path]:
    """Write ``rule_candidates.json`` to the project's output directory.

    The output directory is resolved by :func:`_resolve_output_dir`. File-system
    errors (missing dir, permission denied, non-serializable content) are
    logged and ``None`` is returned; the caller still receives the in-memory
    candidate list so the verifier loop is never blocked by a write failure.
    """
    output_dir = _resolve_output_dir(batch_run_result)
    if output_dir is None:
        logger.warning(
            "[rule_absorber] could not resolve output dir; "
            "rule_candidates.json not written",
        )
        return None
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        logger.warning(
            "[rule_absorber] could not create output dir %s (%s)",
            output_dir, exc,
        )
        return None
    path = output_dir / RULE_CANDIDATES_FILENAME
    try:
        path.write_text(
            json.dumps(candidates, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except (OSError, TypeError, ValueError) as exc:
        logger.warning(
            "[rule_absorber] could not write %s (%s)",
            path, exc,
        )
        return None
    logger.info(
        "[rule_absorber] wrote %d rule candidate(s) -> %s",
        len(candidates), path,
    )
    return path
