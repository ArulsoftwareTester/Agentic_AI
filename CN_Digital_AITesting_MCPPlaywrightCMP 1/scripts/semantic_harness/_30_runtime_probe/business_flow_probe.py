"""L4: LLM-based business flow extraction from documents.

Per spec §5 L4: Extracts cross_object_flows and core_flows from PRD/user stories.
Output: business_flows_llm.json (per-run file, source: "llm" tag)

Per spec §0.6.2: Auto-merge — output is per-run, no review required.
Per spec §4 Principle 1: When LLM is unavailable, returns empty dict (no regression).
Per spec §4 Principle 6: Never raises — returns empty dict on failure.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


def extract_business_flows(
    docs_dir: str,
    llm_client: Optional[Any] = None,
    output_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Extract business flows from documents using LLM.

    Args:
        docs_dir: Path to documents directory (PRD, user stories, etc.).
        llm_client: AzureOpenAIClient instance. If None or not configured,
            returns empty dict (rule-based path unaffected, per spec
            §4 Principle 1).
        output_path: Where to write business_flows_llm.json. If None,
            results are not written to disk (caller handles output).

    Returns:
        Dict with keys:
          - cross_object_flows: List of flow dicts (name, steps, source:"llm")
          - core_flows: List of flow dicts (name, steps, source:"llm")
          - source: "llm" (per spec §0.6.2 — for auto-merge revert)
          - doc_count: Number of documents processed

        Empty dict when llm_client is None or not configured.

    Per spec §0.6.2: Auto-merge — output is per-run, no review required.
    Per spec §4 Principle 6: Never raises — returns empty dict on failure.
    """
    # Per spec §4 Principle 1: when LLM is unavailable, return empty dict
    # (rule-based path unaffected — no regression).
    if llm_client is None:
        logger.info(
            "[L4] LLM client not configured — returning empty business flows"
        )
        return {"cross_object_flows": [], "core_flows": []}

    # Check if the client is configured (has env vars set)
    if hasattr(llm_client, "is_configured") and not llm_client.is_configured():
        logger.info(
            "[L4] LLM client not configured — returning empty business flows"
        )
        return {"cross_object_flows": [], "core_flows": []}

    # Validate docs_dir
    if not docs_dir:
        logger.warning(
            "[L4] docs_dir is empty — returning empty business flows"
        )
        return {"cross_object_flows": [], "core_flows": []}

    docs_path = Path(docs_dir)
    if not docs_path.exists():
        logger.warning(
            "[L4] docs_dir does not exist: %s", docs_dir,
        )
        return {"cross_object_flows": [], "core_flows": []}

    # Collect document texts (markdown, txt)
    doc_texts: List[str] = []
    for doc_file in sorted(docs_path.rglob("*.md")):
        if "node_modules" in doc_file.parts:
            continue
        try:
            text = doc_file.read_text(encoding="utf-8", errors="ignore")
            if len(text) > 50:
                doc_texts.append(f"--- {doc_file.name} ---\n{text}")
        except OSError:
            continue
    for doc_file in sorted(docs_path.rglob("*.txt")):
        if "node_modules" in doc_file.parts:
            continue
        try:
            text = doc_file.read_text(encoding="utf-8", errors="ignore")
            if len(text) > 50:
                doc_texts.append(f"--- {doc_file.name} ---\n{text}")
        except OSError:
            continue

    if not doc_texts:
        logger.info(
            "[L4] No documents found in %s — returning empty flows", docs_dir,
        )
        return {"cross_object_flows": [], "core_flows": []}

    # Build LLM prompt for business flow extraction
    combined_docs = "\n\n".join(doc_texts[:10])  # limit to 10 docs
    prompt = (
        "Analyze the following business documents and extract business flows. "
        "Return a JSON object with two keys:\n"
        "1. \"cross_object_flows\": array of objects with keys name, steps "
        "(array of objects with keys action, object, condition).\n"
        "2. \"core_flows\": array of objects with keys name, steps "
        "(array of objects with keys action, object, condition).\n\n"
        f"Documents:\n{combined_docs}"
    )

    # Call LLM (per spec §4 Principle 6: never raises — returns "" on failure)
    response = llm_client(prompt, context="business_flow_extraction")
    if not response:
        logger.warning(
            "[L4] LLM returned empty response — returning empty flows"
        )
        return {"cross_object_flows": [], "core_flows": []}

    # Parse LLM response as JSON
    try:
        parsed = json.loads(response)
        cross_object_flows = parsed.get("cross_object_flows", [])
        core_flows = parsed.get("core_flows", [])
        if not isinstance(cross_object_flows, list):
            cross_object_flows = []
        if not isinstance(core_flows, list):
            core_flows = []
    except (json.JSONDecodeError, TypeError) as e:
        logger.warning(
            "[L4] Failed to parse LLM response as JSON: %s", e,
        )
        return {"cross_object_flows": [], "core_flows": []}

    # Rule-based post-validation: tag with source: "llm" + filter entries
    # with empty required fields (name must be present).
    valid_cross_flows: List[Dict[str, Any]] = []
    for f in cross_object_flows:
        if isinstance(f, dict) and f.get("name"):
            f["source"] = "llm"  # per spec §0.6.2 — for auto-merge revert
            valid_cross_flows.append(f)
    valid_core_flows: List[Dict[str, Any]] = []
    for f in core_flows:
        if isinstance(f, dict) and f.get("name"):
            f["source"] = "llm"  # per spec §0.6.2 — for auto-merge revert
            valid_core_flows.append(f)

    result: Dict[str, Any] = {
        "cross_object_flows": valid_cross_flows,
        "core_flows": valid_core_flows,
        "source": "llm",  # per spec §0.6.2 — for auto-merge revert
        "doc_count": len(doc_texts),
    }

    # Write output file if path provided (per spec §0.6.2 — auto-merge)
    if output_path:
        try:
            out_path = Path(output_path)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(
                json.dumps(result, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            logger.info("[L4] Wrote business_flows_llm.json to %s", out_path)
        except OSError as e:
            logger.warning("[L4] Failed to write output file: %s", e)

    logger.info(
        "[L4] Extracted %d cross_object_flows, %d core_flows from %d documents",
        len(valid_cross_flows), len(valid_core_flows), len(doc_texts),
    )

    return result
