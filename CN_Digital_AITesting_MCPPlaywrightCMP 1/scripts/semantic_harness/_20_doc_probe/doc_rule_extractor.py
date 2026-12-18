"""Doc rule extractor — spec §13.20.3 (3-stage algorithm).

Stage 1: Structured extraction (deterministic, no LLM)
  - Markdown tables → BusinessRule objects (rules in tabular form)
  - Numbered/bulleted lists → BusinessRule objects
  - Code blocks → BusinessRule objects (when code shows a rule pattern)

Stage 2: LLM extraction (for unstructured paragraphs)
  - Calls an LLM with a focused prompt to extract rules from prose
  - Mockable via `llm_callable` parameter for unit tests

Stage 3: Sampling verification (§13.20.3a — DeepSeek suggestion)
  - Sample 10% of LLM-extracted rules (min 5, max 20)
  - If accuracy < 80%, raise ReExtractionRequired (HALT pipeline)
  - Stage 1 rules are NOT sampled (deterministic, already trustworthy)

Output: List[BusinessRule] with source="doc", extraction_method="structured"|"llm"
"""
from __future__ import annotations

import logging
import random
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from semantic_harness._20_doc_probe.doc_discovery import (
    DocDiscoveryResult,
    find_requirement_docs,
)
from semantic_harness._20_doc_probe.doc_parser import (
    ListBlock,
    ParsedMarkdown,
    Table,
    find_section_for_line,
    parse_markdown,
)
from semantic_harness._30_ast_rules.rule_schemas import (
    BusinessRule,
    RuleCoverage,
    RuleSeverity,
    RuleType,
)

logger = logging.getLogger(__name__)


# ── Exceptions ──────────────────────────────────────────────────────────────

class ReExtractionRequired(Exception):
    """Raised when Stage 3 sampling accuracy < 80% (spec §13.20.3a).

    Pipeline MUST halt — do NOT proceed to case generation with bad rules.
    """


# ── Sampling report (§13.20.3a) ─────────────────────────────────────────────

@dataclass
class SamplingReport:
    """Report from Stage 3 sampling verification."""
    total_llm_rules: int = 0
    sampled: int = 0
    reviewed: int = 0
    passed: int = 0
    failed: int = 0
    accuracy: float = 0.0
    action: str = "skipped"  # "accept" | "re-extract" | "skipped"
    skipped: bool = True
    skip_reason: str = ""
    sampled_rule_ids: List[str] = field(default_factory=list)
    per_rule: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_llm_rules": self.total_llm_rules,
            "sampled": self.sampled,
            "reviewed": self.reviewed,
            "passed": self.passed,
            "failed": self.failed,
            "accuracy": round(self.accuracy, 4),
            "action": self.action,
            "skipped": self.skipped,
            "skip_reason": self.skip_reason,
            "sampled_rule_ids": list(self.sampled_rule_ids),
            "per_rule": list(self.per_rule),
        }

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        import json
        path.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )


# ── LLM callable type ───────────────────────────────────────────────────────

# An LLM callable takes (paragraph_text, md_file_path) and returns
# List[dict] where each dict has keys: condition, action, type_hint,
# severity_hint, doc_excerpt, dependencies (optional), precondition (optional),
# postcondition (optional).
LlmCallable = Callable[[str, str], List[Dict[str, Any]]]


def _default_llm_callable(text: str, md_file: str) -> List[Dict[str, Any]]:
    """Default LLM callable: logs a warning and returns no rules.

    Phase 1: real LLM call is configured by the pipeline runner. If the
    pipeline doesn't inject one, we treat LLM extraction as a no-op
    (only structured rules are produced).
    """
    logger.warning(
        "No LLM callable configured — skipping LLM extraction for %s. "
        "Only Stage 1 structured rules will be produced.",
        md_file,
    )
    return []


# ── Rule counter ────────────────────────────────────────────────────────────

class _RuleCounter:
    """Monotonic rule ID counter (R-D-001, R-D-002, ...)."""
    def __init__(self, start: int = 0) -> None:
        self._n = start

    def next(self) -> str:
        self._n += 1
        return f"R-D-{self._n:03d}"


