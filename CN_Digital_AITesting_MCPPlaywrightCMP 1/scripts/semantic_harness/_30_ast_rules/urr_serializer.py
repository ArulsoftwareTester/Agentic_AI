"""Unified Rule Representation (URR) — spec §7.

URR is the single canonical format consumed by the case generator. Both
Layer 0 (AST extraction) and Layer 0.5 (doc extraction) emit URR; the
downstream pipeline only sees URR.

Schema fields (spec §7.1 + §13.20.6 metadata extensions):
    project              : Project name (e.g. "testing_coworker")
    source               : "source-driven" | "diff-driven" | "script-driven" | "ast+doc"
    generated_at         : ISO 8601 UTC timestamp
    rules                : List[BusinessRule]
    metadata.total_rules : len(rules)
    metadata.by_type     : {validation: N, business_logic: N, ...}
    metadata.by_severity : {critical: N, major: N, minor: N}
    metadata.by_source   : {ast: N, doc: N}                    — §13.20.6
    metadata.doc_sources_analyzed : [doc_file_paths]            — §13.20.6
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from semantic_harness._30_ast_rules.rule_schemas import (
    BusinessRule,
    RuleSeverity,
    RuleType,
)


@dataclass
class URRMetadata:
    """Aggregated statistics about a URR document's rules."""
    total_rules: int = 0
    by_type: Dict[str, int] = field(default_factory=dict)
    by_severity: Dict[str, int] = field(default_factory=dict)
    by_source: Dict[str, int] = field(default_factory=dict)              # §13.20.6
    doc_sources_analyzed: List[str] = field(default_factory=list)        # §13.20.6

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_rules": self.total_rules,
            "by_type": dict(self.by_type),
            "by_severity": dict(self.by_severity),
            "by_source": dict(self.by_source),
            "doc_sources_analyzed": list(self.doc_sources_analyzed),
        }

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "URRMetadata":
        if not data:
            return cls()
        return cls(
            total_rules=int(data.get("total_rules", 0) or 0),
            by_type=dict(data.get("by_type", {}) or {}),
            by_severity=dict(data.get("by_severity", {}) or {}),
            by_source=dict(data.get("by_source", {}) or {}),
            doc_sources_analyzed=list(data.get("doc_sources_analyzed", []) or []),
        )


@dataclass
class URRDocument:
    """Unified Rule Representation container (spec §7.1)."""
    project: str = ""
    source: str = "source-driven"
    generated_at: str = ""                       # ISO 8601 UTC, empty if not set
    rules: List[BusinessRule] = field(default_factory=list)
    metadata: URRMetadata = field(default_factory=URRMetadata)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "project": self.project,
            "source": self.source,
            "generated_at": self.generated_at,
            "rules": [r.to_dict() for r in self.rules],
            "metadata": self.metadata.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "URRDocument":
        return cls(
            project=str(data.get("project", "")),
            source=str(data.get("source", "source-driven")),
            generated_at=str(data.get("generated_at", "")),
            rules=[BusinessRule.from_dict(r) for r in (data.get("rules") or [])],
            metadata=URRMetadata.from_dict(data.get("metadata")),
        )


# ── Builder ─────────────────────────────────────────────────────────────────

def _build_metadata(rules: List[BusinessRule],
                    doc_sources_analyzed: Optional[List[str]] = None) -> URRMetadata:
    """Compute by_type / by_severity / by_source counts from a rule list."""
    by_type: Dict[str, int] = {}
    by_severity: Dict[str, int] = {}
    by_source: Dict[str, int] = {}

    for r in rules:
        by_type[r.type] = by_type.get(r.type, 0) + 1
        by_severity[r.severity] = by_severity.get(r.severity, 0) + 1
        by_source[r.source] = by_source.get(r.source, 0) + 1

    return URRMetadata(
        total_rules=len(rules),
        by_type=by_type,
        by_severity=by_severity,
        by_source=by_source,
        doc_sources_analyzed=list(doc_sources_analyzed or []),
    )


