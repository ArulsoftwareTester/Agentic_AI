"""Executor extender — Phase 4I.

Auto-registers new action builders in MCP's `action_codegen._ACTION_BUILDERS`
registry so that `get_action_builder(context, action)` returns the new builder
after template_auto_extender (4H) generates a new action block.

Per spec §4I:
    - When template_auto_extender (4H) generates a new action block, this
      module auto-registers it in MCP's `_ACTION_BUILDERS` registry so
      `action_codegen.get_action_builder(context, action)` returns the new
      builder.
    - Evidence: action_codegen.py L68 `register_action_builder(context, action,
      builder)` is the registration API.
    - Closed-loop with 4H:
        4H extends template (.py.tpl file) → 4I registers builder (in-memory)
        → dry run re-runs → gap closed
        On next MCP restart, executor module's `register()` call picks up the
        extended template → builder auto-registered at import time.

Builder construction:
    The builder is a callable that takes `intent_json: str` and returns a
    `sample_code: str`. For an auto-extended action, the builder:
      1. Reads the new `elif` block from the extended template file
      2. Wraps it with HEADER (intent parse) + FOOTER (return)
      3. Substitutes __INTENT_JSON__ + __SEMANTIC_SNAPSHOT_JSON__ placeholders
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger(__name__)


# ── Data Models ─────────────────────────────────────────────────────────────

@dataclass
class RegistrationResult:
    """Result of registering a new action builder."""
    context: str = ""
    action: str = ""
    registered: bool = False
    builder_source: str = ""     # "template_block" | "python_callable"
    error: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "context": self.context,
            "action": self.action,
            "registered": self.registered,
            "builder_source": self.builder_source,
            "error": self.error,
        }


# ── Builder Factory ─────────────────────────────────────────────────────────

def _make_template_block_builder(
    template_path: str,
    action_name: str,
    header_code: str,
    footer_code: str,
) -> Optional[Callable[[str], str]]:
    """Create a builder callable from an extended template's elif block.

    The builder reads the template file, extracts the elif block for the
    given action, wraps it with header + footer, and substitutes placeholders.

    Args:
        template_path: Absolute path to the .py.tpl file (post-4H extension).
        action_name: Action name whose elif block to extract.
        header_code: Python code to prepend (intent parse + helpers setup).
        footer_code: Python code to append (return result).

    Returns:
        Callable[[str], str] — takes intent_json, returns sample_code.
        None if template file missing or action block not found.
    """
    template_file = Path(template_path)
    if not template_file.exists():
        logger.warning("Template not found for builder factory: %s", template_path)
        return None

    def _builder(intent_json: str) -> str:
        try:
            content = template_file.read_text(encoding="utf-8")
        except Exception as e:
            logger.warning("Failed to read template %s: %s", template_path, e)
            return header_code + footer_code

        # Extract the elif block for this action
        # Pattern: `elif _action == "ACTION_NAME":` ... up to next `elif`/`else:`
        import re
        pattern = re.compile(
            r'(elif\s+_action\s*==\s*"' + re.escape(action_name) + r'"\s*:.*?)(?=\n(?:elif|else)\s*[:_])',
            re.DOTALL,
        )
        match = pattern.search(content)
        if match is None:
            logger.warning(
                "Action block '%s' not found in template %s — falling back to header+footer",
                action_name, template_path,
            )
            return header_code + footer_code

        block = match.group(1)

        # Escape intent_json for embedding in Python source
        safe_json = intent_json.replace("\\", "\\\\").replace("'", "\\'")

        # Substitute placeholders (header contains __INTENT_JSON__)
        code = header_code.replace("__INTENT_JSON__", safe_json)
        # Semantic snapshot placeholder — leave empty for auto-extended builders
        # (the action block itself doesn't use snapshot; only fallback uses it)
        code = code.replace("__SEMANTIC_SNAPSHOT_JSON__", "{}")
        code += "\n" + block + "\n" + footer_code
        return code

    return _builder


# Default header/footer for auto-extended builders
# These are minimal stubs — real templates have more setup, but for auto-extended
# blocks the existing template's header is already loaded by action_codegen's
# fallback_builder. The registered builder just needs to produce the action block.
_DEFAULT_HEADER = """import json as _json
_intent = _json.loads('__INTENT_JSON__')
_action = _intent.get("action", "")
_target = _intent.get("target", {})
_target_text = _target.get("text", "") or _target.get("label", "")
_target_type = _target.get("type", "")
_recorded_locator = _target.get("semantic_locator", {}).get("recorded_locator")
"""

_DEFAULT_FOOTER = """
# Fallback: no action matched
result = _json.dumps({"status": "failed", "error": f"Unhandled action: {_action}"})
"""


# ── Registration ────────────────────────────────────────────────────────────

def register_extended_action(
    context: str,
    action: str,
    template_path: str,
    header_code: str = _DEFAULT_HEADER,
    footer_code: str = _DEFAULT_FOOTER,
) -> RegistrationResult:
    """Register an auto-extended action builder in MCP action_codegen.

    Per spec §4I: after template_auto_extender inserts a new `elif` block into
    the template file, this function reads that block and registers a builder
    callable in `action_codegen._ACTION_BUILDERS`.

    Args:
        context: Execution context (page | form | table | modal).
        action: Action name (e.g., "export_data", "switch_tab").
        template_path: Absolute path to the .py.tpl file (post-4H extension).
        header_code: Python code to prepend (intent parse). Default provided.
        footer_code: Python code to append (return). Default provided.

    Returns:
        RegistrationResult with registered=True on success.
    """
    result = RegistrationResult(context=context, action=action)

    # Build the builder callable
    builder = _make_template_block_builder(
        template_path=template_path,
        action_name=action,
        header_code=header_code,
        footer_code=footer_code,
    )
    if builder is None:
        result.error = f"Failed to build callable from template {template_path}"
        return result

    # Try to register with MCP action_codegen
    try:
        # Lazy import (harness may run without MCP)
        from src.mcp_server.action_codegen import register_action_builder, get_action_builder
    except ImportError as e:
        result.error = f"MCP action_codegen not available: {e}"
        logger.warning("Cannot register %s:%s — MCP not importable: %s", context, action, e)
        return result

    # Check if already registered
    existing = get_action_builder(context, action)
    if existing is not None:
        result.registered = True
        result.builder_source = "already_registered"
        result.error = "Builder already registered (skipped)"
        logger.debug("Skip register: %s:%s already in registry", context, action)
        return result

    # Register
    try:
        register_action_builder(context, action, builder)
        result.registered = True
        result.builder_source = "template_block"
        logger.info("Registered extended action builder: %s:%s", context, action)
    except Exception as e:
        result.error = f"register_action_builder failed: {e}"
        logger.warning("Register failed for %s:%s: %s", context, action, e)

    return result


def register_extended_actions_batch(
    extensions: list,
    context: str = "page",
) -> list:
    """Register multiple extended actions at once.

    Args:
        extensions: List of {action, template_path, header_code?, footer_code?} dicts.
        context: Execution context for all actions.

    Returns:
        List of RegistrationResult, one per extension.
    """
    results = []
    for ext in extensions:
        result = register_extended_action(
            context=context,
            action=ext["action"],
            template_path=ext["template_path"],
            header_code=ext.get("header_code", _DEFAULT_HEADER),
            footer_code=ext.get("footer_code", _DEFAULT_FOOTER),
        )
        results.append(result)
    return results


# ── New Context (Executor) Detection ────────────────────────────────────────
# Per spec §4I: "If source has a completely new UI pattern (e.g., chart
# interactions, calendar widgets) that doesn't fit page/form/table/modal:
#   1. executor_extender detects no existing context matches
#   2. Creates new executor file (e.g., chart_executor.py) based on ExecutorBase
#   3. Registers new context: register_action_builder("chart", "render", ...)
#   4. This is the 'executor extension' the user wants"

def detect_new_context(
    action_name: str,
    existing_contexts: list = None,
) -> Optional[str]:
    """Detect if an action requires a new context (executor) beyond page/form/table/modal.

    Args:
        action_name: Action name to check.
        existing_contexts: Known contexts (default: ["page", "form", "table", "modal"]).

    Returns:
        New context name if action doesn't fit any existing context, else None.
    """
    if existing_contexts is None:
        existing_contexts = ["page", "form", "table", "modal"]

    # Heuristic mapping: action prefix → context
    # Actions that don't fit page/form/table/modal are flagged as new context.
    _CONTEXT_HEURISTICS = {
        "render": "chart",       # chart interactions
        "draw": "chart",
        "annotate": "canvas",    # canvas annotations
        "schedule": "calendar",  # calendar widgets
        "drag": "dnd",           # drag-and-drop
        "drop": "dnd",
    }

    for prefix, new_ctx in _CONTEXT_HEURISTICS.items():
        if action_name.startswith(prefix) and new_ctx not in existing_contexts:
            return new_ctx
    return None


def create_new_executor_stub(
    context: str,
    output_path: str,
) -> RegistrationResult:
    """Create a new executor stub file for a new context.

    The stub is a minimal Python module with `register()` function that
    registers a no-op builder for the new context. Developer extends manually.

    Args:
        context: New context name (e.g., "chart", "calendar").
        output_path: Path to write the stub executor file.

    Returns:
        RegistrationResult with registered=True on success.
    """
    result = RegistrationResult(context=context, action=f"_init_{context}")

    stub_code = '''"""Auto-generated executor stub for context '{context}'.