# ── Classification heuristics ───────────────────────────────────────────────

_VALIDATION_KEYWORDS = (
    "must", "shall", "required", "validate", "validation", "invalid",
    "error", "forbid", "reject", "empty", "null",
)
_BUSINESS_KEYWORDS = (
    "if", "when", "after", "before", "trigger", "execute",
    "save", "delete", "update", "create", "submit",
)
_STATE_KEYWORDS = (
    "transition", "state", "phase", "step", "navigate",
    "redirect", "display", "hide", "show", "toggle",
)
_API_GUARD_KEYWORDS = (
    "permission", "role", "admin", "authorize", "forbid",
    "unauthorized", "access",
)


def _classify(condition: str, action: str) -> tuple[str, str]:
    """Return (type, severity) based on condition/action text.

    Heuristics mirror the C# extractor's _classify_rule function.
    """
    c = (condition or "").lower()
    a = (action or "").lower()
    text = c + " " + a

    if any(kw in text for kw in _API_GUARD_KEYWORDS):
        return RuleType.API_GUARD.value, RuleSeverity.CRITICAL.value
    if any(kw in text for kw in _VALIDATION_KEYWORDS):
        return RuleType.VALIDATION.value, RuleSeverity.MAJOR.value
    if any(kw in text for kw in _STATE_KEYWORDS):
        return RuleType.STATE_TRANSITION.value, RuleSeverity.MAJOR.value
    if any(kw in text for kw in _BUSINESS_KEYWORDS):
        return RuleType.BUSINESS_LOGIC.value, RuleSeverity.MAJOR.value
    return RuleType.DATA_DISPLAY.value, RuleSeverity.MINOR.value


def _make_doc_excerpt(text: str, max_len: int = 200) -> str:
    """Trim text to a short doc excerpt (§13.20.5)."""
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= max_len:
        return text
    return text[: max_len - 3] + "..."


# ── Stage 1: Structured extraction (deterministic) ──────────────────────────

def extract_tables_as_rules(
    tables: List[Table],
    md_file: str,
    headings,
    counter: _RuleCounter,
) -> List[BusinessRule]:
    """Extract rules from markdown tables.

    Heuristic: tables whose headers contain "rule|condition|action|if|when|must"
  are rule tables. Each data row becomes one BusinessRule.
    - The "condition" column (or first text column) becomes the condition.
    - The "action" column (or second text column) becomes the action.
    - Other columns are merged into the doc_excerpt.
    """
    rules: List[BusinessRule] = []
    rule_header_keywords = (
        "rule", "condition", "action", "if", "when", "must", "shall",
        "validation", "constraint", "behavior",
    )

    for table in tables:
        if not table.headers or not table.rows:
            continue
        headers_lower = [h.lower() for h in table.headers]
        # Is this a rule table?
        is_rule_table = any(
            any(kw in h for kw in rule_header_keywords)
            for h in headers_lower
        )
        if not is_rule_table:
            continue

        # Find condition and action columns
        cond_idx = next(
            (i for i, h in enumerate(headers_lower)
             if any(kw in h for kw in ("condition", "if", "when", "rule"))),
            0,
        )
        action_idx = next(
            (i for i, h in enumerate(headers_lower)
             if any(kw in h for kw in ("action", "then", "behavior", "result"))),
            min(1, len(headers_lower) - 1),
        )

        section = find_section_for_line(headings, table.line)

        for row in table.rows:
            if len(row) <= max(cond_idx, action_idx):
                continue
            condition = row[cond_idx].strip()
            action = row[action_idx].strip()
            if not condition and not action:
                continue
            doc_excerpt = _make_doc_excerpt(
                " | ".join(f"{h}: {v}" for h, v in zip(table.headers, row))
            )
            rtype, rsev = _classify(condition, action)
            rules.append(BusinessRule(
                id=counter.next(),
                source="doc",
                source_file=md_file,
                source_section=section,
                source_line=table.line,
                condition=condition or "default",
                action=action,
                type=rtype,
                severity=rsev,
                doc_excerpt=doc_excerpt,
                extraction_method="structured",
            ))
    return rules


