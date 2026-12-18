"""L7: LLM fix suggestions for canonical files.

Per spec §0.6.3: Suggestions go to quarantine, NOT directly to canonical files.
Per spec §3.4: N=3 validation required before auto-promotion.
Per spec §3.4: N=3 validation scope is per-project.
Output: notes/{project}/harness/_quarantine/llm_fixes_{timestamp}.json

Per spec §4 Principle 1: When LLM is unavailable, returns empty list (no regression).
Per spec §4 Principle 6: Never raises — returns empty list on failure.

Quarantine directory structure (per spec §0.6.3):
    notes/{project}/harness/_quarantine/
    ├── llm_fixes_{timestamp}.json  # pending suggestions
    ├── _promoted/                   # promoted suggestions (after N=3)
    │   └── llm_fixes_{timestamp}.json
    └── _archive/                    # rejected/expired suggestions
        └── llm_fixes_{timestamp}.json

Suggestion lifecycle:
    pending → approved → validated (3/3) → promoted

L7 NEVER modifies canonical files directly — it only writes to quarantine.
Promotion to canonical files happens at HarnessBLL.StartPipeline() entry,
NOT in this plugin (per spec §0.6.3 promote trigger mechanism).
"""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


def generate_fix_suggestions(
    failure_context: Dict[str, Any],
    canonical_files: List[str],
    llm_client: Optional[Any] = None,
    project: str = "",
    notes_dir: str = "",
) -> List[Dict[str, Any]]:
    """Generate fix suggestions for canonical files based on failure context.

    Args:
        failure_context: Dict with 'step_no', 'error', 'stack_trace',
            'dom_audit', 'case_id', 'run_guid', etc.
        canonical_files: List of canonical file paths that could be modified
            (ontology.yaml, intent_hints.json, templates/*.py.tpl).
        llm_client: AzureOpenAIClient instance. If None or not configured,
            returns empty list (no regression, per spec §4 Principle 1).
        project: Project name (for quarantine path).
        notes_dir: Base notes directory. If empty, defaults to "notes".

    Returns:
        List of suggestions, each:
        {
            "id": "fix_{timestamp}_{N}",
            "source_case_id": "...",
            "target_file": "ontology.yaml",
            "suggestion": "Add entity 'UserProfile' to ontology",
            "diff": "+entity: UserProfile\n+  fields: [name, email]",
            "confidence": 0.78,
            "created_time": "2026-08-11T14:32:00Z",
            "validated_count": 0,
            "status": "pending"  # pending → approved → validated (3/3) → promoted
        }

    Per spec §0.6.3: Suggestions written to quarantine, NOT to canonical files.
    Per spec §0.6.3: N=3 validation scope is per-project.
    Per spec §4 Principle 6: Never raises — returns empty list on failure.
    """
    # Per spec §4 Principle 1: when LLM is unavailable, return empty list
    # (rule-based path unaffected — no regression).
    if llm_client is None:
        logger.info(
            "[L7] LLM client not configured — no fix suggestions generated"
        )
        return []

    # Check if the client is configured (has env vars set)
    if hasattr(llm_client, "is_configured") and not llm_client.is_configured():
        logger.info(
            "[L7] LLM client not configured — no fix suggestions generated"
        )
        return []

    if not failure_context:
        logger.info(
            "[L7] No failure context — no fix suggestions generated"
        )
        return []

    # Read canonical file contents for LLM context
    canonical_contents: List[str] = []
    for cf in canonical_files:
        try:
            p = Path(cf)
            if p.exists():
                content = p.read_text(encoding="utf-8", errors="ignore")
                canonical_contents.append(f"--- {p.name} ---\n{content[:3000]}")
        except OSError:
            continue

    # Build LLM prompt for fix suggestion
    context_json = json.dumps(
        failure_context, indent=2, ensure_ascii=False, default=str
    )
    canonical_text = (
        "\n\n".join(canonical_contents[:5])
        if canonical_contents
        else "(no canonical files found)"
    )
    prompt = (
        "Analyze the following test case failure and suggest fixes to "
        "canonical files (ontology.yaml, intent_hints.json, templates/*.py.tpl). "
        "Focus on fixes that would prevent similar failures in future runs.\n\n"
        "Return a JSON object with key \"suggestions\" containing an array "
        "of objects with keys: target_file, suggestion, diff, confidence "
        "(0.0-1.0).\n\n"
        f"Failure context:\n{context_json[:5000]}\n\n"
        f"Canonical files:\n{canonical_text[:5000]}"
    )

    # Call LLM (per spec §4 Principle 6: never raises — returns "" on failure)
    response = llm_client(prompt, context="fix_suggestion")
    if not response:
        logger.warning(
            "[L7] LLM returned empty response — no fix suggestions generated"
        )
        return []

    # Parse LLM response as JSON
    try:
        parsed = json.loads(response)
        raw_suggestions = parsed.get("suggestions", [])
        if not isinstance(raw_suggestions, list):
            raw_suggestions = []
    except (json.JSONDecodeError, TypeError) as e:
        logger.warning(
            "[L7] Failed to parse LLM response as JSON: %s", e,
        )
        return []

    # Build suggestion objects with metadata
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    epoch_time = int(time.time())
    suggestions: List[Dict[str, Any]] = []
    for i, s in enumerate(raw_suggestions):
        if not isinstance(s, dict) or not s.get("target_file"):
            continue
        confidence = s.get("confidence", 0.5)
        try:
            confidence = float(confidence)
            confidence = max(0.0, min(1.0, confidence))
        except (TypeError, ValueError):
            confidence = 0.5
        suggestions.append({
            "id": f"fix_{epoch_time}_{i}",
            "source_case_id": str(
                failure_context.get(
                    "case_id", failure_context.get("run_guid", "")
                )
            ),
            "target_file": s["target_file"],
            "suggestion": s.get("suggestion", ""),
            "diff": s.get("diff", ""),
            "confidence": confidence,
            "created_time": timestamp,
            "validated_count": 0,
            "status": "pending",  # pending → approved → validated (3/3) → promoted
        })

    if not suggestions:
        logger.info(
            "[L7] No valid fix suggestions parsed from LLM response"
        )
        return []

    # Write to quarantine (per spec §0.6.3 — NOT to canonical files)
    _write_to_quarantine(suggestions, project, notes_dir, timestamp)

    logger.info(
        "[L7] Generated %d fix suggestions — written to quarantine "
        "(NOT to canonical files — per spec §0.6.3)",
        len(suggestions),
    )

    return suggestions


