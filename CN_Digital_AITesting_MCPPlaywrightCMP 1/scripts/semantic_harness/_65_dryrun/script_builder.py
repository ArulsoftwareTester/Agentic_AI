"""Script builder — Phase 4B / 4E.

Builds Python script (artifact 4 of 4) from IntentHint + Semantic Snapshot.
Directly calls MCP's `action_codegen.build_sample_code` — NOT custom Jinja
render — ensuring the harness-produced script is byte-identical to the runtime
MCP-produced script.

Per spec §4B:
    Input:
        - intent_hint: IntentHint JSON from 4A (MUST match MCP StructuredIntent format)
        - semantic_snapshot: Semantic Snapshot dict from 4G
    Calls:
        - from src.mcp_server.action_codegen import build_sample_code
    Output:
        - Python script string (NOT saved to DB — reproducible at runtime)

Template gap detection (CORRECTED — no TemplateGapError exists):
    `action_codegen.build_sample_code` does NOT raise on missing action — it
    calls `detect_and_record_gap` (non-blocking log + HTTP report) and falls
    back to `fallback_builder` returning the FULL template. The full template's
    `else` branch returns `{"status": "failed", "error": "Unsupported action
    for page context: {_action}"}` at RUNTIME.

    script_builder exposes `is_action_supported()` to query the
    `get_action_builder` registry BEFORE calling build_sample_code — if None,
    the case should be marked `rejected_by_template_gap` and the gap_reporter
    (4D) should be invoked.

Why not write script to DB:
    Runtime MCP re-renders via `action_codegen.build_sample_code` anyway;
    harness only needs to provide IntentHint (4A) + Snapshot (4G) as inputs,
    the script itself is reproducible.
    #
    # Enhanced by Rule System (spec: harness-rule-system-for-executor-governance):
    # The principle above is unchanged — harness does NOT persist execution
    # scripts to DB. However, harness is now enhanced to actively govern the
    # executor via the Rule System:
    #   1. harness can modify `.py.tpl` template files (persisted on filesystem,
    #      NOT in DB) through `template_auto_extender` when a rule BLOCKING
    #      failure is detected.
    #   2. Runtime re-rendering via `action_codegen.build_sample_code` then uses
    #      the improved template — this is an enhancement to "reproducible",
    #      not a violation.
    #   3. All template modifications are validated by rule re-check (review
    #      phase); unverified modifications do not take effect.
    #   4. Template modification is ONLY allowed in AI tool context
    #      (HARNESS_RUN_CONTEXT=ai_tool + --allow-executor-fix) where check
    #      in/out + review flow provides safety. Web UI context (web_ui or
    #      unset) is FORBIDDEN from modifying executor templates — it only
    #      runs rule checks and reports BLOCKING failures for manual fix.
    #   5. AI tool context modifications follow check in (record sha256 +
    #      intent) → modify → review (rule re-verify) → check out (audit log)
    #      flow, with rollback on verification failure.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger(__name__)


# ── Data Models ─────────────────────────────────────────────────────────────

@dataclass
class ScriptBuildResult:
    """Result of building a Python script for a case step."""
    script: str = ""
    context: str = ""
    action: str = ""
    target_type: str = ""
    used_registered_builder: bool = False  # True=registered builder, False=fallback
    template_gap_detected: bool = False    # True=action has no registered builder
    error: str = ""

    def to_dict(self, include_script: bool = True) -> Dict[str, Any]:
        """Serialize to dict.

        Args:
            include_script: When True (default, backward-compatible), include
                the full ``script`` source string. When False, omit the script
                source and replace it with a small summary (length + hash) so
                the dna_handshake report does not balloon to hundreds of MB.

                Bug context (2026-08-09 run): dna_handshake.py L627 calls
                ``script_result.to_dict()`` for every step of every case. With
                283 cases × ~6 steps/case × ~150KB/script = ~250MB report file.
                The full script source is NOT consumed by downstream stages
                (dry_run_engine re-builds scripts from intent_hints), so it is
                safe to omit from the persisted report. The summary fields
                (length, sha1) preserve auditability.
        """
        d = {
            "context": self.context,
            "action": self.action,
            "target_type": self.target_type,
            "used_registered_builder": self.used_registered_builder,
            "template_gap_detected": self.template_gap_detected,
            "error": self.error,
        }
        if include_script:
            d["script"] = self.script
        else:
            # Compact summary for the persisted report — full source is
            # regenerable from intent_hints via build_script(), so we only
            # keep enough metadata to audit / debug.
            import hashlib
            d["script_length"] = len(self.script)
            d["script_sha1"] = hashlib.sha1(
                self.script.encode("utf-8", errors="ignore")
            ).hexdigest() if self.script else ""
            d["script_preview"] = self.script[:200] if self.script else ""
        return d


# ── MCP Imports (Lazy) ──────────────────────────────────────────────────────
# MCP is imported lazily so that harness can run in environments where MCP
# source isn't on sys.path (e.g., harness-only test runs). When MCP is
# available, script_builder calls its real action_codegen; when not available,
# script_builder falls back to a stub that returns an error string.

_MCP_AVAILABLE: Optional[bool] = None
_action_codegen_module = None
_project_executors: Dict[str, Callable] = {}


def _ensure_mcp_loaded() -> bool:
    """Lazily import MCP modules. Returns True if available."""
    global _MCP_AVAILABLE, _action_codegen_module, _project_executors
    if _MCP_AVAILABLE is not None:
        return _MCP_AVAILABLE

    # Add CMP root to sys.path so that `from src.mcp_server import
    # action_codegen` resolves. Without this, running the pipeline from
    # the scripts/ directory fails to find the `src` package (which lives
    # at CMP root, not scripts/), causing ALL actions to be marked
    # unsupported → 100% dry_run failure.
    # CMP root = 4 levels up from this file:
    #   script_builder.py → _65_dryrun/ → semantic_harness/ → scripts/ → CMP/
    import sys as _sys
    _cmp_root = str(Path(__file__).resolve().parents[3])
    if _cmp_root not in _sys.path:
        _sys.path.insert(0, _cmp_root)

    try:
        # action_codegen is the main routing module
        from src.mcp_server import action_codegen as _ac
        _action_codegen_module = _ac
        # Load per-project page_executor fallback builders
        try:
            from src.mcp_server.projects.testing_coworker.page_executor import \
                build_testing_coworker_page_executor_sample_code
            _project_executors["testing_coworker"] = build_testing_coworker_page_executor_sample_code
        except Exception as e:
            logger.debug("testing_coworker page_executor not importable: %s", e)
        try:
            from src.mcp_server.projects.oneforma.page_executor import \
                build_oneforma_page_executor_sample_code
            _project_executors["oneforma"] = build_oneforma_page_executor_sample_code
        except Exception as e:
            logger.debug("oneforma page_executor not importable: %s", e)
        try:
            from src.mcp_server.projects.flow.page_executor import \
                build_flow_page_executor_sample_code
            _project_executors["flow"] = build_flow_page_executor_sample_code
        except Exception as e:
            logger.debug("flow page_executor not importable: %s", e)
        try:
            from src.mcp_server.projects.ups.page_executor import \
                build_ups_page_executor_sample_code
            _project_executors["ups"] = build_ups_page_executor_sample_code
        except Exception as e:
            logger.debug("ups page_executor not importable: %s", e)
        try:
            from src.mcp_server.projects.centrifuge_pricing.page_executor import \
                build_centrifuge_pricing_page_executor_sample_code
            _project_executors["centrifuge_pricing"] = build_centrifuge_pricing_page_executor_sample_code
        except Exception as e:
            logger.debug("centrifuge_pricing page_executor not importable: %s", e)
        try:
            from src.mcp_server.projects.intune.page_executor import \
                build_intune_page_executor_sample_code
            _project_executors["intune"] = build_intune_page_executor_sample_code
        except Exception as e:
            logger.debug("intune page_executor not importable: %s", e)
        try:
            from src.mcp_server.projects.dealforce.page_executor import \
                build_dealforce_page_executor_sample_code
            _project_executors["dealforce"] = build_dealforce_page_executor_sample_code
        except Exception as e:
            logger.debug("dealforce page_executor not importable: %s", e)

        _MCP_AVAILABLE = True
        logger.debug(
            "MCP loaded for script_builder: action_codegen + %d project executors",
            len(_project_executors),
        )
    except Exception as e:
        _MCP_AVAILABLE = False
        logger.warning(
            "MCP not importable — script_builder will return error stubs: %s", e,
        )
    return _MCP_AVAILABLE


# ── Action Builder Registry Query ───────────────────────────────────────────

def is_action_supported(context: str, action: str, intent: Optional[Dict[str, Any]] = None) -> bool:
    """Check if an action has a registered builder (NO exception, NO side effect).

    Per spec §4B: mock_runner (4C) detects unsupported actions STATICALLY by
    querying `action_codegen.get_action_builder(context, action)` registry
    BEFORE calling build_sample_code — if None, mark case as
    `rejected_by_template_gap` and call 4D gap_reporter.

    When the _ACTION_BUILDERS registry is EMPTY (P3.2 action-block trimming
    not yet implemented), fall back to the FULL TEMPLATE's action list. The
    full template (rendered by build_sample_code via fallback_builder)
    handles actions via if/elif branches. This checks the template's actual
    action coverage instead of blindly returning True, so gap detection
    works even without P3.2. Replaces an earlier blind "return True" with
    the actual template action coverage check — unsupported actions (e.g.,
    scroll in table_template) are now correctly flagged as gaps instead of
    silently passing.

    Args:
        context: page | form | table | modal | flow_page | ...
        action: click | fill | verify | navigate | sort | filter | select | ...
        intent: Optional intent dict for sub-action resolution.

    Returns:
        True if the action is supported (registered builder OR full template
        handles it), False if unsupported (gap should be reported).
    """
    if not _ensure_mcp_loaded() or _action_codegen_module is None:
        # Without MCP, assume all actions are unsupported (can't verify)
        return False

    # Full template action coverage (from page/form/table_template.py.tpl)
    # Used when _ACTION_BUILDERS registry is empty (P3.2 not implemented)
    _TEMPLATE_ACTIONS: Dict[str, set] = {
        "page": {"click", "navigate", "verify", "fill", "keyboard", "wait", "select", "scroll"},
        "form": {"fill", "clear", "select", "submit", "click", "toggle", "verify", "upload", "keyboard"},
        "table": {"click", "fill", "verify", "toggle"},
        "modal": {"fill", "clear", "select", "submit", "click", "toggle", "verify", "upload", "keyboard"},
        "flow_page": {"click", "navigate", "verify", "fill", "keyboard", "wait", "select", "scroll"},
    }

    try:
        registry = getattr(_action_codegen_module, "_ACTION_BUILDERS", None)
        get_builder = getattr(_action_codegen_module, "get_action_builder", None)
        resolve_sub_action = getattr(_action_codegen_module, "_resolve_sub_action", None)

        # Resolve sub-action (e.g. click + target.type=menu_item → click:menu_item)
        # so that project-prefixed keys (e.g. "oneforma_page:click:menu_item") are detected correctly.
        sub_action = action
        if intent is not None and resolve_sub_action is not None:
            try:
                sub_action = resolve_sub_action(context, action, intent)
            except Exception:
                sub_action = action

        # Check registered builder first (P3.2 trimmed builders)
        if registry and get_builder is not None:
            # Try sub-action builder (exact key)
            if sub_action != action and get_builder(context, sub_action) is not None:
                return True
            # Try base action builder (exact key)
            if get_builder(context, action) is not None:
                return True
            # Wildcard scan: any project-prefixed key matching *_{context}:{action}
            base_suffix = f"_{context}:{action}"
            sub_suffix = f"_{context}:{sub_action}" if sub_action != action else base_suffix
            for key in registry:
                if key.endswith(base_suffix) or key.endswith(sub_suffix):
                    return True

        # Registry empty or builder not found → check full template coverage
        # Normalize context: strip project prefix (e.g., "testing_coworker_page" → "page")
        normalized_context = context
        for suffix in ("_page", "_form", "_table", "_modal"):
            if normalized_context.endswith(suffix):
                normalized_context = suffix[1:]  # "page", "form", etc.
                break

        supported = _TEMPLATE_ACTIONS.get(normalized_context)
        if supported is not None:
            return action in supported

        # Unknown context → assume supported (don't block unknown contexts)
        return True

    except Exception as e:
        logger.debug("is_action_supported query failed: %s", e)
        return True  # Don't block on errors — fail open to avoid false gaps


# ── Script Builder ──────────────────────────────────────────────────────────

def _build_fallback_for_project(
    project: str,
    intent_json: str,
    semantic_snapshot: Dict[str, Any],
) -> Optional[str]:
    """Build sample_code via project-specific page_executor fallback_builder.

    Args:
        project: project name (testing_coworker / oneforma / flow / ...)
        intent_json: IntentHint JSON string.
        semantic_snapshot: Snapshot dict from 4G.

    Returns:
        Sample code string, or None if no project executor is registered.
    """
    builder = _project_executors.get(project)
    if builder is None:
        return None
    try:
        return builder(intent_json, semantic_snapshot=semantic_snapshot)
    except TypeError:
        # Older signature without semantic_snapshot kwarg
        try:
            return builder(intent_json)
        except Exception as e:
            logger.warning("Project executor %s failed: %s", project, e)
            return None
    except Exception as e:
        logger.warning("Project executor %s failed: %s", project, e)
        return None


def build_script(
    intent_hint: Dict[str, Any],
    semantic_snapshot: Dict[str, Any],
    context: str = "page",
    project: str = "testing_coworker",
) -> ScriptBuildResult:
    """Build a Python script for a single case step via MCP action_codegen.

    Per spec §4B: directly calls MCP's `action_codegen.build_sample_code` —
    NOT custom Jinja render — ensuring byte-identical to runtime MCP output.

    Args:
        intent_hint: IntentHint dict in MCP StructuredIntent format
                     ({action, target: {type, text/label, ...}, ...}).
        semantic_snapshot: Semantic Snapshot dict from 4G (Phase 4G).
        context: Execution context (page | form | table | modal).
        project: Project name for fallback_builder selection.

    Returns:
        ScriptBuildResult with script + metadata (template_gap_detected,
        used_registered_builder, error if any).
    """
    result = ScriptBuildResult(
        context=context,
        action=intent_hint.get("action", ""),
        target_type=intent_hint.get("target", {}).get("type", ""),
    )

    # P-Fix-RootLayer4 (2026-08-05): Defense-in-depth — validate navigation
    # targets against nav_menu_config BEFORE generating a script. This is the
    # 4th layer of defense (after case_generator, case_semantic_auditor, and
    # dry_run quality_gate). If an invalid menu target reaches here, it means
    # all 3 upstream layers failed to catch it — refuse to generate a script
    # that would call _navigate_menu("Intent") and fail at runtime.
    #
    # Evidence: 139 "Menu item not found" failures — scripts were generated
    # for "Click header menu 'Intent'" without validation, then failed at
    # runtime because "Intent" is not a real header menu entry.
    target = intent_hint.get("target", {}) or {}
    target_type = target.get("type", "")
    target_label = target.get("label", "") or target.get("text", "")
    if target_type in ("menu", "menu_item") and target_label:
        try:
            from semantic_harness._00_config.nav_menu_config import (
                is_nav_menu_page,
                is_dropdown_menu,
                DROPDOWN_CHILDREN,
            )
            # P-Fix-DropdownNav (2026-08-23): "Docs" is a dropdown parent menu
            # (hover to expand). is_nav_menu_page only checks leaf routes, not
            # dropdown parents. Similarly, dropdown children like "New Project
            # Online" are valid nav targets but not in ROUTE_TO_MENU. Allow
            # both dropdown parents and children as valid nav targets.
            is_valid_nav = (
                is_nav_menu_page(target_label)
                or is_dropdown_menu(target_label)
                or target_label in DROPDOWN_CHILDREN
            )
            if not is_valid_nav:
                result.error = (
                    f"Invalid navigation target '{target_label}' — NOT a real "
                    f"header menu entry (per nav_menu_config.py). Refusing to "
                    f"generate menu-click script (P-Fix-RootLayer4)."
                )
                result.template_gap_detected = True
                logger.warning(
                    "[script_builder] Refused to build script for invalid menu "
                    "target %r (P-Fix-RootLayer4)", target_label,
                )
                return result
        except ImportError:
            logger.debug(
                "[script_builder] nav_menu_config not available — "
                "menu target validation skipped (P-Fix-RootLayer4)"
            )

    if not _ensure_mcp_loaded() or _action_codegen_module is None:
        result.error = "MCP action_codegen not available — cannot build script"
        return result

    # Pre-check: is this action supported by a registered builder?
    result.template_gap_detected = not is_action_supported(
        context, result.action, intent_hint,
    )

    # Serialize intent_hint to JSON for MCP
    # P-Fix-ProjectNamePropagation: inject "project" into intent so
    # action_codegen.detect_and_record_gap can pass it to CapabilityGap
    # records instead of falling back to _detect_project(context) → "unknown".
    if project and isinstance(intent_hint, dict):
        intent_hint = dict(intent_hint)  # shallow copy — don't mutate caller's dict
        intent_hint.setdefault("project", project)
    try:
        intent_json = json.dumps(intent_hint, ensure_ascii=False)
    except Exception as e:
        result.error = f"Failed to serialize intent_hint: {e}"
        return result

    # Build fallback_builder lambda (uses project-specific executor)
    def _fallback(ij: str) -> str:
        code = _build_fallback_for_project(project, ij, semantic_snapshot)
        if code is not None:
            return code
        # No project executor — return a minimal stub that records failure
        logger.warning(
            "No project executor for '%s' — returning error stub script", project,
        )
        return (
            "import json\n"
            "def _execute():\n"
            f"    return json.dumps({{"
            f"'status': 'failed', "
            f"'error': 'No project executor registered for {project}'"
            f"}})\n"
            "result = _execute()\n"
        )

    try:
        script = _action_codegen_module.build_sample_code(
            context=context,
            intent_json=intent_json,
            fallback_builder=_fallback,
        )
        result.script = script

        # Determine if registered builder was used (heuristic: check action_codegen log)
        # build_sample_code logs "[ActionCodegen] using registered builder for ..."
        # but we can also infer: if NOT template_gap_detected, registered builder was used.
        result.used_registered_builder = not result.template_gap_detected

        logger.debug(
            "Built script: context=%s, action=%s, target_type=%s, "
            "registered=%s, gap=%s, length=%d",
            context, result.action, result.target_type,
            result.used_registered_builder, result.template_gap_detected,
            len(script),
        )
    except Exception as e:
        result.error = f"build_sample_code raised: {e}"
        logger.warning("Script build failed: %s", e)

    return result


def build_scripts_for_case(
    case: Dict[str, Any],
    intent_hints: Dict[int, Dict[str, Any]],
    semantic_snapshot: Dict[str, Any],
    context: str = "page",
    project: str = "testing_coworker",
) -> Dict[int, ScriptBuildResult]:
    """Build scripts for all steps in a case.

    Args:
        case: Case dict with steps (each step has step_no, action, ...).
        intent_hints: Mapping of step_no → IntentHint dict (from 4A).
        semantic_snapshot: Snapshot dict from 4G.
        context: Execution context.
        project: Project name for fallback_builder.

    Returns:
        Mapping of step_no → ScriptBuildResult.
    """
    results: Dict[int, ScriptBuildResult] = {}
    for step in case.get("steps", []):
        step_no = step.get("step_no", 0)
        intent = intent_hints.get(step_no)
        if intent is None:
            # No intent for this step — record as gap
            results[step_no] = ScriptBuildResult(
                context=context,
                action=step.get("action", ""),
                target_type="",
                template_gap_detected=True,
                error=f"No intent_hint found for step {step_no}",
            )
            continue
        results[step_no] = build_script(
            intent_hint=intent,
            semantic_snapshot=semantic_snapshot,
            context=context,
            project=project,
        )
    return results