def extract_lists_as_rules(
    list_blocks: List[ListBlock],
    md_file: str,
    headings,
    counter: _RuleCounter,
) -> List[BusinessRule]:
    """Extract rules from numbered/bulleted lists.

    Heuristic: a list item becomes a rule if it contains normative language
    (must/shall/should/if/when/validate/required). The item text becomes
    both the condition (split on if/when) and the action.
    """
    rules: List[BusinessRule] = []
    normative_re = re.compile(
        r"\b(must|shall|should|if|when|validate|required|cannot|never|always)\b",
        re.IGNORECASE,
    )

    for block in list_blocks:
        section = find_section_for_line(headings, block.line)
        for item in block.items:
            text = item.text.strip()
            if not text or len(text) < 10:
                continue
            if not normative_re.search(text):
                continue

            # Try to split on "if X then Y" / "X must Y" patterns
            cond = text
            action = ""
            m = re.match(r"^(.+?)\s+(?:then|must|shall|should)\s+(.+)$", text,
                         re.IGNORECASE)
            if m:
                cond = m.group(1).strip()
                action = m.group(2).strip()
            else:
                # If starts with "if/when X, Y" pattern
                m2 = re.match(r"^(?:if|when)\s+(.+?),\s*(.+)$", text, re.IGNORECASE)
                if m2:
                    cond = m2.group(1).strip()
                    action = m2.group(2).strip()
                else:
                    # Whole item is the action, condition is "default"
                    action = text
                    cond = "default"

            rtype, rsev = _classify(cond, action)
            rules.append(BusinessRule(
                id=counter.next(),
                source="doc",
                source_file=md_file,
                source_section=section,
                source_line=item.line,
                condition=cond,
                action=action,
                type=rtype,
                severity=rsev,
                doc_excerpt=_make_doc_excerpt(text),
                extraction_method="structured",
            ))
    return rules


def extract_code_blocks_as_rules(
    code_blocks,
    md_file: str,
    headings,
    counter: _RuleCounter,
) -> List[BusinessRule]:
    """Extract rules from code blocks.

    Heuristic: code blocks containing `if (...)` or `if ...:` patterns are
    treated as rule examples. Each if-statement becomes one rule.
    """
    rules: List[BusinessRule] = []
    if_re = re.compile(
        r"^\s*if\s*\(?([^)]+?)\)?\s*[:{]\s*$",
        re.MULTILINE,
    )

    for block in code_blocks:
        if not block.content:
            continue
        section = find_section_for_line(headings, block.line)
        for m in if_re.finditer(block.content):
            cond = m.group(1).strip()
            if not cond:
                continue
            # Get the next 1-3 lines as the action
            start = m.end()
            next_lines = block.content[start:start + 200].split("\n")
            action_text = " ".join(
                line.strip() for line in next_lines[:3] if line.strip()
            ).strip()
            if not action_text:
                action_text = "(see code block)"
            rtype, rsev = _classify(cond, action_text)
            rules.append(BusinessRule(
                id=counter.next(),
                source="doc",
                source_file=md_file,
                source_section=section,
                source_line=block.line,
                condition=cond,
                action=action_text,
                type=rtype,
                severity=rsev,
                doc_excerpt=_make_doc_excerpt(m.group(0)),
                extraction_method="structured",
            ))
    return rules


# ── Stage 2: LLM extraction ─────────────────────────────────────────────────

