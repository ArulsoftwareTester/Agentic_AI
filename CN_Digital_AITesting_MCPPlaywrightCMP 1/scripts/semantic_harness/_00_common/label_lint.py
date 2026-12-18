"""Scan-time label lint (P2-B) — garbage element labels never enter the registry.

Spec: close-quality-loop-hint-gate-and-ontology-freshness (Task 4, P2-B).

Historical failure mode: the static probe occasionally emits garbage labels —
template fragments sliced out of JSX expressions (e.g. ``': s.icon}'``),
empty/whitespace labels, symbol-only glyphs (``'✕'``, ``'—'``) and labels
carrying control characters. Once such a label lands in
element_registry.json it flows downstream into the ontology DOM-label
reflow, operation registry and case generation, producing broken locators
and wasted retries.

This module centralizes the lint rules and the audit trail:
  - lint_element_label(label) → rejection reason str, or None when the
    label is acceptable.
  - ScanLintCollector.record_reject(page, label, reason) → accumulates
    rejects; save(out_dir) writes ``scan_lint_rejects.json`` next to
    element_registry.json.
  - filter_label_registry(label_registry, collector) → pure filtering
    helper consumed by
    semantic_harness._15_semantic_model.element_registry_builder.
"""
from __future__ import annotations

import json
import logging
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

logger = logging.getLogger(__name__)

# Audit file name — written next to element_registry.json (same output dir).
SCAN_LINT_REJECTS_FILENAME = "scan_lint_rejects.json"

# Template-fragment markers: substring markers indicating the "label" is a
# slice of a JSX/TSX template expression rather than visible text.
# ``s.icon`` comes from the historical dealforce garbage label ``': s.icon}'``.
_TEMPLATE_FRAGMENT_MARKERS = ("}", "${", "s.icon", "{#")

# Control characters \x00-\x1f except \t (tab). \n and \r are included: a
# visible label is single-line text.
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b-\x1f]")


def lint_element_label(label: str) -> Optional[str]:
    """Lint a single element label.

    Returns:
        Rejection reason string when the label is garbage, or ``None`` when
        the label is acceptable.

    Rules (spec P2-B):
        - empty / whitespace-only (or non-str) → "empty_label"
        - contains control chars (\x00-\x1f except \\t) → "control_characters"
        - contains template-fragment markers (``}``, ``${``, ``s.icon``,
          ``{#``) → "template_fragment"
        - symbol/punctuation-only (no letters, digits or CJK anywhere) →
          "symbol_only_label". Labels like ``'＋ New Case'`` contain letters
          and pass; pure glyphs like ``'✕'`` or ``'—'`` are rejected.
    """
    if not isinstance(label, str) or not label.strip():
        return "empty_label"
    if _CONTROL_CHAR_RE.search(label):
        return "control_characters"
    for marker in _TEMPLATE_FRAGMENT_MARKERS:
        if marker in label:
            return "template_fragment"
    # str.isalnum() covers Unicode letters (incl. CJK ideographs) and digits;
    # punctuation, symbols, math glyphs and emoji return False.
    if not any(ch.isalnum() for ch in label):
        return "symbol_only_label"
    return None


def has_non_english_letters(text: str) -> bool:
    """True if text contains non-ASCII LETTERS (CJK, Cyrillic, etc.).

    P-Fix-EmojiMenuLabels (2026-09-04): mirrors supervision Check 7
    (_is_english_action_text, P-Fix-UnicodeLabels 2026-09-03). Non-ASCII
    symbols/emoji (→, ✓, 🗂️, ✅) pass — live UI menu labels carry emoji
    prefixes (e.g. DealForce "✅TaskBoard", "🗂️ Deals") and quoting the
    label VERBATIM is required for runtime label matching (precheck
    evidence: 104/111 DealForce cases with verbatim emoji labels passed).
    Only non-ASCII letters (e.g. "技术分享") are non-English text.

    Shared by case_generator_v2 (menu-label + test-point-label filters)
    and scenario_router (element-label filter) so all generation-time
    ASCII gates stay consistent with the relaxed supervision Check 7.
    """
    for ch in text:
        if ord(ch) < 128:
            continue
        if unicodedata.category(ch).startswith("L"):
            return True
    return False


class ScanLintCollector:
    """Accumulates scan-lint rejects and writes the audit file.

    The audit file schema:
        {
          "rejects": [
            {"page": str, "label": str, "reason": str, "timestamp": str},
            ...
          ],
          "total_rejected": int
        }
    """

    def __init__(self) -> None:
        self.rejects: List[Dict[str, Any]] = []

    def record_reject(self, page: str, label: str, reason: str) -> None:
        """Record one rejected label (also emits the REJECTED log line)."""
        self.rejects.append({
            "page": page or "",
            "label": label,
            "reason": reason,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })
        logger.info(
            "[ScanLint] REJECTED page=%s label=%r reason=%s",
            page, label, reason,
        )

    @property
    def total_rejected(self) -> int:
        return len(self.rejects)

    def save(self, out_dir: Union[str, Path]) -> Path:
        """Write ``scan_lint_rejects.json`` into ``out_dir``.

        Written even when empty (``total_rejected == 0``) so operators can
        distinguish "lint ran and rejected nothing" from "lint never ran".

        Returns:
            Path of the written audit file.
        """
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / SCAN_LINT_REJECTS_FILENAME
        out_path.write_text(
            json.dumps(
                {
                    "rejects": self.rejects,
                    "total_rejected": len(self.rejects),
                },
                indent=2, ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        logger.info(
            "[ScanLint] audit file saved to %s (total_rejected=%d)",
            out_path, len(self.rejects),
        )
        return out_path


def _entry_page(entry: Any) -> str:
    """Extract the page name from a label entry (dict or object shape)."""
    if isinstance(entry, dict):
        return entry.get("page_name", "") or entry.get("page", "") or ""
    return getattr(entry, "page_name", "") or getattr(entry, "page", "") or ""


def _entry_label(entry: Any) -> str:
    """Extract the label text from a label entry (dict or object shape)."""
    if isinstance(entry, dict):
        return entry.get("label", "")
    return getattr(entry, "label", "")


def filter_label_registry(
    label_registry: List[Any],
    collector: ScanLintCollector,
) -> List[Any]:
    """Drop label entries whose label fails lint, recording each reject.

    Pure helper consumed by ``build_element_registry``: returns a new list,
    leaving the input list unchanged. Entries may be dicts (JSON path —
    keys ``page_name`` / ``label``) or LabelEntry objects (in-memory path —
    attributes), mirroring the dual-shape handling of the builder.

    Args:
        label_registry: Probe label entries (list of dicts or objects).
        collector: ScanLintCollector that accumulates the rejects.

    Returns:
        New list containing only entries whose label passed lint.
    """
    kept: List[Any] = []
    for entry in label_registry:
        reason = lint_element_label(_entry_label(entry))
        if reason is not None:
            collector.record_reject(_entry_page(entry), _entry_label(entry), reason)
            continue
        kept.append(entry)
    return kept
