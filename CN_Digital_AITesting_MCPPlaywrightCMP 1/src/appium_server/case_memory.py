"""Local, case-scoped hints learned from successful mobile UI steps.

The memory store is deliberately separate from Copilot session persistence. It keeps
only passed-step tool patterns, stable native resource IDs/classes, and an optional
local screenshot reference. Every retrieval is advisory; current UI remains authoritative.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _digest(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _store_dir() -> Path:
    configured = os.getenv("APPIUM_CASE_MEMORY_DIR")
    if configured:
        return Path(configured).expanduser()
    local = os.getenv("LOCALAPPDATA")
    if local:
        return Path(local) / "Pactera" / "AppiumCaseMemory"
    return Path.home() / ".local" / "share" / "pactera" / "appium-case-memory"


def _identity(intent: dict, udid: str) -> tuple[str, str, list[dict]] | None:
    context = intent.get("case_context") or {}
    case_id = str(context.get("test_case_id") or "").strip()
    steps = context.get("case_steps") or []
    if not case_id or not isinstance(steps, list) or not steps:
        return None
    normalized_steps = [
        {
            "step_no": str(step.get("step_no", "")),
            "step_text": str(step.get("step_text", "")),
            "expectation": str(step.get("expectation", "")),
        }
        for step in steps if isinstance(step, dict)
    ]
    environment_id = str(context.get("environment_id") or "")
    suite_id = str(context.get("suite_id") or "")
    device_hash = hashlib.sha256(str(udid).encode("utf-8")).hexdigest()[:16]
    identity = {
        "case_id": case_id,
        "environment_id": environment_id,
        "suite_id": suite_id,
        "device_hash": device_hash,
        "app_package": str(intent.get("app_package") or ""),
        "instruction_hash": _digest(normalized_steps),
    }
    return _digest(identity), identity["instruction_hash"], normalized_steps


def load(intent: dict, udid: str) -> dict | None:
    identity = _identity(intent, udid)
    if identity is None:
        return None
    key, instruction_hash, steps = identity
    path = _store_dir() / f"{key}.json"
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        if document.get("instruction_hash") != instruction_hash:
            return {"path": path, "instruction_hash": instruction_hash, "steps": {}, "step_list": steps}
        return {"path": path, "instruction_hash": instruction_hash,
                "steps": document.get("steps", {}), "step_list": steps}
    except (OSError, ValueError, TypeError):
        return {"path": path, "instruction_hash": instruction_hash, "steps": {}, "step_list": steps}


def step_hint(memory: dict | None, step_no: Any) -> tuple[str, dict | None]:
    if not memory:
        return "", None
    item = memory.get("steps", {}).get(str(step_no))
    if not isinstance(item, dict):
        return "", None
    safe = {
        "prior_passed_step": str(step_no),
        "successful_tool_patterns": item.get("actions", []),
        "stable_native_locator_hints": item.get("native_locators", []),
        "captured_at": item.get("captured_at", ""),
        "caution": "Prior-run hints only. Validate every locator against the fresh current UI; the saved image is not current-state evidence.",
    }
    image = None
    image_name = Path(str(item.get("image_file") or "")).name
    image_path = memory["path"].parent / image_name
    if item.get("image_file") and image_path.is_file():
        try:
            data = image_path.read_bytes()
            if len(data) <= 2_000_000:
                image = {"type": "image_url", "image_url": {
                    "url": "data:image/png;base64," + base64.b64encode(data).decode("ascii")
                }}
        except OSError:
            pass
    return "MATCHING CASE MEMORY (advisory; current UI is authoritative): " + json.dumps(safe, ensure_ascii=False), image


def record_passed_step(memory: dict | None, step: dict, receipts: list[dict], screenshot: bytes | None) -> None:
    if not memory or not step:
        return
    key = str(step.get("step_no", ""))
    if not key:
        return
    actions = []
    native_locators = []
    for receipt in receipts:
        if not isinstance(receipt, dict):
            continue
        action = {name: receipt[name] for name in ("tool", "action", "role", "tag")
                  if isinstance(receipt.get(name), str) and receipt[name]}
        if action:
            actions.append(action)
        resource_id = receipt.get("resource_id")
        class_name = receipt.get("class_name")
        if isinstance(resource_id, str) and resource_id and isinstance(class_name, str):
            native_locators.append({"resource_id": resource_id, "class_name": class_name})

    image_file = ""
    if screenshot and len(screenshot) <= 2_000_000:
        image_file = f"{memory['path'].stem}-step-{_digest(key)[:10]}.png"
    document = {"version": 1, "instruction_hash": memory["instruction_hash"],
                "steps": dict(memory.get("steps") or {})}
    document["steps"][key] = {
        "status": "passed", "actions": actions[-20:],
        "native_locators": native_locators[-10:], "image_file": image_file,
        "captured_at": datetime.now(timezone.utc).isoformat(),
    }
    path: Path = memory["path"]
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if image_file and screenshot:
            image_path = path.parent / image_file
            image_path.write_bytes(screenshot)
        fd, temp_name = tempfile.mkstemp(prefix=path.stem, suffix=".tmp", dir=path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(document, stream, ensure_ascii=False, separators=(",", ":"))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp_name, path)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
        memory["steps"] = document["steps"]
    except OSError:
        # Memory is an optimization; persistence errors must never fail a test step.
        return