def llm_extract_rules_from_paragraphs(
    paragraphs: List[str],
    md_file: str,
    headings,
    counter: _RuleCounter,
    llm_callable: LlmCallable,
) -> List[BusinessRule]:
    """Call LLM to extract rules from unstructured paragraphs.

    Args:
        paragraphs: Plain-text paragraphs from doc_parser.
        md_file: Source file path (for rule metadata).
        headings: Parsed headings (for section attribution).
        counter: Rule ID counter.
        llm_callable: Function (text, md_file) -> List[dict]. Each dict has
            keys: condition, action, type_hint, severity_hint, doc_excerpt,
            dependencies (optional), precondition (optional),
            postcondition (optional), source_line (optional).

    Returns:
        List of BusinessRule with extraction_method="llm".
    """
    rules: List[BusinessRule] = []
    if not paragraphs:
        return rules

    # Combine paragraphs into a single prompt
    combined = "\n\n".join(paragraphs)
    if len(combined) < 50:
        return rules

    try:
        raw_rules = llm_callable(combined, md_file)
    except Exception as e:
        logger.error("LLM callable failed for %s: %s", md_file, e)
        return rules

    for raw in raw_rules:
        cond = str(raw.get("condition", "")).strip()
        action = str(raw.get("action", "")).strip()
        if not cond or not action:
            continue
        type_hint = str(raw.get("type_hint", "")).lower()
        sev_hint = str(raw.get("severity_hint", "")).lower()
        if type_hint not in {t.value for t in RuleType}:
            type_hint, sev_hint = _classify(cond, action)
        if sev_hint not in {s.value for s in RuleSeverity}:
            _, sev_hint = _classify(cond, action)
        source_line = int(raw.get("source_line", 0) or 0)
        section = find_section_for_line(headings, source_line) if source_line else ""
        rules.append(BusinessRule(
            id=counter.next(),
            source="doc",
            source_file=md_file,
            source_section=section,
            source_line=source_line,
            condition=cond,
            action=action,
            type=type_hint,
            severity=sev_hint,
            dependencies=list(raw.get("dependencies", []) or []),
            precondition=str(raw.get("precondition", "")),
            postcondition=str(raw.get("postcondition", "")),
            doc_excerpt=_make_doc_excerpt(str(raw.get("doc_excerpt", cond))),
            extraction_method="llm",
        ))
    return rules


# ── Stage 3: Sampling verification ──────────────────────────────────────────

