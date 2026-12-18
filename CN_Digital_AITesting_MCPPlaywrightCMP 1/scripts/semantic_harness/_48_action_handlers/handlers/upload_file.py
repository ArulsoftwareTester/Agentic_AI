"""Upload File Action Handler — produce file-upload step dicts.

Builds steps for file upload: click the upload button/trigger, upload
the file, wait for upload completion, and verify the file appears.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from semantic_harness._48_action_handlers.helpers.step_builder import build_step


def build_upload_click_step(
    button_label: str,
    step_no: int,
    *,
    expectation: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a click-upload-button step.

    Args:
        button_label: Upload button label.
        step_no: 1-based step number.
        expectation: Override for expectation text.

    Returns:
        Step dict with action "Click '{button_label}' button".
    """
    action = f"Click '{button_label}' button"
    exp = expectation or "File upload dialog opens"

    return build_step(
        step_no=step_no,
        action=action,
        expectation=exp,
        intent_hint={
            "action": "click",
            "target": {"type": "button", "label": button_label},
        },
    )


def build_upload_file_step(
    file_path: str,
    step_no: int,
    *,
    expectation: Optional[str] = None,
) -> Dict[str, Any]:
    """Build an upload-file step.

    Args:
        file_path: Path to the file to upload.
        step_no: 1-based step number.
        expectation: Override for expectation text.

    Returns:
        Step dict with action "Upload the file '{file_path}'".
    """
    action = f"Upload the file '{file_path}'"
    exp = expectation or "File is uploaded successfully"

    return build_step(
        step_no=step_no,
        action=action,
        expectation=exp,
        intent_hint={
            "action": "upload",
            "target": {"type": "file_input"},
            "value": file_path,
        },
    )