This file was created by executor_extender (Phase 4I) because the source code
contains UI patterns (e.g., chart interactions, calendar widgets) that don't
fit existing page/form/table/modal contexts.

MANUAL EXTENSION REQUIRED:
    - Replace the no-op builder below with actual action handlers
    - Add new action blocks by calling register_action_builder("{context}", "<action>", builder)
    - See existing executors (page_executor.py, form_executor.py) for patterns
"""
from __future__ import annotations

import logging
from typing import Callable

logger = logging.getLogger(__name__)


def register() -> None:
    """Register all action builders for context '{context}'.

    Called at MCP startup. Each action this executor handles should be
    registered here.
    """
    try:
        from src.mcp_server.action_codegen import register_action_builder
    except ImportError:
        logger.warning("MCP action_codegen not available — cannot register {context} executor")
        return

    # Stub: register a no-op builder for the "default" action
    # REPLACE with actual action handlers
    def _stub_builder(intent_json: str) -> str:
        return (
            "import json\\n"
            "result = json.dumps({{"
            "'status': 'failed', "
            "'error': '{context} executor is a stub — manual extension required'"
            "}})\\n"
        )

    register_action_builder("{context}", "default", _stub_builder)
    logger.info("Registered stub {context} executor (manual extension required)")


# Auto-register on import
register()
'''

    try:
        stub_filled = stub_code.format(context=context)
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(stub_filled, encoding="utf-8")
        result.registered = True
        result.builder_source = "stub_executor_file"
        result.template_path = str(path)
        logger.info("Created new executor stub for context '%s' at %s", context, output_path)
    except Exception as e:
        result.error = f"Failed to create executor stub: {e}"
        logger.warning("Stub creation failed for %s: %s", context, e)

    return result