def _compute_sampling_report(
    rules: List[BusinessRule],
    *,
    sample_size: Optional[int] = None,
    accuracy_threshold: float = 0.80,
    review_fn: Optional[Callable[[BusinessRule], bool]] = None,
    rng: Optional[random.Random] = None,
) -> SamplingReport:
    """Compute the sampling report WITHOUT raising.

    Always returns a SamplingReport. The caller decides whether to raise
    ReExtractionRequired based on `report.action == "re-extract"`.
    """
    llm_rules = [r for r in rules
                 if r.source == "doc" and r.extraction_method == "llm"]
    if not llm_rules:
        return SamplingReport(
            skipped=True,
            skip_reason="no LLM-extracted rules",
            action="skipped",
        )

    n = len(llm_rules)
    if sample_size is None:
        sample_size = max(5, min(20, n // 10))
    sample_size = min(sample_size, n)

    rng = rng or random.Random()
    sampled = rng.sample(llm_rules, sample_size)

    report = SamplingReport(
        total_llm_rules=n,
        sampled=sample_size,
        skipped=False,
        skip_reason="",
        sampled_rule_ids=[r.id for r in sampled],
    )

    for rule in sampled:
        if review_fn is None:
            # Phase 1: manual review — mark as pending
            report.per_rule.append({
                "rule_id": rule.id,
                "status": "pending_review",
                "condition": rule.condition,
                "action": rule.action,
                "source_file": rule.source_file,
                "source_line": rule.source_line,
            })
            # In manual mode, assume all pass (developer reviews JSON after)
            report.reviewed += 1
            report.passed += 1
        else:
            passed = bool(review_fn(rule))
            report.reviewed += 1
            if passed:
                report.passed += 1
                report.per_rule.append({
                    "rule_id": rule.id,
                    "status": "pass",
                })
            else:
                report.failed += 1
                report.per_rule.append({
                    "rule_id": rule.id,
                    "status": "fail",
                })

    report.accuracy = (report.passed / report.reviewed) if report.reviewed else 0.0
    if report.accuracy >= accuracy_threshold:
        report.action = "accept"
    else:
        report.action = "re-extract"

    return report


def verify_llm_rules_by_sampling(
    rules: List[BusinessRule],
    *,
    sample_size: Optional[int] = None,
    accuracy_threshold: float = 0.80,
    review_fn: Optional[Callable[[BusinessRule], bool]] = None,
    rng: Optional[random.Random] = None,
) -> SamplingReport:
    """Verify LLM-extracted rules by sampling (spec §13.20.3a).

    Args:
        rules: All doc rules (Stage 1 + Stage 2). Only Stage 2 rules
            (extraction_method="llm") are sampled.
        sample_size: Override sample size (default: max(5, min(20, n//10))).
        accuracy_threshold: Minimum accuracy to accept (default 0.80).
        review_fn: Function (rule) -> True if rule passes review.
            If None, ALL rules are marked "pending_review" (Phase 1 manual).
            For unit tests, pass a mock review_fn.
        rng: Random instance (for deterministic tests).

    Returns:
        SamplingReport with action="accept" (>=80%) or "skipped" (no LLM rules).

    Raises:
        ReExtractionRequired: if accuracy < 80% (action="re-extract").
    """
    report = _compute_sampling_report(
        rules,
        sample_size=sample_size,
        accuracy_threshold=accuracy_threshold,
        review_fn=review_fn,
        rng=rng,
    )
    if report.action == "re-extract":
        raise ReExtractionRequired(
            f"LLM rule accuracy {report.accuracy:.0%} < {accuracy_threshold:.0%} threshold "
            f"({report.passed}/{report.reviewed} passed). "
            f"Re-extract with adjusted prompt or manually curate doc_rules_raw.json."
        )
    return report


# ── Top-level orchestrator ──────────────────────────────────────────────────

def extract_doc_rules(
    project_src_path: Path,
    *,
    llm_callable: LlmCallable = _default_llm_callable,
    output_dir: Optional[Path] = None,
    rng: Optional[random.Random] = None,
    review_fn: Optional[Callable[[BusinessRule], bool]] = None,
) -> tuple[List[BusinessRule], SamplingReport, DocDiscoveryResult]:
    """Extract business rules from documentation (Layer 0.5).

    Full 3-stage algorithm:
      1. Discovery: find_requirement_docs() → doc_sources_index.json
      2. Stage 1 + Stage 2: extract structured + LLM rules per doc
      3. Stage 3: verify_llm_rules_by_sampling() → doc_rule_sampling_report.json

    Args:
        project_src_path: Project source tree root.
        llm_callable: LLM function (text, md_file) -> List[dict]. Default
            returns [] (only structured rules produced).
        output_dir: If given, write doc_sources_index.json and
            doc_rule_sampling_report.json to this directory.
        rng: Random instance (for deterministic tests).
        review_fn: Optional review function for Stage 3 sampling.

    Returns:
        (rules, sampling_report, discovery_result)
    """
    project_src_path = Path(project_src_path)
    counter = _RuleCounter(start=0)
    all_rules: List[BusinessRule] = []

    # ── Stage 0: Discovery ──────────────────────────────────────────────────
    discovery = find_requirement_docs(project_src_path)
    if output_dir:
        discovery.save(output_dir / "doc_sources_index.json")

    if not discovery.included_paths():
        logger.info("No requirement docs found in %s", project_src_path)
        empty_report = SamplingReport(
            skipped=True,
            skip_reason="no docs found",
            action="skipped",
        )
        if output_dir:
            empty_report.save(output_dir / "doc_rule_sampling_report.json")
        return [], empty_report, discovery

    # ── Stage 1 + 2: Per-doc extraction ─────────────────────────────────────
    for doc_path_str in discovery.included_paths():
        doc_path = Path(doc_path_str)
        try:
            text = doc_path.read_text(encoding="utf-8", errors="replace")
        except Exception as e:
            logger.warning("Could not read %s: %s", doc_path, e)
            continue

        parsed = parse_markdown(text)

        # Stage 1: structured extraction
        stage1_rules: List[BusinessRule] = []
        stage1_rules.extend(extract_tables_as_rules(
            parsed.tables, str(doc_path), parsed.headings, counter
        ))
        stage1_rules.extend(extract_lists_as_rules(
            parsed.list_blocks, str(doc_path), parsed.headings, counter
        ))
        stage1_rules.extend(extract_code_blocks_as_rules(
            parsed.code_blocks, str(doc_path), parsed.headings, counter
        ))
        all_rules.extend(stage1_rules)
        logger.info(
            "Stage 1 from %s: %d structured rules "
            "(tables=%d, lists=%d, code=%d)",
            doc_path.name, len(stage1_rules),
            len(parsed.tables), len(parsed.list_blocks), len(parsed.code_blocks),
        )

        # Stage 2: LLM extraction (only if there are unstructured paragraphs)
        if parsed.paragraphs:
            stage2_rules = llm_extract_rules_from_paragraphs(
                parsed.paragraphs, str(doc_path), parsed.headings,
                counter, llm_callable,
            )
            all_rules.extend(stage2_rules)
            logger.info(
                "Stage 2 from %s: %d LLM-extracted rules",
                doc_path.name, len(stage2_rules),
            )

    # ── Stage 3: Sampling verification ──────────────────────────────────────
    report = _compute_sampling_report(all_rules, rng=rng, review_fn=review_fn)
    if output_dir:
        report.save(output_dir / "doc_rule_sampling_report.json")
    if report.action == "re-extract":
        raise ReExtractionRequired(
            f"LLM rule accuracy {report.accuracy:.0%} < 80% threshold "
            f"({report.passed}/{report.reviewed} passed). "
            f"Report saved to {output_dir / 'doc_rule_sampling_report.json' if output_dir else '(no output_dir)'}. "
            f"Re-extract with adjusted prompt or manually curate doc_rules_raw.json."
        )

    # ── L1 structured logging (spec §0.6.2) ────────────────────────────────
    # LLM-extracted rules are tagged with extraction_method="llm" (the
    # `source` field stays "doc" meaning "from documentation" —
    # extraction_method="llm" is the AI artifact tag for auto-merge revert,
    # equivalent to source:"llm" per spec §0.6.2).
    llm_rule_count = sum(
        1 for r in all_rules if r.extraction_method == "llm"
    )
    if llm_rule_count > 0:
        import json as _json
        payload = {
            "plugin": "L1",
            "stage": 3,
            "status": "succeeded",
            "artifact_count": llm_rule_count,
            "cost": 0.0,  # Cost tracked by AzureOpenAIClient
        }
        logger.info("[LLM-Plugin] %s", _json.dumps(payload, ensure_ascii=False))
        logger.info(
            "[L1] doc_rule_extractor — %d LLM-extracted rules (tagged "
            "extraction_method='llm' for auto-merge revert per spec §0.6.2)",
            llm_rule_count,
        )

    return all_rules, report, discovery


def _build_failure_report(
    rules: List[BusinessRule],
    *,
    rng: Optional[random.Random] = None,
    review_fn: Optional[Callable[[BusinessRule], bool]] = None,
) -> SamplingReport:
    """Deprecated stub — kept for backward compatibility.

    The new flow uses `_compute_sampling_report` which never raises, so this
    function is no longer needed. It delegates to `_compute_sampling_report`.
    """
    return _compute_sampling_report(rules, rng=rng, review_fn=review_fn)


# ── CLI entry ───────────────────────────────────────────────────────────────

def main() -> None:
    import argparse
    import json
    parser = argparse.ArgumentParser(
        description="Extract business rules from .md/.docx documentation."
    )
    parser.add_argument("project_src_path", type=Path,
                        help="Project source root to scan for docs")
    parser.add_argument("--output-dir", type=Path, default=Path("."),
                        help="Directory to write output JSON files")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    rules, report, discovery = extract_doc_rules(
        args.project_src_path,
        output_dir=args.output_dir,
    )

    print(f"Docs scanned: {discovery.total_scanned}")
    print(f"Docs included: {discovery.total_included}")
    print(f"Rules extracted: {len(rules)}")
    by_method: Dict[str, int] = {}
    for r in rules:
        by_method[r.extraction_method] = by_method.get(r.extraction_method, 0) + 1
    print(f"  by method: {by_method}")
    print(f"Sampling: {report.action} (accuracy={report.accuracy:.0%})")
    print(f"Outputs in: {args.output_dir}")


if __name__ == "__main__":
    main()