def to_urr(rules: List[BusinessRule],
           project: str,
           source: str = "source-driven",
           doc_sources_analyzed: Optional[List[str]] = None) -> URRDocument:
    """Build a URRDocument from a list of BusinessRule objects (spec §7.1).

    Args:
        rules: List of validated BusinessRule objects (caller is responsible
            for calling rule.validate() before passing in).
        project: Project name (e.g. "testing_coworker").
        source: One of "source-driven", "diff-driven", "script-driven",
            "ast+doc" (when merged).
        doc_sources_analyzed: List of doc file paths analyzed (only for
            source="ast+doc" or "source-driven" with doc layer). Used by
            spec §13.20.6 metadata.

    Returns:
        URRDocument with computed metadata (total_rules, by_type,
        by_severity, by_source, doc_sources_analyzed).
    """
    return URRDocument(
        project=project,
        source=source,
        generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        rules=list(rules),
        metadata=_build_metadata(rules, doc_sources_analyzed),
    )


def save_urr(doc: URRDocument, path: Path) -> None:
    """Write a URRDocument to JSON (spec §7.1).

    Parent directories are created automatically. UTF-8, indent=2,
    ensure_ascii=False for readable Chinese in doc_excerpt.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(doc.to_dict(), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def load_urr(path: Path) -> URRDocument:
    """Read a URRDocument from JSON (inverse of save_urr).

    Used by case_generator to load upstream URR output.
    """
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    return URRDocument.from_dict(data)


# ── Merge (Layer 0 + Layer 0.5) ─────────────────────────────────────────────

def _rule_signature(r: BusinessRule) -> tuple:
    """Dedup signature: (condition, action) — used by merge_ast_and_doc_rules.

    Two rules with the same (condition, action) are considered duplicates
    even if their id/source_file differ (they describe the same behaviour
    in code and docs). Per spec §13.20.6: AST wins, doc_excerpt kept.
    """
    return (r.condition.strip(), r.action.strip())


def merge_ast_and_doc_rules(ast_rules: List[BusinessRule],
                            doc_rules: List[BusinessRule]) -> URRDocument:
    """Merge Layer 0 (AST) + Layer 0.5 (doc) rules into a single URR (§13.20.6).

    Dedup strategy:
      - signature = (condition, action)
      - If an AST rule and a doc rule share a signature: keep AST rule,
        but copy doc_excerpt from the doc rule (AST has no excerpt).
      - If only AST or only doc: keep as-is.
      - Pure duplicates within the same source: keep first occurrence.

    The merged URR's source is "ast+doc", metadata.by_source reflects the
    *original* source attribution (ast/doc counts), and
    metadata.doc_sources_analyzed lists all doc files that contributed rules.

    Args:
        ast_rules: Rules extracted by AST extractor (source="ast").
        doc_rules: Rules extracted by doc extractor (source="doc").

    Returns:
        URRDocument with source="ast+doc" containing merged rules.
    """
    merged: List[BusinessRule] = []
    seen_signatures: Dict[tuple, int] = {}   # signature → index in merged
    doc_excerpts_by_sig: Dict[tuple, str] = {
        _rule_signature(r): r.doc_excerpt for r in doc_rules if r.doc_excerpt
    }
    doc_source_files = sorted({r.source_file for r in doc_rules if r.source_file})

    # AST rules first (they win on conflict)
    for r in ast_rules:
        sig = _rule_signature(r)
        if sig in seen_signatures:
            continue  # duplicate within AST, keep first
        # Augment AST rule with doc excerpt if a doc rule matched
        if r.doc_excerpt == "" and sig in doc_excerpts_by_sig:
            r.doc_excerpt = doc_excerpts_by_sig[sig]
        merged.append(r)
        seen_signatures[sig] = len(merged) - 1

    # Doc rules that don't conflict with AST
    for r in doc_rules:
        sig = _rule_signature(r)
        if sig in seen_signatures:
            continue  # AST already covered this rule
        merged.append(r)
        seen_signatures[sig] = len(merged) - 1

    # Determine project name (prefer AST rules' project context — they all
    # share the same project, so use the first non-empty source_file's
    # implicit project. For simplicity, inherit from caller via doc_rules
    # or ast_rules' source_file basename; if both empty, leave blank.)
    project = ""
    for r in ast_rules + doc_rules:
        if r.source_file:
            # Best-effort: no project field on BusinessRule; caller can
            # rewrite via URRDocument.project after merge if needed.
            break

    return URRDocument(
        project=project,
        source="ast+doc",
        generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        rules=merged,
        metadata=_build_metadata(merged, doc_sources_analyzed=doc_source_files),
    )
