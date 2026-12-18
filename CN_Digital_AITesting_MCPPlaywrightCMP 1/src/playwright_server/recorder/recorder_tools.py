"""recorder_tools — registers 4 MCP tools for Interactive Case Recorder.

Tools:
    - start_recording(runGuid)     → inject JS listeners, begin collecting
    - stop_recording(runGuid)      → remove listeners, convert to TestStepItem[], return
    - get_recorded_steps(runGuid)  → return converted steps (post-stop)
    - cleanup_recording(runGuid)   → clear all state

Standard return format:
    {"status": "success" | "error", "actions": [...], "count": N, "error": "..."}

Architecture:
    ``register_recorder_tools(mcp, controller)`` is called from
    ``mcp_server`` (where the FastMCP instance + playwright_controller live).
    The recorder/ package stays free of mcp_server imports.

NL conversion:
    ``stop_recording`` runs ``NLConverter.convert()`` on the raw element
    features and caches the resulting TestStepItem[] so ``get_recorded_steps``
    can serve them without re-running the LLM.
"""

from __future__ import annotations

import base64
import threading
from typing import Any, Dict, List, Optional

from src.log import logger

from .recording_manager import RecordingManager
from .nl_converter import NLConverter
from .step_verifier import verify_steps_with_probe


def register_recorder_tools(mcp, controller) -> None:
    """Register the 4 recorder MCP tools on the given FastMCP instance.

    Args:
        mcp: FastMCP instance (e.g., ``playwright_mcp``).
        controller: AsyncPlaywrightController instance (provides session_pool).
    """
    # Shared state across the 4 tools (closure-captured)
    _manager = RecordingManager(controller)
    _converter = NLConverter()
    # Cache of converted TestStepItem[] per runGuid (populated by stop_recording)
    _converted_steps: Dict[str, List[Dict[str, Any]]] = {}
    _steps_lock = threading.Lock()

    @mcp.tool()
    async def start_recording(runGuid: str) -> Dict[str, Any]:
        """Start recording user actions on the browser session identified by runGuid.

        Injects JavaScript event listeners (click/input/change, capture phase)
        into session_pool[runGuid].page. Subsequent user interactions are
        collected as element-feature dicts and isolated per runGuid.

        Args:
            runGuid: Run unique identifier (One-Case-One-Browser session key).

        Returns:
            On success: {"status": "success", "runGuid": "...", "iframe_warning": bool}
            On error:   {"status": "error", "error": "description"}
            iframe_warning=true indicates cross-origin iframes were detected
            (their actions cannot be captured — surface a notice to the user).
        """
        try:
            result = await _manager.start_recording(runGuid)
            return result
        except Exception as ex:
            logger.error(f"[RecorderTool] start_recording failed runGuid={runGuid}: {ex!r}")
            return {"status": "error", "error": str(ex)}

    @mcp.tool()
    async def stop_recording(runGuid: str) -> Dict[str, Any]:
        """Stop recording and return the converted TestStepItem[].

        Removes JS listeners (sets active flag to false), then runs NL
        conversion on the collected element features. The converted steps
        are cached so get_recorded_steps can serve them without re-running
        the LLM.

        Args:
            runGuid: Run unique identifier.

        Returns:
            On success: {
                "status": "success",
                "actions": [...],          # TestStepItem dicts
                "count": N,
                "screenshots": [           # element-level screenshots (base64-encoded PNG)
                    {"step_no": 1, "screenshot_bytes": "<base64>"},
                    ...
                ]
            }
            On error: {"status": "error", "actions": [], "count": 0,
                       "screenshots": [], "error": "..."}
            actions are TestStepItem dicts: {step_no, action, expectation, parameter}
            (no source field — v3.0 removes the recording-vs-handwritten marker).
            screenshots is a parallel array indexed by raw recorded action
            position (1-based step_no); the backend decodes the base64 string
            and persists the PNG bytes to files.
        """
        try:
            raw = await _manager.stop_recording(runGuid)
            if raw.get("status") != "success":
                return {
                    "status": raw.get("status", "error"),
                    "actions": [],
                    "count": 0,
                    "screenshots": [],
                    "error": raw.get("error", "unknown"),
                }

            raw_actions = raw.get("actions", [])
            if not raw_actions:
                # No actions recorded — return empty list
                with _steps_lock:
                    _converted_steps[runGuid] = []
                return {"status": "success", "actions": [], "count": 0, "screenshots": []}

            # Convert raw features → TestStepItem[] (LLM with rule-engine fallback)
            steps = await _converter.convert(raw_actions)

            # P-Fix-PreExecProbe: lightweight probe verification.
            # After NL conversion, probe the live DOM to verify each step's
            # target element actually exists. Catches recorder label inference
            # errors (e.g., LLM inferring "Edit Multiplier" when button text
            # is "Edit"). Adds `verify_warning` field to each step — None if
            # OK, warning string if element not found.
            # Limitation: only checks current page state; steps on other pages
            # may show false-positive warnings.
            try:
                session = controller.session_pool.get(runGuid)
                if session and session.page and not session.page.is_closed():
                    steps = await verify_steps_with_probe(session.page, steps)
                else:
                    logger.warning(
                        f"[RecorderTool] stop_recording runGuid={runGuid}: "
                        f"page not available — skipping probe verification"
                    )
            except Exception as ex:
                logger.error(
                    f"[RecorderTool] stop_recording runGuid={runGuid}: "
                    f"probe verification error (non-fatal): {ex!r}"
                )

            with _steps_lock:
                _converted_steps[runGuid] = steps

            # Build screenshots payload from raw actions (which carry the
            # screenshot_bytes captured during recording). Indexed 1-based
            # by raw action position — the backend saves each to a file.
            # The PNG bytes MUST be base64-encoded because JSON cannot carry
            # raw bytes — FastMCP's JSON serializer raises
            # "invalid utf-8 sequence of 1 bytes from index 0" on the PNG
            # header (\x89PNG), which corrupts the entire stop_recording
            # response (the backend then sees isError=true + 0 actions).
            # The backend RecordingScreenshotStorage.DecodeScreenshotBytes
            # handles JTokenType.String via Convert.FromBase64String.
            screenshots = [
                {
                    "step_no": i + 1,
                    "screenshot_bytes": base64.b64encode(
                        action.get("screenshot_bytes") or b""
                    ).decode("ascii"),
                }
                for i, action in enumerate(raw_actions)
            ]

            logger.info(
                f"[RecorderTool] stop_recording runGuid={runGuid} "
                f"raw={len(raw_actions)} converted={len(steps)} "
                f"screenshots={len(screenshots)}"
            )
            return {
                "status": "success",
                "actions": steps,
                "count": len(steps),
                "screenshots": screenshots,
            }
        except Exception as ex:
            logger.error(f"[RecorderTool] stop_recording failed runGuid={runGuid}: {ex!r}")
            return {"status": "error", "actions": [], "count": 0, "screenshots": [], "error": str(ex)}

    @mcp.tool()
    async def get_recorded_steps(runGuid: str) -> Dict[str, Any]:
        """Return the recorded steps for a runGuid (converted TestStepItem[]).

        Returns converted steps if stop_recording has been called (cached).
        Otherwise returns the raw element features collected so far (useful
        for live monitoring during recording).

        Args:
            runGuid: Run unique identifier.

        Returns:
            On success: {"status": "success", "actions": [...], "count": N}
            On error:   {"status": "error", "actions": [], "count": 0, "error": "..."}
        """
        try:
            # Prefer converted steps (post-stop)
            with _steps_lock:
                cached = _converted_steps.get(runGuid)
            if cached is not None:
                return {
                    "status": "success",
                    "actions": list(cached),
                    "count": len(cached),
                }
            # Fall back to raw features (during recording or before stop)
            return _manager.get_recorded_steps(runGuid)
        except Exception as ex:
            logger.error(f"[RecorderTool] get_recorded_steps failed runGuid={runGuid}: {ex!r}")
            return {"status": "error", "actions": [], "count": 0, "error": str(ex)}

    @mcp.tool()
    async def cleanup_recording(runGuid: str) -> Dict[str, Any]:
        """Clear all recording state for a runGuid.

        Call this after the orchestrator has consumed the recorded steps to
        prevent stale data from leaking into the next run.

        Args:
            runGuid: Run unique identifier.

        Returns:
            On success: {"status": "success", "runGuid": "...", "cleared": bool}
            On error:   {"status": "error", "error": "..."}
        """
        try:
            with _steps_lock:
                _converted_steps.pop(runGuid, None)
            return _manager.cleanup_recording(runGuid)
        except Exception as ex:
            logger.error(f"[RecorderTool] cleanup_recording failed runGuid={runGuid}: {ex!r}")
            return {"status": "error", "error": str(ex)}

    # Expose the manager for diagnostics (not a tool)
    mcp._recorder_manager = _manager  # type: ignore[attr-defined]
    logger.info("[RecorderTool] Registered 4 recorder tools (start/stop/get/cleanup)")