def _write_to_quarantine(
    suggestions: List[Dict[str, Any]],
    project: str,
    notes_dir: str,
    timestamp: str,
) -> Optional[Path]:
    """Write suggestions to quarantine directory.

    Per spec §0.6.3: Suggestions go to
    notes/{project}/harness/_quarantine/llm_fixes_{timestamp}.json
    Also creates _promoted/ and _archive/ subdirectories.

    Args:
        suggestions: List of suggestion dicts to write.
        project: Project name.
        notes_dir: Base notes directory. If empty, defaults to "notes".
        timestamp: Timestamp string for the filename.

    Returns:
        Path to the written file, or None on failure.
    """
    try:
        # Resolve quarantine directory
        if notes_dir:
            base = Path(notes_dir)
        else:
            base = Path("notes")
        quarantine_dir = base / project / "harness" / "_quarantine"

        # Create directory structure (spec §0.6.3)
        quarantine_dir.mkdir(parents=True, exist_ok=True)
        (quarantine_dir / "_promoted").mkdir(exist_ok=True)
        (quarantine_dir / "_archive").mkdir(exist_ok=True)

        # Write suggestions file
        file_path = quarantine_dir / f"llm_fixes_{timestamp}.json"
        payload = {
            "project": project,
            "created_time": timestamp,
            "suggestion_count": len(suggestions),
            "suggestions": suggestions,
        }
        file_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        logger.info("[L7] Wrote quarantine file: %s", file_path)
        return file_path
    except OSError as e:
        logger.warning("[L7] Failed to write quarantine file: %s", e)
        return None
