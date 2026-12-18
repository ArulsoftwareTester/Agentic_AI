"""L5: LLM-enhanced static probe for selector extraction.

Per spec §5 L5: AST + LLM hybrid — AST extracts structure, LLM infers semantics.
Output: probe_selectors.json (per-run file, source: "llm" tag)

Per spec §0.6.2: Auto-merge — output is per-run, no review required.
Per spec §4 Principle 1: When LLM is unavailable, returns input unchanged (no regression).
Per spec §4 Principle 6: Never raises — returns input unchanged on failure.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


def enhance_selectors_with_llm(
    rule_based_selectors: Dict[str, Any],
    source_code_path: str,
    llm_client: Optional[Any] = None,
) -> Dict[str, Any]:
    """Enhance rule-based selectors with LLM-inferred semantics.

    Uses AST-extracted selectors as a baseline, then asks the LLM to review
    and suggest improvements (more precise selectors, semantic annotations,
    container anchors that AST missed).

    Args:
        rule_based_selectors: Selectors extracted by rule-based AST probe.
            Typically the contents of static_probe_results.json or a subset.
        source_code_path: Path to source code directory for LLM context.
        llm_client: AzureOpenAIClient instance. If None or not configured,
            returns rule_based_selectors unchanged (no regression, per spec
            §4 Principle 1).

    Returns:
        Dict with enhanced selectors. LLM-enhanced entries are tagged
        source: "llm" (per spec §0.6.2 — for auto-merge revert). The
        rule-based selectors are preserved unchanged; LLM suggestions are
        added under the "enhanced_selectors" key.

        When llm_client is None or not configured, returns
        rule_based_selectors unchanged.

    Per spec §0.6.2: Auto-merge — output is per-run, no review required.
    Per spec §4 Principle 6: Never raises — returns input unchanged on failure.
    """
    # Per spec §4 Principle 1: when LLM is unavailable, return input unchanged
    # (rule-based path unaffected — no regression).
    if llm_client is None:
        logger.info(
            "[L5] LLM client not configured — returning rule-based selectors "
            "unchanged"
        )
        return rule_based_selectors

    # Check if the client is configured (has env vars set)
    if hasattr(llm_client, "is_configured") and not llm_client.is_configured():
        logger.info(
            "[L5] LLM client not configured — returning rule-based selectors "
            "unchanged"
        )
        return rule_based_selectors

    if not rule_based_selectors:
        logger.info(
            "[L5] No rule-based selectors to enhance — returning empty dict"
        )
        return rule_based_selectors

    # Collect source code context for LLM (limit size to avoid token overflow)
    source_context = ""
    if source_code_path:
        src_path = Path(source_code_path)
        if src_path.exists():
            code_samples: List[str] = []
            for ext in ("*.tsx", "*.ts", "*.cs"):
                for f in sorted(src_path.rglob(ext)):
                    if "node_modules" in f.parts:
                        continue
                    try:
                        text = f.read_text(encoding="utf-8", errors="ignore")
                        if len(text) > 50:
                            code_samples.append(
                                f"--- {f.name} ---\n{text[:2000]}"
                            )
                            if len(code_samples) >= 5:
                                break
                    except OSError:
                        continue
                if len(code_samples) >= 5:
                    break
            source_context = "\n\n".join(code_samples)

    # Build LLM prompt for selector enhancement
    selectors_json = json.dumps(
        rule_based_selectors, indent=2, ensure_ascii=False, default=str
    )
    prompt = (
        "Review the following rule-based CSS selectors extracted via AST "
        "and suggest improvements. For each selector, you may suggest a more "
        "precise selector, a semantic element_type, or a container_anchor "
        "that the AST missed.\n\n"
        "Return a JSON object with key \"enhanced_selectors\" containing an "
        "array of objects with keys: selector, element_type, confidence "
        "(0.0-1.0), source (always \"llm\").\n\n"
        f"Rule-based selectors:\n{selectors_json[:5000]}\n\n"
        f"Source code context:\n{source_context[:5000]}"
    )

    # Call LLM (per spec §4 Principle 6: never raises — returns "" on failure)
    response = llm_client(prompt, context="selector_enhancement")
    if not response:
        logger.warning(
            "[L5] LLM returned empty response — returning rule-based "
            "selectors unchanged"
        )
        return rule_based_selectors

    # Parse LLM response as JSON
    try:
        parsed = json.loads(response)
        enhanced = parsed.get("enhanced_selectors", [])
        if not isinstance(enhanced, list):
            enhanced = []
    except (json.JSONDecodeError, TypeError) as e:
        logger.warning(
            "[L5] Failed to parse LLM response as JSON: %s", e,
        )
        return rule_based_selectors

    # Tag enhanced selectors with source: "llm" + filter invalid entries
    valid_enhanced: List[Dict[str, Any]] = []
    for s in enhanced:
        if not isinstance(s, dict) or not s.get("selector"):
            continue
        s["source"] = "llm"  # per spec §0.6.2 — for auto-merge revert
        valid_enhanced.append(s)

    # Merge: keep rule-based + add LLM-enhanced (per spec §0.6.2 — auto-merge)
    # The rule-based selectors are preserved unchanged; LLM suggestions are
    # added under "enhanced_selectors" so downstream stages can consume both
    # transparently (they don't know/care whether input is rule-based or AI).
    result = dict(rule_based_selectors)
    existing_enhanced = result.get("enhanced_selectors", [])
    if not isinstance(existing_enhanced, list):
        existing_enhanced = []
    result["enhanced_selectors"] = existing_enhanced + valid_enhanced
    result["llm_enhancement_count"] = len(valid_enhanced)

    logger.info(
        "[L5] Enhanced %d selectors via LLM (merged with rule-based output)",
        len(valid_enhanced),
    )

    return result
